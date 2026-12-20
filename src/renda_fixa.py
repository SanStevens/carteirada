"""Motor matemático de Renda Fixa — Carteirada V2.0.

Implementa:
- Contagem de dias úteis (convenção ANBIMA 252 DU/ano, com Carnaval, Sexta-feira Santa e Corpus Christi).
- Marcação na curva para SELIC, CDI (% CDI), IPCA+ e Prefixado.
- Valor presente de fluxos (bullet ou cupons semestrais).
- Duration de Macaulay, Duration Modificada e Convexidade.
- Reprecificação completa e aproximação Duration+Convexidade em choques de juros.
- Regra rigorosa: pós-fixados (SELIC/CDI) têm duration ~0; aumento de +2 p.p. na Selic
  NÃO gera valorização imediata de +2%, apenas altera o carrego futuro.
"""
from datetime import date, datetime, timedelta

# Feriados nacionais fixos (mes, dia)
FERIADOS_FIXOS = {
    (1, 1),   # Confraternizacao Universal
    (4, 21),  # Tiradentes
    (5, 1),   # Dia do Trabalho
    (9, 7),   # Independencia
    (10, 12), # Nossa Sra Aparecida
    (11, 2),  # Finados
    (11, 15), # Proclamacao da Republica
    (11, 20), # Consciencia Negra
    (12, 25), # Natal
}


def _parse_date(s: str | date | None) -> date | None:
    if not s:
        return None
    if isinstance(s, date):
        return s
    txt = str(s).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
    return None


_FERIADOS_ANO: dict[int, set] = {}


def feriados_nacionais(ano: int) -> set:
    """Feriados bancários nacionais (calendário da ANBIMA, base dos 252 dias úteis da renda fixa): os fixos mais Carnaval
    (segunda e terça), Sexta-feira Santa e Corpus Christi. Consciência Negra é nacional desde 2024. Véspera de Natal e
    último dia do ano fecham a bolsa, mas não os bancos: o CDI corre."""
    if ano not in _FERIADOS_ANO:
        from opcoes import _pascoa
        p = _pascoa(ano)
        fixos = {date(ano, m, d) for m, d in FERIADOS_FIXOS if (m, d) != (11, 20) or ano >= 2024}
        _FERIADOS_ANO[ano] = fixos | {p - timedelta(days=48), p - timedelta(days=47), p - timedelta(days=2), p + timedelta(days=60)}
    return _FERIADOS_ANO[ano]


def dia_util(d: date) -> bool:
    return d.weekday() < 5 and d not in feriados_nacionais(d.year)


def dias_uteis_entre(d_ini: date, d_fim: date) -> int:
    """Dias úteis depois de `d_ini` até `d_fim` (inclusive), no calendário da ANBIMA."""
    if d_fim <= d_ini:
        return 0
    du = 0
    cur = d_ini + timedelta(days=1)
    while cur <= d_fim:
        du += dia_util(cur)
        cur += timedelta(days=1)
    return du


def _dias_de_juro(d_apl: date, hoje: date) -> list[date]:
    """Dias úteis cuja taxa rende o dinheiro entre a aplicação e hoje: a taxa de um dia remunera daquele dia para o
    próximo, então entra o dia da aplicação e não entra o de hoje (que nem foi publicado ainda)."""
    out, cur = [], d_apl
    while cur < hoje:
        if dia_util(cur):
            out.append(cur)
        cur += timedelta(days=1)
    return out


def _acumular_diario(rows, dias: list[date], fator_do_dia) -> tuple[float, int, int]:
    """Aplica a taxa diária publicada de cada dia; dia ainda sem taxa publicada (os últimos, o BC publica no dia
    seguinte) repete a última conhecida. Devolve (fator, dias observados, dias estimados)."""
    mapa = {str(r["data"])[:10]: float(r["valor"]) for r in rows}
    fator, obs, est, ultimo = 1.0, 0, 0, None
    for d in dias:
        v = mapa.get(d.isoformat())
        if v is None:
            if ultimo is None:
                continue
            v, est = ultimo, est + 1
        else:
            obs += 1
        ultimo = v
        fator *= fator_do_dia(v)
    return fator, obs, est


