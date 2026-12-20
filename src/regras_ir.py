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
  10% retidos (Lei 15.270/2025). Transição: lucro até 2025 com distribuição aprovada até 31/12/2025 fica sem os 10%. JCP: 15% retidos até 2025 e 17,5% a partir de 2026 (LC 224/2025).
  Dividendo de BDR é rendimento do exterior: tributável, não vai em isentos.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


# Código de negociação da B3: raiz de 4 caracteres e 1 ou 2 dígitos. A raiz costuma ser só letras (PETR4, TAEE11), mas
# pode ter número (B3SA3, B5P211, M1TA34, 5GTK11): pelo menos uma letra. Fracionário (F) e classe (EQMA3B) vêm depois.
TICKER_B3 = r"(?=[A-Z0-9]{0,3}[A-Z])[A-Z0-9]{4}\d{1,2}"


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
    # ETF de renda fixa (Lei 13.043/2014): o IR da venda e da distribuição é retido na fonte pela administradora (15% a
    # 25%, pelo prazo médio da carteira). Não tem DARF: o resultado vai na ficha de tributação exclusiva.
    "etf_rf": Regra("etf_rf", "retido_fonte", False, "exclusiva_fonte", ("07", "08", "Fundos de índice de renda fixa (ETF)"),
                    nota="ETF de renda fixa: o IR é retido na fonte pela administradora; não gera DARF."),
    "bdr": Regra("bdr", "comum", False, "tributavel", ("04", "04", "Ativos negociados em bolsa no Brasil (BDR, opções e outros)"),
                 nota="Dividendo de BDR é rendimento do exterior e é tributável: não entra nos isentos."),
    "direito": Regra("direito", "comum", False, "confira", None, custo_zero_sem_compra=True,
                     nota="Direito de subscrição recebido da empresa tem custo zero: a venda é lucro inteiro, a 15%, sem a isenção."),
    "opcao": Regra("opcao", "comum", False, "confira", ("04", "04", "Ativos negociados em bolsa no Brasil (BDR, opções e outros)")),
    "outro": Regra("outro", "comum", False, "confira", None),
}


def regra(tipo: str) -> Regra:
    return REGRAS.get(tipo, REGRAS["outro"])


_RF = re.compile(r"RENDA FIXA|TESOURO|IMA-?B|IMA B|IRF-?M|IDKA|DEBENTURE|LETRAS? FINANCEIRAS?|\bDI\b|\bCDI\b|SELIC|PREFIXADO|\bIPCA\b|"
                 r"FUTURO DE TAXAS", re.I)
_RV = re.compile(r"EQUITY|IDIV|IBOV|IBRX|S&P 500|NASDAQ|A[CÇ][OÕ]ES|SMALL|DIVIDEND|BITCOIN|CRIPTO|\bOURO\b|\bGOLD\b|\b\d{2}/\d{2}\b", re.I)


def etf_de_renda_fixa(nome: str) -> bool | None:
    """Pelo nome do fundo: True = renda fixa (Tesouro, IMA-B, IRF-M, DI, debêntures, letras financeiras); False = renda
    variável; None = mistura ações e renda fixa (FDIV11 "IDIV & Tesouro 20/80"), cuja tributação depende da composição."""
    n = (nome or "").upper()
    rf, rv = bool(_RF.search(n)), bool(_RV.search(n))
    if rf and rv:
        return None
    return rf


def bens_renda_fixa(nome: str) -> tuple[str, str, str]:
    """Grupo e código de Bens e Direitos da renda fixa, pelo nome do título (guias de IRPF 2026 dos bancos):
    04-01 poupança; 04-03 títulos isentos (LCI, LCA, CRI, CRA, LIG, debênture incentivada); 04-99 COE e outros;
    04-02 títulos sujeitos à tributação (Tesouro Direto, CDB, RDB, LC, debênture comum)."""
    n = f" {(nome or '').upper()} "
    if "POUPAN" in n:
        return ("04", "01", "Depósito em conta poupança")
    if re.search(r"\b(LCI|LCA|CRI|CRA|LIG|LCD)\b|INCENTIVAD|INFRAESTRUTURA|\bINFRA\b", n):
        return ("04", "03", "Títulos isentos de tributação (LCI, LCA, CRI, CRA, LIG, debêntures de infraestrutura)")
    if re.search(r"\bCOE\b", n):
        return ("04", "99", "Outras aplicações e investimentos (COE)")
    return ("04", "02", "Títulos públicos e privados sujeitos à tributação (Tesouro Direto, CDB, RDB, LC e outros)")


