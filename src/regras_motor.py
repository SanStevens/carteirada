"""Motor Compartilhado de Regras Tipadas, Editor Visual & Desenhos Ancorados — Carteirada V3.3.

Avaliador único e versionado (`VERSAO_MOTOR_REGRAS = "3.3.0"`) usado de forma idêntica por:
1. Radar de mercado / filtros salvos.
2. Terminal gráfico (teste contra candle selecionado e desenhos ancorados).
3. Central de alertas locais / SMTP / WhatsApp simulado.
4. Backtesting e Replay histórico (zero vazamento futuro).

Segurança: regras representadas exclusivamente como árvore tipada de dados (AST JSON)
com lista fechada de operadores e campos — NUNCA executa código ou texto arbitrário (`eval` proibido).
"""
import json
import math
from datetime import datetime
from db import conectar, agora_iso, hoje_iso
from tecnica import sma, ema, rsi, macd, atr

VERSAO_MOTOR_REGRAS = "3.3.0"

OPERADORES_LOGICOS = {"E", "OU", "NAO"}
OPERADORES_COMPARACAO = {
    ">", ">=", "<", "<=", "==", "!=",
    "entre", "cruza_acima", "cruza_abaixo",
    "permanece_acima", "permanece_abaixo",
}

CAMPOS_PERMITIDOS = {
    # OHLCV & volume relativo
    "abertura": "Abertura",
    "maxima": "Máxima",
    "minima": "Mínima",
    "fechamento": "Fechamento",
    "volume": "Volume",
    "volume_relativo_20": "Volume relativo (20 candles)",
    # Indicadores técnicos
    "sma20": "SMA 20",
    "sma50": "SMA 50",
    "sma200": "SMA 200",
    "ema21": "EMA 21",
    "rsi14": "RSI 14",
    "macd": "MACD",
    "atr14": "ATR 14",
    # Fundamentos & dividendos
    "pl": "P/L",
    "pvp": "P/VP",
    "roe": "ROE (%)",
    "roic": "ROIC (%)",
    "dy_pct": "DY (%)",
    "dy_recorrente": "DY recorrente (%)",
    "margem_liquida": "Margem líquida (%)",
    "div_pl": "Dívida/PL",
    "fcf": "Fluxo de Caixa Livre",
    "dividendos_pagos": "Dividendos pagos",
    "proventos_crescentes_3a": "Proventos crescentes (3 exercícios)",
    "fcf_cobre_dividendos": "FCF cobre distribuições",
    "graham_margem_pct": "Margem de Graham (%)",
    "margem_bazin_pct": "Margem Bazin (%)",
    "piotroski": "Piotroski F-Score",
    # Posição relativa ao setor
    "pl_vs_setor_pct": "P/L vs mediana do setor (%)",
    "dy_vs_setor_pct": "DY vs mediana do setor (%)",
}


def _ts_para_epoch(ts: str) -> float | None:
    s = (ts or "").strip().replace("T", " ").replace("Z", "")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:len(fmt) + 2].strip(), fmt).timestamp()
        except ValueError:
            continue
    return None


