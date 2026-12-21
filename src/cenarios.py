"""Simulador Dinâmico de Choques Econômicos ("O que pode acontecer agora?") + IA Opcional — V2.1.

Correções P0.1 (Auditoria V2.1):
- Rastreabilidade individual por ativo E por fator: cada contribuição traz
  {fator, choque, coeficiente, origem, observacoes, impacto_pct, confianca}.
- Separação estrita de cobertura em 4 categorias + cobertura por fator:
  * cobertura_regressao_pct (APENAS quando o fator específico foi estimado por OLS/Ridge)
  * cobertura_premissa_setorial_pct
  * cobertura_formula_financeira_pct (Renda Fixa: Duration/Convexidade/Reprecificação)
  * cobertura_sem_dados_pct
- Nunca atribui cobertura estatística a um fator que não participou da regressão.
"""
import json
import time
import urllib.error
import urllib.request
from db import conectar, get_config, set_config
from lobos import consolidar_carteira
from renda_fixa import simular_choque_juros_rf
from sensibilidade import estimar_sensibilidade_ativo

PRIORS_SETOR_CANONICO = {
    "petroleo_gas": {"BRENT": 0.55, "USDBRL": 0.45, "IBOV": 0.95, "SELIC": -0.025},
    "mineracao_siderurgia": {"MINERIO": 0.65, "USDBRL": 0.55, "IBOV": 0.90, "SELIC": -0.020},
    "papel_celulose": {"USDBRL": 0.60, "IBOV": 0.70, "SELIC": -0.020},
    "bancos": {"IBOV": 1.05, "SELIC": -0.020, "USDBRL": -0.25},
    "seguradoras": {"IBOV": 0.75, "SELIC": 0.010, "USDBRL": -0.10},
    "servicos_financeiros": {"IBOV": 1.15, "SELIC": -0.040, "USDBRL": -0.25},
    "energia_eletrica": {"IBOV": 0.65, "SELIC": -0.035, "USDBRL": -0.15},
    "saneamento": {"IBOV": 0.70, "SELIC": -0.035, "USDBRL": -0.15},
    "industria_bens_capital": {"USDBRL": 0.45, "IBOV": 0.85, "SP500": 0.35, "SELIC": -0.025},
    "aviacao_transporte": {"BRENT": -0.55, "USDBRL": -0.65, "IBOV": 1.25, "SELIC": -0.055},
    "varejo_consumo": {"IBOV": 1.25, "SELIC": -0.065, "USDBRL": -0.40},
    "alimentos_bebidas": {"USDBRL": 0.25, "IBOV": 0.75, "SELIC": -0.025},
    "saude_farma": {"IBOV": 0.85, "SELIC": -0.040, "USDBRL": -0.20},
    "tecnologia": {"SP500": 1.20, "US10Y": -0.060, "USDBRL": 0.95},
    "telecom": {"IBOV": 0.60, "SELIC": -0.030, "USDBRL": -0.10},
    "construcao_imobiliario": {"IBOV": 1.20, "SELIC": -0.070, "USDBRL": -0.30},
    "fii_papel_credito": {"IBOV": 0.30, "SELIC": -0.025},
    "fii_tijolo": {"IBOV": 0.45, "SELIC": -0.055},
    "etf_indice": {"SP500": 1.00, "USDBRL": 1.00},
    "criptoativo": {"SP500": 1.35, "USDBRL": 1.00, "US10Y": -0.080},
    "outros": {"IBOV": 0.90, "SELIC": -0.035, "USDBRL": -0.15},
}