def calcular_taxa_efetiva_aa(
    indexador: str,
    taxa_anual: float,
    selic_aa: float,
    ipca_12m: float,
) -> tuple[float, str]:
    """Retorna (taxa_efetiva_decimal, descricao_formula)."""
    idx = (indexador or "PRE").strip().upper()
    taxa = float(taxa_anual or 0.0)
    cdi_aa = max(0.0, selic_aa - 0.10)

    if idx == "SELIC":
        # (1 + selic) * (1 + spread) - 1
        r = (1.0 + selic_aa / 100.0) * (1.0 + taxa / 100.0) - 1.0
        return r, f"(1 + Selic {selic_aa:.2f}%) × (1 + {taxa:.2f}%) - 1"
    if idx == "CDI":
        # Se taxa > 20, trata como % do CDI (ex: 110 -> 110% do CDI); senao CDI + taxa
        if taxa > 20.0:
            r = (cdi_aa / 100.0) * (taxa / 100.0)
            return r, f"{taxa:.1f}% do CDI ({cdi_aa:.2f}% a.a.)"
        r = (1.0 + cdi_aa / 100.0) * (1.0 + taxa / 100.0) - 1.0
        return r, f"CDI ({cdi_aa:.2f}%) + {taxa:.2f}% a.a."
    if idx == "IPCA":
        r = (1.0 + ipca_12m / 100.0) * (1.0 + taxa / 100.0) - 1.0
        return r, f"(1 + IPCA {ipca_12m:.2f}%) × (1 + {taxa:.2f}%) - 1"
    # Prefixado
    r = taxa / 100.0
    return r, f"Prefixado {taxa:.2f}% a.a."


