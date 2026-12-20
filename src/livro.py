"""O que cada linha do livro faz com a quantidade de um papel: uma regra só para todas as telas (carteira, proventos,
imposto, histórico, importação). Tipo novo de movimento entra aqui e vale no app inteiro.

- compra, bonificação, subscrição, aporte e a entrada de uma incorporação/troca de código somam;
- venda, resgate e a saída de uma incorporação/troca de código subtraem;
- desdobramento multiplica e grupamento divide pelo fator guardado na quantidade;
- amortização (capital devolvido por fundo) não mexe na quantidade, só no custo (o imposto cuida disso).
"""
from __future__ import annotations

ENTRA = ("compra", "bonificacao", "aporte", "subscricao", "incorporacao_entrada")
SAI = ("venda", "resgate", "incorporacao_saida")
MULTIPLICA = ("desdobramento",)
DIVIDE = ("grupamento",)
# eventos do dia que valem antes das compras e vendas desse dia
EVENTOS_DE_QUANTIDADE = ("desdobramento", "grupamento", "bonificacao", "amortizacao", "incorporacao_saida", "incorporacao_entrada")


def aplicar(q: float, tipo: str, x: float, piso_zero: bool = False) -> float:
    """Quantidade depois da linha. `piso_zero` impede ficar negativo (telas que não sabem o que fazer com venda a
    descoberto)."""
    t = (tipo or "").lower()
    x = float(x or 0)
    if t in ENTRA:
        return q + x
    if t in SAI:
        return max(0.0, q - x) if piso_zero else q - x
    if t in MULTIPLICA and x > 0:
        return q * x
    if t in DIVIDE and x > 0:
        return q / x
    return q


def tem_incorporacao(movs) -> bool:
    return any((m.get("tipo") or "") in ("incorporacao_saida", "incorporacao_entrada") for m in movs)
