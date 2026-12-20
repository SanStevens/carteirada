import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

from db import conectar, agora_iso, get_config, set_config
from noticias_nlp import (classificar_noticia_contextual, normalizar_titulo_dedup, extrair_fonte_original,
                          secao_noticia, noticia_fora_do_assunto)
from regras_ir import TICKER_B3

BRT = timezone(timedelta(hours=-3))
HEADERS = {"User-Agent": "Mozilla/5.0"}

TEMAS_REGRAS = {
    "guerra": r"\b(guerra|conflito|m[ií]ssil|ataque|oriente m[eé]dio|ucr[aâ]nia|r[uú]ssia|israel|ir[aã]|otan|tens[aã]o geopol[ií]tica)\b",
    "petroleo": r"\b(petr[oó]leo|brent|opep|opec|barril|combust[ií]vel|petrobras)\b",
    "juros": r"\b(selic|juros|copom|fed\b|banco central|taxa b[aá]sica|tesouro|di futuro)\b",
    "dolar": r"\b(d[oó]lar|c[aâ]mbio|moeda americana|ptax)\b",
    "inflacao": r"\b(infla[cç][aã]o|ipca|igp-m|cpi|pre[cç]os)\b",
    "china": r"\b(china|pequim|min[eé]rio|ferro|commodit)\b",
    "fiscal": r"\b(fiscal|arcabou[cç]o|d[ií]vida p[uú]blica|or[cç]amento|imposto|tribut)\b",
    "dividendos": r"\b(dividendo|jcp|provento|rendimento|distribui[cç][aã]o)\b",
    "credito": r"\b(inadimpl|calote|recupera[cç][aã]o judicial|cra\b|cri\b|deb[eê]nture)\b",
}


def _get_json(url: str, timeout: int = 10, data: bytes | None = None, extra_headers: dict | None = None) -> dict | list:
    h = {**HEADERS, **(extra_headers or {})}
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_text(url: str, timeout: int = 10) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _eh_ativo_b3(ticker: str, classe: str) -> bool:
    t = ticker.strip().upper()
    if classe in ("acao_br", "fii", "etf"):
        return True
    return classe == "exterior" and bool(re.fullmatch(TICKER_B3, t))


def buscar_b3_oficial(ticker: str) -> dict | None:
    """Endpoint publico da propria B3 (atraso oficial ~15 min, sem chave)."""
    tk = ticker.strip().upper()
    url = f"https://cotacao.b3.com.br/mds/api/v1/instrumentQuotation/{urllib.parse.quote(tk)}"
    try:
        d = _get_json(url, timeout=8)
        trad = (d.get("Trad") or [None])[0]
        if not trad:
            return None
        qtn = trad.get("scty", {}).get("SctyQtn", {})
        price = qtn.get("curPrc")
        if price is None:
            return None
        var = qtn.get("prcFlcn") or 0.0
        dt_tm = (d.get("Msg") or {}).get("dtTm") or agora_iso()
        return {
            "preco": float(price),
            "variacao_pct": round(float(var), 2),
            "moeda": "BRL",
            "fonte": "B3 Oficial (atraso ~15 min)",
            "horario": f"{dt_tm} BRT",
        }
    except Exception:
        return None


def buscar_tradingview_lote(tickers: list[str]) -> dict[str, dict]:
    """1 unico POST para buscar varios ativos da B3 de uma vez (atraso ~15 min, sem 429)."""
    if not tickers:
        return {}
    syms = [f"BMFBOVESPA:{t.strip().upper()}" for t in tickers]
    body = json.dumps({
        "symbols": {"tickers": syms},
        "columns": ["close", "change", "update_mode"],
    }).encode("utf-8")
    out = {}
    try:
        d = _get_json(
            "https://scanner.tradingview.com/brazil/scan",
            timeout=8,
            data=body,
            extra_headers={"Content-Type": "application/json"},
        )
        now_brt = datetime.now(BRT).strftime("%d/%m/%Y %H:%M BRT")
        for row in d.get("data") or []:
            tk = row.get("s", "").split(":")[-1].upper()
            vals = row.get("d") or []
            if len(vals) >= 2 and vals[0] is not None:
                out[tk] = {
                    "preco": float(vals[0]),
                    "variacao_pct": round(float(vals[1] or 0.0), 2),
                    "moeda": "BRL",
                    "fonte": "TradingView B3 (atraso ~15 min)",
                    "horario": now_brt,
                }
    except Exception:
        pass
    return out


