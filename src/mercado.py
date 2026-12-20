import json
import math
import re
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from regras_ir import TICKER_B3

BRT = timezone(timedelta(hours=-3))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Content-Type": "application/json",
}

_CACHE = {"ts": 0.0, "data": None}
CACHE_TTL = 300  # 5 minutos


def _classificar(ticker: str, tipo_tv: str, desc: str) -> str:
    t = ticker.upper()
    dl = (desc or "").lower()
    if t.endswith("34") or t.endswith("35") or t.endswith("39"):
        return "exterior"
    if tipo_tv == "fund" or (t.endswith("11") and any(w in dl for w in ("fii", "fiagro", "fundo", "imob", "receb", "log"))):
        return "fii"
    return "acao_br"


def listar_mercado_b3(force: bool = False, limite: int = 600) -> dict:
    agora = time.time()
    if not force and _CACHE["data"] is not None and (agora - _CACHE["ts"] < CACHE_TTL):
        return _CACHE["data"]

    body = json.dumps({
        "filter": [{"left": "close", "operation": "nempty"}],
        "options": {"lang": "pt"},
        "markets": ["brazil"],
        "symbols": {"query": {"types": ["stock", "fund"]}, "tickers": []},
        "columns": [
            "name",
            "description",
            "type",
            "sector",
            "close",
            "change",
            "volume",
            "market_cap_basic",
            "price_earnings_ttm",
            "price_book_fq",
            "return_on_equity",
            "return_on_invested_capital",
            "earnings_per_share_basic_ttm",
        ],
        "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
        "range": [0, limite],
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://scanner.tradingview.com/brazil/scan",
        data=body,
        headers=HEADERS,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=14) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    itens = []
    for row in raw.get("data") or []:
        d = row.get("d") or []
        if len(d) < 13 or not d[0] or d[4] is None:
            continue
        tk = str(d[0]).upper()
        # Ignora fracionarios terminados em F
        if re.fullmatch(rf"{TICKER_B3}F", tk):
            continue
        desc = str(d[1] or tk)
        tipo_tv = str(d[2] or "stock")
        setor = str(d[3] or "Geral")
        preco = float(d[4])
        var_pct = round(float(d[5]), 2) if d[5] is not None else 0.0
        vol = float(d[6]) if d[6] is not None else 0.0
        mcap = float(d[7]) if d[7] is not None else None
        pl = round(float(d[8]), 1) if d[8] is not None else None
        pvp = round(float(d[9]), 2) if d[9] is not None else None
        roe = round(float(d[10]), 1) if d[10] is not None else None
        roic = round(float(d[11]), 1) if d[11] is not None else None
        lpa = float(d[12]) if d[12] is not None else None

        vpa = (preco / pvp) if (pvp and pvp > 0) else None
        graham_vi = None
        graham_margem = None
        if lpa and lpa > 0 and vpa and vpa > 0:
            graham_vi = round(math.sqrt(22.5 * lpa * vpa), 2)
            graham_margem = round((graham_vi - preco) / graham_vi * 100.0, 1)

        itens.append({
            "ticker": tk,
            "nome": desc,
            "classe": _classificar(tk, tipo_tv, desc),
            "tipo_tv": tipo_tv,
            "setor": setor,
            "preco": round(preco, 2),
            "variacao_pct": var_pct,
            "volume": int(vol),
            "market_cap": mcap,
            "pl": pl,
            "pvp": pvp,
            "roe": roe,
            "roic": roic,
            "graham_vi": graham_vi,
            "graham_margem_pct": graham_margem,
        })

    payload = {
        "ok": True,
        "total_b3": raw.get("totalCount", len(itens)),
        "retornados": len(itens),
        "fonte": "TradingView B3 (atraso ~15 min)",
        "atualizado_em": datetime.now(BRT).strftime("%d/%m/%Y %H:%M BRT"),
        "itens": itens,
    }
    # horário do DADO, não da consulta: aberto = consulta − 15 min; fechado = último negócio do pregão
    try:
        from datetime import timedelta
        from preco import estado_mercado, sessao
        est = estado_mercado("b3")
        dado = datetime.now() - timedelta(minutes=15)
        s_ = sessao("b3")
        if est not in ("aberto", "leilão de fechamento") and s_ and s_.get("ultimo_negocio"):
            dado = min(dado, s_["ultimo_negocio"])
        payload.update(estado_mercado=est, atraso_min=15, dado_de=dado.strftime("%d/%m %H:%M"))
    except Exception:
        pass
    _CACHE["ts"] = agora
    _CACHE["data"] = payload
    return payload
