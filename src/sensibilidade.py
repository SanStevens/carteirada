"""Motor de Sensibilidade Macroeconômica (Regressão Multifatorial) — Carteirada V2.0.

Substitui coeficientes fixos por betas estatísticos estimados sobre retornos históricos:
    R_{i,t} = α_i + Σ β_{i,k} F_{k,t} + ε_{i,t}

Inclui:
- Regressão linear simples e multifatorial (OLS com fallback Ridge se singular/multicolinear).
- Robustez a extremos (winsorização 3,5σ documentada).
- Diagnóstico de multicolinearidade (VIF por fator).
- Erro padrão, t-stat, intervalo de confiança 95%, erro residual e R² ajustado.
- Estabilidade temporal dos coeficientes (metade 1 vs metade 2).
- Validação temporal fora da amostra (75% treino / 25% teste, sem look-ahead): MAE e RMSE.
"""
import json
import math
from db import conectar, agora_iso
from dados import carregar_serie_precos
from quant import resolver_sistema_linear, inverter_matriz, media, desvio_padrao, retornos_simples


def _winsorizar(xs: list[float], limite_z: float = 3.5) -> tuple[list[float], int]:
    """Limita extremos acima de ±3,5 desvios-padrão sem remover observações."""
    if len(xs) < 10:
        return list(xs), 0
    m = media(xs) or 0.0
    s = desvio_padrao(xs) or 0.0
    if s < 1e-12:
        return list(xs), 0
    lo, hi = m - limite_z * s, m + limite_z * s
    out = []
    cortados = 0
    for x in xs:
        if x < lo:
            out.append(lo)
            cortados += 1
        elif x > hi:
            out.append(hi)
            cortados += 1
        else:
            out.append(x)
    return out, cortados


def _xtx_e_xty(X: list[list[float]], y: list[float]) -> tuple[list[list[float]], list[float]]:
    n = len(X)
    p = len(X[0])
    XtX = [[0.0] * p for _ in range(p)]
    Xty = [0.0] * p
    for i in range(n):
        xi = X[i]
        yi = y[i]
        for a in range(p):
            Xty[a] += xi[a] * yi
            for b in range(a, p):
                XtX[a][b] += xi[a] * xi[b]
    for a in range(p):
        for b in range(a):
            XtX[a][b] = XtX[b][a]
    return XtX, Xty


