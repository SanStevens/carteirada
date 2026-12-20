"""Regras do imposto de renda de quem investe na B3, num lugar só.

Cada tipo de papel diz como a lei o trata: em que cesta o lucro da venda cai (e a alíquota), se entra na isenção de
R$ 20 mil por mês, como o provento dele é declarado e em que ficha de Bens e Direitos ele vai. Imposto, Proventos,
card da carteira e robô perguntam aqui, em vez de cada um guardar a sua cópia da regra.

Fontes de cada regra (o informe de rendimentos da corretora e das empresas é o documento oficial; em diferença, vale ele):
- Ações à vista: 15%, isentas quando as vendas de ações no mês somam até R$ 20 mil (Lei 11.033/2004, art. 3º, I).
  ETF, BDR, bônus e direitos de subscrição não são ações: 15% sem a isenção (Solução de Consulta Cosit 145/2021).
- FII e Fiagro: 20% na venda, sem isenção; rendimento isento para pessoa física nas condições da lei (Lei 11.033/2004,
  art. 3º, III, com a redação da Lei 14.754/2023). FI-Infra: ganho e rendimento isentos (Lei 12.431/2011).
- Day trade: 20%, 1% retido no dia; é compra e venda do mesmo papel, no mesmo dia, NA MESMA CORRETORA
  (Lei 9.959/2000, art. 8º). Comprar numa corretora e vender noutra no mesmo dia é operação comum.
- Direito de subscrição recebido da empresa tem custo zero: a venda é lucro inteiro, a 15%, sem a isenção.
- Amortização de FII/Fiagro devolve capital: diminui o custo das cotas (não é rendimento).
- Bonificação: as ações novas entram pelo custo por ação que a empresa informa no aviso aos acionistas; sem esse
  valor, custo zero e o preço médio fica baixo demais (imposto a mais na venda).
- Dividendo de empresa brasileira: isento, salvo acima de R$ 50 mil no mês da mesma empresa de 2026 em diante, com
  10% retidos (Lei 15.270/2025). JCP: 15% retidos até 2025 e 17,5% a partir de 2026 (LC 224/2025).
  Dividendo de BDR é rendimento do exterior: tributável, não vai em isentos.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Regra:
    tipo: str
    categoria: str              # cesta do lucro na venda: comum (15%) | fii (20%) | isento
    isencao_20k: bool           # entra na soma das vendas de ações até R$ 20 mil no mês
    provento: str               # isento | rendimento_isento | tributavel | confira
    bens: tuple | None          # (grupo, código, nome) em Bens e Direitos; None = confira no programa da Receita
    custo_zero_sem_compra: bool = False   # direito recebido da empresa: a venda sem compra no livro tem custo zero
    nota: str = ""


_ACAO = ("03", "01", "Ações (inclusive as listadas em bolsa)")

REGRAS: dict[str, Regra] = {
    "acao": Regra("acao", "comum", True, "isento", _ACAO),
    # unit é certificado de ações; a Receita não publicou decisão sobre a isenção dos R$ 20 mil para ela. Fica fora da
    # isenção (cobra o imposto), que é o lado que não deixa a pessoa devendo.
    "unit": Regra("unit", "comum", False, "isento", _ACAO,
                  nota="Unit: sem decisão da Receita sobre a isenção de R$ 20 mil; o app calcula sem a isenção."),
    "fii": Regra("fii", "fii", False, "rendimento_isento", ("07", "03", "Fundos de Investimento Imobiliário (FII)")),
    "fiagro": Regra("fiagro", "fii", False, "rendimento_isento", ("07", "02", "Fiagro")),
    "fi_infra": Regra("fi_infra", "isento", False, "rendimento_isento", None),
    "etf": Regra("etf", "comum", False, "confira", None,
                 nota="ETF: o código em Bens e Direitos depende do tipo de fundo; confira no informe da administradora."),
    "bdr": Regra("bdr", "comum", False, "tributavel", ("04", "04", "Ativos negociados em bolsa no Brasil (BDR, opções e outros)"),
                 nota="Dividendo de BDR é rendimento do exterior e é tributável: não entra nos isentos."),
    "direito": Regra("direito", "comum", False, "confira", None, custo_zero_sem_compra=True,
                     nota="Direito de subscrição recebido da empresa tem custo zero: a venda é lucro inteiro, a 15%, sem a isenção."),
    "opcao": Regra("opcao", "comum", False, "confira", ("04", "04", "Ativos negociados em bolsa no Brasil (BDR, opções e outros)")),
    "outro": Regra("outro", "comum", False, "confira", None),
}


def regra(tipo: str) -> Regra:
    return REGRAS.get(tipo, REGRAS["outro"])


def eh_direito_de_subscricao(ticker: str) -> bool:
    """Código terminado em 1 (direito de ação ON) ou 2 (de ação PN): PETR1, MGLU1, ITSA2."""
    tk = (ticker or "").strip().upper()
    return len(tk) == 5 and tk[:4].isalpha() and tk[4] in "12"


def mesma_corretora_para_day_trade(a: str | None, b: str | None) -> bool:
    """Day trade só se casa dentro da mesma corretora. Linha sem corretora (digitada, CSV) casa com as outras sem
    corretora: é o que a pessoa lançou como uma operação só."""
    return (a or "") == (b or "")
