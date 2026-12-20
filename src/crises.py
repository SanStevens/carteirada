"""Motor de Crises e Guerras Históricas — Carteirada V2.1 (P0.2).

Base histórica estruturada com 18 acontecimentos documentados (1929 a 2023), implementando
efetivamente os 4 níveis de evidência:
  * Nível A — Retorno observado no SQLite com validação estrita de janela (proximidade da
    data inicial e final, cobertura temporal mínima, ausência de lacunas excessivas e câmbio).
  * Nível B — Benchmark setorial/classe documentado da época (ou fórmula financeira de RF).
  * Nível C — Estimativa estatística (betas OLS do ativo × choques macro observados da crise).
  * Nível D — Dados insuficientes ou ativo inexistente na época (ex: Bitcoin antes de 2009).

Quando a cobertura válida for 0% (100% Nível D), retorna `status='INDISPONIVEL'` e
`impacto_pct=None`, `impacto_rs=None` — jamais 0%.
"""
from datetime import datetime
from db import conectar
from lobos import consolidar_carteira
from renda_fixa import simular_choque_juros_rf, dias_uteis_entre
from sensibilidade import estimar_sensibilidade_ativo
from classes_carteira import classe_de_risco

# Ano aproximado de existencia da classe/ativo para evitar anacronismo historico
ANO_EXISTENCIA_CLASSE = {
    "cripto": 2009,      # Genesis block do Bitcoin: jan/2009
    "fii": 1993,         # Lei 8.668/93 criou os FIIs no Brasil
    "acao_br": 1968,     # Serie historica do Ibovespa inicia em 1968
    "exterior": 1926,    # S&P / bolsas EUA
    "renda_fixa": 1994,  # Plano Real / titulos pos-1994 no formato atual
}

