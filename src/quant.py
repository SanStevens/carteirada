"""Motor Quantitativo — Carteirada V2.0 (100% Python stdlib).

Implementa sem dependências externas:
- Retorno: simples, logarítmico, acumulado, anualizado, CAGR, real (descontado pela inflação),
  total (com proventos), TWR e XIRR (Newton-Raphson + bissecção).
- Risco: volatilidade histórica/anualizada/móvel, variância, covariância, correlação de
  Pearson/Spearman/móvel, Beta, Alpha de Jensen, Sharpe, Sortino, Calmar, Drawdown máximo,
  tempo de recuperação, VaR histórico, Expected Shortfall (CVaR), Downside Deviation,
  Assimetria e Curtose em excesso.
- Concentração: HHI por ativo, emissor, setor canônico e classe, número efetivo de posições,
  contribuição marginal e percentual ao risco.
- Álgebra Linear e Markowitz: resolução de sistemas com pivoteamento parcial, detecção de
  matriz singular, carteira de mínima variância (long-only) e fronteira eficiente.
"""
import math
from datetime import date, datetime


# ============================================================================
# UTILITÁRIOS ESTATÍSTICOS BÁSICOS (com guarda contra amostras inválidas)
# ============================================================================

def media(xs: list[float]) -> float | None:
    if not xs:
        return None
    return sum(xs) / len(xs)


def variancia(xs: list[float], amostral: bool = True) -> float | None:
    n = len(xs)
    min_n = 2 if amostral else 1
    if n < min_n:
        return None
    m = sum(xs) / n
    denom = (n - 1) if amostral else n
    return sum((x - m) ** 2 for x in xs) / denom


def desvio_padrao(xs: list[float], amostral: bool = True) -> float | None:
    v = variancia(xs, amostral=amostral)
    return math.sqrt(max(0.0, v)) if v is not None else None


def covariancia(xs: list[float], ys: list[float], amostral: bool = True) -> float | None:
    n = min(len(xs), len(ys))
    min_n = 2 if amostral else 1
    if n < min_n:
        return None
    mx = sum(xs[:n]) / n
    my = sum(ys[:n]) / n
    denom = (n - 1) if amostral else n
    return sum((xs[i] - mx) * (ys[i] - my) for i in range(n)) / denom


