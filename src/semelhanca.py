"""Análise de Semelhança entre Períodos Econômicos — Carteirada V2.1 (P0.6).

Separa claramente:
1. `comparacao_historica_real`: comparação quantitativa por z-score sobre séries mensais
   efetivamente armazenadas em `macro_historico` (Selic, IPCA 12m, Juro Real, Brent, VIX,
   US10Y, USD/BRL), incluindo períodos normais e de crise, com evolução real posterior do Ibovespa.
2. `referencia_educativa`: base compacta de 7 regimes históricos documentados (normais e de crise),
   mantida e explicitamente rotulada como referência didática.

Não transforma similaridade estatística em previsão de crise.
"""
import math
from db import conectar
from lobos import carregar_macro_dict

PERIODOS_REFERENCIA_EDUCATIVA = [
    {
        "id": "expansao_commodities_2006",
        "periodo": "2006–2007",
        "tipo": "Normal / Expansão",
        "descricao": "Crescimento econômico sólido, inflação sob controle, queda gradual da Selic e forte fluxo estrangeiro.",
        "variaveis": {"selic": 13.25, "ipca_12m": 3.8, "juro_real": 9.1, "brent": 68.0, "vix": 15.0, "desemprego_br": 9.5},
        "evolucao_posterior": "Ibovespa avançou +43% em 2007 antes do choque externo do Subprime em meados de 2008.",
    },
    {
        "id": "subprime_2008",
        "periodo": "2008 (2º Sem)",
        "tipo": "Crise Sistêmica",
        "descricao": "Pânico global de crédito, VIX acima de 50, petróleo despencando e Selic elevada.",
        "variaveis": {"selic": 13.75, "ipca_12m": 6.2, "juro_real": 7.1, "brent": 55.0, "vix": 48.0, "desemprego_br": 7.9},
        "evolucao_posterior": "Forte recuperação em 2009 (+82% Ibov) após estímulos coordenados de bancos centrais.",
    },
    {
        "id": "recessao_br_2015",
        "periodo": "2015–2016",
        "tipo": "Estresse Doméstico",
        "descricao": "Inflação acima de 10%, Selic em 14,25%, recessão severa e desemprego em alta no Brasil.",
        "variaveis": {"selic": 14.25, "ipca_12m": 10.4, "juro_real": 3.5, "brent": 45.0, "vix": 19.0, "desemprego_br": 11.3},
        "evolucao_posterior": "Após virada fiscal e queda da inflação em 2016, ciclo de corte de juros impulsionou bolsa e prefixados por 3 anos.",
    },
    {
        "id": "desinflacao_normal_2018",
        "periodo": "2018–2019",
        "tipo": "Normal / Recuperação",
        "descricao": "Inflação baixa (~3,8%), Selic em 6,5%, juros reais contidos e volatilidade global moderada.",
        "variaveis": {"selic": 6.50, "ipca_12m": 3.8, "juro_real": 2.6, "brent": 65.0, "vix": 16.0, "desemprego_br": 12.0},
        "evolucao_posterior": "Bolsa e FIIs tiveram valorização expressiva em 2019 até a chegada exógena da pandemia em mar/2020.",
    },
    {
        "id": "covid_choque_2020",
        "periodo": "2020 (Mar–Jun)",
        "tipo": "Choque Súbito",
        "descricao": "Juros mínimos históricos, inflação temporariamente baixa, petróleo colapsado e VIX extremo.",
        "variaveis": {"selic": 2.25, "ipca_12m": 2.1, "juro_real": 0.15, "brent": 32.0, "vix": 42.0, "desemprego_br": 13.3},
        "evolucao_posterior": "Reabertura e estímulos geraram forte alta de ativos de risco seguida por repique inflacionário em 2021–22.",
    },
    {
        "id": "guerra_aperto_2022",
        "periodo": "2022 (1º Sem)",
        "tipo": "Estresse Inflacionário / Guerra",
        "descricao": "Petróleo acima de US$ 100, inflação global alta e bancos centrais subindo juros agressivamente.",
        "variaveis": {"selic": 13.25, "ipca_12m": 11.7, "juro_real": 1.4, "brent": 108.0, "vix": 28.0, "desemprego_br": 9.8},
        "evolucao_posterior": "Desinflação gradual ao longo de 2023 permitiu estabilização de juros e retomada de bolsas globais.",
    },
    {
        "id": "juros_altos_normal_2024",
        "periodo": "2023–2024",
        "tipo": "Normal / Juros Restritivos",
        "descricao": "Inflação moderada (~4,5%), Selic restritiva (10,5%–12,5%), juro real alto, desemprego baixo e VIX calmo.",
        "variaveis": {"selic": 11.25, "ipca_12m": 4.5, "juro_real": 6.5, "brent": 80.0, "vix": 15.0, "desemprego_br": 6.8},
        "evolucao_posterior": "Renda fixa entregou retorno real elevado enquanto renda variável alternou seletividade por qualidade/caixa.",
    },
]