# Base estruturada de 18 crises e guerras historicas documentadas
CRISES_HISTORICAS = [
    {
        "id": "grande_depressao_1929",
        "ano": "1929–1932",
        "ano_num": 1929,
        "titulo": "Grande Depressão (Crash de Wall Street)",
        "tipo": "Colapso Financeiro e Deflação",
        "data_inicio": "1929-09-03",
        "data_choque": "1929-10-29",
        "data_fundo_mercado": "1932-07-08",
        "tempo_recuperacao_meses": 300,
        "resumo": "Estouro de bolha especulativa alavancada nos EUA seguido de quebra bancária em cadeia e deflação global.",
        "causas": "Crédito especulativo excessivo, contração monetária do Fed e tarifas protecionistas (Smoot-Hawley).",
        "reacao_bancos_centrais": "Aperto inicial seguido de abandono tardio do padrão-ouro e criação do FDIC (1933).",
        "comportamento_investidores": "Benjamin Graham perdeu ~70% entre 1929-32 e formulou a Margem de Segurança em Security Analysis (1934).",
        "referencias": ["Shiller US Stock Market Data", "Friedman & Schwartz (1963)", "NBER"],
        "marcos_reais": {"dow_jones": "-89%", "sp500": "-83%", "pib_eua": "-30%", "desemprego_eua": "25%"},
        "choques_macro": {"sp500": -0.83, "dolar": 0.0, "selic_pp": 0.0},
        "choques_canonicos": {"exterior": -0.83, "etf_indice": -0.83, "tecnologia": -0.85},
        "licao": "Alavancagem em bolhas destrói capital permanentemente; liquidez e margem de segurança determinam sobrevivência.",
    },
    {
        "id": "choque_petroleo_1973",
        "ano": "1973–1974",
        "ano_num": 1973,
        "titulo": "1º Choque do Petróleo (Embargo da OPEP)",
        "tipo": "Guerra / Energia / Estagflação",
        "data_inicio": "1973-10-17",
        "data_choque": "1973-10-19",
        "data_fundo_mercado": "1974-10-03",
        "tempo_recuperacao_meses": 84,
        "resumo": "Embargo árabe após a Guerra do Yom Kippur quadruplicou o preço do petróleo e gerou estagflação global.",
        "causas": "Conflito geopolítico no Oriente Médio + colapso recente de Bretton Woods (1971).",
        "reacao_bancos_centrais": "Aumento errático de juros frente à inflação persistente nos EUA e Europa.",
        "comportamento_investidores": "Warren Buffett aumentou compras em empresas descontadas (ex: Washington Post em 1973) com P/L abaixo de 8.",
        "referencias": ["EIA Historical Crude Prices", "Federal Reserve History", "Berkshire Letters"],
        "marcos_reais": {"petroleo": "+300%", "sp500": "-45%", "inflacao_eua": "12,3%", "ouro": "+130%"},
        "choques_macro": {"sp500": -0.45, "brent": 2.0, "ibov": -0.25},
        "choques_canonicos": {
            "acao_br": -0.25, "exterior": -0.45, "petroleo_gas": +0.30,
            "aviacao_transporte": -0.50, "mineracao_siderurgia": +0.05, "tecnologia": -0.50,
        },
        "licao": "Estagflação castiga múltiplos altos e transporte; produtores de energia e ativos reais protegem melhor.",
    },
    {
        "id": "choque_petroleo_1979",
        "ano": "1979–1982",
        "ano_num": 1979,
        "titulo": "2º Choque do Petróleo & Choque Volcker",
        "tipo": "Guerra / Juros Extremos",
        "data_inicio": "1979-01-16",
        "data_choque": "1979-10-06",
        "data_fundo_mercado": "1982-08-12",
        "tempo_recuperacao_meses": 36,
        "resumo": "Revolução Iraniana disparou o petróleo novamente; Paul Volcker elevou juros EUA a 20% para domar a inflação, detonando a crise da dívida latino-americana.",
        "causas": "Queda na produção iraniana + choque monetário do Fed para quebrar a inércia inflacionária.",
        "reacao_bancos_centrais": "Fed Funds levado a ~20% a.a.; recessão deliberada nos EUA e crise cambial no Brasil.",
        "comportamento_investidores": "Títulos longos prefixados sofreram perdas históricas; ações compradas em 1982 iniciaram bull market de 18 anos.",
        "referencias": ["FRED FEDFUNDS", "IMF Debt Crisis Archive"],
        "marcos_reais": {"fed_funds": "20%", "petroleo": "+150%", "sp500": "-27%", "divida_latam": "Moratória"},
        "choques_macro": {"sp500": -0.27, "brent": 1.2, "ibov": -0.30},
        "choques_canonicos": {"acao_br": -0.30, "exterior": -0.27, "petroleo_gas": +0.25, "aviacao_transporte": -0.40},
        "licao": "Juros reais extremos nos EUA drenam liquidez de mercados emergentes e empresas alavancadas.",
    },
    {
        "id": "black_monday_1987",
        "ano": "1987 (Outubro)",
        "ano_num": 1987,
        "titulo": "Black Monday (Queda de 22,6% em 1 Dia)",
        "tipo": "Choque de Liquidez / Mercado",
        "data_inicio": "1987-10-14",
        "data_choque": "1987-10-19",
        "data_fundo_mercado": "1987-10-19",
        "tempo_recuperacao_meses": 22,
        "resumo": "Maior queda percentual diária da história do Dow Jones (-22,6%), amplificada por vendas programadas (portfolio insurance).",
        "causas": "Juros subindo, déficits gêmeos nos EUA e vendas algorítmicas em cascata.",
        "reacao_bancos_centrais": "Alan Greenspan (Fed) injetou liquidez imediata no dia seguinte, evitando recessão econômica.",
        "comportamento_investidores": "Peter Lynch descreveu o episódio em One Up on Wall Street como pânico sem deterioração equivalente nos lucros.",
        "referencias": ["Federal Reserve Bank of New York", "SEC 1988 Market Break Report"],
        "marcos_reais": {"dow_1d": "-22,6%", "sp500": "-33,5%", "recuperacao": "22 meses"},
        "choques_macro": {"sp500": -0.335, "ibov": -0.20},
        "choques_canonicos": {"acao_br": -0.20, "exterior": -0.335, "etf_indice": -0.335},
        "licao": "Pânicos técnicos de liquidez podem derrubar bolsas violentamente mesmo sem colapso imediato da economia real.",
    },
    {
        "id": "plano_collor_1990",
        "ano": "1990",
        "ano_num": 1990,
        "titulo": "Plano Collor & Confisco da Liquidez",
        "tipo": "Choque Institucional / Doméstico",
        "data_inicio": "1990-03-16",
        "data_choque": "1990-03-16",
        "data_fundo_mercado": "1990-04-30",
        "tempo_recuperacao_meses": 18,
        "resumo": "Bloqueio abrupto de ativos financeiros acima de NCz$ 50 mil paralisou a economia brasileira e derrubou a bolsa.",
        "causas": "Hiperinflação superior a 80% ao mês e choque heterodoxo de liquidez.",
        "reacao_bancos_centrais": "Bloqueio de 80% dos meios de pagamento por 18 meses.",
        "comportamento_investidores": "Ativos fora da jurisdição local e moeda forte preservaram poder de compra.",
        "referencias": ["Banco Central do Brasil — Memória Histórica", "FGV IBRE"],
        "marcos_reais": {"ibov_real": "-65%", "pib_br": "-4,3%", "inflacao_pre": ">80%/mês"},
        "choques_macro": {"ibov": -0.55, "sp500": -0.05},
        "choques_canonicos": {"acao_br": -0.55, "exterior": +0.10, "bancos": -0.50},
        "licao": "Risco jurisdicional existe: diversificação internacional reduz exposição a choques regulatórios domésticos.",
    },
    {
        "id": "crise_mexicana_1994",
        "ano": "1994–1995",
        "ano_num": 1994,
        "titulo": "Crise Mexicana (Efeito Tequila)",
        "tipo": "Crise Cambial Emergente",
        "data_inicio": "1994-12-20",
        "data_choque": "1994-12-20",
        "data_fundo_mercado": "1995-03-09",
        "tempo_recuperacao_meses": 14,
        "resumo": "Desvalorização súbita do peso mexicano contagiou toda a América Latina e derrubou o Ibovespa após o Plano Real.",
        "causas": "Déficit externo elevado no México + alta de juros do Fed em 1994.",
        "reacao_bancos_centrais": "Pacote de resgate EUA/FMI de US$ 50 bi; BCB elevou juros no Brasil para segurar o câmbio.",
        "comportamento_investidores": "Fluxo estrangeiro saiu em bloco de emergentes independentemente de fundamentos locais.",
        "referencias": ["FMI", "BCB Relatório Anual 1995"],
        "marcos_reais": {"ibov": "-42%", "peso_mx": "-50%", "sp500": "+5%"},
        "choques_macro": {"ibov": -0.42, "sp500": +0.05, "selic_pp": 8.0},
        "choques_canonicos": {"acao_br": -0.42, "fii": -0.20, "exterior": +0.08, "bancos": -0.35},
        "licao": "Contágio em emergentes derruba ativos locais saudáveis por fuga de fluxo estrangeiro.",
    },
    {
        "id": "crise_asiatica_1997",
        "ano": "1997",
        "ano_num": 1997,
        "titulo": "Crise Financeira Asiática",
        "tipo": "Crise Cambial / Contágio",
        "data_inicio": "1997-07-02",
        "data_choque": "1997-10-27",
        "data_fundo_mercado": "1997-11-12",
        "tempo_recuperacao_meses": 16,
        "resumo": "Colapso do baht tailandês espalhou-se por Coreia, Indonésia e emergentes; Brasil dobrou juros para defender o real.",
        "causas": "Câmbio fixo com dívida corporativa em dólar na Ásia.",
        "reacao_bancos_centrais": "BCB elevou taxa básica de ~20% para >40% em outubro de 1997.",
        "comportamento_investidores": "Renda fixa pós-fixada no Brasil rendeu juros reais altíssimos enquanto bolsa caiu forte.",
        "referencias": ["FMI 1998", "BCB SGS"],
        "marcos_reais": {"ibov": "-38%", "selic_pico": "43%", "sp500": "-11%"},
        "choques_macro": {"ibov": -0.38, "sp500": -0.11, "selic_pp": 15.0},
        "choques_canonicos": {"acao_br": -0.38, "fii": -0.22, "exterior": -0.08, "bancos": -0.30},
        "licao": "Regimes de câmbio fixo sob ataque forçam choques extremos de juros domésticos.",
    },
    {
        "id": "crise_russa_1998",
        "ano": "1998",
        "ano_num": 1998,
        "titulo": "Moratória Russa & Colapso do LTCM",
        "tipo": "Crise de Crédito / Alavancagem",
        "data_inicio": "1998-08-17",
        "data_choque": "1998-08-17",
        "data_fundo_mercado": "1998-09-10",
        "tempo_recuperacao_meses": 10,
        "resumo": "Rússia declarou moratória da dívida interna; hedge fund hiper-alavancado LTCM quase quebrou o sistema financeiro.",
        "causas": "Queda do petróleo + déficit russo + alavancagem extrema de derivativos no LTCM.",
        "reacao_bancos_centrais": "Fed coordenou resgate privado do LTCM e cortou juros 3 vezes.",
        "comportamento_investidores": "Mostrou que modelos estatísticos normais falham na cauda quando todos estão alavancados no mesmo trade.",
        "referencias": ["Lowenstein (2000) When Genius Failed", "Fed NY"],
        "marcos_reais": {"ibov": "-45%", "sp500": "-19%", "petroleo": "-35%"},
        "choques_macro": {"ibov": -0.45, "sp500": -0.19, "brent": -0.35, "selic_pp": 10.0},
        "choques_canonicos": {"acao_br": -0.45, "fii": -0.25, "exterior": -0.15, "petroleo_gas": -0.42},
        "licao": "Alavancagem + correlações indo para 1 transformam pequenos desvios em risco de ruína.",
    },
    {
        "id": "desvalorizacao_real_1999",
        "ano": "1999 (Janeiro)",
        "ano_num": 1999,
        "titulo": "Desvalorização do Real & Fim da Banda Cambial",
        "tipo": "Crise Cambial Brasileira",
        "data_inicio": "1999-01-13",
        "data_choque": "1999-01-15",
        "data_fundo_mercado": "1999-01-14",
        "tempo_recuperacao_meses": 4,
        "resumo": "Brasil abandonou o câmbio semifixo; dólar saltou de R$ 1,21 para mais de R$ 2,10 em semanas.",
        "causas": "Perda acelerada de reservas internacionais após crises asiática e russa.",
        "reacao_bancos_centrais": "Adoção do tripé macroeconômico (câmbio flutuante, metas de inflação e superávit primário); Selic a 45%.",
        "comportamento_investidores": "Exportadoras e ativos em dólar tiveram forte ganho em reais; empresas com dívida em dólar sem hedge sofreram.",
        "referencias": ["BCB Relatório de Inflação 1999"],
        "marcos_reais": {"dolar": "+65%", "selic_pico": "45%", "ibov_brl": "+151% no ano", "ibov_usd": "-35% no choque"},
        "choques_macro": {"dolar": +0.65, "ibov": -0.20, "selic_pp": 12.0},
        "choques_canonicos": {
            "acao_br": -0.18, "exterior": +0.60, "mineracao_siderurgia": +0.35,
            "papel_celulose": +0.40, "aviacao_transporte": -0.45, "fii": -0.15,
        },
        "licao": "Choque cambial premia quem tem receita ou patrimônio dolarizado e castiga dívidas em dólar sem proteção.",
    },
    {
        "id": "dotcom_2000",
        "ano": "2000–2002",
        "ano_num": 2000,
        "titulo": "Estouro da Bolha Pontocom (Nasdaq -78%)",
        "tipo": "Bolha de Valuation",
        "data_inicio": "2000-03-10",
        "data_choque": "2000-03-10",
        "data_fundo_mercado": "2002-10-09",
        "tempo_recuperacao_meses": 180,
        "resumo": "Empresas de tecnologia sem lucro e com múltiplos extremos desabaram; ações de valor clássicas resistiram.",
        "causas": "Euforia de internet + aperto monetário do Fed em 1999–2000 + fraudes contábeis (Enron/WorldCom).",
        "reacao_bancos_centrais": "Fed cortou juros de 6,5% para 1,0% entre 2001 e 2003.",
        "comportamento_investidores": "Berkshire Hathaway e fundos de valor (Graham/Buffett/Burry) tiveram forte desempenho relativo positivo.",
        "referencias": ["NASDAQ Historical", "Berkshire Hathaway Letters 2000–2002"],
        "marcos_reais": {"nasdaq": "-78%", "sp500": "-45%", "ibov": "-32%", "dolar_br": "+85%"},
        "choques_macro": {"sp500": -0.45, "ibov": -0.28, "dolar": +0.40},
        "choques_canonicos": {
            "acao_br": -0.22, "fii": -0.06, "exterior": -0.25, "tecnologia": -0.65,
            "bancos": -0.08, "energia_eletrica": -0.10, "mineracao_siderurgia": +0.15,
        },
        "licao": "Preço pago importa: múltiplos desconectados de caixa real sofrem correções de anos.",
    },
    {
        "id": "setembro_11_2001",
        "ano": "2001 (Setembro)",
        "ano_num": 2001,
        "titulo": "Atentados de 11 de Setembro",
        "tipo": "Choque Geopolítico Súbito",
        "data_inicio": "2001-09-11",
        "data_choque": "2001-09-17",
        "data_fundo_mercado": "2001-09-21",
        "tempo_recuperacao_meses": 2,
        "resumo": "Bolsas americanas fecharam por 4 pregões; na reabertura, aéreas e seguradoras desabaram e aversão a risco disparou.",
        "causas": "Ataques terroristas nos EUA sobre economia já fragilizada pelo pós-bolha tech.",
        "reacao_bancos_centrais": "Fed cortou 50 bps imediatamente antes da reabertura de Wall Street e injetou liquidez.",
        "comportamento_investidores": "Ouro e Treasuries subiram; setor aéreo levou anos para se recuperar.",
        "referencias": ["NYSE Archive", "Federal Reserve FOMC Sept 2001"],
        "marcos_reais": {"sp500_semana": "-11,6%", "ibov": "-18%", "aereas": "-40%", "dolar_br": "+10%"},
        "choques_macro": {"sp500": -0.12, "ibov": -0.18, "dolar": +0.10},
        "choques_canonicos": {
            "acao_br": -0.18, "fii": -0.10, "exterior": -0.04, "aviacao_transporte": -0.40,
            "seguradoras": -0.25, "petroleo_gas": -0.12,
        },
        "licao": "Choques geopolíticos súbitos atingem desproporcionalmente aviação, turismo e seguros.",
    },
    {
        "id": "subprime_2008",
        "ano": "2008",
        "ano_num": 2008,
        "titulo": "Crise do Subprime (Quebra do Lehman Brothers)",
        "tipo": "Crise Financeira Sistêmica Global",
        "data_inicio": "2008-05-20",
        "data_choque": "2008-09-15",
        "data_fundo_mercado": "2008-10-27",
        "tempo_recuperacao_meses": 24,
        "resumo": "Colapso de hipotecas subprime nos EUA congelou o crédito interbancário global, derrubando bolsas e commodities.",
        "causas": "Securitização opaca de hipotecas de alto risco, alavancagem bancária >30x e falhas de rating.",
        "reacao_bancos_centrais": "Fed levou juros a 0%, lançou Quantitative Easing (QE1) e TARP; BCB liberou compulsórios.",
        "comportamento_investidores": "Michael Burry lucrou operando vendido em subprime; Buffett injetou capital em Goldman Sachs e GE com caixa guardado.",
        "referencias": ["FCIC Report (2011)", "B3 / Ibovespa", "FRED"],
        "marcos_reais": {"ibov": "-41% (pico -60%)", "sp500": "-38% (pico -56%)", "dolar_br": "+32%", "brent": "-70%"},
        "choques_macro": {"ibov": -0.41, "sp500": -0.38, "dolar": +0.32, "brent": -0.55, "selic_pp": 0.0},
        "choques_canonicos": {
            "acao_br": -0.41, "fii": -0.25, "exterior": -0.18, "bancos": -0.35,
            "petroleo_gas": -0.48, "mineracao_siderurgia": -0.52, "varejo_consumo": -0.45,
            "energia_eletrica": -0.22,
        },
        "licao": "Ter caixa em Renda Fixa pós-fixada e exposição em dólar preserva poder de compra e permite rebalancear no fundo.",
    },
    {
        "id": "divida_europeia_2010",
        "ano": "2010–2012",
        "ano_num": 2010,
        "titulo": "Crise da Dívida Soberana Europeia (PIIGS)",
        "tipo": "Crise Fiscal / Soberana",
        "data_inicio": "2010-04-27",
        "data_choque": "2011-08-05",
        "data_fundo_mercado": "2011-10-03",
        "tempo_recuperacao_meses": 18,
        "resumo": "Risco de calote na Grécia e contágio para Espanha e Itália geraram ondas de aversão a risco e volatilidade em bancos.",
        "causas": "União monetária sem união fiscal + dívida soberana elevada após resgates de 2008.",
        "reacao_bancos_centrais": "Mario Draghi (BCE) em jul/2012: 'Whatever it takes', acalmando os spreads europeus.",
        "comportamento_investidores": "Qualidade de balanço e dólar forte superaram ativos cíclicos europeus e emergentes.",
        "referencias": ["BCE", "FMI", "Eurostat"],
        "marcos_reais": {"ibov_2011": "-18%", "stoxx_bancos": "-45%", "dolar_br": "+12%", "ouro": "+28%"},
        "choques_macro": {"ibov": -0.18, "sp500": -0.16, "dolar": +0.12},
        "choques_canonicos": {
            "acao_br": -0.18, "fii": -0.05, "exterior": -0.05, "bancos": -0.22,
            "mineracao_siderurgia": -0.25, "criptoativo": -0.35,
        },
        "licao": "Crises fiscais soberanas se arrastam por anos até intervenção crível de política monetária/fiscal.",
    },
    {
        "id": "colapso_petroleo_2014",
        "ano": "2014–2015",
        "ano_num": 2014,
        "titulo": "Colapso dos Preços do Petróleo (Brent US$ 115 → US$ 30)",
        "tipo": "Choque de Commodities",
        "data_inicio": "2014-06-19",
        "data_choque": "2014-11-27",
        "data_fundo_mercado": "2016-01-20",
        "tempo_recuperacao_meses": 36,
        "resumo": "Expansão do shale oil nos EUA + decisão da OPEP de não cortar produção derrubaram o Brent em mais de 70%.",
        "causas": "Excesso estrutural de oferta global + desaceleração industrial da China.",
        "reacao_bancos_centrais": "Queda do petróleo reduziu inflação nos EUA/Europa, mas pressionou países exportadores.",
        "comportamento_investidores": "Petroleiras alavancadas sofreram severamente; companhias aéreas e consumo se beneficiaram do combustível barato.",
        "referencias": ["EIA", "OPEC Monthly Report"],
        "marcos_reais": {"brent": "-73%", "petr4": "-65%", "dolar_br": "+45%"},
        "choques_macro": {"brent": -0.70, "ibov": -0.15, "dolar": +0.35},
        "choques_canonicos": {
            "acao_br": -0.15, "fii": -0.08, "exterior": +0.30, "petroleo_gas": -0.55,
            "aviacao_transporte": +0.15, "mineracao_siderurgia": -0.35, "criptoativo": -0.40,
        },
        "licao": "Concentrar em commodities cíclicas sem proteção expõe a quedas prolongadas quando o ciclo de oferta vira.",
    },
    {
        "id": "recessao_br_2015",
        "ano": "2015–2016",
        "ano_num": 2015,
        "titulo": "Recessão Brasileira & Crise Fiscal",
        "tipo": "Crise Doméstica / Juros / Fiscal",
        "data_inicio": "2015-01-02",
        "data_choque": "2015-09-09",
        "data_fundo_mercado": "2016-01-26",
        "tempo_recuperacao_meses": 20,
        "resumo": "PIB brasileiro caiu ~7% acumulados em 2 anos, Brasil perdeu grau de investimento, IPCA passou de 10%, Selic foi a 14,25% e dólar disparou quase 50%.",
        "causas": "Deterioração fiscal, crise política, fim do superciclo de commodities e aperto monetário.",
        "reacao_bancos_centrais": "BCB manteve Selic em 14,25% a.a. por mais de um ano até a inflação ceder.",
        "comportamento_investidores": "Dólar, ações EUA e exportadoras dolarizadas protegeram carteiras brasileiras; renda fixa pós-fixada pagou >14% a.a.",
        "referencias": ["IBGE Contas Nacionais", "BCB SGS 432/13522", "S&P Downgrade Sept 2015"],
        "marcos_reais": {"ibov_2015": "-13%", "dolar_2015": "+47%", "selic": "14,25%", "ipca_2015": "10,67%"},
        "choques_macro": {"ibov": -0.18, "sp500": +0.01, "dolar": +0.47, "selic_pp": +2.5},
        "choques_canonicos": {
            "acao_br": -0.18, "fii": -0.12, "exterior": +0.44, "criptoativo": +0.35,
            "mineracao_siderurgia": +0.08, "industria_bens_capital": +0.16,
            "papel_celulose": +0.35, "petroleo_gas": -0.30, "varejo_consumo": -0.38,
        },
        "licao": "Crise doméstica castiga ativos 100% Brasil, mas patrimônio dolarizado e exportadoras amortecem fortemente.",
    },
    {
        "id": "covid_2020",
        "ano": "2020 (Março)",
        "ano_num": 2020,
        "titulo": "Pandemia de Covid-19 (6 Circuit Breakers na B3)",
        "tipo": "Choque Global Súbito",
        "data_inicio": "2020-02-20",
        "data_choque": "2020-03-12",
        "data_fundo_mercado": "2020-03-23",
        "tempo_recuperacao_meses": 9,
        "resumo": "Lockdowns globais derrubaram o Ibovespa ~45% em semanas; dólar saltou de R$ 4,20 para quase R$ 5,90; petróleo futuro chegou a negativo.",
        "causas": "Paralisação simultânea de oferta e demanda global pela pandemia de SARS-CoV-2.",
        "reacao_bancos_centrais": "Fed cortou juros a 0% e lançou QE ilimitado; BCB levou Selic à mínima histórica de 2,00% a.a.",
        "comportamento_investidores": "Correlações foram a 1 no pânico de março; quem não vendeu no fundo e manteve reserva em RF/dólar recuperou em meses.",
        "referencias": ["B3 Circuit Breakers 2020", "FRED", "BCB"],
        "marcos_reais": {"ibov_pico": "-45%", "sp500_pico": "-34%", "dolar": "+35%", "selic": "2,00%"},
        "choques_macro": {"ibov": -0.38, "sp500": -0.34, "dolar": +0.35, "brent": -0.60, "selic_pp": -2.25},
        "choques_canonicos": {
            "acao_br": -0.38, "fii": -0.26, "exterior": -0.10, "criptoativo": -0.40,
            "aviacao_transporte": -0.68, "petroleo_gas": -0.52, "industria_bens_capital": -0.15,
            "tecnologia": +0.05, "varejo_consumo": -0.42,
        },
        "licao": "Em pânicos súbitos quase tudo cai junto no curto prazo; o colchão de Renda Fixa define sua capacidade emocional de atravessar.",
    },
    {
        "id": "ucrania_juros_2022",
        "ano": "2022",
        "ano_num": 2022,
        "titulo": "Guerra da Ucrânia + Aperto Global de Juros (Fed)",
        "tipo": "Guerra & Inflação Global",
        "data_inicio": "2022-02-24",
        "data_choque": "2022-02-24",
        "data_fundo_mercado": "2022-10-12",
        "tempo_recuperacao_meses": 15,
        "resumo": "Invasão da Ucrânia disparou petróleo (Brent > US$ 120) e fertilizantes; Fed subiu juros no ritmo mais forte desde 1980, derrubando big techs e cripto.",
        "causas": "Guerra Rússia–Ucrânia + inflação pós-estímulos fiscais/monetários de 2020–21.",
        "reacao_bancos_centrais": "Fed elevou juros de 0,25% para >4,5% em 2022; BCB levou Selic a 13,75%.",
        "comportamento_investidores": "Bolsa brasileira (+4,7%) e petroleiras superaram amplamente Nasdaq (-33%) e criptoativos (-64%).",
        "referencias": ["B3 2022", "FRED", "EIA Brent 2022"],
        "marcos_reais": {"ibov": "+4,7%", "sp500": "-19%", "nasdaq": "-33%", "btc": "-64%", "brent_pico": "US$ 128"},
        "choques_macro": {"ibov": +0.047, "sp500": -0.19, "dolar": -0.05, "brent": +0.40, "selic_pp": +4.5},
        "choques_canonicos": {
            "acao_br": +0.04, "fii": +0.02, "exterior": -0.22, "tecnologia": -0.35,
            "criptoativo": -0.64, "petroleo_gas": +0.35, "bancos": +0.10, "fii_papel_credito": +0.10,
            "aviacao_transporte": -0.35,
        },
        "licao": "Guerras com choque de energia + juros em alta favorecem commodities energéticas e caixa pós-fixado, castigando ativos de duration longa (tech/cripto).",
    },
    {
        "id": "crise_bancaria_eua_2023",
        "ano": "2023 (Março)",
        "ano_num": 2023,
        "titulo": "Crise Bancária Regional Americana (SVB / Credit Suisse)",
        "tipo": "Risco de Duration Bancária",
        "data_inicio": "2023-03-08",
        "data_choque": "2023-03-10",
        "data_fundo_mercado": "2023-03-15",
        "tempo_recuperacao_meses": 3,
        "resumo": "Corrida bancária derrubou o Silicon Valley Bank (SVB) após perdas de marcação a mercado em Treasuries longos; Credit Suisse foi absorvido pelo UBS.",
        "causas": "Descasamento de prazos: depósitos de curto prazo aplicados em títulos prefixados longos sem hedge de juros.",
        "reacao_bancos_centrais": "Fed criou linha BTFP garantindo liquidez ao par e FDIC cobriu depositantes do SVB.",
        "comportamento_investidores": "Ouro e Bitcoin subiram como hedge contra estresse bancário; bancos regionais caíram >30%.",
        "referencias": ["Federal Reserve SVB Review (April 2023)", "FINMA / UBS"],
        "marcos_reais": {"bancos_reg_eua": "-30%", "ouro": "+9%", "btc": "+25%", "sp500": "-5%"},
        "choques_macro": {"sp500": -0.05, "ibov": -0.04, "dolar": +0.02},
        "choques_canonicos": {
            "acao_br": -0.04, "fii": -0.03, "exterior": -0.03, "bancos": -0.14,
            "criptoativo": +0.20, "tecnologia": +0.02,
        },
        "licao": "Mesmo títulos públicos 'sem risco de crédito' geram prejuízo real de marcação a mercado se a duration for mal gerida.",
    },
]


