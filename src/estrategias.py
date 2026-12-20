"""Biblioteca de 24 Estratégias de Investimento + Identificador de Aderência — Carteirada V3.0.

Diferencia rigorosamente:
- `metodologia_original` (regras quantitativas publicadas)
- `adaptacao_br` (ajustes ao mercado brasileiro)
- `aproximacao_quantitativa` (quando a filosofia original possui forte componente qualitativo)

Fórmula documentada de aderência:
    aderencia_pct = (qtd_criterios_atendidos / qtd_criterios_avaliados) * 100
Critérios sem dados suficientes ficam em `indisponiveis` e nunca distorcem a pontuação.
"""
from lobos import consolidar_carteira
from classes_carteira import classe_de_risco
from demonstracoes import carregar_demonstracao


def _e(
    sid: str, nome: str, autor: str, tipo_origem: str, filosofia: str, objetivo: str,
    horizonte: str, classes: list[str], selecao: list[str], exclusao: list[str],
    formula: str, indicadores: list[str], pesos: str, rebalanceamento: str,
    riscos: str, limitacoes: str, referencia: str, regras_aderencia: dict,
) -> dict:
    return {
        "id": sid,
        "nome": nome,
        "autor": autor,
        "tipo_origem": tipo_origem,
        "referencia": referencia,
        "filosofia": filosofia,
        "objetivo": objetivo,
        "horizonte": horizonte,
        "classes_compativeis": classes,
        "criterios_selecao": selecao,
        "criterios_exclusao": exclusao,
        "formula": formula,
        "indicadores": indicadores,
        "distribuicao_pesos": pesos,
        "rebalanceamento": rebalanceamento,
        "riscos": riscos,
        "limitacoes": limitacoes,
        "regras_aderencia": regras_aderencia,
    }