CENARIOS_PADRAO = [
    {
        "id": "juros_alta",
        "nome": "Choque de Juros (Selic +2,0 p.p.)",
        "gatilhos": ["juros", "inflacao", "fiscal"],
        "contexto": "Alta inesperada de 2 p.p. nos juros pressiona ações domésticas, FIIs e prefixados/IPCA+ longos; pós-fixados (Selic/CDI) mantêm preço estável e elevam carrego futuro.",
        "choques": {"selic_pp": 2.0, "ibov_pct": -8.0},
    },
    {
        "id": "dolar_dispara",
        "nome": "Disparada do Dólar (+15% no USD/BRL)",
        "gatilhos": ["dolar", "fiscal", "guerra"],
        "contexto": "Desvalorização cambial beneficia ativos em dólar e exportadoras, mas pressiona aéreas e empresas domésticas.",
        "choques": {"dolar_pct": 15.0, "ibov_pct": -4.0},
    },
    {
        "id": "guerra_petroleo",
        "nome": "Escalada de Guerra / Choque de Petróleo (+40% Brent)",
        "gatilhos": ["guerra", "petroleo"],
        "contexto": "Choque geopolítico de energia eleva produtoras de petróleo, castiga aéreas/transportes e pressiona inflação e juros.",
        "choques": {"brent_pct": 40.0, "dolar_pct": 6.0, "ibov_pct": -6.0},
    },
    {
        "id": "crise_2020_2008",
        "nome": "Crise Global Severa (Ibov -30% · S&P -25% · Dólar +20%)",
        "gatilhos": ["guerra", "credito"],
        "contexto": "Aversão extrema a risco derruba bolsas globais e cripto; dólar e renda fixa pós-fixada funcionam como amortecedores.",
        "choques": {"ibov_pct": -30.0, "sp500_pct": -25.0, "dolar_pct": 20.0},
    },
    {
        "id": "corte_juros",
        "nome": "Ciclo de Queda de Juros (Selic -2,0 p.p.)",
        "gatilhos": ["juros", "dividendos"],
        "contexto": "Afrouxamento monetário beneficia FIIs, ações domésticas e marcação a mercado de títulos Prefixados e IPCA+.",
        "choques": {"selic_pp": -2.0, "ibov_pct": 10.0},
    },
]