def ols_multifatorial(
    y: list[float],
    fatores: dict[str, list[float]],
    ridge_fallback: float = 1e-4,
) -> dict:
    """Executa regressão OLS multifatorial com diagnóstico completo (R² aj., IC 95%, VIF, OOS)."""
    nomes = list(fatores.keys())
    n = len(y)
    k = len(nomes)
    if k == 0 or n < max(15, k + 6):
        return {
            "status": "INDISPONIVEL",
            "motivo": f"Amostra insuficiente (n={n}, fatores={k}; mínimo={max(15, k + 6)}).",
            "n_observacoes": n,
        }

    # Winsorizacao leve contra outliers extremos
    yw, n_out_y = _winsorizar(y)
    fw = {}
    for nm in nomes:
        fw[nm], _ = _winsorizar(fatores[nm][:n])

    # Verifica variancia nula em algum fator
    ativos_nomes = [nm for nm in nomes if (desvio_padrao(fw[nm]) or 0.0) > 1e-10]
    if not ativos_nomes:
        return {"status": "INDISPONIVEL", "motivo": "Todos os fatores têm variabilidade nula.", "n_observacoes": n}

    k = len(ativos_nomes)
    p = k + 1  # intercepto + k betas
    X = [[1.0] + [fw[nm][i] for nm in ativos_nomes] for i in range(n)]

    XtX, Xty = _xtx_e_xty(X, yw)
    usou_ridge = False
    inv = inverter_matriz(XtX)
    if inv is None:
        # Matriz singular / colinearidade exata -> regularizacao Ridge (nao penaliza intercepto)
        XtX_r = [list(row) for row in XtX]
        for j in range(1, p):
            XtX_r[j][j] += ridge_fallback
        inv = inverter_matriz(XtX_r)
        usou_ridge = True
        if inv is None:
            return {"status": "INDISPONIVEL", "motivo": "Matriz de fatores singular mesmo após regularização.", "n_observacoes": n}

    # beta = inv(X'X) X'y
    betas = [sum(inv[i][j] * Xty[j] for j in range(p)) for i in range(p)]

    # Residuos, R2, R2 ajustado, erro padrao
    y_hat = [sum(X[i][j] * betas[j] for j in range(p)) for i in range(n)]
    residuos = [yw[i] - y_hat[i] for i in range(n)]
    sse = sum(r * r for r in residuos)
    my = sum(yw) / n
    sst = sum((yi - my) ** 2 for yi in yw)

    if sst < 1e-12:
        return {"status": "INDISPONIVEL", "motivo": "Ativo sem variabilidade de retornos no período.", "n_observacoes": n}

    r2 = max(0.0, 1.0 - sse / sst)
    gl = max(1, n - p)
    r2_adj = 1.0 - (1.0 - r2) * (n - 1) / gl
    s2 = sse / gl
    erro_resid = math.sqrt(s2)

    # VIF por fator (1 / (1 - R2_j)) quando k >= 2
    vifs = {}
    if k == 1:
        vifs[ativos_nomes[0]] = 1.0
    else:
        for idx_j, nm in enumerate(ativos_nomes):
            yj = fw[nm]
            outros = [o for o in ativos_nomes if o != nm]
            Xj = [[1.0] + [fw[o][i] for o in outros] for i in range(n)]
            A, b_vec = _xtx_e_xty(Xj, yj)
            coef_j = resolver_sistema_linear(A, b_vec)
            if coef_j is None:
                vifs[nm] = 999.0
            else:
                yh_j = [sum(Xj[i][m] * coef_j[m] for m in range(len(coef_j))) for i in range(n)]
                sse_j = sum((yj[i] - yh_j[i]) ** 2 for i in range(n))
                mj = sum(yj) / n
                sst_j = sum((v - mj) ** 2 for v in yj)
                r2_j = max(0.0, min(0.999, 1.0 - sse_j / sst_j)) if sst_j > 1e-12 else 0.999
                vifs[nm] = round(1.0 / (1.0 - r2_j), 2)

    coef_detalhes = {}
    for j, nm in enumerate(ativos_nomes, start=1):
        se = math.sqrt(max(0.0, s2 * inv[j][j]))
        t_stat = (betas[j] / se) if se > 1e-12 else 0.0
        ic_lo = betas[j] - 1.96 * se
        ic_hi = betas[j] + 1.96 * se
        faixa_min = min(fw[nm])
        faixa_max = max(fw[nm])
        coef_detalhes[nm] = {
            "beta": round(betas[j], 4),
            "erro_padrao": round(se, 4),
            "t_stat": round(t_stat, 2),
            "ic_95": [round(ic_lo, 4), round(ic_hi, 4)],
            "significativo_95": abs(t_stat) >= 1.96,
            "vif": vifs.get(nm),
            "faixa_calibracao_diaria": [round(faixa_min, 4), round(faixa_max, 4)],
        }

    # Avaliacao fora da amostra (75% treino / 25% teste temporal — sem vazamento futuro)
    oos = _avaliar_fora_da_amostra(X, yw, ridge_fallback=ridge_fallback)

    # Estabilidade dos coeficientes (primeira metade vs segunda metade)
    estabilidade = _avaliar_estabilidade(X, yw, ativos_nomes)

    confianca = "ALTA" if (r2_adj >= 0.25 and n >= 60) else ("MODERADA" if (r2_adj >= 0.08 and n >= 30) else "BAIXA")

    return {
        "status": "CALCULADO",
        "confianca": confianca,
        "aviso_confianca": (
            "" if confianca != "BAIXA"
            else "Qualidade do ajuste baixa (R² ajustado reduzido): sensibilidade estimada com alta incerteza."
        ),
        "n_observacoes": n,
        "outliers_winsorizados": n_out_y,
        "regularizacao_ridge": usou_ridge,
        "alpha_diario": round(betas[0], 6),
        "r2": round(r2, 4),
        "r2_ajustado": round(r2_adj, 4),
        "erro_residual_diario": round(erro_resid, 4),
        "coeficientes": coef_detalhes,
        "fora_da_amostra": oos,
        "estabilidade": estabilidade,
        "como_calculamos": {
            "formula": "R_{i,t} = α_i + Σ β_{i,k} F_{k,t} + ε_{i,t}  (OLS sobre retornos diários alinhados)",
            "n_observacoes": n,
            "premissas": "Retornos diários (nunca níveis de preço); winsorização em ±3,5σ; validação temporal 75/25.",
            "limitacoes": "Correlação estatística não implica causalidade; betas mudam em regimes de crise.",
        },
    }