ESTRATEGIAS_24 = [
    _e(
        "value_graham", "Value Investing", "Benjamin Graham", "metodologia_original",
        "Comprar ativos com margem de segurança relevante abaixo do valor intrínseco contábil.",
        "Preservação de capital e ganho por fechamento de desconto.", "Longo prazo (5+ anos)",
        ["acao_br", "exterior"], ["P/L <= 15", "P/VP <= 1.5", "Margem de Graham >= 20%", "Lucro positivo"],
        ["LPA <= 0", "VPA <= 0", "Liquidez corrente < 1.5"],
        "VI = √(22,5 × LPA × VPA) | MS = (VI - Preço) / VI", ["P/L", "P/VP", "LPA", "VPA", "Liquidez Corrente"],
        "Pesos iguais ou proporcionais à margem de segurança", "Semestral ou anual",
        "Armadilhas de valor (value traps) em empresas estruturalmente deterioradas.",
        "Ignora ativos intangíveis e empresas de alto crescimento.", "The Intelligent Investor (1949/1973)",
        {"pl_max": 15.0, "pvp_max": 1.8, "rv_min_pct": 40.0},
    ),
    _e(
        "quality_buffett", "Quality Investing", "Warren Buffett", "aproximacao_quantitativa",
        "Negócios excelentes com vantagem competitiva durável (moat) e alta geração de caixa.",
        "Composição de patrimônio no longuíssimo prazo.", "Longuíssimo prazo (10+ anos)",
        ["acao_br", "exterior"], ["ROIC >= 15%", "ROE >= 15%", "Margem líquida >= 10%", "Dív/PL controlada"],
        ["Prejuízo recorrente", "Alavancagem excessiva"],
        "Owner Earnings ≈ FCO - |Capex| | ROIC consistente", ["ROIC", "ROE", "Margem Líquida", "FCO/LL"],
        "Concentrada em 8–15 convicções", "Anual / sob deterioração de fundamentos",
        "Pagar múltiplos excessivos por qualidade.", "Vantagem competitiva exige análise qualitativa.",
        "Berkshire Hathaway Letters (1986–2024)",
        {"roic_min": 14.0, "roe_min": 15.0, "rv_min_pct": 50.0},
    ),
    _e(
        "growth_lynch", "Growth Investing (GARP)", "Peter Lynch", "metodologia_original",
        "Crescimento de lucros a preço razoável (Growth at a Reasonable Price).",
        "Multiplicação de capital via expansão de lucros.", "Médio a longo prazo (3–7 anos)",
        ["acao_br", "exterior"], ["PEG <= 1.0", "Crescimento de LPA > 15% a.a.", "Dívida controlada"],
        ["PEG negativo", "P/L extremo sem crescimento"],
        "PEG = (P/L) / Crescimento_LPA(%)", ["PEG", "P/L", "Crescimento LPA", "ROE"],
        "Diversificada entre líderes de crescimento", "Trimestral / anual",
        "Desaceleração súbita de crescimento com compressão de múltiplos.", "Crescimento passado pode não se repetir.",
        "One Up on Wall Street (1989)",
        {"rv_min_pct": 60.0, "roe_min": 12.0},
    ),
    _e(
        "dividend_bazin", "Dividend Investing", "Décio Bazin", "adaptacao_br",
        "Comprar ações pagadoras de dividendos acima de 6% a.a. abaixo do preço-teto.",
        "Renda passiva recorrente em moeda forte/local.", "Longo prazo (5+ anos)",
        ["acao_br", "fii"], ["DY >= 6%", "Preço <= Preço-Teto (DPA/0,06)", "Endividamento controlado"],
        ["Empresas sem dividendos", "Dívida excessiva"],
        "Preço-Teto = DPA / 0,06", ["DY", "Preço-Teto", "Payout", "Dív/PL"],
        "Pesos iguais ou por desconto ao preço-teto", "Semestral",
        "Dividend traps e dividendos extraordinários não recorrentes.", "Focado em setores maduros.",
        "Faça Fortuna com Ações Antes que Seja Tarde (1992)",
        {"dy_min": 6.0, "rv_min_pct": 40.0},
    ),
    _e(
        "acumulacao_barsi", "Acumulação de Dividendos (BESST)", "Luiz Barsi", "adaptacao_br",
        "Acumular quantidade crescente de ações de setores perenes (Bancos, Energia, Saneamento, Seguros, Telecom).",
        "Independência financeira por fluxo de proventos.", "Vitalício (10+ anos)",
        ["acao_br"], ["Setores perenes (BESST)", "DY >= 6%", "Reinvestimento de 100% dos proventos"],
        ["Varejo cíclico", "Aviação", "Turnarounds especulativos"],
        "Qtd_t = Qtd_{t-1} + (Proventos / Preço)", ["DY", "Setor Perene", "Consistência de Proventos"],
        "Acumulação contínua nos ativos mais descontados", "Contínuo via novos aportes",
        "Alta concentração em Brasil e setores regulados.", "Baixa exposição internacional.",
        "Entrevistas e palestras públicas de Luiz Barsi",
        {"dy_min": 6.0, "setores_perenes_pct_min": 35.0},
    ),
    _e(
        "magic_formula", "Magic Formula", "Joel Greenblatt", "metodologia_original",
        "Ranquear o universo pela soma dos rankings de Earnings Yield (EBIT/EV) e ROIC.",
        "Superar o índice combinando qualidade e preço baixo.", "Médio a longo prazo (3+ anos)",
        ["acao_br", "exterior"], ["Top ranking (EBIT/EV + ROIC)", "Liquidez mínima"],
        ["Bancos", "Seguradoras", "Utilidades públicas"],
        "Score = Rank(EBIT/EV) + Rank(ROIC)", ["EBIT/EV", "ROIC"],
        "Pesos iguais nas 20–30 melhores ranqueadas", "Anual",
        "Períodos de 2–3 anos abaixo do índice exigem disciplina.", "Distorcida em topos de ciclo de commodities.",
        "The Little Book That Beats the Market (2005)",
        {"roic_min": 15.0, "pl_max": 14.0},
    ),
    _e(
        "all_weather", "All Weather", "Ray Dalio", "aproximacao_quantitativa",
        "Equilibrar risco entre os 4 regimes macro (crescimento/inflação acima ou abaixo do esperado).",
        "Estabilidade em qualquer cenário macroeconômico.", "Longo prazo",
        ["acao_br", "exterior", "renda_fixa"], ["30% Ações", "40% RF Longa/IPCA", "15% RF Média", "15% Commodities/Ouro/Exterior"],
        ["Concentração em única classe"],
        "Paridade de exposição macro entre 4 quadrantes", ["Volatilidade", "Correlação", "Alocação por Classe"],
        "30% RV / 55% RF / 15% Proteção", "Anual ou por desvio > 5%",
        "Retorno menor em bull markets concentrados em tech.", "Exige ativos descorrelacionados.",
        "Bridgewater All Weather Story (1996/2018)",
        {"rf_min_pct": 35.0, "rv_min_pct": 15.0, "ext_min_pct": 5.0},
    ),
    _e(
        "permanent_portfolio", "Permanent Portfolio", "Harry Browne", "metodologia_original",
        "Dividir igualmente em 4 classes: 25% Ações, 25% Títulos Longos, 25% Caixa/Pós, 25% Ouro/Dólar.",
        "Proteção contra prosperidade, inflação, recessão e deflação.", "Longo prazo",
        ["acao_br", "exterior", "renda_fixa"], ["25% RV", "25% RF Pós", "25% RF IPCA/Pre", "25% Exterior/Ouro"],
        ["Alavancagem"],
        "w = [25%, 25%, 25%, 25%]", ["Peso por Classe", "Desvio do Alvo"],
        "25% em cada pilar", "Quando alguma classe sai da banda 15%–35%",
        "Baixa aderência em ciclos longos de alta de ações.", "Ouro não gera fluxo de caixa.",
        "Fail-Safe Investing (1999)",
        {"rf_min_pct": 35.0, "rv_min_pct": 15.0, "ext_min_pct": 10.0},
    ),
    _e(
        "barbell_taleb", "Barbell (Haltere)", "Nassim Taleb", "aproximacao_quantitativa",
        "80–90% em ativos extremamente seguros (Tesouro Selic) + 10–20% em ativos convexos de alto risco/retorno.",
        "Eliminar risco de ruína preservando opcionalidade positiva.", "Longo prazo",
        ["renda_fixa", "cripto", "acao_br", "exterior"], ["RF Pós >= 65%", "Parcela assimétrica (cripto/tech/small caps) 10%–25%"],
        ["Ativos de risco médio com cauda negativa oculta"],
        "w_seguro >= 0.70  e  w_convexo <= 0.30", ["Peso RF Pós", "Peso Cripto/Convexos"],
        "80% Seguro / 20% Convexo", "Semestral",
        "Perda total da parcela convexa (limitada ao peso).", "Sensível à inflação se RF for só nominal.",
        "Antifragile (2012)",
        {"rf_min_pct": 55.0},
    ),
    _e(
        "buy_and_hold", "Buy and Hold", "Acumulação de Longo Prazo", "metodologia_original",
        "Comprar ativos sólidos com aportes regulares e manter por décadas reduzindo giro e impostos.",
        "Acumulação composta sem market timing.", "Longo prazo (10+ anos)",
        ["acao_br", "fii", "exterior", "renda_fixa"], ["Baixo giro", "Diversificação em >= 5 ativos"],
        ["Operações especulativas de curto prazo"],
        "V_t = V_0 (1 + r)^t + Σ Aportes", ["Giro", "Número de Ativos", "CAGR"],
        "Por convicção ou capitalização", "Via novos aportes",
        "Manter empresas em declínio irreversível.", "Exige tolerância a drawdowns de 30%–50%.",
        "Bogle / Graham / Buffett",
        {"qtd_ativos_min": 5, "hhi_max": 3000.0},
    ),
    _e(
        "momentum", "Momentum (Força Relativa)", "Jegadeesh & Titman", "metodologia_original",
        "Selecionar ativos com maior retorno acumulado nos últimos 6–12 meses (excluindo último mês).",
        "Capturar persistência estatística de tendências.", "Curto a médio prazo (3–12 meses)",
        ["acao_br", "exterior", "cripto"], ["Retorno 12m-1m positivo", "Acima da SMA 200"],
        ["Tendência de baixa prolongada"],
        "MOM = (P_{t-21} / P_{t-252}) - 1", ["ROC", "Retorno 12m", "SMA 200"],
        "Pesos iguais ou inversamente proporcionais à volatilidade", "Mensal ou trimestral",
        "Reversões violentas (momentum crashes) em viradas de ciclo.", "Maior giro e custos operacionais.",
        "Jegadeesh & Titman (1993), Journal of Finance",
        {"rv_min_pct": 60.0},
    ),
    _e(
        "contrarian", "Contrarian", "David Dreman / Michael Burry", "aproximacao_quantitativa",
        "Investir em ativos fora de moda, com pessimismo extremo e múltiplos deprimidos frente ao patrimônio.",
        "Capturar reversão à média quando o pessimismo se mostra exagerado.", "Médio a longo prazo (2–5 anos)",
        ["acao_br", "exterior"], ["P/VP < 1.2", "P/L < 10", "Balanço solvente"],
        ["Insolvência iminente (Altman Z < 1.8)"],
        "P/VP <= 1,2  e  Altman Z >= 1,81", ["P/VP", "P/L", "Altman Z-Score", "Drawdown"],
        "Pesos moderados com limite por emissor", "Semestral",
        "Pegar faca caindo em empresas realmente quebradas.", "Longos períodos de desconforto contra o consenso.",
        "Contrarian Investment Strategies (Dreman, 1998)",
        {"pvp_max": 1.4, "pl_max": 12.0},
    ),
    _e(
        "small_caps", "Small Caps", "Fama & French (SMB)", "metodologia_original",
        "Capturar prêmio histórico de tamanho em empresas de menor capitalização com potencial de expansão.",
        "Crescimento acima da média do índice amplo.", "Longo prazo (5+ anos)",
        ["acao_br", "exterior"], ["Menor capitalização", "Liquidez mínima operacional", "Crescimento de receita"],
        ["Microcaps ilíquidas"],
        "Fator SMB (Small Minus Big)", ["Market Cap", "Liquidez Diária", "Crescimento Receita"],
        "Diversificação ampla (12–20 nomes)", "Semestral",
        "Alta volatilidade e baixa liquidez em crises.", "Spreads maiores na entrada e saída.",
        "Fama & French (1993)",
        {"rv_min_pct": 60.0},
    ),
    _e(
        "deep_value", "Deep Value (NCAV)", "Benjamin Graham / Walter Schloss", "metodologia_original",
        "Comprar empresas negociando abaixo do valor de liquidação (NCAV) ou P/VP muito abaixo de 1.",
        "Assimetria máxima via desconto patrimonial extremo.", "Médio prazo (2–4 anos)",
        ["acao_br", "exterior"], ["P/VP < 0.8 ou Preço < NCAV", "Dívida baixa"],
        ["Queima acelerada de caixa"],
        "NCAV = (Ativo Circulante - Passivo Total) / Ações", ["NCAV", "P/VP", "Liquidez Corrente"],
        "Cesta pulverizada (15–30 ativos)", "Anual",
        "Raridade em mercados aquecidos; risco de governança.", "Muitas empresas são pequenas e pouco acompanhadas.",
        "Security Analysis (1934)",
        {"pvp_max": 1.0},
    ),
    _e(
        "dividend_growth", "Dividend Growth", "Dividend Aristocrats", "metodologia_original",
        "Focar não no maior DY atual, mas em empresas que aumentam dividendos consistentemente acima da inflação.",
        "Renda crescente com proteção real contra inflação.", "Longo prazo (7+ anos)",
        ["acao_br", "exterior"], ["CAGR de dividendos > IPCA", "Payout <= 75%", "ROE >= 12%"],
        ["Payout > 100%", "Cortes recentes de dividendos"],
        "CAGR_div = (DPA_f / DPA_i)^(1/n) - 1", ["CAGR Dividendos", "Payout", "ROE", "YoC"],
        "Pesos iguais ou por consistência", "Anual",
        "DY inicial menor no curto prazo.", "Ciclos econômicos podem interromper sequências.",
        "S&P Dividend Aristocrats Methodology",
        {"dy_min": 3.5, "roe_min": 12.0},
    ),
    _e(
        "risk_parity", "Risk Parity", "Paridade de Risco", "metodologia_original",
        "Alocar pesos de modo que cada ativo/classe contribua igualmente para o risco total da carteira.",
        "Evitar que a renda variável domine 90% da volatilidade.", "Longo prazo",
        ["acao_br", "fii", "exterior", "renda_fixa"], ["w_i ∝ 1 / σ_i ou MCR_i·w_i igualado"],
        ["Ativos sem histórico de volatilidade"],
        "RC_i = w_i · (Σw)_i / σ_p  =  σ_p / N", ["Volatilidade", "Contribuição ao Risco", "Matriz Covariância"],
        "Inversamente proporcional ao risco", "Trimestral",
        "Em crises de juros + bolsa simultâneas (2022), ambas as pontas caem.", "Depende de estimação de covariância.",
        "Qian (2005) — Risk Parity Portfolios",
        {"rf_min_pct": 25.0, "hhi_max": 2500.0},
    ),
    _e(
        "min_variance", "Minimum Variance", "Harry Markowitz", "metodologia_original",
        "Encontrar a combinação de pesos long-only que minimiza a variância conjunta wᵀΣw.",
        "Menor volatilidade possível para a cesta de ativos.", "Médio a longo prazo",
        ["acao_br", "fii", "exterior", "renda_fixa"], ["min wᵀΣw sujeito a w >= 0, Σw = 1"],
        ["Séries com menos de 20 observações"],
        "min σ_p² = wᵀΣw", ["Matriz Covariância", "Volatilidade Conjunta", "Correlação"],
        "Otimização quadrática long-only", "Trimestral",
        "Pode concentrar em setores defensivos com baixo retorno.", "Sensível a erros de estimação da matriz Σ.",
        "Markowitz (1952), Journal of Finance",
        {"hhi_max": 2500.0},
    ),
    _e(
        "equal_weight", "Equal Weight (1/N)", "DeMiguel, Garlappi & Uppal", "metodologia_original",
        "Atribuir o mesmo peso (1/N) a cada ativo e rebalancear periodicamente (vendendo altas e comprando baixas).",
        "Simplicidade robusta sem erro de estimação de parâmetros.", "Longo prazo",
        ["acao_br", "fii", "exterior", "renda_fixa", "cripto"], ["w_i = 1 / N"],
        ["Ativos sem liquidez"],
        "w_i = 1 / N  |  HHI = 10.000 / N", ["Peso Atual", "Desvio de 1/N", "HHI"],
        "1/N exato", "Trimestral ou semestral",
        "Rebalancear para ativos em deterioração contínua.", "Maior giro que ponderação por valor de mercado.",
        "DeMiguel et al. (2009), Review of Financial Studies",
        {"hhi_max": 2000.0, "qtd_ativos_min": 5},
    ),
    _e(
        "factor_investing", "Factor Investing", "Fama, French & Carhart", "metodologia_original",
        "Combinar prêmios sistemáticos documentados: Valor, Qualidade, Momentum, Baixa Volatilidade e Tamanho.",
        "Diversificar fontes de retorno além do beta de mercado.", "Longo prazo (5+ anos)",
        ["acao_br", "exterior"], ["Score composto de Valor + Qualidade + Momentum"],
        ["Ativos sem dados contábeis/históricos"],
        "R = α + β_MKT·MKT + β_VAL·HML + β_QUAL·RMW + β_MOM·UMD", ["P/L", "ROIC", "Momentum", "Volatilidade"],
        "Balanceada entre fatores", "Trimestral ou semestral",
        "Fatores podem ficar anos abaixo do mercado.", "Exige disciplina mecânica.",
        "Fama & French (2015); Carhart (1997)",
        {"rv_min_pct": 50.0, "qtd_ativos_min": 5},
    ),
    _e(
        "dca", "Dollar Cost Averaging (Aportes Periódicos)", "Benjamin Graham", "metodologia_original",
        "Investir valor fixo em intervalos regulares independentemente do preço de mercado.",
        "Reduzir risco de timing comprando mais unidades quando preços caem.", "Longo prazo",
        ["acao_br", "fii", "exterior", "renda_fixa", "cripto"], ["Aporte periódico constante"],
        ["Tentativas de adivinhar fundos/topos"],
        "PM = Σ(Aporte_t) / Σ(Aporte_t / Preço_t)", ["Preço Médio", "XIRR", "Aportes"],
        "Conforme política de alocação alvo", "A cada aporte",
        "Em mercados em alta linear, perde para aporte único inicial.", "Não protege se o ativo escolhido perder fundamentos.",
        "The Intelligent Investor (1949)",
        {"qtd_ativos_min": 3},
    ),
    _e(
        "carteira_60_40", "Carteira 60/40", "Alocação Clássica Institucional", "metodologia_original",
        "60% em renda variável para crescimento + 40% em renda fixa para amortecimento.",
        "Equilíbrio clássico entre retorno real e controle de drawdown.", "Longo prazo",
        ["acao_br", "exterior", "renda_fixa"], ["~60% Renda Variável", "~40% Renda Fixa"],
        ["Alavancagem excessiva"],
        "w_RV ≈ 60%  |  w_RF ≈ 40%", ["Peso RV", "Peso RF", "Drawdown"],
        "60% RV / 40% RF", "Semestral ou anual",
        "Sofre em choques inflacionários onde bolsa e títulos caem juntos.", "Na versão BR, RF pós-fixada tem dinâmica diferente de Treasuries.",
        "Prática institucional clássica / Vanguard",
        {"rv_min_pct": 40.0, "rf_min_pct": 25.0},
    ),
    _e(
        "dogs_of_the_dow", "Dogs of the Dow", "Michael O'Higgins", "adaptacao_br",
        "Selecionar anualmente as 10 blue chips do índice com maior Dividend Yield.",
        "Combinar empresas consolidadas com desconto cíclico implícito no DY.", "Médio a longo prazo (rebalanceamento anual)",
        ["acao_br", "exterior"], ["Top 10 maiores DY entre blue chips do índice"],
        ["Small caps fora do índice principal"],
        "Top 10 por DY dentro das componentes do índice", ["DY", "Liquidez", "Market Cap"],
        "10% em cada uma das 10 ações", "Anual",
        "Inclui empresas com DY alto por queda estrutural.", "Concentração setorial (bancos/commodities no Brasil).",
        "Beating the Dow (1991)",
        {"dy_min": 6.0, "rv_min_pct": 50.0},
    ),
    _e(
        "can_slim", "CAN SLIM", "William O'Neil", "metodologia_original",
        "Combinar aceleração de lucros trimestrais/anuais com liderança técnica (rompimento de máximas e volume).",
        "Capturar líderes de crescimento no início de tendências fortes.", "Curto a médio prazo (semanas a meses)",
        ["acao_br", "exterior"], ["Crescimento LPA >= 25%", "ROE >= 17%", "Próximo à máxima de 52s", "Volume acima da média"],
        ["Ações em tendência de baixa abaixo da SMA 200"],
        "C(lucro trim.) + A(lucro anual) + N(novo) + S(oferta) + L(líder) + I(inst.) + M(mercado)",
        ["Crescimento LPA", "ROE", "Máxima 52s", "Volume Relativo"],
        "Concentrada em 5–8 líderes com stop técnico de 7–8%", "Ativo conforme stop e direção de mercado",
        "Alto giro e múltiplos stops em mercados laterais.", "Exige disciplina rígida de gestão de risco.",
        "How to Make Money in Stocks (1988)",
        {"rv_min_pct": 60.0, "roe_min": 15.0},
    ),
    _e(
        "coffee_can", "Coffee Can Portfolio", "Robert Kirby", "metodologia_original",
        "Selecionar empresas de altíssima qualidade e não tocar na carteira por 10 anos, deixando vencedoras comporem.",
        "Evitar o erro comportamental de vender vencedoras cedo demais.", "Longuíssimo prazo (10 anos)",
        ["acao_br", "exterior"], ["ROIC elevado", "Crescimento consistente", "Zero giro"],
        ["Trocas frequentes por ruído de curto prazo"],
        "Giro = 0% por 10 anos", ["ROIC", "Crescimento Receita", "Giro"],
        "Pesos iguais na origem, sem rebalancear vencedoras", "Nenhum (10 anos)",
        "Empresas que falem vão a zero (compensadas por vencedoras assimétricas).", "Exige seleção inicial rigorosa.",
        "Kirby (1984), Journal of Portfolio Management",
        {"roic_min": 14.0, "qtd_ativos_min": 4},
    ),
]


