"""Ecossistema Completo de Dividendos e Proventos — Carteirada V3.0 (Etapas 03–08).

Inclui:
1. Coleta, normalização, retificação, cancelamento e deduplicação de proventos (9 tipos).
2. Cálculo de quantidade elegível por movimentações na data-com (sem aplicar posição atual ao passado).
3. Central de Dividendos (18 indicadores, séries mensais/trimestrais/anuais, recorrente vs extraordinário).
4. Calendário interativo (diária/semanal/mensal/anual/lista + filtros).
5. Radar de Oportunidades de Dividendos (rankings, 16 filtros combináveis, Bazin configurável).
6. Detector de Dividend Trap (14 critérios adaptados para ações, bancos e FIIs/Fiagros).
7. Simulador de Reinvestimento (0-100%, aportes, inflação, custos, tributação, hipotético vs histórico).
"""
import csv
import io
import json
import math
import os
import sqlite3
from datetime import date, datetime, timedelta
from db import conectar, agora_iso, hoje_iso
from identidade import identificar_ativo
from lobos import consolidar_carteira
from demonstracoes import carregar_demonstracao
from lobos_v2 import avaliar_graham, avaliar_piotroski

TIPOS_RENDA_ORDINARIA = {"dividendo", "jcp", "rendimento_fii", "rendimento_fiagro", "dividendo_internacional"}
TIPOS_NAO_ORDINARIA = {"amortizacao", "distribuicao_extraordinaria", "restituicao_capital", "bonificacao"}
TODOS_TIPOS_PROVENTO = TIPOS_RENDA_ORDINARIA | TIPOS_NAO_ORDINARIA

ESTADOS_PROVENTO = {
    "DIREITO_CONFIRMADO",
    "DIREITO_ESTIMADO",
    "PAGAMENTO_ANUNCIADO",
    "PAGAMENTO_CONFIRMADO",
    "HISTORICO_INSUFICIENTE",
    "EVENTO_CANCELADO",
    "EVENTO_RETIFICADO",
}

# Universo B3 desacoplado da carteira pessoal (P0.5): Ações, FIIs, Fiagros e outros compatíveis
UNIVERSO_B3_DIVIDENDOS: list[dict] = [
    # Ações B3 (perenes, energia, bancos, saneamento, seguradoras, telecom, commodities, indústria)
    {"ticker": "BBAS3", "nome": "Banco do Brasil", "classe": "acao_br", "setor_nome": "Bancos"},
    {"ticker": "ITUB4", "nome": "Itaú Unibanco", "classe": "acao_br", "setor_nome": "Bancos"},
    {"ticker": "BBDC4", "nome": "Bradesco", "classe": "acao_br", "setor_nome": "Bancos"},
    {"ticker": "SANB11", "nome": "Santander Brasil", "classe": "acao_br", "setor_nome": "Bancos"},
    {"ticker": "ITSA4", "nome": "Itaúsa", "classe": "acao_br", "setor_nome": "Bancos"},
    {"ticker": "ABCB4", "nome": "Banco ABC Brasil", "classe": "acao_br", "setor_nome": "Bancos"},
    {"ticker": "BRSR6", "nome": "Banrisul", "classe": "acao_br", "setor_nome": "Bancos"},
    {"ticker": "TAEE11", "nome": "Taesa", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "TRPL4", "nome": "ISA Energia (CTEEP)", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "EGIE3", "nome": "Engie Brasil", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "CPFE3", "nome": "CPFL Energia", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "CMIG4", "nome": "Cemig", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "CPLE6", "nome": "Copel", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "EQTL3", "nome": "Equatorial", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "ALUP11", "nome": "Alupar", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "AURE3", "nome": "Auren Energia", "classe": "acao_br", "setor_nome": "Energia Elétrica"},
    {"ticker": "SAPR11", "nome": "Sanepar", "classe": "acao_br", "setor_nome": "Saneamento"},
    {"ticker": "CSMG3", "nome": "Copasa", "classe": "acao_br", "setor_nome": "Saneamento"},
    {"ticker": "SBSP3", "nome": "Sabesp", "classe": "acao_br", "setor_nome": "Saneamento"},
    {"ticker": "BBSE3", "nome": "BB Seguridade", "classe": "acao_br", "setor_nome": "Seguradoras"},
    {"ticker": "CXSE3", "nome": "Caixa Seguridade", "classe": "acao_br", "setor_nome": "Seguradoras"},
    {"ticker": "PSSA3", "nome": "Porto Seguro", "classe": "acao_br", "setor_nome": "Seguradoras"},
    {"ticker": "VIVT3", "nome": "Telefônica Brasil (Vivo)", "classe": "acao_br", "setor_nome": "Telecomunicações"},
    {"ticker": "TIMS3", "nome": "TIM Brasil", "classe": "acao_br", "setor_nome": "Telecomunicações"},
    {"ticker": "PETR4", "nome": "Petrobras PN", "classe": "acao_br", "setor_nome": "Petróleo e Gás"},
    {"ticker": "PETR3", "nome": "Petrobras ON", "classe": "acao_br", "setor_nome": "Petróleo e Gás"},
    {"ticker": "VALE3", "nome": "Vale", "classe": "acao_br", "setor_nome": "Mineração"},
    {"ticker": "GGBR4", "nome": "Gerdau", "classe": "acao_br", "setor_nome": "Siderurgia"},
    {"ticker": "GOAU4", "nome": "Metalúrgica Gerdau", "classe": "acao_br", "setor_nome": "Siderurgia"},
    {"ticker": "CMIN3", "nome": "CSN Mineração", "classe": "acao_br", "setor_nome": "Mineração"},
    {"ticker": "KLBN11", "nome": "Klabin", "classe": "acao_br", "setor_nome": "Papel e Celulose"},
    {"ticker": "WEGE3", "nome": "WEG", "classe": "acao_br", "setor_nome": "Indústria"},
    {"ticker": "B3SA3", "nome": "B3", "classe": "acao_br", "setor_nome": "Serviços Financeiros"},
    {"ticker": "ABEV3", "nome": "Ambev", "classe": "acao_br", "setor_nome": "Consumo"},
    {"ticker": "UNIP6", "nome": "Unipar", "classe": "acao_br", "setor_nome": "Químicos"},
    {"ticker": "LEVE3", "nome": "Mahle Metal Leve", "classe": "acao_br", "setor_nome": "Indústria"},
    {"ticker": "AGRO3", "nome": "BrasilAgro", "classe": "acao_br", "setor_nome": "Agronegócio"},
    {"ticker": "SLCE3", "nome": "SLC Agrícola", "classe": "acao_br", "setor_nome": "Agronegócio"},
    {"ticker": "CURY3", "nome": "Cury Construtora", "classe": "acao_br", "setor_nome": "Construção"},
    {"ticker": "DIRR3", "nome": "Direcional", "classe": "acao_br", "setor_nome": "Construção"},
    # FIIs B3 (papel, logística, shoppings, lajes, híbridos)
    {"ticker": "MXRF11", "nome": "Maxi Renda FII", "classe": "fii", "setor_nome": "FII Papel"},
    {"ticker": "KNCR11", "nome": "Kinea Rendimentos FII", "classe": "fii", "setor_nome": "FII Papel"},
    {"ticker": "KNIP11", "nome": "Kinea Índice de Preços FII", "classe": "fii", "setor_nome": "FII Papel"},
    {"ticker": "CPTS11", "nome": "Capitânia Securities FII", "classe": "fii", "setor_nome": "FII Papel"},
    {"ticker": "IRDM11", "nome": "Iridium Recebíveis FII", "classe": "fii", "setor_nome": "FII Papel"},
    {"ticker": "RECR11", "nome": "REC Recebíveis FII", "classe": "fii", "setor_nome": "FII Papel"},
    {"ticker": "HGLG11", "nome": "CSHG Logística FII", "classe": "fii", "setor_nome": "FII Logística"},
    {"ticker": "XPLG11", "nome": "XP Log FII", "classe": "fii", "setor_nome": "FII Logística"},
    {"ticker": "BTLG11", "nome": "BTG Pactual Logística FII", "classe": "fii", "setor_nome": "FII Logística"},
    {"ticker": "BRCO11", "nome": "Bresco Logística FII", "classe": "fii", "setor_nome": "FII Logística"},
    {"ticker": "XPML11", "nome": "XP Malls FII", "classe": "fii", "setor_nome": "FII Shopping"},
    {"ticker": "VISC11", "nome": "Vinci Shopping Centers FII", "classe": "fii", "setor_nome": "FII Shopping"},
    {"ticker": "HGBS11", "nome": "Hedge Brasil Shopping FII", "classe": "fii", "setor_nome": "FII Shopping"},
    {"ticker": "HGRU11", "nome": "CSHG Renda Urbana FII", "classe": "fii", "setor_nome": "FII Renda Urbana"},
    {"ticker": "TRXF11", "nome": "TRX Real Estate FII", "classe": "fii", "setor_nome": "FII Renda Urbana"},
    {"ticker": "KNRI11", "nome": "Kinea Renda Imobiliária FII", "classe": "fii", "setor_nome": "FII Híbrido"},
    {"ticker": "BCFF11", "nome": "BTG Pactual FoF FII", "classe": "fii", "setor_nome": "FII FoF"},
    {"ticker": "GGRC11", "nome": "GGR Covepi Renda FII", "classe": "fii", "setor_nome": "FII Logística"},
    # Fiagros B3
    {"ticker": "KNCA11", "nome": "Kinea Crédito Agro Fiagro", "classe": "fiagro", "setor_nome": "Fiagro"},
    {"ticker": "VGIA11", "nome": "Valora CRA Fiagro", "classe": "fiagro", "setor_nome": "Fiagro"},
    {"ticker": "RZAG11", "nome": "Riza Terrax Fiagro", "classe": "fiagro", "setor_nome": "Fiagro"},
    {"ticker": "SNAG11", "nome": "Suno Agro Fiagro", "classe": "fiagro", "setor_nome": "Fiagro"},
    {"ticker": "XPCA11", "nome": "XP Crédito Agrícola Fiagro", "classe": "fiagro", "setor_nome": "Fiagro"},
    {"ticker": "RURA11", "nome": "Itaú Asset Rural Fiagro", "classe": "fiagro", "setor_nome": "Fiagro"},
    {"ticker": "FGAA11", "nome": "FG/Agro Fiagro", "classe": "fiagro", "setor_nome": "Fiagro"},
    {"ticker": "EGAF11", "nome": "Ecoagro Fiagro", "classe": "fiagro", "setor_nome": "Fiagro"},
    # Outros ativos compatíveis com distribuições (FI-Infras e ETFs de dividendos)
    {"ticker": "JURO11", "nome": "Sparta Infra FI-Infra", "classe": "outros", "setor_nome": "FI-Infra"},
    {"ticker": "BDIF11", "nome": "BTG Pactual Dívida Infra FI-Infra", "classe": "outros", "setor_nome": "FI-Infra"},
    {"ticker": "KDIF11", "nome": "Kinea Infra FI-Infra", "classe": "outros", "setor_nome": "FI-Infra"},
    {"ticker": "DIVO11", "nome": "It Now IDIV ETF", "classe": "outros", "setor_nome": "ETF Dividendos"},
    {"ticker": "NDIV11", "nome": "Nu Renda Ibov Smart Dividendos", "classe": "outros", "setor_nome": "ETF Dividendos"},
]


def calcular_tributacao_provento(
    tipo_evento: str,
    moeda: str = "BRL",
    data_evento: str = "",
    tipo_investidor: str = "PF",
    jurisdicao: str = "BR",
    pais_emissor: str = "",
    aliquota_override_pct: float | None = None,
    valor_mensal_pagadora: float = 0.0,
) -> dict:
    """Determina alíquota tributária por vigência, tipo de investidor e jurisdição (sem percentual fixo universal)."""
    if aliquota_override_pct is not None:
        aliq = max(0.0, min(100.0, float(aliquota_override_pct))) / 100.0
        return {
            "aliquota": aliq,
            "aliquota_pct": round(aliq * 100.0, 2),
            "regra": "OVERRIDE_USUARIO",
            "observacao": f"Alíquota configurada explicitamente ({aliq * 100:.2f}%).",
        }

    tp = (tipo_evento or "dividendo").strip().lower()
    inv = (tipo_investidor or "PF").strip().upper()
    jur = (jurisdicao or "BR").strip().upper()
    pais = (pais_emissor or ("US" if (moeda or "").upper() == "USD" else "BR")).strip().upper()
    dt = (data_evento or "")[:10]
    ano = int(dt[:4]) if len(dt) >= 4 and dt[:4].isdigit() else date.today().year

    if tp in ("amortizacao", "restituicao_capital", "bonificacao"):
        return {
            "aliquota": 0.0,
            "aliquota_pct": 0.0,
            "regra": "NAO_TRIBUTAVEL_NA_FONTE",
            "observacao": "Evento de capital (reduz custo médio / bonificação), sem retenção de IR como renda ordinária.",
        }

    if tp == "jcp":
        if jur in ("JTF", "PARAISO_FISCAL"):
            return {"aliquota": 0.25, "aliquota_pct": 25.0, "regra": "BR_JCP_JTF_25", "observacao": "JCP pago a residente em jurisdição de tributação favorecida (25%)."}
        if dt >= "2026-01-01" or (not dt and ano >= 2026):   # vale a data do pagamento ou crédito (a primeira), não a da apuração
            return {"aliquota": 0.175, "aliquota_pct": 17.5, "regra": "BR_JCP_LC_224_17_5",
                    "observacao": "JCP pago ou creditado a partir de 2026 tem IRRF de 17,5% (Lei Complementar 224/2025)."}
        return {"aliquota": 0.15, "aliquota_pct": 15.0, "regra": "BR_JCP_LEI_9249_15", "observacao": "JCP sujeito a IRRF de 15% (Lei 9.249/1995)."}

    if tp in ("rendimento_fii", "rendimento_fiagro"):
        if inv == "PF" and jur == "BR":
            return {"aliquota": 0.0, "aliquota_pct": 0.0, "regra": "BR_FII_FIAGRO_PF_ISENTO", "observacao": "Isento para PF residente BR atendendo requisitos da Lei 11.033/2004."}
        if inv == "PJ":
            return {"aliquota": 0.20, "aliquota_pct": 20.0, "regra": "BR_FII_FIAGRO_PJ_20", "observacao": "Rendimentos de FII/Fiagro para PJ tributados a 20% na fonte."}
        return {"aliquota": 0.15, "aliquota_pct": 15.0, "regra": "BR_FII_FIAGRO_NAO_RESIDENTE_15", "observacao": "Rendimento de FII/Fiagro para investidor não residente (15%)."}

    if tp == "dividendo_internacional" or (moeda or "").upper() == "USD" or pais != "BR":
        if pais == "US":
            if jur == "BR":
                return {"aliquota": 0.30, "aliquota_pct": 30.0, "regra": "US_WITHHOLDING_BR_30", "observacao": "Retenção na fonte EUA de 30% para residente fiscal no Brasil (ausência de acordo de bitributação)."}
            if jur in ("UK", "CA", "EU", "PT"):
                return {"aliquota": 0.15, "aliquota_pct": 15.0, "regra": "US_WITHHOLDING_TRATADO_15", "observacao": "Retenção na fonte EUA de 15% sob tratado fiscal (W-8BEN)."}
        if pais in ("IE", "UK"):
            return {"aliquota": 0.0, "aliquota_pct": 0.0, "regra": f"{pais}_WITHHOLDING_0", "observacao": f"Emissor domiciliado em {pais} com retenção de 0% na fonte sobre dividendos."}
        return {
            "aliquota": None,
            "aliquota_pct": None,
            "regra": "JURISDICAO_REQUER_CONFIGURACAO",
            "observacao": f"Alíquota para emissor '{pais}' e jurisdição '{jur}' não é fixa; informe aliquota_override_pct.",
        }

    # Dividendos de empresas brasileiras
    if pais == "BR":
        if ano >= 2026:
            if inv == "NAO_RESIDENTE" or jur != "BR":
                return {"aliquota": 0.10, "aliquota_pct": 10.0, "regra": "BR_DIV_EXTERIOR_2026_10", "observacao": "Vigência >= 2026: retenção de 10% sobre dividendos remetidos ao exterior (Lei 15.270/2025)."}
            if inv == "PF" and valor_mensal_pagadora > 50000.0:
                return {"aliquota": 0.10, "aliquota_pct": 10.0, "regra": "BR_DIV_PF_ACIMA_50K_2026_10", "observacao": "Vigência >= 2026: retenção de 10% sobre dividendos > R$ 50 mil/mês por fonte pagadora."}
            return {"aliquota": 0.0, "aliquota_pct": 0.0, "regra": "BR_DIV_PF_FAIXA_ISENTA_2026", "observacao": "Vigência >= 2026: isento até R$ 50 mil/mês por pagadora para PF residente BR."}
        return {"aliquota": 0.0, "aliquota_pct": 0.0, "regra": "BR_DIV_LEI_9249_ISENTO", "observacao": "Vigência <= 2025: dividendos brasileiros isentos na fonte (Lei 9.249/1995)."}

    return {"aliquota": 0.0, "aliquota_pct": 0.0, "regra": "PADRAO", "observacao": ""}