def buscar_tradingview_eua(ticker: str) -> dict | None:
    """Busca acoes/ETFs dos EUA via TradingView scanner (sem chave, sem 429 do Yahoo)."""
    tk = ticker.strip().upper()
    for bolsa in ("NASDAQ", "NYSE", "AMEX"):
        body = json.dumps({
            "symbols": {"tickers": [f"{bolsa}:{tk}"]},
            "columns": ["close", "change"],
        }).encode("utf-8")
        try:
            d = _get_json(
                "https://scanner.tradingview.com/america/scan",
                timeout=8,
                data=body,
                extra_headers={"Content-Type": "application/json"},
            )
            rows = d.get("data") or []
            if rows and rows[0].get("d") and rows[0]["d"][0] is not None:
                vals = rows[0]["d"]
                return {
                    "preco": float(vals[0]),
                    "variacao_pct": round(float(vals[1] or 0.0), 2),
                    "moeda": "USD",
                    "fonte": f"TradingView {bolsa} (público)",
                    "horario": datetime.now(BRT).strftime("%d/%m/%Y %H:%M BRT"),
                }
        except Exception:
            continue
    return None


def buscar_binance_cripto(ticker: str) -> dict | None:
    """Preco de cripto em TEMPO REAL direto da Binance (sem chave)."""
    tk = ticker.strip().upper().replace("-USD", "").replace("-BRL", "")
    for par, moeda in ((f"{tk}BRL", "BRL"), (f"{tk}USDT", "USD")):
        try:
            d = _get_json(f"https://api.binance.com/api/v3/ticker/24hr?symbol={urllib.parse.quote(par)}", timeout=6)
            price = d.get("lastPrice")
            if price is not None:
                return {
                    "preco": float(price),
                    "variacao_pct": round(float(d.get("priceChangePercent") or 0.0), 2),
                    "moeda": moeda,
                    "fonte": "Binance (tempo real)",
                    "horario": datetime.now(BRT).strftime("%d/%m/%Y %H:%M:%S BRT"),
                }
        except Exception:
            continue
    return None