def preco_desenho_em(desenho: dict, instante: str) -> tuple[float | None, bool]:
    """Calcula o preço exato de um desenho ancorado por (tempo, preço) no `instante` avaliado.

    Retorna `(preco, estudo_retrospectivo_manual)`:
    - Linha horizontal / suporte / resistência: preço constante da âncora.
    - Linha inclinada (tendência / raio): interpolação linear exata entre (t1, p1) e (t2, p2).
    - Se o desenho foi criado DEPOIS do `instante` avaliado, marca `estudo_retrospectivo_manual = True`.
    """
    ancoras = desenho.get("ancoras") or []
    if isinstance(ancoras, str):
        ancoras = json.loads(ancoras)
    tipo = (desenho.get("tipo") or "horizontal").lower()
    criado = (desenho.get("criado_em") or "")[:10]
    eh_retro = bool(criado and instante and instante[:10] < criado)

    if not ancoras:
        return None, eh_retro
    if tipo in ("horizontal", "suporte", "resistencia") or len(ancoras) == 1:
        p = ancoras[0].get("preco")
        return (float(p) if p is not None else None), eh_retro

    # Linha inclinada (tendência / raio / canal): y(t) = p1 + (p2 - p1) * (t - t1) / (t2 - t1)
    t1 = _ts_para_epoch(ancoras[0].get("t") or "")
    t2 = _ts_para_epoch(ancoras[1].get("t") or "")
    t_now = _ts_para_epoch(instante)
    p1 = ancoras[0].get("preco")
    p2 = ancoras[1].get("preco")
    if None in (t1, t2, t_now, p1, p2) or abs(t2 - t1) < 1e-6:
        return (float(p1) if p1 is not None else None), eh_retro
    p_interp = float(p1) + (float(p2) - float(p1)) * ((t_now - t1) / (t2 - t1))
    return round(p_interp, 4), eh_retro


def calcular_regua_candles(candles: list[dict], idx_a: int, idx_b: int) -> dict:
    """Régua entre duas velas: R$, %, candles, pregões, dias corridos, volume e maior queda no intervalo."""
    if not candles or idx_a < 0 or idx_b < 0 or idx_a >= len(candles) or idx_b >= len(candles):
        return {"ok": False, "erro": "Índices inválidos para régua."}
    i0, i1 = (idx_a, idx_b) if idx_a <= idx_b else (idx_b, idx_a)
    fatia = candles[i0 : i1 + 1]
    p0 = float(fatia[0]["c"])
    p1 = float(fatia[-1]["c"])
    diff_rs = p1 - p0
    diff_pct = ((p1 / p0) - 1.0) * 100.0 if p0 > 0 else 0.0
    vol_tot = sum(float(c.get("v") or 0.0) for c in fatia)

    # Maior queda (max drawdown) no intervalo
    pico = float(fatia[0]["h"])
    max_dd = 0.0
    for c in fatia:
        pico = max(pico, float(c["h"]))
        if pico > 0:
            dd = ((float(c["l"]) / pico) - 1.0) * 100.0
            max_dd = min(max_dd, dd)

    t0 = _ts_para_epoch(fatia[0].get("t") or "")
    t1 = _ts_para_epoch(fatia[-1].get("t") or "")
    dias_corridos = int(round(abs(t1 - t0) / 86400.0)) if (t0 is not None and t1 is not None) else 0
    pregoes = len({str(c.get("t") or "")[:10] for c in fatia})

    return {
        "ok": True,
        "inicio": fatia[0].get("t"),
        "fim": fatia[-1].get("t"),
        "preco_inicial": round(p0, 4),
        "preco_final": round(p1, 4),
        "variacao_rs": round(diff_rs, 4),
        "variacao_pct": round(diff_pct, 2),
        "candles": len(fatia),
        "pregoes": pregoes,
        "dias_corridos": dias_corridos,
        "volume_total": round(vol_tot, 2),
        "maior_queda_intervalo_pct": round(max_dd, 2),
    }


def validar_regra_ast(no: dict) -> tuple[bool, str]:
    """Valida recursivamente que a regra usa exclusivamente operadores e campos permitidos."""
    if not isinstance(no, dict):
        return False, "Nó da regra deve ser um objeto JSON."
    if "op" in no:
        op = str(no["op"]).upper()
        if op not in OPERADORES_LOGICOS:
            return False, f"Operador lógico não permitido: {op}"
        filhos = no.get("filhos")
        if not isinstance(filhos, list) or not filhos:
            return False, f"Grupo lógico '{op}' exige ao menos um filho."
        if op == "NAO" and len(filhos) != 1:
            return False, "Operador lógico 'NAO' exige exatamente um filho."
        for f in filhos:
            ok, err = validar_regra_ast(f)
            if not ok:
                return False, err
        return True, ""
    campo = str(no.get("campo") or "").strip()
    operador = str(no.get("operador") or "").strip()
    if campo not in CAMPOS_PERMITIDOS:
        return False, f"Campo não permitido: '{campo}'"
    if operador not in OPERADORES_COMPARACAO:
        return False, f"Operador de comparação não permitido: '{operador}'"
    if "valor" not in no:
        return False, f"Condição sobre '{campo}' exige 'valor'."
    return True, ""