def correlacao_pearson(xs: list[float], ys: list[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 3:
        return None
    sx = desvio_padrao(xs[:n])
    sy = desvio_padrao(ys[:n])
    if not sx or not sy or sx < 1e-12 or sy < 1e-12:
        return None
    cov = covariancia(xs[:n], ys[:n])
    if cov is None:
        return None
    return max(-1.0, min(1.0, cov / (sx * sy)))


def _postos(xs: list[float]) -> list[float]:
    """Calcula postos (ranks) com tratamento de empates pela média."""
    indexed = sorted(enumerate(xs), key=lambda kv: kv[1])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg_rank
        i = j + 1
    return ranks


def correlacao_spearman(xs: list[float], ys: list[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 3:
        return None
    return correlacao_pearson(_postos(xs[:n]), _postos(ys[:n]))


def correlacao_movel(xs: list[float], ys: list[float], janela: int = 30) -> list[float | None]:
    n = min(len(xs), len(ys))
    if n < janela or janela < 3:
        return []
    out = []
    for i in range(janela, n + 1):
        out.append(correlacao_pearson(xs[i - janela:i], ys[i - janela:i]))
    return out


def assimetria(xs: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    s = desvio_padrao(xs)
    if not s or s < 1e-12:
        return None
    m = sum(xs) / n
    m3 = sum(((x - m) / s) ** 3 for x in xs)
    return (n / ((n - 1) * (n - 2))) * m3


def curtose_excesso(xs: list[float]) -> float | None:
    n = len(xs)
    if n < 4:
        return None
    s = desvio_padrao(xs)
    if not s or s < 1e-12:
        return None
    m = sum(xs) / n
    m4 = sum(((x - m) / s) ** 4 for x in xs)
    termo1 = (n * (n + 1)) / ((n - 1) * (n - 2) * (n - 3)) * m4
    termo2 = (3.0 * ((n - 1) ** 2)) / ((n - 2) * (n - 3))
    return termo1 - termo2


# ============================================================================
# RETORNO E DESEMPENHO
# ============================================================================

def retornos_simples(precos: list[float]) -> list[float]:
    out = []
    for i in range(1, len(precos)):
        p0, p1 = precos[i - 1], precos[i]
        if p0 and p0 > 0 and p1 is not None and p1 > 0:
            out.append((p1 / p0) - 1.0)
    return out


def retornos_log(precos: list[float]) -> list[float]:
    out = []
    for i in range(1, len(precos)):
        p0, p1 = precos[i - 1], precos[i]
        if p0 and p0 > 0 and p1 is not None and p1 > 0:
            out.append(math.log(p1 / p0))
    return out


def retorno_acumulado(rets: list[float]) -> float | None:
    if not rets:
        return None
    acc = 1.0
    for r in rets:
        acc *= (1.0 + r)
    return acc - 1.0


def retorno_anualizado(rets: list[float], periodos_ano: int = 252) -> float | None:
    if len(rets) < 2:
        return None
    acum = retorno_acumulado(rets)
    if acum is None or acum <= -1.0:
        return None
    return ((1.0 + acum) ** (periodos_ano / len(rets))) - 1.0


def cagr(valor_inicial: float, valor_final: float, anos: float) -> float | None:
    if valor_inicial <= 0 or valor_final <= 0 or anos <= 0:
        return None
    return ((valor_final / valor_inicial) ** (1.0 / anos)) - 1.0


def retorno_real(retorno_nominal: float, inflacao: float) -> float | None:
    if inflacao <= -1.0:
        return None
    return ((1.0 + retorno_nominal) / (1.0 + inflacao)) - 1.0


def retorno_total_com_proventos(preco_ini: float, preco_fim: float, proventos_recebidos: float) -> float | None:
    if preco_ini <= 0:
        return None
    return ((preco_fim + proventos_recebidos) / preco_ini) - 1.0


def twr(subperiodos_retornos: list[float]) -> float | None:
    """Time-Weighted Return encadeando subperíodos entre fluxos de caixa."""
    return retorno_acumulado(subperiodos_retornos)


def xirr(fluxos: list[tuple[date | str, float]], chute: float = 0.10) -> float | None:
    """Calcula Taxa Interna de Retorno com datas irregulares (XIRR).

    `fluxos`: lista de `(data, valor)` onde aportes são negativos e resgates/valor final positivos.
    Exige ao menos um fluxo negativo e um positivo.
    """
    if len(fluxos) < 2:
        return None
    parsed = []
    for dt, val in fluxos:
        if isinstance(dt, str):
            dt = datetime.strptime(dt[:10], "%Y-%m-%d").date()
        parsed.append((dt, float(val)))
    tem_pos = any(v > 0 for _, v in parsed)
    tem_neg = any(v < 0 for _, v in parsed)
    if not (tem_pos and tem_neg):
        return None

    parsed.sort(key=lambda x: x[0])
    d0 = parsed[0][0]
    anos = [((d - d0).days / 365.0) for d, _ in parsed]
    vals = [v for _, v in parsed]
    if max(anos) <= 0:
        return None

    def npv(r: float) -> float:
        return sum(v / ((1.0 + r) ** t) for v, t in zip(vals, anos))

    def dnpv(r: float) -> float:
        return sum(-t * v / ((1.0 + r) ** (t + 1.0)) for v, t in zip(vals, anos))

    # Newton-Raphson
    r = chute
    for _ in range(60):
        if r <= -0.9999:
            break
        f = npv(r)
        if abs(f) < 1e-7:
            return r
        df = dnpv(r)
        if abs(df) < 1e-12:
            break
        r_new = r - f / df
        if abs(r_new - r) < 1e-7:
            return r_new
        r = r_new

    # Fallback: bisseccao em [-0.95, 10.0]
    lo, hi = -0.95, 10.0
    flo, fhi = npv(lo), npv(hi)
    if flo * fhi > 0:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2.0
        fmid = npv(mid)
        if abs(fmid) < 1e-7 or (hi - lo) < 1e-7:
            return mid
        if flo * fmid <= 0:
            hi, fhi = mid, fmid
        else:
            lo, flo = mid, fmid
    return (lo + hi) / 2.0


# ============================================================================
# RISCO, DRAWDOWN, VAR, CVAR, SHARPE, SORTINO, CALMAR, BETA, ALPHA
# ============================================================================

def volatilidade_anualizada(rets: list[float], periodos_ano: int = 252) -> float | None:
    sd = desvio_padrao(rets)
    return sd * math.sqrt(periodos_ano) if sd is not None else None


def volatilidade_movel(rets: list[float], janela: int = 21, periodos_ano: int = 252) -> list[float | None]:
    if len(rets) < janela or janela < 2:
        return []
    return [volatilidade_anualizada(rets[i - janela:i], periodos_ano) for i in range(janela, len(rets) + 1)]


def downside_deviation(rets: list[float], mar_periodo: float = 0.0, periodos_ano: int = 252) -> float | None:
    if len(rets) < 2:
        return None
    abaixo = [min(0.0, r - mar_periodo) ** 2 for r in rets]
    dd = math.sqrt(sum(abaixo) / len(rets))
    return dd * math.sqrt(periodos_ano)


def drawdown_detalhado(precos: list[float]) -> dict:
    """Calcula drawdown máximo, índice de pico/fundo e tempo de recuperação (em períodos)."""
    if len(precos) < 2:
        return {"max_drawdown": None, "pico_idx": None, "fundo_idx": None, "tempo_recuperacao": None, "recuperado": False}
    pico = precos[0]
    pico_idx = 0
    max_dd = 0.0
    best_pico_idx = 0
    best_fundo_idx = 0

    for i, p in enumerate(precos):
        if p > pico:
            pico = p
            pico_idx = i
        if pico > 0:
            dd = (p - pico) / pico
            if dd < max_dd:
                max_dd = dd
                best_pico_idx = pico_idx
                best_fundo_idx = i

    # Tempo de recuperacao apos o fundo do pior drawdown
    pico_alvo = precos[best_pico_idx]
    rec_idx = None
    for j in range(best_fundo_idx + 1, len(precos)):
        if precos[j] >= pico_alvo:
            rec_idx = j
            break

    return {
        "max_drawdown": max_dd,
        "pico_idx": best_pico_idx,
        "fundo_idx": best_fundo_idx,
        "tempo_recuperacao": (rec_idx - best_pico_idx) if rec_idx is not None else None,
        "recuperado": rec_idx is not None,
    }


def var_e_es_historico(rets: list[float], confianca: float = 0.95) -> dict:
    """Value at Risk histórico e Expected Shortfall (CVaR) no nível de confiança informado."""
    n = len(rets)
    if n < 10:
        return {"var": None, "expected_shortfall": None, "status": "INDISPONIVEL", "motivo": "Amostra < 10 observações"}
    ord_r = sorted(rets)
    alpha = 1.0 - confianca
    idx = max(0, min(n - 1, int(math.floor(alpha * n))))
    var_val = ord_r[idx]
    cauda = ord_r[: max(1, idx + 1)]
    es_val = sum(cauda) / len(cauda)
    return {
        "var": var_val,
        "expected_shortfall": es_val,
        "confianca": confianca,
        "n_observacoes": n,
        "status": "CALCULADO",
    }


def beta_e_alpha(
    rets_ativo: list[float],
    rets_bench: list[float],
    rf_anual: float = 0.10,
    periodos_ano: int = 252,
) -> dict:
    n = min(len(rets_ativo), len(rets_bench))
    if n < 10:
        return {"beta": None, "alpha_anual": None, "r2": None, "status": "INDISPONIVEL"}
    ra = rets_ativo[:n]
    rb = rets_bench[:n]
    var_b = variancia(rb)
    if not var_b or var_b < 1e-12:
        return {"beta": None, "alpha_anual": None, "r2": None, "status": "INDISPONIVEL"}
    cov = covariancia(ra, rb)
    if cov is None:
        return {"beta": None, "alpha_anual": None, "r2": None, "status": "INDISPONIVEL"}
    beta = cov / var_b
    rf_p = (1.0 + rf_anual) ** (1.0 / periodos_ano) - 1.0
    ma = sum(ra) / n
    mb = sum(rb) / n
    alpha_p = (ma - rf_p) - beta * (mb - rf_p)
    alpha_aa = alpha_p * periodos_ano
    corr = correlacao_pearson(ra, rb)
    r2 = (corr ** 2) if corr is not None else None
    return {
        "beta": round(beta, 4),
        "alpha_anual": round(alpha_aa, 4),
        "r2": round(r2, 4) if r2 is not None else None,
        "n_observacoes": n,
        "status": "CALCULADO",
    }


def indices_risco_retorno(
    precos: list[float],
    rf_anual: float = 0.10,
    periodos_ano: int = 252,
    bench_precos: list[float] | None = None,
) -> dict:
    """Calcula pacote completo de retorno, risco, Sharpe, Sortino, Calmar, VaR, ES, Assimetria e Curtose."""
    rets = retornos_simples(precos)
    n = len(rets)
    if n < 5:
        return {"status": "INDISPONIVEL", "n_observacoes": n, "motivo": "Histórico insuficiente (< 5 retornos)"}

    ret_acum = retorno_acumulado(rets)
    ret_aa = retorno_anualizado(rets, periodos_ano)
    vol_aa = volatilidade_anualizada(rets, periodos_ano)
    dd_info = drawdown_detalhado(precos)
    max_dd = dd_info["max_drawdown"]

    rf_p = (1.0 + rf_anual) ** (1.0 / periodos_ano) - 1.0
    dd_dev = downside_deviation(rets, mar_periodo=rf_p, periodos_ano=periodos_ano)

    sharpe = ((ret_aa - rf_anual) / vol_aa) if (ret_aa is not None and vol_aa and vol_aa > 1e-12) else None
    sortino = ((ret_aa - rf_anual) / dd_dev) if (ret_aa is not None and dd_dev and dd_dev > 1e-12) else None
    calmar = (ret_aa / abs(max_dd)) if (ret_aa is not None and max_dd is not None and abs(max_dd) > 1e-12) else None

    var95 = var_e_es_historico(rets, 0.95)
    skew = assimetria(rets)
    kurt = curtose_excesso(rets)

    capm = None
    if bench_precos and len(bench_precos) == len(precos):
        capm = beta_e_alpha(rets, retornos_simples(bench_precos), rf_anual=rf_anual, periodos_ano=periodos_ano)

    return {
        "status": "CALCULADO",
        "n_observacoes": n,
        "retorno_acumulado_pct": round(ret_acum * 100.0, 2) if ret_acum is not None else None,
        "retorno_anualizado_pct": round(ret_aa * 100.0, 2) if ret_aa is not None else None,
        "volatilidade_anualizada_pct": round(vol_aa * 100.0, 2) if vol_aa is not None else None,
        "downside_deviation_pct": round(dd_dev * 100.0, 2) if dd_dev is not None else None,
        "sharpe": round(sharpe, 3) if sharpe is not None else None,
        "sortino": round(sortino, 3) if sortino is not None else None,
        "calmar": round(calmar, 3) if calmar is not None else None,
        "max_drawdown_pct": round(max_dd * 100.0, 2) if max_dd is not None else None,
        "tempo_recuperacao_dias": dd_info["tempo_recuperacao"],
        "recuperado": dd_info["recuperado"],
        "var_95_diario_pct": round(var95["var"] * 100.0, 2) if var95.get("var") is not None else None,
        "expected_shortfall_95_pct": round(var95["expected_shortfall"] * 100.0, 2) if var95.get("expected_shortfall") is not None else None,
        "assimetria": round(skew, 3) if skew is not None else None,
        "curtose_excesso": round(kurt, 3) if kurt is not None else None,
        "beta": capm["beta"] if capm else None,
        "alpha_anual_pct": round(capm["alpha_anual"] * 100.0, 2) if (capm and capm.get("alpha_anual") is not None) else None,
    }


# ============================================================================
# CONCENTRAÇÃO (HHI por ativo, emissor, setor canônico e classe)
# ============================================================================

def calcular_hhi(pesos_pct: list[float]) -> dict:
    """Calcula HHI (0 a 10.000) e número efetivo de posições (1 / Σ w_i²)."""
    validos = [p for p in pesos_pct if p > 0]
    if not validos:
        return {"hhi": 0.0, "n_efetivo": 0.0, "diagnostico": "Carteira vazia"}
    soma = sum(validos)
    ws = [p / soma for p in validos]
    hhi = sum((w * 100.0) ** 2 for w in ws)
    n_efet = 1.0 / sum(w ** 2 for w in ws)
    if hhi < 1500:
        diag = "Boa diversificação (HHI < 1.500)"
    elif hhi < 2500:
        diag = "Concentração moderada (1.500 ≤ HHI < 2.500)"
    else:
        diag = "Alta concentração (HHI ≥ 2.500)"
    return {"hhi": round(hhi, 1), "n_efetivo": round(n_efet, 2), "diagnostico": diag}


def concentracao_multidimensional(itens: list[dict]) -> dict:
    """Calcula HHI por ativo, por companhia emissora (agrupando PETR3+PETR4), por setor canônico e por classe."""
    total = sum(float(it.get("valor_atual") or 0) for it in itens)
    if total <= 0:
        vazio = {"hhi": 0.0, "n_efetivo": 0.0, "diagnostico": "Carteira vazia"}
        return {"por_ativo": vazio, "por_emissor": vazio, "por_setor": vazio, "por_classe": vazio, "emissores_agrupados": []}

    por_ativo, por_emissor, por_setor, por_classe = {}, {}, {}, {}
    tickers_por_emissor: dict[str, list[str]] = {}

    for it in itens:
        v = float(it.get("valor_atual") or 0)
        if v <= 0:
            continue
        tk = it.get("ticker", "")
        em = it.get("emissor_id") or tk
        st = it.get("setor_id") or it.get("setor") or "outros"
        cl = it.get("classe") or "outros"
        por_ativo[tk] = por_ativo.get(tk, 0.0) + v
        por_emissor[em] = por_emissor.get(em, 0.0) + v
        por_setor[st] = por_setor.get(st, 0.0) + v
        por_classe[cl] = por_classe.get(cl, 0.0) + v
        tickers_por_emissor.setdefault(em, [])
        if tk not in tickers_por_emissor[em]:
            tickers_por_emissor[em].append(tk)

    agrupados = [
        {"emissor_id": em, "tickers": tks, "peso_pct": round(por_emissor[em] / total * 100.0, 2)}
        for em, tks in tickers_por_emissor.items()
        if len(tks) > 1
    ]

    return {
        "por_ativo": calcular_hhi([v / total * 100.0 for v in por_ativo.values()]),
        "por_emissor": calcular_hhi([v / total * 100.0 for v in por_emissor.values()]),
        "por_setor": calcular_hhi([v / total * 100.0 for v in por_setor.values()]),
        "por_classe": calcular_hhi([v / total * 100.0 for v in por_classe.values()]),
        "emissores_agrupados": agrupados,
    }


# ============================================================================
# ÁLGEBRA LINEAR (Gauss-Jordan c/ pivoteamento + detecção de matriz singular)
# ============================================================================

def resolver_sistema_linear(A: list[list[float]], b: list[float], eps: float = 1e-12) -> list[float] | None:
    """Resolve Ax = b via eliminação de Gauss com pivoteamento parcial. Retorna None se singular."""
    n = len(A)
    if n == 0 or len(b) != n:
        return None
    M = [list(map(float, A[i])) + [float(b[i])] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < eps:
            return None
        M[col], M[piv] = M[piv], M[col]
        div = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= div
        for r in range(n):
            if r == col:
                continue
            f = M[r][col]
            if f != 0.0:
                for j in range(col, n + 1):
                    M[r][j] -= f * M[col][j]
    return [M[i][n] for i in range(n)]


def inverter_matriz(A: list[list[float]], eps: float = 1e-12) -> list[list[float]] | None:
    """Inverte matriz quadrada via Gauss-Jordan. Retorna None se singular."""
    n = len(A)
    if n == 0:
        return None
    M = [list(map(float, A[i])) + [1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < eps:
            return None
        M[col], M[piv] = M[piv], M[col]
        div = M[col][col]
        for j in range(2 * n):
            M[col][j] /= div
        for r in range(n):
            if r == col:
                continue
            f = M[r][col]
            if f != 0.0:
                for j in range(2 * n):
                    M[r][j] -= f * M[col][j]
    return [row[n:] for row in M]


def matriz_covariancia(series_retornos: list[list[float]], periodos_ano: int = 252) -> list[list[float]]:
    k = len(series_retornos)
    mat = [[0.0] * k for _ in range(k)]
    for i in range(k):
        for j in range(i, k):
            c = covariancia(series_retornos[i], series_retornos[j]) or 0.0
            c_aa = c * periodos_ano
            mat[i][j] = c_aa
            mat[j][i] = c_aa
    return mat


def matriz_correlacao(series_retornos: list[list[float]]) -> list[list[float | None]]:
    k = len(series_retornos)
    mat: list[list[float | None]] = [[None] * k for _ in range(k)]
    for i in range(k):
        mat[i][i] = 1.0
        for j in range(i + 1, k):
            r = correlacao_pearson(series_retornos[i], series_retornos[j])
            val = round(r, 4) if r is not None else None
            mat[i][j] = val
            mat[j][i] = val
    return mat


def _projetar_simplex(w: list[float]) -> list[float]:
    """Projeção euclidiana no simplex {w >= 0, sum(w) = 1} (Duchi et al., 2008)."""
    u = sorted(w, reverse=True)
    cssv = 0.0
    rho = -1
    for i, ui in enumerate(u):
        cssv += ui
        t = (cssv - 1.0) / (i + 1)
        if ui - t > 0:
            rho = i
    theta = (sum(u[: rho + 1]) - 1.0) / (rho + 1)
    return [max(0.0, wi - theta) for wi in w]


def markowitz_carteira(
    tickers: list[str],
    pesos_atuais: list[float],
    series_retornos: list[list[float]],
    periodos_ano: int = 252,
) -> dict:
    """Análise real de Média-Variância (Harry Markowitz):
    - Matriz de covariância e correlação.
    - Volatilidade conjunta sqrt(w^T Σ w) e retorno esperado w^T μ.
    - Contribuição marginal e percentual ao risco de cada ativo.
    - Benefício da diversificação (Σ w_i σ_i - σ_p).
    - Carteira teórica de mínima variância (long-only) e pontos da fronteira eficiente.
    """
    k = len(tickers)
    if k < 2 or any(len(s) < 10 for s in series_retornos):
        return {
            "status": "INDISPONIVEL",
            "motivo": "Necessário ao menos 2 ativos com mínimo de 10 retornos históricos alinhados.",
        }

    # Normaliza pesos
    sw = sum(max(0.0, p) for p in pesos_atuais)
    if sw <= 0:
        return {"status": "INDISPONIVEL", "motivo": "Pesos inválidos."}
    w = [max(0.0, p) / sw for p in pesos_atuais]

    cov = matriz_covariancia(series_retornos, periodos_ano=periodos_ano)
    corr = matriz_correlacao(series_retornos)
    mu = [(media(s) or 0.0) * periodos_ano for s in series_retornos]

    def port_var(ws: list[float]) -> float:
        total = 0.0
        for i in range(k):
            for j in range(k):
                total += ws[i] * ws[j] * cov[i][j]
        return max(0.0, total)

    var_p = port_var(w)
    vol_p = math.sqrt(var_p)
    ret_p = sum(w[i] * mu[i] for i in range(k))

    # Contribuicao marginal e percentual ao risco
    vols_ind = [math.sqrt(max(0.0, cov[i][i])) for i in range(k)]
    vol_ponderada = sum(w[i] * vols_ind[i] for i in range(k))
    beneficio_div = max(0.0, vol_ponderada - vol_p)

    contrib_risco = []
    for i in range(k):
        sigma_w_i = sum(cov[i][j] * w[j] for j in range(k))
        mcr = (sigma_w_i / vol_p) if vol_p > 1e-12 else 0.0
        rc = w[i] * mcr
        rc_pct = (rc / vol_p * 100.0) if vol_p > 1e-12 else 0.0
        contrib_risco.append({
            "ticker": tickers[i],
            "peso_pct": round(w[i] * 100.0, 2),
            "vol_individual_pct": round(vols_ind[i] * 100.0, 2),
            "contribuicao_marginal": round(mcr * 100.0, 2),
            "contribuicao_risco_pct": round(rc_pct, 2),
        })

    # Carteira teorica de minima variancia (long-only via gradiente projetado no simplex)
    w_mv = [1.0 / k] * k
    lr = 0.25 / max(1e-6, max(cov[i][i] for i in range(k)))
    for _ in range(300):
        grad = [2.0 * sum(cov[i][j] * w_mv[j] for j in range(k)) for i in range(k)]
        w_mv = _projetar_simplex([w_mv[i] - lr * grad[i] for i in range(k)])
    vol_mv = math.sqrt(port_var(w_mv))
    ret_mv = sum(w_mv[i] * mu[i] for i in range(k))

    # Fronteira eficiente (6 pontos combinando aversao ao risco lambda)
    fronteira = []
    for lam in (0.0, 0.2, 0.5, 1.0, 2.5, 6.0):
        wf = list(w_mv)
        for _ in range(250):
            grad = [2.0 * sum(cov[i][j] * wf[j] for j in range(k)) - lam * mu[i] for i in range(k)]
            wf = _projetar_simplex([wf[i] - lr * grad[i] for i in range(k)])
        fronteira.append({
            "volatilidade_pct": round(math.sqrt(port_var(wf)) * 100.0, 2),
            "retorno_esperado_pct": round(sum(wf[i] * mu[i] for i in range(k)) * 100.0, 2),
            "pesos": {tickers[i]: round(wf[i] * 100.0, 1) for i in range(k)},
        })

    return {
        "status": "CALCULADO",
        "aviso": "Estudo matemático de média-variância com base em retornos históricos — não constitui recomendação de alocação.",
        "n_ativos": k,
        "n_observacoes": min(len(s) for s in series_retornos),
        "tickers": tickers,
        "carteira_atual": {
            "retorno_esperado_anual_pct": round(ret_p * 100.0, 2),
            "volatilidade_anual_pct": round(vol_p * 100.0, 2),
            "volatilidade_sem_diversificacao_pct": round(vol_ponderada * 100.0, 2),
            "beneficio_diversificacao_pp": round(beneficio_div * 100.0, 2),
        },
        "minima_variancia_teorica": {
            "retorno_esperado_anual_pct": round(ret_mv * 100.0, 2),
            "volatilidade_anual_pct": round(vol_mv * 100.0, 2),
            "pesos": {tickers[i]: round(w_mv[i] * 100.0, 1) for i in range(k)},
        },
        "contribuicao_risco": sorted(contrib_risco, key=lambda x: x["contribuicao_risco_pct"], reverse=True),
        "matriz_correlacao": corr,
        "fronteira_eficiente": fronteira,
        "como_calculamos": {
            "formula": "E(Rp) = wᵀμ  |  σp = √(wᵀΣw)  |  MCR_i = (Σw)_i / σp",
            "frequencia": "Diária anualizada (252 DU)",
            "n_observacoes": min(len(s) for s in series_retornos),
            "premissas": "Retornos históricos estacionários; restrição long-only (w ≥ 0, Σw = 1).",
            "limitacoes": "Em crises sistêmicas (2008, Covid 2020), correlações tendem a convergir para 1.",
        },
    }
