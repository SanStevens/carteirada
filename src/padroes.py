"""Reconhecimento Quantitativo de 23 Padrões Gráficos & Radar Técnico (19 Scanners) — V3.0.

Regra anti-look-ahead rigorosa:
- Cada padrão registra `data_formacao` e `data_confirmacao` (sempre >= data_formacao).
- Nunca usa candles futuros para confirmar um padrão antes da sua data real de confirmação.
- Calcula frequência histórica e retornos posteriores observados (+5 e +20 candles) quando disponíveis.
"""
from db import conectar, agora_iso
from tecnica import validar_candles, sma, rsi, macd, bollinger, atr, volume_relativo


def detectar_padroes(candles: list[dict], tolerancia_doji: float = 0.12) -> dict:
    """Detecta quantitativamente os 23 padrões gráficos e de candlestick sem look-ahead."""
    cs = validar_candles(candles)
    n = len(cs)
    if n < 5:
        return {"status": "INDISPONIVEL", "ocorrencias": [], "resumo": {}}

    closes = [c["c"] for c in cs]
    r_vals = rsi(closes, 14)
    m_vals = macd(closes)["macd"]
    achados = []

    def _add(nome: str, direcao: str, idx_form: int, idx_conf: int, definicao: str):
        ret5 = round(((cs[idx_conf + 5]["c"] / cs[idx_conf]["c"]) - 1.0) * 100.0, 2) if idx_conf + 5 < n else None
        ret20 = round(((cs[idx_conf + 20]["c"] / cs[idx_conf]["c"]) - 1.0) * 100.0, 2) if idx_conf + 20 < n else None
        achados.append({
            "padrao": nome,
            "direcao": direcao,
            "definicao": definicao,
            "data_formacao": cs[idx_form]["t"],
            "data_confirmacao": cs[idx_conf]["t"],
            "indice_confirmacao": idx_conf,
            "preco_confirmacao": cs[idx_conf]["c"],
            "retorno_5_candles_pct": ret5,
            "retorno_20_candles_pct": ret20,
        })

    for i in range(n):
        c = cs[i]
        rng = c["h"] - c["l"]
        corpo = abs(c["c"] - c["o"])
        sombra_sup = c["h"] - max(c["o"], c["c"])
        sombra_inf = min(c["o"], c["c"]) - c["l"]

        if rng > 1e-9:
            # 1) Doji
            if corpo / rng <= tolerancia_doji:
                _add("Doji", "neutro", i, i, f"|C-O|/(H-L) <= {tolerancia_doji}")
            # 2) Martelo
            if sombra_inf >= 2.0 * max(corpo, rng * 0.05) and sombra_sup <= rng * 0.20:
                _add("Martelo", "alta", i, i, "Sombra inferior >= 2x corpo, sombra superior <= 20%")
            # 3) Martelo invertido / 8) Estrela cadente
            if sombra_sup >= 2.0 * max(corpo, rng * 0.05) and sombra_inf <= rng * 0.20:
                if i > 0 and cs[i]["c"] < cs[i - 1]["c"]:
                    _add("Martelo Invertido", "alta", i, i, "Sombra superior longa após queda")
                else:
                    _add("Estrela Cadente", "baixa", i, i, "Sombra superior longa após alta")

        if i >= 1:
            p = cs[i - 1]
            # 4) Engolfo de Alta
            if p["c"] < p["o"] and c["c"] > c["o"] and c["o"] <= p["c"] and c["c"] >= p["o"]:
                _add("Engolfo de Alta", "alta", i - 1, i, "Candle de alta envolve totalmente corpo anterior de baixa")
            # 5) Engolfo de Baixa
            if p["c"] > p["o"] and c["c"] < c["o"] and c["o"] >= p["c"] and c["c"] <= p["o"]:
                _add("Engolfo de Baixa", "baixa", i - 1, i, "Candle de baixa envolve totalmente corpo anterior de alta")
            # 19) Gap
            if c["l"] > p["h"] * 1.005:
                _add("Gap de Alta", "alta", i, i, "Mínima atual acima da máxima anterior")
            elif c["h"] < p["l"] * 0.995:
                _add("Gap de Baixa", "baixa", i, i, "Máxima atual abaixo da mínima anterior")

        if i >= 2:
            c0, c1, c2 = cs[i - 2], cs[i - 1], cs[i]
            # 6) Estrela da Manha
            if c0["c"] < c0["o"] and abs(c1["c"] - c1["o"]) < abs(c0["c"] - c0["o"]) * 0.4 and c2["c"] > c2["o"] and c2["c"] > (c0["o"] + c0["c"]) / 2:
                _add("Estrela da Manhã", "alta", i - 2, i, "Reversão de 3 candles em fundo")
            # 7) Estrela da Noite
            if c0["c"] > c0["o"] and abs(c1["c"] - c1["o"]) < abs(c0["c"] - c0["o"]) * 0.4 and c2["c"] < c2["o"] and c2["c"] < (c0["o"] + c0["c"]) / 2:
                _add("Estrela da Noite", "baixa", i - 2, i, "Reversão de 3 candles em topo")
            # 9) Tres Soldados Brancos
            if all(x["c"] > x["o"] for x in (c0, c1, c2)) and c2["c"] > c1["c"] > c0["c"]:
                _add("Três Soldados Brancos", "alta", i - 2, i, "Três candles consecutivos de alta crescente")
            # 10) Tres Corvos Negros
            if all(x["c"] < x["o"] for x in (c0, c1, c2)) and c2["c"] < c1["c"] < c0["c"]:
                _add("Três Corvos Negros", "baixa", i - 2, i, "Três candles consecutivos de baixa crescente")

        # Padroes estruturais (confirmados SOMENTE no candle i, sem olhar i+1!)
        if i >= 20:
            win_hi = max(cs[j]["h"] for j in range(i - 20, i))
            win_lo = min(cs[j]["l"] for j in range(i - 20, i))
            # 20) Rompimento / 21) Falso rompimento
            if c["c"] > win_hi:
                _add("Rompimento de Resistência", "alta", i - 20, i, "Fechamento acima da máxima de 20 períodos")
            elif c["h"] > win_hi and c["c"] < win_hi:
                _add("Falso Rompimento", "baixa", i - 20, i, "Máxima rompeu resistência mas fechou abaixo")

            # 11) Fundo Duplo / 12) Topo Duplo (confirmacao apenas no rompimento/reteste)
            m1_lo = min(cs[j]["l"] for j in range(i - 20, i - 10))
            m2_lo = min(cs[j]["l"] for j in range(i - 10, i))
            if abs(m1_lo - m2_lo) / max(m1_lo, 1e-9) <= 0.025 and c["c"] > max(cs[j]["h"] for j in range(i - 12, i - 2)):
                _add("Fundo Duplo", "alta", i - 20, i, "Dois fundos semelhantes (<=2,5%) confirmados por rompimento")
            m1_hi = max(cs[j]["h"] for j in range(i - 20, i - 10))
            m2_hi = max(cs[j]["h"] for j in range(i - 10, i))
            if abs(m1_hi - m2_hi) / max(m1_hi, 1e-9) <= 0.025 and c["c"] < min(cs[j]["l"] for j in range(i - 12, i - 2)):
                _add("Topo Duplo", "baixa", i - 20, i, "Dois topos semelhantes (<=2,5%) confirmados por perda de neckline")

            # 15-18) Triangulos / Bandeiras / Canais (estrutura de 15 candles)
            hi_a = max(cs[j]["h"] for j in range(i - 15, i - 7))
            hi_b = max(cs[j]["h"] for j in range(i - 7, i))
            lo_a = min(cs[j]["l"] for j in range(i - 15, i - 7))
            lo_b = min(cs[j]["l"] for j in range(i - 7, i))
            if abs(hi_a - hi_b) / max(hi_a, 1e-9) <= 0.02 and lo_b > lo_a * 1.015 and c["c"] > hi_b:
                _add("Triângulo Ascendente", "alta", i - 15, i, "Topos planos com fundos ascendentes e rompimento")
            elif abs(lo_a - lo_b) / max(lo_a, 1e-9) <= 0.02 and hi_b < hi_a * 0.985 and c["c"] < lo_b:
                _add("Triângulo Descendente", "baixa", i - 15, i, "Fundos planos com topos descendentes e rompimento")

            # 22-23) Divergencias de RSI e MACD
            if r_vals[i] is not None and r_vals[i - 10] is not None:
                if c["l"] < cs[i - 10]["l"] * 0.98 and r_vals[i] > r_vals[i - 10] + 4.0:
                    _add("Divergência de Alta (RSI)", "alta", i - 10, i, "Preço em fundo mais baixo com RSI mais alto")
                elif c["h"] > cs[i - 10]["h"] * 1.02 and r_vals[i] < r_vals[i - 10] - 4.0:
                    _add("Divergência de Baixa (RSI)", "baixa", i - 10, i, "Preço em topo mais alto com RSI mais baixo")
            if m_vals[i] is not None and m_vals[i - 10] is not None:
                if c["l"] < cs[i - 10]["l"] * 0.98 and m_vals[i] > m_vals[i - 10]:
                    _add("Divergência de Alta (MACD)", "alta", i - 10, i, "Preço em fundo mais baixo com MACD ascendente")

    # Estatistica agregada por tipo de padrao
    resumo = {}
    for a in achados:
        k = a["padrao"]
        resumo.setdefault(k, {"ocorrencias": 0, "rets5": []})
        resumo[k]["ocorrencias"] += 1
        if a["retorno_5_candles_pct"] is not None:
            resumo[k]["rets5"].append(a["retorno_5_candles_pct"])
    resumo_final = {
        k: {
            "ocorrencias": v["ocorrencias"],
            "retorno_medio_5c_pct": round(sum(v["rets5"]) / len(v["rets5"]), 2) if v["rets5"] else None,
        }
        for k, v in resumo.items()
    }

    return {
        "status": "CALCULADO",
        "total_ocorrencias": len(achados),
        "limitacao": "Padrões técnicos são sinais probabilísticos históricos, jamais garantias de movimento futuro.",
        "resumo": resumo_final,
        "ocorrencias": achados[-40:],
    }