def resumir_regra_ptbr(no: dict) -> str:
    """Gera resumo legível em português antes da execução da estratégia/alerta."""
    if "op" in no:
        op = str(no["op"]).upper()
        partes = [resumir_regra_ptbr(f) for f in (no.get("filhos") or [])]
        if op == "NAO":
            return f"NÃO ({partes[0]})"
        return "(" + f" {op} ".join(partes) + ")"
    campo = CAMPOS_PERMITIDOS.get(no.get("campo"), no.get("campo"))
    op_txt = {
        ">": "acima de", ">=": "maior ou igual a", "<": "abaixo de", "<=": "menor ou igual a",
        "==": "igual a", "!=": "diferente de", "entre": "entre",
        "cruza_acima": "cruza acima de", "cruza_abaixo": "cruza abaixo de",
        "permanece_acima": f"permanece acima por {no.get('candles', 2)} candles de",
        "permanece_abaixo": f"permanece abaixo por {no.get('candles', 2)} candles de",
    }.get(no.get("operador"), str(no.get("operador")))
    val = no.get("valor")
    if isinstance(val, dict) and "campo" in val:
        val_txt = CAMPOS_PERMITIDOS.get(val["campo"], val["campo"])
    elif isinstance(val, dict) and ("desenho" in val or "desenho_id" in val):
        nm = (val.get("desenho") or {}).get("nome") or f"desenho #{val.get('desenho_id', '')}"
        val_txt = f"linha '{nm}'"
    elif isinstance(val, list) and len(val) == 2:
        val_txt = f"{val[0]} e {val[1]}"
    else:
        val_txt = str(val)
    return f"{campo} {op_txt} {val_txt}"


def serie_da_regra(ticker, timeframe="1D", db_path=None):
    from tecnica import carregar_candles_intradiarios, TIMEFRAMES_INTRADIARIOS, agregar_timeframe
    from dados import carregar_serie_precos
    if timeframe in TIMEFRAMES_INTRADIARIOS:
        return carregar_candles_intradiarios(ticker, timeframe=timeframe, db_path=db_path)
    if timeframe not in ("1D","1S","1M"):
        return []
    pts = carregar_serie_precos(ticker, dias=3000, usar_ajustado=False, db_path=db_path)
    cs = [dict(t=x["data"], o=x["abertura"] or x["fechamento"], h=x["maxima"] or x["fechamento"],
               l=x["minima"] or x["fechamento"], c=x["fechamento"], v=x["volume"]) for x in pts]
    return agregar_timeframe(cs, timeframe).get("candles",[])


def dados_na_data(tk, instante, db_path=None):
    from backtest import _carregar_fundamentos_point_in_time
    # Para intradiário, um indicador sem horário só fica disponível no dia seguinte.
    from datetime import timedelta
    dia = str(instante)[:10]
    if len(str(instante)) > 10:
        dia = str(datetime.fromisoformat(dia).date() - timedelta(days=1))
    d = _carregar_fundamentos_point_in_time(tk, dia, db_path=db_path)
    with conectar(db_path) as conn:
        r = conn.execute("SELECT * FROM fundamentos WHERE ticker=? AND date(atualizado_em)<=?", (tk,dia)).fetchone()
    if r:
        for k,v in dict(r).items():
            if v is not None:
                d.setdefault(k,v)
    return d