def _parse_d(s: str):
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def _validar_serie_na_janela(
    datas_precos: list[tuple],
    dt_ini,
    dt_fim,
    rotulo: str = "ativo",
) -> dict:
    """Valida integridade temporal de uma série (ativo ou câmbio USD/BRL) dentro da janela da crise.

    Verifica: mínimo de observações, proximidade com data inicial (<=10d) e final (<=10d),
    cobertura temporal de pregões (>=65%), ausência de lacunas excessivas (<=15d) e
    ausência de datas futuras fora da janela.
    """
    # Garante filtro estrito na janela (zero vazamento de datas fora de [dt_ini, dt_fim])
    filtrados = [(d, px) for d, px in datas_precos if dt_ini <= d <= dt_fim and px is not None and px > 0]
    if len(filtrados) < 4:
        return {"valido": False, "motivo": f"Apenas {len(filtrados)} cotações válidas de {rotulo} na janela"}

    datas = [x[0] for x in filtrados]
    precos = [x[1] for x in filtrados]

    dist_ini = (datas[0] - dt_ini).days
    if dist_ini > 10:
        return {"valido": False, "motivo": f"Ausência da data inicial em {rotulo} (1ª cotação {dist_ini}d após início)"}

    dist_fim = (dt_fim - datas[-1]).days
    if dist_fim > 10:
        return {"valido": False, "motivo": f"Ausência da data final em {rotulo} (última cotação {dist_fim}d antes do fim)"}

    du_esperados = max(1, dias_uteis_entre(dt_ini, dt_fim))
    cobertura_temporal = len(filtrados) / du_esperados
    if cobertura_temporal < 0.65:
        return {
            "valido": False,
            "motivo": f"Cobertura temporal insuficiente em {rotulo} ({len(filtrados)}/{du_esperados} pregões = {cobertura_temporal*100:.0f}%)",
        }

    max_gap = max((datas[i] - datas[i - 1]).days for i in range(1, len(datas)))
    if max_gap > 15:
        return {"valido": False, "motivo": f"Lacuna excessiva de {max_gap} dias sem cotação em {rotulo}"}

    return {
        "valido": True,
        "datas": datas,
        "precos": precos,
        "p0": precos[0],
        "p1": precos[-1],
        "d0": datas[0],
        "d1": datas[-1],
        "n_pregoes": len(filtrados),
        "cobertura_temporal_pct": round(min(100.0, cobertura_temporal * 100.0), 1),
    }


