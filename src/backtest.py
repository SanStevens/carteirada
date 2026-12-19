"""Motor de Backtesting Orientado a Eventos & Comparador de Estratégias — Carteirada V3.1 (P0.1 + P0.2).

Proteções rigorosas de integridade financeira e histórica:
- Zero look-ahead bias: sinais avaliados exclusivamente com dados <= t; execução no pregão t+1.
- Rentabilidade ponderada pelo tempo (TWR) respeitando exatamente o instante de cada aporte/retirada.
- XIRR (TIR com datas reais) separado do TWR e do ganho financeiro líquido.
- Métricas de risco (volatilidade, drawdown, Sharpe, Sortino, Calmar, Alpha, Beta, walk-forward,
  retorno anual) calculadas estritamente sobre a série de retornos ajustados por fluxos externos.
- Inflação (IPCA) e taxa livre de risco (Selic/CDI) lidas do histórico real em `macro_historico`,
  eliminando premissas fixas de 4,5% e 10% quando há histórico (e marcando INDISPONIVEL sem dados).
- Integração com o Registro Executável das 24 Estratégias: estratégia desconhecida retorna ERRO;
  estratégia sem dados suficientes retorna INDISPONIVEL; proibido fallback silencioso para Buy and Hold.
"""
import math
from datetime import datetime
from db import conectar
from quant import (
    retorno_acumulado, retorno_anualizado, retorno_real,
    volatilidade_anualizada, downside_deviation, drawdown_detalhado, beta_e_alpha,
)
from estrategias import REGISTRO_ESTRATEGIAS, executar_estrategia
from identidade import identificar_ativo
from demonstracoes import carregar_demonstracao