def marcar_na_curva_por_competencia(
    capital_investido: float,
    indexador: str,
    taxa_anual: float,
    data_aplicacao: str,
    data_ref: date | None = None,
    db_path: str | None = None,
) -> dict | None:
    """Acumula renda fixa usando as taxas históricas REAIS por competência em `macro_historico`.

    - SELIC: usa `selic_diaria` (SGS 11, % a.d.) ou `selic` (SGS 432, % a.a. / 252 DU) por dia útil.
    - CDI: usa `cdi_diario` (SGS 12, % a.d.) × (% CDI / 100) ou `selic` - 0,10% por dia útil.
    - IPCA: usa `ipca_mensal` (SGS 433, % a.m.) por competência mensal × (1 + taxa_real)^(du/252).
    Retorna None se não houver série histórica no banco (evitando fingir taxa observada).
    """
    from db import conectar

    idx = (indexador or "PRE").strip().upper()
    if idx == "PRE":
        return None
    d_apl = _parse_date(data_aplicacao)
    hoje = data_ref or date.today()
    if not d_apl or d_apl >= hoje:
        return None
    d_ini_s = d_apl.strftime("%Y-%m-%d")
    d_fim_s = hoje.strftime("%Y-%m-%d")
    taxa = float(taxa_anual or 0.0)

    with conectar(db_path) as conn:
        if idx == "SELIC":
            rows = conn.execute(
                "SELECT data, valor FROM macro_historico WHERE chave = 'selic_diaria' AND data >= ? AND data < ? ORDER BY data ASC",
                (d_ini_s, d_fim_s),
            ).fetchall()
            if rows:
                spread_dia = (1.0 + taxa / 100.0) ** (1.0 / 252.0)
                fator, obs, est = _acumular_diario(rows, _dias_de_juro(d_apl, hoje), lambda v: (1.0 + v / 100.0) * spread_dia)
                return {
                    "valor_curva": round(capital_investido * fator, 2),
                    "dias_uteis_observados": obs,
                    "status": "OBSERVADO",
                    "nota": f"Acumulado por competência com {obs} taxas diárias reais da Selic (BCB SGS 11)"
                            + (f" e {est} dia(s) ainda sem taxa publicada, pela última conhecida." if est else "."),
                }
            # Fallback para selic meta diaria (SGS 432)
            rows_m = conn.execute(
                "SELECT data, valor FROM macro_historico WHERE chave = 'selic' AND data >= ? AND data <= ? ORDER BY data ASC",
                (d_ini_s, d_fim_s),
            ).fetchall()
            if rows_m:
                mapa = {r["data"]: float(r["valor"]) for r in rows_m}
                fator = 1.0
                ultimo_v = float(rows_m[0]["valor"])
                du = 0
                for cur in _dias_de_juro(d_apl, hoje):
                    ds = cur.strftime("%Y-%m-%d")
                    if ds in mapa:
                        ultimo_v = mapa[ds]
                    taxa_aa = (1.0 + ultimo_v / 100.0) * (1.0 + taxa / 100.0) - 1.0
                    fator *= (1.0 + max(-0.99, taxa_aa)) ** (1.0 / 252.0)
                    du += 1
                if du > 0:
                    return {
                        "valor_curva": round(capital_investido * fator, 2),
                        "dias_uteis_observados": du,
                        "status": "CALCULADO",
                        "nota": f"Acumulado por competência em {du} DU usando série histórica da Selic Meta (BCB SGS 432).",
                    }

        elif idx == "CDI":
            rows = conn.execute(
                "SELECT data, valor FROM macro_historico WHERE chave = 'cdi_diario' AND data >= ? AND data < ? ORDER BY data ASC",
                (d_ini_s, d_fim_s),
            ).fetchall()
            if rows:
                pct_cdi = (taxa / 100.0) if taxa > 20.0 else 1.0
                spread_dia = 1.0 if taxa > 20.0 else ((1.0 + taxa / 100.0) ** (1.0 / 252.0))
                fator, obs, est = _acumular_diario(rows, _dias_de_juro(d_apl, hoje), lambda v: (1.0 + (v / 100.0) * pct_cdi) * spread_dia)
                return {
                    "valor_curva": round(capital_investido * fator, 2),
                    "dias_uteis_observados": obs,
                    "status": "OBSERVADO",
                    "nota": f"Acumulado por competência com {obs} taxas diárias reais do CDI (BCB SGS 12)"
                            + (f" e {est} dia(s) ainda sem taxa publicada, pela última conhecida." if est else "."),
                }

        elif idx == "IPCA":
            d_ini_mes = d_apl.strftime("%Y-%m-01")
            rows = conn.execute(
                "SELECT data, valor FROM macro_historico WHERE chave = 'ipca_mensal' AND data >= ? AND data <= ? ORDER BY data ASC",
                (d_ini_mes, d_fim_s),
            ).fetchall()
            if rows:
                # cada mês entra na proporção dos dias úteis em que o dinheiro esteve aplicado nele (aplicou no dia 28,
                # leva só o fim do mês); mês ainda sem IPCA publicado usa o último conhecido, na mesma proporção
                mapa = {str(r["data"])[:7]: float(r["valor"]) for r in rows}
                fator_inf, ultimo, est = 1.0, float(rows[0]["valor"]), 0
                m = date(d_apl.year, d_apl.month, 1)
                while m <= hoje:
                    prox = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
                    du_mes = dias_uteis_entre(m - timedelta(days=1), prox - timedelta(days=1))
                    ini, fim = max(m, d_apl), min(prox, hoje)
                    du_aplicado = len(_dias_de_juro(ini, fim)) if fim > ini else 0
                    v = mapa.get(m.strftime("%Y-%m"))
                    if v is None:
                        v, est = ultimo, est + 1
                    ultimo = v
                    if du_mes and du_aplicado:
                        fator_inf *= (1.0 + v / 100.0) ** (du_aplicado / du_mes)
                    m = prox
                du = dias_uteis_entre(d_apl, hoje)
                fator_real = (1.0 + taxa / 100.0) ** (du / 252.0)
                return {
                    "valor_curva": round(capital_investido * fator_inf * fator_real, 2),
                    "dias_uteis_observados": du,
                    "status": "CALCULADO",
                    "nota": f"Acumulado com {len(rows)} meses reais de IPCA (BCB SGS 433), pro rata pelos dias úteis"
                            + (f", {est} mês(es) ainda sem IPCA publicado pelo último conhecido," if est else "")
                            + f" + juro real {taxa:.2f}% a.a.",
                }
    return None