def _retorno_observado_janela(
    ticker: str,
    d_ini: str,
    d_fim: str,
    moeda_ativo: str = "BRL",
    db_path: str | None = None,
) -> dict:
    """Nível A com validação rigorosa de integridade temporal tanto para o ativo quanto para o USD/BRL."""
    dt_ini = _parse_d(d_ini)
    dt_fim = _parse_d(d_fim)
    if dt_fim <= dt_ini:
        return {"valido": False, "motivo": "Janela histórica degenerada (data_fim <= data_inicio)"}

    with conectar(db_path) as conn:
        rows = conn.execute(
            """
            SELECT data, COALESCE(fechamento_ajustado, fechamento) AS px, moeda
            FROM precos_historicos
            WHERE ticker = ? AND data >= ? AND data <= ?
            ORDER BY data ASC
            """,
            (ticker.upper(), d_ini, d_fim),
        ).fetchall()

    serie_ativo = [(_parse_d(r["data"]), float(r["px"])) for r in rows if r["px"] is not None]
    val_ativo = _validar_serie_na_janela(serie_ativo, dt_ini, dt_fim, rotulo=ticker.upper())
    if not val_ativo["valido"]:
        return val_ativo

    p0, p1 = val_ativo["p0"], val_ativo["p1"]
    ret_orig = (p1 / p0) - 1.0
    moeda = (rows[0]["moeda"] or moeda_ativo or "BRL").upper()

    # Validacao cambial simetrica para ativos em USD (exige cobertura, proximidade e alinhamento temporal!)
    if moeda == "USD":
        fx_mapa: dict[str, float] = {}
        with conectar(db_path) as conn:
            for r in conn.execute(
                "SELECT data, valor FROM macro_historico WHERE chave IN ('usd_brl', 'usd_brl_mkt') AND data >= ? AND data <= ? ORDER BY data ASC",
                (d_ini, d_fim),
            ).fetchall():
                if r["valor"] is not None and float(r["valor"]) > 0:
                    fx_mapa[r["data"]] = float(r["valor"])
            for r in conn.execute(
                "SELECT data, COALESCE(fechamento_ajustado, fechamento) AS px FROM precos_historicos WHERE UPPER(ticker) = 'USDBRL' AND data >= ? AND data <= ? ORDER BY data ASC",
                (d_ini, d_fim),
            ).fetchall():
                if r["px"] is not None and float(r["px"]) > 0:
                    fx_mapa[r["data"]] = float(r["px"])

        serie_fx = [(_parse_d(d), px) for d, px in sorted(fx_mapa.items())]
        val_fx = _validar_serie_na_janela(serie_fx, dt_ini, dt_fim, rotulo="câmbio USD/BRL")
        if not val_fx["valido"]:
            return {"valido": False, "motivo": val_fx["motivo"]}

        # Alinhamento temporal entre ativo (EUA/global) e cambio (BR), tolerando feriados distintos (<= 7d)
        # e exigindo que o cambio nao seja futuro em relacao a data final do ativo
        fx_datas = val_fx["datas"]
        fx_precos = val_fx["precos"]

        def _fx_ate(alvo):
            candidatos = [(d, px) for d, px in zip(fx_datas, fx_precos) if d <= alvo]
            if not candidatos:
                # Tolera feriado local de ate 3 dias se nao houver anterior, desde que dentro da janela
                prox = [(d, px) for d, px in zip(fx_datas, fx_precos) if abs((d - alvo).days) <= 3]
                return prox[0] if prox else (None, None)
            d_best, px_best = candidatos[-1]
            return (d_best, px_best) if (alvo - d_best).days <= 7 else (None, None)

        d_fx0, fx0 = _fx_ate(val_ativo["d0"])
        d_fx1, fx1 = _fx_ate(val_ativo["d1"])
        if fx0 is None or fx1 is None or fx0 <= 0 or fx1 <= 0:
            return {"valido": False, "motivo": "Câmbio USD/BRL sem alinhamento temporal nas extremidades da crise"}
        ret_brl = ((p1 * fx1) / (p0 * fx0)) - 1.0
    else:
        ret_brl = ret_orig

    return {
        "valido": True,
        "ret_brl": ret_brl,
        "ret_moeda_original": ret_orig,
        "moeda": moeda,
        "n_pregoes": val_ativo["n_pregoes"],
        "cobertura_temporal_pct": val_ativo["cobertura_temporal_pct"],
    }