def buscar_yahoo(symbol: str) -> dict | None:
    """Fallback publico Yahoo Finance (tenta query2 e query1 com timeout curto)."""
    for host in ("query2.finance.yahoo.com", "query1.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/{urllib.parse.quote(symbol)}?range=5d&interval=1d"
        try:
            data = _get_json(url, timeout=5)
            res = data["chart"]["result"][0]
            meta = res["meta"]
            price = meta.get("regularMarketPrice")
            prev = meta.get("previousClose") or meta.get("chartPreviousClose")
            var_pct = ((price - prev) / prev * 100.0) if (price and prev) else 0.0
            ts = meta.get("regularMarketTime")
            horario = (
                datetime.fromtimestamp(ts, tz=BRT).strftime("%d/%m/%Y %H:%M BRT")
                if ts
                else agora_iso()
            )
            return {
                "preco": float(price) if price is not None else None,
                "variacao_pct": round(var_pct, 2),
                "moeda": meta.get("currency", "BRL"),
                "fonte": "Yahoo Finance (público)",
                "horario": horario,
            }
        except Exception:
            continue
    return None


def buscar_brapi(ticker: str, token: str) -> dict | None:
    if not token:
        return None
    url = f"https://brapi.dev/api/quote/{urllib.parse.quote(ticker)}?token={urllib.parse.quote(token)}"
    try:
        data = _get_json(url, timeout=10)
        item = (data.get("results") or [None])[0]
        if not item or item.get("regularMarketPrice") is None:
            return None
        return {
            "preco": float(item["regularMarketPrice"]),
            "fonte": "Sua API (brapi.dev)",
            "horario": item.get("regularMarketTime") or agora_iso(),
        }
    except Exception:
        return None


def em_pregao(agora=None) -> bool:
    """B3 negociando agora (pré-abertura, pregão ou after-market), pelo calendário publicado para o dia: feriado,
    pregão reduzido e mudança de horário vêm da fonte. Sem calendário, cai numa janela larga (10h–18h30, dias úteis)
    só para não parar de buscar preço."""
    from datetime import datetime, timedelta, timezone
    if agora is None:
        try:
            from preco import estado_mercado
            est = estado_mercado("b3")
            if est != "não confirmado":
                return est in ("aberto", "pré-abertura", "leilão de abertura", "leilão de fechamento", "pós-fechamento", "after-market")
        except Exception:
            pass
    agora = agora or datetime.now(timezone(timedelta(hours=-3)))
    return agora.weekday() < 5 and (10, 0) <= (agora.hour, agora.minute) <= (18, 30)


def atualizar_cotacoes_pregao() -> dict:
    """Durante o pregão, preço da B3 a cada minuto para os papéis da carteira (cotação com 15 min de atraso).

    Só grava quando o preço muda: é isso que faz a tela de início e a carteira se atualizarem sozinhas.
    """
    if not em_pregao():
        return {"ok": True, "pulado": "fora do pregão"}
    from pregao_ao_vivo import consultar_cotacao
    with conectar() as conn:
        ativos = conn.execute("SELECT DISTINCT ticker, classe FROM ativos WHERE classe != 'renda_fixa'").fetchall()
        atuais = {r["ticker"]: r["preco_publico"] for r in conn.execute("SELECT ticker, preco_publico FROM cotacoes")}
    mudaram, falhas = [], []
    for r in ativos:
        tk = r["ticker"].upper()
        if not _eh_ativo_b3(tk, r["classe"]):
            continue
        try:
            q = consultar_cotacao(tk)
        except Exception:
            q = None
        if not q or not q.get("ultimo"):
            falhas.append(tk)
            continue
        if atuais.get(tk) is not None and abs(float(atuais[tk]) - q["ultimo"]) < 1e-9:
            continue
        mudaram.append((tk, q))
    if mudaram:
        now = agora_iso()
        with conectar() as conn:
            for tk, q in mudaram:
                conn.execute(
                    """INSERT INTO cotacoes (ticker, preco_publico, variacao_pct, moeda, fonte_publica, horario_publico, atualizado_em)
                       VALUES (?, ?, ?, 'BRL', 'B3 (atraso ~15 min)', ?, ?)
                       ON CONFLICT(ticker) DO UPDATE SET preco_publico = excluded.preco_publico,
                           variacao_pct = COALESCE(excluded.variacao_pct, cotacoes.variacao_pct),
                           fonte_publica = excluded.fonte_publica, horario_publico = excluded.horario_publico,
                           atualizado_em = excluded.atualizado_em""",
                    (tk, q["ultimo"], q.get("variacao_pct"), f"{q['data'][8:10]}/{q['data'][5:7]}/{q['data'][:4]} {q['hora_dado'][:5]} BRT", now))
    return {"ok": True, "atualizados": len(mudaram), "falhas": falhas}


def atualizar_cotacoes_cripto() -> dict:
    """Só cripto, direto da Binance (tempo real), gravando apenas o que mudou: roda a cada 20 s."""
    with conectar() as conn:
        ativos = [r["ticker"].upper() for r in conn.execute("SELECT DISTINCT ticker FROM ativos WHERE classe = 'cripto'")]
        atuais = {r["ticker"]: r["preco_publico"] for r in conn.execute("SELECT ticker, preco_publico FROM cotacoes")}
    mudaram, falhas = [], []
    for tk in ativos:
        pub = buscar_binance_cripto(tk)
        if not pub:
            falhas.append(tk)
            continue
        if atuais.get(tk) is None or abs(float(atuais[tk]) - pub["preco"]) > 1e-12:
            mudaram.append((tk, pub))
    if mudaram:
        now = agora_iso()
        with conectar() as conn:
            for tk, pub in mudaram:
                conn.execute(
                    """INSERT INTO cotacoes (ticker, preco_publico, variacao_pct, moeda, fonte_publica, horario_publico, atualizado_em)
                       VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(ticker) DO UPDATE SET preco_publico = excluded.preco_publico, variacao_pct = excluded.variacao_pct,
                           moeda = excluded.moeda, fonte_publica = excluded.fonte_publica, horario_publico = excluded.horario_publico,
                           atualizado_em = excluded.atualizado_em""",
                    (tk, pub["preco"], pub["variacao_pct"], pub["moeda"], pub["fonte"], pub["horario"], now))
    return {"ok": True, "atualizados": len(mudaram), "falhas": falhas}


def atualizar_cotacoes() -> dict:
    brapi_token = get_config("brapi_token", "").strip()
    with conectar() as conn:
        ativos = conn.execute(
            "SELECT DISTINCT ticker, classe FROM ativos WHERE classe != 'renda_fixa'"
        ).fetchall()

    b3_tickers = [r["ticker"].upper() for r in ativos if _eh_ativo_b3(r["ticker"], r["classe"])]
    tv_cache = buscar_tradingview_lote(b3_tickers)

    atualizados = 0
    falhas = []
    resultados = []

    for row in ativos:
        tk = row["ticker"].upper()
        cls = row["classe"]
        pub = None

        if cls == "cripto":
            pub = buscar_binance_cripto(tk) or buscar_yahoo(f"{tk}-USD")
        elif _eh_ativo_b3(tk, cls):
            pub = tv_cache.get(tk) or buscar_b3_oficial(tk) or buscar_yahoo(f"{tk}.SA")
        else:
            pub = buscar_tradingview_eua(tk) or buscar_yahoo(tk)

        api = buscar_brapi(tk, brapi_token) if (brapi_token and _eh_ativo_b3(tk, cls)) else None
        resultados.append((tk, pub, api))

    now = agora_iso()
    with conectar() as conn:
        for tk, pub, api in resultados:
            if not pub and not api:
                falhas.append(tk)
                continue
            atualizados += 1
            conn.execute(
                """
                INSERT INTO cotacoes (
                    ticker, preco_publico, variacao_pct, moeda, fonte_publica, horario_publico,
                    preco_api, fonte_api, horario_api, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    preco_publico = COALESCE(excluded.preco_publico, cotacoes.preco_publico),
                    variacao_pct = COALESCE(excluded.variacao_pct, cotacoes.variacao_pct),
                    moeda = COALESCE(excluded.moeda, cotacoes.moeda),
                    fonte_publica = CASE WHEN excluded.fonte_publica != '' THEN excluded.fonte_publica ELSE cotacoes.fonte_publica END,
                    horario_publico = CASE WHEN excluded.horario_publico != '' THEN excluded.horario_publico ELSE cotacoes.horario_publico END,
                    preco_api = COALESCE(excluded.preco_api, cotacoes.preco_api),
                    fonte_api = CASE WHEN excluded.fonte_api != '' THEN excluded.fonte_api ELSE cotacoes.fonte_api END,
                    horario_api = CASE WHEN excluded.horario_api != '' THEN excluded.horario_api ELSE cotacoes.horario_api END,
                    atualizado_em = excluded.atualizado_em
                """,
                (
                    tk,
                    pub["preco"] if pub else None,
                    pub["variacao_pct"] if pub else None,
                    pub["moeda"] if pub else "BRL",
                    pub["fonte"] if pub else "",
                    pub["horario"] if pub else "",
                    api["preco"] if api else None,
                    api["fonte"] if api else "",
                    api["horario"] if api else "",
                    now,
                ),
            )
    return {"atualizados": atualizados, "falhas": falhas, "em": now}


def _buscar_bcb_serie(serie: int) -> tuple[float | None, str]:
    url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados/ultimos/1?formato=json"
    try:
        arr = _get_json(url, timeout=10)
        if arr:
            return float(arr[-1]["valor"]), arr[-1]["data"]
    except Exception:
        pass
    return None, ""


def atualizar_macro() -> dict:
    now = agora_iso()
    itens = []

    def _selic():
        v, dt = _buscar_bcb_serie(432)
        return ("selic", "Selic Meta", v, "% a.a.", None, "Banco Central (SGS 432)", dt) if v is not None else None

    def _ipca():
        v, dt = _buscar_bcb_serie(13522)
        return ("ipca_12m", "IPCA 12m", v, "%", None, "Banco Central (SGS 13522)", dt) if v is not None else None

    def _usd():
        try:
            d = _get_json("https://economia.awesomeapi.com.br/json/last/USD-BRL", timeout=5)
            u = d["USDBRL"]
            return ("usd_brl", "Dólar (USD/BRL)", float(u["bid"]), "R$", round(float(u["pctChange"]), 2), "AwesomeAPI (tempo real)", u["create_date"])
        except Exception:
            r = buscar_yahoo("USDBRL=X")
            return ("usd_brl", "Dólar (USD/BRL)", r["preco"], "R$", r["variacao_pct"], r["fonte"], r["horario"]) if (r and r["preco"] is not None) else None

    def _tv_macro(mercado, sym, chave, rotulo, un):
        body = json.dumps({"symbols": {"tickers": [sym]}, "columns": ["close", "change"]}).encode("utf-8")
        try:
            d = _get_json(
                f"https://scanner.tradingview.com/{mercado}/scan",
                timeout=6,
                data=body,
                extra_headers={"Content-Type": "application/json"},
            )
            rows = d.get("data") or []
            if rows and rows[0].get("d") and rows[0]["d"][0] is not None:
                vals = rows[0]["d"]
                return (chave, rotulo, float(vals[0]), un, round(float(vals[1] or 0.0), 2), "TradingView (público)", datetime.now(BRT).strftime("%d/%m/%Y %H:%M BRT"))
        except Exception:
            pass
        return None

    tarefas = [
        _selic,
        _ipca,
        _usd,
        lambda: _tv_macro("brazil", "BMFBOVESPA:IBOV", "ibov", "Ibovespa", "pts"),
        lambda: _tv_macro("america", "SP:SPX", "sp500", "S&P 500", "pts"),
        lambda: _tv_macro("cfd", "TVC:UKOIL", "brent", "Petróleo Brent", "US$"),
    ]
    with ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(lambda fn: fn(), tarefas):
            if res:
                itens.append(res)

    with conectar() as conn:
        for chave, rotulo, valor, un, var_pct, fonte, horario in itens:
            conn.execute(
                """
                INSERT INTO macro (chave, rotulo, valor, unidade, variacao_pct, fonte, horario, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chave) DO UPDATE SET
                    valor = excluded.valor,
                    variacao_pct = excluded.variacao_pct,
                    fonte = excluded.fonte,
                    horario = excluded.horario,
                    atualizado_em = excluded.atualizado_em
                """,
                (chave, rotulo, valor, un, var_pct, fonte, horario, now),
            )
    return {"macro_atualizados": len(itens), "em": now}


_CACHE_CANDLES: dict[tuple[str, str], tuple[float, dict]] = {}


def _candles_binance(tk: str, periodo: str) -> dict | None:
    mapa = {"1d": ("15m", 48), "7d": ("2h", 60), "1m": ("1d", 30), "3m": ("1d", 75), "1y": ("1w", 52)}
    itv, lim = mapa.get(periodo, ("1d", 60))
    for par, moeda in ((f"{tk}BRL", "BRL"), (f"{tk}USDT", "USD")):
        try:
            arr = _get_json(f"https://api.binance.com/api/v3/klines?symbol={par}&interval={itv}&limit={lim}", timeout=6)
            candles = []
            for k in arr:
                dt = datetime.fromtimestamp(k[0] / 1000.0, tz=BRT)
                lbl = dt.strftime("%d/%m %H:%M") if periodo in ("1d", "7d") else dt.strftime("%d %b")
                candles.append({
                    "t": lbl,
                    "full": dt.strftime("%d/%m/%Y %H:%M") if periodo in ("1d", "7d") else dt.strftime("%d/%m/%Y"),
                    "o": round(float(k[1]), 2),
                    "h": round(float(k[2]), 2),
                    "l": round(float(k[3]), 2),
                    "c": round(float(k[4]), 2),
                    "v": int(float(k[5])),
                })
            if candles:
                return {
                    "ok": True,
                    "ticker": tk,
                    "periodo": periodo,
                    "moeda": moeda,
                    "preco": candles[-1]["c"],
                    "high": max(x["h"] for x in candles[-20:]),
                    "low": min(x["l"] for x in candles[-20:]),
                    "volume": candles[-1]["v"],
                    "candles": candles,
                }
        except Exception:
            continue
    return None


def buscar_candles(ticker: str, periodo: str = "3m") -> dict:
    """Retorna candles OHLCV reais (Binance p/ cripto, Yahoo c/ cache SQLite p/ acoes/IBOV)."""
    tk = (ticker or "PETR4").strip().upper()
    mapa = {
        "1d": ("1d", "5m"),
        "7d": ("5d", "30m"),
        "1m": ("1mo", "1d"),
        "3m": ("3mo", "1d"),
        "1y": ("1y", "1wk"),
    }
    rng, itv = mapa.get(periodo, ("3mo", "1d"))
    key = (tk, periodo)
    agora = time.time()
    if key in _CACHE_CANDLES and (agora - _CACHE_CANDLES[key][0] < 180):
        return _CACHE_CANDLES[key][1]

    if tk in ("BTC", "ETH", "SOL", "BNB", "XRP"):
        bc = _candles_binance(tk, periodo)
        if bc:
            _CACHE_CANDLES[key] = (agora, bc)
            return bc

    if tk in ("IBOV", "^BVSP"):
        sym = "^BVSP"
    elif re.fullmatch(TICKER_B3, tk):
        sym = f"{tk}.SA"
    else:
        sym = tk

    cache_db_key = f"candles_{tk}_{periodo}"
    for host in ("query2.finance.yahoo.com", "query1.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/{urllib.parse.quote(sym)}?range={rng}&interval={itv}"
        try:
            data = _get_json(url, timeout=8)
            res = data["chart"]["result"][0]
            meta = res.get("meta") or {}
            ts_list = res.get("timestamp") or []
            q = (res.get("indicators", {}).get("quote") or [{}])[0]
            opens, highs, lows, closes, vols = q.get("open") or [], q.get("high") or [], q.get("low") or [], q.get("close") or [], q.get("volume") or []
            candles = []
            for t, o, h, l, c, v in zip(ts_list, opens, highs, lows, closes, vols):
                if None in (o, h, l, c):
                    continue
                dt = datetime.fromtimestamp(t, tz=BRT)
                lbl = dt.strftime("%d/%m %H:%M") if periodo in ("1d", "7d") else dt.strftime("%d %b")
                candles.append({
                    "t": lbl,
                    "full": dt.strftime("%d/%m/%Y %H:%M") if periodo in ("1d", "7d") else dt.strftime("%d/%m/%Y"),
                    "o": round(float(o), 2),
                    "h": round(float(h), 2),
                    "l": round(float(l), 2),
                    "c": round(float(c), 2),
                    "v": int(v or 0),
                })
            if candles:
                payload = {
                    "ok": True,
                    "ticker": tk,
                    "periodo": periodo,
                    "moeda": meta.get("currency", "BRL"),
                    "preco": round(float(meta.get("regularMarketPrice") or candles[-1]["c"]), 2),
                    "high": max(x["h"] for x in candles[-20:]),
                    "low": min(x["l"] for x in candles[-20:]),
                    "volume": candles[-1]["v"],
                    "candles": candles[-75:],
                }
                _CACHE_CANDLES[key] = (agora, payload)
                set_config(cache_db_key, json.dumps(payload, ensure_ascii=False))
                return payload
        except Exception:
            time.sleep(0.4)
            continue

    # Fallback: ultimo cache persistido no SQLite
    saved = get_config(cache_db_key, "")
    if saved:
        try:
            return json.loads(saved)
        except Exception:
            pass
    return {"ok": False, "ticker": tk, "candles": [], "erro": "Sem dados OHLC no momento."}


def atualizar_serie_historica() -> dict:
    """Busca historico real do Ibovespa (1mo, 3mo, 6mo, 1y) para o grafico de area do dashboard."""
    periodos = [("1m", "1mo", "1d"), ("3m", "3mo", "1wk"), ("6m", "6mo", "1wk"), ("1y", "1y", "1wk")]
    series = {}

    for chave, rng, itv in periodos:
        url = f"https://query2.finance.yahoo.com/v8/finance/chart/%5EBVSP?range={rng}&interval={itv}"
        try:
            data = _get_json(url, timeout=10)
            res = data["chart"]["result"][0]
            ts_list = res.get("timestamp") or []
            closes = (res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
            pts = []
            for t, c in zip(ts_list, closes):
                if c is None:
                    continue
                dt = datetime.fromtimestamp(t, tz=BRT)
                pts.append({"label": dt.strftime("%d %b, %Y"), "short": dt.strftime("%d/%m"), "ibov": round(float(c), 2)})
            if pts:
                series[chave] = pts
        except Exception:
            continue

    if series:
        set_config("serie_ibov_json", json.dumps(series, ensure_ascii=False))
    return {"series_periodos": list(series.keys())}


def _classificar_temas(titulo: str) -> list[str]:
    low = titulo.lower()
    return [tema for tema, pat in TEMAS_REGRAS.items() if re.search(pat, low)]


def _norm_titulo(t: str) -> str:
    t = re.sub(r"\s*-\s*[^-]{2,40}$", "", t)
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()[:120]


def _montar_noticia(titulo, link, pub, fonte, dica, ticker, tickers_carteira, imagem="", resumo=""):
    nlp = classificar_noticia_contextual(titulo=titulo, fonte=fonte, publicado_em=pub, tickers_carteira=tickers_carteira)
    tk = ticker or (nlp["ativos_relacionados"][0] if nlp["ativos_relacionados"] else "")
    return {
        "titulo": titulo,
        "titulo_norm": normalizar_titulo_dedup(titulo),
        "link": link,
        "fonte": fonte,
        "fonte_original": fonte,
        "publicado_em": pub,
        "publicado_ts": nlp["publicado_ts"],
        "publicado_iso_brt": nlp["publicado_iso_brt"],
        "categoria": secao_noticia(titulo, dica, tk),
        "ticker": tk,
        "temas": nlp["temas"],
        "evento_tipo": nlp["evento_tipo"],
        "direcao": nlp["direcao"],
        "novidade_score": nlp["novidade_score"],
        "entidades": nlp["entidades"],
        "imagem": imagem,
        "resumo": resumo,
    }


def _ler_rss(query: str, categoria: str, ticker: str = "", limite: int = 8, tickers_carteira: list[str] | None = None) -> list[dict]:
    """Busca do Google Notícias: cobre qualquer assunto e papel, mas não traz foto nem resumo."""
    url = (
        "https://news.google.com/rss/search?"
        + urllib.parse.urlencode({"q": query, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"})
    )
    out = []
    try:
        xml_txt = _get_text(url, timeout=10)
        root = ET.fromstring(xml_txt)
        for item in root.findall(".//item")[:limite]:
            titulo = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            src_el = item.find("source")
            fonte_rss = (src_el.text or "").strip() if src_el is not None else "Google News RSS"
            if not titulo or not link or noticia_fora_do_assunto(titulo):
                continue
            out.append(_montar_noticia(titulo, link, pub, extrair_fonte_original(titulo, fonte_rss), categoria, ticker, tickers_carteira))
    except Exception:
        pass
    return out


# Portais com RSS aberto que mandam a foto e o resumo junto. (fonte, editoria usada como dica, endereço, limite)
FEEDS_COM_FOTO = [
    ("G1", "brasil", "https://g1.globo.com/rss/g1/economia/", 30),
    ("G1", "mundo", "https://g1.globo.com/rss/g1/mundo/", 14),
    ("Agência Brasil", "brasil", "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml", 10),
    ("Agência Brasil", "politica", "https://agenciabrasil.ebc.com.br/rss/politica/feed.xml", 10),
    ("Agência Brasil", "mundo", "https://agenciabrasil.ebc.com.br/rss/internacional/feed.xml", 10),
    ("InfoMoney", "brasil", "https://www.infomoney.com.br/feed/", 10),
]
_RE_IMG = re.compile(r"""https://[^"'<>\s]+?\.(?:jpe?g|png|webp)(?:\?[^"'<>\s]*)?""", re.I)
_RE_TAG = re.compile(r"<[^>]+>")


class _SoTexto(__import__("html.parser").parser.HTMLParser):
    """Tira o texto de um trecho de HTML sem se perder em atributo que tem '>' dentro (legenda de foto)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self._pular = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("figcaption", "script", "style"):
            self._pular += 1
    def handle_endtag(self, tag):
        if tag in ("figcaption", "script", "style") and self._pular:
            self._pular -= 1
    def handle_data(self, data):
        if not self._pular:
            self.partes.append(data)


def _texto_limpo(html_txt: str, limite: int = 180) -> str:
    import html as _html
    bruto = html_txt or ""
    if "&lt;" in bruto:   # HTML escapado dentro do XML
        bruto = _html.unescape(bruto)
    leitor = _SoTexto()
    try:
        leitor.feed(bruto)
        leitor.close()
        t = " ".join(leitor.partes)
    except Exception:
        t = _RE_TAG.sub(" ", bruto)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s*The post .{0,300}? appeared first on .{0,60}$", "", t).strip()   # assinatura automática do feed
    if len(t) <= limite:
        return t
    corte = t[:limite].rsplit(" ", 1)[0].rstrip(",;:. ")
    return corte + "…"


# Política e mundo só entram quando mexem com dinheiro: orçamento, imposto, juros, estatal, tarifa, guerra...
_RE_MEXE_COM_MERCADO = re.compile(
    r"\b(or[cç]ament|impost|tribut|fiscal|juro|selic|infla[cç]|pib\b|econom|fazenda|gasto|d[ií]vida|d[eé]ficit|"
    r"super[aá]vit|tarifa|emenda|sal[aá]rio m[ií]nimo|estatal|estatais|petrobras|eletrobras|banco|privatiz|"
    r"d[oó]lar|c[aâ]mbio|bolsa|mercado|investiment|reforma|previd[eê]ncia|bndes|subs[ií]dio|export|import|"
    r"com[eé]rcio|san[cç][oõ]es|petr[oó]leo|combust[ií]vel|energia|agro|safra|ind[uú]stria|emprego|desemprego|"
    r"cr[eé]dito|fed\b|recess|crise)", re.I)


def _ler_feed(fonte: str, dica: str, url: str, limite: int = 10, tickers_carteira: list[str] | None = None) -> list[dict]:
    """Lê o RSS de um portal: título, link, data, foto de destaque e um resumo curto."""
    import html as _html
    out = []
    try:
        xml_txt = _get_text(url, timeout=12)
        root = ET.fromstring(xml_txt)
        for item in root.findall(".//item")[:limite]:
            titulo = _texto_limpo(item.findtext("title") or "", 300)
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            if not titulo or not link.startswith("https://") or noticia_fora_do_assunto(titulo):
                continue
            imagem = (item.findtext("imagem-destaque") or "").strip()
            if not imagem:
                for el in item.iter():
                    if el.tag.endswith("}content") or el.tag.endswith("}thumbnail") or el.tag == "enclosure":
                        u = (el.get("url") or "").strip()
                        if u.startswith("https://"):
                            imagem = u
                            break
            desc = item.findtext("description") or ""
            if not imagem:
                m = _RE_IMG.search(_html.unescape(desc))
                imagem = m.group(0) if m else ""
            if not imagem.startswith("https://"):
                imagem = ""
            sub = ""
            for el in item:
                if el.tag.endswith("}subtitle"):
                    sub = el.text or ""
            n = _montar_noticia(titulo, link, pub, fonte, dica, "", tickers_carteira,
                                imagem=imagem[:600], resumo=_texto_limpo(sub or desc))
            if n["categoria"] in ("politica", "mundo") and not n["temas"] and not _RE_MEXE_COM_MERCADO.search(titulo + " " + n["resumo"]):
                continue   # política ou mundo sem efeito no bolso fica de fora
            out.append(n)
    except Exception:
        pass
    return out


def atualizar_noticias(db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        ativos = conn.execute(
            "SELECT DISTINCT ticker FROM ativos WHERE classe != 'renda_fixa' LIMIT 8"
        ).fetchall()
    tickers_cart = [r["ticker"].upper() for r in ativos]

    # "when:3d" pede ao Google só o que saiu nos últimos três dias (sem isso vinham matérias de semanas atrás)
    buscas = [
        ("bolsa de valores OR selic OR dólar OR petróleo OR guerra economia when:3d", "mundo", "", 10, tickers_cart),
        ("mercado financeiro Brasil B3 Ibovespa Copom when:3d", "brasil", "", 8, tickers_cart),
        ("governo OR Congresso OR Fazenda economia impostos orçamento when:3d", "politica", "", 8, tickers_cart),
    ]
    for tk in tickers_cart[:6]:
        buscas.append((f"{tk} B3 OR ações OR dividendo OR fundo", "ativo", tk, 4, tickers_cart))

    # os portais entram primeiro: quando a mesma matéria vem pelos dois caminhos, fica a versão com foto
    coletadas = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        feeds = list(ex.map(lambda f: _ler_feed(f[0], f[1], f[2], f[3], tickers_cart), FEEDS_COM_FOTO))
        google = list(ex.map(lambda t: _ler_rss(*t), buscas))
    for lote in feeds + google:
        coletadas.extend(lote)

    now = agora_iso()
    novas = 0
    republicacoes = 0
    with conectar(db_path) as conn:
        vistos_norm = {
            r["titulo_norm"] for r in conn.execute("SELECT titulo_norm FROM noticias").fetchall()
        }
        for n in coletadas:
            is_rep = 1 if n["titulo_norm"] in vistos_norm else 0
            if is_rep:
                republicacoes += 1
                if n["imagem"]:  # a matéria já estava guardada sem foto: completa
                    conn.execute(
                        "UPDATE noticias SET imagem = ?, resumo = ? WHERE titulo_norm = ? AND COALESCE(imagem, '') = ''",
                        (n["imagem"], n["resumo"], n["titulo_norm"]),
                    )
                continue
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO noticias (
                    titulo, titulo_norm, link, fonte, publicado_em, categoria, ticker, temas, coletado_em,
                    publicado_ts, publicado_iso_brt, evento_tipo, direcao, novidade_score, entidades,
                    is_republicacao, fonte_original, imagem, resumo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    n["titulo"],
                    n["titulo_norm"],
                    n["link"],
                    n["fonte"],
                    n["publicado_em"],
                    n["categoria"],
                    n["ticker"],
                    json.dumps(n["temas"], ensure_ascii=False),
                    now,
                    n["publicado_ts"],
                    n["publicado_iso_brt"],
                    n["evento_tipo"],
                    n["direcao"],
                    n["novidade_score"],
                    json.dumps(n["entidades"], ensure_ascii=False),
                    is_rep,
                    n["fonte_original"],
                    n["imagem"],
                    n["resumo"],
                ),
            )
            if cur.rowcount > 0:
                novas += 1
                vistos_norm.add(n["titulo_norm"])
        # o que já estava guardado pela regra antiga (seção = busca que trouxe) passa pela regra nova
        for r in conn.execute("SELECT id, titulo, categoria, ticker FROM noticias WHERE COALESCE(imagem, '') = ''").fetchall():
            sec = secao_noticia(r["titulo"], "", r["ticker"] or "")
            if sec != r["categoria"]:
                conn.execute("UPDATE noticias SET categoria = ? WHERE id = ?", (sec, r["id"]))
        # guarda as 80 mais novas de cada seção, para nenhuma seção sumir quando outra tem mais volume
        conn.execute(
            """
            DELETE FROM noticias WHERE id NOT IN (
                SELECT id FROM (
                    SELECT id, ROW_NUMBER() OVER (PARTITION BY categoria ORDER BY publicado_ts DESC, id DESC) AS pos FROM noticias
                ) WHERE pos <= 80
            )
            """
        )
        por_secao = {r[0]: r[1] for r in conn.execute("SELECT categoria, COUNT(*) FROM noticias GROUP BY 1").fetchall()}
    return {"noticias_novas": novas, "republicacoes_ignoradas": republicacoes, "total_lidas": len(coletadas), "por_secao": por_secao, "em": now}


def atualizar_tudo(incluir_historicos: bool = True) -> dict:
    from fundamentos import atualizar_fundamentos
    from dados import atualizar_historicos_carteira_e_fatores

    with ThreadPoolExecutor(max_workers=4) as ex:
        fc = ex.submit(atualizar_cotacoes)
        fm = ex.submit(atualizar_macro)
        ff = ex.submit(atualizar_fundamentos)
        fn = ex.submit(atualizar_noticias)
        c, m, f, n = fc.result(), fm.result(), ff.result(), fn.result()

    # Usa sempre a politica centralizada de historico (incremental / cache / 10y quando vazio)
    h = atualizar_historicos_carteira_e_fatores(range_str="10y") if incluir_historicos else {"historicos_ativos": "ignorado"}
    return {**c, **m, **f, **h, **n}


def buscar_cotacao_yahoo_com_dividendos(ticker: str) -> dict | None:
    """Consulta preço atual e soma de dividendos pagos nos últimos 12 meses no Yahoo Finance (.SA)."""
    tk = ticker.strip().upper()
    sym = tk if (tk.endswith(".SA") or "." in tk or tk.startswith("^")) else f"{tk}.SA"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=1y&events=div"
    try:
        d = _get_json(url, timeout=8)
        res = (d.get("chart") or {}).get("result") or []
        if not res:
            return None
        meta = res[0].get("meta") or {}
        preco = meta.get("regularMarketPrice")
        divs = ((res[0].get("events") or {}).get("dividends") or {}).values()
        dpa_12m = sum(float(ev.get("amount") or 0.0) for ev in divs)
        return {
            "ticker": tk,
            "preco": float(preco) if preco else None,
            "dpa_12m": round(dpa_12m, 4),
            "fonte": "Yahoo Finance B3",
        }
    except Exception:
        return None