def eh_direito_de_subscricao(ticker: str) -> bool:
    """Direito de subscrição: final 1 (de ação ON) ou 2 (de ação PN), como PETR1, MGLU1, ITSA2; final 12 nos fundos
    (FII, Fiagro), como XPML12."""
    tk = (ticker or "").strip().upper()
    return tk[:4].isalpha() and ((len(tk) == 5 and tk[4] in "12") or (len(tk) == 6 and tk[4:] == "12"))


def base_do_recibo(ticker: str) -> str | None:
    """Recibo de subscrição vira o papel quando a oferta encerra: ação final 9 → 3 e 10 → 4 (ITSA9 → ITSA3); fundo final
    13, 14 ou 15 → 11 (XPML13 → XPML11). Quem subscreveu comprou o papel pelo preço da subscrição."""
    tk = (ticker or "").strip().upper()
    if not tk[:4].isalpha():
        return None
    fim = tk[4:]
    return tk[:4] + {"9": "3", "10": "4", "13": "11", "14": "11", "15": "11"}[fim] if fim in ("9", "10", "13", "14", "15") else None


# palavras que não identificam a corretora: a B3 escreve "XP INVESTIMENTOS CCTVM S/A", a pessoa digita "XP"
_GENERICAS = {"CORRETORA", "CORRETORAS", "CCTVM", "CTVM", "DTVM", "DE", "DO", "DA", "DOS", "E", "S", "A", "SA", "S/A", "LTDA",
              "VALORES", "TITULOS", "MOBILIARIOS", "CAMBIO", "INVESTIMENTOS", "INVESTIMENTO", "DISTRIBUIDORA", "GRUPO",
              "BANCO", "MULTIPLO", "INSTITUICAO", "FINANCEIRA", "CORRETAGEM", "MERCADORIAS", "FUTUROS"}


def nome_corretora(v) -> str:
    """Nome da corretora como fica guardado: maiúsculo e sem espaço sobrando (a B3 já escreve assim)."""
    return " ".join(str(v or "").upper().split())


def chave_corretora(v) -> frozenset:
    """O que identifica a corretora no nome: sem acento, pontuação e palavras genéricas. Vazio = não informada."""
    import re
    import unicodedata
    t = unicodedata.normalize("NFKD", nome_corretora(v)).encode("ascii", "ignore").decode()
    return frozenset(w for w in re.split(r"[^A-Z0-9]+", t) if w and w not in _GENERICAS)


def agrupar_corretoras(nomes) -> tuple[dict[str, str], bool]:
    """Junta os nomes que são a mesma corretora (um contém o outro depois de limpar: "XP" e "XP INVESTIMENTOS
    CCTVM S/A"). Linha sem corretora (digitada antes de o app pedir, CSV sem a coluna) vai para a única corretora do
    dia; se houver mais de uma, fica à parte e a segunda resposta (ambíguo) é True para o app pedir a corretora.
    Devolve {nome: grupo}."""
    grupos: list[set] = []
    mapa: dict[str, str] = {}
    sem: list[str] = []
    for n in dict.fromkeys(nomes):
        k = chave_corretora(n)
        if not k:
            sem.append(n)
            continue
        for i, g in enumerate(grupos):
            if k <= g or g <= k:
                g |= k
                mapa[n] = f"g{i}"
                break
        else:
            grupos.append(set(k))
            mapa[n] = f"g{len(grupos) - 1}"
    ambiguo = bool(sem) and len(grupos) > 1
    for n in sem:
        mapa[n] = "g0" if len(grupos) == 1 else "?"
    return mapa, ambiguo