def _avaliar_fora_da_amostra(X: list[list[float]], y: list[float], ridge_fallback: float = 1e-4) -> dict:
    n = len(y)
    corte = int(n * 0.75)
    if corte < 12 or (n - corte) < 5:
        return {"status": "INDISPONIVEL"}
    X_tr, y_tr = X[:corte], y[:corte]
    X_te, y_te = X[corte:], y[corte:]
    p = len(X[0])
    A, b_vec = _xtx_e_xty(X_tr, y_tr)
    coef = resolver_sistema_linear(A, b_vec)
    if coef is None:
        for j in range(1, p):
            A[j][j] += ridge_fallback
        coef = resolver_sistema_linear(A, b_vec)
    if coef is None:
        return {"status": "INDISPONIVEL"}

    preds = [sum(X_te[i][j] * coef[j] for j in range(p)) for i in range(len(y_te))]
    erros = [y_te[i] - preds[i] for i in range(len(y_te))]
    mae = sum(abs(e) for e in erros) / len(erros)
    rmse = math.sqrt(sum(e * e for e in erros) / len(erros))

    # Modelo ingenuo (media do treino) para comparacao honesta
    m_tr = sum(y_tr) / len(y_tr)
    erros_naive = [y_te[i] - m_tr for i in range(len(y_te))]
    rmse_naive = math.sqrt(sum(e * e for e in erros_naive) / len(erros_naive))

    return {
        "status": "CALCULADO",
        "n_treino": len(y_tr),
        "n_teste": len(y_te),
        "mae_diario": round(mae, 5),
        "rmse_diario": round(rmse, 5),
        "rmse_modelo_simples": round(rmse_naive, 5),
        "supera_modelo_simples": rmse < rmse_naive,
    }


def _avaliar_estabilidade(X: list[list[float]], y: list[float], nomes: list[str]) -> dict:
    n = len(y)
    meio = n // 2
    if meio < 12:
        return {"status": "INDISPONIVEL"}
    A1, b1 = _xtx_e_xty(X[:meio], y[:meio])
    A2, b2 = _xtx_e_xty(X[meio:], y[meio:])
    c1 = resolver_sistema_linear(A1, b1)
    c2 = resolver_sistema_linear(A2, b2)
    if not c1 or not c2:
        return {"status": "INDISPONIVEL"}
    diffs = {}
    for j, nm in enumerate(nomes, start=1):
        diffs[nm] = {"beta_metade_1": round(c1[j], 3), "beta_metade_2": round(c2[j], 3), "delta": round(c2[j] - c1[j], 3)}
    return {"status": "CALCULADO", "janelas": diffs}


def estimar_sensibilidade_ativo(
    ticker: str,
    fatores_nomes: list[str] | None = None,
    dias: int = 365,
    db_path: str | None = None,
) -> dict:
    """Estima sensibilidades reais do ativo contra os fatores econômicos disponíveis no SQLite."""
    tk = ticker.strip().upper()
    fatores_alvo = fatores_nomes or ["IBOV", "USDBRL", "BRENT", "SP500"]

    serie_ativo = carregar_serie_precos(tk, dias=dias, db_path=db_path)
    if len(serie_ativo) < 20:
        return {
            "ticker": tk,
            "status": "INDISPONIVEL",
            "motivo": f"Histórico insuficiente para {tk} ({len(serie_ativo)} pregões; mínimo 20).",
        }

    mapa_y = {p["data"]: p["preco"] for p in serie_ativo}
    mapas_f = {}
    for f in fatores_alvo:
        if f == tk:
            continue
        sf = carregar_serie_precos(f, dias=dias, db_path=db_path)
        if len(sf) >= 20:
            mapas_f[f] = {p["data"]: p["preco"] for p in sf}

    if not mapas_f:
        return {
            "ticker": tk,
            "status": "INDISPONIVEL",
            "motivo": "Nenhum fator macroeconômico possui histórico local suficiente.",
        }

    # Alinha datas comuns entre ativo e fatores disponiveis
    datas_comuns = sorted(set(mapa_y.keys()).intersection(*(set(m.keys()) for m in mapas_f.values())))
    if len(datas_comuns) < 20:
        # Tenta apenas com os fatores que maximizam intersecao
        melhor_f = max(mapas_f.keys(), key=lambda f: len(set(mapa_y.keys()) & set(mapas_f[f].keys())))
        mapas_f = {melhor_f: mapas_f[melhor_f]}
        datas_comuns = sorted(set(mapa_y.keys()) & set(mapas_f[melhor_f].keys()))

    if len(datas_comuns) < 18:
        return {
            "ticker": tk,
            "status": "INDISPONIVEL",
            "motivo": f"Apenas {len(datas_comuns)} datas alinhadas entre {tk} e fatores macro.",
        }

    rets_y = retornos_simples([mapa_y[d] for d in datas_comuns])
    rets_f = {f: retornos_simples([mapas_f[f][d] for d in datas_comuns]) for f in mapas_f}

    res = ols_multifatorial(rets_y, rets_f)
    res["ticker"] = tk
    res["periodo"] = {"inicio": datas_comuns[0], "fim": datas_comuns[-1]}

    # Cache leve no SQLite
    try:
        with conectar(db_path) as conn:
            conn.execute(
                """
                INSERT INTO sensibilidades_cache (ticker, janela_dias, json_resultado, atualizado_em)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(ticker, janela_dias) DO UPDATE SET
                    json_resultado = excluded.json_resultado,
                    atualizado_em = excluded.atualizado_em
                """,
                (tk, dias, json.dumps(res, ensure_ascii=False), agora_iso()),
            )
    except Exception:
        pass
    return res