def listar_estrategias() -> list[dict]:
    return ESTRATEGIAS_24


def obter_estrategia(estrategia_id: str) -> dict | None:
    for e in ESTRATEGIAS_24:
        if e["id"] == estrategia_id:
            return e
    return None


def identificar_estrategia_carteira(db_path: str | None = None) -> dict:
    """Responde quantitativamente: 'Com qual estratégia minha carteira mais se parece?'

    Fórmula documentada:
        aderencia_pct = (criterios_atendidos / criterios_avaliados) * 100
    Exibe separadamente critérios atendidos, não atendidos e indisponíveis.
    """
    cart = consolidar_carteira(db_path=db_path)
    itens = cart["itens"]
    total = float(cart["resumo"]["total_atual"] or 0.0)
    if total <= 0 or not itens:
        return {
            "status": "INDISPONIVEL",
            "motivo": "Carteira vazia — adicione ativos para identificar aderência às estratégias.",
            "ranking": [],
        }

    # pelo risco que cada papel carrega: ETF de S&P conta como exterior, ETF de IMA-B como renda fixa
    classes_pct: dict[str, float] = {}
    for it in itens:
        cr = classe_de_risco(it)
        classes_pct[cr] = classes_pct.get(cr, 0.0) + float(it.get("peso_pct") or 0.0)
    rv_pct = classes_pct.get("acao_br", 0.0) + classes_pct.get("fii", 0.0) + classes_pct.get("cripto", 0.0)
    rf_pct = classes_pct.get("renda_fixa", 0.0)
    ext_pct = classes_pct.get("exterior", 0.0)
    hhi = float(cart["markowitz"]["hhi_por_emissor"] or 0.0)
    qtd_ativos = len(itens)

    setores_perenes_ids = {"bancos", "energia_eletrica", "saneamento", "seguradoras", "telecom"}
    perenes_pct = sum(float(it.get("peso_pct") or 0.0) for it in itens if it.get("setor_id") in setores_perenes_ids)

    # Medias ponderadas de valuation/qualidade/dividendos das acoes com demonstracoes disponiveis
    w_pl = w_pvp = w_roic = w_roe = w_dy = 0.0
    s_pl = s_pvp = s_roic = s_roe = s_dy = 0.0
    for it in itens:
        if it["classe"] not in ("acao_br", "exterior"):
            continue
        p = float(it.get("peso_pct") or 0.0)
        demo = carregar_demonstracao(it["ticker"], db_path=db_path)
        ext = demo.get("extras") or {}
        fund = demo.get("fundamentos") or {}
        pl = ext.get("pl") if ext.get("pl") is not None else fund.get("pl")
        pvp = ext.get("pvp") if ext.get("pvp") is not None else fund.get("pvp")
        roic = ext.get("roic") if ext.get("roic") is not None else fund.get("roic")
        roe = ext.get("roe") if ext.get("roe") is not None else fund.get("roe")
        dy = ext.get("dy_pct")
        if pl is not None and pl > 0:
            s_pl += pl * p; w_pl += p
        if pvp is not None and pvp > 0:
            s_pvp += pvp * p; w_pvp += p
        if roic is not None:
            s_roic += roic * p; w_roic += p
        if roe is not None:
            s_roe += roe * p; w_roe += p
        if dy is not None:
            s_dy += dy * p; w_dy += p

    perfil = {
        "rv_pct": round(rv_pct, 1),
        "rf_pct": round(rf_pct, 1),
        "ext_pct": round(ext_pct, 1),
        "hhi_emissor": round(hhi, 1),
        "qtd_ativos": qtd_ativos,
        "setores_perenes_pct": round(perenes_pct, 1),
        "pl_medio": round(s_pl / w_pl, 2) if w_pl > 0 else None,
        "pvp_medio": round(s_pvp / w_pvp, 2) if w_pvp > 0 else None,
        "roic_medio": round(s_roic / w_roic, 2) if w_roic > 0 else None,
        "roe_medio": round(s_roe / w_roe, 2) if w_roe > 0 else None,
        "dy_medio": round(s_dy / w_dy, 2) if w_dy > 0 else None,
    }

    ranking = []
    for e in ESTRATEGIAS_24:
        regras = e["regras_aderencia"]
        atendidos, nao_atendidos, indisponiveis = [], [], []

        def _checar(nome_regra: str, val_obs, cond_fn):
            if val_obs is None:
                indisponiveis.append(nome_regra)
            elif cond_fn(val_obs):
                atendidos.append(f"{nome_regra} (atual: {val_obs})")
            else:
                nao_atendidos.append(f"{nome_regra} (atual: {val_obs})")

        if "rv_min_pct" in regras:
            _checar(f"Renda Variável ≥ {regras['rv_min_pct']}%", perfil["rv_pct"], lambda v: v >= regras["rv_min_pct"])
        if "rf_min_pct" in regras:
            _checar(f"Renda Fixa ≥ {regras['rf_min_pct']}%", perfil["rf_pct"], lambda v: v >= regras["rf_min_pct"])
        if "ext_min_pct" in regras:
            _checar(f"Exterior ≥ {regras['ext_min_pct']}%", perfil["ext_pct"], lambda v: v >= regras["ext_min_pct"])
        if "hhi_max" in regras:
            _checar(f"HHI Emissor ≤ {regras['hhi_max']}", perfil["hhi_emissor"], lambda v: v <= regras["hhi_max"])
        if "qtd_ativos_min" in regras:
            _checar(f"Qtd ativos ≥ {regras['qtd_ativos_min']}", perfil["qtd_ativos"], lambda v: v >= regras["qtd_ativos_min"])
        if "setores_perenes_pct_min" in regras:
            _checar(f"Setores perenes ≥ {regras['setores_perenes_pct_min']}%", perfil["setores_perenes_pct"], lambda v: v >= regras["setores_perenes_pct_min"])
        if "pl_max" in regras:
            _checar(f"P/L médio ≤ {regras['pl_max']}", perfil["pl_medio"], lambda v: v <= regras["pl_max"])
        if "pvp_max" in regras:
            _checar(f"P/VP médio ≤ {regras['pvp_max']}", perfil["pvp_medio"], lambda v: v <= regras["pvp_max"])
        if "roic_min" in regras:
            _checar(f"ROIC médio ≥ {regras['roic_min']}%", perfil["roic_medio"], lambda v: v >= regras["roic_min"])
        if "roe_min" in regras:
            _checar(f"ROE médio ≥ {regras['roe_min']}%", perfil["roe_medio"], lambda v: v >= regras["roe_min"])
        if "dy_min" in regras:
            _checar(f"DY médio ≥ {regras['dy_min']}%", perfil["dy_medio"], lambda v: v >= regras["dy_min"])

        avaliados = len(atendidos) + len(nao_atendidos)
        aderencia = round((len(atendidos) / avaliados) * 100.0, 1) if avaliados > 0 else None
        ranking.append({
            "id": e["id"],
            "nome": e["nome"],
            "autor": e["autor"],
            "tipo_origem": e["tipo_origem"],
            "aderencia_pct": aderencia,
            "criterios_atendidos": atendidos,
            "criterios_nao_atendidos": nao_atendidos,
            "criterios_indisponiveis": indisponiveis,
        })

    ranking.sort(key=lambda x: (x["aderencia_pct"] is not None, x["aderencia_pct"] or -1.0, len(x["criterios_atendidos"])), reverse=True)

    return {
        "status": "CALCULADO",
        "formula_aderencia": "aderencia_pct = (criterios_atendidos / criterios_avaliados) × 100 (critérios sem dados não entram no denominador)",
        "perfil_carteira": perfil,
        "melhor_aderencia": ranking[0] if ranking else None,
        "ranking": ranking,
    }


