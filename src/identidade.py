"""Camada centralizada de identificação, classificação setorial e agrupamento de emissores.

Elimina dependência de correspondência literal de texto de setor (ex: 'Petróleo e Gás' vs
'Energy Minerals' vs 'Oil & Gas') e garante que ações de classes diferentes da mesma
companhia (ex: PETR3 e PETR4) sejam reconhecidas como o mesmo emissor para concentração.
"""
import os
import re
import unicodedata
from db import conectar, agora_iso
from regras_ir import TICKER_B3

# Taxonomia canonica interna (IDs estaveis)
SETORES_CANONICOS = {
    "petroleo_gas": ("Petróleo, Gás e Biocombustíveis", "Energia", "Produtor/Integrado de Energia"),
    "mineracao_siderurgia": ("Mineração e Siderurgia", "Materiais Básicos", "Exportador de Commodities"),
    "papel_celulose": ("Papel e Celulose", "Materiais Básicos", "Exportador de Commodities"),
    "bancos": ("Bancos", "Financeiro", "Instituição Financeira"),
    "seguradoras": ("Seguradoras e Previdência", "Financeiro", "Instituição Financeira"),
    "servicos_financeiros": ("Serviços Financeiros", "Financeiro", "Intermediação Financeira"),
    "energia_eletrica": ("Energia Elétrica", "Utilidade Pública", "Concessão Regulada"),
    "saneamento": ("Saneamento e Água", "Utilidade Pública", "Concessão Regulada"),
    "industria_bens_capital": ("Indústria e Bens de Capital", "Bens Industriais", "Manufatura / Exportação"),
    "aviacao_transporte": ("Aviação e Transporte", "Bens Industriais", "Sensível a Combustível e Câmbio"),
    "varejo_consumo": ("Varejo e Consumo Cíclico", "Consumo Cíclico", "Mercado Doméstico"),
    "alimentos_bebidas": ("Alimentos, Bebidas e Consumo Básico", "Consumo Não Cíclico", "Consumo / Exportação"),
    "saude_farma": ("Saúde e Farmacêutica", "Saúde", "Serviços / Farma"),
    "tecnologia": ("Tecnologia e Software", "Tecnologia", "Crescimento / Tech"),
    "telecom": ("Telecomunicações", "Comunicações", "Infraestrutura Recorrente"),
    "construcao_imobiliario": ("Construção e Imobiliário", "Consumo Cíclico", "Sensível a Juros"),
    "agronegocio": ("Agronegócio", "Consumo Não Cíclico", "Commodities Agrícolas"),
    "fii_papel_credito": ("FII / Fiagro de Papel e Crédito", "Fundos Imobiliários", "Recebíveis / Crédito"),
    "fii_tijolo": ("FII de Tijolo (Logística / Lajes / Shopping)", "Fundos Imobiliários", "Imóveis Físicos"),
    "etf_indice": ("ETF de Índice", "ETFs", "Diversificado"),
    "renda_fixa_soberana": ("Renda Fixa Soberana (Tesouro)", "Renda Fixa", "Títulos Públicos"),
    "renda_fixa_credito": ("Renda Fixa Bancária / Crédito Privado", "Renda Fixa", "CDB / LCI / Debênture"),
    "criptoativo": ("Criptoativos", "Ativos Digitais", "Ativo Digital Global"),
    "outros": ("Outros / Não Classificado", "Geral", "Indefinido"),
}

SETORES_FINANCEIROS = {"bancos", "seguradoras", "servicos_financeiros", "fii_papel_credito", "fii_tijolo"}