_SENS_MEMO: dict = {}
_SENS_VALIDADE_S = 300


def _sensibilidade_memo(ticker: str, db_path: str | None) -> dict:
    """A regressão do ativo não depende da crise: calcula uma vez e reaproveita por alguns minutos.
    Antes era refeita para cada crise (dezenas de vezes por abertura da tela inicial)."""
    import time as _t
    k = (ticker, db_path)
    hit = _SENS_MEMO.get(k)
    if hit and _t.monotonic() - hit[0] < _SENS_VALIDADE_S:
        return hit[1]
    reg = estimar_sensibilidade_ativo(ticker, db_path=db_path)
    _SENS_MEMO[k] = (_t.monotonic(), reg)
    return reg


def _estimar_nivel_c(ticker: str, crise: dict, db_path: str | None = None) -> dict | None:
    """Nível C: estima impacto via betas OLS reais do ativo × choques macro observados da crise."""
    choques_macro = crise.get("choques_macro") or {}
    if not choques_macro:
        return None
    reg = _sensibilidade_memo(ticker, db_path)
    if not reg or reg.get("status") != "CALCULADO" or reg.get("confianca") not in ("ALTA", "MODERADA"):
        return None
    coefs = reg.get("coeficientes") or {}
    mapa_fator = {"ibov": "IBOV", "sp500": "SP500", "dolar": "USDBRL", "brent": "BRENT"}
    soma = 0.0
    usados = []
    for k_macro, val_choque in choques_macro.items():
        f_ols = mapa_fator.get(k_macro)
        if f_ols and f_ols in coefs:
            b = float(coefs[f_ols]["beta"])
            soma += b * float(val_choque)
            usados.append(f"{f_ols}(β={b:.2f}×{val_choque*100:+.0f}%)")
    if not usados:
        return None
    soma = max(-0.98, min(3.0, soma))
    return {
        "ret": soma,
        "desc": f"Modelo estatístico OLS (R²_aj={reg['r2_ajustado']:.2f}, n={reg['n_observacoes']}): {', '.join(usados)}",
    }