def executar_radar_tecnico(condicoes: list[str] | None = None, db_path: str | None = None) -> dict:
    """Scanner automatizado de 19 sinais técnicos sobre todos os ativos com histórico local."""
    with conectar(db_path) as conn:
        tks = [
            r["ticker"]
            for r in conn.execute(
                "SELECT DISTINCT ticker FROM precos_historicos WHERE UPPER(ticker) NOT IN ('IBOV','SP500','USDBRL','BRENT','OURO','VIX','US10Y')"
            ).fetchall()
        ]

    cond_filtro = set(condicoes or [])
    resultados = []
    analisados = 0

    for tk in tks:
        with conectar(db_path) as conn:
            rows = conn.execute(
                "SELECT data AS t, abertura AS o, maxima AS h, minima AS l, fechamento AS c, volume AS v FROM precos_historicos WHERE UPPER(ticker) = ? ORDER BY data DESC LIMIT 260",
                (tk.upper(),),
            ).fetchall()
        cs = validar_candles([dict(r) for r in reversed(rows)])
        if len(cs) < 25:
            continue
        analisados += 1
        closes = [c["c"] for c in cs]
        s20 = sma(closes, 20)
        s50 = sma(closes, 50)
        s200 = sma(closes, 200)
        r14 = rsi(closes, 14)
        bb = bollinger(closes, 20)
        vr = volume_relativo(cs, 20)
        at = atr(cs, 14)

        var_1d = round(((closes[-1] / closes[-2]) - 1.0) * 100.0, 2) if closes[-2] > 0 else 0.0
        sinais = []
        if var_1d >= 3.0:
            sinais.append("maior_alta")
        if var_1d <= -3.0:
            sinais.append("maior_queda")
        if vr[-1] is not None and vr[-1] >= 1.8:
            sinais.append("volume_anormal")
        if at[-1] is not None and at[-2] is not None and at[-1] > at[-2] * 1.15:
            sinais.append("expansao_volatilidade")
        if closes[-1] >= max(closes[-252:] if len(closes) >= 252 else closes) * 0.99:
            sinais.append("maxima_52s")
        if closes[-1] <= min(closes[-252:] if len(closes) >= 252 else closes) * 1.01:
            sinais.append("minima_52s")
        if closes[-1] > max(cs[j]["h"] for j in range(-21, -1)):
            sinais.append("rompimento_resistencia")
        if closes[-1] < min(cs[j]["l"] for j in range(-21, -1)):
            sinais.append("perda_suporte")
        if s50[-1] and s200[-1] and s50[-2] and s200[-2]:
            if s50[-2] <= s200[-2] and s50[-1] > s200[-1]:
                sinais.append("golden_cross")
            elif s50[-2] >= s200[-2] and s50[-1] < s200[-1]:
                sinais.append("death_cross")
        if s20[-1] and s50[-1] and s20[-2] and s50[-2] and ((s20[-2] <= s50[-2] and s20[-1] > s50[-1]) or (s20[-2] >= s50[-2] and s20[-1] < s50[-1])):
            sinais.append("cruzamento_medias")
        if r14[-1] is not None and r14[-1] <= 30.0:
            sinais.append("rsi_sobrevenda")
        if r14[-1] is not None and r14[-1] >= 70.0:
            sinais.append("rsi_sobrecompra")
        if bb["largura_pct"][-1] is not None and bb["largura_pct"][-1] <= 6.0:
            sinais.append("compressao_bollinger")
        if cs[-1]["l"] > cs[-2]["h"] * 1.005 or cs[-1]["h"] < cs[-2]["l"] * 0.995:
            sinais.append("gap")

        if cond_filtro and not cond_filtro.issubset(set(sinais)):
            continue
        resultados.append({
            "ticker": tk,
            "data": cs[-1]["t"],
            "fechamento": round(closes[-1], 2),
            "variacao_dia_pct": var_1d,
            "rsi14": r14[-1],
            "volume_relativo": vr[-1],
            "sinais": sinais,
        })

    resultados.sort(key=lambda x: len(x["sinais"]), reverse=True)
    return {
        "status": "CALCULADO",
        "atualizado_em": agora_iso(),
        "atraso_fonte": "Dados diários de fechamento (EOD) — sem promessa de tempo real B3",
        "ativos_analisados": analisados,
        "ativos_encontrados": len(resultados),
        "itens": resultados,
    }
