"""Histórico completo de uma empresa para a página do ativo.

Fontes (públicas, sem login):
  - TradingView scanner: demonstrações anuais (até ~20 anos) e trimestrais
    (receita, lucro, EBITDA, lucro bruto, dívida bruta, caixa livre, LPA, DPA).
  - Yahoo Finance chart: preço diário desde a listagem (fechamento ajustado por
    desdobramento e fechamento ajustado também por proventos) e proventos por data-ex.

Tudo que é calculado aqui (P/L do fim de cada ano, DY por ano, payout, margens,
CAGR) sai desses números, sem estimativa. Campo sem dado volta None.
"""
from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from db import conectar, agora_iso
from dados import http_get_json, _simbolo_yahoo

TV_URL = "https://scanner.tradingview.com/brazil/scan"

CAMPOS_ANO = {
    "ano": "fiscal_period_fy_h",
    "receita": "total_revenue_fy_h",
    "lucro": "net_income_fy_h",
    "lucro_bruto": "gross_profit_fy_h",
    "ebitda": "ebitda_fy_h",
    "divida_bruta": "total_debt_fy_h",
    "fcl": "free_cash_flow_fy_h",
    "ativo_total": "total_assets_fy_h",
    "lpa": "earnings_per_share_diluted_fy_h",
    "lpa_basico": "earnings_per_share_basic_fy_h",
    "dpa": "dps_common_stock_prim_issue_fy_h",
}
CAMPOS_TRI = {
    "receita": "total_revenue_fq_h",
    "lucro": "net_income_fq_h",
    "lucro_bruto": "gross_profit_fq_h",
    "ebitda": "ebitda_fq_h",
    "divida_bruta": "total_debt_fq_h",
    "fcl": "free_cash_flow_fq_h",
    "lpa": "earnings_per_share_diluted_fq_h",
}

VALIDADE_FUND_H = 24
VALIDADE_PRECO_H = 6

# estratégias que montam carteira (pesos entre classes), não escolhem ação
ESTRATEGIAS_ALOCACAO = {
    "all_weather", "permanent_portfolio", "barbell_taleb", "buy_and_hold", "risk_parity",
    "min_variance", "equal_weight", "dca", "carteira_60_40",
}
# estratégias que só fazem sentido comparando com outras ações (ranking)
ESTRATEGIAS_RANKING = {"factor_investing", "dogs_of_the_dow", "magic_formula"}
MAGIC_TOP_N = 20  # mesmo padrão de _exec_magic_formula