def _avaliar_ativo_na_crise(ativo: dict, crise: dict, db_path: str | None = None) -> dict:
    """Aplica hierarquia completa (Níveis A, B, C, D) sem inventar retornos anacrônicos."""
    ano_crise = crise["ano_num"]
    cls = ativo["classe"]
    # ETF responde à crise como o que ele carrega (IVVB11 = S&P, BOVA11 = Ibovespa); a época vale pelo índice, como no exterior
    cls_risco = classe_de_risco(ativo)
    tk = ativo["ticker"].upper()
    sid = ativo.get("setor_id") or "outros"
    val = float(ativo.get("valor_atual") or 0.0)
    moeda = (ativo.get("moeda") or ativo.get("moeda_canonica") or "BRL").upper()

    # 0) Verifica anacronismo (ex: Bitcoin em 2008 ou 1929; FIIs em 1973)
    ano_min = ANO_EXISTENCIA_CLASSE.get(cls_risco, 1990)
    if ano_crise < ano_min:
        return {
            "ticker": tk,
            "nivel": "D",
            "nivel_desc": f"Inexistente na época (classe {cls} surgiu após {ano_min})",
            "pct": None,
            "rs": None,
            "valor_considerado": val,
        }

    # 1) Renda fixa: usa Duration + choque de juros da crise (Nivel B — formula financeira)
    if cls == "renda_fixa":
        rf_det = ativo.get("renda_fixa_detalhe") or {}
        selic_pp = float((crise.get("choques_macro") or {}).get("selic_pp") or 0.0)
        sim_rf = simular_choque_juros_rf(
            valor_atual=val,
            indexador=ativo.get("indexador") or "PRE",
            delta_juros_pp=selic_pp,
            duration_modificada=rf_det.get("duration_modificada"),
            convexidade=rf_det.get("convexidade"),
            anos_restantes=rf_det.get("anos_restantes") or 0.0,
            y_base=rf_det.get("y_base") or 0.10,
        )
        return {
            "ticker": tk,
            "nivel": "B",
            "nivel_desc": f"Reprecificação RF ({sim_rf['metodo']})",
            "pct": sim_rf["impacto_mtm_pct"],
            "rs": sim_rf["impacto_mtm_rs"],
            "efeito_carrego_anual_pp": sim_rf.get("efeito_carrego_anual_pp", 0.0),
            "valor_considerado": val,
        }

    # 2) Nivel A: historico real observado e validado no SQLite na janela exata da crise
    obs = _retorno_observado_janela(tk, crise["data_inicio"], crise["data_fundo_mercado"], moeda_ativo=moeda, db_path=db_path)
    if obs.get("valido"):
        ret_brl = obs["ret_brl"]
        return {
            "ticker": tk,
            "nivel": "A",
            "nivel_desc": f"Histórico observado ({obs['n_pregoes']} pregões, cobertura {obs['cobertura_temporal_pct']}%)",
            "pct": round(ret_brl * 100.0, 2),
            "pct_moeda_original": round(obs["ret_moeda_original"] * 100.0, 2),
            "moeda": obs["moeda"],
            "rs": round(val * ret_brl, 2),
            "valor_considerado": val,
        }

    # 3) Nivel B (setor especifico): aproximacao setorial canonica documentada para a crise
    choques_can = crise.get("choques_canonicos") or {}
    if sid in choques_can:
        f = float(choques_can[sid])
        return {
            "ticker": tk,
            "nivel": "B",
            "nivel_desc": f"Benchmark setorial documentado ({ativo.get('setor_nome')})",
            "pct": round(f * 100.0, 2),
            "rs": round(val * f, 2),
            "valor_considerado": val,
        }

    # 4) Nivel C: estimativa estatistica real via betas OLS × choques macro observados da crise
    est_c = _estimar_nivel_c(tk, crise, db_path=db_path)
    if est_c is not None:
        f = est_c["ret"]
        return {
            "ticker": tk,
            "nivel": "C",
            "nivel_desc": est_c["desc"],
            "pct": round(f * 100.0, 2),
            "rs": round(val * f, 2),
            "valor_considerado": val,
        }

    # 5) Nivel B (classe generica) se nao havia OLS calibrado
    if cls_risco in choques_can:
        f = float(choques_can[cls_risco])
        return {
            "ticker": tk,
            "nivel": "B",
            "nivel_desc": f"Benchmark de classe documentado ({ativo.get('classe_rotulo')})",
            "pct": round(f * 100.0, 2),
            "rs": round(val * f, 2),
            "valor_considerado": val,
        }

    # 6) Nivel D: sem base adequada para esta epoca
    return {
        "ticker": tk,
        "nivel": "D",
        "nivel_desc": f"Dados insuficientes ({obs.get('motivo', 'sem série nem benchmark')})",
        "pct": None,
        "rs": None,
        "valor_considerado": val,
    }