def simular_choque_economico(
    choques: dict,
    db_path: str | None = None,
    usar_regressao: bool = True,
) -> dict:
    """Simula choques econômicos com rastreabilidade rigorosa por ativo e por fator."""
    cart = consolidar_carteira(db_path=db_path)
    itens = cart["itens"]
    total = cart["resumo"]["total_atual"]

    # Valores em escala de calculo (percentuais em decimal; juros em p.p.)
    c_calc = {
        "BRENT": float(choques.get("brent_pct") or 0.0) / 100.0,
        "USDBRL": float(choques.get("dolar_pct") or 0.0) / 100.0,
        "SELIC": float(choques.get("selic_pp") or 0.0),
        "IBOV": float(choques.get("ibov_pct") or 0.0) / 100.0,
        "SP500": float(choques.get("sp500_pct") or 0.0) / 100.0,
        "MINERIO": float(choques.get("minerio_pct") or 0.0) / 100.0,
        "US10Y": float(choques.get("us10y_bps") or 0.0) / 100.0,
    }
    # Valores legiveis para exibicao na contribuicao (ex: 40.0 para +40% Brent, 2.0 para +2 p.p. Selic)
    c_raw = {
        "BRENT": float(choques.get("brent_pct") or 0.0),
        "USDBRL": float(choques.get("dolar_pct") or 0.0),
        "SELIC": float(choques.get("selic_pp") or 0.0),
        "IBOV": float(choques.get("ibov_pct") or 0.0),
        "SP500": float(choques.get("sp500_pct") or 0.0),
        "MINERIO": float(choques.get("minerio_pct") or 0.0),
        "US10Y": float(choques.get("us10y_bps") or 0.0) / 100.0,
    }

    fatores_ativos = [f for f, v in c_calc.items() if abs(v) >= 1e-12]
    todos_zero = len(fatores_ativos) == 0

    alertas_extrapolacao = []
    if abs(c_calc["BRENT"]) > 0.30:
        alertas_extrapolacao.append("Choque de Brent (> 30%) excede a faixa diária típica de calibração; efeitos não lineares podem ocorrer.")
    if abs(c_calc["IBOV"]) > 0.25 or abs(c_calc["SP500"]) > 0.25:
        alertas_extrapolacao.append("Queda/alta de bolsa (> 25%) representa regime extremo onde correlações tendem a subir.")

    efeitos_indiretos = []
    if c_calc["BRENT"] >= 0.20:
        efeitos_indiretos.append(
            "Efeito indireto hipotético (não somado para evitar dupla contagem): alta forte do petróleo tende a pressionar inflação (IPCA) e juros futuros."
        )
    if c_calc["USDBRL"] >= 0.10:
        efeitos_indiretos.append(
            "Efeito indireto hipotético: disparada cambial costuma repassar inflação de bens comercializáveis nos trimestres seguintes."
        )

    # Acumuladores de cobertura por fator e global (ponderados por valor_atual * peso_do_fator)
    cob_fator_vals: dict[str, dict[str, float]] = {
        f: {"REGRESSAO_OLS": 0.0, "PREMISSA_SETORIAL": 0.0, "FORMULA_FINANCEIRA": 0.0, "NAO_EXPOSTO": 0.0, "SEM_DADOS": 0.0}
        for f in fatores_ativos
    }
    cob_global_vals = {"REGRESSAO_OLS": 0.0, "PREMISSA_SETORIAL": 0.0, "FORMULA_FINANCEIRA": 0.0, "NAO_EXPOSTO": 0.0, "SEM_DADOS": 0.0}

    delta_total_rs = 0.0
    detalhes = []

    for it in itens:
        val = float(it.get("valor_atual") or 0.0)
        if todos_zero or val <= 0:
            detalhes.append({
                "ticker": it["ticker"],
                "setor_id": it.get("setor_id"),
                "setor_nome": it.get("setor_nome"),
                "impacto_pct": 0.0,
                "impacto_rs": 0.0,
                "efeito_carrego_anual_pp": 0.0,
                "origem": "CHOQUE_NULO",
                "contribuicoes": [],
                "decomposicao": {},
            })
            continue

        # Caso 1: Renda Fixa -> FORMULA_FINANCEIRA para SELIC; SEM_DADOS/NAO_APLICAVEL para outros fatores
        if it["classe"] == "renda_fixa":
            rf_det = it.get("renda_fixa_detalhe") or {}
            contribs = []
            decomp = {}
            imp_pct_total = 0.0
            imp_rs_total = 0.0
            carrego_pp = 0.0
            exp_txt = ""

            for f_nome in fatores_ativos:
                if f_nome == "SELIC":
                    res_rf = simular_choque_juros_rf(
                        valor_atual=val,
                        indexador=it.get("indexador") or "PRE",
                        delta_juros_pp=c_calc["SELIC"],
                        duration_modificada=rf_det.get("duration_modificada"),
                        convexidade=rf_det.get("convexidade"),
                        anos_restantes=rf_det.get("anos_restantes") or 0.0,
                        y_base=rf_det.get("y_base") or 0.10,
                    )
                    imp_pct_total += res_rf["impacto_mtm_pct"]
                    imp_rs_total += res_rf["impacto_mtm_rs"]
                    carrego_pp = res_rf.get("efeito_carrego_anual_pp", 0.0)
                    exp_txt = res_rf["explicacao"]
                    decomp["SELIC"] = res_rf["impacto_mtm_pct"]
                    conf_rf = "DETERMINISTICO" if res_rf["metodo"] != "duration_estimada_sem_vencimento" else "APROXIMADO"
                    contribs.append({
                        "fator": "SELIC",
                        "choque": c_raw["SELIC"],
                        "coeficiente": rf_det.get("duration_modificada"),
                        "origem": "FORMULA_FINANCEIRA",
                        "observacoes": None,
                        "impacto_pct": res_rf["impacto_mtm_pct"],
                        "confianca": conf_rf,
                    })
                    cob_fator_vals["SELIC"]["FORMULA_FINANCEIRA"] += val
                    cob_global_vals["FORMULA_FINANCEIRA"] += val / len(fatores_ativos)
                else:
                    # Distingue ausencia de exposicao modelada (NAO_EXPOSTO) de cobertura por formula financeira
                    contribs.append({
                        "fator": f_nome,
                        "choque": c_raw[f_nome],
                        "coeficiente": 0.0,
                        "origem": "NAO_EXPOSTO",
                        "observacoes": None,
                        "impacto_pct": 0.0,
                        "confianca": "NAO_EXPOSTO",
                        "limitacao": "Renda fixa em BRL não possui exposição direta modelada a este fator.",
                    })
                    cob_fator_vals[f_nome]["NAO_EXPOSTO"] += val
                    cob_global_vals["NAO_EXPOSTO"] += val / len(fatores_ativos)

            delta_total_rs += imp_rs_total
            detalhes.append({
                "ticker": it["ticker"],
                "setor_id": it.get("setor_id"),
                "setor_nome": it.get("setor_nome"),
                "impacto_pct": round(imp_pct_total, 2),
                "impacto_rs": round(imp_rs_total, 2),
                "efeito_carrego_anual_pp": carrego_pp,
                "origem": "FORMULA_FINANCEIRA",
                "explicacao": exp_txt,
                "contribuicoes": contribs,
                "decomposicao": decomp,
            })
            continue

        # Caso 2: Renda Variavel / Exterior / Cripto / FII — rastreabilidade ESTRITA por fator
        sid = it.get("setor_id") or "outros"
        priors = dict(PRIORS_SETOR_CANONICO.get(sid, PRIORS_SETOR_CANONICO["outros"]))
        if (it.get("moeda") or it.get("moeda_canonica") or "BRL").upper() == "USD" and "USDBRL" not in priors:
            priors["USDBRL"] = 1.0

        reg = estimar_sensibilidade_ativo(it["ticker"], db_path=db_path) if usar_regressao else None
        reg_valida = bool(reg and reg.get("status") == "CALCULADO" and reg.get("confianca") in ("ALTA", "MODERADA"))
        reg_coefs = (reg.get("coeficientes") or {}) if reg_valida else {}
        reg_n = reg.get("n_observacoes") if reg_valida else None
        reg_conf = reg.get("confianca") if reg_valida else None

        contribs = []
        decomp = {}
        imp_dec = 0.0
        origens_usadas = set()

        for f_nome in fatores_ativos:
            choque_val = c_calc[f_nome]
            # 1) Somente classifica como REGRESSAO_OLS se ESTE fator especifico foi estimado na regressao!
            if f_nome in reg_coefs:
                b = float(reg_coefs[f_nome]["beta"])
                contrib_dec = b * choque_val
                imp_dec += contrib_dec
                imp_pct_f = round(contrib_dec * 100.0, 2)
                decomp[f_nome] = imp_pct_f
                origens_usadas.add("REGRESSAO_OLS")
                contribs.append({
                    "fator": f_nome,
                    "choque": c_raw[f_nome],
                    "coeficiente": round(b, 4),
                    "origem": "REGRESSAO_OLS",
                    "observacoes": reg_n,
                    "impacto_pct": imp_pct_f,
                    "confianca": reg_conf,
                })
                cob_fator_vals[f_nome]["REGRESSAO_OLS"] += val
                cob_global_vals["REGRESSAO_OLS"] += val / len(fatores_ativos)
            elif f_nome in priors:
                b = float(priors[f_nome])
                contrib_dec = b * choque_val
                imp_dec += contrib_dec
                imp_pct_f = round(contrib_dec * 100.0, 2)
                decomp[f_nome] = imp_pct_f
                origens_usadas.add("PREMISSA_SETORIAL")
                contribs.append({
                    "fator": f_nome,
                    "choque": c_raw[f_nome],
                    "coeficiente": round(b, 4),
                    "origem": "PREMISSA_SETORIAL",
                    "observacoes": None,
                    "impacto_pct": imp_pct_f,
                    "confianca": "NAO_CALIBRADO",
                })
                cob_fator_vals[f_nome]["PREMISSA_SETORIAL"] += val
                cob_global_vals["PREMISSA_SETORIAL"] += val / len(fatores_ativos)
            else:
                origens_usadas.add("SEM_DADOS")
                contribs.append({
                    "fator": f_nome,
                    "choque": c_raw[f_nome],
                    "coeficiente": None,
                    "origem": "SEM_DADOS",
                    "observacoes": None,
                    "impacto_pct": None,
                    "confianca": "INDISPONIVEL",
                })
                cob_fator_vals[f_nome]["SEM_DADOS"] += val
                cob_global_vals["SEM_DADOS"] += val / len(fatores_ativos)

        imp_dec = max(-0.98, min(3.0, imp_dec))
        imp_rs = val * imp_dec
        delta_total_rs += imp_rs

        if origens_usadas == {"REGRESSAO_OLS"}:
            origem_resumo = f"REGRESSAO_OLS (R²_aj={reg['r2_ajustado']:.2f}, n={reg_n})"
        elif "REGRESSAO_OLS" in origens_usadas:
            origem_resumo = "MISTO (REGRESSAO_OLS + PREMISSA_SETORIAL)"
        elif origens_usadas == {"SEM_DADOS"}:
            origem_resumo = "SEM_DADOS"
        else:
            origem_resumo = "PREMISSA_SETORIAL"

        detalhes.append({
            "ticker": it["ticker"],
            "setor_id": sid,
            "setor_nome": it.get("setor_nome"),
            "impacto_pct": round(imp_dec * 100.0, 2),
            "impacto_rs": round(imp_rs, 2),
            "efeito_carrego_anual_pp": 0.0,
            "origem": origem_resumo,
            "contribuicoes": contribs,
            "decomposicao": decomp,
        })

    detalhes.sort(key=lambda x: x["impacto_rs"])

    def _pct(v: float) -> float:
        return round((v / total * 100.0), 1) if (total > 0 and not todos_zero) else 0.0

    cobertura_por_fator = {
        f: {
            "regressao_pct": _pct(vals["REGRESSAO_OLS"]),
            "premissa_setorial_pct": _pct(vals["PREMISSA_SETORIAL"]),
            "formula_financeira_pct": _pct(vals["FORMULA_FINANCEIRA"]),
            "nao_exposto_pct": _pct(vals["NAO_EXPOSTO"]),
            "sem_dados_pct": _pct(vals["SEM_DADOS"]),
        }
        for f, vals in cob_fator_vals.items()
    }

    cob_reg = _pct(cob_global_vals["REGRESSAO_OLS"])
    cob_prem = _pct(cob_global_vals["PREMISSA_SETORIAL"])
    cob_form = _pct(cob_global_vals["FORMULA_FINANCEIRA"])
    cob_nao = _pct(cob_global_vals["NAO_EXPOSTO"])
    cob_sem = _pct(cob_global_vals["SEM_DADOS"])

    return {
        "aviso": "Simulação quantitativa de estresse com rastreabilidade individual por fator — não é previsão nem recomendação.",
        "choques_aplicados": choques,
        "fatores_ativos": fatores_ativos,
        "total_carteira": total,
        "impacto_total_rs": round(delta_total_rs, 2),
        "impacto_total_pct": round((delta_total_rs / total * 100.0), 2) if total > 0 else 0.0,
        "cobertura_regressao_pct": cob_reg,
        "cobertura_premissa_setorial_pct": cob_prem,
        "cobertura_formula_financeira_pct": cob_form,
        "cobertura_nao_exposto_pct": cob_nao,
        "cobertura_sem_dados_pct": cob_sem,
        "cobertura_por_fator": cobertura_por_fator,
        # Alias mantido para compatibilidade com UI, refletindo ESTRITAMENTE a cobertura por regressao
        "cobertura_estatistica_rv_pct": cob_reg,
        "alertas_extrapolacao": alertas_extrapolacao,
        "efeitos_indiretos_hipoteticos": efeitos_indiretos,
        "mais_afetados": detalhes[:3],
        "mais_protegidos": list(reversed(detalhes[-2:])) if detalhes else [],
        "detalhes": detalhes,
    }


