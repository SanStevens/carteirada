"""Lente dos Lobos 2.0 — Motores Analíticos Reais dos Grandes Investidores.

Cada metodologia é implementada com fórmulas documentadas, tratamento rigoroso de dados
ausentes (nunca transforma ausência em zero), separação estrita entre modelos matemáticos
e filosofias qualitativas, e bloco auditável `como_calculamos`.
"""
import math
from demonstracoes import carregar_demonstracao
from identidade import identificar_ativo


def _safe_div(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or abs(den) < 1e-12:
        return None
    return num / den


# ============================================================================
# 1. BENJAMIN GRAHAM
# ============================================================================

def avaliar_graham(ticker: str, demo: dict, ident: dict) -> dict:
    ttm = demo.get("ttm") or {}
    ext = demo.get("extras") or {}
    fund = demo.get("fundamentos") or {}

    preco = ext.get("close") or fund.get("preco")
    lpa = ext.get("lpa") if ext.get("lpa") is not None else fund.get("lpa")
    pvp = ext.get("pvp") if ext.get("pvp") is not None else fund.get("pvp")
    pl = ext.get("pl") if ext.get("pl") is not None else fund.get("pl")
    vpa = fund.get("vpa")
    if vpa is None and preco is not None and pvp is not None and abs(pvp) > 1e-9:
        vpa = preco / pvp
    if vpa is None and ttm.get("patrimonio_liquido") is not None and ttm.get("acoes_emitidas"):
        vpa = _safe_div(ttm["patrimonio_liquido"], ttm["acoes_emitidas"])

    liq_corr = ext.get("liquidez_corrente")
    if liq_corr is None:
        liq_corr = _safe_div(ttm.get("ativo_circulante"), ttm.get("passivo_circulante"))

    # NCAV (Net Current Asset Value per share) = (Ativo Circulante - Passivo Total) / Acoes
    ncav_por_acao = None
    if ttm.get("ativo_circulante") is not None and ttm.get("passivo_total") is not None and ttm.get("acoes_emitidas"):
        ncav_por_acao = _safe_div(ttm["ativo_circulante"] - ttm["passivo_total"], ttm["acoes_emitidas"])

    pl_x_pvp = (pl * pvp) if (pl is not None and pvp is not None and pl > 0 and pvp > 0) else None

    vi = None
    margem = None
    status = "CALCULADO"
    motivo = ""

    if lpa is None or vpa is None:
        status = "INDISPONIVEL"
        motivo = "LPA ou VPA indisponíveis nas fontes coletadas."
    elif lpa <= 0 or vpa <= 0:
        status = "NAO_APLICAVEL"
        motivo = (
            "Fórmula de Graham exige LPA > 0 e VPA > 0 "
            f"(LPA={lpa:.2f}, VPA={vpa:.2f}; empresa com prejuízo ou patrimônio líquido negativo)."
        )
    else:
        vi = math.sqrt(22.5 * lpa * vpa)
        if preco is not None and preco > 0:
            margem = ((vi - preco) / vi) * 100.0
        else:
            status = "APROXIMADO"
            motivo = "Preço atual indisponível para calcular margem de segurança."

    # Criterios do Investidor Defensivo (The Intelligent Investor, cap. 14)
    criterios_defensivo = [
        {
            "criterio": "P/L ≤ 15 (original EUA)",
            "passou": (0 < pl <= 15.0) if pl is not None else None,
            "valor": round(pl, 2) if pl is not None else None,
        },
        {
            "criterio": "P/VP ≤ 1,5 (ou P/L × P/VP ≤ 22,5)",
            "passou": (pl_x_pvp <= 22.5) if pl_x_pvp is not None else None,
            "valor": round(pl_x_pvp, 2) if pl_x_pvp is not None else None,
        },
        {
            "criterio": "Liquidez Corrente ≥ 2,0 (original EUA; BR costuma usar ≥ 1,5)",
            "passou": None if ident.get("eh_financeiro") else ((liq_corr >= 2.0) if liq_corr is not None else None),
            "valor": round(liq_corr, 2) if liq_corr is not None else None,
        },
        {
            "criterio": "Lucro positivo no período (LPA > 0)",
            "passou": (lpa > 0) if lpa is not None else None,
            "valor": round(lpa, 2) if lpa is not None else None,
        },
        {
            "criterio": "Pagamento de dividendos (DY > 0)",
            "passou": (ext.get("dy_pct") > 0) if ext.get("dy_pct") is not None else None,
            "valor": round(ext["dy_pct"], 2) if ext.get("dy_pct") is not None else None,
        },
    ]

    return {
        "metodologia": "Benjamin Graham",
        "tipo": "matematica",
        "referencia": "The Intelligent Investor (1949/1973), cap. 14 e 20",
        "status": status,
        "motivo": motivo,
        "valor_intrinseco": round(vi, 2) if vi is not None else None,
        "preco_atual": round(preco, 2) if preco is not None else None,
        "margem_seguranca_pct": round(margem, 2) if margem is not None else None,
        "pl": round(pl, 2) if pl is not None else None,
        "pvp": round(pvp, 2) if pvp is not None else None,
        "pl_x_pvp": round(pl_x_pvp, 2) if pl_x_pvp is not None else None,
        "liquidez_corrente": round(liq_corr, 2) if liq_corr is not None else None,
        "ncav_por_acao": round(ncav_por_acao, 2) if ncav_por_acao is not None else None,
        "criterios_defensivo": criterios_defensivo,
        "como_calculamos": {
            "formula": "VI = √(22,5 × LPA × VPA)  |  MS = (VI − Preço) / VI × 100",
            "variaveis": {"LPA": lpa, "VPA": vpa, "Preco": preco},
            "substituicao": (
                f"VI = √(22,5 × {lpa:.2f} × {vpa:.2f}) = {vi:.2f}"
                if vi is not None
                else "Não aplicável / dados insuficientes"
            ),
            "fonte": ext.get("fonte") or fund.get("fonte") or "SQLite local",
            "premissas": "Constante 22,5 deriva de P/L ≤ 15 e P/VP ≤ 1,5 (critério histórico EUA).",
            "limitacoes": "Não captura crescimento futuro nem ativos intangíveis; inadequada para empresas com prejuízo, PL negativo ou FIIs.",
        },
    }


# ============================================================================
# 2. WARREN BUFFETT (Qualidade Empresarial & Owner Earnings)
# ============================================================================

def avaliar_buffett(ticker: str, demo: dict, ident: dict) -> dict:
    ttm = demo.get("ttm") or {}
    ext = demo.get("extras") or {}
    fund = demo.get("fundamentos") or {}

    roic = ext.get("roic") if ext.get("roic") is not None else fund.get("roic")
    roe = ext.get("roe") if ext.get("roe") is not None else fund.get("roe")
    m_op = ext.get("margem_operacional")
    m_liq = ext.get("margem_liquida")
    div_pl = ext.get("div_pl") if ext.get("div_pl") is not None else fund.get("div_pl")

    ll = ttm.get("lucro_liquido")
    fco = ttm.get("fco")
    capex = ttm.get("capex")  # geralmente negativo na DFC
    deprec = ttm.get("depreciacao")
    fcf = ext.get("fcf")

    # Conversao de lucro em caixa (FCO / LL)
    conv_caixa = _safe_div(fco, ll) if (ll is not None and ll > 0 and fco is not None) else None

    # Owner Earnings = LL + D&A - Capex_manutencao - Delta_CG
    # Nota contabil: FCO ja inclui LL + D&A - Delta_CG; logo FCO - |Capex| aproxima OE sem dupla contagem de D&A.
    oe = None
    oe_status = "INDISPONIVEL"
    oe_nota = "Capex de manutenção não divulgado separadamente; dados de FCO/Capex ausentes."
    if fco is not None and capex is not None:
        capex_abs = abs(capex)
        oe = fco - capex_abs
        oe_status = "ESTIMADO"
        oe_nota = (
            "Estimado via FCO − |Capex total| (evitando dupla contagem de D&A e ΔCG já refletidos no FCO). "
            "Capex de manutenção isolado não é divulgado em balanços padronizados."
        )
    elif fcf is not None:
        oe = fcf
        oe_status = "ESTIMADO"
        oe_nota = "Aproximado pelo Free Cash Flow (FCO − Capex total)."

    evidencias = []
    alertas = []
    if roic is not None:
        if roic >= 15:
            evidencias.append(f"ROIC elevado ({roic:.1f}%), requer verificação de consistência e endividamento.")
        elif roic < 8:
            alertas.append(f"ROIC baixo ({roic:.1f}%): retorno sobre capital abaixo do custo de oportunidade típico.")
    if conv_caixa is not None:
        if conv_caixa >= 0.9:
            evidencias.append(f"Boa conversão de lucro em caixa (FCO/LL = {conv_caixa:.2f}x).")
        elif conv_caixa < 0.6:
            alertas.append(f"Conversão fraca de lucro em caixa (FCO/LL = {conv_caixa:.2f}x).")
    if not ident.get("eh_financeiro") and div_pl is not None and div_pl > 1.5:
        alertas.append(f"Dependência relevante de endividamento (Dív/PL = {div_pl:.2f}x).")

    status = "CALCULADO" if any(v is not None for v in (roic, roe, oe, m_op)) else "INDISPONIVEL"
    return {
        "metodologia": "Warren Buffett",
        "tipo": "matematica",
        "referencia": "Carta aos Acionistas da Berkshire Hathaway (1986) — Owner Earnings e Qualidade",
        "status": status,
        "roic_pct": round(roic, 2) if roic is not None else None,
        "roe_pct": round(roe, 2) if roe is not None else None,
        "margem_operacional_pct": round(m_op, 2) if m_op is not None else None,
        "margem_liquida_pct": round(m_liq, 2) if m_liq is not None else None,
        "conversao_lucro_caixa": round(conv_caixa, 2) if conv_caixa is not None else None,
        "owner_earnings": round(oe, 2) if oe is not None else None,
        "owner_earnings_status": oe_status,
        "owner_earnings_nota": oe_nota,
        "div_pl": round(div_pl, 2) if div_pl is not None else None,
        "evidencias": evidencias,
        "alertas": alertas,
        "como_calculamos": {
            "formula": "OE = LL + D&A − Capex_manutenção − ΔCG  ≈  FCO − |Capex|  |  Conversão = FCO / LL",
            "variaveis": {"FCO": fco, "Capex": capex, "LL": ll, "ROIC": roic, "ROE": roe},
            "fonte": ext.get("fonte") or "SQLite local",
            "premissas": "Usa FCO − |Capex| para evitar dupla contagem de depreciação e capital de giro.",
            "limitacoes": "ROIC isolado > 15% não define excelência; análise completa exige histórico plurianual de margens e vantagem competitiva.",
        },
    }


# ============================================================================
# 3. JOSEPH PIOTROSKI (F-Score 0 a 9)
# ============================================================================

def avaliar_piotroski(ticker: str, demo: dict, ident: dict) -> dict:
    """Calcula os 9 critérios reais de Piotroski (2000). Dados ausentes ficam None (nunca 0 automático).

    Prioriza dois exercícios anuais comparáveis (ex: CVM DFP 2024 vs 2023) quando disponíveis,
    garantindo mesma base contábil consolidada.
    """
    anuais = [a for a in (demo.get("anteriores") or []) if a.get("tipo_periodo") == "anual"]
    anuais.sort(key=lambda x: str(x.get("periodo") or ""), reverse=True)
    if len(anuais) >= 2:
        t0, t1 = anuais[0], anuais[1]
    else:
        t0 = demo.get("ttm") or (anuais[0] if anuais else {})
        t1 = (demo.get("anteriores") or [None])[0] or {}
    ext = demo.get("extras") or {}

    at0 = t0.get("ativo_total")
    at1 = t1.get("ativo_total")
    ll0 = t0.get("lucro_liquido")
    ll1 = t1.get("lucro_liquido")
    fco0 = t0.get("fco")

    roa0 = _safe_div(ll0, at0)
    if roa0 is None and ext.get("roa") is not None:
        roa0 = ext["roa"] / 100.0
    roa1 = _safe_div(ll1, at1)

    alav0 = _safe_div(t0.get("divida_lp"), at0)
    alav1 = _safe_div(t1.get("divida_lp"), at1)

    lc0 = _safe_div(t0.get("ativo_circulante"), t0.get("passivo_circulante"))
    if lc0 is None:
        lc0 = ext.get("liquidez_corrente")
    lc1 = _safe_div(t1.get("ativo_circulante"), t1.get("passivo_circulante"))

    ac0 = t0.get("acoes_emitidas")
    ac1 = t1.get("acoes_emitidas")

    mb0 = _safe_div(t0.get("lucro_bruto"), t0.get("receita"))
    if mb0 is None and ext.get("margem_bruta") is not None:
        mb0 = ext["margem_bruta"] / 100.0
    mb1 = _safe_div(t1.get("lucro_bruto"), t1.get("receita"))

    ga0 = _safe_div(t0.get("receita"), at0)
    ga1 = _safe_div(t1.get("receita"), at1)

    def _criterio(nome: str, grupo: str, cond, detalhe: str):
        return {
            "criterio": nome,
            "grupo": grupo,
            "ponto": (1 if cond else 0) if cond is not None else None,
            "status": "CALCULADO" if cond is not None else "INDISPONIVEL",
            "detalhe": detalhe,
        }

    criterios = [
        _criterio(
            "ROA positivo",
            "Lucratividade",
            (roa0 > 0) if roa0 is not None else None,
            f"ROA atual = {roa0 * 100:.2f}%" if roa0 is not None else "Ativo total ou lucro líquido ausente",
        ),
        _criterio(
            "Fluxo de Caixa Operacional positivo",
            "Lucratividade",
            (fco0 > 0) if fco0 is not None else None,
            f"FCO = {fco0:,.0f}" if fco0 is not None else "FCO ausente",
        ),
        _criterio(
            "Melhoria do ROA (ΔROA > 0)",
            "Lucratividade",
            (roa0 > roa1) if (roa0 is not None and roa1 is not None) else None,
            f"ROA {roa1 * 100:.2f}% → {roa0 * 100:.2f}%" if (roa0 is not None and roa1 is not None) else "Período anterior ausente",
        ),
        _criterio(
            "Qualidade dos lucros (FCO > Lucro Líquido)",
            "Lucratividade",
            (fco0 > ll0) if (fco0 is not None and ll0 is not None) else None,
            f"FCO ({fco0:,.0f}) vs LL ({ll0:,.0f})" if (fco0 is not None and ll0 is not None) else "FCO ou LL ausente",
        ),
        _criterio(
            "Redução da alavancagem (Dívida LP / Ativo)",
            "Alavancagem e Liquidez",
            (alav0 < alav1) if (alav0 is not None and alav1 is not None) else None,
            f"{alav1 * 100:.1f}% → {alav0 * 100:.1f}%" if (alav0 is not None and alav1 is not None) else "Período anterior ausente",
        ),
        _criterio(
            "Melhoria da liquidez corrente",
            "Alavancagem e Liquidez",
            (lc0 > lc1) if (lc0 is not None and lc1 is not None) else None,
            f"{lc1:.2f}x → {lc0:.2f}x" if (lc0 is not None and lc1 is not None) else "Período anterior ausente",
        ),
        _criterio(
            "Ausência de emissão de novas ações",
            "Alavancagem e Liquidez",
            (ac0 <= ac1) if (ac0 is not None and ac1 is not None) else None,
            f"Ações {ac1:,.0f} → {ac0:,.0f}" if (ac0 is not None and ac1 is not None) else "Base acionária anterior ausente",
        ),
        _criterio(
            "Melhoria da margem bruta",
            "Eficiência Operacional",
            (mb0 > mb1) if (mb0 is not None and mb1 is not None) else None,
            f"{mb1 * 100:.1f}% → {mb0 * 100:.1f}%" if (mb0 is not None and mb1 is not None) else "Margem bruta anterior ausente",
        ),
        _criterio(
            "Melhoria do giro dos ativos (Receita / Ativo)",
            "Eficiência Operacional",
            (ga0 > ga1) if (ga0 is not None and ga1 is not None) else None,
            f"{ga1:.2f}x → {ga0:.2f}x" if (ga0 is not None and ga1 is not None) else "Período anterior ausente",
        ),
    ]

    avaliados = [c for c in criterios if c["ponto"] is not None]
    pontos = sum(c["ponto"] for c in avaliados)
    n_av = len(avaliados)
    status = "CALCULADO" if n_av == 9 else ("PARCIAL" if n_av > 0 else "INDISPONIVEL")

    return {
        "metodologia": "Joseph Piotroski (F-Score)",
        "tipo": "matematica",
        "referencia": "Piotroski, J. D. (2000). Value Investing: The Use of Historical Financial Statement Information to Separate Winners from Losers.",
        "status": status,
        "pontos": pontos if n_av > 0 else None,
        "avaliados": n_av,
        "maximo": 9,
        "resumo": f"{pontos}/{n_av} critérios positivos ({n_av}/9 avaliados)" if n_av > 0 else "Dados contábeis insuficientes",
        "periodos_comparados": [t1.get("periodo", "—"), t0.get("periodo", "TTM")],
        "criterios": criterios,
        "como_calculamos": {
            "formula": "F-Score = Σ 9 testes binários contábeis (Lucratividade 4 + Liquidez/Dívida 3 + Eficiência 2)",
            "fonte": t0.get("fonte") or ext.get("fonte") or "SQLite local",
            "premissas": "Critérios sem período anterior permanecem como INDISPONÍVEL e nunca recebem 0 automático.",
            "limitacoes": "Baseado em demonstrações históricas; mudanças operacionais recentes demoram a aparecer.",
        },
    }


# ============================================================================
# 4. EDWARD ALTMAN (Z-Score)
# ============================================================================

def avaliar_altman(ticker: str, demo: dict, ident: dict) -> dict:
    """Calcula Altman Z-Score clássico. Bloqueia aplicação em bancos, seguradoras e FIIs."""
    if ident.get("eh_financeiro"):
        return {
            "metodologia": "Edward Altman (Z-Score)",
            "tipo": "matematica",
            "referencia": "Altman, E. I. (1968). Financial Ratios, Discriminant Analysis and the Prediction of Corporate Bankruptcy.",
            "status": "NAO_APLICAVEL",
            "z_score": None,
            "zona": "Não aplicável",
            "motivo": (
                f"Z-Score de Altman NÃO se aplica a {ident.get('setor_nome')} "
                "(instituições financeiras, seguradoras e FIIs possuem estrutura de balanço incompatível)."
            ),
            "componentes": {},
        }

    t0 = demo.get("ttm") or {}
    at = t0.get("ativo_total")
    ac = t0.get("ativo_circulante")
    pc = t0.get("passivo_circulante")
    pt = t0.get("passivo_total")
    lr = t0.get("lucros_retidos")
    ebit = t0.get("ebit")
    vm = t0.get("valor_mercado") or (demo.get("extras") or {}).get("market_cap")
    rec = t0.get("receita")

    if not at or at <= 0 or not pt or pt <= 0:
        return {
            "metodologia": "Edward Altman (Z-Score)",
            "tipo": "matematica",
            "status": "INDISPONIVEL",
            "z_score": None,
            "zona": "Indisponível",
            "motivo": "Ativo total ou passivo total ausente/inválido.",
            "componentes": {},
        }

    x1 = _safe_div((ac - pc) if (ac is not None and pc is not None) else None, at)
    x2 = _safe_div(lr, at)
    x3 = _safe_div(ebit, at)
    x4 = _safe_div(vm, pt)
    x5 = _safe_div(rec, at)

    faltando = [k for k, v in (("X1(CG/AT)", x1), ("X2(LR/AT)", x2), ("X3(EBIT/AT)", x3), ("X4(VM/PT)", x4), ("X5(Rec/AT)", x5)) if v is None]
    if faltando:
        return {
            "metodologia": "Edward Altman (Z-Score)",
            "tipo": "matematica",
            "status": "INDISPONIVEL",
            "z_score": None,
            "zona": "Indisponível",
            "motivo": f"Componentes ausentes no balanço: {', '.join(faltando)}.",
            "componentes": {"X1": x1, "X2": x2, "X3": x3, "X4": x4, "X5": x5},
        }

    z = 1.2 * x1 + 1.4 * x2 + 3.3 * x3 + 0.6 * x4 + 1.0 * x5  # type: ignore
    if z > 2.99:
        zona = "Zona Segura (Z > 2,99)"
    elif z >= 1.81:
        zona = "Zona Cinzenta (1,81 ≤ Z ≤ 2,99)"
    else:
        zona = "Zona de Atenção / Estresse (Z < 1,81)"

    return {
        "metodologia": "Edward Altman (Z-Score)",
        "tipo": "matematica",
        "referencia": "Altman, E. I. (1968), Journal of Finance.",
        "status": "CALCULADO",
        "z_score": round(z, 3),
        "zona": zona,
        "componentes": {
            "X1_cg_at": round(x1, 4),   # type: ignore
            "X2_lr_at": round(x2, 4),   # type: ignore
            "X3_ebit_at": round(x3, 4), # type: ignore
            "X4_vm_pt": round(x4, 4),   # type: ignore
            "X5_rec_at": round(x5, 4),  # type: ignore
        },
        "como_calculamos": {
            "formula": "Z = 1,2·X1 + 1,4·X2 + 3,3·X3 + 0,6·X4 + 1,0·X5",
            "substituicao": f"Z = 1,2({x1:.3f}) + 1,4({x2:.3f}) + 3,3({x3:.3f}) + 0,6({x4:.3f}) + 1,0({x5:.3f}) = {z:.3f}",
            "fonte": t0.get("fonte") or "SQLite local",
            "premissas": "Calibrado originalmente em empresas industriais listadas nos EUA.",
            "limitacoes": "Não representa probabilidade percentual direta de falência; não aplicável a bancos, seguradoras ou FIIs.",
        },
    }


# ============================================================================
# 5. OUTRAS METODOLOGIAS PERTINENTES (Matemáticas vs Qualitativas)
# ============================================================================

def avaliar_greenblatt(ticker: str, demo: dict, ident: dict) -> dict:
    """Joel Greenblatt — Magic Formula (Earnings Yield = EBIT/EV e Return on Capital = ROIC)."""
    if ident.get("eh_financeiro"):
        return {
            "metodologia": "Joel Greenblatt (Magic Formula)",
            "tipo": "matematica",
            "status": "NAO_APLICAVEL",
            "motivo": "A Magic Formula exclui instituições financeiras e utilidades reguladas por estrutura de capital distinta.",
        }
    t0 = demo.get("ttm") or {}
    ext = demo.get("extras") or {}
    ebit = t0.get("ebit")
    ev = ext.get("ev")
    roic = ext.get("roic")
    ey = _safe_div(ebit, ev) * 100.0 if (ebit is not None and ev is not None and ev > 0) else None
    status = "CALCULADO" if (ey is not None and roic is not None) else ("PARCIAL" if (ey is not None or roic is not None) else "INDISPONIVEL")
    return {
        "metodologia": "Joel Greenblatt (Magic Formula)",
        "tipo": "matematica",
        "referencia": "Greenblatt, J. (2005). The Little Book That Beats the Market.",
        "status": status,
        "earnings_yield_pct": round(ey, 2) if ey is not None else None,
        "roic_pct": round(roic, 2) if roic is not None else None,
        "como_calculamos": {
            "formula": "Earnings Yield = EBIT / Enterprise Value  |  Retorno sobre Capital = ROIC",
            "variaveis": {"EBIT": ebit, "EV": ev, "ROIC": roic},
            "limitacoes": "Fórmula original classifica o universo inteiro por soma de rankings; isoladamente mostra os dois pilares.",
        },
    }


def avaliar_lynch(ticker: str, demo: dict) -> dict:
    """Peter Lynch — PEG Ratio (P/L dividido pelo crescimento anual de lucros %)."""
    ext = demo.get("extras") or {}
    pl = ext.get("pl")
    cresc = ext.get("eps_growth_yoy")
    peg = None
    status = "INDISPONIVEL"
    motivo = ""
    if pl is None or cresc is None:
        motivo = "P/L ou taxa de crescimento do LPA indisponíveis."
    elif pl <= 0 or cresc <= 0:
        status = "NAO_APLICAVEL"
        motivo = f"PEG exige P/L > 0 e crescimento > 0 (P/L={pl:.1f}, Cresc. LPA={cresc:.1f}%)."
    else:
        peg = pl / cresc
        status = "CALCULADO"
    return {
        "metodologia": "Peter Lynch (PEG Ratio)",
        "tipo": "matematica",
        "referencia": "Lynch, P. (1989). One Up on Wall Street.",
        "status": status,
        "motivo": motivo,
        "pl": round(pl, 2) if pl is not None else None,
        "crescimento_lpa_pct": round(cresc, 2) if cresc is not None else None,
        "peg": round(peg, 3) if peg is not None else None,
        "como_calculamos": {
            "formula": "PEG = (P/L) / Crescimento_Anual_LPA(%)",
            "premissas": "Lynch considerava PEG ≈ 1,0 como preço justo para crescimento; abaixo de 1,0 indica potencial desconto frente ao crescimento.",
            "limitacoes": "Crescimento de 1 ano (YoY) é mais volátil que CAGR de 3–5 anos; distorce em ciclos de commodities.",
        },
    }


def memoria_b3(ticker: str) -> dict | None:
    """Preço e proventos do papel tirados da memória local da B3 (COTAHIST + eventos), na base de ações de hoje."""
    try:
        import bolsa_ajuste as ba
        r = ba.renda_por_ano(ticker)
    except Exception:
        return None
    if not r or not r.get("ok") or not r.get("preco"):
        return None
    completos = [a for a in r.get("anos") or [] if not a.get("parcial")]
    ult5 = completos[-5:]
    dpa5 = sum(a["valor"] for a in ult5) / len(ult5) if len(ult5) == 5 else None
    preco, quando, fonte_preco = r["preco"], None, "fechamento oficial da B3"
    try:
        from preco import preco_atual
        pa = preco_atual(ticker)
        if pa and pa.get("preco"):
            preco, quando, fonte_preco = float(pa["preco"]), pa["quando"], pa["fonte"]
    except Exception:
        pass
    dpa12 = r.get("dpa_12m")
    return {
        "preco": preco,
        "preco_quando": quando,
        "preco_fonte": fonte_preco,
        "dpa_12m": dpa12,
        "dy_12m": round(dpa12 / preco * 100, 2) if dpa12 and preco else r.get("dy_12m"),
        "dpa_medio_5a": round(dpa5, 6) if dpa5 is not None else None,
        "anos_media": [a["ano"] for a in ult5] if dpa5 is not None else [],
        "dy_medio_5a": r.get("dy_medio_5a"),
        "sequencia": r.get("sequencia"),
        "cortes_10a": r.get("cortes_10a"),
        "cagr_5a": r.get("cagr_5a"),
        "pagamentos_ultimo_ano": completos[-1]["pagamentos"] if completos else None,
        "fonte": f"Proventos: memória local da B3 · preço: {fonte_preco}",
    }


def avaliar_bazin(ticker: str, demo: dict, b3: dict | None = None) -> dict:
    """Décio Bazin — Preço-Teto = dividendo anual por ação / 6%.

    Com a memória da B3, o dividendo é a média dos 5 últimos anos fechados (um dividendo extra
    num ano só não infla o teto); o teto pelos últimos 12 meses aparece junto para comparar.
    """
    base = {
        "metodologia": "Décio Bazin (Preço-Teto 6%)",
        "tipo": "matematica",
        "referencia": "Bazin, D. (1992). Faça Fortuna com Ações Antes que Seja Tarde.",
    }
    ext = demo.get("extras") or {}
    if b3 and (b3.get("dpa_medio_5a") or b3.get("dpa_12m")):
        preco = float(b3["preco"])
        dpa5, dpa12 = b3.get("dpa_medio_5a"), b3.get("dpa_12m")
        dpa = dpa5 if dpa5 else dpa12
        regua = "média dos 5 últimos anos" if dpa5 else "últimos 12 meses (menos de 5 anos de histórico)"
        teto = dpa / 0.06 if dpa and dpa > 0 else 0.0
        teto12 = dpa12 / 0.06 if dpa12 and dpa12 > 0 else None
        margem = (teto - preco) / teto * 100.0 if teto > 0 else None
        extra = bool(dpa5 and dpa12 and dpa12 > dpa5 * 1.5)
        return {
            **base,
            "status": "CALCULADO" if teto > 0 else "NAO_APLICAVEL",
            "motivo": "" if teto > 0 else "O papel não pagou proventos no período.",
            "preco": round(preco, 2),
            "dividendo_por_acao_est": round(dpa, 4),
            "dividend_yield_pct": round(dpa / preco * 100, 2) if preco else None,
            "preco_teto": round(teto, 2),
            "preco_teto_12m": round(teto12, 2) if teto12 else None,
            "margem_teto_pct": round(margem, 2) if margem is not None else None,
            "regua": regua,
            "dividendo_extra_12m": extra,
            "anos_pagando_seguidos": b3.get("sequencia"),
            "cortes_10a": b3.get("cortes_10a"),
            "fonte": b3.get("fonte"),
            "como_calculamos": {
                "formula": "Preço-Teto = Dividendo anual por ação / 0,06",
                "substituicao": f"Preço-Teto = {dpa:.4f} / 0,06 = {teto:.2f}  (dividendo: {regua})",
                "anos_da_media": b3.get("anos_media"),
                "limitacoes": ("Os últimos 12 meses pagaram bem acima da média: pode ter dividendo extraordinário, não conte com ele todo ano. "
                               if extra else "") + "Bazin olha só o dividendo: confira se o lucro sustenta o pagamento (Buffett/Piotroski ao lado).",
            },
        }
    preco = ext.get("close")
    dy = ext.get("dy_pct")
    if preco is None or preco <= 0 or dy is None:
        return {**base, "status": "INDISPONIVEL",
                "motivo": "Sem preço ou proventos: a memória da B3 ainda não tem este papel."}
    dpa = preco * (dy / 100.0)
    preco_teto = dpa / 0.06 if dpa > 0 else 0.0
    margem = ((preco_teto - preco) / preco_teto * 100.0) if preco_teto > 0 else None
    return {
        **base,
        "status": "CALCULADO",
        "dividend_yield_pct": round(dy, 2),
        "dividendo_por_acao_est": round(dpa, 2),
        "preco_teto": round(preco_teto, 2),
        "margem_teto_pct": round(margem, 2) if margem is not None else None,
        "como_calculamos": {
            "formula": "Preço-Teto = Dividendo_Anual_por_Ação / 0,06",
            "substituicao": f"Preço-Teto = {dpa:.2f} / 0,06 = {preco_teto:.2f}",
            "limitacoes": "Usa DY dos últimos 12 meses; dividendos extraordinários inflacionam artificialmente o preço-teto.",
        },
    }


def filosofias_qualitativas() -> list[dict]:
    """Filosofias documentadas separadas rigorosamente de modelos matemáticos (zero notas fictícias)."""
    return [
        {
            "id": "pabrai",
            "autor": "Mohnish Pabrai",
            "tipo": "filosofia_qualitativa",
            "nome": "Assimetria & Margem de Segurança (Dhandho)",
            "referencia": "The Dhandho Investor (2007)",
            "foco": "Negócios simples com alta assimetria ('cara eu ganho muito, coroa eu perco pouco') e baixo risco de perda permanente.",
            "como_observar": "Cruzar desconto de Graham/NCAV com baixo endividamento e caixa livre positivo.",
        },
        {
            "id": "marks",
            "autor": "Howard Marks",
            "tipo": "filosofia_qualitativa",
            "nome": "Ciclos de Mercado e Percepção de Risco",
            "referencia": "The Most Important Thing (2011) e Mastering the Market Cycle (2018)",
            "foco": "Identificar em que ponto do ciclo de crédito, juros e otimismo o mercado está — risco é maior quando todos acham que não há risco.",
            "como_observar": "Usar a aba Semelhança Macro e spreads de juros/volatilidade.",
        },
        {
            "id": "dalio",
            "autor": "Ray Dalio",
            "tipo": "filosofia_qualitativa",
            "nome": "Ciclos Econômicos e Exposição Macro (All Weather)",
            "referencia": "Principles for Navigating Big Debt Crises (2018)",
            "foco": "Equilibrar a carteira para 4 regimes: crescimento acima/abaixo do esperado e inflação acima/abaixo do esperado.",
            "como_observar": "Usar a matriz de sensibilidade macro e contribuição ao risco de Markowitz.",
        },
        {
            "id": "burry",
            "autor": "Michael Burry",
            "tipo": "filosofia_qualitativa",
            "nome": "Distorções de Valuation e Análise Contrária",
            "referencia": "Cartas da Scion Capital (2000–2008)",
            "foco": "Analisar balanços de empresas ignoradas ou estressadas buscando divergência entre preço de mercado e valor dos ativos/caixa.",
            "como_observar": "Comparar P/VP, NCAV de Graham e Fluxo de Caixa Livre vs endividamento.",
        },
        {
            "id": "soros",
            "autor": "George Soros",
            "tipo": "filosofia_qualitativa",
            "nome": "Reflexividade e Dinâmica Macroeconômica",
            "referencia": "The Alchemy of Finance (1987)",
            "foco": "Preços de mercado não apenas refletem fundamentos — também alteram os próprios fundamentos (custo de capital, crédito, câmbio).",
            "como_observar": "Monitorar ciclos de câmbio, juros e fluxo de notícias direcionais.",
        },
    ]


def avaliar_fundo(ticker: str, b3: dict | None, fundo: dict | None) -> dict:
    """Lente de FII/Fiagro: preço contra o patrimônio (P/VP), constância dos rendimentos e patrimônio da cota no tempo."""
    base = {"metodologia": "Fundo imobiliário / Fiagro (P/VP e constância)", "tipo": "matematica",
            "referencia": "Informe mensal da CVM + cotações e proventos oficiais da B3."}
    fundo = fundo or {}
    preco = (b3 or {}).get("preco")
    if not preco and not fundo.get("ok"):
        return {**base, "status": "INDISPONIVEL", "motivo": fundo.get("motivo") or "Sem preço na memória da B3."}
    pvp = round(preco / fundo["vp_cota"], 3) if preco and fundo.get("ok") and fundo.get("vp_cota") else None
    if pvp is None:
        faixa = None
    elif pvp < 0.9:
        faixa = "abaixo do patrimônio (desconto)"
    elif pvp <= 1.1:
        faixa = "perto do patrimônio"
    else:
        faixa = "acima do patrimônio (ágio)"
    sinais = []
    var = fundo.get("variacao_vp_12m_pct")
    if var is not None and var <= -5:
        sinais.append(f"A cota patrimonial encolheu {abs(var):.1f}% em 12 meses: parte do rendimento pode estar saindo do patrimônio.")
    if pvp is not None and pvp < 0.8:
        sinais.append("Desconto grande sobre o patrimônio: o mercado pode estar precificando calote, vacância ou ativo superavaliado. Vale ler o relatório do fundo.")
    if b3 and b3.get("dpa_12m") and b3.get("dpa_medio_5a") and b3["dpa_12m"] < b3["dpa_medio_5a"] * 0.75:
        sinais.append("Os últimos 12 meses pagaram bem menos que a média de 5 anos.")
    return {
        **base,
        "status": "CALCULADO" if (pvp is not None or (b3 or {}).get("dy_12m") is not None) else "PARCIAL",
        "motivo": "" if fundo.get("ok") else fundo.get("motivo", ""),
        "preco": round(preco, 2) if preco else None,
        "vp_cota": round(fundo["vp_cota"], 2) if fundo.get("vp_cota") else None,
        "p_vp": pvp,
        "faixa_p_vp": faixa,
        "variacao_vp_12m_pct": var,
        "dy_12m_pct": (b3 or {}).get("dy_12m"),
        "dy_medio_5a_pct": (b3 or {}).get("dy_medio_5a"),
        "pagamentos_ultimo_ano": (b3 or {}).get("pagamentos_ultimo_ano"),
        "anos_pagando_seguidos": (b3 or {}).get("sequencia"),
        "cotistas": int(fundo["cotistas"]) if fundo.get("cotistas") else None,
        "segmento_declarado": fundo.get("segmento"),
        "nome_cvm": fundo.get("nome"),
        "tipo_fundo": fundo.get("tipo"),
        "sinais": sinais,
        "fonte": " + ".join(x for x in [fundo.get("fonte"), (b3 or {}).get("fonte")] if x),
        "como_calculamos": {
            "formula": "P/VP = preço na B3 ÷ valor patrimonial da cota (CVM)",
            "substituicao": f"P/VP = {preco:.2f} ÷ {fundo['vp_cota']:.2f} = {pvp:.2f}" if pvp is not None else "Sem valor patrimonial oficial ligado a este papel.",
            "limitacoes": "O valor patrimonial é o do último informe entregue à CVM (sai com cerca de 1 a 2 meses de atraso) e depende da avaliação dos ativos feita pelo próprio fundo.",
        },
    }


# ============================================================================
# 6. CRUZAMENTO DAS LENTES (com detecção explícita de divergências)
# ============================================================================

LENTES_DE_EMPRESA = {
    "graham": "Benjamin Graham (Valor Intrínseco)",
    "buffett": "Warren Buffett (Qualidade e Fosso)",
    "piotroski": "Joseph Piotroski (F-Score)",
    "altman": "Edward Altman (Z-Score)",
    "greenblatt": "Joel Greenblatt (Magic Formula)",
    "lynch": "Peter Lynch (PEG)",
}


def _lentes_de_fundo(tk: str, ident: dict, b3: dict | None) -> dict:
    try:
        from fii_cvm import dados_fundo
        fundo = dados_fundo(tk)
    except Exception as e:
        fundo = {"ok": False, "motivo": f"Informe da CVM indisponível agora ({e.__class__.__name__})."}
    metodologias = {k: {"metodologia": nome, "tipo": "matematica", "status": "NAO_APLICAVEL",
                        "motivo": "Lente feita para balanço de empresa; fundo não tem lucro por ação nem dívida operacional. Veja a lente de fundo."}
                    for k, nome in LENTES_DE_EMPRESA.items()}
    metodologias = {"fundo": avaliar_fundo(tk, b3, fundo), "bazin": avaliar_bazin(tk, {}, b3), **metodologias}
    divergencias = []
    f, bz = metodologias["fundo"], metodologias["bazin"]
    if bz.get("margem_teto_pct") is not None and bz["margem_teto_pct"] > 20 and f.get("variacao_vp_12m_pct") is not None and f["variacao_vp_12m_pct"] <= -5:
        divergencias.append("Divergência Bazin × patrimônio: o rendimento parece farto, mas a cota patrimonial está encolhendo. Confira se o fundo distribui mais do que ganha.")
    return {"ticker": tk, "identidade": ident,
            "aviso": "Cruzamento analítico aberto, sem nota geral arbitrária. Não constitui recomendação.",
            "metodologias": metodologias, "divergencias": divergencias}


def classe_do_papel(ticker: str) -> str:
    """Classe pelo cadastro da carteira; fora dela, pelo ISIN da B3 (CTF = cota de fundo)."""
    tk = ticker.strip().upper()
    try:
        from db import conectar
        with conectar() as c:
            r = c.execute("SELECT classe FROM ativos WHERE UPPER(ticker) = ? LIMIT 1", (tk,)).fetchone()
        if r and r["classe"]:
            return r["classe"]
    except Exception:
        pass
    try:
        from fii_cvm import isin_do_ticker
        isin = isin_do_ticker(tk) or ""
        if isin[6:9] == "CTF":
            return "fii"
    except Exception:
        pass
    return "acao_br"


def cruzar_lentes_empresa(ticker: str, classe: str = "acao_br", setor: str = "", db_path: str | None = None) -> dict:
    """Executa simultaneamente todas as metodologias aplicáveis e explica divergências reais."""
    tk = ticker.strip().upper()
    ident = identificar_ativo(tk, classe=classe, setor_informado=setor)
    if classe == "acao_br":
        try:
            from demonstracoes import garantir_demonstracao
            garantir_demonstracao(tk, db_path=db_path)  # empresa fora da carteira: busca o balanço uma vez
        except Exception:
            pass
    b3 = memoria_b3(tk)
    if classe == "fii":
        return _lentes_de_fundo(tk, ident, b3)
    demo = carregar_demonstracao(tk, db_path=db_path, preco_ref=(b3 or {}).get("preco"))

    graham = avaliar_graham(tk, demo, ident)
    buffett = avaliar_buffett(tk, demo, ident)
    piotroski = avaliar_piotroski(tk, demo, ident)
    altman = avaliar_altman(tk, demo, ident)
    greenblatt = avaliar_greenblatt(tk, demo, ident)
    lynch = avaliar_lynch(tk, demo)
    bazin = avaliar_bazin(tk, demo, b3)

    # Deteccao explicita de divergencias (nunca esconde em nota unica arbitraria!)
    divergencias = []
    ms = graham.get("margem_seguranca_pct")
    roic = buffett.get("roic_pct")
    f_pts = piotroski.get("pontos")
    f_av = piotroski.get("avaliados") or 0
    z = altman.get("z_score")

    if ms is not None and ms >= 20:
        if f_pts is not None and f_av >= 3 and (f_pts / f_av) < 0.5:
            divergencias.append(
                f"Divergência Graham × Piotroski: ação apresenta desconto por Graham (+{ms:.1f}%), "
                f"mas deterioração operacional em Piotroski ({f_pts}/{f_av}) — atenção a possível armadilha de valor (value trap)."
            )
        if z is not None and z < 1.81:
            divergencias.append(
                f"Divergência Graham × Altman: desconto por Graham (+{ms:.1f}%), porém Z-Score em Zona de Atenção ({z:.2f})."
            )
    if roic is not None and roic >= 15 and ms is not None and ms < -15:
        divergencias.append(
            f"Divergência Buffett × Graham: qualidade operacional elevada (ROIC {roic:.1f}%), "
            f"porém negociando acima do valor intrínseco clássico de Graham ({ms:.1f}%)."
        )
    if bazin.get("margem_teto_pct") is not None and bazin["margem_teto_pct"] > 20 and buffett.get("conversao_lucro_caixa") is not None and buffett["conversao_lucro_caixa"] < 0.5:
        divergencias.append(
            "Divergência Bazin × Buffett: Dividend Yield elevado, mas baixa conversão de lucro em caixa — verificar sustentabilidade dos dividendos."
        )

    origem = {}
    for k, v in ((demo.get("ttm") or {}).get("derivados") or {}).items():
        origem[k] = v
    for k, v in ((demo.get("extras") or {}).get("derivados_cvm") or {}).items():
        origem[k] = v
    return {
        "ticker": tk,
        "identidade": ident,
        "origem_dados": {
            "fontes": [x for x in [(demo.get("ttm") or {}).get("fonte"), (b3 or {}).get("fonte"),
                                   "Balanços anuais CVM (DFP)" if demo.get("anteriores") else None] if x],
            "calculados_aqui": origem,
        },
        "aviso": "Cruzamento analítico aberto — divergências são exibidas explicitamente sem nota geral arbitrária. Não constitui recomendação.",
        "metodologias": {
            "graham": graham,
            "buffett": buffett,
            "piotroski": piotroski,
            "altman": altman,
            "greenblatt": greenblatt,
            "lynch": lynch,
            "bazin": bazin,
        },
        "divergencias": divergencias,
    }
