"""Pregão ao vivo de cripto pela API pública da Binance (sem chave, sem atraso).

Devolve o mesmo formato do pregão da B3 (pregao_ao_vivo.EstadoAtivo.snapshot), então a tela é a mesma.
O que a cripto tem a mais: o lado agressor de cada negócio vem da própria corretora (na B3 é estimado pela
regra do tick) e o delta de cada candle é exato (volume comprador agressor da Binance). No lugar do saldo
por corretora, que a Binance não revela, vai o livro de ofertas.
Dia = 00:00 a 23:59 de Brasília. "Fechamento anterior" = preço às 00:00 (cripto não fecha).
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from pregao_ao_vivo import ms_para_hora, perfil_volume, ranking_corretoras

API = "https://api.binance.com/api/v3/"
UA = {"User-Agent": "Mozilla/5.0 (Carteirada local)"}
BRT = timezone(timedelta(hours=-3))
_PARES: dict = {"quando": 0.0, "bases": set()}
_VELAS: dict[str, dict] = {}
_TRAVA = threading.Lock()


def _get(caminho: str, timeout: int = 8):
    with urllib.request.urlopen(urllib.request.Request(API + caminho, headers=UA), timeout=timeout) as r:
        return json.loads(r.read())


def bases_brl() -> set:
    """Moedas com par em real na Binance (atualiza 1x por dia)."""
    if time.time() - _PARES["quando"] > 86400 or not _PARES["bases"]:
        try:
            _PARES["bases"] = {x["symbol"][:-3] for x in _get("ticker/price") if x["symbol"].endswith("BRL")}
            _PARES["quando"] = time.time()
        except Exception:
            pass
    return _PARES["bases"]


def eh_cripto(ticker: str) -> bool:
    t = (ticker or "").upper().strip()
    if not t or any(ch.isdigit() for ch in t):
        return False  # papéis da B3 sempre têm número (PETR4, BOVA11)
    base = t[:-3] if t.endswith("BRL") else t
    return base in bases_brl()


def _par(ticker: str) -> str:
    t = ticker.upper().strip()
    return t if t.endswith("BRL") else t + "BRL"


def _inicio_dia_ms(agora: datetime | None = None) -> int:
    agora = agora or datetime.now(BRT)
    meia_noite = agora.astimezone(BRT).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(meia_noite.timestamp() * 1000)


def _velas_do_dia(par: str) -> list[list]:
    """Velas de 1 minuto desde 00:00 de Brasília. Guarda em memória e só pede à Binance o que é novo."""
    ini = _inicio_dia_ms()
    with _TRAVA:
        cache = _VELAS.get(par)
        if not cache or cache["ini"] != ini:
            cache = _VELAS[par] = {"ini": ini, "velas": []}
        velas = cache["velas"]
        desde = velas[-1][0] if velas else ini
        while True:
            lote = _get(f"klines?symbol={par}&interval=1m&startTime={desde}&limit=1000")
            if velas and lote and lote[0][0] == velas[-1][0]:
                velas[-1] = lote[0]  # a vela em andamento muda até fechar o minuto
                lote = lote[1:]
            velas.extend(lote)
            if len(lote) < 999:
                break
            desde = velas[-1][0] + 60_000
        return list(velas)


def _candles(velas: list[list], ini: int, minutos: int) -> list[dict]:
    passo = 60_000 * max(1, int(minutos))
    out: list[dict] = []
    for k in velas:
        t = ((k[0] - ini) // passo) * passo
        o, h, l, c, v, fin, n, tb = float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]), float(k[7]), int(k[8]), float(k[9])
        if out and out[-1]["t"] == t:
            x = out[-1]
            x["h"], x["l"], x["c"] = max(x["h"], h), min(x["l"], l), c
            x["v"] += v; x["fin"] += fin; x["n"] += n; x["saldo"] += 2 * tb - v
        else:
            out.append({"t": t, "hora": ms_para_hora(t)[:5], "o": o, "h": h, "l": l, "c": c, "v": v, "fin": fin, "n": n, "saldo": 2 * tb - v})
    for x in out:
        x["v"] = round(x["v"], 8); x["fin"] = round(x["fin"], 2); x["saldo"] = round(x["saldo"], 8)
    return out


def snapshot(ticker: str, minutos: int = 1, ultimos: int = 300) -> dict:
    par = _par(ticker)
    ini = _inicio_dia_ms()
    from concurrent.futures import ThreadPoolExecutor
    try:
        with ThreadPoolExecutor(3) as ex:  # as três consultas em paralelo
            fv = ex.submit(_velas_do_dia, par)
            ft = ex.submit(_get, f"trades?symbol={par}&limit={min(ultimos, 1000)}")
            fl = ex.submit(_get, f"depth?symbol={par}&limit=10")
            velas, trades, livro = fv.result(), ft.result(), fl.result()
    except Exception as e:
        return {"ok": False, "erro": f"A Binance não respondeu ({e.__class__.__name__}). Tentamos de novo em segundos."}
    negocios = [{"id": t["id"], "ms": t["time"] - ini, "preco": float(t["price"]), "qtd": float(t["qty"]),
                 "comprador": "", "vendedor": "", "lado": -1 if t["isBuyerMaker"] else 1} for t in trades if t["time"] >= ini]
    # perfil de volume do dia todo pelas velas de 1 min (compra e venda agressoras exatas, no preço de fechamento do minuto)
    pseudo = []
    for k in velas:
        v, tb, c = float(k[5]), float(k[9]), float(k[4])
        pseudo += [{"preco": c, "qtd": tb, "lado": 1}, {"preco": c, "qtd": v - tb, "lado": -1}]
    vol = sum(float(k[5]) for k in velas)
    fin = sum(float(k[7]) for k in velas)
    tb = sum(float(k[9]) for k in velas)
    ultimo = negocios[-1] if negocios else None
    abertura = float(velas[0][1]) if velas else None
    resumo = {"negocios": 0}
    if velas:
        preco = ultimo["preco"] if ultimo else float(velas[-1][4])
        resumo = {
            "negocios": sum(int(k[8]) for k in velas), "abertura": abertura,
            "maxima": max(float(k[2]) for k in velas), "minima": min(float(k[3]) for k in velas),
            "ultimo": preco, "hora_ultimo": ms_para_hora(ultimo["ms"]) if ultimo else ms_para_hora(velas[-1][0] - ini),
            "ms_ultimo": ultimo["ms"] if ultimo else velas[-1][0] - ini,
            "volume": round(vol, 8), "financeiro": round(fin, 2), "vwap": round(fin / vol, 4) if vol else None,
            "agressao_compra": round(tb, 8), "agressao_venda": round(vol - tb, 8),
            "fechamento_anterior": abertura, "variacao_pct": round((preco / abertura - 1) * 100, 2) if abertura else None,
        }
    compra = [[float(p), float(q)] for p, q in livro.get("bids", [])]
    venda = [[float(p), float(q)] for p, q in livro.get("asks", [])]
    agora_ms = int(time.time() * 1000)
    return {
        "ok": True, "cripto": True, "par": par, "ticker": ticker.upper(), "retrato": None,
        "data": datetime.now(BRT).date().isoformat(),
        "fonte": f"Binance · {par} · tempo real: lado agressor informado pela corretora e delta exato por candle",
        "cotacao": None, "arquivo": "", "atualizado_em": time.time(),
        "atraso_s": max(0, (agora_ms - (ini + ultimo["ms"])) // 1000) if ultimo else None,
        "em_pregao": True, "erro": None, "resumo": resumo, "candles": _candles(velas, ini, minutos),
        "negocios": [{"id": n["id"], "hora": ms_para_hora(n["ms"], com_ms=True), "ms": n["ms"], "preco": n["preco"], "qtd": n["qtd"],
                      "comprador": "", "vendedor": "", "lado": n["lado"]} for n in negocios][::-1],
        "corretoras": ranking_corretoras([]),
        "perfil": perfil_volume(pseudo),
        "livro": {"compra": compra, "venda": venda,
                  "spread": round(venda[0][0] - compra[0][0], 8) if compra and venda else None,
                  "desequilibrio_pct": round((sum(q for _, q in compra) - sum(q for _, q in venda)) / ((sum(q for _, q in compra) + sum(q for _, q in venda)) or 1) * 100, 1)},
    }


def resumo_para_fita(ticker: str) -> dict | None:
    try:
        d = _get(f"ticker/price?symbol={_par(ticker)}")
        velas = _velas_do_dia(_par(ticker))
        ab = float(velas[0][1]) if velas else None
        p = float(d["price"])
        return {"ultimo": p, "variacao_pct": round((p / ab - 1) * 100, 2) if ab else None, "data": datetime.now(BRT).date().isoformat(), "hoje": True}
    except Exception:
        return None