def enriquecer_contexto_candles(candles: list[dict], idx: int | None = None, extras: dict | None = None) -> dict:
    """Constrói contexto padronizado para o avaliador único no candle `idx` (sem acesso a candles > idx)."""
    if not candles:
        return {"atual": dict(extras or {}), "anterior": {}, "historico": [], "instante": ""}
    i = (len(candles) - 1) if idx is None else max(0, min(len(candles) - 1, int(idx)))
    sub = candles[: i + 1]  # ZERO LOOK-AHEAD!
    closes = [float(c["c"]) for c in sub]
    vols = [float(c.get("v") or 0.0) for c in sub]

    s20 = sma(closes, 20)
    s50 = sma(closes, 50)
    s200 = sma(closes, 200)
    e21 = ema(closes, 21)
    r14 = rsi(closes, 14)
    mc = macd(closes)["macd"]
    a14 = atr(sub, 14)

    def _ponto(k: int) -> dict:
        c = sub[k]
        # Volume relativo sobre os 20 candles ANTERIORES (estritamente k-20..k-1)
        if k >= 20:
            media_v = sum(vols[k - 20 : k]) / 20.0
            vrel = round(vols[k] / media_v, 4) if media_v > 0 else None
        else:
            vrel = None
        pt = dict(extras(c["t"]) if callable(extras) else extras or {})
        pt.update({
            "t": c.get("t") or "",
            "abertura": float(c["o"]),
            "maxima": float(c["h"]),
            "minima": float(c["l"]),
            "fechamento": float(c["c"]),
            "volume": float(c.get("v") or 0.0),
            "volume_relativo_20": vrel,
            "sma20": s20[k] if k < len(s20) else None,
            "sma50": s50[k] if k < len(s50) else None,
            "sma200": s200[k] if k < len(s200) else None,
            "ema21": e21[k] if k < len(e21) else None,
            "rsi14": r14[k] if k < len(r14) else None,
            "macd": mc[k] if k < len(mc) else None,
            "atr14": a14[k] if k < len(a14) else None,
        })
        return pt

    atual = _ponto(i)
    anterior = _ponto(i - 1) if i >= 1 else {}
    hist_recente = [_ponto(k) for k in range(max(0, i - 10), i + 1)]
    return {
        "instante": atual.get("t") or "",
        "atual": atual,
        "anterior": anterior,
        "historico": hist_recente,
    }