def avaliar_renda_fixa(
    capital_investido: float,
    indexador: str,
    taxa_anual: float,
    selic_aa: float,
    ipca_12m: float,
    data_aplicacao: str = "",
    data_vencimento: str = "",
    cupom_anual: float = 0.0,
    frequencia_cupom: int = 0,
    data_ref: date | None = None,
    db_path: str | None = None,
) -> dict:
    """Calcula marcação na curva + Duration de Macaulay + Duration Modificada + Convexidade.

    Se `data_aplicacao` não for informada, não inventa rendimento passado: mantém
    valor na curva igual ao capital investido e sinaliza `status='APROXIMADO'` com aviso.
    """
    hoje = data_ref or date.today()
    idx = (indexador or "PRE").strip().upper()
    taxa_dec, formula_taxa = calcular_taxa_efetiva_aa(idx, taxa_anual, selic_aa, ipca_12m)

    d_apl = _parse_date(data_aplicacao)
    d_venc = _parse_date(data_vencimento)

    # 1) Marcacao na curva desde a aplicacao (prioriza serie historica real por competencia!)
    if d_apl and d_apl < hoje:
        du_corridos = dias_uteis_entre(d_apl, hoje)
        comp = marcar_na_curva_por_competencia(
            capital_investido, idx, taxa_anual, data_aplicacao, data_ref=hoje, db_path=db_path
        )
        if comp is not None:
            valor_curva = comp["valor_curva"]
            status_curva = comp["status"]
            nota_curva = comp["nota"]
        else:
            fator_curva = (1.0 + max(-0.99, taxa_dec)) ** (du_corridos / 252.0)
            valor_curva = capital_investido * fator_curva
            status_curva = "CALCULADO" if idx == "PRE" else "ESTIMADO"
            nota_curva = (
                f"Capitalizado por {du_corridos} dias úteis (base 252 DU/ano) a {taxa_dec * 100:.2f}% a.a."
                + (" (série histórica por competência indisponível; taxa atual usada como estimativa)." if idx != "PRE" else ".")
            )
    else:
        du_corridos = 0
        fator_curva = 1.0
        valor_curva = capital_investido
        status_curva = "APROXIMADO"
        nota_curva = "Sem data de aplicação informada: mantido capital investido (informe data de aplicação para acúmulo na curva)."

    # 2) Prazo restante e Duration / Convexidade
    if d_venc and d_venc > hoje:
        du_restantes = dias_uteis_entre(hoje, d_venc)
        anos_restantes = du_restantes / 252.0
    else:
        du_restantes = 0
        anos_restantes = 0.0

    # Para pos-fixados (SELIC / CDI), o cupom se ajusta diariamente a taxa -> duration ~ 0
    if idx in ("SELIC", "CDI"):
        dur_mac = round(min(0.05, anos_restantes), 4) if anos_restantes > 0 else 0.0
        dur_mod = dur_mac
        convexidade = 0.0
        y_base = taxa_dec
    elif anos_restantes > 0:
        # Fluxos futuros (bullet ou com cupons periodicos)
        y_base = (taxa_anual / 100.0) if idx == "IPCA" else taxa_dec
        freq = int(frequencia_cupom or 0)
        cupom = float(cupom_anual or 0.0) / 100.0
        fluxos = []  # lista de (t_anos, cf)
        if freq > 0 and cupom > 0:
            n_pag = max(1, int(round(anos_restantes * freq)))
            cf_cupom = valor_curva * ((1.0 + cupom) ** (1.0 / freq) - 1.0)
            for k in range(1, n_pag + 1):
                t_k = anos_restantes * (k / n_pag)
                cf = cf_cupom + (valor_curva if k == n_pag else 0.0)
                fluxos.append((t_k, cf))
        else:
            # Titulo bullet (Tesouro Prefixado, IPCA+ Principal, CDB)
            vf = valor_curva * ((1.0 + max(-0.99, y_base)) ** anos_restantes)
            fluxos.append((anos_restantes, vf))

        pv_total = 0.0
        soma_t_pv = 0.0
        soma_conv = 0.0
        for t_k, cf in fluxos:
            desc = (1.0 + max(-0.99, y_base)) ** t_k
            pv = cf / desc
            pv_total += pv
            soma_t_pv += t_k * pv
            soma_conv += t_k * (t_k + 1.0) * pv

        if pv_total > 0:
            dur_mac = soma_t_pv / pv_total
            dur_mod = dur_mac / (1.0 + max(-0.99, y_base))
            convexidade = soma_conv / (pv_total * ((1.0 + max(-0.99, y_base)) ** 2))
        else:
            dur_mac = dur_mod = convexidade = 0.0
    else:
        # Sem vencimento informado para IPCA/PRE: marca duration como indisponivel (None)
        dur_mac = dur_mod = convexidade = None
        y_base = taxa_dec

    return {
        "indexador": idx,
        "taxa_efetiva_aa": round(taxa_dec * 100.0, 2),
        "formula_taxa": formula_taxa,
        "dias_uteis_corridos": du_corridos,
        "dias_uteis_restantes": du_restantes,
        "anos_restantes": round(anos_restantes, 2),
        "valor_curva": round(valor_curva, 2),
        "rendimento_curva_rs": round(valor_curva - capital_investido, 2),
        "rendimento_curva_pct": round(((valor_curva / capital_investido) - 1.0) * 100.0, 2) if capital_investido > 0 else 0.0,
        "duration_macaulay": round(dur_mac, 3) if dur_mac is not None else None,
        "duration_modificada": round(dur_mod, 3) if dur_mod is not None else None,
        "convexidade": round(convexidade, 3) if convexidade is not None else None,
        "y_base": y_base,
        "status": status_curva,
        "nota": nota_curva,
    }