# Alias retrocompativel
PERIODOS_REFERENCIA = PERIODOS_REFERENCIA_EDUCATIVA

ROTULOS_VAR = {
    "selic": "Selic Nominal (%)",
    "ipca_12m": "IPCA 12m (%)",
    "juro_real": "Juro Real Ex-Post (%)",
    "brent": "Petróleo Brent (US$)",
    "vix": "Volatilidade VIX (pts)",
    "us10y": "Treasury EUA 10A (%)",
    "usd_brl": "Dólar USD/BRL (R$)",
    "desemprego_br": "Desemprego BR (%)",
}


def analisar_semelhanca_series_reais(atual: dict, db_path: str | None = None) -> dict:
    """Compara o momento atual com TODOS os meses históricos reais armazenados em `macro_historico`."""
    try:
        with conectar(db_path) as conn:
            rows = conn.execute(
                """
                SELECT chave, substr(data, 1, 7) AS ym, AVG(valor) AS val_medio
                FROM macro_historico
                WHERE chave IN ('selic', 'ipca_12m', 'brent', 'vix', 'us10y', 'usd_brl', 'ibov')
                GROUP BY chave, ym
                ORDER BY ym ASC
                """
            ).fetchall()
    except Exception:
        rows = []

    if not rows:
        return {
            "status": "INDISPONIVEL",
            "motivo": "Tabela macro_historico vazia — execute a coleta de histórico macroeconômico.",
            "meses_analisados": 0,
            "periodos": [],
        }

    por_mes: dict[str, dict[str, float]] = {}
    for r in rows:
        por_mes.setdefault(r["ym"], {})[r["chave"]] = float(r["val_medio"])

    # Calcula juro real por mes via Fisher quando selic e ipca_12m estiverem presentes
    for ym, d in por_mes.items():
        if "selic" in d and "ipca_12m" in d:
            d["juro_real"] = ((1.0 + d["selic"] / 100.0) / (1.0 + d["ipca_12m"] / 100.0) - 1.0) * 100.0

    meses_ord = sorted(por_mes.keys())
    # Exclui os ultimos 3 meses (o proprio momento atual) para comparacao historica honesta
    candidatos = meses_ord[:-3] if len(meses_ord) > 6 else []
    vars_alvo = [k for k in atual.keys() if k in ROTULOS_VAR and k != "desemprego_br"]

    # Filtra meses que tenham ao menos 2 variaveis em comum com o momento atual
    meses_validos = [ym for ym in candidatos if sum(1 for k in vars_alvo if k in por_mes[ym]) >= 2]
    if len(meses_validos) < 6:
        return {
            "status": "INDISPONIVEL",
            "motivo": f"Apenas {len(meses_validos)} meses históricos compatíveis em macro_historico (mínimo 6).",
            "meses_analisados": len(meses_validos),
            "periodos": [],
        }

    # Media e desvio-padrao historicos reais por variavel
    stats = {}
    for k in vars_alvo:
        vals = [por_mes[ym][k] for ym in meses_validos if k in por_mes[ym]]
        if len(vals) >= 6:
            m = sum(vals) / len(vals)
            sd = math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals)) or 1.0
            stats[k] = (m, sd)

    vars_efetivas = list(stats.keys())
    if len(vars_efetivas) < 2:
        return {
            "status": "INDISPONIVEL",
            "motivo": "Menos de 2 variáveis com histórico suficiente em macro_historico.",
            "meses_analisados": len(meses_validos),
            "periodos": [],
        }

    # Indice de retorno posterior do Ibovespa (+6m e +12m) quando disponivel
    ibov_mes = {ym: por_mes[ym]["ibov"] for ym in meses_ord if "ibov" in por_mes[ym]}

    def _ret_ibov_frente(ym: str, meses_frente: int) -> float | None:
        if ym not in ibov_mes:
            return None
        idx = meses_ord.index(ym)
        if idx + meses_frente >= len(meses_ord):
            return None
        ym_fut = meses_ord[idx + meses_frente]
        if ym_fut not in ibov_mes or ibov_mes[ym] <= 0:
            return None
        return round(((ibov_mes[ym_fut] / ibov_mes[ym]) - 1.0) * 100.0, 1)

    resultados = []
    for ym in meses_validos:
        d = por_mes[ym]
        comuns = [k for k in vars_efetivas if k in d]
        if len(comuns) < 2:
            continue
        dist_sq = 0.0
        contribs = []
        for k in comuns:
            m, sd = stats[k]
            z_at = (atual[k] - m) / sd
            z_hi = (d[k] - m) / sd
            diff = abs(z_at - z_hi)
            dist_sq += diff * diff
            contribs.append({
                "variavel": ROTULOS_VAR[k],
                "atual": round(atual[k], 2),
                "historico": round(d[k], 2),
                "distancia_z": round(diff, 2),
            })
        dist = math.sqrt(dist_sq / len(comuns))
        sim_idx = round(100.0 / (1.0 + dist), 1)
        contribs.sort(key=lambda x: x["distancia_z"])

        # Rotula objetivamente o regime pelo VIX/IPCA/Selic observados (inclui periodos normais!)
        vix_m = d.get("vix", 18.0)
        ipca_m = d.get("ipca_12m", 5.0)
        if vix_m >= 30:
            tipo_reg = "Estresse / Alta Volatilidade"
        elif ipca_m >= 9.0:
            tipo_reg = "Estresse Inflacionário"
        else:
            tipo_reg = "Período Normal / Regular"

        r6 = _ret_ibov_frente(ym, 6)
        r12 = _ret_ibov_frente(ym, 12)
        evo_txt = (
            f"Ibov observado após o mês: {r6:+.1f}% em 6m" + (f" · {r12:+.1f}% em 12m" if r12 is not None else "")
            if r6 is not None
            else "Evolução posterior do Ibovespa indisponível."
        )

        resultados.append({
            "periodo": ym,
            "tipo": tipo_reg,
            "distancia_z_media": round(dist, 3),
            "similaridade_indice": sim_idx,
            "variaveis_comparadas": len(comuns),
            "indicadores_semelhantes": contribs[:2],
            "indicadores_divergentes": list(reversed(contribs[-2:])),
            "evolucao_posterior": evo_txt,
        })

    resultados.sort(key=lambda x: x["distancia_z_media"])
    # Seleciona meses distintos (evita listar 5 meses seguidos do mesmo trimestre)
    selecionados = []
    anos_vistos: dict[str, int] = {}
    for r in resultados:
        ano = r["periodo"][:4]
        if anos_vistos.get(ano, 0) >= 1:
            continue
        selecionados.append(r)
        anos_vistos[ano] = anos_vistos.get(ano, 0) + 1
        if len(selecionados) >= 8:
            break

    return {
        "status": "CALCULADO",
        "fonte": "Séries históricas reais armazenadas em SQLite (macro_historico: BCB SGS + Yahoo)",
        "intervalo": {"inicio": meses_validos[0], "fim": meses_validos[-1]},
        "meses_analisados": len(meses_validos),
        "variaveis_utilizadas": [ROTULOS_VAR[k] for k in vars_efetivas],
        "periodos": selecionados,
    }