def analisar_agora(db_path: str | None = None, janela_horas: int = 72) -> dict:
    """Cruza notícias RECENTES (filtradas por data real de publicação) com a carteira e os cenários."""
    cart = consolidar_carteira(db_path=db_path)
    total = cart["resumo"]["total_atual"]
    corte_ts = int(time.time()) - janela_horas * 3600

    with conectar(db_path) as conn:
        n_rows = conn.execute(
            """
            SELECT titulo, fonte, link, categoria, ticker, temas, publicado_em,
                   publicado_ts, publicado_iso_brt, evento_tipo, direcao, novidade_score
            FROM noticias
            WHERE publicado_ts >= ?
            ORDER BY publicado_ts DESC, id DESC
            LIMIT 50
            """,
            (corte_ts,),
        ).fetchall()
        total_banco = conn.execute("SELECT COUNT(*) FROM noticias").fetchone()[0]

    temas_hoje = {}
    direcoes_hoje = {}
    for r in n_rows:
        temas = json.loads(r["temas"] or "[]")
        for t in temas:
            temas_hoje[t] = temas_hoje.get(t, 0) + 1
        dr = r["direcao"] or "neutro"
        if dr != "neutro":
            direcoes_hoje[dr] = direcoes_hoje.get(dr, 0) + 1

    temas_ordenados = sorted(temas_hoje.items(), key=lambda kv: kv[1], reverse=True)

    simulacoes = []
    for cen in CENARIOS_PADRAO:
        sim = simular_choque_economico(cen["choques"], db_path=db_path, usar_regressao=True)
        quente = any(g in temas_hoje for g in cen["gatilhos"])
        simulacoes.append({
            "id": cen["id"],
            "nome": cen["nome"],
            "contexto": cen["contexto"],
            "choques": cen["choques"],
            "tema_quente_hoje": quente,
            "gatilhos_ativos": [g for g in cen["gatilhos"] if g in temas_hoje],
            "impacto_total_rs": sim["impacto_total_rs"],
            "impacto_total_pct": sim["impacto_total_pct"],
            "cobertura_regressao_pct": sim["cobertura_regressao_pct"],
            "cobertura_premissa_setorial_pct": sim["cobertura_premissa_setorial_pct"],
            "cobertura_formula_financeira_pct": sim["cobertura_formula_financeira_pct"],
            "cobertura_sem_dados_pct": sim["cobertura_sem_dados_pct"],
            "cobertura_por_fator": sim["cobertura_por_fator"],
            "cobertura_estatistica_rv_pct": sim["cobertura_regressao_pct"],
            "mais_afetados": sim["mais_afetados"],
            "mais_protegidos": sim["mais_protegidos"],
            "efeitos_indiretos_hipoteticos": sim["efeitos_indiretos_hipoteticos"],
        })

    simulacoes.sort(key=lambda s: (not s["tema_quente_hoje"], s["impacto_total_pct"]))

    aviso_noticias = (
        f"Baseado em {len(n_rows)} notícias publicadas nas últimas {janela_horas}h (de {total_banco} no banco). "
        "Volume de manchetes indica intensidade de cobertura, jamais probabilidade de crise."
    )
    if len(n_rows) == 0 and total_banco > 0:
        aviso_noticias = (
            f"Nenhuma notícia publicada nas últimas {janela_horas}h ({total_banco} notícias antigas ignoradas para não distorcer o cenário atual)."
        )

    return {
        "aviso": "Simulação quantitativa com separação estrita entre regressão OLS, premissa setorial e fórmula financeira — não é recomendação.",
        "aviso_noticias": aviso_noticias,
        "noticias_recentes_qtd": len(n_rows),
        "janela_horas": janela_horas,
        "temas_quentes_hoje": [{"tema": k, "mencoes": v} for k, v in temas_ordenados[:6]],
        "direcoes_eventos_hoje": direcoes_hoje,
        "alertas_carteira": cart["markowitz"]["alertas"],
        "simulacoes": simulacoes,
        "total_carteira": total,
    }


