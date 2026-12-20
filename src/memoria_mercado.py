"""Memória de Mercado Incremental & Busca Global Inteligente da B3 — Carteirada V3.2.

Armazena localmente no SQLite o universo completo e dinâmico da B3 (sem lista fixa):
- Ações ON, PN e Units, FIIs, Fiagros, FI-Infras, ETFs, BDRs e demais instrumentos.
- Paginação dinâmica até o total real da fonte, deduplicação de fracionários (*F),
  rastreamento de liquidez e novos ativos.
- Histórico incremental por `data_ref` (NUNCA sobrescreve datas anteriores):
  `mercado_ativos`, `mercado_cotacoes`, `mercado_fundamentos_historicos`,
  `mercado_dividendos_historicos`, `mercado_snapshots`, `mercado_rankings`,
  `mercado_sinais`, `mercado_alteracoes`, `mercado_eventos`, `mercado_favoritos`.
- Busca global instantânea tolerante a acentos, caixa, nomes parciais, setores, CNPJ e erros de digitação.
"""
import json
import math
import re
import time
import unicodedata
import urllib.request
from datetime import datetime, timezone, timedelta

from db import conectar, agora_iso, hoje_iso
from regras_ir import TICKER_B3

BRT = timezone(timedelta(hours=-3))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Content-Type": "application/json",
}

TV_COLUMNS = [
    "name", "description", "type", "subtype", "sector", "industry",
    "close", "change", "volume", "Value.Traded", "relative_volume_10d_calc",
    "market_cap_basic", "price_52_week_high", "price_52_week_low",
    "Perf.1M", "Perf.Y", "Volatility.D", "RSI", "SMA50", "SMA200",
    "price_earnings_ttm", "price_book_fq", "dividends_yield_current", "dividends_yield",
    "return_on_equity", "return_on_invested_capital",
    "net_margin", "operating_margin", "debt_to_equity",
    "current_ratio", "earnings_per_share_basic_ttm",
    "earnings_per_share_diluted_yoy_growth_ttm", "total_revenue_yoy_growth_ttm",
    "free_cash_flow_ttm", "dividends_per_share_fq",
]

# Equivalências e apelidos conhecidos do mercado brasileiro (enriquecem a busca local)
APELIDOS_PREFIXO: dict[str, str] = {
    "PETR": "petrobras petroleo estatal",
    "ITUB": "itau unibanco banco financeiro",
    "ITSA": "itausa itau holding banco",
    "BBAS": "banco do brasil bb estatal banco",
    "BBDC": "bradesco banco financeiro",
    "SANB": "santander banco financeiro",
    "BPAC": "btg pactual banco investimento",
    "ABCB": "abc brasil banco",
    "BRSR": "banrisul banco",
    "VALE": "vale mineracao minerio ferro",
    "WEGE": "weg motores industria",
    "ABEV": "ambev bebidas cerveja",
    "BBSE": "bb seguridade seguros banco do brasil",
    "CXSE": "caixa seguridade seguros",
    "PSSA": "porto seguro seguradora",
    "TAEE": "taesa transmissao energia eletrica",
    "ISAE": "isa energia cteep trpl4 transmissao energia",
    "TRPL": "isa energia cteep transmissao energia",
    "EGIE": "engie energia eletrica",
    "CPFE": "cpfl energia eletrica",
    "CMIG": "cemig energia eletrica",
    "CPLE": "copel energia eletrica",
    "EQTL": "equatorial energia eletrica",
    "ALUP": "alupar transmissao energia",
    "AURE": "auren energia eletrica",
    "ELET": "eletrobras axia energia eletrica",
    "AXIA": "eletrobras axia energia eletrica",
    "SBSP": "sabesp saneamento agua esgoto",
    "SAPR": "sanepar saneamento agua esgoto",
    "CSMG": "copasa saneamento agua esgoto",
    "VIVT": "vivo telefonica telecom",
    "TIMS": "tim telecom",
    "PRIO": "prio petrorio petroleo",
    "BRAV": "brava energia 3r enauta petroleo",
    "RECV": "petroreconcavo petroleo",
    "GGBR": "gerdau siderurgia aco",
    "GOAU": "metalurgica gerdau siderurgia",
    "CSNA": "csn siderurgia mineracao",
    "CMIN": "csn mineracao minerio",
    "KLBN": "klabin papel celulose",
    "SUZB": "suzano papel celulose",
    "B3SA": "b3 bolsa valores financeira",
    "MGLU": "magalu magazine luiza varejo",
    "LREN": "renner lojas varejo",
    "RENT": "localiza locacao veiculos",
    "RADL": "raia drogasil rd saude farmacia",
    "RDOR": "rede dor hospitais saude",
    "HGLG": "cshg logistica galpoes fii",
    "XPLG": "xp log logistica galpoes fii",
    "BTLG": "btg logistica galpoes fii",
    "BRCO": "bresco logistica galpoes fii",
    "LVBI": "vbi logistica galpoes fii",
    "VILG": "vinci logistica galpoes fii",
    "XPML": "xp malls shopping fii",
    "VISC": "vinci shopping centers fii",
    "HGBS": "hedge brasil shopping fii",
    "MALL": "malls brasil shopping fii",
    "MXRF": "maxi renda papel cri fii",
    "KNCR": "kinea rendimentos papel cri fii",
    "KNIP": "kinea indice precos ipca papel fii",
    "KNRI": "kinea renda imobiliaria hibrido fii",
    "KNCA": "kinea credito agro fiagro",
    "VGIA": "valora cra fiagro agro",
    "RZAG": "riza terrax fiagro agro",
    "SNAG": "suno agro fiagro",
    "XPCA": "xp credito agricola fiagro",
    "RURA": "itau asset rural fiagro",
    "JURO": "sparta infra fi-infra debentures",
    "BDIF": "btg divida infra fi-infra",
    "KDIF": "kinea infra fi-infra",
    "BOVA": "ibovespa etf bolsa",
    "IVVB": "sp500 s&p 500 dolar etf exterior",
    "SMAL": "small caps etf",
    "DIVO": "dividendos idiv etf",
    "HASH": "cripto bitcoin hashdex etf",
    "GOLD": "ouro gold etf",
}