def analisar_semelhanca_macro(db_path: str | None = None, macro_override: dict | None = None) -> dict:
    """Compara o momento econômico atual usando séries históricas reais + referência educativa."""
    macro = macro_override if macro_override is not None else carregar_macro_dict(db_path=db_path)

    selic = (macro.get("selic") or {}).get("valor")
    ipca = (macro.get("ipca_12m") or {}).get("valor")
    brent = (macro.get("brent") or {}).get("valor")
    vix = (macro.get("vix") or {}).get("valor")
    usd = (macro.get("usd_brl") or {}).get("valor")

    atual = {}
    if selic is not None:
        atual["selic"] = float(selic)
    if ipca is not None:
        atual["ipca_12m"] = float(ipca)
    if selic is not None and ipca is not None:
        atual["juro_real"] = round(((1.0 + float(selic) / 100.0) / (1.0 + float(ipca) / 100.0) - 1.0) * 100.0, 2)
    if brent is not None:
        atual["brent"] = float(brent)
    if vix is not None:
        atual["vix"] = float(vix)
    if usd is not None:
        atual["usd_brl"] = float(usd)

    vars_comuns = [k for k in atual.keys() if all(k in p["variaveis"] for p in PERIODOS_REFERENCIA_EDUCATIVA)]
    cobertura_pct = round(len(vars_comuns) / 6.0 * 100.0, 1)

    if len(vars_comuns) < 2:
        return {
            "status": "INDISPONIVEL",
            "cobertura_pct": cobertura_pct,
            "motivo": "Indicadores macroeconômicos insuficientes no banco local (mínimo 2 variáveis compatíveis).",
            "periodos": [],
            "comparacao_historica_real": {"status": "INDISPONIVEL", "periodos": []},
        }

    # 1) Referencia educativa (7 regimes rotulados)
    stats = {}
    for k in vars_comuns:
        vals = [p["variaveis"][k] for p in PERIODOS_REFERENCIA_EDUCATIVA]
        m = sum(vals) / len(vals)
        sd = math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals)) or 1.0
        stats[k] = (m, sd)

    comparacoes_edu = []
    for p in PERIODOS_REFERENCIA_EDUCATIVA:
        dist_sq = 0.0
        contribs = []
        for k in vars_comuns:
            m, sd = stats[k]
            z_atual = (atual[k] - m) / sd
            z_hist = (p["variaveis"][k] - m) / sd
            diff = abs(z_atual - z_hist)
            dist_sq += diff * diff
            contribs.append({
                "variavel": ROTULOS_VAR[k],
                "atual": round(atual[k], 2),
                "historico": round(p["variaveis"][k], 2),
                "distancia_z": round(diff, 2),
            })
        dist = math.sqrt(dist_sq / len(vars_comuns))
        similaridade_pct = round(100.0 / (1.0 + dist), 1)
        contribs.sort(key=lambda x: x["distancia_z"])
        comparacoes_edu.append({
            "id": p["id"],
            "periodo": p["periodo"],
            "tipo": p["tipo"],
            "origem": "REFERENCIA_EDUCATIVA",
            "descricao": p["descricao"],
            "distancia_z_media": round(dist, 3),
            "similaridade_indice": similaridade_pct,
            "indicadores_semelhantes": contribs[:2],
            "indicadores_divergentes": list(reversed(contribs[-2:])),
            "evolucao_posterior": p["evolucao_posterior"],
        })
    comparacoes_edu.sort(key=lambda x: x["distancia_z_media"])

    # 2) Comparacao quantitativa real sobre macro_historico armazenado no SQLite
    real = analisar_semelhanca_series_reais(atual, db_path=db_path)

    return {
        "status": "CALCULADO",
        "aviso": "Comparação estatística por z-score sobre séries históricas reais (quando disponíveis) e referência educativa (incluindo períodos normais e de crise). Similaridade histórica NÃO é previsão.",
        "cobertura_pct": cobertura_pct,
        "variaveis_utilizadas": [ROTULOS_VAR[k] for k in vars_comuns],
        "variaveis_atuais": atual,
        "comparacao_historica_real": real,
        "referencia_educativa": comparacoes_edu,
        # Mantem 'periodos' para retrocompatibilidade com a UI (prioriza real se disponivel, senao educativa)
        "periodos": real["periodos"] if (real.get("status") == "CALCULADO" and macro_override is None) else comparacoes_edu,
        "como_calculamos": {
            "formula": "d = √( (1/K) · Σ ((x_atual,k − x_hist,k) / σ_k)² )  |  Índice = 100 / (1 + d)",
            "premissas": "Padronização z-score incluindo períodos normais e de estresse.",
            "limitacoes": "Regimes econômicos nunca se repetem de forma idêntica; similaridade não implica causalidade.",
        },
    }