# Provedores de IA que o usuário pode ligar em Conexões. "tipo" é o formato da conversa: quase todos falam o da OpenAI.
PROVEDORES_IA = {
    "ollama":     {"nome": "Ollama", "onde": "no seu computador, grátis", "tipo": "openai", "base": "http://localhost:11434/v1", "chave": False},
    "lmstudio":   {"nome": "LM Studio", "onde": "no seu computador, grátis", "tipo": "openai", "base": "http://localhost:1234/v1", "chave": False},
    "openai":     {"nome": "ChatGPT (OpenAI)", "onde": "com a sua chave", "tipo": "openai", "base": "https://api.openai.com/v1", "chave": True},
    "anthropic":  {"nome": "Claude (Anthropic)", "onde": "com a sua chave", "tipo": "anthropic", "base": "https://api.anthropic.com/v1", "chave": True},
    "gemini":     {"nome": "Gemini (Google)", "onde": "com a sua chave", "tipo": "gemini", "base": "https://generativelanguage.googleapis.com/v1beta", "chave": True},
    "grok":       {"nome": "Grok (xAI)", "onde": "com a sua chave", "tipo": "openai", "base": "https://api.x.ai/v1", "chave": True},
    "deepseek":   {"nome": "DeepSeek", "onde": "com a sua chave", "tipo": "openai", "base": "https://api.deepseek.com/v1", "chave": True},
    "groq":       {"nome": "Groq", "onde": "com a sua chave", "tipo": "openai", "base": "https://api.groq.com/openai/v1", "chave": True},
    "openrouter": {"nome": "OpenRouter", "onde": "uma chave, vários modelos", "tipo": "openai", "base": "https://openrouter.ai/api/v1", "chave": True},
    "compativel": {"nome": "Outro", "onde": "no formato da OpenAI", "tipo": "openai", "base": "", "chave": False},
}
_MODELO_PADRAO = {"anthropic": "claude-haiku-5-5", "ollama": "llama3.1"}   # só quando a pessoa não escolheu um na lista
_NAO_CONVERSA = ("embed", "whisper", "tts", "dall-e", "moderation", "image", "audio", "realtime", "transcribe", "rerank", "guard")