def simular_crises_historicas(db_path: str | None = None) -> dict:
    cart = consolidar_carteira(db_path=db_path)
    itens = cart["itens"]
    total = cart["resumo"]["total_atual"]

    resultados = []
    for cr in CRISES_HISTORICAS:
        delta = 0.0
        det = []
        cob_vals = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 0.0}

        for it in itens:
            av = _avaliar_ativo_na_crise(it, cr, db_path=db_path)
            cob_vals[av["nivel"]] += av["valor_considerado"]
            if av["pct"] is not None and av["rs"] is not None:
                delta += av["rs"]
            det.append(av)

        avaliaveis = [d for d in det if d["pct"] is not None and d["rs"] is not None]
        avaliaveis.sort(key=lambda x: x["rs"])
        cobertura = {
            k: round((v / total * 100.0), 1) if total > 0 else 0.0
            for k, v in cob_vals.items()
        }
        cobertura_util = round(100.0 - cobertura["D"], 1) if total > 0 else 0.0

        # Regra P0.2: quando a cobertura valida for 0%, apresentar INDISPONIVEL, jamais 0%
        if total <= 0 or cobertura_util <= 0.0 or not avaliaveis:
            status_cr = "INDISPONIVEL"
            imp_rs_out = None
            imp_pct_out = None
        else:
            status_cr = "OBSERVADO" if cobertura["A"] >= 80.0 else ("CALCULADO" if cobertura_util >= 80.0 else "PARCIAL")
            imp_rs_out = round(delta, 2)
            imp_pct_out = round((delta / total * 100.0), 2)

        resultados.append({
            "id": cr["id"],
            "ano": cr["ano"],
            "ano_num": cr["ano_num"],
            "titulo": cr["titulo"],
            "tipo": cr["tipo"],
            "status": status_cr,
            "data_inicio": cr["data_inicio"],
            "data_choque": cr["data_choque"],
            "data_fundo_mercado": cr["data_fundo_mercado"],
            "tempo_recuperacao_meses": cr["tempo_recuperacao_meses"],
            "resumo": cr["resumo"],
            "causas": cr["causas"],
            "reacao_bancos_centrais": cr["reacao_bancos_centrais"],
            "comportamento_investidores": cr["comportamento_investidores"],
            "referencias": cr["referencias"],
            "marcos_reais": cr["marcos_reais"],
            "licao": cr["licao"],
            "impacto_rs": imp_rs_out,
            "impacto_pct": imp_pct_out,
            "cobertura_niveis_pct": cobertura,
            "cobertura_valida_pct": cobertura_util,
            "pior_ativo": avaliaveis[0] if avaliaveis else None,
            "melhor_ativo": avaliaveis[-1] if avaliaveis else None,
            "detalhes": det,
        })

    resultados.sort(key=lambda x: x["ano_num"], reverse=True)

    return {
        "aviso": "Reconstrução histórica com hierarquia completa (A=Observado validado, B=Benchmark/Fórmula RF, C=Modelo OLS, D=Inexistente/Insuficiente). Cobertura zero retorna INDISPONIVEL.",
        "total_crises": len(resultados),
        "total_atual": total,
        "crises": resultados,
    }
