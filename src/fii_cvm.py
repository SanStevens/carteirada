"""Dados oficiais de FII e Fiagro pelo informe mensal da CVM (Dados Abertos), ligados ao ticker pelo ISIN.

Valor patrimonial da cota, patrimônio, cotas, cotistas e segmento declarado.
(Taxa de administração e DY do informe ficam de fora: FII e Fiagro usam unidades diferentes no arquivo.) Junto com preço e
proventos da memória da B3, vira a lente própria de fundo (P/VP, constância, patrimônio crescendo ou encolhendo).
O ticker só é ligado ao fundo pelo ISIN oficial; sem ISIN na CVM o dado fica indisponível, nunca adivinhado.
"""
from __future__ import annotations

import csv
import io
import os
import re
import time
import urllib.request
import zipfile
from datetime import date

from db import BASE_DIR

CACHE = os.path.join(BASE_DIR, "data", "cvm_cache")
URL_FII = "https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_{ano}.zip"
URL_FIAGRO = "https://dados.cvm.gov.br/dados/FIAGRO/DOC/INF_MENSAL/DADOS/inf_mensal_fiagro_{am}.zip"
IDADE_MAX_DIAS = 7
_CACHE: dict = {}


def _baixar(url: str, destino: str, idade_max_dias: float | None) -> bool:
    if os.path.isfile(destino) and os.path.getsize(destino) > 1000:
        if idade_max_dias is None or time.time() - os.path.getmtime(destino) < idade_max_dias * 86400:
            return True
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
        if raw[:2] != b"PK":
            return os.path.isfile(destino)
        tmp = destino + ".parcial"
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, destino)
        return True
    except Exception:
        return os.path.isfile(destino)


def _n(v) -> float | None:
    try:
        x = float(str(v).replace(",", "."))
        return x
    except (TypeError, ValueError):
        return None


def _csv(zf: zipfile.ZipFile, nome: str):
    if nome not in zf.namelist():
        return []
    with zf.open(nome) as fh:
        return list(csv.DictReader(io.TextIOWrapper(fh, encoding="latin1"), delimiter=";"))


def _ler_fii(zp: str, ano: int, por_isin: dict) -> None:
    with zipfile.ZipFile(zp) as zf:
        geral = _csv(zf, f"inf_mensal_fii_geral_{ano}.csv")
        comp = _csv(zf, f"inf_mensal_fii_complemento_{ano}.csv")
    info = {}
    for g in geral:
        k = (g["CNPJ_Fundo_Classe"], g["Data_Referencia"])
        if k not in info or int(g.get("Versao") or 1) >= int(info[k].get("Versao") or 1):
            info[k] = g
    melhor = {}
    for c in comp:
        k = (c["CNPJ_Fundo_Classe"], c["Data_Referencia"])
        if k not in melhor or int(c.get("Versao") or 1) >= int(melhor[k].get("Versao") or 1):
            melhor[k] = c
    for k, c in melhor.items():
        g = info.get(k) or {}
        isin = (g.get("Codigo_ISIN") or "").strip().upper()
        if not isin:
            continue
        por_isin.setdefault(isin, []).append({
            "tipo": "FII",
            "data": k[1],
            "cnpj": k[0],
            "nome": g.get("Nome_Fundo_Classe"),
            "segmento": g.get("Segmento_Atuacao"),
            "mandato": g.get("Mandato"),
            "gestao": g.get("Tipo_Gestao"),
            "administrador": g.get("Nome_Administrador"),
            "vp_cota": _n(c.get("Valor_Patrimonial_Cotas")),
            "patrimonio": _n(c.get("Patrimonio_Liquido")),
            "cotas": _n(c.get("Cotas_Emitidas")),
            "cotistas": _n(c.get("Total_Numero_Cotistas")),
        })