# ============================================================================
# REGISTRO EXECUTÁVEL DAS 24 ESTRATÉGIAS — CARTEIRADA V3.1 (P0.2)
# ============================================================================
import math


def _vol_de_precos(precos: list[float] | None) -> float | None:
    if not precos or len(precos) < 10:
        return None
    rets = [(precos[i] / precos[i - 1]) - 1.0 for i in range(1, len(precos)) if precos[i - 1] > 0]
    if len(rets) < 8:
        return None
    m = sum(rets) / len(rets)
    var = sum((r - m) ** 2 for r in rets) / max(1, len(rets) - 1)
    return math.sqrt(max(0.0, var)) * math.sqrt(252.0)


def _cov_matrix(series_rets: list[list[float]]) -> list[list[float]]:
    n = len(series_rets)
    t_len = min(len(s) for s in series_rets)
    trimmed = [s[-t_len:] for s in series_rets]
    means = [sum(s) / t_len for s in trimmed]
    cov = [[0.0] * n for _ in range(n)]
    denom = max(1, t_len - 1)
    for i in range(n):
        for j in range(i, n):
            v = sum((trimmed[i][k] - means[i]) * (trimmed[j][k] - means[j]) for k in range(t_len)) / denom
            cov[i][j] = v
            cov[j][i] = v
    return cov


def _pesos_iguais(tickers: list[str]) -> dict[str, float]:
    if not tickers:
        return {}
    w = 1.0 / len(tickers)
    return {tk: round(w, 6) for tk in tickers}


def _pesos_por_score(scored: list[tuple[str, float]]) -> dict[str, float]:
    if not scored:
        return {}
    min_s = min(s for _, s in scored)
    shift = (1.0 - min_s) if min_s <= 0 else 0.0
    adj = [(tk, max(1e-6, s + shift)) for tk, s in scored]
    tot = sum(s for _, s in adj)
    return {tk: round(s / tot, 6) for tk, s in adj}


def _normalizar_pesos(pesos: dict[str, float]) -> dict[str, float]:
    pos = {k: float(v) for k, v in pesos.items() if v and v > 0}
    tot = sum(pos.values())
    if tot <= 0:
        return {}
    return {k: round(v / tot, 6) for k, v in pos.items()}


def _res_exec(
    estrategia_id: str,
    selecionados: list[str],
    excluidos: list[dict],
    alocacao: dict[str, float],
    pontuacao: dict[str, float] | None,
    rebalanceamento: dict,
    frequencia_dias: int,
    dados_necessarios: list[str],
    dados_faltantes: list[str] | None = None,
    motivo_indisponivel: str = "",
) -> dict:
    if motivo_indisponivel or not alocacao:
        return {
            "status": "INDISPONIVEL",
            "estrategia_id": estrategia_id,
            "motivo": motivo_indisponivel or "Nenhum ativo atendeu aos critérios ou há dados insuficientes para a estratégia.",
            "selecionados": [],
            "excluidos": excluidos,
            "pontuacao": pontuacao or {},
            "alocacao": {},
            "rebalanceamento": rebalanceamento,
            "frequencia_dias": frequencia_dias,
            "dados_necessarios": dados_necessarios,
            "dados_faltantes": sorted(set(dados_faltantes or [])),
        }
    return {
        "status": "EXECUTADA",
        "estrategia_id": estrategia_id,
        "selecionados": selecionados,
        "excluidos": excluidos,
        "pontuacao": {k: round(float(v), 4) for k, v in (pontuacao or {}).items()},
        "alocacao": _normalizar_pesos(alocacao),
        "rebalanceamento": rebalanceamento,
        "frequencia_dias": frequencia_dias,
        "dados_necessarios": dados_necessarios,
        "dados_faltantes": sorted(set(dados_faltantes or [])),
    }


def _exec_value_graham(universo: list[dict], params: dict) -> dict:
    pl_max = float(params.get("pl_max", 15.0))
    pvp_max = float(params.get("pvp_max", 1.5))
    ms_min = float(params.get("margem_min_pct", 20.0))
    lc_min = float(params.get("liquidez_corrente_min", 1.5))
    req = ["preco", "pl", "pvp", "lpa", "vpa"]
    reb = {"modo": "proporcional_margem_graham", "permitir_vendas": True, "banda_pct": 5.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        px, pl, pvp, lpa, vpa = a.get("preco"), a.get("pl"), a.get("pvp"), a.get("lpa"), a.get("vpa")
        if lpa is None and px and pl and pl != 0:
            lpa = px / pl
        if vpa is None and px and pvp and pvp != 0:
            vpa = px / pvp
        if any(x is None for x in (px, pl, pvp, lpa, vpa)):
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Dados fundamentalistas (P/L, P/VP, LPA, VPA) ausentes"})
            continue
        avaliaveis += 1
        if lpa <= 0 or vpa <= 0:
            exc.append({"ticker": tk, "motivo": "LPA ou VPA <= 0"})
            continue
        lc = a.get("liquidez_corrente")
        if lc is not None and lc < lc_min:
            exc.append({"ticker": tk, "motivo": f"Liquidez corrente {lc:.2f} < {lc_min}"})
            continue
        vi = math.sqrt(22.5 * lpa * vpa)
        ms = ((vi - px) / vi) * 100.0 if vi > 0 else -100.0
        if pl <= pl_max and pvp <= pvp_max and ms >= ms_min:
            sel.append((tk, ms))
            scores[tk] = ms
        else:
            exc.append({"ticker": tk, "motivo": f"Fora dos limites Graham (P/L={pl:.1f}, P/VP={pvp:.2f}, MS={ms:.1f}%)"})
    if avaliaveis == 0:
        return _res_exec("value_graham", [], exc, {}, scores, reb, 126, req, falt, "Sem dados fundamentalistas (P/L, P/VP, LPA, VPA) para Value Investing (Graham).")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("value_graham", [t for t, _ in sel], exc, _pesos_por_score(sel), scores, reb, 126, req, falt)


def _exec_quality_buffett(universo: list[dict], params: dict) -> dict:
    roic_min = float(params.get("roic_min", 15.0))
    roe_min = float(params.get("roe_min", 15.0))
    ml_min = float(params.get("margem_liquida_min", 10.0))
    div_pl_max = float(params.get("div_pl_max", 1.5))
    top_n = int(params.get("top_n", 12))
    req = ["roic", "roe", "margem_liquida"]
    reb = {"modo": "concentrada_qualidade", "permitir_vendas": True, "banda_pct": 10.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        roic, roe, ml = a.get("roic"), a.get("roe"), a.get("margem_liquida")
        if roic is None or roe is None or ml is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "ROIC/ROE/Margem líquida ausentes"})
            continue
        avaliaveis += 1
        div_pl = a.get("div_pl")
        if div_pl is not None and div_pl > div_pl_max:
            exc.append({"ticker": tk, "motivo": f"Alavancagem Dív/PL {div_pl:.2f} > {div_pl_max}"})
            continue
        if roic >= roic_min and roe >= roe_min and ml >= ml_min:
            sc = 0.45 * roic + 0.35 * roe + 0.20 * ml
            sel.append((tk, sc))
            scores[tk] = sc
        else:
            exc.append({"ticker": tk, "motivo": f"Qualidade abaixo do mínimo (ROIC={roic:.1f}%, ROE={roe:.1f}%, ML={ml:.1f}%)"})
    if avaliaveis == 0:
        return _res_exec("quality_buffett", [], exc, {}, scores, reb, 252, req, falt, "Sem ROIC/ROE/Margem líquida para Quality Investing (Buffett).")
    sel.sort(key=lambda x: x[1], reverse=True)
    sel = sel[:top_n]
    return _res_exec("quality_buffett", [t for t, _ in sel], exc, _pesos_por_score(sel), scores, reb, 252, req, falt)