SETOR_PT: dict[str, str] = {
    "finance": "Financeiro",
    "energy minerals": "Petróleo e Energia",
    "utilities": "Utilidade Pública",
    "non-energy minerals": "Mineração e Siderurgia",
    "consumer non-durables": "Consumo não Cíclico",
    "consumer durables": "Consumo Cíclico",
    "consumer services": "Serviços de Consumo",
    "retail trade": "Varejo",
    "producer manufacturing": "Bens Industriais",
    "industrial services": "Serviços Industriais",
    "transportation": "Logística e Transporte",
    "health services": "Saúde",
    "health technology": "Saúde e Farma",
    "technology services": "Tecnologia",
    "electronic technology": "Tecnologia Eletrônica",
    "communications": "Telecomunicações",
    "process industries": "Papel, Químicos e Agro",
    "commercial services": "Serviços Comerciais",
    "distribution services": "Distribuição",
    "miscellaneous": "Fundos e Outros",
}


def normalizar_texto(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    return s


def _levenshtein_curto(a: str, b: str, limite: int = 2) -> int:
    if abs(len(a) - len(b)) > limite:
        return limite + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        row_min = i
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            val = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            curr.append(val)
            if val < row_min:
                row_min = val
        if row_min > limite:
            return limite + 1
        prev = curr
    return prev[-1]


def _eh_unit_cvm(ticker: str) -> bool:
    """Units (ex.: TAEE11, KLBN11) pelo cadastro oficial da CVM; sem o cadastro, não afirma nada."""
    try:
        from demonstracoes import acoes_por_papel
        return acoes_por_papel(ticker) > 1
    except Exception:
        return False


def classificar_instrumento_b3(ticker: str, tipo_tv: str, subtipo_tv: str, desc: str) -> tuple[str, str]:
    """Classifica dinamicamente qualquer instrumento da B3 em (classe, subtipo)."""
    t = ticker.strip().upper()
    tp = (tipo_tv or "").lower()
    st = (subtipo_tv or "").lower()
    dl = normalizar_texto(desc)

    if tp == "dr" or re.search(r"(32|33|34|35|39)$", t):
        return "bdr", "BDR"
    if t.endswith("11") and _eh_unit_cvm(t):
        return "acao_br", "UNIT"
    if st == "etf" or " etf" in f" {dl}" or "ishares" in dl or "it now" in dl or "index fundo" in dl:
        return "etf", "ETF"
    if "fiagro" in dl or "agroindustrial" in dl or "cadeias produtivas agro" in dl or t[:4] in ("KNCA", "VGIA", "RZAG", "SNAG", "XPCA", "RURA", "FGAA", "EGAF", "BBGO", "GCRA"):
        return "fiagro", "FIAGRO"
    if "fi infra" in dl or "infraestrutura" in dl and (tp == "fund" or t.endswith("11")) or t[:4] in ("JURO", "BDIF", "KDIF", "IFRA", "CPT I", "CDII", "BODB"):
        return "fi_infra", "FI-INFRA"
    if tp == "fund" or "fundo de investimento imobiliario" in dl or " fii" in f" {dl}" or (t.endswith("11") and any(w in dl for w in ("imob", "recebiveis", "logistica", "shopping", "lajes", "renda urbana", "cri ", "fundo"))):
        return "fii", "FII"
    if tp == "stock":
        if t.endswith("11"):
            return "acao_br", "UNIT"
        if re.search(r"[45678]$", t):
            return "acao_br", "PN"
        if t.endswith("3"):
            return "acao_br", "ON"
        return "acao_br", "ACAO"
    return "outros", (st.upper() or tp.upper() or "OUTRO")


def _traduzir_setor(setor_raw: str, classe: str, desc_norm: str) -> str:
    if classe == "fii":
        if "log" in desc_norm or "galp" in desc_norm:
            return "FII Logística"
        if "shop" in desc_norm or "mall" in desc_norm:
            return "FII Shopping"
        if any(w in desc_norm for w in ("receb", "cri", "rendim", "papel", "credito", "indice")):
            return "FII Papel"
        if any(w in desc_norm for w in ("laje", "corp", "office", "escrit")):
            return "FII Lajes"
        return "FII Imobiliário"
    if classe == "fiagro":
        return "Fiagro"
    if classe == "fi_infra":
        return "FI-Infra"
    if classe == "etf":
        return "ETF"
    if classe == "bdr":
        return "BDR / Exterior"
    s = (setor_raw or "").strip()
    return SETOR_PT.get(s.lower(), s or "Geral")


def _buscar_universo_tv_b3(page_size: int = 500) -> tuple[list[dict], int]:
    """Coleta paginada dinâmica de TODOS os ativos listados na B3 via scanner público TradingView."""
    todos: list[dict] = []
    vistos: set[str] = set()
    offset = 0
    total_fonte = 0

    while True:
        body = json.dumps({
            "options": {"lang": "pt"},
            "markets": ["brazil"],
            "columns": TV_COLUMNS,
            "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
            "range": [offset, offset + page_size],
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://scanner.tradingview.com/brazil/scan",
            data=body,
            headers=HEADERS,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=18) as resp:
            raw = json.loads(resp.read().decode("utf-8"))

        total_fonte = int(raw.get("totalCount") or 0)
        rows = raw.get("data") or []
        if not rows:
            break

        for row in rows:
            vals = row.get("d") or []
            if len(vals) < len(TV_COLUMNS) or not vals[0]:
                continue
            item = dict(zip(TV_COLUMNS, vals))
            tk = str(item["name"]).strip().upper()
            # Elimina duplicatas de mercado fracionário (*F) e registros repetidos
            if re.fullmatch(rf"{TICKER_B3}F", tk) or tk in vistos:
                continue
            vistos.add(tk)
            todos.append(item)

        offset += len(rows)
        if offset >= total_fonte or len(rows) < page_size:
            break

    return todos, total_fonte


def _f(v) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
        return None if (math.isnan(x) or math.isinf(x)) else x
    except (TypeError, ValueError):
        return None


def sincronizar_memoria_mercado(
    data_ref: str | None = None,
    registros_override: list[dict] | None = None,
    db_path: str | None = None,
) -> dict:
    """Sincroniza o universo completo da B3 incrementalmente no SQLite sem sobrescrever histórico anterior."""
    t0 = time.perf_counter()
    d_ref = (data_ref or hoje_iso())[:10]
    now = agora_iso()
    fonte = "override_local" if registros_override is not None else "TradingView B3 (público)"

    if registros_override is not None:
        brutos = list(registros_override)
        total_fonte = len(brutos)
    else:
        brutos, total_fonte = _buscar_universo_tv_b3()

    if not brutos:
        return {"ok": False, "erro": "Nenhum ativo retornado pela fonte da B3."}

    with conectar(db_path) as conn:
        existentes = {
            r["ticker"]: r["primeira_coleta_em"]
            for r in conn.execute("SELECT ticker, primeira_coleta_em FROM mercado_ativos").fetchall()
        }
        # Última cotação e último fundamento ANTERIOR a data_ref (para detectar mudanças reais!)
        prev_cot = {
            r["ticker"]: dict(r)
            for r in conn.execute(
                """
                SELECT c.ticker, c.preco, c.volume, c.market_cap
                FROM mercado_cotacoes c
                INNER JOIN (
                    SELECT ticker, MAX(data_ref) AS md FROM mercado_cotacoes WHERE data_ref < ? GROUP BY ticker
                ) m ON c.ticker = m.ticker AND c.data_ref = m.md
                """,
                (d_ref,),
            ).fetchall()
        }
        prev_fund = {
            r["ticker"]: dict(r)
            for r in conn.execute(
                """
                SELECT f.ticker, f.pl, f.pvp, f.dy_pct, f.roe, f.roic, f.margem_liquida, f.div_pl, f.graham_margem_pct
                FROM mercado_fundamentos_historicos f
                INNER JOIN (
                    SELECT ticker, MAX(data_ref) AS md FROM mercado_fundamentos_historicos WHERE data_ref < ? GROUP BY ticker
                ) m ON f.ticker = m.ticker AND f.data_ref = m.md
                """,
                (d_ref,),
            ).fetchall()
        }

    rows_ativos = []
    rows_cot = []
    rows_fund = []
    rows_div = []
    rows_alt = []
    rows_ev = []
    rows_radar_cache = []

    por_classe: dict[str, int] = {}
    com_fundamentos = 0
    com_dividendos = 0
    novos_ativos = 0
    para_ranking: list[dict] = []

    for r in brutos:
        tk = str(r.get("name") or r.get("ticker") or "").strip().upper()
        if not tk or re.fullmatch(rf"{TICKER_B3}F", tk):
            continue
        desc = str(r.get("description") or r.get("nome") or tk).strip()
        desc_norm = normalizar_texto(desc)
        tipo_tv = str(r.get("type") or "")
        subtipo_tv = str(r.get("subtype") or "")
        classe, subtipo = classificar_instrumento_b3(tk, tipo_tv, subtipo_tv, desc)
        setor = _traduzir_setor(str(r.get("sector") or ""), classe, desc_norm)
        subsetor = str(r.get("industry") or "").strip()
        cnpj = str(r.get("cnpj") or "").strip()
        apelido = APELIDOS_PREFIXO.get(tk[:4], "")
        busca_norm = normalizar_texto(f"{tk} {desc} {classe} {subtipo} {setor} {subsetor} {cnpj} {apelido}")

        preco = _f(r.get("close") if "close" in r else r.get("preco"))
        var_pct = _f(r.get("change") if "change" in r else r.get("variacao_pct")) or 0.0
        vol = _f(r.get("volume")) or 0.0
        val_traded = _f(r.get("Value.Traded"))
        liq_diaria = val_traded if val_traded is not None else ((preco or 0.0) * vol)
        vol_rel = _f(r.get("relative_volume_10d_calc"))
        mcap = _f(r.get("market_cap_basic") if "market_cap_basic" in r else r.get("market_cap"))
        max52 = _f(r.get("price_52_week_high"))
        min52 = _f(r.get("price_52_week_low"))
        perf1m = _f(r.get("Perf.1M"))
        perf1a = _f(r.get("Perf.Y"))
        vold = _f(r.get("Volatility.D"))
        rsi14 = _f(r.get("RSI"))
        sma50 = _f(r.get("SMA50"))
        sma200 = _f(r.get("SMA200"))

        if preco is None or preco <= 0:
            st_neg = "SEM_PRECO"
        elif liq_diaria < 50000:
            st_neg = "BAIXA_LIQUIDEZ"
        else:
            st_neg = "ATIVO"

        primeira = existentes.get(tk) or now
        if tk not in existentes:
            novos_ativos += 1
            rows_ev.append((d_ref, tk, "NOVO_ATIVO_B3", f"{tk} ({desc}) detectado no universo da B3 ({classe}).", fonte, now))

        por_classe[classe] = por_classe.get(classe, 0) + 1
        rows_ativos.append((
            tk, desc, desc, classe, subtipo, setor, subsetor, cnpj, apelido,
            busca_norm, st_neg, round(liq_diaria, 2), primeira, fonte, now,
        ))

        if preco is not None and preco > 0:
            rows_cot.append((
                tk, d_ref, round(preco, 4), round(var_pct, 2), round(vol, 2),
                round(vol_rel, 3) if vol_rel is not None else None,
                mcap, max52, min52,
                round(perf1m, 2) if perf1m is not None else None,
                round(perf1a, 2) if perf1a is not None else None,
                round(vold, 2) if vold is not None else None,
                round(rsi14, 2) if rsi14 is not None else None,
                round(sma50, 4) if sma50 is not None else None,
                round(sma200, 4) if sma200 is not None else None,
                fonte, d_ref, now,
            ))

        # Fundamentos e Valuation
        pl = _f(r.get("price_earnings_ttm") if "price_earnings_ttm" in r else r.get("pl"))
        pvp = _f(r.get("price_book_fq") if "price_book_fq" in r else r.get("pvp"))
        dy_cur = _f(r.get("dividends_yield_current"))
        dy_fii = _f(r.get("dividends_yield"))
        dy_leg = _f(r.get("dividend_yield_recent") if "dividend_yield_recent" in r else r.get("dy_pct"))
        dy = next((v for v in (dy_cur, dy_fii, dy_leg) if v is not None and v > 0), None)
        if dy is None:
            dy = next((v for v in (dy_cur, dy_fii, dy_leg) if v is not None), None)
        roe = _f(r.get("return_on_equity") if "return_on_equity" in r else r.get("roe"))
        roic = _f(r.get("return_on_invested_capital") if "return_on_invested_capital" in r else r.get("roic"))
        ml = _f(r.get("net_margin") if "net_margin" in r else r.get("margem_liquida"))
        mo = _f(r.get("operating_margin") if "operating_margin" in r else r.get("margem_ebit"))
        div_pl = _f(r.get("debt_to_equity") if "debt_to_equity" in r else r.get("div_pl"))
        lc = _f(r.get("current_ratio") if "current_ratio" in r else r.get("liquidez_corrente"))
        lpa = _f(r.get("earnings_per_share_basic_ttm") if "earnings_per_share_basic_ttm" in r else r.get("lpa"))
        cresc_l = _f(r.get("earnings_per_share_diluted_yoy_growth_ttm") if "earnings_per_share_diluted_yoy_growth_ttm" in r else r.get("cresc_lucro_yoy"))
        cresc_r = _f(r.get("total_revenue_yoy_growth_ttm") if "total_revenue_yoy_growth_ttm" in r else r.get("cresc_receita_yoy"))
        fcf = _f(r.get("free_cash_flow_ttm") if "free_cash_flow_ttm" in r else r.get("fcf"))

        vpa = (preco / pvp) if (preco and pvp and abs(pvp) > 1e-9) else None
        graham_vi = None
        graham_margem = None
        if lpa and lpa > 0 and vpa and vpa > 0 and preco and preco > 0:
            graham_vi = round(math.sqrt(22.5 * lpa * vpa), 2)
            graham_margem = round(((graham_vi - preco) / graham_vi) * 100.0, 2)

        dpa_12m = (preco * dy / 100.0) if (preco and preco > 0 and dy is not None and dy >= 0) else None
        teto_bazin = round(dpa_12m / 0.06, 2) if (dpa_12m and dpa_12m > 0) else None
        margem_bazin = round(((teto_bazin - preco) / teto_bazin) * 100.0, 2) if (teto_bazin and teto_bazin > 0 and preco and preco > 0) else None
        payout_est = round((dpa_12m / lpa) * 100.0, 2) if (dpa_12m is not None and lpa and lpa > 0) else None

        tem_fund = any(x is not None for x in (pl, pvp, roe, roic, ml, lpa, fcf))
        if tem_fund:
            com_fundamentos += 1
        if dy is not None and dy > 0:
            com_dividendos += 1
            rows_div.append((tk, d_ref, round(dy, 2), round(dpa_12m, 4) if dpa_12m is not None else None, payout_est, None, fonte, now))

        if tem_fund or dy is not None:
            rows_fund.append((
                tk, d_ref,
                round(pl, 2) if pl is not None else None,
                round(pvp, 2) if pvp is not None else None,
                round(dy, 2) if dy is not None else None,
                round(roe, 2) if roe is not None else None,
                round(roic, 2) if roic is not None else None,
                round(ml, 2) if ml is not None else None,
                round(mo, 2) if mo is not None else None,
                round(div_pl, 2) if div_pl is not None else None,
                None,
                round(lc, 2) if lc is not None else None,
                round(lpa, 4) if lpa is not None else None,
                round(vpa, 4) if vpa is not None else None,
                round(cresc_l, 2) if cresc_l is not None else None,
                round(cresc_r, 2) if cresc_r is not None else None,
                round(100.0 / pl, 2) if (pl and pl > 0) else None,
                fcf, graham_vi, graham_margem, teto_bazin, margem_bazin, None, None,
                fonte, d_ref, now,
            ))

        # Alimenta radar_dividendos_cache tambem (retrocompatibilidade total com V3.1)
        if preco and preco > 0 and (dy is not None or classe in ("acao_br", "fii", "fiagro", "fi_infra")):
            st_rad = "VALIDO" if (dy is not None) else "INDISPONIVEL"
            rad_payload = {
                "ticker": tk, "nome": desc, "classe": classe, "setor_nome": setor,
                "preco": round(preco, 2), "dpa_12m": round(dpa_12m, 4) if dpa_12m is not None else None,
                "dy_12m": round(dy, 2) if dy is not None else None,
                "payout": payout_est, "cash_payout": None,
                "roe": round(roe, 2) if roe is not None else None,
                "roic": round(roic, 2) if roic is not None else None,
                "pl": round(pl, 2) if pl is not None else None,
                "pvp": round(pvp, 2) if pvp is not None else None,
                "margem_liquida": round(ml, 2) if ml is not None else None,
                "fcf": fcf, "preco_teto_bazin": teto_bazin, "margem_bazin_pct": margem_bazin,
                "graham_margem_pct": graham_margem, "piotroski": None,
                "status_dados": st_rad, "fonte": fonte,
            }
            rows_radar_cache.append((tk, desc, classe, setor, json.dumps(rad_payload, ensure_ascii=False), st_rad, fonte, now))

        # Detecção de alterações relevantes em relação ao snapshot anterior (Memória de Mercado)
        pc = prev_cot.get(tk)
        if pc and preco and pc["preco"] and pc["preco"] > 0:
            v_px = ((preco / pc["preco"]) - 1.0) * 100.0
            if abs(v_px) >= 3.0:
                rows_alt.append((d_ref, tk, "preco", pc["preco"], preco, round(v_px, 2), "ALTA_PRECO" if v_px > 0 else "QUEDA_PRECO", now))
        pf = prev_fund.get(tk)
        if pf:
            for campo, v_now, lim in (
                ("dy_pct", dy, 0.5), ("pl", pl, 1.5), ("pvp", pvp, 0.15),
                ("roe", roe, 2.0), ("roic", roic, 2.0), ("margem_liquida", ml, 2.0),
                ("div_pl", div_pl, 0.25), ("graham_margem_pct", graham_margem, 5.0),
            ):
                v_ant = pf.get(campo)
                if v_ant is not None and v_now is not None and abs(v_now - v_ant) >= lim:
                    vp = round(((v_now - v_ant) / abs(v_ant)) * 100.0, 2) if abs(v_ant) > 1e-9 else None
                    rows_alt.append((d_ref, tk, campo, v_ant, v_now, vp, f"MUDANCA_{campo.upper()}", now))

        para_ranking.append({
            "ticker": tk, "setor": setor, "classe": classe,
            "market_cap": mcap, "dy_12m": dy, "graham_margem": graham_margem,
            "roe": roe, "roic": roic, "margem_bazin": margem_bazin,
            "pl": pl if (pl and pl > 0) else None,
        })

    # Rankings diários consolidados
    rows_rank = []
    for cat, campo, rev in (
        ("market_cap", "market_cap", True),
        ("dy_12m", "dy_12m", True),
        ("graham_margem", "graham_margem", True),
        ("roe", "roe", True),
        ("roic", "roic", True),
        ("margem_bazin", "margem_bazin", True),
        ("menor_pl", "pl", False),
    ):
        valids = [x for x in para_ranking if x.get(campo) is not None]
        valids.sort(key=lambda x: x[campo], reverse=rev)
        for pos, x in enumerate(valids[:300], 1):
            rows_rank.append((d_ref, cat, x["ticker"], pos, round(float(x[campo]), 4), x["setor"]))

    dur_ms = int((time.perf_counter() - t0) * 1000)

    with conectar(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO mercado_ativos (
                ticker, nome_empresarial, nome_comercial, classe, subtipo, setor, subsetor,
                cnpj, apelidos, busca_norm, status_negociacao, liquidez_diaria,
                primeira_coleta_em, fonte, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ticker) DO UPDATE SET
                nome_empresarial = excluded.nome_empresarial,
                nome_comercial = excluded.nome_comercial,
                classe = excluded.classe,
                subtipo = excluded.subtipo,
                setor = excluded.setor,
                subsetor = excluded.subsetor,
                cnpj = CASE WHEN excluded.cnpj != '' THEN excluded.cnpj ELSE mercado_ativos.cnpj END,
                apelidos = excluded.apelidos,
                busca_norm = excluded.busca_norm,
                status_negociacao = excluded.status_negociacao,
                liquidez_diaria = excluded.liquidez_diaria,
                fonte = excluded.fonte,
                atualizado_em = excluded.atualizado_em
            """,
            rows_ativos,
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO mercado_cotacoes (
                ticker, data_ref, preco, variacao_pct, volume, volume_relativo, market_cap,
                maxima_52s, minima_52s, perf_1m, perf_1a, volatilidade_d, rsi14, sma50, sma200,
                fonte, publicado_em, coletado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_cot,
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO mercado_fundamentos_historicos (
                ticker, data_ref, pl, pvp, dy_pct, roe, roic, margem_liquida, margem_ebit,
                div_pl, div_ebitda, liquidez_corrente, lpa, vpa, cresc_lucro_yoy, cresc_receita_yoy,
                ebit_ev, fcf, graham_vi, graham_margem_pct, preco_teto_bazin, margem_bazin_pct,
                piotroski_pontos, altman_z, fonte, publicado_em, coletado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_fund,
        )
        if rows_div:
            conn.executemany(
                """
                INSERT OR REPLACE INTO mercado_dividendos_historicos (
                    ticker, data_ref, dy_12m, dpa_12m, payout_pct, cash_payout_pct, fonte, coletado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows_div,
            )
        if rows_radar_cache:
            conn.executemany(
                """
                INSERT INTO radar_dividendos_cache (ticker, nome, classe, setor_nome, dados_json, status, fonte, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    nome = excluded.nome, classe = excluded.classe, setor_nome = excluded.setor_nome,
                    dados_json = excluded.dados_json, status = excluded.status, fonte = excluded.fonte,
                    atualizado_em = excluded.atualizado_em
                """,
                rows_radar_cache,
            )
        if rows_rank:
            conn.executemany(
                "INSERT OR REPLACE INTO mercado_rankings (data_ref, categoria, ticker, posicao, valor, setor) VALUES (?, ?, ?, ?, ?, ?)",
                rows_rank,
            )
        if rows_alt:
            conn.executemany(
                "INSERT INTO mercado_alteracoes (data_ref, ticker, campo, valor_anterior, valor_atual, variacao_pct, tipo_mudanca, criado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows_alt,
            )
        if rows_ev:
            conn.executemany(
                "INSERT INTO mercado_eventos (data_ref, ticker, tipo, descricao, fonte, criado_em) VALUES (?, ?, ?, ?, ?, ?)",
                rows_ev,
            )

        com_hist = conn.execute("SELECT COUNT(DISTINCT ticker) FROM precos_historicos").fetchone()[0]
        conn.execute(
            """
            INSERT INTO mercado_snapshots (
                data_ref, total_ativos, por_classe_json, com_fundamentos, com_dividendos,
                com_historico, novos_ativos, alteracoes_detectadas, duracao_ms, fonte, criado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                d_ref, len(rows_ativos), json.dumps(por_classe, ensure_ascii=False),
                com_fundamentos, com_dividendos, int(com_hist), novos_ativos,
                len(rows_alt), dur_ms, fonte, now,
            ),
        )

    return {
        "ok": True,
        "data_ref": d_ref,
        "total_fonte": total_fonte,
        "total_ativos": len(rows_ativos),
        "por_classe": por_classe,
        "com_fundamentos": com_fundamentos,
        "com_dividendos": com_dividendos,
        "com_historico": int(com_hist),
        "novos_ativos": novos_ativos,
        "alteracoes_detectadas": len(rows_alt),
        "duracao_ms": dur_ms,
        "fonte": fonte,
    }


def buscar_ativos_memoria(
    query: str = "",
    classe: str = "",
    setor: str = "",
    escopo: str = "mercado",
    limite: int = 30,
    db_path: str | None = None,
) -> dict:
    """Busca global instantânea local tolerante a acentos, caixa, parciais, setores, CNPJ e erros de digitação."""
    t0 = time.perf_counter()
    q_norm = normalizar_texto(query)
    q_tokens = [tok for tok in q_norm.split() if tok]
    cls_f = (classe or "").strip().lower()
    set_f = normalizar_texto(setor)

    with conectar(db_path) as conn:
        tks_cart = {r["ticker"].upper() for r in conn.execute("SELECT DISTINCT ticker FROM ativos").fetchall()}
        tks_fav = {r["ticker"].upper() for r in conn.execute("SELECT ticker FROM mercado_favoritos").fetchall()}
        rows = conn.execute(
            """
            SELECT a.ticker, a.nome_comercial, a.nome_empresarial, a.classe, a.subtipo,
                   a.setor, a.subsetor, a.cnpj, a.busca_norm, a.status_negociacao, a.liquidez_diaria,
                   c.preco, c.variacao_pct, c.market_cap, c.perf_1a,
                   f.pl, f.pvp, f.dy_pct, f.roe, f.roic, f.graham_margem_pct, f.margem_bazin_pct
            FROM mercado_ativos a
            LEFT JOIN (
                SELECT c1.* FROM mercado_cotacoes c1
                INNER JOIN (SELECT ticker, MAX(data_ref) AS md FROM mercado_cotacoes GROUP BY ticker) cm
                ON c1.ticker = cm.ticker AND c1.data_ref = cm.md
            ) c ON a.ticker = c.ticker
            LEFT JOIN (
                SELECT f1.* FROM mercado_fundamentos_historicos f1
                INNER JOIN (SELECT ticker, MAX(data_ref) AS md FROM mercado_fundamentos_historicos GROUP BY ticker) fm
                ON f1.ticker = fm.ticker AND f1.data_ref = fm.md
            ) f ON a.ticker = f.ticker
            ORDER BY a.liquidez_diaria DESC
            """
        ).fetchall()

    candidatos = []
    for r in rows:
        tk = r["ticker"].upper()
        if escopo == "carteira" and tk not in tks_cart:
            continue
        if escopo == "fora_carteira" and tk in tks_cart:
            continue
        if escopo == "favoritos" and tk not in tks_fav:
            continue
        if cls_f and (r["classe"] or "").lower() != cls_f:
            continue
        if set_f and set_f not in normalizar_texto(r["setor"] or ""):
            continue

        score = 0.0
        if not q_tokens:
            score = 10.0 + math.log10(max(10.0, float(r["liquidez_diaria"] or 10.0)))
        else:
            tk_l = tk.lower()
            busca = r["busca_norm"] or ""
            palavras = busca.split()
            if q_norm == tk_l:
                score = 1000.0
            elif tk_l.startswith(q_norm):
                score = 800.0
            elif all(tok in busca for tok in q_tokens):
                score = 500.0 + (100.0 if q_norm in normalizar_texto(r["nome_comercial"] or "") else 0.0)
            else:
                # Tolerância a pequenos erros de digitação (distância <= 1 ou 2)
                hits = 0
                for tok in q_tokens:
                    if len(tok) < 3:
                        continue
                    lim_ed = 1 if len(tok) <= 4 else 2
                    if any(_levenshtein_curto(tok, p, lim_ed) <= lim_ed for p in palavras):
                        hits += 1
                if hits == len(q_tokens) and hits > 0:
                    score = 220.0
            if score <= 0:
                continue
            score += math.log10(max(10.0, float(r["liquidez_diaria"] or 10.0))) * 2.0

        candidatos.append((
            score,
            {
                "ticker": tk,
                "nome": r["nome_comercial"] or r["nome_empresarial"] or tk,
                "classe": r["classe"],
                "subtipo": r["subtipo"],
                "setor": r["setor"],
                "subsetor": r["subsetor"],
                "cnpj": r["cnpj"],
                "status_negociacao": r["status_negociacao"],
                "liquidez_diaria": r["liquidez_diaria"],
                "preco": r["preco"],
                "variacao_pct": r["variacao_pct"],
                "market_cap": r["market_cap"],
                "perf_1a": r["perf_1a"],
                "pl": r["pl"],
                "pvp": r["pvp"],
                "dy_pct": r["dy_pct"],
                "roe": r["roe"],
                "roic": r["roic"],
                "graham_margem_pct": r["graham_margem_pct"],
                "margem_bazin_pct": r["margem_bazin_pct"],
                "na_carteira": tk in tks_cart,
                "favorito": tk in tks_fav,
            },
        ))

    candidatos.sort(key=lambda x: x[0], reverse=True)
    dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "ok": True,
        "query": query,
        "total_encontrados": len(candidatos),
        "tempo_ms": dur_ms,
        "itens": [x[1] for x in candidatos[: max(1, int(limite))]],
    }


def toggle_favorito(ticker: str, nota: str = "", db_path: str | None = None) -> dict:
    tk = ticker.strip().upper()
    if not tk:
        return {"ok": False, "erro": "Informe o ticker."}
    with conectar(db_path) as conn:
        ex = conn.execute("SELECT ticker FROM mercado_favoritos WHERE ticker = ?", (tk,)).fetchone()
        if ex:
            conn.execute("DELETE FROM mercado_favoritos WHERE ticker = ?", (tk,))
            return {"ok": True, "ticker": tk, "favorito": False}
        conn.execute("INSERT INTO mercado_favoritos (ticker, nota, criado_em) VALUES (?, ?, ?)", (tk, nota.strip(), agora_iso()))
    return {"ok": True, "ticker": tk, "favorito": True}


def listar_favoritos(db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        rows = conn.execute("SELECT * FROM mercado_favoritos ORDER BY criado_em DESC").fetchall()
    return [dict(r) for r in rows]


def estatisticas_memoria_mercado(db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM mercado_ativos").fetchone()[0]
        por_cls = {r["classe"]: r["c"] for r in conn.execute("SELECT classe, COUNT(*) AS c FROM mercado_ativos GROUP BY classe").fetchall()}
        com_fund = conn.execute("SELECT COUNT(DISTINCT ticker) FROM mercado_fundamentos_historicos").fetchone()[0]
        com_div = conn.execute("SELECT COUNT(DISTINCT ticker) FROM mercado_dividendos_historicos").fetchone()[0]
        com_hist = conn.execute("SELECT COUNT(DISTINCT ticker) FROM precos_historicos").fetchone()[0]
        datas_snap = conn.execute("SELECT COUNT(DISTINCT data_ref) FROM mercado_snapshots").fetchone()[0]
        ult = conn.execute("SELECT * FROM mercado_snapshots ORDER BY id DESC LIMIT 1").fetchone()
    return {
        "total_ativos": int(total),
        "por_classe": por_cls,
        "com_fundamentos": int(com_fund),
        "com_dividendos": int(com_div),
        "com_historico": int(com_hist),
        "snapshots_salvos": int(datas_snap),
        "ultimo_snapshot": dict(ult) if ult else None,
    }


def expandir_historico_mercado_lote(lote: int = 10, db_path: str | None = None) -> dict:
    """Amplia progressivamente a cobertura histórica OHLCV dos ativos mais líquidos da B3 ainda sem série local."""
    from dados import coletar_historico_ativo_politica

    with conectar(db_path) as conn:
        com_hist = {r["ticker"].upper() for r in conn.execute("SELECT DISTINCT UPPER(ticker) AS ticker FROM precos_historicos").fetchall()}
        candidatos = conn.execute(
            """
            SELECT ticker, classe FROM mercado_ativos
            WHERE status_negociacao = 'ATIVO' AND classe IN ('acao_br', 'fii', 'fiagro', 'fi_infra', 'etf')
            ORDER BY liquidez_diaria DESC LIMIT 300
            """
        ).fetchall()

    pendentes = [dict(r) for r in candidatos if r["ticker"].upper() not in com_hist][: max(1, int(lote))]
    coletados = 0
    falhas = 0
    for it in pendentes:
        try:
            r = coletar_historico_ativo_politica(it["ticker"], classe=it["classe"], db_path=db_path)
            if r.get("inseridos", 0) > 0 or r.get("ok"):
                coletados += 1
            else:
                falhas += 1
        except Exception:
            falhas += 1
    return {"ok": True, "lote": len(pendentes), "coletados": coletados, "falhas": falhas}
