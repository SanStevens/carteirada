"""Camada "entrega primeiro": nenhuma tela espera uma conta pesada.

Cada resposta pesada fica guardada com a hora em que foi feita. Quando a tela pede:
- tem versão guardada: responde NA HORA com ela (e a idade em `_vivo`), e se passou do prazo
  recalcula em segundo plano, uma vez só, mesmo que dez telas peçam juntas. O pulso ao vivo da
  tela busca de novo e recebe a versão nova, sem F5;
- não tem nada (primeira vez): calcula e espera, como antes;
- algo mudou por ação sua (compra, importação, configuração): a próxima leitura recalcula na hora,
  para você nunca ver o número de antes da sua própria mudança.

As versões também vão para o disco (data/cache_vivo): logo depois de abrir o app a primeira tela
já aparece com o último retrato conhecido, marcado com a idade, enquanto o novo é calculado.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import datetime

PASTA = os.environ.get("CARTEIRADA_CACHE_VIVO_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cache_vivo")

_trava = threading.Lock()
_itens: dict[str, dict] = {}        # chave → {"dados", "t", "sujo"}
_calculando: dict[str, threading.Event] = {}
_versao_mudanca = 0                 # sobe a cada ação que muda dados
_chegadas = 0                       # sobe a cada dado novo trazido por uma rotina


def _arquivo(chave: str) -> str:
    return os.path.join(PASTA, hashlib.sha1(chave.encode("utf-8")).hexdigest()[:20] + ".json")


def _do_disco(chave: str) -> dict | None:
    try:
        with open(_arquivo(chave), encoding="utf-8") as f:
            r = json.load(f)
        if r.get("chave") == chave and r.get("mudanca") == _versao_mudanca_disco():
            return {"dados": r["dados"], "t": float(r["t"]), "sujo": False, "disco": True}
    except Exception:
        pass
    return None


def _versao_mudanca_disco() -> str:
    """Marca gravada a cada mudança sua: retrato em disco de antes da mudança não é servido."""
    try:
        with open(os.path.join(PASTA, "_mudanca"), encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _para_disco(chave: str, item: dict) -> None:
    try:
        os.makedirs(PASTA, exist_ok=True)
        tmp = _arquivo(chave) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"chave": chave, "t": item["t"], "mudanca": _versao_mudanca_disco(), "dados": item["dados"]},
                      f, ensure_ascii=False, default=str)
        os.replace(tmp, _arquivo(chave))
    except Exception:
        pass


def _calcular(chave: str, fn, persistir: bool) -> dict | None:
    with _trava:
        ev = _calculando.get(chave)
        dono = ev is None
        if dono:
            ev = _calculando[chave] = threading.Event()
            versao, chegadas_antes = _versao_mudanca, _chegadas
    if not dono:
        ev.wait(120)
        return _itens.get(chave)
    try:
        t0 = time.time()
        dados = fn()
        item = {"dados": dados, "t": time.time(), "sujo": False, "dur": time.time() - t0}
        with _trava:
            if versao != _versao_mudanca:   # uma mudança no meio da conta invalida o resultado
                item["sujo"] = True
            if chegadas_antes != _chegadas:  # chegou dado no meio da conta: vale, mas é refeita em seguida
                item["velho"] = True
            _itens[chave] = item
        if persistir and not item["sujo"]:
            _para_disco(chave, item)
        return item
    finally:
        with _trava:
            _calculando.pop(chave, None)
        ev.set()


def _com_idade(item: dict, atualizando: bool) -> dict:
    dados = item["dados"]
    if not isinstance(dados, dict):
        return dados
    idade = max(0, int(time.time() - item["t"]))
    return {**dados, "_vivo": {"gerado_em": datetime.fromtimestamp(item["t"]).isoformat(timespec="seconds"),
                               "idade_s": idade, "atualizando": atualizando, "do_disco": bool(item.get("disco"))}}


def servir(chave: str, fn, prazo_s: float, persistir: bool = True):
    """Resposta da chave: a guardada na hora (recalcula atrás se venceu) ou, sem nenhuma, calculada agora."""
    item = _itens.get(chave)
    if item is None and persistir:
        item = _do_disco(chave)
        if item is not None:
            with _trava:
                _itens.setdefault(chave, item)
    if item is None or item.get("sujo"):
        novo = _calcular(chave, fn, persistir)
        return _com_idade(novo, False) if novo else fn()
    # prazo adaptativo: conta que leva 100 s não é refeita a cada 15 s (o servidor ficaria só recalculando)
    idade, dur = time.time() - item["t"], float(item.get("dur") or 0)
    # "velho" (chegou dado novo) dispensa o prazo e encurta a folga para 1x o tempo da conta: ela nunca ocupa mais
    # que metade do tempo, e uma conta que saiu lenta no meio da preparação não segura o retrato velho por minutos
    vencido = idade >= dur if item.get("velho") else idade >= max(prazo_s, 3 * dur)
    if vencido and chave not in _calculando:
        threading.Thread(target=_calcular, args=(chave, fn, persistir), daemon=True, name="vivo-" + chave[:30]).start()
    return _com_idade(item, vencido)


def servir_json(chave: str, fn, prazo_s: float, extra: dict | None = None, persistir: bool = True) -> bytes:
    """Como servir(), mas devolve o JSON pronto: a parte pesada vira texto uma vez por versão e cada pedido
    só anexa o pequeno (idade e campos leves como status e alertas). Antes os 16 MB eram refeitos a cada pedido."""
    servir(chave, fn, prazo_s, persistir)          # garante versão (e dispara o recálculo atrás se venceu)
    item = _itens.get(chave)
    if item is None or not isinstance(item.get("dados"), dict):
        return json.dumps(servir(chave, fn, prazo_s, persistir), ensure_ascii=False, default=str).encode("utf-8")
    pronto = item.get("json")
    if pronto is None:
        pronto = json.dumps(item["dados"], ensure_ascii=False, default=str, separators=(",", ":")).encode("utf-8")
        item["json"] = pronto
    leve = {"_vivo": _com_idade({"dados": {}, "t": item["t"], "disco": item.get("disco")}, chave in _calculando)["_vivo"], **(extra or {})}
    cauda = json.dumps(leve, ensure_ascii=False, default=str, separators=(",", ":")).encode("utf-8")
    if pronto == b"{}":
        return cauda
    return pronto[:-1] + b"," + cauda[1:]


def invalidar() -> None:
    """Uma ação sua mudou os dados: tudo passa a ser recalculado na próxima leitura (memória e disco)."""
    global _versao_mudanca
    with _trava:
        _versao_mudanca += 1
        for it in _itens.values():
            it["sujo"] = True
    try:
        os.makedirs(PASTA, exist_ok=True)
        with open(os.path.join(PASTA, "_mudanca"), "w", encoding="utf-8") as f:
            f.write(f"{time.time():.6f}")
    except Exception:
        pass


def envelhecer() -> None:
    """Dado novo chegou sozinho (uma rotina trouxe histórico, balanço, proventos): nada espera. A próxima leitura
    recebe na hora o retrato guardado e a conta é refeita atrás, mesmo que o prazo ainda não tenha vencido.
    Diferente de invalidar(), que é para ação sua e faz a leitura seguinte esperar a conta nova."""
    global _chegadas
    with _trava:
        _chegadas += 1
        for it in _itens.values():
            it["velho"] = True


def chegadas() -> int:
    """Quantas vezes chegou dado novo desde que o app abriu: entra no pulso da tela, que então busca de novo."""
    return _chegadas


def aquecer(lista: list[tuple[str, object, float]]) -> None:
    """Calcula em segundo plano o que ainda não tem versão fresca (chamado na abertura do app)."""
    for chave, fn, prazo in lista:
        try:
            servir(chave, fn, prazo)
            it = _itens.get(chave)
            if it and (it.get("disco") or time.time() - it["t"] >= prazo):
                _calcular(chave, fn, True)
        except Exception:
            pass
