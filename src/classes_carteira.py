"""Classes da carteira: uma regra só, usada pelo importador do extrato, pelo lançamento manual, pela carteira ideal
e pelos alertas de risco.

O investidor olha um ETF de dois jeitos, e o app respeita os dois:
- na carteira ideal o ETF é uma classe própria ("ETFs"): quem compra BOVA11, IVVB11 e B5P211 quer ver e meter meta
  nos "meus ETFs" num lugar só;
- no risco o que conta é o que o fundo carrega: BOVA11 é bolsa Brasil, IVVB11 é dólar/exterior, B5P211 é renda fixa,
  HASH11 é cripto. Alertas de exposição, simulação de crise e estratégias por balde usam `classe_de_risco`.
"""
from __future__ import annotations

import re

ORDEM = ["acao_br", "fii", "etf", "exterior", "cripto", "renda_fixa"]
ROTULO = {"acao_br": "Ações", "fii": "FIIs e Fiagros", "etf": "ETFs", "exterior": "Exterior (BDR e ações lá de fora)",
          "cripto": "Cripto", "renda_fixa": "Renda fixa"}
# o catálogo da B3 tem classes mais finas que a carteira: Fiagro e FI-Infra ficam com os FIIs, BDR fica no exterior
_DO_CATALOGO = {"fiagro": "fii", "fi_infra": "fii", "bdr": "exterior"}


def classe_da_carteira(classe_catalogo: str | None) -> str:
    """Classe que o papel ganha na carteira a partir da classe do catálogo (ou da identificação). Desconhecida vira Ação."""
    c = _DO_CATALOGO.get((classe_catalogo or "").strip().lower(), (classe_catalogo or "").strip().lower())
    return c if c in ROTULO else "acao_br"


# ETF lá de fora pelo nome do fundo (o catálogo da B3 escreve "Investimento no Exterior" nos que compram cotas fora)
_ETF_CRIPTO = re.compile(r"BITCOIN|CRIPTO|CRYPTO|ETHER|SOLANA|\bBTC\b|\bETH\b", re.I)
_ETF_EXTERIOR = re.compile(r"EXTERIOR|S&P|SP ?500|NASDAQ|MSCI|WORLD|GLOBAL|\bACWI\b|\bUSA\b|\bEUA\b|EUROP|CHINA|ASIA|"
                           r"EMERG|\bOURO\b|\bGOLD\b|D[OÓ]LAR|TREASUR", re.I)
# quando o nome não vem (banco sem catálogo), os ETFs mais negociados de exposição lá fora pelo código
_ETF_EXTERIOR_TK = {"IVVB11", "SPXI11", "SPXR11", "NASD11", "WRLD11", "ACWI11", "EURP11", "XINA11", "ASIA11", "GOLD11",
                    "USAL11", "BBSD11", "TECK11", "QQQQ11", "NSDV11", "SPYI11", "SMAC11", "BIVB11", "BNDX11", "EMEG11"}
_ETF_CRIPTO_TK = {"HASH11", "QBTC11", "BITH11", "ETHE11", "QETH11", "BITI11", "CRPT11", "NFTS11", "DEFI11", "WEB311",
                  "SOLH11", "QSOL11", "XRPH11", "BTEK11"}


def exposicao_do_etf(ticker: str, nome: str = "") -> str:
    """O que o ETF carrega: renda_fixa, cripto, exterior ou acao_br (bolsa Brasil)."""
    tk, n = (ticker or "").strip().upper(), (nome or "")
    from regras_ir import etf_de_renda_fixa
    if etf_de_renda_fixa(n):
        return "renda_fixa"
    if tk in _ETF_CRIPTO_TK or _ETF_CRIPTO.search(n):
        return "cripto"
    if tk in _ETF_EXTERIOR_TK or _ETF_EXTERIOR.search(n):
        return "exterior"
    return "acao_br"


def classe_de_risco(item: dict) -> str:
    """Classe pelo risco que o papel carrega. Só o ETF muda: vira a classe do que ele tem dentro."""
    c = (item.get("classe") or "").strip().lower()
    if c != "etf":
        return c
    return exposicao_do_etf(item.get("ticker") or "", item.get("nome") or item.get("companhia") or "")


def reclassificar_etfs(db_path: str | None = None) -> int:
    """Uma vez por banco: ETF que entrou como Ação (o importador antigo jogava ETF em Ações) ou como "Exterior / ETFs"
    (rótulo antigo do cadastro) passa para a classe ETFs. Espera o catálogo da B3 existir para saber quem é ETF;
    depois de feita, nunca mais mexe na classe que a pessoa escolheu."""
    from db import conectar
    with conectar(db_path) as c:
        if c.execute("SELECT 1 FROM config WHERE chave = 'etf_classe_propria'").fetchone():
            return 0
        if not c.execute("SELECT 1 FROM mercado_ativos WHERE classe = 'etf' LIMIT 1").fetchone():
            return 0   # catálogo ainda vazio (instalação nova): tenta de novo depois que ele chegar
        eh_etf = "UPPER(ticker) IN (SELECT UPPER(ticker) FROM mercado_ativos WHERE classe = 'etf')"
        do_exterior = c.execute(f"UPDATE ativos SET classe = 'etf' WHERE classe = 'exterior' AND {eh_etf}").rowcount
        movidos = do_exterior + c.execute(f"UPDATE ativos SET classe = 'etf' WHERE classe = 'acao_br' AND {eh_etf}").rowcount
        tem_meta_exterior = c.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alocacao_ideal'").fetchone() \
            and c.execute("SELECT 1 FROM alocacao_ideal WHERE ticker = 'CLASSE:exterior' LIMIT 1").fetchone()
        c.execute("INSERT OR REPLACE INTO config (chave, valor) VALUES ('etf_classe_propria', ?)", (str(movidos),))
        if do_exterior and tem_meta_exterior:
            # a meta de "Exterior / ETFs" foi definida quando os ETFs moravam ali: a tela pede para conferir
            c.execute("INSERT OR REPLACE INTO config (chave, valor) VALUES ('aviso_meta_exterior', '1')")
    return movidos