# Registro curado de emissores (CNPJ, CVM, bolsa, pais, moeda, setor canonico)
# Permite que PETR3 e PETR4 apontem para o mesmo emissor_id ('BR_PETROBRAS')
EMISSORES_CONHECIDOS = {
    "PETR": {
        "emissor_id": "BR_PETROBRAS",
        "companhia": "Petróleo Brasileiro S.A. — Petrobras",
        "cnpj": "33.000.167/0001-01",
        "codigo_cvm": "9512",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "petroleo_gas",
        "segmento": "Exploração, Refino e Distribuição",
        "categoria_operacional": "Exportador / Commodity Energia",
    },
    "PRIO": {
        "emissor_id": "BR_PRIO",
        "companhia": "PRIO S.A.",
        "cnpj": "10.629.105/0001-68",
        "codigo_cvm": "22187",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "petroleo_gas",
        "segmento": "Exploração e Produção",
        "categoria_operacional": "Exportador / Commodity Energia",
    },
    "RECV": {
        "emissor_id": "BR_PETRORECONCAVO",
        "companhia": "PetroRecôncavo S.A.",
        "cnpj": "03.342.704/0001-30",
        "codigo_cvm": "25780",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "petroleo_gas",
        "segmento": "Exploração Onshore",
        "categoria_operacional": "Commodity Energia",
    },
    "CSAN": {
        "emissor_id": "BR_COSAN",
        "companhia": "Cosan S.A.",
        "cnpj": "50.746.577/0001-15",
        "codigo_cvm": "19836",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "petroleo_gas",
        "segmento": "Energia e Logística",
        "categoria_operacional": "Holding Energia",
    },
    "VALE": {
        "emissor_id": "BR_VALE",
        "companhia": "Vale S.A.",
        "cnpj": "33.592.510/0001-54",
        "codigo_cvm": "4170",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "mineracao_siderurgia",
        "segmento": "Mineração de Ferro e Metais",
        "categoria_operacional": "Exportador / Commodity Minério",
    },
    "GGBR": {
        "emissor_id": "BR_GERDAU",
        "companhia": "Gerdau S.A.",
        "cnpj": "33.611.500/0001-19",
        "codigo_cvm": "3980",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "mineracao_siderurgia",
        "segmento": "Siderurgia",
        "categoria_operacional": "Exportador / Siderurgia",
    },
    "CSNA": {
        "emissor_id": "BR_CSN",
        "companhia": "Companhia Siderúrgica Nacional",
        "cnpj": "33.042.730/0001-04",
        "codigo_cvm": "4030",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "mineracao_siderurgia",
        "segmento": "Siderurgia e Mineração",
        "categoria_operacional": "Commodity",
    },
    "SUZB": {
        "emissor_id": "BR_SUZANO",
        "companhia": "Suzano S.A.",
        "cnpj": "16.404.287/0001-55",
        "codigo_cvm": "13986",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "papel_celulose",
        "segmento": "Papel e Celulose",
        "categoria_operacional": "Exportador Dolarizado",
    },
    "KLBN": {
        "emissor_id": "BR_KLABIN",
        "companhia": "Klabin S.A.",
        "cnpj": "89.637.490/0001-45",
        "codigo_cvm": "12653",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "papel_celulose",
        "segmento": "Papel e Embalagens",
        "categoria_operacional": "Exportador",
    },
    "ITUB": {
        "emissor_id": "BR_ITAU",
        "companhia": "Itaú Unibanco Holding S.A.",
        "cnpj": "60.872.504/0001-23",
        "codigo_cvm": "19348",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "bancos",
        "segmento": "Bancos Comerciais",
        "categoria_operacional": "Instituição Financeira",
    },
    "BBAS": {
        "emissor_id": "BR_BANCO_DO_BRASIL",
        "companhia": "Banco do Brasil S.A.",
        "cnpj": "00.000.000/0001-91",
        "codigo_cvm": "1023",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "bancos",
        "segmento": "Bancos Comerciais",
        "categoria_operacional": "Instituição Financeira",
    },
    "BBDC": {
        "emissor_id": "BR_BRADESCO",
        "companhia": "Banco Bradesco S.A.",
        "cnpj": "60.746.948/0001-12",
        "codigo_cvm": "906",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "bancos",
        "segmento": "Bancos Comerciais",
        "categoria_operacional": "Instituição Financeira",
    },
    "SANB": {
        "emissor_id": "BR_SANTANDER",
        "companhia": "Banco Santander (Brasil) S.A.",
        "cnpj": "90.400.888/0001-42",
        "codigo_cvm": "20532",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "bancos",
        "segmento": "Bancos Comerciais",
        "categoria_operacional": "Instituição Financeira",
    },
    "BPAC": {
        "emissor_id": "BR_BTG",
        "companhia": "Banco BTG Pactual S.A.",
        "cnpj": "30.306.294/0001-45",
        "codigo_cvm": "22616",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "bancos",
        "segmento": "Banco de Investimentos",
        "categoria_operacional": "Instituição Financeira",
    },
    "BBSE": {
        "emissor_id": "BR_BB_SEGURIDADE",
        "companhia": "BB Seguridade Participações S.A.",
        "cnpj": "17.344.597/0001-94",
        "codigo_cvm": "23159",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "seguradoras",
        "segmento": "Seguros",
        "categoria_operacional": "Instituição Financeira",
    },
    "B3SA": {
        "emissor_id": "BR_B3",
        "companhia": "B3 S.A. — Brasil, Bolsa, Balcão",
        "cnpj": "09.346.601/0001-25",
        "codigo_cvm": "21610",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "servicos_financeiros",
        "segmento": "Infraestrutura de Mercado",
        "categoria_operacional": "Serviços Financeiros",
    },
    "WEGE": {
        "emissor_id": "BR_WEG",
        "companhia": "WEG S.A.",
        "cnpj": "84.429.695/0001-11",
        "codigo_cvm": "5410",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "industria_bens_capital",
        "segmento": "Motores, Equipamentos Elétricos e Automação",
        "categoria_operacional": "Exportador Industrial",
    },
    "EMBR": {
        "emissor_id": "BR_EMBRAER",
        "companhia": "Embraer S.A.",
        "cnpj": "07.689.002/0001-89",
        "codigo_cvm": "20087",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "industria_bens_capital",
        "segmento": "Aeronáutica e Defesa",
        "categoria_operacional": "Exportador Industrial",
    },
    "AZUL": {
        "emissor_id": "BR_AZUL",
        "companhia": "Azul S.A.",
        "cnpj": "09.305.994/0001-29",
        "codigo_cvm": "24112",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "aviacao_transporte",
        "segmento": "Transporte Aéreo",
        "categoria_operacional": "Sensível a Petróleo e Dólar",
    },
    "GOLL": {
        "emissor_id": "BR_GOL",
        "companhia": "GOL Linhas Aéreas Inteligentes S.A.",
        "cnpj": "06.164.253/0001-87",
        "codigo_cvm": "19569",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "aviacao_transporte",
        "segmento": "Transporte Aéreo",
        "categoria_operacional": "Sensível a Petróleo e Dólar",
    },
    "RAIL": {
        "emissor_id": "BR_RUMO",
        "companhia": "Rumo S.A.",
        "cnpj": "02.387.241/0001-60",
        "codigo_cvm": "17450",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "aviacao_transporte",
        "segmento": "Transporte Ferroviário",
        "categoria_operacional": "Logística",
    },
    "ELET": {
        "emissor_id": "BR_ELETROBRAS",
        "companhia": "Centrais Elétricas Brasileiras S.A. — Eletrobras",
        "cnpj": "00.001.180/0001-26",
        "codigo_cvm": "2437",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "energia_eletrica",
        "segmento": "Geração e Transmissão",
        "categoria_operacional": "Utilidade Pública",
    },
    "TAEE": {
        "emissor_id": "BR_TAESA",
        "companhia": "Transmissora Aliança de Energia Elétrica S.A.",
        "cnpj": "07.859.971/0001-30",
        "codigo_cvm": "20257",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "energia_eletrica",
        "segmento": "Transmissão de Energia",
        "categoria_operacional": "Utilidade Pública",
    },
    "EGIE": {
        "emissor_id": "BR_ENGIE",
        "companhia": "Engie Brasil Energia S.A.",
        "cnpj": "02.474.103/0001-19",
        "codigo_cvm": "17329",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "energia_eletrica",
        "segmento": "Geração de Energia",
        "categoria_operacional": "Utilidade Pública",
    },
    "SBSP": {
        "emissor_id": "BR_SABESP",
        "companhia": "Cia. de Saneamento Básico do Estado de São Paulo",
        "cnpj": "43.776.517/0001-80",
        "codigo_cvm": "14443",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "saneamento",
        "segmento": "Água e Saneamento",
        "categoria_operacional": "Utilidade Pública",
    },
    "SAPR": {
        "emissor_id": "BR_SANEPAR",
        "companhia": "Companhia de Saneamento do Paraná",
        "cnpj": "76.484.013/0001-45",
        "codigo_cvm": "18627",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "saneamento",
        "segmento": "Água e Saneamento",
        "categoria_operacional": "Utilidade Pública",
    },
    "ABEV": {
        "emissor_id": "BR_AMBEV",
        "companhia": "Ambev S.A.",
        "cnpj": "07.526.557/0001-00",
        "codigo_cvm": "23264",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "alimentos_bebidas",
        "segmento": "Bebidas",
        "categoria_operacional": "Consumo Básico",
    },
    "JBSS": {
        "emissor_id": "BR_JBS",
        "companhia": "JBS S.A.",
        "cnpj": "02.916.265/0001-60",
        "codigo_cvm": "20575",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "alimentos_bebidas",
        "segmento": "Proteína Animal",
        "categoria_operacional": "Exportador Global",
    },
    "LREN": {
        "emissor_id": "BR_RENNER",
        "companhia": "Lojas Renner S.A.",
        "cnpj": "92.754.738/0001-62",
        "codigo_cvm": "8133",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "varejo_consumo",
        "segmento": "Varejo de Vestuário",
        "categoria_operacional": "Mercado Doméstico",
    },
    "MGLU": {
        "emissor_id": "BR_MAGALU",
        "companhia": "Magazine Luiza S.A.",
        "cnpj": "47.960.950/0001-21",
        "codigo_cvm": "22470",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "varejo_consumo",
        "segmento": "Varejo / E-commerce",
        "categoria_operacional": "Sensível a Juros",
    },
    "VIVT": {
        "emissor_id": "BR_VIVO",
        "companhia": "Telefônica Brasil S.A.",
        "cnpj": "02.558.157/0001-62",
        "codigo_cvm": "17671",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "telecom",
        "segmento": "Telecomunicações",
        "categoria_operacional": "Infraestrutura",
    },
    "VGIA": {
        "emissor_id": "BR_VGIA11",
        "companhia": "Valora CRA Fiagro",
        "cnpj": "41.081.088/0001-09",
        "codigo_cvm": "",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "fii_papel_credito",
        "segmento": "Fiagro / Recebíveis Agrícolas",
        "categoria_operacional": "Crédito Privado",
    },
    "MXRF": {
        "emissor_id": "BR_MXRF11",
        "companhia": "Maxi Renda FII",
        "cnpj": "97.521.225/0001-25",
        "codigo_cvm": "",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "fii_papel_credito",
        "segmento": "FII de Papel / CRI",
        "categoria_operacional": "Crédito Imobiliário",
    },
    "HGLG": {
        "emissor_id": "BR_HGLG11",
        "companhia": "Pátria Logística FII",
        "cnpj": "11.728.688/0001-47",
        "codigo_cvm": "",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "fii_tijolo",
        "segmento": "Galpões Logísticos",
        "categoria_operacional": "Imóveis Físicos",
    },
    "KNRI": {
        "emissor_id": "BR_KNRI11",
        "companhia": "Kinea Renda Imobiliária FII",
        "cnpj": "12.005.956/0001-65",
        "codigo_cvm": "",
        "bolsa": "B3",
        "pais": "BR",
        "moeda": "BRL",
        "setor_id": "fii_tijolo",
        "segmento": "Lajes e Logística",
        "categoria_operacional": "Imóveis Físicos",
    },
    "IVVB": {
        "emissor_id": "ETF_SP500_BRL",
        "companhia": "iShares S&P 500 FIC FI Índice (IVVB11)",
        "cnpj": "19.909.560/0001-91",
        "codigo_cvm": "",
        "bolsa": "B3",
        "pais": "US",
        "moeda": "BRL",
        "setor_id": "etf_indice",
        "segmento": "S&P 500",
        "categoria_operacional": "Exposição EUA + Dólar",
    },
    # Ativos EUA
    "AAPL": {
        "emissor_id": "US_APPLE",
        "companhia": "Apple Inc.",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "NASDAQ",
        "pais": "US",
        "moeda": "USD",
        "setor_id": "tecnologia",
        "segmento": "Hardware e Ecossistema Digital",
        "categoria_operacional": "Big Tech EUA",
    },
    "MSFT": {
        "emissor_id": "US_MICROSOFT",
        "companhia": "Microsoft Corporation",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "NASDAQ",
        "pais": "US",
        "moeda": "USD",
        "setor_id": "tecnologia",
        "segmento": "Software e Cloud",
        "categoria_operacional": "Big Tech EUA",
    },
    "GOOGL": {
        "emissor_id": "US_ALPHABET",
        "companhia": "Alphabet Inc.",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "NASDAQ",
        "pais": "US",
        "moeda": "USD",
        "setor_id": "tecnologia",
        "segmento": "Serviços Digitais e IA",
        "categoria_operacional": "Big Tech EUA",
    },
    "NVDA": {
        "emissor_id": "US_NVIDIA",
        "companhia": "NVIDIA Corporation",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "NASDAQ",
        "pais": "US",
        "moeda": "USD",
        "setor_id": "tecnologia",
        "segmento": "Semicondutores",
        "categoria_operacional": "Big Tech EUA",
    },
    "SPY": {
        "emissor_id": "ETF_SP500_USD",
        "companhia": "SPDR S&P 500 ETF Trust",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "NYSE",
        "pais": "US",
        "moeda": "USD",
        "setor_id": "etf_indice",
        "segmento": "S&P 500",
        "categoria_operacional": "Índice Amplo EUA",
    },
    "VOO": {
        "emissor_id": "ETF_SP500_USD",
        "companhia": "Vanguard S&P 500 ETF",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "NYSE",
        "pais": "US",
        "moeda": "USD",
        "setor_id": "etf_indice",
        "segmento": "S&P 500",
        "categoria_operacional": "Índice Amplo EUA",
    },
    # Criptos
    "BTC": {
        "emissor_id": "CRYPTO_BITCOIN",
        "companhia": "Bitcoin",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "GLOBAL",
        "pais": "GLOBAL",
        "moeda": "USD",
        "setor_id": "criptoativo",
        "segmento": "Layer 1 / Reserva Digital",
        "categoria_operacional": "Criptoativo",
    },
    "ETH": {
        "emissor_id": "CRYPTO_ETHEREUM",
        "companhia": "Ethereum",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "GLOBAL",
        "pais": "GLOBAL",
        "moeda": "USD",
        "setor_id": "criptoativo",
        "segmento": "Smart Contracts",
        "categoria_operacional": "Criptoativo",
    },
    "SOL": {
        "emissor_id": "CRYPTO_SOLANA",
        "companhia": "Solana",
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": "GLOBAL",
        "pais": "GLOBAL",
        "moeda": "USD",
        "setor_id": "criptoativo",
        "segmento": "Smart Contracts",
        "categoria_operacional": "Criptoativo",
    },
}