def avaliar_regra(regra: dict, contexto: dict, desenhos_map: dict[int, dict] | None = None) -> dict:
    """Avaliador único e versionado (V3.3) compartilhado entre Radar, Gráfico, Alertas, Backtest e Replay."""
    ok_ast, err_ast = validar_regra_ast(regra)
    if not ok_ast:
        return {"versao_motor": VERSAO_MOTOR_REGRAS, "status": "ERRO", "aprovado": False, "erro": err_ast}

    atual = contexto.get("atual") or contexto
    anterior = contexto.get("anterior") or {}
    historico = contexto.get("historico") or [atual]
    instante = contexto.get("instante") or atual.get("t") or ""
    evidencias: list[dict] = []
    indisponiveis: list[str] = []
    estudo_retro = False

    def _resolver_valor(val_spec, ref_pt: dict, inst_ref: str) -> float | None:
        nonlocal estudo_retro
        if isinstance(val_spec, dict):
            if "campo" in val_spec:
                v = ref_pt.get(val_spec["campo"])
                return float(v) if v is not None else None
            if "desenho" in val_spec:
                p, retro = preco_desenho_em(val_spec["desenho"], inst_ref)
                estudo_retro = estudo_retro or retro
                return p
            if "desenho_id" in val_spec and desenhos_map:
                des = desenhos_map.get(int(val_spec["desenho_id"]))
                if des:
                    p, retro = preco_desenho_em(des, inst_ref)
                    estudo_retro = estudo_retro or retro
                    return p
            return None
        if isinstance(val_spec, bool):
            return 1.0 if val_spec else 0.0
        try:
            return float(val_spec)
        except (TypeError, ValueError):
            return None

    def _eval(no: dict) -> bool | None:
        if "op" in no:
            op = str(no["op"]).upper()
            res_f = [_eval(f) for f in no["filhos"]]
            if op == "E":
                if any(r is False for r in res_f):
                    return False
                if any(r is None for r in res_f):
                    return None
                return True
            if op == "OU":
                if any(r is True for r in res_f):
                    return True
                if all(r is False for r in res_f):
                    return False
                return None
            if op == "NAO":
                return None if res_f[0] is None else (not res_f[0])

        campo = no["campo"]
        op = no["operador"]
        v_raw = atual.get(campo)
        if v_raw is None:
            indisponiveis.append(campo)
            return None
        v_obs = (1.0 if v_raw else 0.0) if isinstance(v_raw, bool) else float(v_raw)

        if op == "entre":
            lo, hi = float(no["valor"][0]), float(no["valor"][1])
            ok = lo <= v_obs <= hi
            evidencias.append({"campo": campo, "operador": op, "observado": v_obs, "alvo": [lo, hi], "atendido": ok})
            return ok

        if op in ("cruza_acima", "cruza_abaixo"):
            v_ant_raw = anterior.get(campo)
            alvo_now = _resolver_valor(no["valor"], atual, instante)
            alvo_ant = _resolver_valor(no["valor"], anterior, anterior.get("t") or instante)
            if None in (v_ant_raw, alvo_now, alvo_ant):
                indisponiveis.append(campo)
                return None
            v_ant = float(v_ant_raw)
            ok = (v_ant <= alvo_ant and v_obs > alvo_now) if op == "cruza_acima" else (v_ant >= alvo_ant and v_obs < alvo_now)
            evidencias.append({"campo": campo, "operador": op, "observado": v_obs, "anterior": v_ant, "alvo": alvo_now, "atendido": ok})
            return ok

        if op in ("permanece_acima", "permanece_abaixo"):
            n_c = max(1, int(no.get("candles") or 2))
            if len(historico) < n_c:
                indisponiveis.append(campo)
                return None
            ok = True
            for h_pt in historico[-n_c:]:
                hv = h_pt.get(campo)
                ha = _resolver_valor(no["valor"], h_pt, h_pt.get("t") or instante)
                if hv is None or ha is None:
                    indisponiveis.append(campo)
                    return None
                if (op == "permanece_acima" and not (float(hv) > ha)) or (op == "permanece_abaixo" and not (float(hv) < ha)):
                    ok = False
                    break
            evidencias.append({"campo": campo, "operador": op, "candles": n_c, "observado": v_obs, "atendido": ok})
            return ok

        alvo = _resolver_valor(no["valor"], atual, instante)
        if alvo is None:
            indisponiveis.append(campo)
            return None
        ok = {
            ">": v_obs > alvo,
            ">=": v_obs >= alvo,
            "<": v_obs < alvo,
            "<=": v_obs <= alvo,
            "==": abs(v_obs - alvo) < 1e-9,
            "!=": abs(v_obs - alvo) >= 1e-9,
        }[op]
        evidencias.append({"campo": campo, "operador": op, "observado": round(v_obs, 4), "alvo": round(alvo, 4), "atendido": ok})
        return ok

    veredito = _eval(regra)
    status = "INDISPONIVEL" if veredito is None else ("APROVADO" if veredito else "NAO_ATENDIDO")
    return {
        "versao_motor": VERSAO_MOTOR_REGRAS,
        "status": status,
        "aprovado": bool(veredito is True),
        "instante": instante,
        "estudo_retrospectivo_manual": estudo_retro,
        "resumo_pt": resumir_regra_ptbr(regra),
        "evidencias": evidencias,
        "indisponiveis": sorted(set(indisponiveis)),
    }


