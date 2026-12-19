"""Simulador de Esforço × Tempo × Retorno e Horas Operacionais — Carteirada V3.3 (E6).

Fórmulas financeiras exatas:
- Taxa mensal efetiva: `i = (1 + r)^(1/12) - 1` (r = taxa anual em decimal).
- Valor futuro em `n` meses:
  - Quando `i == 0`: `VF = C + n * A`
  - Quando `i != 0`: `VF = C * (1 + i)^n + A * (((1 + i)^n - 1) / i)`
- Tempo até a meta `M`:
  - Se `C >= M`: `0` meses (meta já atingida)
  - Se `i == 0`: `ceil((M - C) / A)` se `A > 0`, senão impossível
  - Se `i != 0`: usa fórmula fechada com `ceil` e verifica `n - 1` para garantir menor inteiro com `VF(n) >= M`
- Comparação nominal vs real: taxa real via equação de Fisher `r_real = (1 + r_nom) / (1 + inf) - 1`.
- Horas operacionais vs benchmark investível: usa exatamente os mesmos fluxos de caixa para calcular excesso de retorno em R$ e R$/hora.
"""
import math
from datetime import date, timedelta

from db import conectar


def taxa_mensal_efetiva(taxa_anual_pct: float) -> float:
    """Converte taxa anual (%) em taxa mensal efetiva `i = (1 + r)^(1/12) - 1`."""
    r = float(taxa_anual_pct or 0.0) / 100.0
    if r <= -1.0:
        raise ValueError("Taxa anual deve ser maior que -100%.")
    if abs(r) < 1e-12:
        return 0.0
    return (1.0 + r) ** (1.0 / 12.0) - 1.0


def taxa_real_anual(taxa_nominal_pct: float, inflacao_anual_pct: float) -> float:
    """Equação de Fisher: `(1 + r_nom) / (1 + inf) - 1` em percentual."""
    rn = float(taxa_nominal_pct or 0.0) / 100.0
    inf = float(inflacao_anual_pct or 0.0) / 100.0
    if inf <= -1.0:
        return float(taxa_nominal_pct or 0.0)
    return (((1.0 + rn) / (1.0 + inf)) - 1.0) * 100.0


def valor_futuro(
    capital_inicial: float,
    aporte_mensal: float,
    taxa_anual_pct: float,
    meses: int,
) -> float:
    """Calcula VF exato para `n` meses com capitalização mensal efetiva."""
    c = float(capital_inicial or 0.0)
    a = float(aporte_mensal or 0.0)
    n = max(0, int(meses or 0))
    if n == 0:
        return round(c, 2)
    i = taxa_mensal_efetiva(taxa_anual_pct)
    if abs(i) < 1e-12:
        return round(c + n * a, 2)
    fator = (1.0 + i) ** n
    vf = c * fator + a * ((fator - 1.0) / i)
    return round(vf, 2)


def _vf_preciso(c: float, a: float, i: float, n: int) -> float:
    if n <= 0:
        return c
    if abs(i) < 1e-12:
        return c + n * a
    fator = (1.0 + i) ** n
    return c * fator + a * ((fator - 1.0) / i)