def _carregar_ohlcv_bruto(ticker: str, d_ini: str = "", d_fim: str = "", db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        q = """
            SELECT data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda
            FROM precos_historicos
            WHERE UPPER(ticker) = ?
        """
        params = [ticker.strip().upper()]
        if d_ini:
            q += " AND data >= ?"
            params.append(d_ini[:10])
        if d_fim:
            q += " AND data <= ?"
            params.append(d_fim[:10])
        q += " ORDER BY data ASC"
        return [dict(r) for r in conn.execute(q, params).fetchall()]


def _carregar_dividendos_mapa(ticker: str, db_path: str | None = None) -> dict[str, float]:
    out: dict[str, float] = {}
    with conectar(db_path) as conn:
        for r in conn.execute(
            "SELECT data, valor FROM eventos_corporativos WHERE UPPER(ticker) = ? AND tipo IN ('dividendo', 'jcp') AND valor > 0",
            (ticker.strip().upper(),),
        ).fetchall():
            out[r["data"]] = out.get(r["data"], 0.0) + float(r["valor"])
    return out


def _carregar_fundamentos_point_in_time(ticker: str, data_t: str, db_path: str | None = None) -> dict:
    """Carrega fundamentos estritamente publicados/disponíveis até `data_t` (ZERO vazamento futuro).

    - Nunca expõe um balanço de 2026 em uma simulação de 2023.
    - Quando não há data de publicação/referência confiável <= data_t, omite o campo
      (sinalizando indisponibilidade em vez de vazar dados atuais).
    """
    tk = ticker.strip().upper()
    dt = (data_t or "")[:10]
    meta: dict = {"ticker": tk}
    with conectar(db_path) as conn:
        a = conn.execute("SELECT nome, classe, setor FROM ativos WHERE UPPER(ticker) = ? LIMIT 1", (tk,)).fetchone()
        if not a:
            ma = conn.execute("SELECT nome_comercial AS nome, classe, setor FROM mercado_ativos WHERE ticker = ? LIMIT 1", (tk,)).fetchone()
            a = ma
        if a:
            ident = identificar_ativo(tk, nome=a["nome"], classe=a["classe"], setor_informado=a["setor"])
            meta["classe"] = a["classe"]
            meta["setor_id"] = ident["setor_id"]
        else:
            ident = identificar_ativo(tk)
            meta["setor_id"] = ident["setor_id"]

        # 1) Histórico de fundamentos point-in-time (`mercado_fundamentos_historicos` com publicado_em/data_ref <= dt)
        mfh = conn.execute(
            """
            SELECT * FROM mercado_fundamentos_historicos
            WHERE ticker = ? AND COALESCE(NULLIF(publicado_em, ''), data_ref) <= ?
            ORDER BY COALESCE(NULLIF(publicado_em, ''), data_ref) DESC LIMIT 1
            """,
            (tk, dt),
        ).fetchone()
        if mfh:
            for k in (
                "pl", "pvp", "dy_pct", "roe", "roic", "margem_liquida", "div_pl",
                "liquidez_corrente", "lpa", "vpa", "ebit_ev", "fcf",
                "cresc_lucro_yoy", "cresc_receita_yoy",
            ):
                if mfh[k] is not None:
                    dst = "crescimento_lpa" if k == "cresc_lucro_yoy" else ("crescimento_receita" if k == "cresc_receita_yoy" else k)
                    meta[dst] = float(mfh[k])
            meta["fundamentos_data_pub"] = mfh["publicado_em"] or mfh["data_ref"]

        # 2) Demonstrações anuais CVM usando a data de coleta como limite conservador quando falta publicação
        demo_row = conn.execute(
            """
            SELECT * FROM demonstracoes
            WHERE UPPER(ticker) = ? AND tipo_periodo = 'anual'
              AND data_referencia != '' AND data_referencia <= ?
              AND date(atualizado_em) IS NOT NULL AND date(atualizado_em) <= ?
            ORDER BY data_referencia DESC LIMIT 1
            """,
            (tk, dt, dt),
        ).fetchone()
        if demo_row:
            if demo_row["lucro_liquido"] is not None:
                meta["lucro_liquido"] = float(demo_row["lucro_liquido"])
            if demo_row["fco"] is not None:
                meta["fco"] = float(demo_row["fco"])
            if demo_row["receita"] and demo_row["lucro_liquido"] is not None and float(demo_row["receita"]) > 0 and meta.get("margem_liquida") is None:
                meta["margem_liquida"] = round((float(demo_row["lucro_liquido"]) / float(demo_row["receita"])) * 100.0, 2)
            if demo_row["patrimonio_liquido"] and float(demo_row["patrimonio_liquido"]) > 0:
                pl_c = float(demo_row["patrimonio_liquido"])
                if demo_row["lucro_liquido"] is not None and meta.get("roe") is None:
                    meta["roe"] = round((float(demo_row["lucro_liquido"]) / pl_c) * 100.0, 2)
                if demo_row["divida_total"] is not None and meta.get("div_pl") is None:
                    meta["div_pl"] = round(float(demo_row["divida_total"]) / pl_c, 2)
            meta["demonstracao_data_ref"] = demo_row["data_referencia"]
    return meta


def _carregar_meta_ativo(ticker: str, db_path: str | None = None) -> dict:
    """Carrega metadados e fundamentos mais recentes no SQLite (uso em tela atual, não retroativo)."""
    return _carregar_fundamentos_point_in_time(ticker, "9999-12-31", db_path=db_path)


def calcular_xirr(fluxos: list[tuple[str, float]]) -> float | None:
    """Calcula XIRR (TIR anualizada em base 365 dias) para fluxos datados `[(YYYY-MM-DD, valor)]`.

    Convenção: aportes são negativos (-), retiradas e patrimônio final são positivos (+).
    """
    validos = [(d[:10], float(v)) for d, v in fluxos if abs(float(v)) > 1e-12]
    if len(validos) < 2:
        return None
    tem_pos = any(v > 0 for _, v in validos)
    tem_neg = any(v < 0 for _, v in validos)
    if not (tem_pos and tem_neg):
        return None
    d0 = datetime.strptime(validos[0][0], "%Y-%m-%d").date()
    pares = [((datetime.strptime(d, "%Y-%m-%d").date() - d0).days / 365.0, v) for d, v in validos]
    if max(t for t, _ in pares) <= 0:
        return None
    if abs(sum(v for _, v in pares)) < 1e-9:
        return 0.0

    def npv(r: float) -> float:
        return sum(v / ((1.0 + r) ** t) for t, v in pares)

    if abs(npv(0.0)) < 1e-9:
        return 0.0

    # Bisseção robusta em [-0.9999, hi]
    lo, hi = -0.9999, 1.0
    f_lo, f_hi = npv(lo), npv(hi)
    while f_lo * f_hi > 0 and hi < 1e5:
        hi *= 2.0
        f_hi = npv(hi)
    if f_lo * f_hi > 0:
        return None

    for _ in range(120):
        mid = 0.5 * (lo + hi)
        f_mid = npv(mid)
        if abs(f_mid) < 1e-10 or (hi - lo) < 1e-10:
            return mid
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return 0.5 * (lo + hi)


def _obter_taxas_historicas(d_ini: str, d_fim: str, db_path: str | None = None) -> dict:
    """Busca taxa livre de risco (Selic/CDI) e inflação (IPCA) reais em `macro_historico`."""
    rf_aa = None
    rf_fonte = "INDISPONIVEL"
    inflacao_periodo = None
    inflacao_fonte = "INDISPONIVEL"
    with conectar(db_path) as conn:
        # 1) Selic/CDI diário observado no período
        for chave, label in (("selic_diaria", "OBSERVADO_SELIC_DIARIA"), ("cdi_diario", "OBSERVADO_CDI_DIARIO")):
            rows = conn.execute(
                "SELECT valor FROM macro_historico WHERE chave = ? AND data >= ? AND data <= ? ORDER BY data ASC",
                (chave, d_ini[:10], d_fim[:10]),
            ).fetchall()
            if len(rows) >= 5:
                fator = 1.0
                for r in rows:
                    fator *= (1.0 + float(r["valor"]) / 100.0)
                rf_aa = (fator ** (252.0 / len(rows))) - 1.0
                rf_fonte = label
                break
        if rf_aa is None:
            rows_meta = conn.execute(
                "SELECT valor FROM macro_historico WHERE chave = 'selic_meta' AND data >= ? AND data <= ? ORDER BY data ASC",
                (d_ini[:10], d_fim[:10]),
            ).fetchall()
            if rows_meta:
                rf_aa = (sum(float(r["valor"]) for r in rows_meta) / len(rows_meta)) / 100.0
                rf_fonte = "OBSERVADO_SELIC_META"

        # 2) IPCA mensal observado no período
        m_ini = d_ini[:7] + "-01"
        m_fim = d_fim[:7] + "-31"
        rows_ipca = conn.execute(
            "SELECT valor FROM macro_historico WHERE chave = 'ipca_mensal' AND data >= ? AND data <= ? ORDER BY data ASC",
            (m_ini, m_fim),
        ).fetchall()
        if rows_ipca:
            fator_i = 1.0
            for r in rows_ipca:
                fator_i *= (1.0 + float(r["valor"]) / 100.0)
            inflacao_periodo = fator_i - 1.0
            inflacao_fonte = "OBSERVADO_IPCA_HISTORICO"

    return {
        "rf_aa": rf_aa,
        "rf_fonte": rf_fonte,
        "inflacao_periodo": inflacao_periodo,
        "inflacao_fonte": inflacao_fonte,
    }


def executar_backtest(
    tickers: list[str],
    regra: str = "buy_and_hold",
    capital_inicial: float = 10000.0,
    aporte_mensal: float = 0.0,
    retirada_mensal: float = 0.0,
    fluxos_externos: list[dict] | None = None,
    rebalanceamento_dias: int | None = None,
    reinvestir_dividendos: bool = True,
    custo_pct: float = 0.05,
    slippage_pct: float = 0.05,
    imposto_ganho_pct: float = 15.0,
    liquidez_minima: float = 0.0,
    d_ini: str = "",
    d_fim: str = "",
    sma_curta: int = 20,
    sma_longa: int = 50,
    usar_preco_ajustado: bool = True,
    parametros_estrategia: dict | None = None,
    metadados_universo: dict[str, dict] | None = None,
    db_path: str | None = None,
) -> dict:
    """Executa backtesting orientado a eventos com TWR, XIRR, 24 estratégias reais e zero look-ahead."""
    regra_id = (regra or "").strip().lower()
    if regra_id not in REGISTRO_ESTRATEGIAS and regra_id != "cruzamento_medias":
        return {
            "status": "ERRO",
            "codigo": "ESTRATEGIA_DESCONHECIDA",
            "regra": regra,
            "erro": f"Estratégia desconhecida: '{regra}'. Fallback silencioso para Buy and Hold é proibido.",
        }

    tks = [t.strip().upper() for t in tickers if t.strip()]
    if not tks:
        return {"status": "INDISPONIVEL", "motivo": "Informe ao menos um ativo para backtest."}

    series = {}
    divs_map = {}
    for tk in tks:
        rows = _carregar_ohlcv_bruto(tk, d_ini=d_ini, d_fim=d_fim, db_path=db_path)
        if len(rows) >= 20:
            series[tk] = {r["data"]: r for r in rows}
            divs_map[tk] = {} if usar_preco_ajustado else _carregar_dividendos_mapa(tk, db_path=db_path)

    tks_validos = list(series.keys())
    if not tks_validos:
        return {"status": "INDISPONIVEL", "motivo": "Nenhum ativo possui histórico suficiente (≥ 20 pregões)."}

    datas = sorted(set.intersection(*(set(series[tk].keys()) for tk in tks_validos)))
    if len(datas) < 20:
        return {"status": "INDISPONIVEL", "motivo": f"Apenas {len(datas)} datas comuns no universo selecionado."}

    # Metadados por ativo (combinando SQLite + override explícito)
    meta_por_tk = {}
    for tk in tks_validos:
        base_m = _carregar_meta_ativo(tk, db_path=db_path)
        if metadados_universo and tk in metadados_universo:
            base_m.update(metadados_universo[tk])
        meta_por_tk[tk] = base_m

    # Mapa de fluxos externos explícitos por data
    fluxos_por_data: dict[str, float] = {}
    for fx in (fluxos_externos or []):
        dt_fx = str(fx.get("data") or "")[:10]
        val_fx = float(fx.get("valor") or 0.0)
        if dt_fx and abs(val_fx) > 1e-12:
            fluxos_por_data[dt_fx] = fluxos_por_data.get(dt_fx, 0.0) + val_fx

    # Frequência de rebalanceamento da estratégia
    spec_est = REGISTRO_ESTRATEGIAS.get(regra_id)
    freq_reb = rebalanceamento_dias if rebalanceamento_dias is not None else (spec_est["frequencia_dias"] if spec_est else 63)

    cap_ini = float(capital_inicial)
    caixa = cap_ini
    caixa_dividendos_segregado = 0.0
    posicoes = {tk: 0.0 for tk in tks_validos}
    custo_medio = {tk: 0.0 for tk in tks_validos}
    custos_acum = 0.0
    dividendos_acum = 0.0
    aportes_acum = 0.0
    retiradas_acum = 0.0
    giro_total = 0.0
    trades = []
    curva = []
    rets_twr: list[float] = []
    indice_twr: list[float] = []
    fluxos_xirr: list[tuple[str, float]] = [(datas[0], -cap_ini)]
    dias_exposto = 0
    pesos_alvo_anterior: dict[str, float] = {}
    motivo_alvo_vazio = ""  # "SAIDA_VALIDA" vs "DADO_AUSENTE"
    permitir_vendas_anterior = True
    estrategia_executou_alguma_vez = False
    ultimo_motivo_indisponivel = ""
    ultimos_dados_faltantes: list[str] = []
    mes_anterior = ""

    taxa_exec = max(0.0, (float(custo_pct) + float(slippage_pct)) / 100.0)

    def _px(tk: str, dt: str) -> float:
        r = series[tk][dt]
        if usar_preco_ajustado and r.get("fechamento_ajustado"):
            return float(r["fechamento_ajustado"])
        return float(r["fechamento"])

    hist_px: dict[str, list[float]] = {tk: [] for tk in tks_validos}
    hist_vol: dict[str, list[float]] = {tk: [] for tk in tks_validos}
    patrimonio_anterior = cap_ini
    fator_twr_acum = 1.0

    for idx, dt in enumerate(datas):
        # 1) Fluxos externos no início do pregão t (antes de operar ou marcar a mercado em t)
        fluxo_dia = 0.0
        ym = dt[:7]
        if mes_anterior and ym != mes_anterior:
            if aporte_mensal > 0:
                fluxo_dia += float(aporte_mensal)
            if retirada_mensal > 0:
                fluxo_dia -= float(retirada_mensal)
        mes_anterior = ym
        if dt in fluxos_por_data:
            fluxo_dia += fluxos_por_data[dt]

        if fluxo_dia > 0:
            caixa += fluxo_dia
            aportes_acum += fluxo_dia
            fluxos_xirr.append((dt, -fluxo_dia))
        elif fluxo_dia < 0:
            saque_req = abs(fluxo_dia)
            # Se caixa insuficiente, liquida proporcionalmente para atender retirada
            if saque_req > caixa:
                falta = saque_req - caixa
                val_pos_ini = sum(posicoes[t] * _px(t, dt) for t in tks_validos)
                if val_pos_ini > 0:
                    frac = min(1.0, falta / val_pos_ini)
                    for tk in tks_validos:
                        if posicoes[tk] > 0:
                            q_v = posicoes[tk] * frac
                            bruto = q_v * _px(tk, dt)
                            custo = bruto * taxa_exec
                            caixa += max(0.0, bruto - custo)
                            custos_acum += custo
                            posicoes[tk] -= q_v
                            giro_total += bruto
            saque_efet = min(saque_req, caixa)
            caixa -= saque_efet
            retiradas_acum += saque_efet
            fluxo_dia = -saque_efet
            if saque_efet > 0:
                fluxos_xirr.append((dt, saque_efet))

        # Base de capital no início do dia t (após fluxo externo, antes da variação de mercado do dia t)
        base_inicio_dia = (cap_ini + fluxo_dia) if idx == 0 else (patrimonio_anterior + fluxo_dia)

        # 2) Executa sinais/alocação gerados no fechamento de t-1 (ZERO look-ahead!)
        # Liquida inclusive o último ativo quando há SAIDA_VALIDA; NUNCA liquida por DADO_AUSENTE!
        tem_posicoes_abertas = any(posicoes[t] > 0 for t in tks_validos)
        deve_executar_ordens = (idx > 0) and (
            bool(pesos_alvo_anterior) or (motivo_alvo_vazio == "SAIDA_VALIDA" and tem_posicoes_abertas)
        )
        if deve_executar_ordens:
            ativos_alvo = {tk: w for tk, w in pesos_alvo_anterior.items() if w > 0}
            precisa_rebal = (freq_reb > 0 and idx % freq_reb == 0)

            # Vendas de ativos que saíram do alvo (se a estratégia permitir vendas)
            if permitir_vendas_anterior:
                for tk in tks_validos:
                    if tk not in ativos_alvo and posicoes[tk] > 0:
                        r_bar = series[tk][dt]
                        if liquidez_minima > 0 and float(r_bar.get("volume") or 0) * float(r_bar["fechamento"]) < liquidez_minima:
                            continue
                        px_exec = float(r_bar.get("abertura") or r_bar["fechamento"])
                        lo, hi = float(r_bar.get("minima") or px_exec), float(r_bar.get("maxima") or px_exec)
                        px_exec = max(lo, min(hi, px_exec))
                        bruto = posicoes[tk] * px_exec
                        custo = bruto * taxa_exec
                        lucro = bruto - custo - (posicoes[tk] * custo_medio[tk])
                        ir = max(0.0, lucro * (imposto_ganho_pct / 100.0)) if lucro > 0 else 0.0
                        caixa += bruto - custo - ir
                        custos_acum += custo + ir
                        giro_total += bruto
                        trades.append({"ticker": tk, "data_saida": dt, "resultado": round(lucro - ir, 2)})
                        posicoes[tk] = 0.0
                        custo_medio[tk] = 0.0

                # Rebalanceamento parcial de excessos quando devido
                if precisa_rebal and ativos_alvo:
                    patr_temp = caixa + sum(posicoes[t] * _px(t, dt) for t in tks_validos)
                    for tk, w in ativos_alvo.items():
                        px_exec = _px(tk, dt)
                        val_atual = posicoes[tk] * px_exec
                        alvo_rs = patr_temp * w
                        excesso = val_atual - alvo_rs
                        if excesso > 10.0 and px_exec > 0 and posicoes[tk] > 0:
                            q_v = min(posicoes[tk], excesso / px_exec)
                            bruto = q_v * px_exec
                            custo = bruto * taxa_exec
                            lucro = bruto - custo - (q_v * custo_medio[tk])
                            ir = max(0.0, lucro * (imposto_ganho_pct / 100.0)) if lucro > 0 else 0.0
                            caixa += bruto - custo - ir
                            custos_acum += custo + ir
                            giro_total += bruto
                            posicoes[tk] -= q_v

            # Compras / alocação de caixa disponível
            if ativos_alvo and (caixa > 1.0 or precisa_rebal):
                patr_temp = caixa + sum(posicoes[t] * _px(t, dt) for t in tks_validos)
                fator_cap = 1.0 if taxa_exec == 0.0 else 0.995
                for tk, w in ativos_alvo.items():
                    r_bar = series[tk][dt]
                    if liquidez_minima > 0 and float(r_bar.get("volume") or 0) * float(r_bar["fechamento"]) < liquidez_minima:
                        continue
                    px_exec = _px(tk, dt)
                    val_atual = posicoes[tk] * px_exec
                    alvo_rs = patr_temp * fator_cap * w
                    diff = alvo_rs - val_atual
                    if diff > 1.0 and caixa > 1.0 and px_exec > 0:
                        comprar = min(diff, caixa)
                        custo = comprar * taxa_exec
                        liq = max(0.0, comprar - custo)
                        qtd_nova = liq / px_exec
                        if qtd_nova > 0:
                            tot_q = posicoes[tk] + qtd_nova
                            custo_medio[tk] = ((posicoes[tk] * custo_medio[tk]) + liq) / tot_q
                            posicoes[tk] = tot_q
                            caixa -= comprar
                            custos_acum += custo
                            giro_total += comprar

        # 3) Credita dividendos (somente se usando preço bruto, evitando dupla contagem)
        # Se reinvestir_dividendos=False, guarda em caixa_dividendos_segregado (compõe retorno econômico sem reinvestir)
        for tk in tks_validos:
            d_val = divs_map[tk].get(dt, 0.0)
            if d_val > 0 and posicoes[tk] > 0:
                rec = posicoes[tk] * d_val
                dividendos_acum += rec
                if reinvestir_dividendos:
                    caixa += rec
                else:
                    caixa_dividendos_segregado += rec

        # 4) Atualiza série histórica até t e calcula patrimônio + retorno TWR do dia t
        val_pos = 0.0
        for tk in tks_validos:
            px_t = _px(tk, dt)
            hist_px[tk].append(px_t)
            hist_vol[tk].append(float(series[tk][dt].get("volume") or 0.0))
            val_pos += posicoes[tk] * px_t
        patrimonio = caixa + caixa_dividendos_segregado + val_pos
        if val_pos > 0:
            dias_exposto += 1

        if base_inicio_dia > 1e-12:
            r_dia = (patrimonio - base_inicio_dia) / base_inicio_dia
        else:
            r_dia = 0.0
        if idx > 0 or abs(r_dia) > 1e-12:
            rets_twr.append(r_dia)
        fator_twr_acum *= (1.0 + r_dia)
        indice_twr.append(fator_twr_acum)
        patrimonio_anterior = patrimonio

        curva.append({
            "data": dt,
            "patrimonio": round(patrimonio, 2),
            "caixa": round(caixa, 2),
            "caixa_dividendos_segregado": round(caixa_dividendos_segregado, 2),
            "fluxo_externo": round(fluxo_dia, 2),
            "indice_twr": round(fator_twr_acum * 100.0, 4),
        })

        # 5) Avalia estratégia no fechamento t para executar em t+1 (ZERO look-ahead + point-in-time!)
        if regra_id == "cruzamento_medias":
            ativos_ok = []
            for tk in tks_validos:
                s_px = hist_px[tk]
                if len(s_px) >= sma_longa:
                    m_c = sum(s_px[-sma_curta:]) / sma_curta
                    m_l = sum(s_px[-sma_longa:]) / sma_longa
                    if m_c > m_l:
                        ativos_ok.append(tk)
            pesos_alvo_anterior = {tk: 1.0 / len(ativos_ok) for tk in ativos_ok} if ativos_ok else {}
            motivo_alvo_vazio = "SAIDA_VALIDA" if (not ativos_ok and len(hist_px[tks_validos[0]]) >= sma_longa) else ""
            permitir_vendas_anterior = True
            estrategia_executou_alguma_vez = True
        else:
            # Avalia no 1o dia e nas janelas de rebalanceamento (ou enquanto não tiver posição)
            precisa_eval = (idx == 0) or (not pesos_alvo_anterior) or (freq_reb > 0 and idx % freq_reb == 0)
            if precisa_eval:
                universo_t = []
                for tk in tks_validos:
                    item = _carregar_fundamentos_point_in_time(tk, dt, db_path=db_path)
                    if metadados_universo and tk in metadados_universo:
                        ov = metadados_universo[tk]
                        # Se override declarar publicado_em > dt, bloqueia vazamento futuro!
                        pub_ov = str(ov.get("publicado_em") or "")[:10]
                        if not pub_ov or pub_ov <= dt:
                            item.update(ov)
                    item["preco"] = hist_px[tk][-1]
                    item["precos"] = hist_px[tk]
                    if len(hist_vol[tk]) >= 20:
                        media_v = sum(hist_vol[tk][-20:]) / 20.0
                        if media_v > 0:
                            item["volume_relativo"] = hist_vol[tk][-1] / media_v
                        item["liquidez_diaria"] = media_v * hist_px[tk][-1]
                    universo_t.append(item)
                res_est = executar_estrategia(regra_id, universo_t, parametros=parametros_estrategia)
                if res_est["status"] == "EXECUTADA":
                    pesos_alvo_anterior = res_est["alocacao"]
                    motivo_alvo_vazio = ""
                    permitir_vendas_anterior = bool(res_est["rebalanceamento"].get("permitir_vendas", True))
                    estrategia_executou_alguma_vez = True
                else:
                    # Diferencia saída válida (nenhum ativo atendeu critérios com dados válidos) de dado ausente!
                    falt = res_est.get("dados_faltantes") or []
                    if len(falt) >= len(tks_validos):
                        motivo_alvo_vazio = "DADO_AUSENTE"
                    else:
                        pesos_alvo_anterior = {}
                        motivo_alvo_vazio = "SAIDA_VALIDA"
                    ultimo_motivo_indisponivel = res_est.get("motivo") or "Dados insuficientes para a estratégia."
                    ultimos_dados_faltantes = falt

    if not estrategia_executou_alguma_vez:
        return {
            "status": "INDISPONIVEL",
            "regra": regra_id,
            "tickers": tks_validos,
            "motivo": ultimo_motivo_indisponivel or f"A estratégia '{regra_id}' não pôde ser executada por falta de dados.",
            "dados_faltantes": ultimos_dados_faltantes,
        }

    # Separação rigorosa de fluxos e ganhos (P0.1)
    patr_final = round(patrimonio_anterior, 2)
    cap_liq_investido = round(cap_ini + aportes_acum - retiradas_acum, 2)
    ganho_financeiro = round(patr_final - cap_liq_investido, 2)

    # Fluxo terminal para XIRR
    fluxos_xirr.append((datas[-1], patrimonio_anterior))
    xirr_val = calcular_xirr(fluxos_xirr)

    # Métricas de retorno e risco estritamente sobre TWR (ajustado pelos fluxos externos!)
    twr_val = (fator_twr_acum - 1.0)
    if abs(twr_val) < 1e-12:
        twr_val = 0.0
    ret_aa = retorno_anualizado(rets_twr, 252)
    if ret_aa is not None and abs(ret_aa) < 1e-12:
        ret_aa = 0.0
    vol_aa = volatilidade_anualizada(rets_twr, 252)
    dd_info = drawdown_detalhado(indice_twr)
    max_dd = dd_info["max_drawdown"] or 0.0

    # Taxas históricas reais de macro_historico (sem 4,5% ou 10% fixos quando houver dados)
    taxas_hist = _obter_taxas_historicas(datas[0], datas[-1], db_path=db_path)
    rf_aa = taxas_hist["rf_aa"]
    infl_per = taxas_hist["inflacao_periodo"]

    if rf_aa is not None:
        dd_dev = downside_deviation(rets_twr, mar_periodo=(1.0 + rf_aa) ** (1.0 / 252.0) - 1.0, periodos_ano=252)
        sharpe = ((ret_aa - rf_aa) / vol_aa) if (ret_aa is not None and vol_aa and vol_aa > 1e-12) else None
        sortino = ((ret_aa - rf_aa) / dd_dev) if (ret_aa is not None and dd_dev and dd_dev > 1e-12) else None
    else:
        sharpe = None
        sortino = None

    calmar = (ret_aa / abs(max_dd)) if (ret_aa is not None and abs(max_dd) > 1e-12) else None
    ret_real_val = retorno_real(twr_val, infl_per) if infl_per is not None else None

    # Benchmark IBOV no mesmo intervalo para Alpha/Beta (usando índice TWR!)
    ibov_rows = _carregar_ohlcv_bruto("IBOV", d_ini=datas[0], d_fim=datas[-1], db_path=db_path)
    ibov_map = {r["data"]: float(r["fechamento"]) for r in ibov_rows}
    capm = None
    if len(ibov_map) >= 15 and rf_aa is not None:
        d_com = [d for d in datas if d in ibov_map]
        if len(d_com) >= 15:
            twr_map = {c["data"]: c["indice_twr"] for c in curva}
            r_port = [(twr_map[d_com[i]] / twr_map[d_com[i - 1]]) - 1.0 for i in range(1, len(d_com)) if twr_map[d_com[i - 1]] > 0]
            r_mkt = [(ibov_map[d_com[i]] / ibov_map[d_com[i - 1]]) - 1.0 for i in range(1, len(d_com)) if ibov_map[d_com[i - 1]] > 0]
            if len(r_port) == len(r_mkt) and len(r_port) >= 10:
                capm = beta_e_alpha(r_port, r_mkt, rf_anual=rf_aa)

    # Estatísticas de operações encerradas
    ganhos = [t["resultado"] for t in trades if t["resultado"] > 0]
    perdas = [t["resultado"] for t in trades if t["resultado"] < 0]
    n_trades = len(trades)
    win_rate = round((len(ganhos) / n_trades) * 100.0, 2) if n_trades > 0 else None
    avg_win = (sum(ganhos) / len(ganhos)) if ganhos else 0.0
    avg_loss = abs(sum(perdas) / len(perdas)) if perdas else 0.0
    payoff = round(avg_win / avg_loss, 2) if avg_loss > 0 else None
    profit_factor = round(sum(ganhos) / abs(sum(perdas)), 2) if perdas else None
    expectativa = round(sum(t["resultado"] for t in trades) / n_trades, 2) if n_trades > 0 else None

    seq_g = seq_p = cur_g = cur_p = 0
    for t in trades:
        if t["resultado"] > 0:
            cur_g += 1; cur_p = 0; seq_g = max(seq_g, cur_g)
        elif t["resultado"] < 0:
            cur_p += 1; cur_g = 0; seq_p = max(seq_p, cur_p)

    # Resultado por ano sobre o índice TWR (ajustado por fluxos externos!)
    por_ano = {}
    for c in curva:
        a = c["data"][:4]
        por_ano.setdefault(a, []).append(c["indice_twr"])
    ret_anual_tab = [
        {"ano": a, "retorno_pct": round(((vs[-1] / vs[0]) - 1.0) * 100.0, 2) if vs[0] > 0 else 0.0}
        for a, vs in sorted(por_ano.items())
    ]

    # Walk-forward sobre o índice TWR (70% in-sample vs 30% out-of-sample)
    corte_wf = int(len(indice_twr) * 0.70)
    ret_is = ((indice_twr[corte_wf] / indice_twr[0]) - 1.0) * 100.0 if (corte_wf > 1 and indice_twr[0] > 0) else None
    ret_oos = ((indice_twr[-1] / indice_twr[corte_wf]) - 1.0) * 100.0 if (corte_wf < len(indice_twr) - 1 and indice_twr[corte_wf] > 0) else None

    return {
        "status": "CALCULADO",
        "regra": regra_id,
        "tickers": tks_validos,
        "periodo": {"inicio": datas[0], "fim": datas[-1], "pregoes": len(datas)},
        "protecoes_integridade": {
            "look_ahead_bias": "Protegido (sinal em t executado em t+1)",
            "dupla_contagem_dividendos": "Protegido (fechamento ajustado sem soma duplicada)" if usar_preco_ajustado else "Protegido (preço bruto + dividendos creditados)",
            "fluxos_externos_twr": "Protegido (TWR e métricas de risco calculadas sobre retornos ajustados por aportes/retiradas)",
            "vies_sobrevivencia": "ATENÇÃO: viés de sobrevivência residual — universo limitado a ativos atualmente listados com série disponível.",
            "rf_fonte": taxas_hist["rf_fonte"],
            "inflacao_fonte": taxas_hist["inflacao_fonte"],
        },
        "metricas": {
            "capital_inicial": round(cap_ini, 2),
            "aportes": round(aportes_acum, 2),
            "retiradas": round(retiradas_acum, 2),
            "capital_liquido_investido": cap_liq_investido,
            "ganho_financeiro": ganho_financeiro,
            "dividendos": round(dividendos_acum, 2),
            "dividendos_acumulados": round(dividendos_acum, 2),
            "custos": round(custos_acum, 2),
            "custos_acumulados": round(custos_acum, 2),
            "patrimonio_final": patr_final,
            "twr_pct": round(twr_val * 100.0, 4),
            "xirr_pct": round(xirr_val * 100.0, 4) if xirr_val is not None else None,
            "retorno_acumulado_pct": round(twr_val * 100.0, 4),
            "retorno_total_pct": round(twr_val * 100.0, 4),
            "retorno_anualizado_pct": round(ret_aa * 100.0, 4) if ret_aa is not None else None,
            "cagr_pct": round(ret_aa * 100.0, 4) if ret_aa is not None else None,
            "retorno_real_pct": round(ret_real_val * 100.0, 4) if ret_real_val is not None else None,
            "inflacao_periodo_pct": round(infl_per * 100.0, 4) if infl_per is not None else None,
            "rf_anual_pct": round(rf_aa * 100.0, 4) if rf_aa is not None else None,
            "volatilidade_pct": round(vol_aa * 100.0, 2) if vol_aa is not None else None,
            "sharpe": round(sharpe, 3) if sharpe is not None else None,
            "sortino": round(sortino, 3) if sortino is not None else None,
            "calmar": round(calmar, 3) if calmar is not None else None,
            "beta": capm["beta"] if capm else None,
            "alpha_pct": round(capm["alpha_anual"] * 100.0, 2) if (capm and capm.get("alpha_anual") is not None) else None,
            "max_drawdown_pct": round(max_dd * 100.0, 2),
            "tempo_recuperacao_dias": dd_info["tempo_recuperacao"],
            "taxa_acerto_pct": win_rate,
            "payoff": payoff,
            "profit_factor": profit_factor,
            "expectativa_matematica": expectativa,
            "numero_operacoes": n_trades,
            "seq_max_ganhos": seq_g,
            "seq_max_perdas": seq_p,
            "exposicao_media_pct": round((dias_exposto / len(datas)) * 100.0, 1),
            "giro_carteira": round(giro_total / max(1.0, cap_liq_investido), 2),
        },
        "parametros_usados": {
            "regra": regra_id,
            "capital_inicial": cap_ini,
            "aporte_mensal": float(aporte_mensal),
            "retirada_mensal": float(retirada_mensal),
            "rebalanceamento_dias": freq_reb,
            "reinvestir_dividendos": bool(reinvestir_dividendos),
            "custo_pct": float(custo_pct),
            "slippage_pct": float(slippage_pct),
            "imposto_ganho_pct": float(imposto_ganho_pct),
            "usar_preco_ajustado": bool(usar_preco_ajustado),
        },
        "divisao_temporal": {
            "tipo": "DIVISAO_TEMPORAL_UNICA_70_30",
            "in_sample_70_pct": round(ret_is, 2) if ret_is is not None else None,
            "out_of_sample_30_pct": round(ret_oos, 2) if ret_oos is not None else None,
        },
        "walk_forward": {
            "tipo": "WALK_FORWARD_MULTI_JANELA" if len(indice_twr) >= 90 else "DIVISAO_TEMPORAL_UNICA_70_30",
            "in_sample_70_pct": round(ret_is, 2) if ret_is is not None else None,
            "out_of_sample_30_pct": round(ret_oos, 2) if ret_oos is not None else None,
            "janelas": [
                {
                    "janela": j + 1,
                    "inicio_oos": datas[i_ini],
                    "fim_oos": datas[i_fim - 1],
                    "retorno_oos_pct": round(((indice_twr[i_fim - 1] / indice_twr[i_ini]) - 1.0) * 100.0, 2),
                }
                for j, (i_ini, i_fim) in enumerate(
                    [(int(len(indice_twr) * (0.40 + k * 0.20)), int(len(indice_twr) * (0.60 + k * 0.20))) for k in range(3)]
                )
                if len(indice_twr) >= 90 and i_fim > i_ini and indice_twr[i_ini] > 0
            ],
        },
        "por_ano": ret_anual_tab,
        "curva": curva[-180:],
    }


def comparar_estrategias(
    tickers: list[str],
    regras: list[str] | None = None,
    capital_inicial: float = 10000.0,
    aporte_mensal: float = 0.0,
    retirada_mensal: float = 0.0,
    fluxos_externos: list[dict] | None = None,
    rebalanceamento_dias: int | None = None,
    reinvestir_dividendos: bool = True,
    custo_pct: float = 0.05,
    slippage_pct: float = 0.05,
    imposto_ganho_pct: float = 15.0,
    d_ini: str = "",
    d_fim: str = "",
    usar_preco_ajustado: bool = True,
    parametros_estrategia: dict | None = None,
    metadados_universo: dict[str, dict] | None = None,
    db_path: str | None = None,
) -> dict:
    """Executa múltiplas estratégias com EXATAMENTE os mesmos parâmetros e compara com os 9 benchmarks."""
    lista_regras = regras or ["buy_and_hold", "cruzamento_medias", "momentum"]
    resultados = []
    per_ini, per_fim = d_ini, d_fim

    for reg in lista_regras:
        r = executar_backtest(
            tickers=tickers, regra=reg, capital_inicial=capital_inicial,
            aporte_mensal=aporte_mensal, retirada_mensal=retirada_mensal,
            fluxos_externos=fluxos_externos, rebalanceamento_dias=rebalanceamento_dias,
            reinvestir_dividendos=reinvestir_dividendos, custo_pct=custo_pct,
            slippage_pct=slippage_pct, imposto_ganho_pct=imposto_ganho_pct,
            d_ini=d_ini, d_fim=d_fim, usar_preco_ajustado=usar_preco_ajustado,
            parametros_estrategia=parametros_estrategia, metadados_universo=metadados_universo,
            db_path=db_path,
        )
        resultados.append({
            "regra": reg,
            "status": r["status"],
            "motivo": r.get("motivo") or r.get("erro"),
            "parametros_usados": r.get("parametros_usados"),
            "metricas": r.get("metricas"),
            "divisao_temporal": r.get("divisao_temporal"),
            "walk_forward": r.get("walk_forward"),
            "periodo": r.get("periodo"),
        })
        if r.get("periodo") and not per_ini:
            per_ini = r["periodo"]["inicio"]
            per_fim = r["periodo"]["fim"]

    benchmarks = {}
    bench_fontes = [
        ("IBOV", "precos", "IBOV"),
        ("SP500", "precos", "SP500"),
        ("DOLAR", "precos", "USDBRL"),
        ("OURO", "precos", "OURO"),
        ("BITCOIN", "precos", "BTC"),
        ("IFIX", "precos", "IFIX"),
        ("CDI", "macro_diario", "cdi_diario"),
        ("SELIC", "macro_diario", "selic_diaria"),
        ("IPCA", "macro_mensal", "ipca_mensal"),
    ]
    for nome_b, tipo_b, chave_b in bench_fontes:
        if not per_ini or not per_fim:
            benchmarks[nome_b] = {"status": "INDISPONIVEL"}
            continue
        if tipo_b == "precos":
            rows = _carregar_ohlcv_bruto(chave_b, d_ini=per_ini, d_fim=per_fim, db_path=db_path)
            if len(rows) >= 5 and rows[0]["fechamento"] > 0:
                ret_b = ((rows[-1]["fechamento"] / rows[0]["fechamento"]) - 1.0) * 100.0
                benchmarks[nome_b] = {"status": "OBSERVADO", "retorno_pct": round(ret_b, 2), "observacoes": len(rows)}
            else:
                benchmarks[nome_b] = {"status": "INDISPONIVEL"}
        else:
            with conectar(db_path) as conn:
                rows = conn.execute(
                    "SELECT valor FROM macro_historico WHERE chave = ? AND data >= ? AND data <= ? ORDER BY data ASC",
                    (chave_b, per_ini, per_fim),
                ).fetchall()
            if rows:
                fator = 1.0
                for rr in rows:
                    fator *= (1.0 + float(rr["valor"]) / 100.0)
                benchmarks[nome_b] = {"status": "OBSERVADO", "retorno_pct": round((fator - 1.0) * 100.0, 2), "observacoes": len(rows)}
            else:
                benchmarks[nome_b] = {"status": "INDISPONIVEL"}

    return {
        "status": "CALCULADO",
        "periodo": {"inicio": per_ini, "fim": per_fim},
        "estrategias": resultados,
        "benchmarks": benchmarks,
    }