# Equivalencias entre textos de setores de fontes diferentes (PT/EN/TradingView/Yahoo)
EQUIVALENCIAS_SETOR = [
    (r"\b(petroleo|petro|oil|gas|energy minerals|combustiv|biocombust|oil & gas)\b", "petroleo_gas", False),
    (r"\b(miner|siderurg|aco|iron|metals|mining|non-energy minerals|ferro)\b", "mineracao_siderurgia", False),
    (r"\b(papel|celulose|pulp|forest)\b", "papel_celulose", False),
    (r"\b(banco|bank|banking)\b", "bancos", False),
    (r"\b(segur|insur|previdenc)\b", "seguradoras", False),
    (r"\b(finance|financ|bolsa|corretora|asset)\b", "servicos_financeiros", False),
    (r"\b(eletric|utilities|utilidade|transmiss|geracao)\b", "energia_eletrica", False),
    (r"\b(saneamento|agua|water)\b", "saneamento", False),
    (r"\b(aviac|aerea|airline|transport|ferrovi|logistic|rodov)\b", "aviacao_transporte", False),
    (r"\b(industr|bens de capital|producer manufacturing|electronic technology|maquin|aeronaut)\b", "industria_bens_capital", False),
    (r"\b(varejo|retail|consumo ciclico|vestuario|e-commerce)\b", "varejo_consumo", False),
    (r"\b(aliment|bebida|food|beverage|consumer non-durables|frigorif)\b", "alimentos_bebidas", False),
    (r"\b(saude|health|farma|pharma|hospital|medic)\b", "saude_farma", False),
    (r"\b(tecnolog|tech|software|semicondut|technology services)\b", "tecnologia", False),
    (r"\b(telecom|comunicac|communications)\b", "telecom", False),
    (r"\b(construc|imobili|real estate|incorporad)\b", "construcao_imobiliario", False),
    (r"\b(agro|agric|fazenda|grao)\b", "agronegocio", False),
    (r"\b(fiagro|cri|cra|recebiv|papel|credito)\b", "fii_papel_credito", False),
    (r"\b(fii|tijolo|shopping|lajes|galp)\b", "fii_tijolo", False),
    (r"\b(etf|indice|s&p|exterior|dolar)\b", "etf_indice", False),
    (r"\b(tesouro|soberan|selic|ipca|prefix)\b", "renda_fixa_soberana", False),
    (r"\b(cdb|lci|lca|debent|renda fixa)\b", "renda_fixa_credito", False),
    (r"\b(cripto|crypto|bitcoin|blockchain)\b", "criptoativo", False),
    # Categorias amplas que exigem confirmacao adicional
    (r"\b(energia|energy)\b", "petroleo_gas", True),
]