def _exec_growth_lynch(universo: list[dict], params: dict) -> dict:
    peg_max = float(params.get("peg_max", 1.0))
    cresc_min = float(params.get("crescimento_lpa_min", 15.0))
    req = ["pl", "crescimento_lpa"]
    reb = {"modo": "garp_inverso_peg", "permitir_vendas": True, "banda_pct": 5.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        pl, g = a.get("pl"), a.get("crescimento_lpa")
        peg = a.get("peg")
        if peg is None and pl is not None and g is not None and g > 0:
            peg = pl / g
        if pl is not None and g is not None and g <= 0:
            avaliaveis += 1
            exc.append({"ticker": tk, "motivo": f"Lucro por ação caiu {g:.1f}% (Lynch só compra empresa crescendo)"})
            continue
        if pl is None or g is None or peg is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "P/L ou crescimento de LPA ausentes"})
            continue
        avaliaveis += 1
        if peg <= 0 or pl <= 0:
            exc.append({"ticker": tk, "motivo": "PEG ou P/L negativo"})
            continue
        if peg <= peg_max and g >= cresc_min:
            sc = g / max(0.05, peg)
            sel.append((tk, sc))
            scores[tk] = sc
        else:
            exc.append({"ticker": tk, "motivo": f"PEG={peg:.2f} > {peg_max} ou crescimento LPA={g:.1f}% < {cresc_min}%"})
    if avaliaveis == 0:
        return _res_exec("growth_lynch", [], exc, {}, scores, reb, 63, req, falt, "Sem P/L e crescimento de LPA para Growth Investing (Lynch).")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("growth_lynch", [t for t, _ in sel], exc, _pesos_por_score(sel), scores, reb, 63, req, falt)


def _exec_dividend_bazin(universo: list[dict], params: dict) -> dict:
    taxa = float(params.get("taxa_bazin", 0.06))
    dy_min = float(params.get("dy_min", taxa * 100.0))
    div_pl_max = float(params.get("div_pl_max", 2.0))
    req = ["preco", "dy_pct"]
    reb = {"modo": "desconto_preco_teto", "permitir_vendas": True, "banda_pct": 5.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        px, dy = a.get("preco"), a.get("dy_pct")
        dpa = a.get("dpa")
        if dpa is None and px and dy is not None:
            dpa = px * (dy / 100.0)
        if px is None or dpa is None or px <= 0:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Preço ou DY/DPA ausentes"})
            continue
        avaliaveis += 1
        dy_calc = (dpa / px) * 100.0
        teto = dpa / taxa if taxa > 0 else 0.0
        div_pl = a.get("div_pl")
        if div_pl is not None and div_pl > div_pl_max:
            exc.append({"ticker": tk, "motivo": f"Endividamento Dív/PL {div_pl:.2f} > {div_pl_max}"})
            continue
        if dy_calc >= dy_min and px <= teto:
            margem = ((teto - px) / teto) * 100.0 if teto > 0 else 0.0
            sel.append((tk, margem + dy_calc))
            scores[tk] = margem
        else:
            exc.append({"ticker": tk, "motivo": f"DY={dy_calc:.1f}% < {dy_min:.1f}% ou preço acima do teto R$ {teto:.2f}"})
    if avaliaveis == 0:
        return _res_exec("dividend_bazin", [], exc, {}, scores, reb, 126, req, falt, "Sem DY/DPA para Dividend Investing (Bazin).")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("dividend_bazin", [t for t, _ in sel], exc, _pesos_por_score(sel), scores, reb, 126, req, falt)


def _exec_acumulacao_barsi(universo: list[dict], params: dict) -> dict:
    perenes = {"bancos", "energia_eletrica", "saneamento", "seguradoras", "telecom"}
    dy_min = float(params.get("dy_min", 6.0))
    req = ["setor_id", "dy_pct"]
    reb = {"modo": "acumulacao_via_aportes", "permitir_vendas": False, "banda_pct": 0.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        setor = (a.get("setor_id") or "").lower()
        dy = a.get("dy_pct")
        if not setor or dy is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Setor ou DY ausentes"})
            continue
        avaliaveis += 1
        if setor not in perenes:
            exc.append({"ticker": tk, "motivo": f"Setor '{setor}' fora do escopo BESST"})
            continue
        if dy >= dy_min:
            sel.append((tk, dy))
            scores[tk] = dy
        else:
            exc.append({"ticker": tk, "motivo": f"DY={dy:.1f}% < {dy_min}%"})
    if avaliaveis == 0:
        return _res_exec("acumulacao_barsi", [], exc, {}, scores, reb, 21, req, falt, "Sem setor e DY para Acumulação de Dividendos (Barsi/BESST).")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("acumulacao_barsi", [t for t, _ in sel], exc, _pesos_por_score(sel), scores, reb, 21, req, falt)


def _exec_magic_formula(universo: list[dict], params: dict) -> dict:
    top_n = int(params.get("top_n", 20))
    excl_setores = {"bancos", "seguradoras", "energia_eletrica", "saneamento"}
    req = ["ebit_ev", "roic"]
    reb = {"modo": "pesos_iguais_ranking_anual", "permitir_vendas": True, "banda_pct": 5.0}
    elegiveis, exc, falt = [], [], []
    for a in universo:
        tk = a["ticker"]
        setor = (a.get("setor_id") or "").lower()
        if setor in excl_setores:
            exc.append({"ticker": tk, "motivo": f"Setor '{setor}' excluído pela Magic Formula"})
            continue
        ey = a.get("ebit_ev")
        if ey is None and a.get("pl") and a["pl"] > 0:
            ey = 100.0 / float(a["pl"])
        roic = a.get("roic")
        if ey is None or roic is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "EBIT/EV ou ROIC ausentes"})
            continue
        if ey <= 0 or roic <= 0:
            exc.append({"ticker": tk, "motivo": "EBIT/EV ou ROIC <= 0"})
            continue
        elegiveis.append((tk, float(ey), float(roic)))
    if not elegiveis:
        return _res_exec("magic_formula", [], exc, {}, {}, reb, 252, req, falt, "Sem EBIT/EV e ROIC válidos fora de bancos/utilities para Magic Formula.")
    rank_ey = {tk: i + 1 for i, (tk, _, _) in enumerate(sorted(elegiveis, key=lambda x: x[1], reverse=True))}
    rank_roic = {tk: i + 1 for i, (tk, _, _) in enumerate(sorted(elegiveis, key=lambda x: x[2], reverse=True))}
    scored = sorted([(tk, rank_ey[tk] + rank_roic[tk]) for tk, _, _ in elegiveis], key=lambda x: x[1])
    top = scored[:top_n]
    scores = {tk: float(sc) for tk, sc in scored}
    return _res_exec("magic_formula", [tk for tk, _ in top], exc, _pesos_iguais([tk for tk, _ in top]), scores, reb, 252, req, falt)


def _alocar_por_baldes(estrategia_id: str, universo: list[dict], baldes_alvo: dict[str, float], classificador, reb: dict, freq: int, req: list[str]) -> dict:
    grupos: dict[str, list[str]] = {b: [] for b in baldes_alvo}
    exc, falt = [], []
    for a in universo:
        tk = a["ticker"]
        if not a.get("classe"):
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Classe do ativo ausente"})
            continue
        b = classificador(a)
        if b in grupos:
            grupos[b].append(tk)
        else:
            exc.append({"ticker": tk, "motivo": f"Ativo não se encaixa nos pilares da estratégia {estrategia_id}"})
    baldes_faltantes = [b for b, lst in grupos.items() if not lst]
    if baldes_faltantes:
        return _res_exec(
            estrategia_id, [], exc, {}, {}, reb, freq, req, falt + baldes_faltantes,
            f"Pilares obrigatórios sem ativos no universo: {', '.join(baldes_faltantes)}.",
        )
    aloc = {}
    selecionados = []
    for b, peso_b in baldes_alvo.items():
        lst = grupos[b]
        w = peso_b / len(lst)
        for tk in lst:
            aloc[tk] = w
            selecionados.append(tk)
    return _res_exec(estrategia_id, selecionados, exc, aloc, {tk: round(aloc[tk] * 100.0, 2) for tk in selecionados}, reb, freq, req, falt)