def simular_regra_historica(
    candles: list[dict],
    regra: dict,
    desenhos_map: dict[int, dict] | None = None,
    extras: dict | None = None,
) -> dict:
    """Testa uma regra do motor compartilhado sobre uma série histórica de candles (zero look-ahead)."""
    ok_ast, err_ast = validar_regra_ast(regra)
    if not ok_ast:
        return {"ok": False, "versao_motor": VERSAO_MOTOR_REGRAS, "erro": err_ast}
    disparos = []
    estudo_retro = False
    for idx in range(len(candles)):
        # Limita o custo por instante sem incluir observações futuras.
        ctx = enriquecer_contexto_candles(candles[max(0,idx-499):idx+1], extras=extras)
        res = avaliar_regra(regra, ctx, desenhos_map=desenhos_map)
        estudo_retro = estudo_retro or res.get("estudo_retrospectivo_manual", False)
        if res["aprovado"]:
            disparos.append({
                "indice": idx,
                "instante": ctx["instante"],
                "fechamento": ctx["atual"]["fechamento"],
                "volume": ctx["atual"]["volume"],
                "volume_relativo_20": ctx["atual"].get("volume_relativo_20"),
                "evidencias": res["evidencias"],
            })
    return {
        "ok": True,
        "versao_motor": VERSAO_MOTOR_REGRAS,
        "resumo_pt": resumir_regra_ptbr(regra),
        "candles_avaliados": len(candles),
        "total_disparos": len(disparos),
        "estudo_retrospectivo_manual": estudo_retro,
        "disparos": disparos,
    }


# ============================================================================
# CRUD: ESTRATÉGIAS VISUAIS VERSIONADAS & DESENHOS ANCORADOS
# ============================================================================