def _ler_fiagro(zp: str, am: str, por_isin: dict) -> None:
    with zipfile.ZipFile(zp) as zf:
        linhas = _csv(zf, f"inf_mensal_fiagro_{am}.csv")
    for c in linhas:
        isin = (c.get("Codigo_ISIN") or "").strip().upper()
        if not isin:
            continue
        por_isin.setdefault(isin, []).append({
            "tipo": "Fiagro",
            "data": c.get("Data_Referencia"),
            "cnpj": c.get("CNPJ_Classe"),
            "nome": c.get("Nome_Classe"),
            "segmento": "Agronegócio",
            "administrador": c.get("Nome_Administrador"),
            "gestor": c.get("Nome_Gestor"),
            "vp_cota": _n(c.get("Valor_Patrimonial_Cotas")),
            "patrimonio": _n(c.get("Patrimonio_Liquido")),
            "cotas": _n(c.get("Cotas_Emitidas")),
            "cotistas": _n(c.get("Numero_Cotistas")),
        })


def indice() -> dict[str, list[dict]]:
    """ISIN -> registros mensais (do mais velho ao mais novo) dos últimos ~2 anos de informes."""
    os.makedirs(CACHE, exist_ok=True)
    hoje = date.today()
    arquivos = []
    for ano in (hoje.year - 1, hoje.year):
        zp = os.path.join(CACHE, f"inf_mensal_fii_{ano}.zip")
        if _baixar(URL_FII.format(ano=ano), zp, None if ano < hoje.year else IDADE_MAX_DIAS):
            arquivos.append(("fii", str(ano), zp))
    for i in range(1, 14):  # Fiagro sai um arquivo por mês; o do mês corrente ainda não existe
        a, m = hoje.year, hoje.month - i
        while m <= 0:
            a, m = a - 1, m + 12
        am = f"{a}{m:02d}"
        zp = os.path.join(CACHE, f"inf_mensal_fiagro_{am}.zip")
        if _baixar(URL_FIAGRO.format(am=am), zp, None if i > 2 else IDADE_MAX_DIAS):
            arquivos.append(("fiagro", am, zp))
    chave = [(z, os.path.getmtime(z)) for _, _, z in arquivos]
    if _CACHE.get("chave") == chave:
        return _CACHE["indice"]
    por_isin: dict[str, list[dict]] = {}
    for tipo, ref, zp in arquivos:
        try:
            if tipo == "fii":
                _ler_fii(zp, int(ref), por_isin)
            else:
                _ler_fiagro(zp, ref, por_isin)
        except Exception:
            continue
    for v in por_isin.values():
        v.sort(key=lambda r: r["data"] or "")
    _CACHE.update(chave=chave, indice=por_isin)
    return por_isin


def isin_do_ticker(ticker: str) -> str | None:
    try:
        import bolsa_historica as bh
        conn = bh.conectar()
        try:
            r = conn.execute("SELECT isin FROM ticker_isin WHERE ticker = ? ORDER BY ultimo DESC LIMIT 1", (ticker.strip().upper(),)).fetchone()
        finally:
            conn.close()
        return r[0] if r else None
    except Exception:
        return None


def dados_fundo(ticker: str) -> dict:
    """Último informe do fundo + variação do valor patrimonial da cota em 12 meses."""
    isin = isin_do_ticker(ticker)
    if not isin:
        return {"ok": False, "motivo": "Papel sem ISIN na memória da B3."}
    regs = [r for r in indice().get(isin, []) if r.get("vp_cota")]
    if not regs:
        return {"ok": False, "isin": isin,
                "motivo": "A CVM não publicou o ISIN deste fundo no informe mensal, então não dá para ligar o papel ao fundo com segurança."}
    ult = regs[-1]
    alvo = f"{int(ult['data'][:4]) - 1}{ult['data'][4:]}"
    antes = next((r for r in reversed(regs) if r["data"] <= alvo), None)
    var_vp = (ult["vp_cota"] / antes["vp_cota"] - 1) * 100 if antes and antes["vp_cota"] else None
    return {"ok": True, "isin": isin, **ult, "vp_cota_12m_antes": antes["vp_cota"] if antes else None,
            "data_12m_antes": antes["data"] if antes else None, "variacao_vp_12m_pct": round(var_vp, 2) if var_vp is not None else None,
            "fonte": f"Informe mensal {ult['tipo']} da CVM ({ult['data'][:7]})"}