def _exec_all_weather(universo: list[dict], params: dict) -> dict:
    def _clf(a: dict) -> str:
        c = classe_de_risco(a)   # ETF entra no balde do que ele carrega
        rft = (a.get("rf_tipo") or "").lower()
        if c in ("acao_br", "fii"):
            return "acoes"
        if c == "renda_fixa":
            return "rf_longa" if rft in ("ipca", "pre", "longa") else "rf_media"
        if c in ("exterior", "ouro", "commodities"):
            return "protecao"
        return ""
    return _alocar_por_baldes(
        "all_weather", universo,
        {"acoes": 0.30, "rf_longa": 0.40, "rf_media": 0.15, "protecao": 0.15},
        _clf, {"modo": "desvio_5_pct", "permitir_vendas": True, "banda_pct": 5.0}, 252, ["classe", "rf_tipo"],
    )


def _exec_permanent_portfolio(universo: list[dict], params: dict) -> dict:
    def _clf(a: dict) -> str:
        c = classe_de_risco(a)   # ETF entra no balde do que ele carrega
        rft = (a.get("rf_tipo") or "").lower()
        if c in ("acao_br", "fii"):
            return "acoes"
        if c == "renda_fixa":
            return "rf_longa" if rft in ("ipca", "pre", "longa") else "caixa_pos"
        if c in ("exterior", "ouro"):
            return "ouro_dolar"
        return ""
    return _alocar_por_baldes(
        "permanent_portfolio", universo,
        {"acoes": 0.25, "rf_longa": 0.25, "caixa_pos": 0.25, "ouro_dolar": 0.25},
        _clf, {"modo": "banda_15_35", "permitir_vendas": True, "banda_pct": 10.0}, 126, ["classe", "rf_tipo"],
    )


def _exec_barbell_taleb(universo: list[dict], params: dict) -> dict:
    peso_seguro = float(params.get("peso_seguro", 0.80))
    peso_convexo = max(0.05, 1.0 - peso_seguro)
    def _clf(a: dict) -> str:
        c = classe_de_risco(a)   # ETF entra no balde do que ele carrega
        if c == "renda_fixa":
            return "seguro"
        if c in ("cripto", "acao_br", "exterior"):
            return "convexo"
        return ""
    return _alocar_por_baldes(
        "barbell_taleb", universo,
        {"seguro": peso_seguro, "convexo": peso_convexo},
        _clf, {"modo": "barbell_semestral", "permitir_vendas": True, "banda_pct": 5.0}, 126, ["classe"],
    )


def _exec_carteira_60_40(universo: list[dict], params: dict) -> dict:
    def _clf(a: dict) -> str:
        c = classe_de_risco(a)   # ETF entra no balde do que ele carrega
        if c in ("acao_br", "exterior", "fii"):
            return "rv"
        if c == "renda_fixa":
            return "rf"
        return ""
    return _alocar_por_baldes(
        "carteira_60_40", universo,
        {"rv": 0.60, "rf": 0.40},
        _clf, {"modo": "rebalanceamento_60_40", "permitir_vendas": True, "banda_pct": 5.0}, 126, ["classe"],
    )


def _exec_buy_and_hold(universo: list[dict], params: dict) -> dict:
    req = ["preco"]
    reb = {"modo": "via_aportes_sem_giro", "permitir_vendas": False, "banda_pct": 0.0}
    sel, exc, falt = [], [], []
    for a in universo:
        tk = a["ticker"]
        px = a.get("preco")
        if px is None or px <= 0:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Preço inválido ou ausente"})
            continue
        sel.append(tk)
    if not sel:
        return _res_exec("buy_and_hold", [], exc, {}, {}, reb, 0, req, falt, "Sem preços válidos para Buy and Hold.")
    return _res_exec("buy_and_hold", sel, exc, _pesos_iguais(sel), {t: 1.0 for t in sel}, reb, 0, req, falt)