def chave_ia(db_path: str | None = None) -> str:
    """A chave da IA mora no cofre do sistema (Keychain); só fica no banco onde não existe cofre."""
    try:
        from notificacoes import obter_segredo_canal
        seg, _ = obter_segredo_canal("ia")
        if seg:
            return seg
    except Exception:
        pass
    return get_config("ai_api_key", "", db_path=db_path).strip()


def salvar_chave_ia(chave: str, db_path: str | None = None) -> str:
    """Guarda (ou apaga, com chave vazia) a chave da IA. Devolve onde ficou: 'cofre', 'banco' ou ''."""
    from notificacoes import salvar_segredo_canal, remover_segredo_canal
    chave = (chave or "").strip()
    if not chave:
        remover_segredo_canal("ia")
        set_config("ai_api_key", "", db_path=db_path)
        set_config("ai_key_onde", "", db_path=db_path)
        return ""
    r = salvar_segredo_canal("ia", chave)
    no_cofre = "keychain" in str(r.get("armazenamento_segredo") or r.get("armazenamento") or r).lower()
    set_config("ai_api_key", "" if no_cofre else chave, db_path=db_path)
    set_config("ai_key_onde", "cofre" if no_cofre else "banco", db_path=db_path)
    return "cofre" if no_cofre else "banco"