def meses_para_meta(
    capital_inicial: float,
    aporte_mensal: float,
    taxa_anual_pct: float,
    meta: float,
    max_meses: int = 1200,
) -> dict:
    """Calcula o menor número inteiro de meses `n` tal que `VF(n) >= meta`."""
    c = float(capital_inicial or 0.0)
    a = float(aporte_mensal or 0.0)
    m = float(meta or 0.0)

    if m <= 0:
        return {"status": "META_INVALIDA", "meses": None, "anos": None, "motivo": "Meta precisa ser maior que zero."}
    if c >= m:
        return {
            "status": "JA_ATINGIDA",
            "meses": 0,
            "anos": 0.0,
            "valor_final": round(c, 2),
            "total_aportado": round(c, 2),
            "juros_acumulados": 0.0,
        }

    i = taxa_mensal_efetiva(taxa_anual_pct)
    if abs(i) < 1e-12:
        if a <= 0:
            return {"status": "IMPOSSIVEL", "meses": None, "anos": None, "motivo": "Sem aporte mensal e com retorno zero a meta não é atingida."}
        n = math.ceil((m - c) / a - 1e-12)
        while n > 0 and _vf_preciso(c, a, 0.0, n - 1) >= m - 1e-9:
            n -= 1
    else:
        if i < 0 and a <= 0:
            return {"status": "IMPOSSIVEL", "meses": None, "anos": None, "motivo": "Com retorno negativo e sem aportes a meta não é atingida."}
        denom = c * i + a
        num = m * i + a
        if denom <= 0 or num <= 0 or (num / denom) <= 0:
            # Caso limítrofe de taxa negativa com aporte positivo: busca linear limitada
            n = None
            for k in range(1, max_meses + 1):
                if _vf_preciso(c, a, i, k) >= m - 1e-9:
                    n = k
                    break
            if n is None:
                return {"status": "IMPOSSIVEL", "meses": None, "anos": None, "motivo": "Meta inalcançável com esses parâmetros."}
        else:
            razao = num / denom
            if razao <= 1.0 and i > 0:
                n = 0
            else:
                n_real = math.log(razao) / math.log(1.0 + i)
                n = math.ceil(n_real - 1e-12)
                # Verifica n-1 para evitar arredondamento por ponto flutuante
                while n > 0 and _vf_preciso(c, a, i, n - 1) >= m - 1e-9:
                    n -= 1
                while _vf_preciso(c, a, i, n) < m - 1e-9 and n <= max_meses:
                    n += 1

    if n > max_meses:
        return {"status": "ACIMA_HORIZONTE", "meses": None, "anos": None, "motivo": f"Ultrapassa {max_meses // 12} anos com os parâmetros informados."}

    vf = round(_vf_preciso(c, a, i, n), 2)
    aportado = round(c + n * a, 2)
    return {
        "status": "ALCANCAVEL",
        "meses": int(n),
        "anos": round(n / 12.0, 2),
        "valor_final": vf,
        "total_aportado": aportado,
        "juros_acumulados": round(vf - aportado, 2),
        "pct_aportes": round((aportado / vf) * 100.0, 1) if vf > 0 else 0.0,
        "pct_juros": round(((vf - aportado) / vf) * 100.0, 1) if vf > 0 else 0.0,
    }


def _resumo_dividendos_observados(db_path: str | None = None) -> dict:
    """Lê dividendos observados nos últimos 12 meses para mostrar distribuição mensal e concentração por emissor."""
    if not db_path:
        return {"disponivel": False, "motivo": "Sem banco de carteira informado."}
    corte = (date.today() - timedelta(days=365)).strftime("%Y-%m-%d")
    with conectar(db_path) as conn:
        rows = conn.execute(
            """
            SELECT ticker, COALESCE(data_pagamento, data_com, data_ex, data_referencia) AS dt,
                   COALESCE(valor_liquido, valor_bruto, valor_por_ativo) AS val
            FROM proventos
            WHERE status != 'CANCELADO' AND COALESCE(valor_liquido, valor_bruto, valor_por_ativo) > 0
              AND COALESCE(data_pagamento, data_com, data_ex, data_referencia) >= ?
            ORDER BY dt ASC
            """,
            (corte,),
        ).fetchall()
    if not rows:
        return {"disponivel": False, "total_12m": 0.0, "media_mensal": 0.0, "por_mes": {}, "concentracao_emissores": []}

    por_mes: dict[str, float] = {}
    por_emissor: dict[str, float] = {}
    total = 0.0
    for r in rows:
        v = float(r["val"] or 0.0)
        dt = str(r["dt"] or "")[:7]
        em = str(r["ticker"] or "").upper()[:4]
        total += v
        if dt:
            por_mes[dt] = round(por_mes.get(dt, 0.0) + v, 2)
        if em:
            por_emissor[em] = round(por_emissor.get(em, 0.0) + v, 2)

    conc = sorted(
        [{"emissor": k, "valor": v, "peso_pct": round((v / total) * 100.0, 1) if total > 0 else 0.0} for k, v in por_emissor.items()],
        key=lambda x: x["valor"],
        reverse=True,
    )
    return {
        "disponivel": True,
        "total_12m": round(total, 2),
        "media_mensal": round(total / 12.0, 2),
        "meses_com_pagamento": len(por_mes),
        "por_mes": por_mes,
        "concentracao_emissores": conc[:10],
        "top1_pct": conc[0]["peso_pct"] if conc else 0.0,
        "top3_pct": round(sum(x["peso_pct"] for x in conc[:3]), 1) if conc else 0.0,
    }