def _aliquota_ir(tipo_evento: str, moeda: str, data_evento: str = "", tipo_investidor: str = "PF", jurisdicao: str = "BR") -> float:
    res = calcular_tributacao_provento(tipo_evento, moeda=moeda, data_evento=data_evento, tipo_investidor=tipo_investidor, jurisdicao=jurisdicao)
    return float(res["aliquota"]) if res["aliquota"] is not None else 0.0


def _cambio_historico_em(data_ref: str, db_path: str | None = None) -> float | None:
    """Busca USD/BRL histórico em data <= data_ref (até 10 dias anteriores). Nunca usa dólar futuro."""
    if not data_ref:
        return None
    d_lim = (datetime.strptime(data_ref[:10], "%Y-%m-%d").date() - timedelta(days=10)).strftime("%Y-%m-%d")
    with conectar(db_path) as conn:
        row = conn.execute(
            """
            SELECT valor FROM macro_historico
            WHERE chave IN ('usd_brl', 'usd_brl_mkt') AND data <= ? AND data >= ?
            ORDER BY data DESC LIMIT 1
            """,
            (data_ref[:10], d_lim),
        ).fetchone()
        if row:
            return float(row["valor"])
        row2 = conn.execute(
            """
            SELECT fechamento FROM precos_historicos
            WHERE UPPER(ticker) = 'USDBRL' AND data <= ? AND data >= ?
            ORDER BY data DESC LIMIT 1
            """,
            (data_ref[:10], d_lim),
        ).fetchone()
        if row2:
            return float(row2["fechamento"])
    return None


_LIVRO_MEMO: dict = {}


def _livro_do_papel(tk: str, db_path: str | None = None) -> list[dict]:
    """Linhas do livro de um papel, em ordem, já com os eventos de quantidade que o extrato não traz
    (a mesma lista que o imposto usa, para as duas telas contarem a mesma quantidade em cada data-com)."""
    with conectar(db_path) as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, ticker, data, tipo, quantidade, preco_unitario, valor_total FROM movimentacoes WHERE UPPER(ticker) = ? ORDER BY data ASC, id ASC",
            (tk,),
        ).fetchall()]
    if not rows:
        return []
    assinatura = (len(rows), rows[-1]["id"], round(sum(float(r["quantidade"] or 0) for r in rows), 6), date.today().isoformat())
    chave = (db_path or "", tk)
    memo = _LIVRO_MEMO.get(chave)
    if memo and memo[0] == assinatura:
        return memo[1]
    try:
        import livro_eventos
        completo = livro_eventos.completar([{**r, "ticker": tk} for r in rows])
        ordem = {"grupamento": 0, "desdobramento": 0, "bonificacao": 0, "incorporacao_saida": 0, "incorporacao_entrada": 0}
        completo = sorted(completo, key=lambda m: ((m["data"] or "")[:10], ordem.get(m["tipo"], 1), m.get("id") or 0))
    except Exception:
        completo = rows
    if len(_LIVRO_MEMO) > 400:
        _LIVRO_MEMO.clear()
    _LIVRO_MEMO[chave] = (assinatura, completo)
    return completo


def calcular_quantidade_elegivel(
    ticker: str,
    data_com: str | None = None,
    data_ex: str | None = None,
    db_path: str | None = None,
) -> tuple[float | None, str]:
    """Calcula quantidade elegível com base em `movimentacoes` sem presumir elegibilidade na data-ex.

    Regras estritas (P0.4):
    - Com `data_com`: entram movimentações com `data <= data_com` (`REAL_MOVIMENTACOES` / `DIREITO_CONFIRMADO`).
      Compras após `data_com` (incluindo na `data_ex`) => 0.
    - Sem `data_com`, mas com `data_ex`: entram SOMENTE movimentações estritamente anteriores (`data < data_ex`),
      nunca compras feitas na `data_ex` (`DIREITO_ESTIMADO`).
    - Sem movimentações ou sem ambas as datas: retorna `(None, 'HISTORICO_INSUFICIENTE')`.
    """
    tk = ticker.strip().upper()
    d_com = (data_com or "").strip()[:10]
    d_ex = (data_ex or "").strip()[:10]
    if not d_com and not d_ex:
        return None, "HISTORICO_INSUFICIENTE"

    rows = _livro_do_papel(tk, db_path)
    if not rows:
        return None, "HISTORICO_INSUFICIENTE"
    return _quantidade_em(rows, d_com, d_ex)


def _quantidade_em(rows: list[dict], d_com: str, d_ex: str) -> tuple[float, str]:
    """Quantidade que as linhas do livro dão na data-com (ou no dia antes da data ex, quando a data-com não foi publicada)."""
    qtd = 0.0
    for r in rows:
        d_mov = (r["data"] or "")[:10]
        if not d_mov:
            continue
        if d_com:
            if d_mov > d_com:
                continue
        else:
            # Sem data_com: compra na data_ex (d_mov == d_ex) NAO da direito!
            if d_mov >= d_ex:
                continue
        import livro
        qtd = livro.aplicar(qtd, r["tipo"], r["quantidade"], piso_zero=True)
    modo = "REAL_MOVIMENTACOES" if d_com else "DIREITO_ESTIMADO"
    return round(qtd, 6), modo