def _sem_acento(txt: str) -> str:
    nfkd = unicodedata.normalize("NFKD", txt or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower().strip()


def normalizar_setor(texto_setor: str, classe: str = "acao_br") -> tuple[str, bool]:
    """Mapeia texto arbitrário de setor para um setor_id canônico + flag confirmacao_adicional."""
    norm = _sem_acento(texto_setor)
    if norm:
        for pat, sid, precisa_conf in EQUIVALENCIAS_SETOR:
            if re.search(pat, norm):
                return sid, precisa_conf

    # Fallback coerente pela classe do ativo (nunca depende de texto quebrado)
    if classe == "cripto":
        return "criptoativo", False
    if classe == "renda_fixa":
        return "renda_fixa_soberana", False
    if classe == "fii":
        return "fii_tijolo", True
    if classe == "exterior":
        return "etf_indice", True
    return "outros", True


def _extrair_raiz_ticker(ticker: str) -> str:
    tk = (ticker or "").strip().upper()
    tk = re.sub(r"\.SA$", "", tk)
    tk = re.sub(r"-(USD|BRL)$", "", tk)
    # B3: PETR3, PETR4, TAEE11, BBAS3F -> raiz de 4 letras
    m = re.fullmatch(rf"(?={TICKER_B3})([A-Z0-9]{{4}})(\d{{1,2}})F?", tk)
    if m:
        return m.group(1)
    return tk


def identificar_ativo(
    ticker: str,
    nome: str = "",
    classe: str = "acao_br",
    setor_informado: str = "",
    indexador: str = "",
    fonte_classificacao: str = "registro_canonico",
) -> dict:
    """Resolve identidade canônica estável para qualquer ativo.

    Garante que o mesmo ticker/emissor tenha o mesmo setor_id e emissor_id
    independentemente de como o usuário ou uma API externa escreveu o setor.
    """
    tk = (ticker or "").strip().upper()
    raiz = _extrair_raiz_ticker(tk)
    now = agora_iso()

    # 1) Renda fixa
    if classe == "renda_fixa":
        idx = (indexador or "PRE").upper()
        eh_tesouro = "TESOURO" in tk or "TESOURO" in (nome or "").upper()
        sid = "renda_fixa_soberana" if eh_tesouro else "renda_fixa_credito"
        emissor_id = "BR_TESOURO_NACIONAL" if eh_tesouro else f"BR_RF_{re.sub(r'[^A-Z0-9]+', '_', tk)}"
        setor_nome, subsetor, cat_op = SETORES_CANONICOS[sid]
        return {
            "ativo_id": f"RF:{tk}",
            "ticker": tk,
            "emissor_id": emissor_id,
            "companhia": nome or tk,
            "cnpj": "00.394.460/0001-41" if eh_tesouro else "",
            "codigo_cvm": "",
            "bolsa": "TESOURO" if eh_tesouro else "CETIP/B3",
            "pais": "BR",
            "moeda": "BRL",
            "classe": "renda_fixa",
            "setor_id": sid,
            "setor_nome": setor_nome,
            "subsetor": subsetor,
            "segmento": f"Renda Fixa ({idx})",
            "categoria_operacional": cat_op,
            "eh_financeiro": 0,
            "confirmacao_adicional": 0,
            "fonte_classificacao": "regra_renda_fixa",
            "data_classificacao": now,
        }

    # 2) Registro curado por raiz (PETR3 e PETR4 -> mesmo BR_PETROBRAS e petroleo_gas!)
    # Verifica primeiro ticker exato (ex: AAPL, BTC), depois raiz B3 (ex: PETR, VALE)
    reg = EMISSORES_CONHECIDOS.get(tk) or EMISSORES_CONHECIDOS.get(raiz)
    if reg:
        sid = reg["setor_id"]
        setor_nome, subsetor, _ = SETORES_CANONICOS[sid]
        eh_b3 = bool(re.fullmatch(rf"{TICKER_B3}F?", tk))
        bolsa = "B3" if eh_b3 else reg["bolsa"]
        moeda = "BRL" if eh_b3 else reg["moeda"]
        return {
            "ativo_id": f"{bolsa}:{tk}",
            "ticker": tk,
            "emissor_id": reg["emissor_id"],
            "companhia": reg["companhia"],
            "cnpj": reg["cnpj"],
            "codigo_cvm": reg["codigo_cvm"],
            "bolsa": bolsa,
            "pais": reg["pais"],
            "moeda": moeda,
            "classe": classe,
            "setor_id": sid,
            "setor_nome": setor_nome,
            "subsetor": subsetor,
            "segmento": reg["segmento"],
            "categoria_operacional": reg["categoria_operacional"],
            "eh_financeiro": 1 if sid in SETORES_FINANCEIROS else 0,
            "confirmacao_adicional": 0,
            "fonte_classificacao": "registro_canonico_cvm_b3",
            "data_classificacao": now,
        }

    # 3) Ativo fora do registro curado: agrupa por raiz B3 e normaliza setor por equivalencia
    eh_b3 = classe in ("acao_br", "fii") or bool(re.fullmatch(rf"{TICKER_B3}F?", tk))
    if classe == "cripto":
        bolsa, pais, moeda = "GLOBAL", "GLOBAL", "USD"
        emissor_id = f"CRYPTO_{raiz}"
    elif eh_b3:
        bolsa, pais, moeda = "B3", "BR", "BRL"
        emissor_id = f"BR_{raiz}"
    else:
        bolsa, pais, moeda = "US", "US", "USD"
        emissor_id = f"US_{raiz}"

    sid, precisa_conf = normalizar_setor(setor_informado, classe=classe)
    setor_nome, subsetor, cat_op = SETORES_CANONICOS[sid]
    return {
        "ativo_id": f"{bolsa}:{tk}",
        "ticker": tk,
        "emissor_id": emissor_id,
        "companhia": nome or tk,
        "cnpj": "",
        "codigo_cvm": "",
        "bolsa": bolsa,
        "pais": pais,
        "moeda": moeda,
        "classe": classe,
        "setor_id": sid,
        "setor_nome": setor_nome,
        "subsetor": subsetor,
        "segmento": setor_informado or setor_nome,
        "categoria_operacional": cat_op,
        "eh_financeiro": 1 if (sid in SETORES_FINANCEIROS or classe == "fii") else 0,
        "confirmacao_adicional": 1 if precisa_conf else 0,
        "fonte_classificacao": fonte_classificacao,
        "data_classificacao": now,
    }


_CATALOGO_GRAVADO: dict = {}   # (banco, ticker) → assinatura já gravada: não regrava o mesmo a cada consolidação


def registrar_ativo_catalogo(ident: dict, db_path: str | None = None) -> None:
    chave = (db_path or os.environ.get("CARTEIRADA_DB_PATH") or "", str(ident.get("ticker") or ""))
    assinatura = repr(sorted((k, str(v)) for k, v in ident.items()))
    if _CATALOGO_GRAVADO.get(chave) == assinatura:
        return
    _CATALOGO_GRAVADO[chave] = assinatura
    with conectar(db_path) as conn:
        conn.execute(
            """
            INSERT INTO ativos_catalogo (
                ativo_id, ticker, emissor_id, companhia, cnpj, codigo_cvm, bolsa, pais, moeda,
                classe, setor_id, setor_nome, subsetor, segmento, categoria_operacional,
                eh_financeiro, confirmacao_adicional, fonte_classificacao, data_classificacao
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ativo_id) DO UPDATE SET
                emissor_id = excluded.emissor_id,
                companhia = excluded.companhia,
                cnpj = CASE WHEN excluded.cnpj != '' THEN excluded.cnpj ELSE ativos_catalogo.cnpj END,
                codigo_cvm = CASE WHEN excluded.codigo_cvm != '' THEN excluded.codigo_cvm ELSE ativos_catalogo.codigo_cvm END,
                setor_id = excluded.setor_id,
                setor_nome = excluded.setor_nome,
                subsetor = excluded.subsetor,
                segmento = excluded.segmento,
                categoria_operacional = excluded.categoria_operacional,
                eh_financeiro = excluded.eh_financeiro,
                confirmacao_adicional = excluded.confirmacao_adicional,
                fonte_classificacao = excluded.fonte_classificacao,
                data_classificacao = excluded.data_classificacao
            """,
            (
                ident["ativo_id"],
                ident["ticker"],
                ident["emissor_id"],
                ident["companhia"],
                ident["cnpj"],
                ident["codigo_cvm"],
                ident["bolsa"],
                ident["pais"],
                ident["moeda"],
                ident["classe"],
                ident["setor_id"],
                ident["setor_nome"],
                ident["subsetor"],
                ident["segmento"],
                ident["categoria_operacional"],
                ident["eh_financeiro"],
                ident["confirmacao_adicional"],
                ident["fonte_classificacao"],
                ident["data_classificacao"],
            ),
        )


def enriquecer_ativo(ativo: dict, db_path: str | None = None) -> dict:
    """Enriquece um dicionário de ativo com sua identidade canônica e persiste no catálogo."""
    ident = identificar_ativo(
        ticker=ativo.get("ticker", ""),
        nome=ativo.get("nome", ""),
        classe=ativo.get("classe", "acao_br"),
        setor_informado=ativo.get("setor", ""),
        indexador=ativo.get("indexador", ""),
    )
    try:
        registrar_ativo_catalogo(ident, db_path=db_path)
    except Exception:
        pass
    out = dict(ativo)
    out["ativo_id"] = ident["ativo_id"]
    out["emissor_id"] = ident["emissor_id"]
    out["companhia"] = ident["companhia"]
    out["cnpj"] = ident["cnpj"]
    out["codigo_cvm"] = ident["codigo_cvm"]
    out["bolsa"] = ident["bolsa"]
    out["pais"] = ident["pais"]
    out["moeda_canonica"] = ident["moeda"]
    out["setor_id"] = ident["setor_id"]
    out["setor_nome"] = ident["setor_nome"]
    out["subsetor"] = ident["subsetor"]
    out["segmento"] = ident["segmento"]
    out["categoria_operacional"] = ident["categoria_operacional"]
    out["eh_financeiro"] = bool(ident["eh_financeiro"])
    out["confirmacao_adicional"] = bool(ident["confirmacao_adicional"])
    out["fonte_classificacao"] = ident["fonte_classificacao"]
    return out