def _trajetoria(c: float, a: float, taxa_aa_pct: float, meta: float, cresc_aporte_aa_pct: float = 0.0, max_meses: int = 600) -> dict:
    """Mês a mês, com o aporte reajustado uma vez por ano. Mesma convenção de valor_futuro (aporte no fim do mês)."""
    i = taxa_mensal_efetiva(taxa_aa_pct)
    g = float(cresc_aporte_aa_pct or 0.0) / 100.0
    saldo, aportado, ap = float(c), float(c), float(a)
    saldos, aportados = [saldo], [aportado]
    mes_meta = 0 if (meta > 0 and saldo >= meta) else None
    for n in range(1, max_meses + 1):
        if n > 1 and (n - 1) % 12 == 0:
            ap *= (1.0 + g)
        saldo = saldo * (1.0 + i) + ap
        aportado += ap
        saldos.append(saldo)
        aportados.append(aportado)
        if mes_meta is None and meta > 0 and saldo >= meta - 1e-9:
            mes_meta = n
    return {"mes_meta": mes_meta, "saldos": saldos, "aportados": aportados}


def _resultado_meta(c: float, a: float, taxa_aa_pct: float, meta: float, cresc: float = 0.0) -> dict:
    """Aporte fixo: fórmula fechada (meses_para_meta). Aporte que cresce: simulação mês a mês."""
    if not cresc:
        return meses_para_meta(c, a, taxa_aa_pct, meta)
    if meta <= 0:
        return {"status": "META_INVALIDA", "meses": None, "anos": None, "motivo": "Meta precisa ser maior que zero."}
    t = _trajetoria(c, a, taxa_aa_pct, meta, cresc, max_meses=1200)
    n = t["mes_meta"]
    if n is None:
        return {"status": "ACIMA_HORIZONTE", "meses": None, "anos": None, "motivo": "Ultrapassa 100 anos com os parâmetros informados."}
    vf, ap = round(t["saldos"][n], 2), round(t["aportados"][n], 2)
    return {"status": "JA_ATINGIDA" if n == 0 else "ALCANCAVEL", "meses": n, "anos": round(n / 12.0, 2), "valor_final": vf, "total_aportado": ap,
            "juros_acumulados": round(vf - ap, 2), "pct_aportes": round(ap / vf * 100.0, 1) if vf > 0 else 0.0,
            "pct_juros": round((vf - ap) / vf * 100.0, 1) if vf > 0 else 0.0}


def aporte_necessario(c: float, taxa_aa_pct: float, meta: float, prazo_meses: int, cresc: float = 0.0) -> float | None:
    """Aporte mensal (o do primeiro ano, se ele cresce) que bate a meta exatamente no prazo. Busca por bisseção."""
    n = int(prazo_meses or 0)
    if n <= 0 or meta <= 0:
        return None
    final = lambda ap: _trajetoria(c, ap, taxa_aa_pct, 0.0, cresc, max_meses=n)["saldos"][n]
    if final(0.0) >= meta:
        return 0.0
    lo, hi = 0.0, max(meta, 1.0)
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if final(mid) >= meta:
            hi = mid
        else:
            lo = mid
    return round(hi, 2)