# ------------------------------------------------------------------ cache
def _garantir_tabela() -> None:
    with conectar() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS ativo_cache (
                ticker TEXT NOT NULL, tipo TEXT NOT NULL, dados TEXT NOT NULL,
                atualizado_em TEXT NOT NULL, PRIMARY KEY (ticker, tipo))"""
        )


def _cache_ler(ticker: str, tipo: str, validade_h: float) -> dict | None:
    _garantir_tabela()
    with conectar() as conn:
        r = conn.execute("SELECT dados, atualizado_em FROM ativo_cache WHERE ticker=? AND tipo=?", (ticker, tipo)).fetchone()
    if not r:
        return None
    try:
        u = datetime.fromisoformat(r["atualizado_em"].replace("Z", "+00:00"))
        if u.tzinfo is None:
            u = u.replace(tzinfo=timezone.utc)
        dados = json.loads(r["dados"])
        dados["_idade_h"] = (datetime.now(timezone.utc) - u).total_seconds() / 3600
        return dados
    except (ValueError, TypeError):
        return None


def _cache_gravar(ticker: str, tipo: str, dados: dict) -> None:
    _garantir_tabela()
    with conectar() as conn:
        conn.execute(
            """INSERT INTO ativo_cache (ticker, tipo, dados, atualizado_em) VALUES (?,?,?,?)
               ON CONFLICT(ticker, tipo) DO UPDATE SET dados=excluded.dados, atualizado_em=excluded.atualizado_em""",
            (ticker, tipo, json.dumps(dados, separators=(",", ":")), agora_iso()),
        )


# ------------------------------------------------------------------ TradingView
def _tv_scan(ticker: str, colunas: list[str]) -> list | None:
    corpo = json.dumps({"symbols": {"tickers": [f"BMFBOVESPA:{ticker}"]}, "columns": colunas}).encode()
    req = urllib.request.Request(TV_URL, data=corpo, headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        d = json.loads(resp.read().decode("utf-8"))
    linhas = d.get("data") or []
    return linhas[0]["d"] if linhas else None


def _rotulos_trimestre(atual: str | None, n: int) -> list[str]:
    """'2026-Q3' -> ['3T26', '2T26', '1T26', '4T25', ...]"""
    try:
        ano, q = atual.split("-Q")
        ano, q = int(ano), int(q)
    except (AttributeError, ValueError):
        return [f"T-{i}" for i in range(n)]
    out = []
    for _ in range(n):
        out.append(f"{q}T{str(ano)[-2:]}")
        q -= 1
        if q == 0:
            q, ano = 4, ano - 1
    return out


def baixar_fundamentos(ticker: str) -> dict:
    cols_a = list(CAMPOS_ANO.values())
    cols_t = list(CAMPOS_TRI.values())
    vals = _tv_scan(ticker, cols_a + cols_t + ["fiscal_period_current"])
    if vals is None:
        return {"ok": False, "erro": f"{ticker} não tem demonstrações no TradingView."}
    va = dict(zip(CAMPOS_ANO.keys(), vals[: len(cols_a)]))
    vt = dict(zip(CAMPOS_TRI.keys(), vals[len(cols_a): len(cols_a) + len(cols_t)]))
    atual = vals[-1]

    def pega(arr, i):
        if not isinstance(arr, list) or i >= len(arr):
            return None
        v = arr[i]
        return float(v) if isinstance(v, (int, float)) else None

    anos = []
    for i, a in enumerate(va.get("ano") or []):
        if a is None:
            continue
        linha = {"ano": int(a)}
        for k in CAMPOS_ANO:
            if k != "ano":
                linha[k] = pega(va.get(k), i)
        if linha["lpa"] is None:
            linha["lpa"] = linha["lpa_basico"]
        linha.pop("lpa_basico", None)
        if any(linha[k] is not None for k in ("receita", "lucro")):
            anos.append(linha)

    n_tri = max((len(v) for v in vt.values() if isinstance(v, list)), default=0)
    rot = _rotulos_trimestre(atual, n_tri)
    tris = []
    for i in range(n_tri):
        linha = {"rotulo": rot[i]}
        for k in CAMPOS_TRI:
            linha[k] = pega(vt.get(k), i)
        if linha["receita"] is not None or linha["lucro"] is not None:
            tris.append(linha)

    anos.sort(key=lambda x: x["ano"])
    tris.reverse()  # mais antigo -> mais recente
    return {"ok": True, "anos": anos, "trimestres": tris, "trimestre_atual": atual, "fonte": "TradingView (demonstrações CVM/B3)"}


def fundamentos(ticker: str, forcar: bool = False) -> dict:
    tk = ticker.upper()
    with _trava("fd:" + tk):
        return _fundamentos(tk, forcar)


def _fundamentos(tk: str, forcar: bool) -> dict:
    c = None if forcar else _cache_ler(tk, "fund", VALIDADE_FUND_H)
    if c and c["_idade_h"] < VALIDADE_FUND_H:
        return c
    try:
        d = baixar_fundamentos(tk)
    except Exception as e:  # rede fora: usa o cache velho se houver
        if c:
            c["aviso"] = "Sem internet: mostrando dados guardados."
            return c
        return {"ok": False, "erro": f"Não consegui baixar as demonstrações ({e.__class__.__name__})."}
    if d.get("ok"):
        _cache_gravar(tk, "fund", d)
    return d


# ------------------------------------------------------------------ Yahoo
def baixar_precos(ticker: str) -> dict:
    sym = _simbolo_yahoo(ticker, "acao_br")
    p2 = int(datetime.now(timezone.utc).timestamp())
    ultimo = None
    # timeout curto e troca de host: às vezes uma conexão empaca ~20s antes de responder
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com", "query1.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/{urllib.parse.quote(sym)}?period1=0&period2={p2}&interval=1d&events=div%2Csplit"
        try:
            data = http_get_json(url, timeout=7, tentativas=1)
            res = data["chart"]["result"][0]
            ts = res.get("timestamp") or []
            q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            closes = q.get("close") or []
            adj = ((res.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose") or []
            t_out, c_out, a_out = [], [], []
            for i, t in enumerate(ts):
                c = closes[i] if i < len(closes) else None
                if c is None or c <= 0:
                    continue
                a = adj[i] if i < len(adj) and adj[i] else c
                t_out.append(datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d"))
                c_out.append(round(float(c), 4))
                a_out.append(round(float(a), 4))
            ev = res.get("events") or {}
            divs = sorted(
                (datetime.fromtimestamp(int(v["date"]), tz=timezone.utc).strftime("%Y-%m-%d"), round(float(v["amount"]), 6))
                for v in (ev.get("dividends") or {}).values() if v.get("amount")
            )
            splits = sorted(
                (datetime.fromtimestamp(int(v["date"]), tz=timezone.utc).strftime("%Y-%m-%d"), v.get("splitRatio") or "")
                for v in (ev.get("splits") or {}).values()
            )
            if not t_out:
                return {"ok": False, "erro": f"Yahoo não tem preços de {ticker}."}
            return {"ok": True, "t": t_out, "c": c_out, "a": a_out, "proventos": divs, "desdobramentos": splits, "fonte": "Yahoo Finance"}
        except Exception as e:
            ultimo = e
    return {"ok": False, "erro": f"Não consegui baixar os preços ({ultimo.__class__.__name__ if ultimo else 'sem resposta'})."}


_TRAVAS: dict[str, threading.Lock] = {}
_TRAVA_GERAL = threading.Lock()


def _trava(chave: str) -> threading.Lock:
    """Uma trava por ticker: a página pede histórico e estratégias ao mesmo tempo; baixa uma vez só."""
    with _TRAVA_GERAL:
        return _TRAVAS.setdefault(chave, threading.Lock())


def precos(ticker: str, forcar: bool = False) -> dict:
    tk = ticker.upper()
    with _trava("px:" + tk):
        return _precos(tk, forcar)


def _precos(tk: str, forcar: bool) -> dict:
    # fonte principal: a memória local da bolsa (pregões oficiais da B3 + eventos conferidos com o preço)
    try:
        import bolsa_ajuste
        local = bolsa_ajuste.precos_para_pagina(tk)
        if local:
            return local
    except Exception:
        pass
    c = None if forcar else _cache_ler(tk, "precos", VALIDADE_PRECO_H)
    if c and c["_idade_h"] < VALIDADE_PRECO_H:
        return c
    d = baixar_precos(tk)
    if d.get("ok"):
        _cache_gravar(tk, "precos", d)
        return d
    if c:
        c["aviso"] = "Sem internet: mostrando preços guardados."
        return c
    return d


# ------------------------------------------------------------------ montagem
def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _pct(a, b):
    v = _div(a, b)
    return round(v * 100, 2) if v is not None else None


def _cagr(serie: list[tuple[int, float | None]], anos: int) -> float | None:
    s = [(a, v) for a, v in serie if v is not None]
    if len(s) < 2:
        return None
    fim_a, fim_v = s[-1]
    ini = next(((a, v) for a, v in s if a == fim_a - anos), None)
    if not ini or ini[1] <= 0 or fim_v <= 0:
        return None
    return round(((fim_v / ini[1]) ** (1 / anos) - 1) * 100, 2)


def _fechamento_fim_ano(px: dict) -> dict[int, float]:
    out: dict[int, float] = {}
    for d, c in zip(px.get("t") or [], px.get("c") or []):
        out[int(d[:4])] = c  # lista em ordem: o último do ano fica
    return out


def _proventos_tabela(ticker: str) -> list[dict]:
    """Proventos com tipo e datas oficiais, quando a base local tem (B3)."""
    with conectar() as conn:
        try:
            rows = conn.execute(
                """SELECT tipo_evento, data_com, data_ex, data_pagamento, valor_por_ativo FROM proventos
                   WHERE ticker=? ORDER BY COALESCE(NULLIF(data_ex,''), data_com) DESC""",
                (ticker,),
            ).fetchall()
        except Exception:
            return []
    return [dict(r) for r in rows]


def _proventos_memoria(ticker: str) -> list[dict]:
    """Proventos da memória da bolsa: tipo, data com, data ex e pagamento, valor na base de ações de hoje."""
    try:
        import bolsa_ajuste
        r = bolsa_ajuste.renda_por_ano(ticker)
        s = bolsa_ajuste.serie(ticker)
    except Exception:
        return []
    if not r.get("ok") or not bolsa_ajuste.tem_proventos(r.get("cobertura") or {}) or not s.get("ok"):
        return []
    splits = [(e["data_ex"], float(e["fator"])) for e in s["eventos"]
              if not e.get("futuro") and e["tipo"] in ("desdobramento", "grupamento", "bonificacao") and e["fator"]]
    hoje = int(datetime.now().strftime("%Y%m%d"))
    iso = lambda n: f"{str(n)[:4]}-{str(n)[4:6]}-{str(n)[6:]}" if n else ""
    out = []
    for e in s["eventos"]:
        if e["tipo"] not in ("dividendo", "jcp", "rendimento", "amortizacao") or not e["valor"]:
            continue
        f = 1.0
        for d, fat in splits:
            if d > e["data_ex"]:
                f *= fat
        out.append({"tipo": e["tipo"], "data_com": iso(e["data_com"]), "data_ex": iso(e["data_ex"]),
                    "pagamento": iso(e["data_pagamento"]), "valor": round(float(e["valor"]) / f, 6),
                    "a_receber": bool(e["data_pagamento"] and e["data_pagamento"] > hoje),
                    "fonte": "Yahoo" if e.get("fonte") == "yahoo_div" else "Fundamentus"})
    return sorted(out, key=lambda x: x["data_ex"], reverse=True)


def historico_ativo(ticker: str) -> dict:
    tk = (ticker or "").strip().upper()
    if not tk or not tk.replace(".", "").isalnum():
        return {"ok": False, "erro": "Ticker inválido."}
    f = fundamentos(tk)
    px = precos(tk)
    if not f.get("ok") and not px.get("ok"):
        return {"ok": False, "erro": f.get("erro") or px.get("erro")}

    fim_ano = _fechamento_fim_ano(px) if px.get("ok") else {}
    provs = px.get("proventos") or []
    soma_ano: dict[int, float] = {}
    for d, v in provs:
        soma_ano[int(d[:4])] = soma_ano.get(int(d[:4]), 0.0) + v
    ano_corrente = datetime.now().year

    anos = []
    for a in f.get("anos") or []:
        ano = a["ano"]
        preco = fim_ano.get(ano)
        lin = dict(a)
        lin["preco_fim"] = preco
        lin["margem_liquida"] = _pct(a["lucro"], a["receita"])
        lin["margem_bruta"] = _pct(a["lucro_bruto"], a["receita"])
        lin["margem_ebitda"] = _pct(a["ebitda"], a["receita"])
        lin["div_ebitda"] = round(_div(a["divida_bruta"], a["ebitda"]), 2) if _div(a["divida_bruta"], a["ebitda"]) is not None and a["ebitda"] and a["ebitda"] > 0 else None
        lin["payout"] = _pct(a["dpa"], a["lpa"]) if a["lpa"] and a["lpa"] > 0 else None
        lin["pl"] = round(preco / a["lpa"], 2) if preco and a["lpa"] and a["lpa"] > 0 else None
        lin["roa"] = _pct(a["lucro"], a["ativo_total"])
        if preco and soma_ano.get(ano):
            lin["dy"] = _pct(soma_ano[ano], preco)
        else:  # ano sem provento dentro do histórico de pagamentos = 0%
            lin["dy"] = 0.0 if preco and soma_ano and ano >= min(soma_ano) else None
        anos.append(lin)
    for i in range(1, len(anos)):
        p, c = anos[i - 1], anos[i]
        # crescimento só contra ano positivo: sobre prejuízo o percentual não quer dizer nada
        c["cresc_receita"] = _pct(c["receita"] - p["receita"], p["receita"]) if c["receita"] is not None and p["receita"] and p["receita"] > 0 else None
        c["cresc_lucro"] = _pct(c["lucro"] - p["lucro"], p["lucro"]) if c["lucro"] is not None and p["lucro"] and p["lucro"] > 0 else None

    serie_rec = [(a["ano"], a["receita"]) for a in anos]
    serie_luc = [(a["ano"], a["lucro"]) for a in anos]

    # DY por ano civil (data-ex), inclusive anos sem demonstração e o ano corrente
    dy_anos = []
    anos_div = range(min(soma_ano), ano_corrente + 1) if soma_ano else []
    for ano in anos_div:  # anos sem provento entram com zero, para não sumirem do gráfico
        soma_ano.setdefault(ano, 0.0)
    for ano in sorted(soma_ano):
        preco = fim_ano.get(ano)
        dy_anos.append({"ano": ano, "valor": round(soma_ano[ano], 4), "dy": (_pct(soma_ano[ano], preco) or 0.0) if preco else None, "parcial": ano == ano_corrente})

    # em que meses costuma pagar (data-ex, últimos 5 anos completos)
    meses = [0] * 12
    anos_janela = set(range(ano_corrente - 5, ano_corrente))
    for d, _ in provs:
        if int(d[:4]) in anos_janela:
            meses[int(d[5:7]) - 1] += 1

    tabela = _proventos_tabela(tk)
    memoria = _proventos_memoria(tk)
    lista_prov = memoria if memoria else (
        [{"tipo": r["tipo_evento"], "data_com": r["data_com"], "data_ex": r["data_ex"], "pagamento": r["data_pagamento"], "valor": r["valor_por_ativo"]} for r in tabela]
        if tabela else [{"tipo": None, "data_ex": d, "valor": v} for d, v in reversed(provs)]
    )

    return {
        "ok": True,
        "ticker": tk,
        "anos": anos,
        "trimestres": f.get("trimestres") or [],
        "trimestre_atual": f.get("trimestre_atual"),
        "cagr": {
            "receita_5a": _cagr(serie_rec, 5), "lucro_5a": _cagr(serie_luc, 5),
            "receita_10a": _cagr(serie_rec, 10), "lucro_10a": _cagr(serie_luc, 10),
        },
        "precos": {"t": px.get("t") or [], "c": px.get("c") or [], "a": px.get("a") or []} if px.get("ok") else None,
        "desdobramentos": px.get("desdobramentos") or [],
        "dy_anos": dy_anos,
        "meses_pagamento": meses,
        "proventos": lista_prov,
        "proventos_fonte": ("Memória da bolsa: Fundamentus + desdobramentos conferidos, na base de ações de hoje" if memoria
                            else "B3 (base local)" if tabela else "Yahoo Finance (data-ex, ajustado por desdobramento)"),
        "oficial": _oficial_cvm(tk, f.get("trimestres") or []),
        "fontes": {"demonstracoes": f.get("fonte") or f.get("erro"), "precos": px.get("fonte") or px.get("erro")},
        "avisos": [x for x in (f.get("aviso"), px.get("aviso")) if x],
    }


def _oficial_cvm(tk: str, tris_terceiro: list[dict]) -> dict | None:
    """Últimos 12 meses e trimestres pelo ITR/DFP oficial da CVM, e a conferência trimestre a trimestre com o terceiro."""
    try:
        from demonstracoes import carregar_demonstracao
        demo = carregar_demonstracao(tk)
    except Exception:
        return None
    tris = demo.get("trimestres") or []
    if not tris:
        return None
    ttm = demo.get("ttm") or {}
    por_rot = {f"{t['periodo'][-1]}T{t['periodo'][2:4]}": t for t in tris}
    conf = []
    for x in tris_terceiro:
        o = por_rot.get(x.get("rotulo"))
        if not o or o.get("receita") in (None, 0) or x.get("receita") is None:
            continue
        dr = (x["receita"] / o["receita"] - 1) * 100
        dl = (x["lucro"] / o["lucro_liquido"] - 1) * 100 if x.get("lucro") is not None and o.get("lucro_liquido") else None
        conf.append({"rotulo": x["rotulo"], "div_receita_pct": round(dr, 2), "div_lucro_pct": round(dl, 2) if dl is not None else None,
                     "bate": abs(dr) <= 1 and (dl is None or abs(dl) <= 2)})
    return {
        "ttm": {"receita": ttm.get("receita"), "lucro": ttm.get("lucro_liquido"), "ate": ttm.get("ate"), "fonte": ttm.get("fonte")} if ttm.get("ate") else None,
        "trimestres": [{"rotulo": r, "receita": t.get("receita"), "lucro": t.get("lucro_liquido"), "fonte": t.get("fonte"),
                        "receita_yoy_pct": t.get("receita_yoy_pct"), "lucro_yoy_pct": t.get("lucro_liquido_yoy_pct")} for r, t in por_rot.items()],
        "conferencia": conf,
    }


# ------------------------------------------------------------------ estratégias
def _completar_meta(tk: str, meta: dict) -> None:
    """Preenche o que as estratégias pedem e dá pra calcular do histórico real."""
    px = precos(tk)
    if px.get("ok") and px.get("a"):
        meta["preco"] = px["c"][-1]
        meta["precos"] = px["a"][-260:]
        janela = px["c"][-252:]
        if janela and meta.get("dist_max_52s_pct") is None:
            hi = max(janela)
            meta["dist_max_52s_pct"] = round((hi - janela[-1]) / hi * 100, 2) if hi > 0 else None
    try:
        v = _tv_scan(tk, ["market_cap_basic", "relative_volume_10d_calc", "average_volume_30d_calc", "close"])
        if v:
            mc, rv, vol, close = v
            meta.setdefault("market_cap", mc)
            meta.setdefault("volume_relativo", rv)
            if vol and close and meta.get("liquidez_diaria") is None:
                meta["liquidez_diaria"] = vol * close
    except Exception:
        pass
    h = historico_ativo(tk)
    if not h.get("ok"):
        return
    ano_corr = datetime.now().year
    completos = [d for d in h.get("dy_anos") or [] if d["ano"] < ano_corr]
    if len(completos) >= 6 and meta.get("cagr_dividendos") is None:
        ini, fim = completos[-6]["valor"], completos[-1]["valor"]
        if ini > 0 and fim > 0:
            meta["cagr_dividendos"] = round(((fim / ini) ** (1 / 5) - 1) * 100, 2)
        meta["cortes_dividendos"] = any(
            b["valor"] < a["valor"] * 0.75 for a, b in zip(completos[-6:-1], completos[-5:])
        )
    anos = h.get("anos") or []
    if anos and meta.get("payout") is None and anos[-1].get("payout") is not None:
        meta["payout"] = anos[-1]["payout"]
    if meta.get("crescimento_lpa") is None and len(anos) >= 2 and anos[-1].get("lpa") and anos[-2].get("lpa"):
        a, b = anos[-2]["lpa"], anos[-1]["lpa"]
        if a > 0:
            meta["crescimento_lpa"] = round((b / a - 1) * 100, 2)


def _base_magic_formula() -> list:
    """EBIT/EV e ROIC das ações líquidas da B3 (cache diário) para ranquear de verdade."""
    from backtest import _carregar_meta_ativo
    c = _cache_ler("_MERCADO", "magic_base", 24)
    if c and c["_idade_h"] < 24:
        return c["linhas"]
    with conectar() as conn:
        tks = [r[0] for r in conn.execute(
            "SELECT ticker FROM mercado_ativos WHERE classe='acao_br' AND COALESCE(liquidez_diaria,0) >= 1000000"
        ).fetchall()]
    linhas = []
    for tk in tks:
        m = _carregar_meta_ativo(tk)
        ey = m.get("ebit_ev")
        if ey is None and m.get("pl") and m["pl"] > 0:
            ey = 100.0 / float(m["pl"])
        linhas.append([tk, (m.get("setor_id") or "").lower(), ey, m.get("roic")])
    _cache_gravar("_MERCADO", "magic_base", {"linhas": linhas})
    return linhas


def _posicao_magic_formula(tk: str, meta: dict) -> tuple[int, int] | None:
    excl = {"bancos", "seguradoras", "energia_eletrica", "saneamento"}
    base = [l for l in _base_magic_formula() if l[0] != tk]
    ey = meta.get("ebit_ev")
    if ey is None and meta.get("pl") and meta["pl"] > 0:
        ey = 100.0 / float(meta["pl"])
    base.append([tk, (meta.get("setor_id") or "").lower(), ey, meta.get("roic")])
    eleg = [(t, e_, r) for t, st, e_, r in base if st not in excl and e_ is not None and r is not None and e_ > 0 and r > 0]
    if not any(t == tk for t, _, _ in eleg):
        return None
    r_ey = {t: i for i, (t, _, _) in enumerate(sorted(eleg, key=lambda x: x[1], reverse=True))}
    r_ro = {t: i for i, (t, _, _) in enumerate(sorted(eleg, key=lambda x: x[2], reverse=True))}
    ordem = sorted(eleg, key=lambda x: r_ey[x[0]] + r_ro[x[0]])
    pos = next(i for i, (t, _, _) in enumerate(ordem) if t == tk) + 1
    return pos, len(ordem)


def estrategias_do_ativo(ticker: str) -> dict:
    """Roda cada uma das 24 estratégias só com esta ação e diz o veredito."""
    from backtest import _carregar_meta_ativo
    from estrategias import listar_estrategias, executar_estrategia

    tk = (ticker or "").strip().upper()
    if not tk:
        return {"ok": False, "erro": "Ticker inválido."}
    meta = _carregar_meta_ativo(tk)
    meta["ticker"] = tk
    _completar_meta(tk, meta)
    out = []
    for est in listar_estrategias():
        eid = est["id"]
        item = {"id": eid, "nome": est["nome"], "autor": est.get("autor"), "criterios": est.get("criterios_selecao") or []}
        if eid in ESTRATEGIAS_ALOCACAO:
            item.update(veredito="alocacao", motivo="Monta a carteira dividindo entre classes de ativo; não escolhe ação por ação.")
            out.append(item)
            continue
        try:
            r = executar_estrategia(eid, [meta])
        except Exception as e:
            item.update(veredito="sem_dados", motivo=f"Erro ao avaliar ({e.__class__.__name__}).")
            out.append(item)
            continue
        exc = next((x.get("motivo") for x in (r.get("excluidos") or []) if x.get("ticker") == tk), None)
        if eid in ESTRATEGIAS_RANKING:
            item.update(veredito="ranking", motivo="Escolhe as melhores comparando com o mercado inteiro; sozinha a ação não tem nota.")
            if exc:
                item.update(veredito="sem_dados" if "ausente" in exc.lower() else "reprova", motivo=exc)
            elif eid == "magic_formula":
                try:
                    pm = _posicao_magic_formula(tk, meta)
                except Exception:
                    pm = None
                if pm:
                    pos, tot = pm
                    entra = pos <= MAGIC_TOP_N
                    item.update(
                        veredito="aprova" if entra else "reprova",
                        motivo=f"{pos}º de {tot} ações líquidas no ranking (EBIT/EV + ROIC). Entram as {MAGIC_TOP_N} primeiras.",
                    )
        elif tk in (r.get("selecionados") or []):
            item.update(veredito="aprova", motivo="Passa em todos os critérios.")
        elif tk in (r.get("dados_faltantes") or []) or (exc and "ausente" in exc.lower()):
            item.update(veredito="sem_dados", motivo=exc or r.get("motivo") or "Faltam dados.")
        else:
            item.update(veredito="reprova", motivo=exc or r.get("motivo") or "Não atende aos critérios.")
        out.append(item)
    ordem = {"aprova": 0, "reprova": 1, "ranking": 2, "sem_dados": 3, "alocacao": 4}
    out.sort(key=lambda x: ordem.get(x["veredito"], 9))
    return {
        "ok": True,
        "ticker": tk,
        "estrategias": out,
        "aprovam": sum(1 for x in out if x["veredito"] == "aprova"),
        "avaliaveis": sum(1 for x in out if x["veredito"] in ("aprova", "reprova")),
    }