def simular_choque_juros_rf(
    valor_atual: float,
    indexador: str,
    delta_juros_pp: float,
    duration_modificada: float | None = None,
    convexidade: float | None = None,
    anos_restantes: float = 0.0,
    y_base: float = 0.10,
) -> dict:
    """Calcula impacto de um choque paralelo de juros (em pontos percentuais, ex: +2.0 = +200 bps).

    - SELIC / CDI: impacto imediato na marcação a mercado ≈ 0% (duration ~ 0);
      retorna `efeito_carrego_anual_pp` separado para jamais confundir alta de taxa
      com valorização imediata.
    - PRE / IPCA+: usa reprecificação completa para bullet quando `anos_restantes > 0`
      e fornece também a aproximação Taylor 2ª ordem (-D_mod * dy + 0.5 * C * dy^2).
    """
    idx = (indexador or "PRE").strip().upper()
    dy = float(delta_juros_pp) / 100.0

    if abs(dy) < 1e-12:
        return {
            "impacto_mtm_pct": 0.0,
            "impacto_mtm_rs": 0.0,
            "efeito_carrego_anual_pp": 0.0,
            "metodo": "choque_nulo",
            "explicacao": "Choque de juros igual a zero: sem impacto.",
        }

    if idx in ("SELIC", "CDI"):
        return {
            "impacto_mtm_pct": 0.0,
            "impacto_mtm_rs": 0.0,
            "efeito_carrego_anual_pp": round(delta_juros_pp, 2),
            "metodo": "pos_fixado_duration_zero",
            "explicacao": (
                f"Título pós-fixado ({idx}) tem duration próxima de zero: choque de {delta_juros_pp:+.2f} p.p. "
                f"não gera ganho/perda imediata de marcação a mercado, mas altera o carrego futuro em {delta_juros_pp:+.2f} p.p. a.a."
            ),
        }

    # Para IPCA+, um choque de juros nominais normalmente transmite parte (~60%) para juro real;
    # se o choque for direto na taxa real, o caller pode passar delta_juros_pp ja ajustado.
    dy_efetivo = dy * 0.65 if idx == "IPCA" else dy

    # Reprecificacao completa (bullet) quando prazo conhecido
    if anos_restantes and anos_restantes > 0:
        fator_antigo = (1.0 + max(-0.95, y_base)) ** anos_restantes
        fator_novo = (1.0 + max(-0.95, y_base + dy_efetivo)) ** anos_restantes
        # PV_novo / PV_antigo = fator_antigo / fator_novo
        mtm_dec = (fator_antigo / fator_novo) - 1.0
        mtm_dec = max(-0.95, min(2.0, mtm_dec))
        metodo = "reprecificacao_completa_bullet"
        formula = f"((1+{y_base:.4f})^{anos_restantes:.2f} / (1+{y_base + dy_efetivo:.4f})^{anos_restantes:.2f}) - 1"
    elif duration_modificada is not None:
        c = convexidade or 0.0
        mtm_dec = -duration_modificada * dy_efetivo + 0.5 * c * (dy_efetivo ** 2)
        mtm_dec = max(-0.95, min(2.0, mtm_dec))
        metodo = "duration_modificada_convexidade"
        formula = f"-{duration_modificada:.2f}×({dy_efetivo:+.4f}) + 0.5×{c:.2f}×({dy_efetivo:+.4f})²"
    else:
        # Sem vencimento informado: usa duration conservadora declarada explicitamente como APROXIMADO
        d_est = 4.5 if idx == "IPCA" else 2.5
        mtm_dec = -d_est * dy_efetivo
        metodo = "duration_estimada_sem_vencimento"
        formula = f"-{d_est:.1f}×({dy_efetivo:+.4f}) [vencimento não informado]"

    return {
        "impacto_mtm_pct": round(mtm_dec * 100.0, 2),
        "impacto_mtm_rs": round(valor_atual * mtm_dec, 2),
        "efeito_carrego_anual_pp": 0.0,
        "metodo": metodo,
        "formula": formula,
        "explicacao": f"Marcação a mercado ({metodo}): {mtm_dec * 100:+.2f}% para choque de {delta_juros_pp:+.2f} p.p.",
    }