def simular_metas(
    capital_inicial: float = 0.0,
    aporte_mensal: float = 500.0,
    meta: float = 100000.0,
    taxa_anual_pct: float = 10.0,
    inflacao_anual_pct: float = 4.5,
    modo_retorno: str = "real",
    cenarios: list[dict] | None = None,
    aporte_extra_simulado: float = 250.0,
    corte_dividendo_pct: float = 30.0,
    dy_carteira_pct: float = 7.0,
    db_path: str | None = None,
    crescimento_aporte_aa_pct: float = 0.0,
    prazo_desejado_anos: float = 0.0,
    renda_mensal_desejada: float = 0.0,
) -> dict:
    """Simulador completo de esforço × tempo × retorno com 3 cenários editáveis, nominal vs real e sensibilidade."""
    c = float(capital_inicial or 0.0)
    a = float(aporte_mensal or 0.0)
    m = float(meta or 0.0)
    cresc = max(-50.0, min(50.0, float(crescimento_aporte_aa_pct or 0.0)))
    renda_desejada = max(0.0, float(renda_mensal_desejada or 0.0))
    if renda_desejada > 0 and float(dy_carteira_pct or 0.0) > 0:
        # meta de renda: o patrimônio que paga essa renda com o rendimento informado
        m = round(renda_desejada * 12.0 / (float(dy_carteira_pct) / 100.0), 2)
    inf = float(inflacao_anual_pct or 0.0)
    taxa_nom = float(taxa_anual_pct or 0.0)
    taxa_real = round(taxa_real_anual(taxa_nom, inf), 2)
    taxa_ativa = taxa_real if (modo_retorno or "real").lower() == "real" else taxa_nom

    base = _resultado_meta(c, a, taxa_ativa, m, cresc)

    # 3 cenários editáveis (Conservador, Base, Otimista)
    lista_cen = cenarios or [
        {"nome": "Conservador", "taxa_anual_pct": max(0.0, round(taxa_nom - 3.0, 2))},
        {"nome": "Base", "taxa_anual_pct": round(taxa_nom, 2)},
        {"nome": "Otimista", "taxa_anual_pct": round(taxa_nom + 3.0, 2)},
    ]
    resultados_cenarios = []
    for cen in lista_cen:
        t_nom_c = float(cen.get("taxa_anual_pct") or 0.0)
        t_real_c = round(taxa_real_anual(t_nom_c, inf), 2)
        t_usada = t_real_c if (modo_retorno or "real").lower() == "real" else t_nom_c
        r_c = _resultado_meta(c, a, t_usada, m, cresc)
        resultados_cenarios.append({
            "nome": cen.get("nome") or "Cenário",
            "taxa_nominal_pct": t_nom_c,
            "taxa_real_pct": t_real_c,
            "taxa_aplicada_pct": t_usada,
            **r_c,
        })

    # Sensibilidade: aporte extra
    com_extra = _resultado_meta(c, a + float(aporte_extra_simulado or 0.0), taxa_ativa, m, cresc)
    economia_meses = (
        (base["meses"] - com_extra["meses"])
        if (base.get("meses") is not None and com_extra.get("meses") is not None)
        else None
    )

    # Sensibilidade: corte de dividendos sobre renda estimada na meta
    dy_base = max(0.0, float(dy_carteira_pct or 0.0))
    renda_mensal_meta = round((m * (dy_base / 100.0)) / 12.0, 2)
    dy_pos_corte = round(dy_base * (1.0 - max(0.0, min(100.0, float(corte_dividendo_pct or 0.0))) / 100.0), 2)
    renda_mensal_pos_corte = round((m * (dy_pos_corte / 100.0)) / 12.0, 2)

    # Curva anual para visualização
    horizonte_curva = min(360, max(12, int(base.get("meses") or 120)))
    passo = 12 if horizonte_curva > 36 else 3
    curva = []
    for mes in range(0, horizonte_curva + 1, passo):
        curva.append({
            "mes": mes,
            "ano": round(mes / 12.0, 1),
            "aportado": round(c + mes * a, 2),
            "valor_projetado": valor_futuro(c, a, taxa_ativa, mes),
        })

    # Trajetórias dos três cenários no mesmo horizonte, para o gráfico
    meses_cen = [r.get("meses") for r in resultados_cenarios if r.get("meses") is not None]
    horizonte = min(600, max(24, int(math.ceil((max(meses_cen) if meses_cen else 240) * 1.08 / 12.0)) * 12))
    passo_t = max(1, horizonte // 72)
    trajetorias = []
    for r in resultados_cenarios:
        t = _trajetoria(c, a, r["taxa_aplicada_pct"], m, cresc, max_meses=horizonte)
        idx = sorted(set(list(range(0, horizonte + 1, passo_t)) + [horizonte]))
        trajetorias.append({"nome": r["nome"], "meses": r.get("meses"),
                            "pontos": [{"mes": k, "valor": round(t["saldos"][k], 2), "aportado": round(t["aportados"][k], 2)} for k in idx]})

    # Marcos do cenário base: quando bate 25%, 50%, 75% e 100% da meta
    t_base = _trajetoria(c, a, taxa_ativa, m, cresc, max_meses=1200)
    marcos = []
    for pct_m in (25, 50, 75, 100):
        alvo = m * pct_m / 100.0
        mes_m = next((k for k, v in enumerate(t_base["saldos"]) if v >= alvo - 1e-9), None) if m > 0 else None
        marcos.append({"pct": pct_m, "valor": round(alvo, 2), "mes": mes_m})

    # Alavancas: o que cada mudança faz com o prazo
    def _delta(res):
        return (base["meses"] - res["meses"]) if (base.get("meses") is not None and res.get("meses") is not None) else None
    alavancas = {
        "retorno_mais_1pp_meses": _delta(_resultado_meta(c, a, taxa_ativa + 1.0, m, cresc)),
        "retorno_menos_1pp_meses": _delta(_resultado_meta(c, a, taxa_ativa - 1.0, m, cresc)),
        "aporte_crescendo_5_meses": _delta(_resultado_meta(c, a, taxa_ativa, m, cresc + 5.0)),
    }
    prazo = None
    if float(prazo_desejado_anos or 0.0) > 0:
        n_prazo = int(round(float(prazo_desejado_anos) * 12))
        nec = aporte_necessario(c, taxa_ativa, m, n_prazo, cresc)
        prazo = {"anos": float(prazo_desejado_anos), "meses": n_prazo, "aporte_necessario": nec,
                 "diferenca": round(nec - a, 2) if nec is not None else None}

    return {
        "ok": True,
        "trajetorias": trajetorias,
        "marcos": marcos,
        "alavancas": alavancas,
        "prazo_desejado": prazo,
        "parametros": {
            "crescimento_aporte_aa_pct": cresc,
            "renda_mensal_desejada": renda_desejada,
            "capital_inicial": c,
            "aporte_mensal": a,
            "meta": m,
            "taxa_nominal_pct": taxa_nom,
            "inflacao_anual_pct": inf,
            "taxa_real_pct": taxa_real,
            "taxa_aplicada_pct": taxa_ativa,
            "modo_retorno": (modo_retorno or "real").lower(),
            "taxa_mensal_efetiva_pct": round(taxa_mensal_efetiva(taxa_ativa) * 100.0, 4),
        },
        "resultado_base": base,
        "cenarios": resultados_cenarios,
        "sensibilidade": {
            "aporte_extra": float(aporte_extra_simulado or 0.0),
            "meses_com_aporte_extra": com_extra.get("meses"),
            "economia_meses": economia_meses,
            "dy_carteira_pct": dy_base,
            "renda_mensal_na_meta": renda_mensal_meta,
            "corte_dividendo_pct": float(corte_dividendo_pct or 0.0),
            "renda_mensal_apos_corte": renda_mensal_pos_corte,
        },
        "curva": curva,
        "dividendos_observados": _resumo_dividendos_observados(db_path=db_path),
        "aviso_metodologico": "Simulação matemática com taxa constante — renda variável oscila e não garante rentabilidade futura.",
    }


def simular_horas_operacionais(
    horas_por_semana: float,
    meses_periodo: int = 12,
    capital_inicial: float = 50000.0,
    aporte_mensal: float = 1000.0,
    retorno_carteira_anual_pct: float = 14.0,
    retorno_benchmark_anual_pct: float = 11.0,
    nome_benchmark: str = "CDI / ETF amplo",
) -> dict:
    """Compara o esforço em horas gastas gerindo a carteira vs benchmark investível com os MESMOS fluxos de caixa."""
    hrs_sem = max(0.0, float(horas_por_semana or 0.0))
    n = max(1, int(meses_periodo or 12))
    horas_totais = round(hrs_sem * (n * 4.345), 1)

    vf_cart = valor_futuro(capital_inicial, aporte_mensal, retorno_carteira_anual_pct, n)
    vf_bench = valor_futuro(capital_inicial, aporte_mensal, retorno_benchmark_anual_pct, n)
    excesso_rs = round(vf_cart - vf_bench, 2)
    excesso_pct = round(((vf_cart / vf_bench) - 1.0) * 100.0, 2) if vf_bench > 0 else 0.0
    reais_por_hora = round(excesso_rs / horas_totais, 2) if horas_totais > 0 else None

    if reais_por_hora is None:
        interpretacao = "Informe as horas de acompanhamento para calcular o retorno por hora."
    elif excesso_rs > 0:
        interpretacao = f"Gestão ativa gerou +R$ {excesso_rs:,.2f} acima de {nome_benchmark} ({reais_por_hora:,.2f} R$/hora)."
    elif excesso_rs < 0:
        interpretacao = f"Com os mesmos aportes, {nome_benchmark} teria rendido R$ {abs(excesso_rs):,.2f} a mais sem exigir {horas_totais:.0f} horas."
    else:
        interpretacao = f"Resultado empatado com {nome_benchmark} nos mesmos fluxos de caixa."

    return {
        "ok": True,
        "meses": n,
        "horas_por_semana": hrs_sem,
        "horas_totais": horas_totais,
        "nome_benchmark": nome_benchmark,
        "valor_final_carteira": vf_cart,
        "valor_final_benchmark": vf_bench,
        "excesso_reais": excesso_rs,
        "excesso_pct": excesso_pct,
        "reais_por_hora": reais_por_hora,
        "interpretacao": interpretacao,
    }