def salvar_estrategia_visual(
    nome: str,
    regra: dict,
    universo: dict | None = None,
    acao: dict | None = None,
    parametros: dict | None = None,
    modelo_base: str = "",
    estrategia_id: int | None = None,
    db_path: str | None = None,
) -> dict:
    ok_ast, err_ast = validar_regra_ast(regra)
    if not ok_ast:
        return {"ok": False, "erro": err_ast}
    resumo = resumir_regra_ptbr(regra)
    now = agora_iso()
    with conectar(db_path) as conn:
        if estrategia_id:
            row = conn.execute("SELECT versao FROM estrategias_visuais WHERE id = ?", (int(estrategia_id),)).fetchone()
            nova_ver = (int(row["versao"]) + 1) if row else 1
            conn.execute(
                """
                UPDATE estrategias_visuais SET
                    nome = ?, versao = ?, modelo_base = ?, universo_json = ?, regra_json = ?,
                    acao_json = ?, parametros_json = ?, resumo_pt = ?, atualizado_em = ?
                WHERE id = ?
                """,
                (
                    nome.strip(), nova_ver, modelo_base, json.dumps(universo or {}, ensure_ascii=False),
                    json.dumps(regra, ensure_ascii=False), json.dumps(acao or {}, ensure_ascii=False),
                    json.dumps(parametros or {}, ensure_ascii=False), resumo, now, int(estrategia_id),
                ),
            )
            return {"ok": True, "id": int(estrategia_id), "versao": nova_ver, "resumo_pt": resumo}
        cur = conn.execute(
            """
            INSERT INTO estrategias_visuais (
                nome, versao, modelo_base, universo_json, regra_json, acao_json, parametros_json, resumo_pt, criado_em, atualizado_em
            ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                nome.strip(), modelo_base, json.dumps(universo or {}, ensure_ascii=False),
                json.dumps(regra, ensure_ascii=False), json.dumps(acao or {}, ensure_ascii=False),
                json.dumps(parametros or {}, ensure_ascii=False), resumo, now, now,
            ),
        )
        return {"ok": True, "id": cur.lastrowid, "versao": 1, "resumo_pt": resumo}


def listar_estrategias_visuais(db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        rows = conn.execute("SELECT * FROM estrategias_visuais ORDER BY atualizado_em DESC, id DESC").fetchall()
    return [
        {
            **dict(r),
            "universo": json.loads(r["universo_json"] or "{}"),
            "regra": json.loads(r["regra_json"] or "{}"),
            "acao": json.loads(r["acao_json"] or "{}"),
            "parametros": json.loads(r["parametros_json"] or "{}"),
        }
        for r in rows
    ]


def excluir_estrategia_visual(estrategia_id: int, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        cur = conn.execute("DELETE FROM estrategias_visuais WHERE id = ?", (int(estrategia_id),))
    return {"ok": cur.rowcount > 0, "id": int(estrategia_id)}


def salvar_desenho_grafico(
    ticker: str,
    timeframe: str,
    tipo: str,
    ancoras: list[dict],
    nome: str = "",
    estilo: dict | None = None,
    bloqueado: bool = False,
    oculto: bool = False,
    desenho_id: int | None = None,
    regra_vinculada_id: int | None = None,
    db_path: str | None = None,
) -> dict:
    """Persiste desenho ancorado estritamente por (tempo, preço) — nunca por pixel."""
    if not ancoras or not isinstance(ancoras, list):
        return {"ok": False, "erro": "Desenho exige ao menos uma âncora (t, preco)."}
    for anc in ancoras:
        if "preco" not in anc and tipo != "vertical":
            return {"ok": False, "erro": "Âncora deve conter 'preco' em reais (nunca pixel)."}
    now = agora_iso()
    with conectar(db_path) as conn:
        if desenho_id:
            conn.execute(
                """
                UPDATE desenhos_graficos SET
                    tipo = ?, nome = ?, ancoras_json = ?, estilo_json = ?,
                    bloqueado = ?, oculto = ?, regra_vinculada_id = ?, atualizado_em = ?
                WHERE id = ?
                """,
                (
                    tipo, nome.strip(), json.dumps(ancoras, ensure_ascii=False),
                    json.dumps(estilo or {}, ensure_ascii=False), 1 if bloqueado else 0,
                    1 if oculto else 0, regra_vinculada_id, now, int(desenho_id),
                ),
            )
            return {"ok": True, "id": int(desenho_id)}
        cur = conn.execute(
            """
            INSERT INTO desenhos_graficos (
                ticker, timeframe, tipo, nome, ancoras_json, estilo_json, bloqueado, oculto, regra_vinculada_id, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ticker.strip().upper(), timeframe.strip(), tipo, nome.strip() or f"{tipo} {ticker.upper()}",
                json.dumps(ancoras, ensure_ascii=False), json.dumps(estilo or {}, ensure_ascii=False),
                1 if bloqueado else 0, 1 if oculto else 0, regra_vinculada_id, now, now,
            ),
        )
        return {"ok": True, "id": cur.lastrowid}


def listar_desenhos_graficos(ticker: str, timeframe: str = "", db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        if timeframe:
            rows = conn.execute(
                "SELECT * FROM desenhos_graficos WHERE UPPER(ticker) = ? AND timeframe = ? ORDER BY id ASC",
                (ticker.strip().upper(), timeframe.strip()),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM desenhos_graficos WHERE UPPER(ticker) = ? ORDER BY id ASC",
                (ticker.strip().upper(),),
            ).fetchall()
    return [
        {
            **dict(r),
            "ancoras": json.loads(r["ancoras_json"] or "[]"),
            "estilo": json.loads(r["estilo_json"] or "{}"),
            "bloqueado": bool(r["bloqueado"]),
            "oculto": bool(r["oculto"]),
        }
        for r in rows
    ]


def excluir_desenho_grafico(desenho_id: int, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        cur = conn.execute("DELETE FROM desenhos_graficos WHERE id = ?", (int(desenho_id),))
    return {"ok": cur.rowcount > 0, "id": int(desenho_id)}