def _cfg_ia(config: dict | None, db_path: str | None) -> dict:
    """Junta o que foi salvo com o que a tela mandou para testar antes de salvar."""
    c = config or {}
    prov = str(c.get("provider") if c.get("provider") is not None else get_config("ai_provider", "", db_path=db_path)).strip().lower()
    info = PROVEDORES_IA.get(prov) or {}
    salvo = get_config("ai_provider", "", db_path=db_path).strip().lower()
    base = str(c.get("base_url") or "").strip() or (get_config("ai_base_url", "", db_path=db_path).strip() if prov == salvo else "") or info.get("base", "")
    if prov != "ollama" and prov != "compativel" and prov != "lmstudio" and "localhost:11434" in base:
        base = info.get("base", "")      # resto de uma configuração antiga do Ollama
    return {"provider": prov, "tipo": info.get("tipo", ""), "base": base.rstrip("/"),
            "chave": str(c.get("api_key") or "").strip() or (chave_ia(db_path) if prov and prov == salvo else ""),
            "modelo": str(c.get("model") if c.get("model") is not None else (get_config("ai_model", "", db_path=db_path) if prov == salvo else "")).strip()}


def _http_json(url: str, headers: dict, corpo: dict | None = None, timeout: int = 45) -> dict:
    req = urllib.request.Request(url, data=json.dumps(corpo).encode("utf-8") if corpo is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": "Carteirada", **headers}, method="POST" if corpo is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _cabecalhos_ia(c: dict) -> dict:
    if c["tipo"] == "anthropic":
        return {"x-api-key": c["chave"], "anthropic-version": "2023-06-01"}
    if c["tipo"] == "gemini":
        return {"x-goog-api-key": c["chave"]}
    return {"Authorization": f"Bearer {c['chave']}"} if c["chave"] else {}


def _erro_ia(e: Exception, c: dict) -> str:
    nome = (PROVEDORES_IA.get(c["provider"]) or {}).get("nome", c["provider"])
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return f"{nome} recusou a chave. Confira se copiou inteira e se ela está ativa."
        if e.code == 404:
            return f"{nome} não achou esse modelo ou endereço. Escolha um modelo da lista."
        if e.code == 429:
            return f"{nome} disse que o limite da conta foi atingido (ou falta crédito)."
        return f"{nome} respondeu com erro {e.code}."
    if isinstance(e, (urllib.error.URLError, OSError)):
        local = "localhost" in c["base"] or "127.0.0.1" in c["base"]
        return f"Não consegui falar com {nome} em {c['base']}." + (" O programa está aberto neste computador?" if local else " Confira a internet.")
    return f"{nome} devolveu uma resposta que eu não entendi."


def listar_modelos_ia(config: dict | None = None, db_path: str | None = None) -> dict:
    """Pergunta ao provedor quais modelos a chave pode usar: a pessoa escolhe da lista em vez de digitar um nome."""
    c = _cfg_ia(config, db_path)
    if not c["tipo"]:
        return {"ok": False, "erro": "Escolha um provedor."}
    if not c["base"]:
        return {"ok": False, "erro": "Informe o endereço do serviço."}
    try:
        d = _http_json(f"{c['base']}/models", _cabecalhos_ia(c), timeout=15)
        if c["tipo"] == "gemini":
            ids = [m["name"].split("/", 1)[-1] for m in d.get("models", []) if "generateContent" in (m.get("supportedGenerationMethods") or [])]
        else:
            ids = [m.get("id") or m.get("name") for m in d.get("data") or d.get("models") or []]
        ids = sorted({i for i in ids if i and not any(x in i.lower() for x in _NAO_CONVERSA)})
        return {"ok": True, "modelos": ids[:300], "endereco": c["base"]}
    except Exception as e:
        return {"ok": False, "erro": _erro_ia(e, c)}


def chamar_ia(prompt: str, db_path: str | None = None, max_tokens: int = 800, timeout: int = 45, config: dict | None = None) -> dict:
    """Manda um texto para a IA que o usuário ligou em Conexões e devolve a resposta.
    Sem IA ligada devolve ok=False; quem chama decide o que fazer sem ela."""
    c = _cfg_ia(config, db_path)
    if not c["provider"]:
        return {"ok": False, "erro": "Nenhuma IA ligada em Conexões."}
    if not c["tipo"]:
        return {"ok": False, "erro": f"Provedor não suportado: {c['provider']}"}
    modelo = c["modelo"] or _MODELO_PADRAO.get(c["provider"], "")
    if not modelo:
        return {"ok": False, "erro": "Escolha o modelo da IA em Conexões."}
    try:
        if c["tipo"] == "anthropic":
            d = _http_json(f"{c['base']}/messages", _cabecalhos_ia(c), {"model": modelo, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}, timeout)
            txt = "".join(b.get("text", "") for b in d.get("content", []))
        elif c["tipo"] == "gemini":
            d = _http_json(f"{c['base']}/models/{modelo}:generateContent", _cabecalhos_ia(c), {"contents": [{"parts": [{"text": prompt}]}]}, timeout)
            txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
        else:
            d = _http_json(f"{c['base']}/chat/completions", _cabecalhos_ia(c), {"model": modelo, "messages": [{"role": "user", "content": prompt}]}, timeout)
            txt = d["choices"][0]["message"]["content"] or ""
        return {"ok": True, "resposta": txt, "provider": c["provider"], "modelo": modelo}
    except Exception as e:
        return {"ok": False, "erro": _erro_ia(e, c)}


def testar_ia(config: dict | None = None, db_path: str | None = None) -> dict:
    """Uma pergunta curta para provar que a conexão responde, com o tempo que levou."""
    import time
    t0 = time.time()
    r = chamar_ia("Responda apenas com a palavra: funcionando", db_path=db_path, max_tokens=20, timeout=40, config=config)
    r["ms"] = int((time.time() - t0) * 1000)
    if r.get("ok"):
        r["resposta"] = (r.get("resposta") or "").strip()[:200]
    return r


def perguntar_ia(pergunta: str = "", db_path: str | None = None) -> dict:
    """IA opcional como interpretadora dos motores determinísticos (jamais substitui cálculos)."""
    provider = get_config("ai_provider", "", db_path=db_path).strip().lower()

    if not provider:
        return {
            "ok": False,
            "erro": "Nenhuma IA configurada. Abra Ajustes › Conexões para conectar Ollama local ou sua chave. Todas as análises quantitativas funcionam 100% sem IA.",
        }

    analise = analisar_agora(db_path=db_path)
    cart = consolidar_carteira(db_path=db_path)

    resumo_cart = [
        f"- {i['ticker']} ({i['classe_rotulo']} · {i['setor_nome']} · Emissor {i['emissor_id']}): "
        f"R$ {i['valor_atual']:.2f} ({i['peso_pct']}%, preço={i['status_preco']})"
        for i in cart["itens"]
    ]
    resumo_sim = [
        f"- {s['nome']}: impacto {s['impacto_total_pct']}% (R$ {s['impacto_total_rs']:.2f}; "
        f"regressão {s['cobertura_regressao_pct']}%, premissa {s['cobertura_premissa_setorial_pct']}%, fórmula RF {s['cobertura_formula_financeira_pct']}%)"
        for s in analise["simulacoes"]
    ]
    temas = ", ".join(f"{t['tema']} ({t['mencoes']}x)" for t in analise["temas_quentes_hoje"]) or "nenhum evento recente (<72h)"
    mk = cart["markowitz"]

    prompt = (
        "Você é o interpretador educacional do Carteirada V2.1.\n"
        "REGRAS ESTRITAS: NUNCA recomende comprar ou vender ativos. NUNCA invente números ausentes. "
        "Baseie-se apenas nos dados calculados pelos motores determinísticos abaixo e mencione limitações.\n\n"
        f"Patrimônio total: R$ {cart['resumo']['total_atual']:.2f}\n"
        f"Concentração: HHI Emissor={mk['hhi_por_emissor']} (N efetivo={mk['n_efetivo_emissores']}), "
        f"HHI Setor={mk['hhi_por_setor']} — {mk['diagnostico']}\n"
        "Ativos:\n" + "\n".join(resumo_cart) + "\n\n"
        f"Notícias recentes (<72h): {temas} | Direções: {analise['direcoes_eventos_hoje']}\n"
        "Simulações de estresse:\n" + "\n".join(resumo_sim) + "\n\n"
        f"Pergunta do usuário: {pergunta or 'O que pode acontecer com a minha carteira agora e onde estão as fragilidades estruturais?'}"
    )

    return chamar_ia(prompt, db_path=db_path)