def _exec_momentum(universo: list[dict], params: dict) -> dict:
    janela = int(params.get("janela_dias", 60))
    skip = int(params.get("skip_dias", 5))
    top_n = int(params.get("top_n", max(1, len(universo) // 2)))
    req = [f"precos_{janela}d"]
    reb = {"modo": "mensal_forca_relativa", "permitir_vendas": True, "banda_pct": 0.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        mom = a.get("ret_12m_1m")
        precos = a.get("precos") or []
        if mom is None and len(precos) >= janela:
            idx_fim = max(0, len(precos) - 1 - min(skip, len(precos) // 4))
            idx_ini = max(0, len(precos) - janela)
            if precos[idx_ini] > 0:
                mom = (precos[idx_fim] / precos[idx_ini]) - 1.0
        if mom is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": f"Histórico inferior a {janela} pregões"})
            continue
        avaliaveis += 1
        acima_sma = a.get("acima_sma200")
        if acima_sma is None and len(precos) >= 200:
            acima_sma = precos[-1] >= (sum(precos[-200:]) / 200.0)
        if acima_sma is False:
            exc.append({"ticker": tk, "motivo": "Abaixo da SMA 200"})
            continue
        if mom > 0:
            sel.append((tk, mom))
            scores[tk] = round(mom * 100.0, 2)
        else:
            exc.append({"ticker": tk, "motivo": f"Momentum não positivo ({mom * 100:.2f}%)"})
    if avaliaveis == 0:
        return _res_exec("momentum", [], exc, {}, scores, reb, 21, req, falt, f"Histórico insuficiente (< {janela} pregões) para Momentum.")
    sel.sort(key=lambda x: x[1], reverse=True)
    sel = sel[:top_n]
    return _res_exec("momentum", [t for t, _ in sel], exc, _pesos_iguais([t for t, _ in sel]), scores, reb, 21, req, falt)


def _exec_contrarian(universo: list[dict], params: dict) -> dict:
    pvp_max = float(params.get("pvp_max", 1.2))
    pl_max = float(params.get("pl_max", 10.0))
    z_min = float(params.get("altman_z_min", 1.81))
    req = ["pvp", "pl"]
    reb = {"modo": "reversao_media_semestral", "permitir_vendas": True, "banda_pct": 5.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        pvp, pl = a.get("pvp"), a.get("pl")
        if pvp is None or pl is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "P/VP ou P/L ausentes"})
            continue
        avaliaveis += 1
        z = a.get("altman_z")
        if z is not None and z < z_min:
            exc.append({"ticker": tk, "motivo": f"Risco de insolvência (Altman Z={z:.2f} < {z_min})"})
            continue
        if 0 < pvp <= pvp_max and 0 < pl <= pl_max:
            sc = (pvp_max - pvp) * 10.0 + (pl_max - pl)
            sel.append((tk, sc))
            scores[tk] = sc
        else:
            exc.append({"ticker": tk, "motivo": f"Múltiplos sem pessimismo suficiente (P/VP={pvp:.2f}, P/L={pl:.1f})"})
    if avaliaveis == 0:
        return _res_exec("contrarian", [], exc, {}, scores, reb, 126, req, falt, "Sem P/VP e P/L para estratégia Contrarian.")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("contrarian", [t for t, _ in sel], exc, _pesos_por_score(sel), scores, reb, 126, req, falt)


def _exec_small_caps(universo: list[dict], params: dict) -> dict:
    mktcap_max = float(params.get("market_cap_max", 10e9))
    liq_min = float(params.get("liquidez_diaria_min", 1e6))
    req = ["market_cap", "liquidez_diaria"]
    reb = {"modo": "smb_semestral", "permitir_vendas": True, "banda_pct": 5.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        mc, liq = a.get("market_cap"), a.get("liquidez_diaria")
        if mc is None or liq is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Market Cap ou liquidez diária ausentes"})
            continue
        avaliaveis += 1
        if liq < liq_min:
            exc.append({"ticker": tk, "motivo": f"Microcap ilíquida (liquidez {liq:.0f} < {liq_min:.0f})"})
            continue
        if mc <= mktcap_max:
            cresc = float(a.get("crescimento_receita") or 0.0)
            sc = (1.0 / max(1e6, mc)) * 1e9 + max(0.0, cresc)
            sel.append((tk, sc))
            scores[tk] = sc
        else:
            exc.append({"ticker": tk, "motivo": f"Valor de mercado R$ {mc / 1e9:.1f} bi acima do teto de small cap (R$ {mktcap_max / 1e9:.0f} bi)"})
    if avaliaveis == 0:
        return _res_exec("small_caps", [], exc, {}, scores, reb, 126, req, falt, "Sem Market Cap e liquidez diária para Small Caps.")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("small_caps", [t for t, _ in sel], exc, _pesos_iguais([t for t, _ in sel]), scores, reb, 126, req, falt)


def _exec_deep_value(universo: list[dict], params: dict) -> dict:
    pvp_max = float(params.get("pvp_max", 0.80))
    req = ["preco", "pvp"]
    reb = {"modo": "cesta_pulverizada_anual", "permitir_vendas": True, "banda_pct": 5.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        px, pvp, ncav = a.get("preco"), a.get("pvp"), a.get("ncav_por_acao")
        if px is None or (pvp is None and ncav is None):
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Preço e P/VP ou NCAV ausentes"})
            continue
        avaliaveis += 1
        fco = a.get("fco")
        if fco is not None and fco < 0:
            exc.append({"ticker": tk, "motivo": "Queima de caixa operacional (FCO < 0)"})
            continue
        passa_ncav = (ncav is not None and px < ncav)
        passa_pvp = (pvp is not None and 0 < pvp < pvp_max)
        if passa_ncav or passa_pvp:
            desconto = ((ncav - px) / ncav * 100.0) if passa_ncav else ((1.0 - pvp) * 100.0)
            sel.append((tk, desconto))
            scores[tk] = desconto
        else:
            exc.append({"ticker": tk, "motivo": "Sem desconto extremo (P/VP >= 0.8 e Preço >= NCAV)"})
    if avaliaveis == 0:
        return _res_exec("deep_value", [], exc, {}, scores, reb, 252, req, falt, "Sem P/VP ou NCAV para Deep Value.")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("deep_value", [t for t, _ in sel], exc, _pesos_iguais([t for t, _ in sel]), scores, reb, 252, req, falt)


def _exec_dividend_growth(universo: list[dict], params: dict) -> dict:
    ipca_ref = float(params.get("ipca_ref_pct", 4.5))
    payout_max = float(params.get("payout_max", 75.0))
    roe_min = float(params.get("roe_min", 12.0))
    req = ["cagr_dividendos", "payout", "roe"]
    reb = {"modo": "dividend_aristocrats_anual", "permitir_vendas": True, "banda_pct": 5.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        cagr_d, payout, roe = a.get("cagr_dividendos"), a.get("payout"), a.get("roe")
        if cagr_d is None or payout is None or roe is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "CAGR dividendos, payout ou ROE ausentes"})
            continue
        avaliaveis += 1
        if a.get("cortes_dividendos"):
            exc.append({"ticker": tk, "motivo": "Corte recente de dividendos"})
            continue
        if payout > 100.0 or payout < 0:
            exc.append({"ticker": tk, "motivo": f"Payout insustentável ({payout:.1f}%)"})
            continue
        if cagr_d > ipca_ref and payout <= payout_max and roe >= roe_min:
            sc = cagr_d * 0.6 + roe * 0.4
            sel.append((tk, sc))
            scores[tk] = sc
        else:
            exc.append({"ticker": tk, "motivo": f"CAGR_div={cagr_d:.1f}%, Payout={payout:.1f}%, ROE={roe:.1f}%"})
    if avaliaveis == 0:
        return _res_exec("dividend_growth", [], exc, {}, scores, reb, 252, req, falt, "Sem CAGR de dividendos, payout e ROE para Dividend Growth.")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("dividend_growth", [t for t, _ in sel], exc, _pesos_por_score(sel), scores, reb, 252, req, falt)


def _exec_risk_parity(universo: list[dict], params: dict) -> dict:
    req = ["volatilidade_aa_ou_precos"]
    reb = {"modo": "inverso_volatilidade_trimestral", "permitir_vendas": True, "banda_pct": 3.0}
    vols, exc, falt = {}, [], []
    for a in universo:
        tk = a["ticker"]
        v = a.get("volatilidade_aa")
        if v is None:
            v = _vol_de_precos(a.get("precos"))
        if v is None or v <= 1e-9:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Sem histórico para estimar volatilidade"})
            continue
        vols[tk] = float(v)
    if not vols:
        return _res_exec("risk_parity", [], exc, {}, {}, reb, 63, req, falt, "Sem histórico de preços/volatilidade para Risk Parity.")
    inv = {tk: 1.0 / v for tk, v in vols.items()}
    aloc = _normalizar_pesos(inv)
    return _res_exec("risk_parity", list(aloc.keys()), exc, aloc, {tk: round(v * 100.0, 2) for tk, v in vols.items()}, reb, 63, req, falt)


def _exec_min_variance(universo: list[dict], params: dict) -> dict:
    req = ["precos_20d"]
    reb = {"modo": "minima_variancia_markowitz", "permitir_vendas": True, "banda_pct": 3.0}
    validos, series_rets, exc, falt = [], [], [], []
    for a in universo:
        tk = a["ticker"]
        precos = a.get("precos") or []
        if len(precos) < 20:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Menos de 20 observações de preço"})
            continue
        rets = [(precos[i] / precos[i - 1]) - 1.0 for i in range(1, len(precos)) if precos[i - 1] > 0]
        if len(rets) < 19:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Série de retornos insuficiente"})
            continue
        validos.append(tk)
        series_rets.append(rets)
    if len(validos) < 2:
        return _res_exec("min_variance", [], exc, {}, {}, reb, 63, req, falt, "São necessários ao menos 2 ativos com >= 20 observações para Minimum Variance.")
    cov = _cov_matrix(series_rets)
    n = len(validos)
    # Projected gradient descent long-only: min w^T Sigma w s.t. w >= 0, sum(w) = 1
    w = [1.0 / n] * n
    lr = 0.2
    for _ in range(120):
        grad = [2.0 * sum(cov[i][j] * w[j] for j in range(n)) for i in range(n)]
        gnorm = math.sqrt(sum(g * g for g in grad))
        if gnorm < 1e-12:
            break
        w = [max(0.0, w[i] - lr * grad[i] / max(1e-6, gnorm)) for i in range(n)]
        s = sum(w)
        if s <= 0:
            w = [1.0 / n] * n
        else:
            w = [x / s for x in w]
    aloc = {validos[i]: round(w[i], 6) for i in range(n) if w[i] > 1e-4}
    scores = {validos[i]: round(cov[i][i] * 252.0 * 100.0, 4) for i in range(n)}
    return _res_exec("min_variance", list(aloc.keys()), exc, aloc, scores, reb, 63, req, falt)


def _exec_equal_weight(universo: list[dict], params: dict) -> dict:
    req = ["preco"]
    reb = {"modo": "periodico_1n", "permitir_vendas": True, "banda_pct": 0.0}
    sel, exc, falt = [], [], []
    for a in universo:
        tk = a["ticker"]
        if a.get("preco") is None or float(a["preco"]) <= 0:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Preço indisponível"})
            continue
        sel.append(tk)
    if not sel:
        return _res_exec("equal_weight", [], exc, {}, {}, reb, 63, req, falt, "Sem ativos com preço válido para Equal Weight.")
    return _res_exec("equal_weight", sel, exc, _pesos_iguais(sel), {t: round(100.0 / len(sel), 2) for t in sel}, reb, 63, req, falt)


def _exec_factor_investing(universo: list[dict], params: dict) -> dict:
    top_n = int(params.get("top_n", max(1, len(universo) // 2)))
    req = ["pl", "roic", "precos_60d"]
    reb = {"modo": "multifator_trimestral", "permitir_vendas": True, "banda_pct": 5.0}
    cand, exc, falt = [], [], []
    for a in universo:
        tk = a["ticker"]
        pl, roic = a.get("pl"), a.get("roic")
        precos = a.get("precos") or []
        mom = a.get("ret_12m_1m")
        if mom is None and len(precos) >= 60 and precos[-60] > 0:
            mom = (precos[-1] / precos[-60]) - 1.0
        vol = a.get("volatilidade_aa") or _vol_de_precos(precos)
        if pl is None or roic is None or mom is None or vol is None or pl <= 0:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Dados incompletos para Valor+Qualidade+Momentum+BaixaVol"})
            continue
        cand.append((tk, 1.0 / pl, roic, mom, -vol))
    if not cand:
        return _res_exec("factor_investing", [], exc, {}, {}, reb, 63, req, falt, "Sem dados completos de Valor, Qualidade, Momentum e Volatilidade para Factor Investing.")
    n = len(cand)
    def _rank_map(idx: int) -> dict[str, float]:
        ordered = sorted(cand, key=lambda x: x[idx])
        return {ordered[i][0]: (i + 1) / n for i in range(n)}
    r_val, r_qual, r_mom, r_vol = _rank_map(1), _rank_map(2), _rank_map(3), _rank_map(4)
    scored = sorted([(tk, (r_val[tk] + r_qual[tk] + r_mom[tk] + r_vol[tk]) * 25.0) for tk, *_ in cand], key=lambda x: x[1], reverse=True)
    top = scored[:top_n]
    return _res_exec("factor_investing", [t for t, _ in top], exc, _pesos_por_score(top), {t: s for t, s in scored}, reb, 63, req, falt)


def _exec_dca(universo: list[dict], params: dict) -> dict:
    req = ["preco"]
    reb = {"modo": "aportes_periodicos", "permitir_vendas": False, "banda_pct": 0.0}
    sel, exc, falt = [], [], []
    for a in universo:
        tk = a["ticker"]
        if a.get("preco") is None or float(a["preco"]) <= 0:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Preço indisponível"})
            continue
        sel.append(tk)
    if not sel:
        return _res_exec("dca", [], exc, {}, {}, reb, 21, req, falt, "Sem ativos com preço válido para DCA.")
    pesos_alvo = params.get("pesos_alvo")
    if isinstance(pesos_alvo, dict) and any(t in pesos_alvo for t in sel):
        aloc = _normalizar_pesos({t: float(pesos_alvo.get(t, 0.0)) for t in sel})
    else:
        aloc = _pesos_iguais(sel)
    return _res_exec("dca", sel, exc, aloc, {t: round(aloc[t] * 100.0, 2) for t in aloc}, reb, 21, req, falt)


def _exec_dogs_of_the_dow(universo: list[dict], params: dict) -> dict:
    top_n = int(params.get("top_n", 10))
    liq_min = float(params.get("liquidez_diaria_min", 0.0))
    req = ["dy_pct"]
    reb = {"modo": "top_dy_anual", "permitir_vendas": True, "banda_pct": 0.0}
    cand, exc, falt = [], [], []
    for a in universo:
        tk = a["ticker"]
        dy = a.get("dy_pct")
        if dy is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "DY ausente"})
            continue
        liq = a.get("liquidez_diaria")
        if liq_min > 0 and liq is not None and liq < liq_min:
            exc.append({"ticker": tk, "motivo": "Liquidez abaixo do mínimo para blue chips"})
            continue
        if dy > 0:
            cand.append((tk, float(dy)))
        else:
            exc.append({"ticker": tk, "motivo": "DY <= 0"})
    if not cand:
        return _res_exec("dogs_of_the_dow", [], exc, {}, {}, reb, 252, req, falt, "Sem DY disponível para Dogs of the Dow.")
    cand.sort(key=lambda x: x[1], reverse=True)
    top = cand[:top_n]
    return _res_exec("dogs_of_the_dow", [t for t, _ in top], exc, _pesos_iguais([t for t, _ in top]), {t: d for t, d in cand}, reb, 252, req, falt)


def _exec_can_slim(universo: list[dict], params: dict) -> dict:
    cresc_min = float(params.get("crescimento_lpa_min", 25.0))
    roe_min = float(params.get("roe_min", 17.0))
    dist_max = float(params.get("dist_max_52s_pct", 15.0))
    vol_rel_min = float(params.get("volume_relativo_min", 1.2))
    top_n = int(params.get("top_n", 8))
    req = ["crescimento_lpa", "roe", "dist_max_52s_pct", "volume_relativo"]
    reb = {"modo": "lideranca_tecnica_stop_8pct", "permitir_vendas": True, "stop_loss_pct": 8.0, "banda_pct": 0.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        g, roe, dist, vr = a.get("crescimento_lpa"), a.get("roe"), a.get("dist_max_52s_pct"), a.get("volume_relativo")
        precos = a.get("precos") or []
        if dist is None and len(precos) >= 20:
            hi = max(precos[-252:])
            dist = ((hi - precos[-1]) / hi) * 100.0 if hi > 0 else None
        if g is None or roe is None or dist is None or vr is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "Dados CAN SLIM (crescimento LPA, ROE, máxima 52s, volume relativo) ausentes"})
            continue
        avaliaveis += 1
        if a.get("acima_sma200") is False:
            exc.append({"ticker": tk, "motivo": "Tendência de baixa (abaixo da SMA 200)"})
            continue
        if g >= cresc_min and roe >= roe_min and dist <= dist_max and vr >= vol_rel_min:
            sc = g * 0.4 + roe * 0.3 + max(0.0, 15.0 - dist) + vr * 5.0
            sel.append((tk, sc))
            scores[tk] = sc
        else:
            exc.append({"ticker": tk, "motivo": f"Não atende CAN SLIM (g={g:.1f}%, ROE={roe:.1f}%, dist52s={dist:.1f}%, vol_rel={vr:.2f})"})
    if avaliaveis == 0:
        return _res_exec("can_slim", [], exc, {}, scores, reb, 21, req, falt, "Sem crescimento de LPA, ROE, proximidade da máxima 52s e volume relativo para CAN SLIM.")
    sel.sort(key=lambda x: x[1], reverse=True)
    sel = sel[:top_n]
    return _res_exec("can_slim", [t for t, _ in sel], exc, _pesos_iguais([t for t, _ in sel]), scores, reb, 21, req, falt)


def _exec_coffee_can(universo: list[dict], params: dict) -> dict:
    roic_min = float(params.get("roic_min", 15.0))
    cresc_min = float(params.get("crescimento_receita_min", 10.0))
    req = ["roic", "crescimento_receita"]
    reb = {"modo": "nenhum_zero_giro", "permitir_vendas": False, "banda_pct": 0.0}
    sel, exc, scores, falt = [], [], {}, []
    avaliaveis = 0
    for a in universo:
        tk = a["ticker"]
        roic, cresc = a.get("roic"), a.get("crescimento_receita")
        if roic is None or cresc is None:
            falt.append(tk)
            exc.append({"ticker": tk, "motivo": "ROIC ou crescimento de receita ausentes"})
            continue
        avaliaveis += 1
        if roic >= roic_min and cresc >= cresc_min:
            sc = roic + cresc
            sel.append((tk, sc))
            scores[tk] = sc
        else:
            falhas = []
            if roic < roic_min:
                falhas.append(f"ROIC {roic:.1f}% abaixo de {roic_min:.0f}%")
            if cresc < cresc_min:
                falhas.append(f"receita crescendo {cresc:.1f}%, abaixo de {cresc_min:.0f}%")
            txt = " e ".join(falhas)
            exc.append({"ticker": tk, "motivo": txt[:1].upper() + txt[1:]})
    if avaliaveis == 0:
        return _res_exec("coffee_can", [], exc, {}, scores, reb, 0, req, falt, "Sem ROIC e crescimento de receita para Coffee Can.")
    sel.sort(key=lambda x: x[1], reverse=True)
    return _res_exec("coffee_can", [t for t, _ in sel], exc, _pesos_iguais([t for t, _ in sel]), scores, reb, 0, req, falt)


REGISTRO_ESTRATEGIAS = {
    "value_graham": {"fn": _exec_value_graham, "frequencia_dias": 126, "rebalanceamento": "semestral", "dados_necessarios": ["preco", "pl", "pvp", "lpa", "vpa"]},
    "quality_buffett": {"fn": _exec_quality_buffett, "frequencia_dias": 252, "rebalanceamento": "anual", "dados_necessarios": ["roic", "roe", "margem_liquida"]},
    "growth_lynch": {"fn": _exec_growth_lynch, "frequencia_dias": 63, "rebalanceamento": "trimestral", "dados_necessarios": ["pl", "crescimento_lpa"]},
    "dividend_bazin": {"fn": _exec_dividend_bazin, "frequencia_dias": 126, "rebalanceamento": "semestral", "dados_necessarios": ["preco", "dy_pct"]},
    "acumulacao_barsi": {"fn": _exec_acumulacao_barsi, "frequencia_dias": 21, "rebalanceamento": "via_aportes", "dados_necessarios": ["setor_id", "dy_pct"]},
    "magic_formula": {"fn": _exec_magic_formula, "frequencia_dias": 252, "rebalanceamento": "anual", "dados_necessarios": ["ebit_ev", "roic"]},
    "all_weather": {"fn": _exec_all_weather, "frequencia_dias": 252, "rebalanceamento": "desvio_5_pct", "dados_necessarios": ["classe", "rf_tipo"]},
    "permanent_portfolio": {"fn": _exec_permanent_portfolio, "frequencia_dias": 126, "rebalanceamento": "banda_15_35", "dados_necessarios": ["classe", "rf_tipo"]},
    "barbell_taleb": {"fn": _exec_barbell_taleb, "frequencia_dias": 126, "rebalanceamento": "semestral", "dados_necessarios": ["classe"]},
    "buy_and_hold": {"fn": _exec_buy_and_hold, "frequencia_dias": 0, "rebalanceamento": "via_aportes", "dados_necessarios": ["preco"]},
    "momentum": {"fn": _exec_momentum, "frequencia_dias": 21, "rebalanceamento": "mensal", "dados_necessarios": ["precos_60d"]},
    "contrarian": {"fn": _exec_contrarian, "frequencia_dias": 126, "rebalanceamento": "semestral", "dados_necessarios": ["pvp", "pl"]},
    "small_caps": {"fn": _exec_small_caps, "frequencia_dias": 126, "rebalanceamento": "semestral", "dados_necessarios": ["market_cap", "liquidez_diaria"]},
    "deep_value": {"fn": _exec_deep_value, "frequencia_dias": 252, "rebalanceamento": "anual", "dados_necessarios": ["preco", "pvp"]},
    "dividend_growth": {"fn": _exec_dividend_growth, "frequencia_dias": 252, "rebalanceamento": "anual", "dados_necessarios": ["cagr_dividendos", "payout", "roe"]},
    "risk_parity": {"fn": _exec_risk_parity, "frequencia_dias": 63, "rebalanceamento": "trimestral", "dados_necessarios": ["volatilidade_aa_ou_precos"]},
    "min_variance": {"fn": _exec_min_variance, "frequencia_dias": 63, "rebalanceamento": "trimestral", "dados_necessarios": ["precos_20d"]},
    "equal_weight": {"fn": _exec_equal_weight, "frequencia_dias": 63, "rebalanceamento": "trimestral", "dados_necessarios": ["preco"]},
    "factor_investing": {"fn": _exec_factor_investing, "frequencia_dias": 63, "rebalanceamento": "trimestral", "dados_necessarios": ["pl", "roic", "precos_60d"]},
    "dca": {"fn": _exec_dca, "frequencia_dias": 21, "rebalanceamento": "via_aportes", "dados_necessarios": ["preco"]},
    "carteira_60_40": {"fn": _exec_carteira_60_40, "frequencia_dias": 126, "rebalanceamento": "semestral", "dados_necessarios": ["classe"]},
    "dogs_of_the_dow": {"fn": _exec_dogs_of_the_dow, "frequencia_dias": 252, "rebalanceamento": "anual", "dados_necessarios": ["dy_pct"]},
    "can_slim": {"fn": _exec_can_slim, "frequencia_dias": 21, "rebalanceamento": "ativo_stop", "dados_necessarios": ["crescimento_lpa", "roe", "dist_max_52s_pct", "volume_relativo"]},
    "coffee_can": {"fn": _exec_coffee_can, "frequencia_dias": 0, "rebalanceamento": "nenhum", "dados_necessarios": ["roic", "crescimento_receita"]},
}


def executar_estrategia(estrategia_id: str, universo: list[dict], parametros: dict | None = None) -> dict:
    """Executa uma das 24 estratégias registradas.

    - Estratégia desconhecida -> erro explícito (NUNCA faz fallback para Buy and Hold).
    - Dados insuficientes -> status INDISPONIVEL com lista de dados faltantes.
    """
    eid = (estrategia_id or "").strip().lower()
    spec = REGISTRO_ESTRATEGIAS.get(eid)
    if not spec:
        return {
            "status": "ERRO",
            "codigo": "ESTRATEGIA_DESCONHECIDA",
            "estrategia_id": eid,
            "erro": f"Estratégia desconhecida: '{estrategia_id}'. Não é permitido fallback silencioso para Buy and Hold.",
        }
    if not universo:
        return {
            "status": "INDISPONIVEL",
            "estrategia_id": eid,
            "motivo": "Universo de ativos vazio.",
            "alocacao": {},
            "dados_necessarios": spec["dados_necessarios"],
        }
    return spec["fn"](universo, parametros or {})