def registrar_provento(
    ticker: str,
    tipo_evento: str,
    valor_por_ativo: float,
    data_com: str | None = None,
    data_ex: str | None = None,
    data_pagamento: str | None = None,
    data_anuncio: str | None = None,
    moeda: str = "BRL",
    status: str = "PAGAMENTO_ANUNCIADO",
    recorrencia: str = "RECORRENTE",
    fonte: str = "manual",
    fonte_data_com: str = "",
    fonte_data_ex: str = "",
    fonte_data_pagamento: str = "",
    evidencia_pagamento: str = "",
    url_documento: str = "",
    parcela: int = 1,
    tipo_investidor: str = "PF",
    jurisdicao: str = "BR",
    pais_emissor: str = "",
    aliquota_override_pct: float | None = None,
    quantidade_elegivel_override: float | None = None,
    db_path: str | None = None,
) -> dict:
    """Registra ou retifica (versao_evento += 1) um provento preservando datas independentes (None quando ausente)."""
    tk = ticker.strip().upper()
    tp = (tipo_evento or "dividendo").strip().lower()
    if tp not in TODOS_TIPOS_PROVENTO:
        tp = "dividendo"
    moeda_u = (moeda or "BRL").strip().upper()
    ident = identificar_ativo(tk, classe="fii" if "fii" in tp or "fiagro" in tp else "acao_br")

    # P0.4: NUNCA copiar automaticamente data_com para data_ex ou data_pagamento!
    d_com = (data_com or "").strip()[:10] or None
    d_ex = (data_ex or "").strip()[:10] or None
    d_pag = (data_pagamento or "").strip()[:10] or None
    d_an = (data_anuncio or "").strip()[:10] or None

    f_com = fonte_data_com or (fonte if d_com else "")
    f_ex = fonte_data_ex or (fonte if d_ex else "")
    f_pag = fonte_data_pagamento or (fonte if d_pag else "")

    rec = "EXTRAORDINARIO" if (tp == "distribuicao_extraordinaria" or (recorrencia or "").upper() == "EXTRAORDINARIO") else "RECORRENTE"
    chave_data = d_com or d_ex or d_pag or d_an or hoje_iso()
    chave_dedup = f"{tk}|{tp}|{d_com or ''}|{d_ex or ''}|{d_pag or ''}|{parcela}"

    if quantidade_elegivel_override is not None:
        qtd_el = float(quantidade_elegivel_override)
        status_direito = "DIREITO_ESTIMADO"
    else:
        qtd_el, modo_el = calcular_quantidade_elegivel(tk, data_com=d_com, data_ex=d_ex, db_path=db_path)
        if modo_el == "REAL_MOVIMENTACOES":
            status_direito = "DIREITO_CONFIRMADO"
        elif modo_el == "DIREITO_ESTIMADO":
            status_direito = "DIREITO_ESTIMADO"
        else:
            status_direito = "HISTORICO_INSUFICIENTE"

    # P0.4: Nao declarar pagamento confirmado sem evidencia ou data de pagamento apropriada
    st_in = (status or "PAGAMENTO_ANUNCIADO").strip().upper()
    if st_in in ("CANCELADO", "EVENTO_CANCELADO"):
        status_pag = "EVENTO_CANCELADO"
        status_norm = "CANCELADO"
    elif st_in in ("PAGO", "PAGAMENTO_CONFIRMADO"):
        if d_pag or (evidencia_pagamento or "").strip():
            status_pag = "PAGAMENTO_CONFIRMADO"
            status_norm = "PAGO"
        else:
            status_pag = "PAGAMENTO_ANUNCIADO"
            status_norm = "ANUNCIADO"
    else:
        status_pag = "PAGAMENTO_ANUNCIADO"
        status_norm = "ANUNCIADO"

    trib = calcular_tributacao_provento(
        tp, moeda=moeda_u, data_evento=(min(x for x in (d_pag, d_com) if x) if (d_pag or d_com) else (d_ex or "")) if tp == "jcp" else (d_pag or d_com or d_ex or ""),
        tipo_investidor=tipo_investidor, jurisdicao=jurisdicao,
        pais_emissor=pais_emissor, aliquota_override_pct=aliquota_override_pct,
    )
    aliquota = trib["aliquota"]
    v_unit = float(valor_por_ativo or 0.0)
    base_mult = qtd_el if qtd_el is not None else 1.0
    v_bruto = round(v_unit * base_mult, 4)
    if aliquota is None:
        # Seção 7: não converter indisponibilidade tributária em isenção (0%)!
        ir = None
        v_liq = None
    else:
        ir = round(v_bruto * float(aliquota), 4)
        v_liq = round(v_bruto - ir, 4)

    now = agora_iso()
    with conectar(db_path) as conn:
        exist = conn.execute("SELECT id, versao_evento FROM proventos WHERE chave_dedup = ?", (chave_dedup,)).fetchone()
        if exist:
            nova_ver = int(exist["versao_evento"]) + 1
            conn.execute(
                """
                UPDATE proventos SET
                    valor_por_ativo = ?, valor_bruto = ?, valor_liquido = ?, imposto_retido = ?,
                    quantidade_elegivel = ?, status = ?, status_direito = ?, status_pagamento = ?,
                    evidencia_pagamento = ?, aliquota_ir_pct = ?, tipo_investidor = ?, jurisdicao = ?,
                    fonte_data_com = ?, fonte_data_ex = ?, fonte_data_pagamento = ?, regra_tributaria = ?,
                    recorrencia = ?, fonte = ?, url_documento = ?, data_coleta = ?, versao_evento = ?
                WHERE id = ?
                """,
                (
                    v_unit, v_bruto, v_liq, ir, qtd_el, status_norm, status_direito, status_pag,
                    evidencia_pagamento, trib["aliquota_pct"], tipo_investidor.upper(), jurisdicao.upper(),
                    f_com, f_ex, f_pag, trib["regra"], rec, fonte, url_documento, now, nova_ver, exist["id"],
                ),
            )
            pid = exist["id"]
            acao = "EVENTO_RETIFICADO"
        else:
            cur = conn.execute(
                """
                INSERT INTO proventos (
                    ativo_id, ticker, emissor_id, tipo_evento, data_anuncio, data_com, data_ex,
                    data_pagamento, valor_por_ativo, moeda, valor_bruto, valor_liquido, imposto_retido,
                    quantidade_elegivel, status, status_direito, status_pagamento, evidencia_pagamento,
                    aliquota_ir_pct, tipo_investidor, jurisdicao, fonte_data_com, fonte_data_ex,
                    fonte_data_pagamento, regra_tributaria, recorrencia, fonte, url_documento,
                    data_referencia, data_coleta, versao_evento, chave_dedup
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    ident["ativo_id"], tk, ident["emissor_id"], tp, d_an, d_com, d_ex, d_pag,
                    v_unit, moeda_u, v_bruto, v_liq, ir, qtd_el, status_norm, status_direito,
                    status_pag, evidencia_pagamento, trib["aliquota_pct"], tipo_investidor.upper(),
                    jurisdicao.upper(), f_com, f_ex, f_pag, trib["regra"], rec, fonte,
                    url_documento, d_pag or d_com or d_ex or chave_data, now, chave_dedup,
                ),
            )
            pid = cur.lastrowid
            nova_ver = 1
            acao = "criado"

    return {
        "ok": True,
        "id": pid,
        "acao": acao,
        "versao_evento": nova_ver,
        "ticker": tk,
        "tipo_evento": tp,
        "data_anuncio": d_an,
        "data_com": d_com,
        "data_ex": d_ex,
        "data_pagamento": d_pag,
        "valor_bruto": v_bruto,
        "imposto_retido": ir,
        "valor_liquido": v_liq,
        "aliquota_ir_pct": trib["aliquota_pct"],
        "regra_tributaria": trib["regra"],
        "quantidade_elegivel": qtd_el,
        "status": status_norm,
        "status_direito": status_direito,
        "status_pagamento": status_pag,
        "retificado": nova_ver > 1,
    }


def cancelar_provento(provento_id: int, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        cur = conn.execute(
            "UPDATE proventos SET status = 'CANCELADO', status_pagamento = 'EVENTO_CANCELADO', versao_evento = versao_evento + 1, data_coleta = ? WHERE id = ?",
            (agora_iso(), int(provento_id)),
        )
    return {"ok": cur.rowcount > 0, "id": provento_id, "status": "CANCELADO", "status_evento": "EVENTO_CANCELADO"}


def recalcular_elegibilidade_proventos(ticker: str = "", db_path: str | None = None) -> int:
    """Recalcula `quantidade_elegivel` e `status_direito` dos proventos a partir de `movimentacoes`."""
    tk_u = ticker.strip().upper()
    with conectar(db_path) as conn:
        q = ("SELECT id, ticker, tipo_evento, data_com, data_ex, data_pagamento, valor_por_ativo, aliquota_ir_pct, regra_tributaria "
             "FROM proventos WHERE status != 'CANCELADO'")
        params = []
        if tk_u:
            q += " AND UPPER(ticker) = ?"
            params.append(tk_u)
        rows = conn.execute(q, params).fetchall()
    atualizados = 0
    for r in rows:
        qtd, modo = calcular_quantidade_elegivel(r["ticker"], data_com=r["data_com"], data_ex=r["data_ex"], db_path=db_path)
        st_dir = "DIREITO_CONFIRMADO" if modo == "REAL_MOVIMENTACOES" else ("DIREITO_ESTIMADO" if modo == "DIREITO_ESTIMADO" else "HISTORICO_INSUFICIENTE")
        aliq = (float(r["aliquota_ir_pct"]) / 100.0) if r["aliquota_ir_pct"] is not None else 0.0
        if (r["tipo_evento"] == "jcp" and (r["regra_tributaria"] or "") in ("", "BR_JCP_LEI_9249_15")
                and min(x for x in ((r["data_pagamento"] or "")[:10], (r["data_com"] or "")[:10], "9999") if x) >= "2026-01-01"):
            aliq = 0.175   # linha gravada pela regra antiga: JCP pago de 2026 em diante retém 17,5%
            with conectar(db_path) as conn:
                conn.execute("UPDATE proventos SET aliquota_ir_pct = 17.5, regra_tributaria = 'BR_JCP_LC_224_17_5' WHERE id = ?", (r["id"],))
        base = qtd if qtd is not None else 1.0
        bruto = round(float(r["valor_por_ativo"]) * base, 4)
        ir = round(bruto * aliq, 4)
        liq = round(bruto - ir, 4)
        with conectar(db_path) as conn:
            conn.execute(
                "UPDATE proventos SET quantidade_elegivel = ?, status_direito = ?, valor_bruto = ?, imposto_retido = ?, valor_liquido = ? WHERE id = ?",
                (qtd, st_dir, bruto, ir, liq, r["id"]),
            )
        atualizados += 1
    aplicar_limite_dividendos(db_path)
    aplicar_extrato_nos_proventos(db_path)
    return atualizados


def registrar_movimentacao(
    ticker: str,
    data: str,
    tipo: str,
    quantidade: float,
    preco_unitario: float = 0.0,
    moeda: str = "BRL",
    observacao: str = "",
    db_path: str | None = None,
    instituicao: str = "",
    custos: float = 0.0,
) -> dict:
    """Cadastra movimentação real (compra, venda, desdobramento, grupamento, bonificacao) e recalcula direitos.
    `instituicao` é a corretora: decide o day trade (mesmo dia, mesmo papel, MESMA corretora)."""
    tk = ticker.strip().upper()
    dt = (data or "").strip()[:10]
    tp = (tipo or "compra").strip().lower()
    if tp not in ("compra", "venda", "desdobramento", "grupamento", "bonificacao", "aporte", "resgate"):
        return {"ok": False, "erro": f"Tipo de movimentação inválido: {tp}"}
    if len(dt) == 10 and dt[2] == "/" and dt[5] == "/":
        dt = f"{dt[6:]}-{dt[3:5]}-{dt[:2]}"   # 10/03/2026, como a pessoa escreve
    try:
        date.fromisoformat(dt)
    except ValueError:
        dt = ""
    if not tk or len(dt) != 10:
        return {"ok": False, "erro": "Informe ticker e data (dd/mm/aaaa ou aaaa-mm-dd)."}
    qtd = float(quantidade or 0.0)
    px = float(preco_unitario or 0.0)
    if qtd <= 0:
        return {"ok": False, "erro": "Quantidade deve ser maior que zero."}
    total = round(qtd * px, 4)
    with conectar(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, moeda, observacao, criado_em, instituicao, custos)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (tk, dt, tp, qtd, px, total, (moeda or "BRL").upper(), observacao.strip(), agora_iso(), _nome_corretora(instituicao),
             round(max(0.0, float(custos or 0)), 2) if tp in ("compra", "venda") else 0.0),
        )
        mid = cur.lastrowid
    recalc = recalcular_elegibilidade_proventos(tk, db_path=db_path)
    return {"ok": True, "id": mid, "ticker": tk, "data": dt, "tipo": tp, "quantidade": qtd, "proventos_recalculados": recalc}


def _nome_corretora(v) -> str:
    import regras_ir
    return regras_ir.nome_corretora(v)


def corretoras_usadas(db_path: str | None = None) -> list[str]:
    """Corretoras que já aparecem no livro, da mais usada para a menos: viram sugestão no campo, para o nome digitado
    bater com o do extrato da B3."""
    with conectar(db_path) as conn:
        return [r[0] for r in conn.execute("SELECT instituicao, COUNT(*) n FROM movimentacoes WHERE COALESCE(instituicao, '') != '' "
                                           "GROUP BY instituicao ORDER BY n DESC, instituicao")]


def aplicar_extrato_nos_proventos(db_path: str | None = None) -> int:
    """O extrato de Movimentação diz o que caiu na conta: o pagamento da lista de proventos que bate (mesmo papel e tipo,
    até 7 dias de diferença) fica com o valor, a quantidade e a data do extrato. Roda depois de toda conta que refaz os
    proventos pela quantidade, para a aba Proventos, o imposto e o card mostrarem o mesmo número."""
    import bolsa_ajuste as ba
    try:
        with conectar(db_path) as conn:
            grupos = conn.execute("SELECT ticker, data, tipo, SUM(quantidade), MAX(valor_unitario), SUM(valor) FROM proventos_extrato "
                                  "GROUP BY ticker, data, tipo").fetchall()
    except Exception:
        return 0
    compat = {"jcp": ("jcp",), "dividendo": ("dividendo", "rendimento"), "rendimento": ("rendimento", "dividendo")}
    feitos = 0
    with conectar(db_path) as conn:
        usados: set[int] = set()
        for tk, d, tp, q, vu, v in grupos:
            q, vu, v = float(q or 0), float(vu or 0), float(v or 0)
            linhas = conn.execute("SELECT id, tipo_evento, data_pagamento, data_com, aliquota_ir_pct FROM proventos WHERE UPPER(ticker) = ? "
                                  "AND status != 'CANCELADO' AND data_pagamento IS NOT NULL", (tk.upper(),)).fetchall()
            cands = [r for r in linhas if r["id"] not in usados and (r["tipo_evento"] or "").lower() in compat.get(tp, (tp,))
                     and abs((date.fromisoformat(r["data_pagamento"][:10]) - date.fromisoformat(d)).days) <= 7]
            if not cands:
                continue
            r = min(cands, key=lambda x: abs((date.fromisoformat(x["data_pagamento"][:10]) - date.fromisoformat(d)).days))
            usados.add(r["id"])
            bruto = ba.bruto_do_credito(v, q, vu, tp, d, r["data_com"])
            aliq = float(r["aliquota_ir_pct"] or 0) / 100.0
            liquido = v if bruto - v > 0.005 else bruto * (1 - aliq)
            conn.execute("UPDATE proventos SET valor_bruto = ?, valor_liquido = ?, imposto_retido = ?, quantidade_elegivel = COALESCE(NULLIF(?, 0), quantidade_elegivel), "
                         "valor_por_ativo = COALESCE(NULLIF(?, 0), valor_por_ativo), data_pagamento = ?, status_pagamento = 'PAGAMENTO_CONFIRMADO', "
                         "status = 'PAGO', evidencia_pagamento = 'Extrato de Movimentação da B3', fonte_data_pagamento = 'extrato B3' WHERE id = ?",
                         (round(bruto, 4), round(liquido, 4), round(bruto - liquido, 4), q, vu, d, r["id"]))
            feitos += 1
    return feitos


def _numero(v) -> float:
    t = str(v if v is not None else "").strip().replace("R$", "").replace(" ", "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return float(t or 0)


def detalhar_lancamento(mov_id: int, corretora: str | None = None, custos=None, db_path: str | None = None) -> dict:
    """Completa (ou corrige) a corretora e os custos da nota de uma compra ou venda já lançada."""
    with conectar(db_path) as conn:
        row = conn.execute("SELECT ticker, tipo FROM movimentacoes WHERE id = ?", (int(mov_id),)).fetchone()
        if not row:
            return {"ok": False, "erro": "Lançamento não encontrado."}
        if row["tipo"] not in ("compra", "venda"):
            return {"ok": False, "erro": "Corretora e custos da nota só valem para compra e venda."}
        out = {"ok": True, "id": int(mov_id), "ticker": row["ticker"]}
        if corretora is not None:
            out["corretora"] = _nome_corretora(corretora)
            conn.execute("UPDATE movimentacoes SET instituicao = ? WHERE id = ?", (out["corretora"], int(mov_id)))
        if custos is not None:
            try:
                c = _numero(custos)
            except ValueError:
                return {"ok": False, "erro": "Os custos precisam ser um valor em reais, como 4,90."}
            if c < 0:
                return {"ok": False, "erro": "Os custos não podem ser negativos."}
            out["custos"] = round(c, 2)
            conn.execute("UPDATE movimentacoes SET custos = ? WHERE id = ?", (out["custos"], int(mov_id)))
    try:
        import lancamentos
        lancamentos._invalidar()
    except Exception:
        pass
    return out


def informar_corretora(mov_id: int, corretora: str, db_path: str | None = None) -> dict:
    return detalhar_lancamento(mov_id, corretora=corretora, db_path=db_path)


def listar_movimentacoes(ticker: str = "", db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        if ticker.strip():
            rows = conn.execute(
                "SELECT * FROM movimentacoes WHERE UPPER(ticker) = ? ORDER BY data DESC, id DESC LIMIT 500",
                (ticker.strip().upper(),),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM movimentacoes ORDER BY data DESC, id DESC LIMIT 500").fetchall()
    return [dict(r) for r in rows]


def excluir_movimentacao(mov_id: int, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        row = conn.execute("SELECT ticker FROM movimentacoes WHERE id = ?", (int(mov_id),)).fetchone()
        if not row:
            return {"ok": False, "erro": "Movimentação não encontrada."}
        tk = row["ticker"]
        conn.execute("DELETE FROM movimentacoes WHERE id = ?", (int(mov_id),))
    recalcular_elegibilidade_proventos(tk, db_path=db_path)
    return {"ok": True, "id": int(mov_id), "ticker": tk}


def importar_movimentacoes_csv(csv_texto: str, db_path: str | None = None) -> dict:
    """Importa movimentações coladas na tela: `ticker,data,tipo,quantidade,preco_unitario[,corretora,observacao]`, com ou sem
    a linha de cabeçalho (a tela pede só as linhas). Colar o mesmo texto de novo não duplica: a linha igual (papel, dia,
    tipo, quantidade e preço) que já está no livro é pulada, respeitando quantas vezes aparece. Compra e venda sem preço
    são recusadas, porque viram custo zero ou prejuízo que não existiu."""
    texto = (csv_texto or "").strip()
    if not texto:
        return {"ok": False, "importados": 0, "repetidas": 0, "erros": 0, "detalhes": ["Cole ao menos uma linha."]}
    sep = ";" if texto.count(";") > texto.count(",") else ","
    linhas = [ln for ln in csv.reader(io.StringIO(texto), delimiter=sep) if any(c.strip() for c in ln)]
    cab = [c.strip().lower() for c in linhas[0]]
    campos = ["ticker", "data", "tipo", "quantidade", "preco_unitario", "corretora", "observacao"]
    if {"ticker", "ativo"} & set(cab):
        apelidos = {"ativo": "ticker", "date": "data", "operacao": "tipo", "qtd": "quantidade", "preco": "preco_unitario",
                    "instituicao": "corretora", "instituição": "corretora", "taxas": "custos", "custos da nota": "custos"}
        campos = [apelidos.get(c, c) for c in cab]
        linhas = linhas[1:]
    with conectar(db_path) as conn:
        contagem: dict[tuple, int] = {}
        for r in conn.execute("SELECT ticker, data, tipo, quantidade, preco_unitario FROM movimentacoes"):
            k = (r[0], r[1], r[2], round(float(r[3]), 6), round(float(r[4] or 0), 4))
            contagem[k] = contagem.get(k, 0) + 1
    importados = repetidas = erros = 0
    detalhes: list[str] = []
    for n, ln in enumerate(linhas, 1):
        r = {campos[i]: (ln[i] if i < len(ln) else "").strip() for i in range(len(campos))}
        tk = r.get("ticker", "").upper()
        dt = r.get("data", "")[:10]
        tp = (r.get("tipo") or "compra").lower()
        try:
            q = float((r.get("quantidade") or "0").replace(",", ".")) if sep == ";" else float(r.get("quantidade") or 0)
            px = float((r.get("preco_unitario") or "0").replace(",", ".")) if sep == ";" else float(r.get("preco_unitario") or 0)
        except ValueError:
            erros += 1
            detalhes.append(f"Linha {n}: quantidade e preço precisam ser números.")
            continue
        if tp in ("compra", "venda") and px <= 0:
            erros += 1
            detalhes.append(f"Linha {n} ({tk} {dt}): {tp} sem preço. Informe o preço de cada ação.")
            continue
        if len(dt) == 10 and dt[2] == "/" and dt[5] == "/":
            dt = f"{dt[6:]}-{dt[3:5]}-{dt[:2]}"
        k = (tk, dt, tp, round(q, 6), round(px, 4))
        if contagem.get(k, 0) > 0:
            contagem[k] -= 1
            repetidas += 1
            continue
        corretora, moeda = r.get("corretora") or "", r.get("moeda") or "BRL"
        if corretora.upper() in ("BRL", "USD", "EUR"):   # formato antigo: a 6ª coluna era a moeda
            corretora, moeda = "", corretora
        res = registrar_movimentacao(tk, dt, tp, q, px, moeda=moeda.upper(),
                                     observacao=r.get("observacao") or "CSV", db_path=db_path, instituicao=corretora,
                                     custos=_numero(r.get("custos")) if r.get("custos") else 0.0)
        if res.get("ok"):
            importados += 1
        else:
            erros += 1
            detalhes.append(f"Linha {n}: {res.get('erro')}")
    return {"ok": importados > 0 or (repetidas > 0 and not erros), "importados": importados, "repetidas": repetidas,
            "erros": erros, "detalhes": detalhes[:20]}


def _iso_int(v) -> str | None:
    s = str(v or "")
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 and s.isdigit() else None


def _eventos_fundamentus_carteira(conn) -> tuple[list[dict], dict[str, str]]:
    """Proventos da memória da bolsa (Fundamentus: data-com, data-ex e pagamento publicados) para os
    ativos da carteira. Com extrato importado, só a partir da primeira compra de cada ativo; sem extrato,
    os últimos 24 meses."""
    inicio: dict[str, str] = {}
    for r in conn.execute("SELECT UPPER(ticker) t, MIN(data) d FROM movimentacoes GROUP BY UPPER(ticker)").fetchall():
        inicio[r["t"]] = r["d"]
    corte_padrao = (date.today() - timedelta(days=730)).isoformat()
    for r in conn.execute("SELECT DISTINCT UPPER(ticker) t FROM ativos").fetchall():
        inicio.setdefault(r["t"], corte_padrao)
    if not inicio:
        return [], inicio
    try:
        import bolsa_historica as bh
        caminho = bh.caminho_banco()
        if not os.path.exists(caminho):
            return [], inicio
        bc = sqlite3.connect(caminho)
        bc.row_factory = sqlite3.Row
        try:
            marcas = ",".join("?" * len(inicio))
            linhas = bc.execute(
                f"SELECT ticker, tipo, data_com, data_ex, data_pagamento, valor FROM evento "
                f"WHERE fonte = 'fundamentus' AND valor > 0 AND tipo IN ('dividendo','jcp','rendimento') AND ticker IN ({marcas})",
                list(inicio),
            ).fetchall()
        finally:
            bc.close()
    except Exception:
        return [], inicio
    out = []
    for e in linhas:
        d_com = _iso_int(e["data_com"])
        d_ex = _iso_int(e["data_ex"])
        if (d_com or d_ex or "") < inicio.get(e["ticker"], corte_padrao):
            continue
        out.append({"ticker": e["ticker"], "tipo": e["tipo"], "data_com": d_com, "data_ex": d_ex,
                    "data_pagamento": _iso_int(e["data_pagamento"]), "valor": float(e["valor"])})
    return out, inicio


FONTE_RESERVA = "Memória da bolsa (Yahoo)"


def _eventos_reserva_carteira(inicio: dict[str, str]) -> tuple[list[dict], set[str]]:
    """Proventos que só o Yahoo tem, escolhidos pela mesma regra da memória da bolsa (a lista que o card da carteira
    e o Imposto usam): entram onde o Fundamentus não tem nada perto, antes do primeiro registro dele ou depois do
    último (Fiagro e FII que ele parou de atualizar). O Yahoo publica só a data ex; a data do pagamento vem estimada
    pelo prazo típico do papel. Devolve os eventos e os papéis que a memória conhece."""
    out: list[dict] = []
    vistos: set[str] = set()
    try:
        import bolsa_ajuste as ba
        import bolsa_historica as bh
        if not os.path.exists(bh.caminho_banco()):
            return out, vistos
        bc = bh.conectar()
    except Exception:
        return out, vistos
    try:
        for tk, ini in inicio.items():
            try:
                serie = ba.serie(tk, conn=bc)
            except Exception:
                continue
            if not serie.get("ok"):
                continue
            vistos.add(tk)
            for e in serie.get("eventos") or []:
                if e.get("fonte") != "yahoo_div" or e.get("tipo") not in ("dividendo", "jcp", "rendimento") or not e.get("valor"):
                    continue
                d_ex = _iso_int(e.get("data_ex"))
                if not d_ex or d_ex < ini:
                    continue
                # sem prazo típico para estimar, vale a data ex (é como o card da carteira e o Imposto contam)
                out.append({"ticker": tk, "tipo": e["tipo"], "data_ex": d_ex, "data_pagamento": _iso_int(e.get("data_pagamento")) or d_ex,
                            "valor": float(e["valor"]), "estimado": bool(e.get("pagamento_estimado")) or not e.get("data_pagamento")})
    finally:
        bc.close()
    return out, vistos


def sincronizar_proventos_de_eventos(db_path: str | None = None) -> int:
    """Importa proventos preservando a semântica de cada fonte.
    1) Fundamentus (memória da bolsa): data-com, data-ex e pagamento publicados. Pagamento com data já
       passada entra como pago, com a data publicada como evidência.
    2) Yahoo: só data-ex, sem data-com nem pagamento; nunca é declarado pago. Usado apenas onde o
       Fundamentus não tem o evento (Fiagro, exterior, lacunas)."""
    with conectar(db_path) as conn:
        evs = conn.execute(
            "SELECT ticker, data, tipo, valor, moeda, fonte FROM eventos_corporativos WHERE tipo IN ('dividendo', 'jcp') AND valor > 0"
        ).fetchall()
        classes = {
            r["ticker"].upper(): r["classe"]
            for r in conn.execute("SELECT DISTINCT ticker, classe FROM ativos").fetchall()
        }
        fund, inicio = _eventos_fundamentus_carteira(conn)
    hoje = date.today().isoformat()
    salvos = 0
    ex_fund: dict[str, list[date]] = {}
    # Dois pagamentos do mesmo tipo nas mesmas datas (a empresa paga dois JCP no mesmo dia, de valores diferentes) são
    # dois proventos: cada um entra como uma parcela. Sem isso o segundo regravava o primeiro e a aba perdia um deles.
    parcelas: dict[tuple, int] = {}

    def _parcela(tk: str, tp: str, e: dict) -> int:
        k = (tk, tp, e.get("data_com") or "", e.get("data_ex") or "", e.get("data_pagamento") or "")
        parcelas[k] = parcelas.get(k, 0) + 1
        return parcelas[k]

    for e in sorted(fund, key=lambda x: (x["ticker"], x["data_ex"] or "", x["tipo"], x["valor"])):
        tk = e["ticker"].upper()
        cls = classes.get(tk, "fii" if tk.endswith("11") and e["tipo"] == "rendimento" else "acao_br")
        tp = "rendimento_fii" if (cls == "fii" or e["tipo"] == "rendimento") else e["tipo"]
        pago = bool(e["data_pagamento"] and e["data_pagamento"] <= hoje)
        r = registrar_provento(
            parcela=_parcela(tk, tp, e),
            ticker=tk, tipo_evento=tp, valor_por_ativo=e["valor"],
            data_com=e["data_com"], data_ex=e["data_ex"], data_pagamento=e["data_pagamento"],
            status="PAGO" if pago else "PAGAMENTO_ANUNCIADO",
            evidencia_pagamento=(f"Fundamentus: pagamento publicado para {e['data_pagamento']}" if pago else ""),
            fonte="Fundamentus", db_path=db_path,
        )
        if r.get("ok"):
            salvos += 1
        if e["data_ex"]:
            ex_fund.setdefault(tk, []).append(date.fromisoformat(e["data_ex"]))

    # Reserva do Yahoo pela memória da bolsa: cobre o que vem depois do último registro do Fundamentus. Antes, bastava
    # o Fundamentus ter um provento antigo do papel para o Yahoo inteiro ser descartado, e um Fiagro que ele parou de
    # atualizar sumia da aba (o card da carteira e o Imposto, que leem a memória, continuavam contando).
    reserva, pela_memoria = _eventos_reserva_carteira(inicio)
    querem: set[tuple[str, str]] = set()
    for e in sorted(reserva, key=lambda x: (x["ticker"], x["data_ex"], x["tipo"], x["valor"])):
        tk = e["ticker"]
        cls = classes.get(tk, "fii" if tk.endswith("11") and e["tipo"] == "rendimento" else "acao_br")
        tp = "rendimento_fii" if (cls == "fii" or e["tipo"] == "rendimento") else e["tipo"]
        pago = bool(e["data_pagamento"] and e["data_pagamento"] <= hoje)
        r = registrar_provento(
            parcela=_parcela(tk, tp, {"data_ex": e["data_ex"], "data_pagamento": e["data_pagamento"]}),
            ticker=tk, tipo_evento=tp, valor_por_ativo=e["valor"],
            data_com=None, data_ex=e["data_ex"], data_pagamento=e["data_pagamento"] or None,
            status="PAGO" if pago else "PAGAMENTO_ANUNCIADO",
            evidencia_pagamento=("Yahoo publica só a data ex; pagamento estimado pelo prazo típico do papel" if pago and e["estimado"] else ""),
            fonte=FONTE_RESERVA, fonte_data_ex="Yahoo",
            fonte_data_pagamento=("estimada pelo prazo típico do papel" if e["estimado"] else ""), db_path=db_path,
        )
        if r.get("ok"):
            salvos += 1
        querem.add((tk, e["data_ex"]))
    if pela_memoria:
        # o que entrou pela reserva e deixou de valer (o Fundamentus passou a ter o provento) sai: é dado derivado
        with conectar(db_path) as conn:
            for r in conn.execute("SELECT id, ticker, data_ex FROM proventos WHERE fonte = ?", (FONTE_RESERVA,)).fetchall():
                if r["ticker"].upper() in pela_memoria and (r["ticker"].upper(), (r["data_ex"] or "")[:10]) not in querem:
                    conn.execute("DELETE FROM proventos WHERE id = ?", (r["id"],))

    def _coberto(tk: str, d_ex: str) -> bool:
        """A memória da bolsa já cuida do ativo (Fundamentus e reserva do Yahoo), ou o evento é anterior à primeira
        compra (não é da carteira)."""
        if tk in ex_fund or tk in pela_memoria:
            return True
        ini = inicio.get(tk)
        return bool(ini and str(d_ex or "")[:10] < ini)

    if ex_fund or inicio:
        # linhas do Yahoo que agora têm a versão completa do Fundamentus, ou anteriores à compra, saem
        # (dado derivado e recriável; nada digitado pelo usuário é tocado: só fonte Yahoo e sem evidência)
        with conectar(db_path) as conn:
            for r in conn.execute(
                "SELECT id, ticker, data_ex FROM proventos WHERE fonte LIKE 'Yahoo%' AND COALESCE(evidencia_pagamento,'') = '' AND data_ex IS NOT NULL"
            ).fetchall():
                if _coberto(r["ticker"].upper(), r["data_ex"]):
                    conn.execute("DELETE FROM proventos WHERE id = ?", (r["id"],))

    for e in evs:
        tk = e["ticker"].upper()
        if _coberto(tk, e["data"]):
            continue
        cls = classes.get(tk, "acao_br")
        tp = "rendimento_fii" if cls == "fii" else ("dividendo_internacional" if e["moeda"] == "USD" else e["tipo"])
        # P0.4: Yahoo fornece apenas data_ex; data_com e data_pagamento ficam ausentes (None) e status NAO e declarado PAGO!
        r = registrar_provento(
            ticker=tk,
            tipo_evento=tp,
            valor_por_ativo=float(e["valor"]),
            data_com=None,
            data_ex=e["data"],
            data_pagamento=None,
            moeda=e["moeda"] or "BRL",
            status="PAGAMENTO_ANUNCIADO",
            fonte=e["fonte"] or "eventos_corporativos",
            fonte_data_ex=e["fonte"] or "eventos_corporativos",
            db_path=db_path,
        )
        if r.get("ok"):
            salvos += 1
    aplicar_limite_dividendos(db_path)
    aplicar_extrato_nos_proventos(db_path)
    return salvos


def aplicar_limite_dividendos(db_path: str | None = None) -> int:
    """Grava nas linhas de dividendo a retenção de 10% quando a mesma empresa paga mais de R$ 50 mil no mês (2026 em
    diante), e tira quando deixa de passar. Cada linha sozinha não sabe o total do mês, por isso é uma passada no fim.
    Linhas com alíquota escolhida pela pessoa não mudam."""
    import bolsa_ajuste as ba
    with conectar(db_path) as conn:
        # JCP gravado pela regra antiga (15%) e pago de 2026 em diante: 17,5%, em todas as linhas (não só nas que a
        # sincronização refaz), para o robô e qualquer outra leitura da tabela darem o mesmo valor da aba
        conn.execute(
            "UPDATE proventos SET aliquota_ir_pct = 17.5, regra_tributaria = 'BR_JCP_LC_224_17_5', "
            "imposto_retido = ROUND(COALESCE(valor_bruto, 0) * 0.175, 4), valor_liquido = ROUND(COALESCE(valor_bruto, 0) * 0.825, 4) "
            "WHERE tipo_evento = 'jcp' AND COALESCE(regra_tributaria, '') IN ('', 'BR_JCP_LEI_9249_15') "
            "AND SUBSTR(MIN(COALESCE(data_pagamento, data_com, data_ex, ''), COALESCE(data_com, data_pagamento, data_ex, '')), 1, 10) >= '2026-01-01'")
        # e o contrário: JCP creditado até 2025 e pago em 2026 que a regra anterior passou para 17,5% volta aos 15%
        conn.execute(
            "UPDATE proventos SET aliquota_ir_pct = 15.0, regra_tributaria = 'BR_JCP_LEI_9249_15', "
            "imposto_retido = ROUND(COALESCE(valor_bruto, 0) * 0.15, 4), valor_liquido = ROUND(COALESCE(valor_bruto, 0) * 0.85, 4) "
            "WHERE tipo_evento = 'jcp' AND regra_tributaria = 'BR_JCP_LC_224_17_5' "
            "AND COALESCE(data_com, '') != '' AND SUBSTR(data_com, 1, 10) < '2026-01-01'")
        rows = [dict(r) for r in conn.execute(
            "SELECT id, ticker, data_pagamento, data_com, valor_bruto, valor_por_ativo, quantidade_elegivel, aliquota_ir_pct, regra_tributaria "
            "FROM proventos WHERE tipo_evento = 'dividendo' AND status != 'CANCELADO' AND UPPER(COALESCE(moeda, 'BRL')) = 'BRL' "
            "AND COALESCE(regra_tributaria, '') != 'OVERRIDE_USUARIO'")]
        hoje_q = {str(r[0]).upper(): float(r[1] or 0) for r in conn.execute(
            "SELECT ticker, SUM(quantidade) FROM ativos WHERE classe != 'renda_fixa' GROUP BY UPPER(ticker)")}

        def bruto_real(r):   # sem histórico, a linha guarda o valor por ação: estima com a quantidade de hoje, como a aba
            if r["quantidade_elegivel"] is not None:
                return float(r["valor_bruto"] or 0)
            return float(r["valor_por_ativo"] or 0) * hoje_q.get(str(r["ticker"]).upper(), 0.0)
        acima = ba.dividendos_acima_do_limite((r["ticker"], "dividendo", r["data_pagamento"] or r["data_com"] or "", bruto_real(r),
                                               ba.nao_e_empresa(r["ticker"]), r["data_com"]) for r in rows)
        mudou = 0
        for r in rows:
            pag = r["data_pagamento"] or r["data_com"] or ""
            aliq = ba.ir_dividendo(r["ticker"], pag, acima, r["data_com"]) if not ba.nao_e_empresa(r["ticker"]) else 0.0
            if abs(float(r["aliquota_ir_pct"] or 0) - aliq * 100) < 1e-9:
                continue
            if aliq == 0 and (r["regra_tributaria"] or "") not in ("BR_DIV_PF_ACIMA_50K_2026_10", "BR_DIV_PF_FAIXA_ISENTA_2026"):
                continue   # alíquota de outra regra (exterior, por exemplo): não é desta passada
            bruto = float(r["valor_bruto"] or 0)
            regra = "BR_DIV_PF_ACIMA_50K_2026_10" if aliq else "BR_DIV_PF_FAIXA_ISENTA_2026"
            conn.execute("UPDATE proventos SET aliquota_ir_pct = ?, imposto_retido = ?, valor_liquido = ?, regra_tributaria = ? WHERE id = ?",
                         (aliq * 100, round(bruto * aliq, 4), round(bruto - bruto * aliq, 4), regra, r["id"]))
            mudou += 1
    return mudou


# ============================================================================
# CENTRAL DE DIVIDENDOS (DASHBOARD + SÉRIES HISTÓRICAS)
# ============================================================================

def _fator_qtd_depois(tk: str, dia: str, memo: dict) -> float:
    """Por quanto os desdobramentos, grupamentos e bonificações posteriores a `dia` multiplicaram a quantidade do papel."""
    if tk not in memo:
        memo[tk] = []
        try:
            import bolsa_ajuste as ba
            import bolsa_historica as bh
            if os.path.exists(bh.caminho_banco()):
                bc = bh.conectar()
                try:
                    serie = ba.serie(tk, conn=bc)
                finally:
                    bc.close()
                if serie.get("ok"):
                    memo[tk] = [(_iso_int(e["data_ex"]), float(e["fator"])) for e in serie.get("eventos") or []
                                if not e.get("futuro") and e.get("tipo") in ("desdobramento", "grupamento", "bonificacao") and e.get("fator")]
        except Exception:
            memo[tk] = []
    f = 1.0
    d = (dia or "")[:10]
    for dex, fator in memo[tk]:
        if d and dex and dex > d and fator > 0:
            f *= fator
    return f or 1.0


def dashboard_dividendos(db_path: str | None = None) -> dict:
    """Consolida os 18 indicadores da Central de Dividendos separando real vs simulação."""
    cart = consolidar_carteira(db_path=db_path)
    itens_map = {it["ticker"].upper(): it for it in cart["itens"]}
    total_atual = float(cart["resumo"]["total_atual"] or 0.0)
    total_investido = float(cart["resumo"]["total_investido"] or 0.0)

    hoje = date.today()
    hoje_s = hoje.strftime("%Y-%m-%d")
    mes_s = hoje.strftime("%Y-%m")
    ano_s = hoje.strftime("%Y")
    ano_ant_s = str(hoje.year - 1)
    d_12m = (hoje - timedelta(days=365)).strftime("%Y-%m-%d")

    with conectar(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM proventos WHERE status != 'CANCELADO' ORDER BY data_pagamento ASC"
        ).fetchall()

    recebidos_hoje = 0.0
    recebidos_mes = 0.0
    recebidos_ano = 0.0
    recebidos_ano_ant = 0.0
    recebidos_12m = 0.0
    acumulados_total = 0.0
    anunciados_total = 0.0
    pendentes_total = 0.0
    recorrentes_total = 0.0
    extraordinarios_total = 0.0
    nao_ordinarios_total = 0.0
    sem_cambio_qtd = 0
    usou_simulacao_qtd = False
    estimado_ano = 0.0            # parte do recebido no ano contada com a quantidade de hoje (papel sem data no livro)
    estimados: set[str] = set()
    recebidos_12m_papel: dict[str, float] = {}
    recebidos_12m_carteira = 0.0  # só dos papéis que ainda estão na carteira: é o que entra no rendimento sobre o valor atual
    with conectar(db_path) as conn:
        no_livro = {str(r[0]).upper() for r in conn.execute("SELECT DISTINCT ticker FROM movimentacoes")}
    livros: dict[str, list[dict]] = {}
    fatores_qtd: dict[str, list] = {}
    bruto = {"ano": 0.0, "mes": 0.0, "12m": 0.0, "total": 0.0, "anunciados": 0.0}   # os mesmos recortes, antes do imposto

    por_empresa: dict[str, float] = {}
    por_setor: dict[str, float] = {}
    por_classe: dict[str, float] = {}
    por_mes: dict[str, float] = {}
    por_trimestre: dict[str, float] = {}
    por_ano: dict[str, float] = {}
    proximos = []
    pre: list[tuple] = []

    for r in rows:
        d = dict(r)
        tk = d["ticker"].upper()
        it = itens_map.get(tk)
        fora_da_carteira = it is None
        if fora_da_carteira:
            if tk not in no_livro:
                continue
            it = {}
        tp = d["tipo_evento"]
        d_pag = (d["data_pagamento"] or d["data_com"] or "")[:10]

        # Quantidade elegivel: prioriza movimentacoes reais; se ausente, sinaliza historico insuficiente
        estimado = False
        if tk in no_livro:   # sempre pelo livro: é a mesma conta do imposto
            if tk not in livros:
                livros[tk] = _livro_do_papel(tk, db_path)
            dc_, dx_ = (d.get("data_com") or "").strip()[:10], (d.get("data_ex") or "").strip()[:10]
            qtd_el = _quantidade_em(livros[tk], dc_, dx_)[0] if (dc_ or dx_) and livros[tk] else (d["quantidade_elegivel"] or 0.0)
        else:
            qtd_el = d["quantidade_elegivel"]
            if qtd_el is None:
                # estimativa com a posição de hoje, levada para a medida da época: quem tem 120 depois de uma bonificação
                # de 10% tinha 109 antes dela (a mesma conta do card da carteira, para as duas telas darem o mesmo valor)
                qtd_el = float(it.get("quantidade") or 0.0) / _fator_qtd_depois(tk, d.get("data_ex") or d.get("data_com") or "", fatores_qtd)
                usou_simulacao_qtd = True
                estimado = True

        if qtd_el <= 0:
            continue
        pre.append((d, tk, it, fora_da_carteira, tp, d_pag, qtd_el, estimado))

    # os 10% sobre dividendos dependem do total do mês na mesma empresa: soma tudo antes de calcular cada linha
    import bolsa_ajuste as ba
    acima = ba.dividendos_acima_do_limite(
        (tk, tp, d_pag, float(d["valor_por_ativo"] or 0) * q, ba.nao_e_empresa(tk) or (it.get("classe") or "") in ("fii", "etf", "exterior"),
         d.get("data_com"))
        for d, tk, it, _, tp, d_pag, q, _ in pre if (d["moeda"] or "BRL").upper() == "BRL")

    for d, tk, it, fora_da_carteira, tp, d_pag, qtd_el, estimado in pre:
        regra_antiga_jcp = tp == "jcp" and (d.get("regra_tributaria") or "") in ("", "BR_JCP_LEI_9249_15") and d_pag >= "2026-01-01"
        aliq = (float(d["aliquota_ir_pct"]) / 100.0) if d.get("aliquota_ir_pct") is not None and not regra_antiga_jcp else _aliquota_ir(
            tp, d["moeda"], data_evento=d_pag or d.get("data_com") or d.get("data_ex") or "",
            tipo_investidor=d.get("tipo_investidor") or "PF", jurisdicao=d.get("jurisdicao") or "BR",
        )
        if tp == "dividendo" and (d["moeda"] or "BRL").upper() == "BRL" and (d.get("regra_tributaria") or "").startswith(("BR_DIV_PF", "PADRAO", "BR_DIV_LEI")) or (
                tp == "dividendo" and (d["moeda"] or "BRL").upper() == "BRL" and not d.get("regra_tributaria")):
            # acima de R$ 50 mil no mês da mesma empresa (2026 em diante): 10% sobre o total; abaixo, isento
            aliq = 0.0 if (ba.nao_e_empresa(tk) or (it.get("classe") or "") in ("fii", "etf", "exterior")) else ba.ir_dividendo(tk, d_pag, acima, d.get("data_com"))
        bruto_orig = float(d["valor_por_ativo"]) * qtd_el
        liq_orig = bruto_orig * (1.0 - aliq)

        # Conversao cambial historica se em USD (sem usar dolar futuro!)
        if (d["moeda"] or "BRL").upper() == "USD":
            fx = _cambio_historico_em(d_pag, db_path=db_path)
            if fx is None:
                sem_cambio_qtd += 1
                continue
            val_brl = liq_orig * fx
            bruto_brl = bruto_orig * fx
        else:
            val_brl = liq_orig
            bruto_brl = bruto_orig

        # Amortizacao / bonificacao / restituicao de capital NAO entram como renda ordinaria
        if tp in TIPOS_NAO_ORDINARIA and tp != "distribuicao_extraordinaria":
            nao_ordinarios_total += val_brl
            continue

        # P0.4: NUNCA marcar como pago automaticamente so porque a data passou; exige PAGAMENTO_CONFIRMADO!
        st_pag = (d.get("status_pagamento") or "").upper()
        eh_pago_confirmado = (st_pag == "PAGAMENTO_CONFIRMADO") or (d["status"] == "PAGO" and bool(d.get("data_pagamento")))
        if eh_pago_confirmado:
            acumulados_total += val_brl
            bruto["total"] += bruto_brl
            bruto["mes"] += bruto_brl if d_pag.startswith(mes_s) else 0.0
            bruto["ano"] += bruto_brl if d_pag.startswith(ano_s) else 0.0
            bruto["12m"] += bruto_brl if d_pag >= d_12m else 0.0
            if d_pag == hoje_s:
                recebidos_hoje += val_brl
            if d_pag.startswith(mes_s):
                recebidos_mes += val_brl
            if d_pag.startswith(ano_s):
                recebidos_ano += val_brl
                if estimado:
                    estimado_ano += val_brl
                    estimados.add(tk)
            if d_pag.startswith(ano_ant_s):
                recebidos_ano_ant += val_brl
            if d_pag >= d_12m:
                recebidos_12m += val_brl
                if not fora_da_carteira:
                    recebidos_12m_carteira += val_brl
                    recebidos_12m_papel[tk] = recebidos_12m_papel.get(tk, 0.0) + val_brl

            if d["recorrencia"] == "EXTRAORDINARIO" or tp == "distribuicao_extraordinaria":
                extraordinarios_total += val_brl
            else:
                recorrentes_total += val_brl

            por_empresa[tk] = por_empresa.get(tk, 0.0) + val_brl
            st_nm = it.get("setor_nome") or it.get("setor") or ("Já vendidos" if fora_da_carteira else "Outros")
            por_setor[st_nm] = por_setor.get(st_nm, 0.0) + val_brl
            cl_nm = it.get("classe_rotulo") or it.get("classe") or "Já vendidos"
            por_classe[cl_nm] = por_classe.get(cl_nm, 0.0) + val_brl

            if len(d_pag) >= 7:
                ym = d_pag[:7]
                por_mes[ym] = por_mes.get(ym, 0.0) + val_brl
                m_num = int(d_pag[5:7])
                tri = f"{d_pag[:4]}-T{(m_num - 1) // 3 + 1}"
                por_trimestre[tri] = por_trimestre.get(tri, 0.0) + val_brl
                por_ano[d_pag[:4]] = por_ano.get(d_pag[:4], 0.0) + val_brl
        else:
            anunciados_total += val_brl
            bruto["anunciados"] += bruto_brl
            if d["status"] == "PENDENTE":
                pendentes_total += val_brl
            proximos.append({
                "id": d["id"],
                "ticker": tk,
                "tipo_evento": tp,
                "data_com": d["data_com"],
                "data_pagamento": d_pag,
                "valor_liquido_brl": round(val_brl, 2),
                "valor_bruto_brl": round(bruto_brl, 2),
                "imposto_brl": round(bruto_brl - val_brl, 2),
                "aliquota_ir_pct": round(aliq * 100.0, 2),
                "status": d["status"],
                "url_documento": d["url_documento"],
            })

    # rendimento da carteira de HOJE: as ações que você tem × o que cada uma pagou em 12 meses (a mesma conta da aba
    # Renda). Pelo recebido, quem comprou mês passado aparecia rendendo quase nada e a meta pedia um patrimônio gigante.
    # Papel sem série na memória da bolsa (exterior, por exemplo) segue pelo recebido.
    base_12m = recebidos_12m_carteira
    if db_path is None:
        try:
            import renda_carteira
            medidos = {i["ticker"]: float(i.get("renda_anual_atual") or 0.0) for i in renda_carteira.renda_da_carteira().get("itens") or []}
            base_12m = sum(medidos.values()) + sum(v for t, v in recebidos_12m_papel.items() if t not in medidos)
        except Exception:
            pass
    dy_cart = round((base_12m / total_atual) * 100.0, 2) if total_atual > 0 else None
    yoc_cart = round((base_12m / total_investido) * 100.0, 2) if total_investido > 0 else None
    cresc_anual = (
        round(((recebidos_ano / recebidos_ano_ant) - 1.0) * 100.0, 2)
        if recebidos_ano_ant > 0
        else None
    )
    media_mensal = round(recebidos_12m / 12.0, 2)
    media_anual = round(sum(por_ano.values()) / len(por_ano), 2) if por_ano else 0.0

    return {
        "modo_elegibilidade": "SIMULACAO_POSICAO_ATUAL" if usou_simulacao_qtd else "REAL_MOVIMENTACOES",
        "aviso_elegibilidade": (
            "Parte dos proventos usou posição atual por ausência de movimentações registradas — cadastre compras/vendas para apuração fiscal exata."
            if usou_simulacao_qtd
            else "Quantidades elegíveis calculadas estritamente pelas movimentações na data-com."
        ),
        "eventos_usd_sem_cambio_ignorados": sem_cambio_qtd,
        "estimado_posicao_atual": {"papeis": sorted(estimados), "recebidos_ano": round(estimado_ano, 2)},
        "indicadores": {
            "recebidos_hoje": round(recebidos_hoje, 2),
            "recebidos_mes": round(recebidos_mes, 2),
            "recebidos_ano": round(recebidos_ano, 2),
            "acumulados": round(acumulados_total, 2),
            "anunciados": round(anunciados_total, 2),
            "pendentes": round(pendentes_total, 2),
            "media_mensal_12m": media_mensal,
            "media_anual": media_anual,
            "dy_carteira_pct": dy_cart,
            "yoc_carteira_pct": yoc_cart,
            "crescimento_anual_pct": cresc_anual,
            "recorrentes": round(recorrentes_total, 2),
            "extraordinarios": round(extraordinarios_total, 2),
            "eventos_nao_ordinarios_separados": round(nao_ordinarios_total, 2),
            # sem imposto (bruto) e o imposto de renda retido: o valor de cima é o que cai na conta
            "recebidos_mes_bruto": round(bruto["mes"], 2), "recebidos_mes_ir": round(bruto["mes"] - recebidos_mes, 2),
            "recebidos_ano_bruto": round(bruto["ano"], 2), "recebidos_ano_ir": round(bruto["ano"] - recebidos_ano, 2),
            "recebidos_12m_bruto": round(bruto["12m"], 2), "recebidos_12m_ir": round(bruto["12m"] - recebidos_12m, 2),
            "acumulados_bruto": round(bruto["total"], 2), "acumulados_ir": round(bruto["total"] - acumulados_total, 2),
            "anunciados_bruto": round(bruto["anunciados"], 2), "anunciados_ir": round(bruto["anunciados"] - anunciados_total, 2),
        },
        "proximos_pagamentos": proximos[:20],
        "participacao": {
            "por_empresa": [{"chave": k, "valor": round(v, 2)} for k, v in sorted(por_empresa.items(), key=lambda x: x[1], reverse=True)],
            "por_setor": [{"chave": k, "valor": round(v, 2)} for k, v in sorted(por_setor.items(), key=lambda x: x[1], reverse=True)],
            "por_classe": [{"chave": k, "valor": round(v, 2)} for k, v in sorted(por_classe.items(), key=lambda x: x[1], reverse=True)],
        },
        "series": {
            "mensal": [{"periodo": k, "valor": round(v, 2)} for k, v in sorted(por_mes.items())[-24:]],
            "trimestral": [{"periodo": k, "valor": round(v, 2)} for k, v in sorted(por_trimestre.items())[-12:]],
            "anual": [{"periodo": k, "valor": round(v, 2)} for k, v in sorted(por_ano.items())],
        },
    }


# ============================================================================
# CALENDÁRIO DE PROVENTOS
# ============================================================================

def calendario_proventos(
    visao: str = "mensal",
    escopo: str = "carteira",
    tipo_evento: str = "",
    janela: str = "todos",
    db_path: str | None = None,
    mes: str = "",
) -> dict:
    hoje = date.today()
    hoje_s = hoje.strftime("%Y-%m-%d")
    if mes and len(mes) == 7:
        return _calendario_mes(mes, escopo, db_path)
    with conectar(db_path) as conn:
        tks_cart = {r["ticker"].upper() for r in conn.execute("SELECT DISTINCT ticker FROM ativos").fetchall()}
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM proventos WHERE status != 'CANCELADO' ORDER BY data_pagamento DESC, data_com DESC LIMIT 400"
            ).fetchall()
        ]

    filtrados = []
    for d in rows:
        if escopo == "carteira" and d["ticker"].upper() not in tks_cart:
            continue
        if tipo_evento and d["tipo_evento"] != tipo_evento:
            continue
        if janela == "datas_com" and (d["data_com"] or "") < hoje_s:
            continue
        if janela == "datas_ex" and (d["data_ex"] or "") < hoje_s:
            continue
        if janela == "pagamentos" and (d["data_pagamento"] or "") < hoje_s:
            continue
        filtrados.append(d)

    # Agrupamento conforme visao (diaria, semanal, mensal, anual, lista)
    grupos: dict[str, list[dict]] = {}
    for d in filtrados:
        dt_ref = (d["data_pagamento"] or d["data_com"] or hoje_s)[:10]
        if visao == "diaria":
            chave = dt_ref
        elif visao == "semanal":
            dt_obj = datetime.strptime(dt_ref, "%Y-%m-%d").date()
            iso_y, iso_w, _ = dt_obj.isocalendar()
            chave = f"{iso_y}-S{iso_w:02d}"
        elif visao == "anual":
            chave = dt_ref[:4]
        elif visao == "lista":
            chave = "cronologica"
        else:
            chave = dt_ref[:7]
        grupos.setdefault(chave, []).append(d)

    # Alertas locais de proximos 7 dias (data-com ou pagamento)
    d7 = (hoje + timedelta(days=7)).strftime("%Y-%m-%d")
    alertas_proximos = [
        {
            "ticker": d["ticker"],
            "evento": "Data-Com próxima" if hoje_s <= (d["data_com"] or "") <= d7 else "Pagamento próximo",
            "data_com": d["data_com"],
            "data_pagamento": d["data_pagamento"],
            "valor_por_ativo": d["valor_por_ativo"],
        }
        for d in filtrados
        if (hoje_s <= (d["data_com"] or "") <= d7) or (hoje_s <= (d["data_pagamento"] or "") <= d7)
    ]

    return {
        "visao": visao,
        "escopo": escopo,
        "total_eventos": len(filtrados),
        "grupos": [{"periodo": k, "eventos": v} for k, v in sorted(grupos.items(), reverse=True)],
        "alertas_proximos_7d": alertas_proximos[:20],
    }


# ============================================================================
# FÓRMULAS & RADAR DE OPORTUNIDADES DE DIVIDENDOS
# ============================================================================

def _calendario_mes(mes: str, escopo: str, db_path: str | None = None) -> dict:
    """Eventos de um mês para a grade do calendário. escopo=carteira lê os proventos da carteira;
    escopo=bolsa lê a memória da bolsa inteira (Fundamentus: data-com e pagamento publicados)."""
    ini, fim = f"{mes}-01", f"{mes}-31"
    hoje_s = date.today().isoformat()
    eventos: list[dict] = []
    if escopo == "bolsa":
        try:
            import bolsa_historica as bh
            bc = sqlite3.connect(bh.caminho_banco())
            bc.row_factory = sqlite3.Row
            a, b = int(ini.replace("-", "")), int(fim.replace("-", ""))
            linhas = bc.execute(
                "SELECT ticker, tipo, data_com, data_ex, data_pagamento, valor FROM evento WHERE fonte='fundamentus' AND valor > 0 "
                "AND tipo IN ('dividendo','jcp','rendimento') AND ((data_com BETWEEN ? AND ?) OR (data_pagamento BETWEEN ? AND ?))",
                (a, b, a, b),
            ).fetchall()
            bc.close()
        except Exception:
            linhas = []
        for e in linhas:
            d_pag = _iso_int(e["data_pagamento"])
            eventos.append({
                "ticker": e["ticker"], "tipo_evento": "rendimento_fii" if e["tipo"] == "rendimento" else e["tipo"],
                "data_com": _iso_int(e["data_com"]), "data_ex": _iso_int(e["data_ex"]), "data_pagamento": d_pag,
                "valor_por_ativo": float(e["valor"]), "valor_liquido": None, "quantidade_elegivel": None,
                "status_pagamento": "PAGAMENTO_CONFIRMADO" if d_pag and d_pag <= hoje_s else "PAGAMENTO_ANUNCIADO",
                "fonte": "Fundamentus",
            })
    else:
        with conectar(db_path) as conn:
            tks = {r["ticker"].upper() for r in conn.execute("SELECT DISTINCT ticker FROM ativos").fetchall()}
            rows = conn.execute(
                "SELECT * FROM proventos WHERE status != 'CANCELADO' AND ((data_com BETWEEN ? AND ?) OR (data_pagamento BETWEEN ? AND ?) "
                "OR (data_com IS NULL AND data_pagamento IS NULL AND data_ex BETWEEN ? AND ?))",
                (ini, fim, ini, fim, ini, fim),
            ).fetchall()
        for r in rows:
            d = dict(r)
            if d["ticker"].upper() in tks:
                eventos.append({k: d.get(k) for k in ("ticker", "tipo_evento", "data_com", "data_ex", "data_pagamento",
                                                      "valor_por_ativo", "valor_liquido", "quantidade_elegivel",
                                                      "status_pagamento", "fonte")})
    eventos.sort(key=lambda e: (e.get("data_pagamento") or e.get("data_com") or e.get("data_ex") or "", e["ticker"]))
    return {"ok": True, "mes": mes, "escopo": escopo, "total_eventos": len(eventos), "eventos": eventos}


def calcular_metricas_dividendos(
    dpa_12m: float | None,
    preco_atual: float | None,
    custo_aquisicao: float | None = None,
    dividendos_totais: float | None = None,
    lucro_liquido: float | None = None,
    fcf: float | None = None,
    dpa_inicial: float | None = None,
    dpa_final: float | None = None,
    anos_cagr: int = 0,
    taxa_bazin: float = 0.06,
) -> dict:
    """Fórmulas obrigatórias de dividendos com guarda rigorosa contra denominadores nulos/negativos."""
    dy = round((dpa_12m / preco_atual) * 100.0, 2) if (dpa_12m is not None and dpa_12m >= 0 and preco_atual and preco_atual > 0) else None
    yoc = round((dpa_12m / custo_aquisicao) * 100.0, 2) if (dpa_12m is not None and dpa_12m >= 0 and custo_aquisicao and custo_aquisicao > 0) else None

    # Payout: se lucro <= 0, nao calcula percentual enganoso!
    if dividendos_totais is not None and lucro_liquido is not None:
        if lucro_liquido <= 0:
            payout, payout_status = None, "LUCRO_NEGATIVO_OU_NULO"
        else:
            payout, payout_status = round((abs(dividendos_totais) / lucro_liquido) * 100.0, 2), "CALCULADO"
    else:
        payout, payout_status = None, "INDISPONIVEL"

    # Cash Payout: se FCF <= 0, sinaliza explicitamente!
    if dividendos_totais is not None and fcf is not None:
        if fcf <= 0:
            cash_payout, cash_payout_status = None, "FCF_NEGATIVO_OU_NULO"
        else:
            cash_payout, cash_payout_status = round((abs(dividendos_totais) / fcf) * 100.0, 2), "CALCULADO"
    else:
        cash_payout, cash_payout_status = None, "INDISPONIVEL"

    # CAGR de dividendos
    if dpa_inicial and dpa_inicial > 0 and dpa_final and dpa_final > 0 and anos_cagr > 0:
        cagr_div = round((((dpa_final / dpa_inicial) ** (1.0 / anos_cagr)) - 1.0) * 100.0, 2)
    else:
        cagr_div = None

    # Preco-teto de Bazin configuravel
    preco_teto = round(dpa_12m / taxa_bazin, 2) if (dpa_12m is not None and dpa_12m > 0 and taxa_bazin > 0) else None
    margem_bazin = round(((preco_teto - preco_atual) / preco_teto) * 100.0, 2) if (preco_teto and preco_teto > 0 and preco_atual and preco_atual > 0) else None

    return {
        "dy_pct": dy,
        "yoc_pct": yoc,
        "payout_pct": payout,
        "payout_status": payout_status,
        "cash_payout_pct": cash_payout,
        "cash_payout_status": cash_payout_status,
        "cagr_dividendos_pct": cagr_div,
        "taxa_bazin_pct": round(taxa_bazin * 100.0, 2),
        "preco_teto_bazin": preco_teto,
        "margem_bazin_pct": margem_bazin,
    }


def atualizar_cache_radar_dividendos(
    lote: int = 15,
    classes: list[str] | None = None,
    forcar: bool = False,
    buscar_externo: bool = True,
    db_path: str | None = None,
) -> dict:
    """Coleta progressiva e cache do universo B3 de dividendos (Ações, FIIs, Fiagros e outros) desacoplado da carteira."""
    cls_set = {c.strip().lower() for c in (classes or []) if c.strip()}
    universo = [u for u in UNIVERSO_B3_DIVIDENDOS if not cls_set or u["classe"] in cls_set]
    now = agora_iso()

    with conectar(db_path) as conn:
        cache_atual = {
            r["ticker"].upper(): dict(r)
            for r in conn.execute("SELECT ticker, status, atualizado_em FROM radar_dividendos_cache").fetchall()
        }
        fund_map = {
            r["ticker"].upper(): dict(r)
            for r in conn.execute("SELECT * FROM fundamentos").fetchall()
        }
        px_map = {
            r["ticker"].upper(): float(r["fechamento"])
            for r in conn.execute(
                """
                SELECT p.ticker, p.fechamento FROM precos_historicos p
                INNER JOIN (SELECT ticker, MAX(data) AS md FROM precos_historicos GROUP BY ticker) m
                ON p.ticker = m.ticker AND p.data = m.md
                """
            ).fetchall()
        }
        d12 = (date.today() - timedelta(days=365)).strftime("%Y-%m-%d")
        div12_map = {
            r["ticker"].upper(): float(r["soma"])
            for r in conn.execute(
                "SELECT UPPER(ticker) AS ticker, SUM(valor) AS soma FROM eventos_corporativos WHERE tipo IN ('dividendo', 'jcp') AND valor > 0 AND data >= ? GROUP BY UPPER(ticker)",
                (d12,),
            ).fetchall()
        }

    pendentes = []
    for u in universo:
        tk = u["ticker"].upper()
        c_row = cache_atual.get(tk)
        if forcar or not c_row or c_row["status"] == "PENDENTE":
            pendentes.append(u)

    processados = 0
    validos = 0
    indisponiveis = 0
    for u in pendentes[: max(1, int(lote))]:
        tk = u["ticker"].upper()
        f_row = fund_map.get(tk) or {}
        demo = carregar_demonstracao(tk, db_path=db_path)
        ext = demo.get("extras") or {}
        t0 = demo.get("ttm") or {}
        preco = f_row.get("preco") or ext.get("close") or px_map.get(tk)
        dy = ext.get("dy_pct")
        dpa = div12_map.get(tk)
        fonte = "sqlite_local"

        # Se faltar preco ou DY no SQLite local e coleta externa estiver ativa, consulta Yahoo Finance (.SA)
        if buscar_externo and (preco is None or (dy is None and dpa is None)):
            try:
                from coletor import buscar_cotacao_yahoo_com_dividendos
                y_info = buscar_cotacao_yahoo_com_dividendos(tk)
                if y_info:
                    if preco is None and y_info.get("preco"):
                        preco = float(y_info["preco"])
                    if dpa is None and y_info.get("dpa_12m") is not None:
                        dpa = float(y_info["dpa_12m"])
                    fonte = "yahoo_b3"
            except Exception:
                pass

        if dpa is None and preco and dy is not None:
            dpa = preco * dy / 100.0
        if dy is None and preco and preco > 0 and dpa is not None:
            dy = round((dpa / preco) * 100.0, 2)

        m = calcular_metricas_dividendos(
            dpa_12m=dpa, preco_atual=preco,
            dividendos_totais=t0.get("dividendos_pagos"),
            lucro_liquido=t0.get("lucro_liquido"),
            fcf=ext.get("fcf"),
            taxa_bazin=0.06,
        )
        ident = identificar_ativo(tk, nome=u["nome"], classe=u["classe"], setor_informado=u["setor_nome"])
        pio = avaliar_piotroski(tk, demo, ident)
        st = "VALIDO" if (preco is not None and preco > 0 and (m["dy_pct"] is not None or dpa is not None)) else "INDISPONIVEL"
        payload = {
            "ticker": tk,
            "nome": u["nome"],
            "classe": u["classe"],
            "setor_nome": u["setor_nome"],
            "preco": round(float(preco), 2) if preco else None,
            "dpa_12m": round(float(dpa), 4) if dpa is not None else None,
            "dy_12m": m["dy_pct"],
            "payout": m["payout_pct"],
            "cash_payout": m["cash_payout_pct"],
            "roe": f_row.get("roe") if f_row.get("roe") is not None else ext.get("roe"),
            "roic": f_row.get("roic") if f_row.get("roic") is not None else ext.get("roic"),
            "pl": f_row.get("pl") if f_row.get("pl") is not None else ext.get("pl"),
            "pvp": f_row.get("pvp") if f_row.get("pvp") is not None else ext.get("pvp"),
            "margem_liquida": ext.get("margem_liquida"),
            "fcf": ext.get("fcf"),
            "preco_teto_bazin": m["preco_teto_bazin"],
            "margem_bazin_pct": m["margem_bazin_pct"],
            "graham_margem_pct": f_row.get("graham_margem_pct"),
            "piotroski": pio.get("pontos"),
            "status_dados": st,
            "fonte": fonte,
        }
        with conectar(db_path) as conn:
            conn.execute(
                """
                INSERT INTO radar_dividendos_cache (ticker, nome, classe, setor_nome, dados_json, status, fonte, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    nome = excluded.nome, classe = excluded.classe, setor_nome = excluded.setor_nome,
                    dados_json = excluded.dados_json, status = excluded.status, fonte = excluded.fonte,
                    atualizado_em = excluded.atualizado_em
                """,
                (tk, u["nome"], u["classe"], u["setor_nome"], json.dumps(payload, ensure_ascii=False), st, fonte, now),
            )
        processados += 1
        if st == "VALIDO":
            validos += 1
        else:
            indisponiveis += 1

    return {
        "ok": True,
        "total_universo": len(universo),
        "processados_lote": processados,
        "validos_lote": validos,
        "indisponiveis_lote": indisponiveis,
        "restantes": max(0, len(pendentes) - processados),
    }


def radar_dividendos(
    ranking: str = "dy_12m",
    filtros: dict | None = None,
    taxa_bazin: float = 0.06,
    universo_override: list[dict] | None = None,
    db_path: str | None = None,
) -> dict:
    """Scanner completo de dividendos desacoplado da carteira pessoal sobre o universo B3 (Ações, FIIs, Fiagros, outros)."""
    f = filtros or {}
    classe_filtro = (f.get("classe") or "").strip().lower()
    setor_filtro = (f.get("setor") or "").strip().lower()

    if universo_override is not None:
        base = list(universo_override)
        total_universo = len(base)
        processados = len(base)
        validos = sum(1 for x in base if x.get("dy_12m") is not None or x.get("preco") is not None)
        indisponiveis = total_universo - validos
        pendentes = 0
        por_classe_cov = {}
        for x in base:
            cl = (x.get("classe") or "acao_br").lower()
            por_classe_cov[cl] = por_classe_cov.get(cl, 0) + 1
    else:
        # Universo B3 dinamico da memoria de mercado (desacoplado de `ativos`!); fallback para catalogo base se ainda nao sincronizou
        with conectar(db_path) as conn:
            ma_rows = conn.execute("SELECT ticker, nome_comercial, classe, setor FROM mercado_ativos").fetchall()
            cache_rows = {
                r["ticker"].upper(): dict(r)
                for r in conn.execute("SELECT * FROM radar_dividendos_cache").fetchall()
            }
            fund_rows = {
                r["ticker"].upper(): dict(r)
                for r in conn.execute("SELECT * FROM fundamentos").fetchall()
            }
        if ma_rows:
            uni_map: dict[str, dict] = {
                r["ticker"].upper(): {
                    "ticker": r["ticker"].upper(),
                    "nome": r["nome_comercial"] or r["ticker"].upper(),
                    "classe": r["classe"] or "acao_br",
                    "setor_nome": r["setor"] or "Geral",
                }
                for r in ma_rows
            }
        else:
            uni_map = {u["ticker"].upper(): dict(u) for u in UNIVERSO_B3_DIVIDENDOS}
        for tk, fr in fund_rows.items():
            if tk not in uni_map:
                ident = identificar_ativo(tk)
                uni_map[tk] = {"ticker": tk, "nome": tk, "classe": ident["classe"], "setor_nome": ident["setor_nome"]}

        universo_lista = [u for u in uni_map.values() if not classe_filtro or u["classe"] == classe_filtro]
        total_universo = len(universo_lista)
        processados = 0
        validos = 0
        indisponiveis = 0
        pendentes = 0
        por_classe_cov = {"acao_br": 0, "fii": 0, "fiagro": 0, "outros": 0}
        base = []

        for u in universo_lista:
            tk = u["ticker"].upper()
            cl = u["classe"]
            por_classe_cov[cl] = por_classe_cov.get(cl, 0) + 1
            c_row = cache_rows.get(tk)
            if c_row:
                item = json.loads(c_row["dados_json"] or "{}")
                item["ticker"] = tk
                item.setdefault("nome", u["nome"])
                item.setdefault("classe", cl)
                item.setdefault("setor_nome", u["setor_nome"])
                # Recalcula preco-teto Bazin com a taxa_bazin solicitada
                dpa = item.get("dpa_12m")
                px = item.get("preco")
                if dpa is None and px and item.get("dy_12m") is not None:
                    dpa = px * float(item["dy_12m"]) / 100.0
                if dpa is not None and dpa > 0 and taxa_bazin > 0:
                    pt = round(dpa / taxa_bazin, 2)
                    item["preco_teto_bazin"] = pt
                    item["margem_bazin_pct"] = round(((pt - px) / pt) * 100.0, 2) if (px and px > 0 and pt > 0) else None
                processados += 1
                if c_row["status"] == "VALIDO":
                    validos += 1
                else:
                    indisponiveis += 1
                base.append(item)
            elif tk in fund_rows:
                fr = fund_rows[tk]
                demo = carregar_demonstracao(tk, db_path=db_path)
                ext = demo.get("extras") or {}
                t0 = demo.get("ttm") or {}
                preco = fr.get("preco") or ext.get("close")
                dy = ext.get("dy_pct")
                dpa = (preco * dy / 100.0) if (preco and dy is not None) else None
                m = calcular_metricas_dividendos(
                    dpa_12m=dpa, preco_atual=preco,
                    dividendos_totais=t0.get("dividendos_pagos"),
                    lucro_liquido=t0.get("lucro_liquido"),
                    fcf=ext.get("fcf"),
                    taxa_bazin=taxa_bazin,
                )
                ident = identificar_ativo(tk, nome=u["nome"], classe=cl, setor_informado=u["setor_nome"])
                pio = avaliar_piotroski(tk, demo, ident)
                st_d = "VALIDO" if (preco and m["dy_pct"] is not None) else "INDISPONIVEL"
                processados += 1
                if st_d == "VALIDO":
                    validos += 1
                else:
                    indisponiveis += 1
                base.append({
                    "ticker": tk, "nome": u["nome"], "classe": cl, "setor_nome": u["setor_nome"],
                    "preco": preco, "dpa_12m": dpa, "dy_12m": m["dy_pct"], "payout": m["payout_pct"],
                    "cash_payout": m["cash_payout_pct"], "roe": fr.get("roe"), "roic": fr.get("roic"),
                    "pl": fr.get("pl"), "pvp": fr.get("pvp"), "margem_liquida": ext.get("margem_liquida"),
                    "fcf": ext.get("fcf"), "preco_teto_bazin": m["preco_teto_bazin"],
                    "margem_bazin_pct": m["margem_bazin_pct"], "graham_margem_pct": fr.get("graham_margem_pct"),
                    "piotroski": pio.get("pontos"), "status_dados": st_d, "fonte": "fundamentos_local",
                })
            else:
                pendentes += 1
                base.append({
                    "ticker": tk, "nome": u["nome"], "classe": cl, "setor_nome": u["setor_nome"],
                    "preco": None, "dy_12m": None, "payout": None, "cash_payout": None,
                    "roe": None, "roic": None, "pl": None, "pvp": None, "margem_liquida": None,
                    "fcf": None, "preco_teto_bazin": None, "margem_bazin_pct": None,
                    "graham_margem_pct": None, "piotroski": None, "status_dados": "PENDENTE_COLETA", "fonte": "catalogo_b3",
                })

    # Plausibilidade: DY de 12 meses muito acima do que a classe costuma pagar quase sempre é dado
    # quebrado (cota antiga, grupamento não aplicado, valor em centavos) ou provento extraordinário.
    # Não some da lista: vira "CONFERIR", sai de "Apenas válidos" e vai para o fim do ranking.
    for it in base:
        dy_v = it.get("dy_12m")
        if it.get("status_dados") == "VALIDO" and dy_v is not None:
            cl_it = (it.get("classe") or "").lower()
            teto = 25.0 if cl_it == "acao_br" else (20.0 if cl_it in ("fii", "fiagro", "fi_infra") else 15.0)
            if float(dy_v) > teto:
                it["status_dados"] = "CONFERIR"
                it["motivo_status"] = f"DY de {float(dy_v):.1f}% em 12 meses passa do teto de {teto:.0f}% para a classe: provento extraordinário ou erro de fonte"
                validos -= 1

    # Aplica filtros combinaveis
    def _ok(it: dict) -> bool:
        if classe_filtro and (it.get("classe") or "").lower() != classe_filtro:
            return False
        if setor_filtro and setor_filtro not in (it.get("setor_nome") or "").lower():
            return False
        if f.get("apenas_validos") and it.get("status_dados") != "VALIDO":
            return False
        for campo, min_k, max_k in (
            ("dy_12m", "dy_min", "dy_max"),
            ("payout", "payout_min", "payout_max"),
            ("cash_payout", "cash_payout_min", "cash_payout_max"),
            ("roe", "roe_min", "roe_max"),
            ("roic", "roic_min", "roic_max"),
            ("pl", "pl_min", "pl_max"),
            ("pvp", "pvp_min", "pvp_max"),
            ("margem_liquida", "margem_liq_min", None),
            ("piotroski", "piotroski_min", None),
            ("graham_margem_pct", "graham_min", None),
        ):
            v = it.get(campo)
            if min_k and f.get(min_k) not in (None, ""):
                if v is None or float(v) < float(f[min_k]):
                    return False
            if max_k and f.get(max_k) not in (None, ""):
                if v is None or float(v) > float(f[max_k]):
                    return False
        if f.get("fcf_positivo") and (it.get("fcf") is None or float(it["fcf"]) <= 0):
            return False
        if f.get("abaixo_preco_teto") and (it.get("margem_bazin_pct") is None or float(it["margem_bazin_pct"]) <= 0):
            return False
        return True

    filtrados = [x for x in base if _ok(x)]
    chave_ord = {
        "dy_12m": lambda x: (x.get("dy_12m") is not None, x.get("dy_12m") or -999),
        "desconto_bazin": lambda x: (x.get("margem_bazin_pct") is not None, x.get("margem_bazin_pct") or -999),
        "menor_payout": lambda x: (x.get("payout") is not None and x.get("payout") > 0, -(x.get("payout") or 9999)),
        "cobertura_caixa": lambda x: (x.get("cash_payout") is not None and x.get("cash_payout") > 0, -(x.get("cash_payout") or 9999)),
        "maior_roe": lambda x: (x.get("roe") is not None, x.get("roe") or -999),
        "maior_piotroski": lambda x: (x.get("piotroski") is not None, x.get("piotroski") or -999),
        "menor_pl": lambda x: (x.get("pl") is not None and x.get("pl") > 0, -(x.get("pl") or 9999)),
        "menor_pvp": lambda x: (x.get("pvp") is not None and x.get("pvp") > 0, -(x.get("pvp") or 9999)),
    }.get(ranking, lambda x: (x.get("dy_12m") is not None, x.get("dy_12m") or -999))
    filtrados.sort(key=lambda x: (x.get("status_dados") == "VALIDO", chave_ord(x)), reverse=True)

    return {
        "ranking": ranking,
        "rankings_disponiveis": ["dy_12m", "desconto_bazin", "menor_payout", "cobertura_caixa", "maior_roe", "maior_piotroski", "menor_pl", "menor_pvp"],
        "taxa_bazin_pct": round(taxa_bazin * 100.0, 2),
        "desacoplado_da_carteira": True,
        "cobertura_universo": {
            "total_universo": total_universo,
            "processados": processados,
            "validos": validos,
            "conferir": sum(1 for x in base if x.get("status_dados") == "CONFERIR"),
            "indisponiveis": indisponiveis,
            "pendentes": pendentes,
            "por_classe": por_classe_cov,
        },
        "total_analisados": total_universo,
        "total_filtrados": len(filtrados),
        "itens": filtrados,
    }


def salvar_filtro_dividendos(nome: str, criterios: dict, db_path: str | None = None) -> dict:
    now = agora_iso()
    with conectar(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO filtros_salvos (modulo, nome, criterios_json, criado_em, atualizado_em) VALUES ('dividendos', ?, ?, ?, ?)",
            (nome.strip(), json.dumps(criterios, ensure_ascii=False), now, now),
        )
    return {"ok": True, "id": cur.lastrowid, "nome": nome.strip()}


def listar_filtros_salvos(modulo: str = "", db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        if modulo:
            rows = conn.execute("SELECT * FROM filtros_salvos WHERE modulo = ? ORDER BY id DESC", (modulo,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM filtros_salvos ORDER BY id DESC").fetchall()
    return [{**dict(r), "criterios": json.loads(r["criterios_json"] or "{}")} for r in rows]


def excluir_filtro_salvo(filtro_id: int, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        cur = conn.execute("DELETE FROM filtros_salvos WHERE id = ?", (int(filtro_id),))
    return {"ok": cur.rowcount > 0, "id": int(filtro_id)}


# ============================================================================
# DETECTOR DE DIVIDEND TRAP (14 CRITÉRIOS ADAPTADOS POR CLASSE)
# ============================================================================

def detectar_dividend_trap(
    ticker: str,
    classe: str = "acao_br",
    setor: str = "",
    dados_override: dict | None = None,
    db_path: str | None = None,
) -> dict:
    """Avalia os 14 critérios de sustentabilidade de dividendos sem usar métricas industriais em bancos/FIIs."""
    tk = ticker.strip().upper()
    ident = identificar_ativo(tk, classe=classe, setor_informado=setor)
    eh_banco = ident["setor_id"] in ("bancos", "seguradoras")
    eh_fii = classe == "fii" or ident["setor_id"] in ("fii_papel_credito", "fii_tijolo")
    eh_commodity = ident["setor_id"] in ("petroleo_gas", "mineracao_siderurgia", "papel_celulose", "agronegocio")

    if dados_override is not None:
        d = dict(dados_override)
    else:
        demo = carregar_demonstracao(tk, db_path=db_path)
        ext = demo.get("extras") or {}
        t0 = demo.get("ttm") or {}
        anuais = [a for a in (demo.get("anteriores") or []) if a.get("tipo_periodo") == "anual"]
        anuais.sort(key=lambda x: str(x.get("periodo") or ""), reverse=True)
        pio = avaliar_piotroski(tk, demo, ident)
        div_pag = abs(t0["dividendos_pagos"]) if t0.get("dividendos_pagos") is not None else None
        ll = t0.get("lucro_liquido")
        fcf = ext.get("fcf")

        # P0.9 (V3.2): calcula todos os indicadores historicos reais a partir do SQLite (sem False/None artificiais)
        with conectar(db_path) as conn:
            # 1) Queda de cotacao em 12m (precos_historicos ou mercado_cotacoes.perf_1a)
            d12 = (date.today() - timedelta(days=365)).strftime("%Y-%m-%d")
            px_rows = conn.execute(
                "SELECT data, fechamento FROM precos_historicos WHERE UPPER(ticker) = ? AND data >= ? ORDER BY data ASC",
                (tk, d12),
            ).fetchall()
            if len(px_rows) >= 20 and float(px_rows[0]["fechamento"]) > 0:
                queda_12m = round(((float(px_rows[-1]["fechamento"]) / float(px_rows[0]["fechamento"])) - 1.0) * 100.0, 2)
            else:
                mc_row = conn.execute(
                    "SELECT perf_1a FROM mercado_cotacoes WHERE ticker = ? ORDER BY data_ref DESC LIMIT 1",
                    (tk,),
                ).fetchone()
                queda_12m = float(mc_row["perf_1a"]) if (mc_row and mc_row["perf_1a"] is not None) else None

            # 2) DY historico calculado com serie historica (mercado_dividendos_historicos ou eventos/precos anuais)
            mdh_rows = conn.execute(
                "SELECT dy_12m FROM mercado_dividendos_historicos WHERE ticker = ? AND dy_12m IS NOT NULL ORDER BY data_ref DESC LIMIT 12",
                (tk,),
            ).fetchall()
            if len(mdh_rows) >= 2:
                dy_hist = round(sum(float(r["dy_12m"]) for r in mdh_rows) / len(mdh_rows), 2)
            else:
                ev_anuais = conn.execute(
                    """
                    SELECT substr(data, 1, 4) AS ano, SUM(valor) AS soma_dpa
                    FROM eventos_corporativos
                    WHERE UPPER(ticker) = ? AND tipo IN ('dividendo', 'jcp') AND valor > 0
                    GROUP BY substr(data, 1, 4) ORDER BY ano DESC LIMIT 5
                    """,
                    (tk,),
                ).fetchall()
                dys_calc = []
                for ea in ev_anuais:
                    p_ano = conn.execute(
                        "SELECT AVG(fechamento) AS pm FROM precos_historicos WHERE UPPER(ticker) = ? AND substr(data, 1, 4) = ?",
                        (tk, ea["ano"]),
                    ).fetchone()
                    if p_ano and p_ano["pm"] and float(p_ano["pm"]) > 0:
                        dys_calc.append((float(ea["soma_dpa"]) / float(p_ano["pm"])) * 100.0)
                dy_hist = round(sum(dys_calc) / len(dys_calc), 2) if len(dys_calc) >= 2 else None

            # 3) Proventos extraordinarios (apenas ultimos 12 meses!) e calculo proporcional real de DY recorrente
            provs_12m = conn.execute(
                """
                SELECT tipo_evento, recorrencia, valor_por_ativo,
                       COALESCE(data_pagamento, data_ex, data_com, data_referencia) AS dt_ev
                FROM proventos
                WHERE UPPER(ticker) = ? AND status != 'CANCELADO'
                  AND COALESCE(data_pagamento, data_ex, data_com, data_referencia) >= ?
                """,
                (tk, d12),
            ).fetchall()
            soma_ord_12m = 0.0
            soma_ext_12m = 0.0
            if provs_12m:
                for pr in provs_12m:
                    v_p = max(0.0, float(pr["valor_por_ativo"] or 0.0))
                    eh_ext = (pr["recorrencia"] == "EXTRAORDINARIO" or pr["tipo_evento"] == "distribuicao_extraordinaria")
                    if eh_ext:
                        soma_ext_12m += v_p
                    elif pr["tipo_evento"] in TIPOS_RENDA_ORDINARIA:
                        soma_ord_12m += v_p
                tem_ext = soma_ext_12m > 0.0
            else:
                tem_ext = None

            ev_anos = conn.execute(
                """
                SELECT substr(data, 1, 4) AS ano, SUM(valor) AS tot
                FROM eventos_corporativos
                WHERE UPPER(ticker) = ? AND tipo IN ('dividendo', 'jcp') AND valor > 0
                GROUP BY substr(data, 1, 4) ORDER BY ano DESC LIMIT 3
                """,
                (tk,),
            ).fetchall()
            if len(ev_anos) >= 3:
                red_consec = (float(ev_anos[0]["tot"]) < float(ev_anos[1]["tot"]) < float(ev_anos[2]["tot"]))
            else:
                red_consec = None

            # Fallback de dy_divulgado pela memoria de mercado se demonstracao nao tiver extras
            dy_div = ext.get("dy_pct")
            if dy_div is None:
                mf_r = conn.execute("SELECT dy_pct FROM mercado_fundamentos_historicos WHERE ticker = ? ORDER BY data_ref DESC LIMIT 1", (tk,)).fetchone()
                if mf_r and mf_r["dy_pct"] is not None:
                    dy_div = float(mf_r["dy_pct"])

        # 4) Margem operacional/liquida caiu entre os 2 ultimos exercicios anuais
        margem_caiu = None
        if len(anuais) >= 2:
            r0, r1 = anuais[0].get("receita"), anuais[1].get("receita")
            e0, e1 = anuais[0].get("ebit"), anuais[1].get("ebit")
            l0, l1 = anuais[0].get("lucro_liquido"), anuais[1].get("lucro_liquido")
            if r0 and r1 and r0 > 0 and r1 > 0 and e0 is not None and e1 is not None:
                margem_caiu = ((e0 / r0) - (e1 / r1)) < -0.01
            elif r0 and r1 and r0 > 0 and r1 > 0 and l0 is not None and l1 is not None:
                margem_caiu = ((l0 / r0) - (l1 / r1)) < -0.01

        # 5) Venda de ativos financiando dividendos (FCO insuficiente + retracao de ativo total > 10%)
        venda_ativos = None
        if not eh_banco and len(anuais) >= 2 and anuais[0].get("ativo_total") and anuais[1].get("ativo_total") and anuais[0].get("fco") is not None and div_pag is not None:
            encolheu_ativo = (float(anuais[0]["ativo_total"]) / float(anuais[1]["ativo_total"]) - 1.0) < -0.10
            venda_ativos = bool(encolheu_ativo and float(anuais[0]["fco"]) < div_pag)
        elif not eh_banco and t0.get("fco") is not None and div_pag is not None and float(t0["fco"]) >= div_pag:
            venda_ativos = False

        # 6) Receita / lucro nao recorrente (lucro liquido > 1.35x EBIT em empresa nao financeira)
        rec_nao_rec = None
        if not eh_banco and t0.get("lucro_liquido") is not None and t0.get("ebit") is not None and float(t0["ebit"]) > 0:
            rec_nao_rec = float(t0["lucro_liquido"]) > float(t0["ebit"]) * 1.35

        # Memória da bolsa (proventos completos e na base de ações de hoje) manda na recorrência quando cobre o ativo
        anos_prov = None
        if db_path is None:
            try:
                import bolsa_ajuste
                mem = bolsa_ajuste.renda_por_ano(tk)
                if mem.get("ok") and bolsa_ajuste.tem_proventos(mem.get("cobertura") or {}):
                    completos = [a for a in mem["anos"] if not a["parcial"]]
                    anos_prov = len(completos)
                    if len(completos) >= 3:
                        red_consec = completos[-1]["valor"] < completos[-2]["valor"] < completos[-3]["valor"]
            except Exception:
                pass

        d = {
            "anos_proventos": anos_prov,
            "dy_divulgado": dy_div,
            "dy_historico": dy_hist,
            "queda_cotacao_12m_pct": queda_12m,
            "payout_pct": (div_pag / ll * 100.0) if (div_pag is not None and ll and ll > 0) else None,
            "lucro_negativo": (ll is not None and ll <= 0),
            "fcf": fcf,
            "div_pagos": div_pag,
            "divida_cresceu": (
                anuais[0].get("divida_total") > anuais[1].get("divida_total")
                if (len(anuais) >= 2 and anuais[0].get("divida_total") and anuais[1].get("divida_total"))
                else None
            ),
            "ebit_caiu": (
                anuais[0].get("ebit") < anuais[1].get("ebit")
                if (len(anuais) >= 2 and anuais[0].get("ebit") is not None and anuais[1].get("ebit") is not None)
                else None
            ),
            "margem_caiu": margem_caiu,
            "tem_extraordinario": tem_ext,
            "soma_ord_12m": soma_ord_12m,
            "soma_ext_12m": soma_ext_12m,
            "venda_ativos_financiando": venda_ativos,
            "reducao_consecutiva_proventos": red_consec,
            "receita_nao_recorrente": rec_nao_rec,
            "piotroski_pontos": pio.get("pontos"),
            "piotroski_avaliados": pio.get("avaliados"),
            "anos_historico": len(anuais),
        }

    favoraveis, riscos, indisponiveis = [], [], []

    # 1) DY elevado por queda abrupta da cotacao
    if d.get("queda_cotacao_12m_pct") is not None and d.get("dy_divulgado") is not None:
        if d["queda_cotacao_12m_pct"] <= -35.0 and d["dy_divulgado"] >= 10.0:
            riscos.append(f"DY elevado ({d['dy_divulgado']:.1f}%) acompanhado de queda severa da cotação ({d['queda_cotacao_12m_pct']:.1f}%).")
        else:
            favoraveis.append("DY não decorre de colapso abrupto recente na cotação.")
    else:
        indisponiveis.append("Variação de cotação 12m para testar distorção de DY.")

    # 2) Payout > 100% ou lucro negativo
    if d.get("lucro_negativo"):
        riscos.append("Empresa com prejuízo (lucro líquido negativo ou nulo) distribuindo/reportando DY.")
    elif d.get("payout_pct") is not None:
        lim_p = 100.0 if not eh_fii else 105.0
        if d["payout_pct"] > lim_p:
            riscos.append(f"Payout ({d['payout_pct']:.1f}%) superior ao lucro recorrente.")
        else:
            favoraveis.append(f"Payout sustentável ({d['payout_pct']:.1f}%).")
    else:
        indisponiveis.append("Payout contábil.")

    # 3) Distribuicao > FCF (APENAS nao-financeiros / nao-FIIs!)
    if eh_banco or eh_fii:
        indisponiveis.append("Cash Payout industrial (FCF) não aplicável a bancos/FIIs.")
    elif d.get("fcf") is not None and d.get("div_pagos") is not None:
        if d["fcf"] <= 0 or d["div_pagos"] > d["fcf"]:
            riscos.append("Distribuições superiores ao Fluxo de Caixa Livre (FCF insuficiente ou negativo).")
        else:
            favoraveis.append("Dividendos cobertos pelo Fluxo de Caixa Livre.")
    else:
        indisponiveis.append("Fluxo de Caixa Livre vs dividendos pagos.")

    # 4) Crescimento persistente da divida (exclui bancos)
    if not eh_banco:
        if d.get("divida_cresceu") is True:
            riscos.append("Crescimento da dívida total entre os últimos exercícios.")
        elif d.get("divida_cresceu") is False:
            favoraveis.append("Dívida total estável ou em redução.")
        else:
            indisponiveis.append("Comparação interanual de endividamento.")

    # 5) Deterioracao do lucro operacional (EBIT)
    if d.get("ebit_caiu") is True:
        riscos.append("Queda do lucro operacional (EBIT) no comparativo interanual.")
    elif d.get("ebit_caiu") is False:
        favoraveis.append("Lucro operacional (EBIT) estável ou em expansão.")
    else:
        indisponiveis.append("Comparação interanual de EBIT.")

    # 6) Reducao de margens
    if d.get("margem_caiu") is True:
        riscos.append("Redução consecutiva de margens operacionais/líquidas.")
    elif d.get("margem_caiu") is False:
        favoraveis.append("Margens preservadas.")
    else:
        indisponiveis.append("Histórico plurianual de margens.")

    # 7) Dividendos extraordinarios
    if d.get("tem_extraordinario"):
        riscos.append("DY inclui pagamentos extraordinários não recorrentes.")

    # 8, 9, 10) Venda de ativos, reducao consecutiva de proventos, receitas nao recorrentes
    if d.get("venda_ativos_financiando"):
        riscos.append("Indício de venda de ativos financiando distribuições.")
    if d.get("reducao_consecutiva_proventos"):
        riscos.append("Redução consecutiva nos proventos por ação/cota.")
    if d.get("receita_nao_recorrente"):
        riscos.append("Dependência de receitas não recorrentes.")

    # 12) Piotroski
    if d.get("piotroski_pontos") is not None and (d.get("piotroski_avaliados") or 0) >= 4:
        ratio = d["piotroski_pontos"] / d["piotroski_avaliados"]
        if ratio < 0.45:
            riscos.append(f"Deterioração fundamentalista no Piotroski ({d['piotroski_pontos']}/{d['piotroski_avaliados']}).")
        else:
            favoraveis.append(f"Piotroski saudável ({d['piotroski_pontos']}/{d['piotroski_avaliados']}).")
    else:
        indisponiveis.append("Piotroski com histórico contábil suficiente.")

    # 13) Concentracao em commodities (ciclicidade)
    if eh_commodity:
        riscos.append(f"Setor cíclico de commodities ({ident['setor_nome']}): dividendos oscilam fortemente com o ciclo.")

    # 14) Historico insuficiente
    if (d.get("anos_historico") or 0) < 2:
        if (d.get("anos_proventos") or 0) >= 2:
            riscos.append(f"Demonstrações contábeis com menos de 2 exercícios: dá pra ver {d['anos_proventos']} anos de proventos, mas não o lucro que os sustenta.")
        else:
            riscos.append("Histórico contábil/proventos insuficiente (< 2 exercícios) para validar recorrência do DY.")

    dy_div = d.get("dy_divulgado")
    soma_ord = float(d.get("soma_ord_12m") or 0.0)
    soma_ext = float(d.get("soma_ext_12m") or 0.0)
    if dy_div is not None and d.get("tem_extraordinario"):
        tot_12m = soma_ord + soma_ext
        if tot_12m > 0:
            dy_rec = round(float(dy_div) * (soma_ord / tot_12m), 2)
        elif d.get("dy_historico") is not None and float(d["dy_historico"]) < float(dy_div):
            dy_rec = round(float(d["dy_historico"]), 2)
        else:
            dy_rec = None
    else:
        dy_rec = dy_div

    nivel = "ALTO_RISCO" if len(riscos) >= 3 else ("ATENCAO" if len(riscos) >= 1 else "BAIXO_RISCO_OBSERVADO")
    return {
        "ticker": tk,
        "classe_adaptada": "BANCO_SEGURADORA" if eh_banco else ("FII_FIAGRO" if eh_fii else "EMPRESA_NAO_FINANCEIRA"),
        "nivel_risco": nivel,
        "dy_divulgado": dy_div,
        "dy_historico": d.get("dy_historico"),
        "dy_recorrente_estimado": dy_rec,
        "pagamentos_extraordinarios": bool(d.get("tem_extraordinario")),
        "evidencias_favoraveis": favoraveis,
        "evidencias_risco": riscos,
        "dados_indisponiveis": indisponiveis,
    }


# ============================================================================
# SIMULADOR DE REINVESTIMENTO DE DIVIDENDOS
# ============================================================================

def simular_reinvestimento(params: dict, db_path: str | None = None) -> dict:
    """Compara cenários de reinvestimento (0%, parcial, 100%, com aportes) claramente rotulados como hipotéticos."""
    cap_ini = float(params.get("capital_inicial") or 10000.0)
    preco_ini = float(params.get("preco_inicial") or 20.0)
    qtd_ini = float(params.get("quantidade_inicial") or (cap_ini / preco_ini if preco_ini > 0 else 0.0))
    aporte_mensal = float(params.get("aporte_mensal") or 500.0)
    dy_anual = float(params.get("dy_anual_pct") or 8.0) / 100.0
    reinv_pct = max(0.0, min(100.0, float(params.get("reinvestimento_pct") if params.get("reinvestimento_pct") is not None else 100.0))) / 100.0
    cresc_div = float(params.get("crescimento_div_aa_pct") or 5.0) / 100.0
    var_cot = float(params.get("variacao_cotacao_aa_pct") or 4.0) / 100.0
    inflacao = float(params.get("inflacao_aa_pct") or 4.5) / 100.0
    custo_pct = float(params.get("custo_pct") or 0.05) / 100.0
    ir_pct = float(params.get("tributacao_pct") or 0.0) / 100.0
    anos = max(1, min(40, int(params.get("prazo_anos") or 10)))
    fracionario = bool(params.get("fracionario", True))

    def _rodar(pct_reinv: float, com_aporte: bool) -> dict:
        qtd = qtd_ini
        px = preco_ini
        caixa_div = 0.0
        div_acum = 0.0
        inv_total = qtd_ini * preco_ini
        curva = []
        for ano in range(1, anos + 1):
            dpa_ano = (preco_ini * dy_anual) * ((1.0 + cresc_div) ** (ano - 1))
            px = preco_ini * ((1.0 + var_cot) ** ano)
            # 12 ciclos mensais
            renda_ano = 0.0
            for _ in range(12):
                div_mes = qtd * (dpa_ano / 12.0) * (1.0 - ir_pct)
                renda_ano += div_mes
                div_acum += div_mes
                verba_reinv = div_mes * pct_reinv
                caixa_div += div_mes * (1.0 - pct_reinv)
                if com_aporte and aporte_mensal > 0:
                    verba_reinv += aporte_mensal
                    inv_total += aporte_mensal
                verba_liq = verba_reinv * (1.0 - custo_pct)
                if px > 0 and verba_liq > 0:
                    novas = (verba_liq / px) if fracionario else math.floor(verba_liq / px)
                    sobra = verba_liq - novas * px
                    qtd += novas
                    caixa_div += sobra
            patr = qtd * px + caixa_div
            fator_inf = (1.0 + inflacao) ** ano
            curva.append({
                "ano": ano,
                "quantidade": round(qtd, 4),
                "investido": round(inv_total, 2),
                "patrimonio_nominal": round(patr, 2),
                "patrimonio_real": round(patr / fator_inf, 2),
                "renda_anual": round(renda_ano, 2),
                "renda_mensal_media": round(renda_ano / 12.0, 2),
                "dividendos_acumulados": round(div_acum, 2),
            })
        return {"resumo_final": curva[-1], "curva": curva}

    return {
        "tipo": "SIMULACAO_HIPOTETICA",
        "aviso": "Projeção matemática hipotética baseada nos parâmetros configurados — não constitui garantia de retorno futuro.",
        "cenarios": {
            "sem_reinvestimento": _rodar(0.0, False),
            "reinvestimento_parcial": _rodar(reinv_pct, False),
            "reinvestimento_integral": _rodar(1.0, False),
            "reinvestimento_com_aportes": _rodar(1.0, True),
            # comparação justa, com os mesmos aportes: o plano da pessoa (reinveste o % informado) × gastar tudo
            "seu_plano": _rodar(reinv_pct, True),
            "gastando_com_aportes": _rodar(0.0, True),
        },
        "premissas": {
            "capital_inicial": cap_ini, "aporte_mensal": aporte_mensal, "dy_anual_pct": round(dy_anual * 100, 4),
            "reinvestimento_pct": round(reinv_pct * 100, 2), "crescimento_div_aa_pct": round(cresc_div * 100, 4),
            "variacao_cotacao_aa_pct": round(var_cot * 100, 4), "inflacao_aa_pct": round(inflacao * 100, 4),
            "custo_pct": round(custo_pct * 100, 4), "tributacao_pct": round(ir_pct * 100, 4), "prazo_anos": anos,
        },
    }