# ---------------------------------------------------------------- imposto de renda e IOF (pessoa física)

# IOF regressivo sobre o rendimento de resgate antes de 30 dias corridos (Decreto 6.306/2007, anexo): % do dia 1 ao 29
IOF_REGRESSIVO = (96, 93, 90, 86, 83, 80, 76, 73, 70, 66, 63, 60, 56, 53, 50, 46, 43, 40, 36, 33, 30, 26, 23, 20, 16, 13, 10, 6, 3)

import re as _re

# isentos de IR para pessoa física: LCI, LCA, LCD, LIG, CRI, CRA, CPR, debênture incentivada
# (Lei 12.431/2011) e poupança. "LCI" só como palavra, para não casar com nomes que contêm as letras.
_ISENTO = _re.compile(r"\b(LCI|LCA|LCD|LIG|CRI|CRA|CPR|POUPAN[CÇ]A|INCENTIVAD[AO]|DEB(\.|ENTURE)?\s*INC(ENT)?)\b", _re.I)


def isento_de_ir(*textos: str) -> bool:
    return any(_ISENTO.search(str(t or "")) for t in textos)


def aliquota_ir_regressiva(dias_corridos: int) -> float:
    """Tabela regressiva da renda fixa (Lei 11.033/2004, art. 1º) pelos dias corridos desde a aplicação."""
    if dias_corridos <= 180:
        return 0.225
    if dias_corridos <= 360:
        return 0.20
    if dias_corridos <= 720:
        return 0.175
    return 0.15


def imposto_no_resgate(ganho: float, dias_corridos: int, isento: bool = False) -> dict:
    """IOF e IR que sairiam se resgatasse hoje. IOF primeiro (sobre o rendimento, até o 29º dia); IR sobre o rendimento
    que sobra. Isentos de IR ainda pagam IOF antes de 30 dias (LCI e LCA têm carência de 90 dias, então não chega a ter)."""
    ganho = max(0.0, float(ganho or 0.0))
    d = max(0, int(dias_corridos or 0))
    iof_pct = IOF_REGRESSIVO[d - 1] if 1 <= d <= 29 else (100 if d == 0 else 0)
    iof = ganho * iof_pct / 100.0
    aliq = 0.0 if isento else aliquota_ir_regressiva(d)
    ir = (ganho - iof) * aliq
    return {"iof_rs": round(iof, 2), "iof_pct": iof_pct, "ir_rs": round(ir, 2), "aliquota_ir_pct": round(aliq * 100, 1),
            "isento_ir": bool(isento), "dias_corridos": d}
