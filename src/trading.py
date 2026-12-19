"""Simulador de Operações Virtuais, Calculadoras de Risco & Replay Histórico — Carteirada V3.0.

Ambiente 100% fictício para estudo de Day Trade, Swing Trade e Position Trade:
- Nenhuma conexão com corretoras nem envio de ordens reais.
- Suporte a ordens a mercado, limitadas, stop, stop loss, stop gain, trailing stop,
  custos operacionais, slippage, liquidez parcial e regra conservadora de stop no mesmo candle.
- Replay histórico progressivo ocultando estritamente todos os candles futuros.
"""
import json
from db import conectar, agora_iso
from tecnica import validar_candles, sma, rsi, macd, TIMEFRAMES_INTRADIARIOS, carregar_candles_intradiarios


def calcular_risco_operacao(
    capital_total: float,
    preco_entrada: float,
    stop_loss: float,
    stop_gain: float | None = None,
    risco_max_pct: float = 1.0,
    custo_total_pct: float = 0.10,
    risco_aberto_atual: float = 0.0,
) -> dict:
    """Calculadoras de risco/retorno, tamanho de posição, exposição máxima, perda potencial e breakeven."""
    if capital_total <= 0 or preco_entrada <= 0 or stop_loss <= 0:
        return {"ok": False, "erro": "Capital, entrada e stop loss devem ser positivos."}
    risco_unit = abs(preco_entrada - stop_loss)
    if risco_unit < 1e-9:
        return {"ok": False, "erro": "Stop loss não pode ser igual ao preço de entrada."}

    risco_max_rs = capital_total * (risco_max_pct / 100.0)
    qtd_sugerida = int(risco_max_rs // risco_unit)
    exposicao_rs = qtd_sugerida * preco_entrada
    exposicao_pct = (exposicao_rs / capital_total) * 100.0
    perda_potencial = qtd_sugerida * risco_unit + exposicao_rs * (custo_total_pct / 100.0)
    eh_compra = preco_entrada > stop_loss
    breakeven = preco_entrada * (1.0 + custo_total_pct / 100.0) if eh_compra else preco_entrada * (1.0 - custo_total_pct / 100.0)

    rr = None
    ganho_potencial = None
    if stop_gain and stop_gain > 0:
        ganho_unit = abs(stop_gain - preco_entrada)
        rr = round(ganho_unit / risco_unit, 2)
        ganho_potencial = round(qtd_sugerida * ganho_unit - exposicao_rs * (custo_total_pct / 100.0), 2)

    return {
        "ok": True,
        "simulacao_apenas": True,
        "lado": "COMPRA" if eh_compra else "VENDA",
        "risco_unitario": round(risco_unit, 4),
        "risco_max_rs": round(risco_max_rs, 2),
        "tamanho_posicao_qtd": qtd_sugerida,
        "exposicao_rs": round(exposicao_rs, 2),
        "exposicao_pct": round(exposicao_pct, 2),
        "perda_potencial_rs": round(perda_potencial, 2),
        "ganho_potencial_rs": ganho_potencial,
        "relacao_risco_retorno": rr,
        "ponto_equilibrio": round(breakeven, 4),
        "risco_acumulado_rs": round(risco_aberto_atual + perda_potencial, 2),
        "risco_acumulado_pct": round(((risco_aberto_atual + perda_potencial) / capital_total) * 100.0, 2),
    }


def obter_ou_criar_conta_virtual(nome: str = "Conta Simulada Padrão", saldo_inicial: float = 100000.0, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        row = conn.execute("SELECT * FROM contas_virtuais ORDER BY id ASC LIMIT 1").fetchone()
        if row:
            return dict(row)
        cur = conn.execute(
            "INSERT INTO contas_virtuais (nome, saldo_inicial, saldo_disponivel, criado_em) VALUES (?, ?, ?, ?)",
            (nome, float(saldo_inicial), float(saldo_inicial), agora_iso()),
        )
        return dict(conn.execute("SELECT * FROM contas_virtuais WHERE id = ?", (cur.lastrowid,)).fetchone())


def enviar_ordem_virtual(
    ticker: str,
    lado: str,
    quantidade: float,
    preco_ordem: float,
    tipo_ordem: str = "mercado",
    horizonte: str = "swing",
    stop_loss: float | None = None,
    stop_gain: float | None = None,
    trailing_stop_pct: float | None = None,
    volume_disponivel_candle: float | None = None,
    estrategia_nota: str = "",
    db_path: str | None = None,
) -> dict:
    """Envia ordem exclusivamente virtual com custos, slippage e validação de liquidez."""
    conta = obter_ou_criar_conta_virtual(db_path=db_path)
    tk = ticker.strip().upper()
    ld = lado.strip().upper()
    qtd = float(quantidade or 0)
    px = float(preco_ordem or 0)
    if px <= 0 and (tipo_ordem or "mercado").lower() == "mercado" and tk:
        try:  # ordem a mercado sem preço digitado: executa no último preço conhecido (o mesmo da tela)
            from preco import preco_atual
            px = float((preco_atual(tk, esperar=True) or {}).get("preco") or 0)
        except Exception:
            px = 0
    if qtd <= 0 or px <= 0 or ld not in ("COMPRA", "VENDA"):
        return {"ok": False, "erro": "Parâmetros de ordem inválidos."}

    # Verificacao de liquidez do candle (permite execucao parcial ou rejeita se liquidez zero)
    if volume_disponivel_candle is not None:
        if volume_disponivel_candle <= 0:
            return {"ok": False, "status": "REJEITADA_SEM_LIQUIDEZ", "erro": "Volume disponível igual a zero no candle."}
        max_exec = volume_disponivel_candle * 0.10  # no maximo 10% do volume do candle
        if qtd > max_exec:
            qtd = round(max_exec, 4)

    slip = float(conta["slippage_pct"]) / 100.0
    emol = float(conta["custo_emolumentos_pct"]) / 100.0
    corr = float(conta["custo_corretagem"])
    px_exec = px * (1.0 + slip) if ld == "COMPRA" else px * (1.0 - slip)
    notional = qtd * px_exec
    custo = round(corr + notional * emol, 2)

    status = "ABERTA" if tipo_ordem == "mercado" else "PENDENTE"
    if status == "ABERTA" and ld == "COMPRA" and (notional + custo) > float(conta["saldo_disponivel"]):
        return {"ok": False, "erro": "Saldo virtual insuficiente para executar a ordem."}

    now = agora_iso()
    with conectar(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO operacoes_virtuais (
                conta_id, ticker, lado, tipo_ordem, horizonte, quantidade, quantidade_executada,
                preco_ordem, preco_execucao, stop_loss, stop_gain, trailing_stop_pct,
                custo_total, status, estrategia_nota, criado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conta["id"], tk, ld, tipo_ordem, horizonte, qtd, qtd if status == "ABERTA" else 0.0,
                px, round(px_exec, 4) if status == "ABERTA" else None,
                stop_loss, stop_gain, trailing_stop_pct, custo, status, estrategia_nota, now,
            ),
        )
        oid = cur.lastrowid
        if status == "ABERTA" and ld == "COMPRA":
            conn.execute(
                "UPDATE contas_virtuais SET saldo_disponivel = saldo_disponivel - ? WHERE id = ?",
                (notional + custo, conta["id"]),
            )
    return {"ok": True, "id": oid, "status": status, "quantidade_executada": qtd, "preco_execucao": round(px_exec, 4), "custo_total": custo}


def avaliar_stops_no_candle(
    operacao: dict,
    candle: dict,
) -> dict:
    """Avalia Stop Loss, Stop Gain e Trailing Stop dentro de um candle.

    Regra conservadora: se AMBOS stop_loss e stop_gain estiverem dentro de [minima, maxima]
    do mesmo candle, assume que o stop_loss foi atingido primeiro (evita viés otimista!).
    """
    h, l, c = float(candle["h"]), float(candle["l"]), float(candle["c"])
    sl = operacao.get("stop_loss")
    sg = operacao.get("stop_gain")
    ld = (operacao.get("lado") or "COMPRA").upper()

    hit_sl = False
    hit_sg = False
    if ld == "COMPRA":
        hit_sl = (sl is not None) and (l <= float(sl))
        hit_sg = (sg is not None) and (h >= float(sg))
    else:
        hit_sl = (sl is not None) and (h >= float(sl))
        hit_sg = (sg is not None) and (l <= float(sg))

    if hit_sl and hit_sg:
        return {"acionado": True, "motivo": "STOP_LOSS_MESMO_CANDLE_CONSERVADOR", "preco_saida": float(sl)}
    if hit_sl:
        return {"acionado": True, "motivo": "STOP_LOSS", "preco_saida": float(sl)}
    if hit_sg:
        return {"acionado": True, "motivo": "STOP_GAIN", "preco_saida": float(sg)}

    # Trailing stop: ajusta referencia se avancou a favor
    ts_pct = operacao.get("trailing_stop_pct")
    novo_sl = sl
    if ts_pct and float(ts_pct) > 0:
        if ld == "COMPRA":
            cand_sl = h * (1.0 - float(ts_pct) / 100.0)
            if novo_sl is None or cand_sl > float(novo_sl):
                novo_sl = round(cand_sl, 4)
        else:
            cand_sl = l * (1.0 + float(ts_pct) / 100.0)
            if novo_sl is None or cand_sl < float(novo_sl):
                novo_sl = round(cand_sl, 4)

    return {"acionado": False, "novo_stop_loss": novo_sl}


def encerrar_operacao_virtual(op_id: int, preco_saida: float, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        op = conn.execute("SELECT * FROM operacoes_virtuais WHERE id = ?", (op_id,)).fetchone()
        if not op or op["status"] != "ABERTA":
            return {"ok": False, "erro": "Operação não encontrada ou já encerrada."}
        qtd = float(op["quantidade_executada"])
        px_in = float(op["preco_execucao"])
        px_out = float(preco_saida)
        bruto_out = qtd * px_out
        if op["lado"] == "COMPRA":
            res = (px_out - px_in) * qtd - float(op["custo_total"])
            conn.execute("UPDATE contas_virtuais SET saldo_disponivel = saldo_disponivel + ? WHERE id = ?", (bruto_out, op["conta_id"]))
        else:
            res = (px_in - px_out) * qtd - float(op["custo_total"])
            conn.execute("UPDATE contas_virtuais SET saldo_disponivel = saldo_disponivel + ? WHERE id = ?", (res, op["conta_id"]))
        conn.execute(
            "UPDATE operacoes_virtuais SET status = 'ENCERRADA', resultado_realizado = ?, fechado_em = ? WHERE id = ?",
            (round(res, 2), agora_iso(), op_id),
        )
    return {"ok": True, "id": op_id, "resultado_realizado": round(res, 2)}


def resumo_conta_virtual(db_path: str | None = None) -> dict:
    conta = obter_ou_criar_conta_virtual(db_path=db_path)
    with conectar(db_path) as conn:
        ops = [dict(r) for r in conn.execute("SELECT * FROM operacoes_virtuais WHERE conta_id = ? ORDER BY id DESC LIMIT 100", (conta["id"],)).fetchall()]
    abertas = [o for o in ops if o["status"] == "ABERTA"]
    encerradas = [o for o in ops if o["status"] == "ENCERRADA"]
    realizado = sum(float(o.get("resultado_realizado") or 0) for o in encerradas)
    return {
        "simulacao_apenas": True,
        "aviso": "Conta exclusivamente fictícia — nenhuma conexão com corretoras ou envio de ordens reais.",
        "conta": conta,
        "resultado_realizado_total": round(realizado, 2),
        "abertas": abertas,
        "encerradas": encerradas,
    }


# ============================================================================
# REPLAY HISTÓRICO PROGRESSIVO (ZERO VAZAMENTO FUTURO)
# ============================================================================

def _carregar_candles_replay(ticker: str, timeframe: str, data_inicio: str, data_fim: str, db_path: str | None = None) -> tuple[list[dict], str]:
    """Carrega candles do replay garantindo isolamento estrito: intradiário lê APENAS `candles_intradiarios`."""
    tk = ticker.strip().upper()
    tf = (timeframe or "1D").strip()
    if tf in TIMEFRAMES_INTRADIARIOS:
        candles = carregar_candles_intradiarios(tk, timeframe=tf, d_ini=data_inicio, d_fim=data_fim, db_path=db_path)
        return validar_candles(candles), "candles_intradiarios"
    with conectar(db_path) as conn:
        rows = conn.execute(
            "SELECT data AS t, abertura AS o, maxima AS h, minima AS l, fechamento AS c, volume AS v FROM precos_historicos WHERE UPPER(ticker) = ? AND data >= ? AND data <= ? ORDER BY data ASC",
            (tk, data_inicio[:10], data_fim[:10]),
        ).fetchall()
    return validar_candles([dict(r) for r in rows]), "precos_historicos"


def criar_sessao_replay(
    ticker: str,
    data_inicio: str,
    data_fim: str,
    timeframe: str = "1D",
    capital_inicial: float = 100000.0,
    db_path: str | None = None,
) -> dict:
    tk = ticker.strip().upper()
    tf = (timeframe or "1D").strip()
    todos, origem = _carregar_candles_replay(tk, tf, data_inicio, data_fim, db_path=db_path)
    if len(todos) < 5:
        return {
            "ok": False,
            "erro": f"Histórico insuficiente em `{origem}` para replay de {tk} ({tf}) entre {data_inicio} e {data_fim}.",
            "fonte_verificada": origem,
        }

    estado = {"caixa": float(capital_inicial), "posicao_qtd": 0.0, "preco_medio": 0.0, "ordens": [], "pausado": True}
    now = agora_iso()
    with conectar(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO sessoes_replay (
                ticker, timeframe, data_inicio, data_fim, indice_atual, capital_inicial, estado_json, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (tk, tf, data_inicio[:10], data_fim[:10], float(capital_inicial), json.dumps(estado), now, now),
        )
        sid = cur.lastrowid
    return estado_replay(sid, db_path=db_path)


def estado_replay(sessao_id: int, db_path: str | None = None) -> dict:
    """Retorna EXCLUSIVAMENTE os candles até `indice_atual` (ocultando 100% dos candles futuros!)."""
    with conectar(db_path) as conn:
        s = conn.execute("SELECT * FROM sessoes_replay WHERE id = ?", (sessao_id,)).fetchone()
        if not s:
            return {"ok": False, "erro": "Sessão de replay não encontrada."}

    todos, origem = _carregar_candles_replay(s["ticker"], s["timeframe"], s["data_inicio"], s["data_fim"], db_path=db_path)
    idx = min(int(s["indice_atual"]), max(0, len(todos) - 1))
    visiveis = todos[: idx + 1]  # ZERO CANDLES FUTUROS EXPOSTOS!
    closes = [c["c"] for c in visiveis]
    estado = json.loads(s["estado_json"] or "{}")
    px_atual = closes[-1] if closes else 0.0
    patr = float(estado.get("caixa", 0.0)) + float(estado.get("posicao_qtd", 0.0)) * px_atual
    cap_ini = float(s["capital_inicial"] or 1.0)

    return {
        "ok": True,
        "id": s["id"],
        "ticker": s["ticker"],
        "timeframe": s["timeframe"],
        "fonte_serie": origem,
        "indice_atual": idx,
        "total_candles_sessao": len(todos),
        "concluido": idx >= len(todos) - 1,
        "data_simulada": visiveis[-1]["t"] if visiveis else "",
        "preco_atual": px_atual,
        "patrimonio_simulado": round(patr, 2),
        "retorno_sessao_pct": round(((patr / cap_ini) - 1.0) * 100.0, 2),
        "estado": estado,
        "candles_visiveis": visiveis[-120:],
        "indicadores_progressivos": {
            "sma20": sma(closes, 20)[-1] if closes else None,
            "rsi14": rsi(closes, 14)[-1] if closes else None,
            "macd": macd(closes)["macd"][-1] if closes else None,
        },
    }


def avancar_replay(sessao_id: int, passos: int = 1, acao: str = "", quantidade: float = 0.0, db_path: str | None = None) -> dict:
    st_atual = estado_replay(sessao_id, db_path=db_path)
    if not st_atual.get("ok"):
        return st_atual
    estado = dict(st_atual["estado"])
    px = float(st_atual["preco_atual"] or 0.0)
    dt = st_atual["data_simulada"]

    if acao.upper() == "COMPRA" and quantidade > 0 and px > 0:
        custo = quantidade * px
        if custo <= estado["caixa"]:
            q_tot = estado["posicao_qtd"] + quantidade
            estado["preco_medio"] = ((estado["posicao_qtd"] * estado["preco_medio"]) + custo) / q_tot
            estado["posicao_qtd"] = q_tot
            estado["caixa"] -= custo
            estado["ordens"].append({"data": dt, "lado": "COMPRA", "qtd": quantidade, "preco": px})
    elif acao.upper() == "VENDA" and quantidade > 0 and px > 0:
        q_v = min(quantidade, estado["posicao_qtd"])
        if q_v > 0:
            estado["caixa"] += q_v * px
            estado["posicao_qtd"] -= q_v
            estado["ordens"].append({"data": dt, "lado": "VENDA", "qtd": q_v, "preco": px})

    novo_idx = min(st_atual["total_candles_sessao"] - 1, st_atual["indice_atual"] + max(0, int(passos)))
    with conectar(db_path) as conn:
        conn.execute(
            "UPDATE sessoes_replay SET indice_atual = ?, estado_json = ?, atualizado_em = ? WHERE id = ?",
            (novo_idx, json.dumps(estado, ensure_ascii=False), agora_iso(), sessao_id),
        )
    return estado_replay(sessao_id, db_path=db_path)
