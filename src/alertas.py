"""Central de Alertas Personalizados de Mercado (14 Gatilhos Independentes) — Carteirada V3.1 (P0.7).

Cada um dos 14 gatilhos possui avaliador independente com condições claras de disparo:
1. dividendo_anunciado   8. fundamento
2. data_com_proxima      9. cruzamento_tecnico
3. pagamento_proximo    10. volatilidade
4. reducao_dividendo    11. volume
5. aumento_dividendo    12. rompimento
6. alteracao_payout     13. noticia
7. preco_teto           14. demonstracao

Suporta histórico, confirmação de leitura, deduplicação, cooldown e exclusão de regras.
"""
import json
import math
from datetime import date, datetime, timezone, timedelta
from db import conectar, agora_iso, hoje_iso
from dividendos import calendario_proventos
from padroes import executar_radar_tecnico
from lobos_v2 import cruzar_lentes_empresa
from regras_motor import serie_da_regra, dados_na_data, avaliar_regra, enriquecer_contexto_candles, resumir_regra_ptbr, validar_regra_ast
from notificacoes import enfileirar_notificacao, sanitizar_mensagem_externa

BRT = timezone(timedelta(hours=-3))

TIPOS_ALERTAS_14 = {
    "dividendo_anunciado", "data_com_proxima", "pagamento_proximo",
    "reducao_dividendo", "aumento_dividendo", "alteracao_payout",
    "preco_teto", "fundamento", "cruzamento_tecnico", "volatilidade",
    "volume", "rompimento", "noticia", "demonstracao",
}
# avisos em linguagem de investidor: preço chegou num valor, ativo ou carteira mexeu no dia, notícia do que eu tenho, clima de crise
TIPOS_ALERTAS_SIMPLES = {"preco_alvo", "variacao_dia", "carteira_dia", "noticia_carteira", "crise"}
TIPOS_ALERTAS_TODOS = TIPOS_ALERTAS_14 | TIPOS_ALERTAS_SIMPLES | {"regra_visual"}


def _em_horario_silencioso(faixa: str, agora_dt: datetime | None = None) -> bool:
    """Verifica se `agora_dt` está dentro de uma faixa `HH:MM-HH:MM` (ex.: `22:00-07:00`)."""
    txt = (faixa or "").strip()
    if "-" not in txt:
        return False
    try:
        ini_s, fim_s = [p.strip() for p in txt.split("-", 1)]
        h1, m1 = [int(x) for x in ini_s.split(":")]
        h2, m2 = [int(x) for x in fim_s.split(":")]
        dt = agora_dt or datetime.now(BRT)
        min_atual = dt.hour * 60 + dt.minute
        min_ini = h1 * 60 + m1
        min_fim = h2 * 60 + m2
        if min_ini <= min_fim:
            return min_ini <= min_atual < min_fim
        return min_atual >= min_ini or min_atual < min_fim
    except Exception:
        return False


def criar_regra_alerta(
    tipo: str,
    ticker: str = "",
    parametros: dict | None = None,
    intervalo_min: int = 60,
    regra_visual: dict | None = None,
    canal: str = "app",
    destino: str = "",
    horario_silencioso: str = "",
    modo_disparo: str = "transicao",
    db_path: str | None = None,
) -> dict:
    tp = (tipo or "").strip().lower()
    if "smtp" in canal or "email" in canal:
        import re
        if not destino.strip() or any(not re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", x) for x in re.split(r"[,;\s]+",destino.strip())):
            return {"ok":False,"erro":"Informe um e-mail válido para receber o alerta."}
    if tp not in TIPOS_ALERTAS_TODOS:
        return {"ok": False, "erro": f"Tipo de alerta inválido: {tp}"}
    if tp in ("preco_alvo", "variacao_dia") and not (ticker or "").strip():
        return {"ok": False, "erro": "Escolha o ativo deste aviso."}
    if tp == "preco_alvo":
        try:
            if float((parametros or {}).get("valor")) <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return {"ok": False, "erro": "Informe o preço que dispara o aviso."}
    if tp == "regra_visual":
        if not regra_visual:
            return {"ok": False, "erro": "Regra visual (AST) é obrigatória para tipo 'regra_visual'."}
        ok_ast, err_ast = validar_regra_ast(regra_visual)
        if not ok_ast:
            return {"ok": False, "erro": err_ast}
    with conectar(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO alertas_regras (
                tipo, ticker, parametros_json, intervalo_min, ativo, criado_em,
                regra_visual_json, canal, destino, horario_silencioso, ultimo_estado_bool, modo_disparo
            ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, NULL, ?)
            """,
            (
                tp,
                ticker.strip().upper(),
                json.dumps(parametros or {}, ensure_ascii=False),
                max(1, int(intervalo_min)),
                agora_iso(),
                json.dumps(regra_visual, ensure_ascii=False) if regra_visual else "",
                (canal or "app").strip().lower(),
                (destino or "").strip(),
                (horario_silencioso or "").strip(),
                (modo_disparo or "transicao").strip().lower(),
            ),
        )
    return {"ok": True, "id": cur.lastrowid, "tipo": tp, "ticker": ticker.strip().upper(), "canal": (canal or "app").strip().lower()}


def listar_regras_alertas(db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        rows = conn.execute("SELECT * FROM alertas_regras ORDER BY id DESC").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["parametros"] = json.loads(d.get("parametros_json") or "{}")
        rv_raw = d.get("regra_visual_json") or ""
        d["regra_visual"] = json.loads(rv_raw) if rv_raw else None
        if d["regra_visual"]:
            d["resumo_regra"] = resumir_regra_ptbr(d["regra_visual"])
        out.append(d)
    return out


def excluir_regra_alerta(regra_id: int, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        conn.execute("UPDATE alertas_fila_envio SET status='expirado',motivo_falha='Regra removida' WHERE regra_id=? AND status='pendente'",(regra_id,))
        cur = conn.execute("DELETE FROM alertas_regras WHERE id = ?", (int(regra_id),))
    return {"ok": cur.rowcount > 0, "id": int(regra_id)}


def _registrar_disparo(
    regra_id: int | None,
    tipo: str,
    ticker: str,
    titulo: str,
    mensagem: str,
    severidade: str = "info",
    chave_extra: str = "",
    db_path: str | None = None,
    uma_vez: bool = False,
) -> bool:
    # alerta de um acontecimento (provento anunciado, data-com, notícia, cruzamento de médias de um pregão) avisa uma
    # vez só; alerta de situação (preço abaixo do alvo, carteira caindo no dia) pode voltar a avisar em outro dia
    referencia = "" if (uma_vez or tipo == "regra_visual") else hoje_iso()
    chave = f"{regra_id}|{tipo}|{ticker.upper()}|{referencia}|{chave_extra or titulo[:40]}"
    with conectar(db_path) as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO alertas_disparos (
                regra_id, tipo, ticker, titulo, mensagem, severidade, chave_dedup, lido, criado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (regra_id, tipo, ticker.upper(), titulo, mensagem, severidade, chave, agora_iso()),
        )
        if not cur.rowcount:
            return False
        if regra_id:
            row = conn.execute("SELECT canal,destino FROM alertas_regras WHERE id=?", (regra_id,)).fetchone()
            if row:
                _enfileirar_canais_externos(dict(row),ticker,titulo,mensagem,chave,regra_id,db_path,conn)
        return True


def _em_cooldown(ultimo_disparo_em: str, intervalo_min: int) -> bool:
    if not ultimo_disparo_em:
        return False
    try:
        dt = datetime.strptime(ultimo_disparo_em[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BRT)
        return (datetime.now(BRT) - dt).total_seconds() < intervalo_min * 60
    except ValueError:
        return False


def _carregar_precos_ticker(tk: str, db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        rows = conn.execute(
            "SELECT data, abertura, maxima, minima, fechamento, volume FROM precos_historicos WHERE UPPER(ticker) = ? ORDER BY data ASC",
            (tk.upper(),),
        ).fetchall()
    return [dict(r) for r in rows]


def _frase_provento(prov_id: int, db_path: str | None = None) -> str:
    """'JCP de R$ 0,4716 por ação. Você tem 100: R$ 47,16 sem imposto, R$ 40,09 na conta. Data-com 21/08/2026, pagamento 21/12/2026.'"""
    with conectar(db_path) as conn:
        r = conn.execute("SELECT * FROM proventos WHERE id = ?", (prov_id,)).fetchone()
        at = conn.execute("SELECT quantidade FROM ativos WHERE UPPER(ticker) = ?", (str(r["ticker"]).upper(),)).fetchone() if r else None
    if not r:
        return ""
    dia = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) >= 10 else "sem data"
    tipo = {"jcp": "JCP", "dividendo": "Dividendo", "rendimento_fii": "Rendimento", "rendimento_fiagro": "Rendimento"}.get(r["tipo_evento"], str(r["tipo_evento"]).capitalize())
    por = "R$ " + f"{float(r['valor_por_ativo'] or 0):.4f}".rstrip("0").rstrip(".").replace(".", ",")
    txt = f"{tipo} de {por} por ação."
    q = r["quantidade_elegivel"]
    estimado = False
    if q is None:      # sem extrato para saber a posição na data-com: usa o que há na carteira hoje
        q, estimado = (float(at["quantidade"]) if at else 0.0), True
    if q:
        bruto = float(q) * float(r["valor_por_ativo"] or 0)
        liq = bruto * (1 - float(r["aliquota_ir_pct"] or 0) / 100.0)
        qtd = f"{float(q):g}".replace(".", ",")
        txt += f" Você tem {qtd}{' hoje' if estimado else ''}: {_reais(bruto)} sem imposto, {_reais(liq)} na conta."
    return txt + f" Data-com {dia(r['data_com'])}, pagamento {dia(r['data_pagamento'])}."


def _avaliar_dividendo_anunciado(reg: dict, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    val_min = float(p.get("valor_min") or 0.0)
    with conectar(db_path) as conn:
        q = "SELECT id, ticker, tipo_evento, valor_por_ativo, data_com, data_pagamento FROM proventos WHERE status != 'CANCELADO' AND (status_pagamento = 'PAGAMENTO_ANUNCIADO' OR status = 'ANUNCIADO')"
        args = []
        if tk:
            q += " AND UPPER(ticker) = ?"
            args.append(tk)
        q += " ORDER BY id DESC LIMIT 20"
        rows = conn.execute(q, args).fetchall()
    disparou = False
    for r in rows:
        if float(r["valor_por_ativo"] or 0.0) >= val_min:
            if _registrar_disparo(
                reg["id"], "dividendo_anunciado", r["ticker"],
                f"Provento anunciado: {r['ticker']} ({r['tipo_evento']})",
                _frase_provento(r["id"], db_path),
                "positivo", uma_vez=True, chave_extra=f"prov_{r['id']}", db_path=db_path,
            ):
                disparou = True
    return disparou


def _avaliar_data_com_proxima(reg: dict, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    dias = int(p.get("dias") or 7)
    hoje_s = hoje_iso()
    lim_s = (date.today() + timedelta(days=dias)).strftime("%Y-%m-%d")
    with conectar(db_path) as conn:
        q = "SELECT id, ticker, data_com, valor_por_ativo FROM proventos WHERE status != 'CANCELADO' AND data_com IS NOT NULL AND data_com >= ? AND data_com <= ?"
        args = [hoje_s, lim_s]
        if tk:
            q += " AND UPPER(ticker) = ?"
            args.append(tk)
        rows = conn.execute(q, args).fetchall()
    disparou = False
    for r in rows:
        if _registrar_disparo(
            reg["id"], "data_com_proxima", r["ticker"],
            f"Data-Com próxima em {r['ticker']} ({'/'.join(reversed(str(r['data_com'])[:10].split('-')))})",
            _frase_provento(r["id"], db_path),
            "info", uma_vez=True, chave_extra=f"dcom_{r['id']}_{r['data_com']}", db_path=db_path,
        ):
            disparou = True
    return disparou


def _avaliar_pagamento_proximo(reg: dict, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    dias = int(p.get("dias") or 7)
    hoje_s = hoje_iso()
    lim_s = (date.today() + timedelta(days=dias)).strftime("%Y-%m-%d")
    with conectar(db_path) as conn:
        q = "SELECT id, ticker, data_pagamento, valor_por_ativo FROM proventos WHERE status != 'CANCELADO' AND data_pagamento IS NOT NULL AND data_pagamento >= ? AND data_pagamento <= ?"
        args = [hoje_s, lim_s]
        if tk:
            q += " AND UPPER(ticker) = ?"
            args.append(tk)
        rows = conn.execute(q, args).fetchall()
    disparou = False
    for r in rows:
        if _registrar_disparo(
            reg["id"], "pagamento_proximo", r["ticker"],
            f"Pagamento próximo em {r['ticker']} ({'/'.join(reversed(str(r['data_pagamento'])[:10].split('-')))})",
            _frase_provento(r["id"], db_path),
            "positivo", uma_vez=True, chave_extra=f"dpag_{r['id']}_{r['data_pagamento']}", db_path=db_path,
        ):
            disparou = True
    return disparou


def _avaliar_variacao_dividendo(reg: dict, direcao: str, db_path: str | None) -> bool:
    """Avalia `reducao_dividendo` ou `aumento_dividendo` comparando os 2 proventos ordinários mais recentes."""
    tk, p = reg["ticker"], reg["parametros"]
    lim_pct = float(p.get("variacao_min_pct") or 5.0)
    with conectar(db_path) as conn:
        q = """
            SELECT id, ticker, valor_por_ativo, COALESCE(data_pagamento, data_com, data_ex, data_referencia) AS dt_ref
            FROM proventos
            WHERE status != 'CANCELADO' AND valor_por_ativo > 0
        """
        args = []
        if tk:
            q += " AND UPPER(ticker) = ?"
            args.append(tk)
        q += " ORDER BY dt_ref DESC, id DESC"
        rows = conn.execute(q, args).fetchall()
    por_tk: dict[str, list[dict]] = {}
    for r in rows:
        por_tk.setdefault(r["ticker"].upper(), []).append(dict(r))
    disparou = False
    for t, lst in por_tk.items():
        if len(lst) < 2:
            continue
        atual, ant = float(lst[0]["valor_por_ativo"]), float(lst[1]["valor_por_ativo"])
        if ant <= 0:
            continue
        var_pct = ((atual / ant) - 1.0) * 100.0
        if direcao == "reducao" and var_pct <= -lim_pct:
            if _registrar_disparo(
                reg["id"], "reducao_dividendo", t,
                f"Redução de dividendo em {t} ({var_pct:.1f}%)",
                f"Provento caiu de R$ {ant:.4f} para R$ {atual:.4f} ({var_pct:.1f}%).",
                "atencao", uma_vez=True, chave_extra=f"red_{lst[0]['id']}_{lst[1]['id']}", db_path=db_path,
            ):
                disparou = True
        elif direcao == "aumento" and var_pct >= lim_pct:
            if _registrar_disparo(
                reg["id"], "aumento_dividendo", t,
                f"Aumento de dividendo em {t} (+{var_pct:.1f}%)",
                f"Provento subiu de R$ {ant:.4f} para R$ {atual:.4f} (+{var_pct:.1f}%).",
                "positivo", uma_vez=True, chave_extra=f"aum_{lst[0]['id']}_{lst[1]['id']}", db_path=db_path,
            ):
                disparou = True
    return disparou


def _avaliar_alteracao_payout(reg: dict, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    var_min_pp = float(p.get("variacao_min_pp") or 10.0)
    payout_max = p.get("payout_max")
    with conectar(db_path) as conn:
        q = "SELECT ticker, periodo, dividendos_pagos, lucro_liquido FROM demonstracoes WHERE dividendos_pagos IS NOT NULL AND lucro_liquido IS NOT NULL AND lucro_liquido > 0"
        args = []
        if tk:
            q += " AND UPPER(ticker) = ?"
            args.append(tk)
        q += " ORDER BY periodo DESC"
        rows = conn.execute(q, args).fetchall()
    por_tk: dict[str, list[tuple[str, float]]] = {}
    for r in rows:
        pay = (abs(float(r["dividendos_pagos"])) / float(r["lucro_liquido"])) * 100.0
        por_tk.setdefault(r["ticker"].upper(), []).append((r["periodo"], pay))
    disparou = False
    for t, lst in por_tk.items():
        pay_atual = lst[0][1]
        if payout_max is not None and pay_atual >= float(payout_max):
            if _registrar_disparo(
                reg["id"], "alteracao_payout", t,
                f"Payout elevado em {t} ({pay_atual:.1f}%)",
                f"Payout no período {lst[0][0]} atingiu {pay_atual:.1f}% (limite {payout_max}%).",
                "atencao", uma_vez=True, chave_extra=f"paymax_{lst[0][0]}", db_path=db_path,
            ):
                disparou = True
        elif len(lst) >= 2:
            diff_pp = pay_atual - lst[1][1]
            if abs(diff_pp) >= var_min_pp:
                if _registrar_disparo(
                    reg["id"], "alteracao_payout", t,
                    f"Alteração de payout em {t} ({diff_pp:+.1f} p.p.)",
                    f"Payout mudou de {lst[1][1]:.1f}% ({lst[1][0]}) para {pay_atual:.1f}% ({lst[0][0]}).",
                    "atencao", uma_vez=True, chave_extra=f"payvar_{lst[0][0]}_{lst[1][0]}", db_path=db_path,
                ):
                    disparou = True
    return disparou


def _avaliar_preco_teto(reg: dict, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    if not tk:
        return False
    ln = cruzar_lentes_empresa(tk, db_path=db_path)
    baz = ln["metodologias"].get("bazin") or {}
    margem = baz.get("margem_teto_pct")
    teto = baz.get("preco_teto")
    if margem is None:
        # Fallback local: calcula Bazin diretamente de eventos_corporativos/proventos 12m + último preço
        d12 = (date.today() - timedelta(days=365)).strftime("%Y-%m-%d")
        taxa = float(p.get("taxa_bazin") or 0.06)
        with conectar(db_path) as conn:
            row_px = conn.execute(
                "SELECT fechamento FROM precos_historicos WHERE UPPER(ticker) = ? ORDER BY data DESC LIMIT 1",
                (tk,),
            ).fetchone()
            row_f = conn.execute("SELECT preco FROM fundamentos WHERE UPPER(ticker) = ? LIMIT 1", (tk,)).fetchone()
            px = float(row_px["fechamento"]) if row_px else (float(row_f["preco"]) if (row_f and row_f["preco"]) else None)
            row_d = conn.execute(
                "SELECT SUM(valor) AS s FROM eventos_corporativos WHERE UPPER(ticker) = ? AND tipo IN ('dividendo', 'jcp') AND valor > 0 AND data >= ?",
                (tk, d12),
            ).fetchone()
            dpa = float(row_d["s"]) if (row_d and row_d["s"]) else 0.0
            if dpa <= 0:
                row_p = conn.execute(
                    "SELECT SUM(valor_por_ativo) AS s FROM proventos WHERE UPPER(ticker) = ? AND status != 'CANCELADO' AND valor_por_ativo > 0 AND COALESCE(data_pagamento, data_com, data_ex) >= ?",
                    (tk, d12),
                ).fetchone()
                dpa = float(row_p["s"]) if (row_p and row_p["s"]) else 0.0
        if px and px > 0 and dpa > 0 and taxa > 0:
            teto = round(dpa / taxa, 2)
            margem = round(((teto - px) / teto) * 100.0, 2)
    lim = float(p.get("margem_min_pct") or 0.0)
    if margem is not None and margem >= lim:
        return _registrar_disparo(
            reg["id"], "preco_teto", tk, f"{tk} abaixo do Preço-Teto Bazin",
            f"Margem vs Preço-Teto: +{margem:.1f}% (Teto R$ {teto}).",
            "positivo", chave_extra=f"teto_{round(margem, 1)}", db_path=db_path,
        )
    return False


def _avaliar_fundamento(reg: dict, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    with conectar(db_path) as conn:
        q = "SELECT ticker, pl, pvp, roe, roic, graham_margem_pct FROM fundamentos"
        args = []
        if tk:
            q += " WHERE UPPER(ticker) = ?"
            args.append(tk)
        rows = conn.execute(q, args).fetchall()
    disparou = False
    for r in rows:
        motivos = []
        if p.get("pl_max") is not None and r["pl"] is not None and 0 < float(r["pl"]) <= float(p["pl_max"]):
            motivos.append(f"P/L={r['pl']:.1f} <= {p['pl_max']}")
        if p.get("pvp_max") is not None and r["pvp"] is not None and 0 < float(r["pvp"]) <= float(p["pvp_max"]):
            motivos.append(f"P/VP={r['pvp']:.2f} <= {p['pvp_max']}")
        if p.get("roe_min") is not None and r["roe"] is not None and float(r["roe"]) >= float(p["roe_min"]):
            motivos.append(f"ROE={r['roe']:.1f}% >= {p['roe_min']}%")
        if p.get("roic_min") is not None and r["roic"] is not None and float(r["roic"]) >= float(p["roic_min"]):
            motivos.append(f"ROIC={r['roic']:.1f}% >= {p['roic_min']}%")
        if p.get("graham_margem_min") is not None and r["graham_margem_pct"] is not None and float(r["graham_margem_pct"]) >= float(p["graham_margem_min"]):
            motivos.append(f"Margem Graham={r['graham_margem_pct']:.1f}% >= {p['graham_margem_min']}%")
        if motivos:
            if _registrar_disparo(
                reg["id"], "fundamento", r["ticker"],
                f"Alerta fundamentalista em {r['ticker']}",
                "Condições atingidas: " + "; ".join(motivos),
                "positivo", chave_extra="_".join(motivos)[:40], db_path=db_path,
            ):
                disparou = True
    return disparou


def _avaliar_tecnico_direto(reg: dict, tp: str, radar_cache: list, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    # 1) Avaliação direta sobre precos_historicos do ticker especificado (funciona mesmo fora da carteira)
    if tk:
        rows = _carregar_precos_ticker(tk, db_path=db_path)
        if len(rows) >= 22:
            closes = [float(r["fechamento"]) for r in rows]
            highs = [float(r["maxima"] or r["fechamento"]) for r in rows]
            lows = [float(r["minima"] or r["fechamento"]) for r in rows]
            vols = [float(r["volume"] or 0.0) for r in rows]
            if tp == "cruzamento_tecnico":
                curta = int(p.get("sma_curta") or 5)
                longa = int(p.get("sma_longa") or 20)
                if len(closes) >= longa + 1:
                    c_ant = sum(closes[-curta - 1:-1]) / curta
                    l_ant = sum(closes[-longa - 1:-1]) / longa
                    c_now = sum(closes[-curta:]) / curta
                    l_now = sum(closes[-longa:]) / longa
                    if (c_ant <= l_ant and c_now > l_now) or (c_ant >= l_ant and c_now < l_now):
                        lado = "alta" if c_now > l_now else "baixa"
                        return _registrar_disparo(
                            reg["id"], tp, tk, f"Cruzamento técnico de {lado} em {tk}",
                            f"SMA{curta} ({c_now:.2f}) cruzou SMA{longa} ({l_now:.2f}) para {lado}.",
                            "atencao", uma_vez=True, chave_extra=f"cruz_{lado}_{rows[-1]['data']}", db_path=db_path,
                        )
            elif tp == "volatilidade":
                lim_vol = float(p.get("vol_min_pct") or 35.0)
                rets = [(closes[i] / closes[i - 1]) - 1.0 for i in range(max(1, len(closes) - 20), len(closes)) if closes[i - 1] > 0]
                if len(rets) >= 5:
                    m = sum(rets) / len(rets)
                    vol_aa = math.sqrt(sum((x - m) ** 2 for x in rets) / max(1, len(rets) - 1)) * math.sqrt(252.0) * 100.0
                    if vol_aa >= lim_vol:
                        return _registrar_disparo(
                            reg["id"], tp, tk, f"Volatilidade elevada em {tk} ({vol_aa:.1f}% a.a.)",
                            f"Volatilidade anualizada (20d) de {tk} atingiu {vol_aa:.1f}% (limite {lim_vol:.1f}%).",
                            "atencao", uma_vez=True, chave_extra=f"vol_{rows[-1]['data']}", db_path=db_path,
                        )
            elif tp == "volume":
                mult = float(p.get("mult_media") or 2.0)
                media_v = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else 0.0
                if media_v > 0 and vols[-1] >= media_v * mult:
                    rel = vols[-1] / media_v
                    return _registrar_disparo(
                        reg["id"], tp, tk, f"Volume anormal em {tk} ({rel:.1f}x média)",
                        f"Volume de {tk} atingiu {rel:.2f}x a média de 20 pregões.",
                        "atencao", uma_vez=True, chave_extra=f"volm_{rows[-1]['data']}", db_path=db_path,
                    )
            elif tp == "rompimento":
                jan = int(p.get("janela") or 20)
                if len(closes) >= jan + 1:
                    max_ant = max(highs[-jan - 1:-1])
                    min_ant = min(lows[-jan - 1:-1])
                    if closes[-1] > max_ant:
                        return _registrar_disparo(
                            reg["id"], tp, tk, f"Rompimento de resistência em {tk}",
                            f"Fechamento R$ {closes[-1]:.2f} superou máxima de {jan} pregões (R$ {max_ant:.2f}).",
                            "positivo", uma_vez=True, chave_extra=f"romp_alta_{rows[-1]['data']}", db_path=db_path,
                        )
                    if closes[-1] < min_ant:
                        return _registrar_disparo(
                            reg["id"], tp, tk, f"Perda de suporte em {tk}",
                            f"Fechamento R$ {closes[-1]:.2f} perdeu mínima de {jan} pregões (R$ {min_ant:.2f}).",
                            "atencao", uma_vez=True, chave_extra=f"romp_baixa_{rows[-1]['data']}", db_path=db_path,
                        )
        return False

    # 2) Sem ticker especifico: usa radar tecnico da carteira
    if not radar_cache:
        radar_cache.append(executar_radar_tecnico(db_path=db_path))
    radar = radar_cache[0]
    mapa_sinal = {
        "cruzamento_tecnico": {"cruzamento_medias", "golden_cross", "death_cross"},
        "volume": {"volume_anormal"},
        "rompimento": {"rompimento_resistencia", "perda_suporte"},
        "volatilidade": {"expansao_volatilidade", "compressao_bollinger"},
    }[tp]
    disparou = False
    for it in radar.get("itens") or []:
        inter = set(it["sinais"]) & mapa_sinal
        if inter:
            if _registrar_disparo(
                reg["id"], tp, it["ticker"], f"Sinal técnico em {it['ticker']}: {', '.join(sorted(inter))}",
                f"{it['ticker']} fechou a R$ {it['fechamento']} ({it['variacao_dia_pct']:+.2f}%), RSI={it['rsi14']}.",
                "atencao", chave_extra=",".join(sorted(inter)), db_path=db_path,
            ):
                disparou = True
    return disparou


def _avaliar_noticia(reg: dict, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    dir_alvo = (p.get("direcao") or "").strip().lower()
    with conectar(db_path) as conn:
        nrows = conn.execute("SELECT id, titulo, direcao, ticker FROM noticias ORDER BY publicado_ts DESC LIMIT 20").fetchall()
    for nr in nrows:
        if tk and (nr["ticker"] or "").upper() != tk:
            continue
        direc = (nr["direcao"] or "").lower()
        if direc in ("neutro", ""):
            continue
        if dir_alvo and direc != dir_alvo:
            continue
        if _registrar_disparo(
            reg["id"], "noticia", nr["ticker"] or tk or "MERCADO", f"Notícia direcional: {nr['direcao']}",
            nr["titulo"], "atencao", uma_vez=True, chave_extra=f"not_{nr['id']}", db_path=db_path,
        ):
            return True
    return False


def _cotacao_agora(tk: str, db_path: str | None) -> dict:
    try:
        from memoria_mercado import buscar_ativos_memoria
        for x in buscar_ativos_memoria(query=tk, escopo="todos", limite=5, db_path=db_path).get("itens") or []:
            if x.get("ticker") == tk and x.get("preco"):
                return x
    except Exception:
        pass
    return {}


def _reais(v) -> str:
    return "R$ " + f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(v) -> str:
    return f"{'+' if v >= 0 else '−'}{abs(float(v)):.2f}%".replace(".", ",")


def _avaliar_preco_alvo(reg: dict, db_path: str | None) -> bool:
    """A cotação chegou no valor que a pessoa marcou (para cima ou para baixo)."""
    tk, p = reg["ticker"], reg["parametros"]
    try:
        alvo = float(p.get("valor"))
    except (TypeError, ValueError):
        return False
    x = _cotacao_agora(tk, db_path)
    if not x:
        return False
    px, abaixo = float(x["preco"]), (p.get("sentido") or "acima") == "abaixo"
    if (px > alvo) if abaixo else (px < alvo):
        return False
    return _registrar_disparo(reg["id"], "preco_alvo", tk, f"{tk} chegou em {_reais(px)}",
                              f"Você pediu aviso quando {tk} ficasse {'abaixo' if abaixo else 'acima'} de {_reais(alvo)}. Agora está em {_reais(px)}.",
                              "atencao", chave_extra=f"alvo_{alvo}_{'b' if abaixo else 'a'}", db_path=db_path)


def _avaliar_variacao_dia(reg: dict, db_path: str | None) -> bool:
    """O ativo subiu ou caiu mais que X% no dia."""
    tk, p = reg["ticker"], reg["parametros"]
    lim = abs(float(p.get("pct") or 3.0))
    x = _cotacao_agora(tk, db_path)
    var = x.get("variacao_pct")
    if var is None or abs(float(var)) < lim:
        return False
    return _registrar_disparo(reg["id"], "variacao_dia", tk, f"{tk} {'subiu' if var > 0 else 'caiu'} {_pct(var)[1:]} hoje",
                              f"{tk} está em {_reais(x['preco'])}, {_pct(var)} no dia. Você pediu aviso a partir de {str(lim).rstrip('0').rstrip('.').replace('.', ',')}%.",
                              "atencao", chave_extra=f"var_{'up' if var > 0 else 'down'}", db_path=db_path)


def _avaliar_carteira_dia(reg: dict, db_path: str | None) -> bool:
    """A carteira inteira subiu ou caiu mais que X% no dia (soma do que cada ativo mexeu)."""
    from lobos import consolidar_carteira
    lim = abs(float(reg["parametros"].get("pct") or 2.0))
    cart = consolidar_carteira(db_path=db_path)
    total, ganho, mexeram = float(cart["resumo"].get("total_atual") or 0.0), 0.0, []
    for it in cart.get("itens") or []:
        var = _cotacao_agora(it["ticker"], db_path).get("variacao_pct")
        if var is None:
            continue
        g = float(it.get("valor_atual") or 0.0) * float(var) / (100.0 + float(var))
        ganho += g
        mexeram.append((abs(g), it["ticker"], float(var)))
    if total <= 0 or not mexeram:
        return False
    pct = ganho / (total - ganho) * 100.0
    if abs(pct) < lim:
        return False
    quem = ", ".join(f"{t} {_pct(v)}" for _, t, v in sorted(mexeram, reverse=True)[:3])
    return _registrar_disparo(reg["id"], "carteira_dia", "CARTEIRA", f"Sua carteira {'subiu' if pct > 0 else 'caiu'} {_pct(pct)[1:]} hoje",
                              f"Resultado do dia: {'+' if ganho >= 0 else '−'}{_reais(abs(ganho))}. Quem mais pesou: {quem}.",
                              "atencao", chave_extra=f"cart_{'up' if pct > 0 else 'down'}", db_path=db_path)


def _avaliar_noticia_carteira(reg: dict, db_path: str | None) -> bool:
    """Saiu notícia de um ativo que a pessoa tem (ou do ativo escolhido)."""
    tk = reg["ticker"]
    with conectar(db_path) as conn:
        meus = {tk} if tk else {r["ticker"].upper() for r in conn.execute("SELECT ticker FROM ativos")}
        nrows = conn.execute("SELECT id, titulo, fonte, ticker, direcao FROM noticias WHERE COALESCE(ticker,'') != '' ORDER BY publicado_ts DESC LIMIT 60").fetchall()
    disparou = False
    for nr in nrows:
        t = (nr["ticker"] or "").upper()
        if t not in meus:
            continue
        if _registrar_disparo(reg["id"], "noticia_carteira", t, f"Notícia de {t}", f"{nr['titulo']}" + (f" ({nr['fonte']})" if nr["fonte"] else ""),
                              "info", uma_vez=True, chave_extra=f"notc_{nr['id']}", db_path=db_path):
            disparou = True
            break   # uma por rodada: não vira enxurrada de mensagem
    return disparou


def _avaliar_crise(reg: dict, db_path: str | None) -> bool:
    """O noticiário esquentou num tema de risco: avisa com o tema e o quanto um cenário de crise pesaria na carteira."""
    from cenarios import analisar_agora
    minimo = int(reg["parametros"].get("mencoes") or 8)
    a = analisar_agora(db_path=db_path)
    quentes = [t for t in a.get("temas_quentes_hoje") or [] if int(t.get("mencoes") or 0) >= minimo]
    if not quentes:
        return False
    tema = quentes[0]
    pior = min(a.get("simulacoes") or [{}], key=lambda s: s.get("impacto_total_pct") or 0.0)
    extra = (f" No cenário “{pior.get('nome')}”, a sua carteira mexeria {_pct(pior['impacto_total_pct'])} ({'+' if pior['impacto_total_rs'] >= 0 else '−'}{_reais(abs(pior['impacto_total_rs']))})."
             if pior.get("impacto_total_pct") is not None else "")
    return _registrar_disparo(reg["id"], "crise", "MERCADO", f"Noticiário quente: {tema['tema']}",
                              f"{tema['mencoes']} notícias sobre {tema['tema']} nas últimas {a.get('janela_horas', 72)} horas.{extra} É simulação, não previsão.",
                              "atencao", chave_extra=f"crise_{tema['tema']}", db_path=db_path)


def _avaliar_demonstracao(reg: dict, db_path: str | None) -> bool:
    tk, p = reg["ticker"], reg["parametros"]
    dias = int(p.get("dias") or 7)
    corte = (date.today() - timedelta(days=dias)).strftime("%Y-%m-%d")
    with conectar(db_path) as conn:
        q = "SELECT ticker, periodo, tipo_periodo, fonte, atualizado_em FROM demonstracoes WHERE substr(atualizado_em, 1, 10) >= ?"
        args = [corte]
        if tk:
            q += " AND UPPER(ticker) = ?"
            args.append(tk)
        q += " ORDER BY atualizado_em DESC LIMIT 20"
        rows = conn.execute(q, args).fetchall()
    disparou = False
    for r in rows:
        if _registrar_disparo(
            reg["id"], "demonstracao", r["ticker"],
            f"Nova demonstração financeira: {r['ticker']} ({r['periodo']})",
            f"Demonstração {r['tipo_periodo']} ({r['periodo']}) atualizada em {r['atualizado_em']} via {r['fonte'] or 'CVM'}.",
            "info", uma_vez=True, chave_extra=f"demo_{r['ticker']}_{r['periodo']}_{r['tipo_periodo']}", db_path=db_path,
        ):
            disparou = True
    return disparou


def _enfileirar_canais_externos(
    reg: dict,
    ticker: str,
    titulo: str,
    mensagem: str,
    chave_dedup: str,
    disparo_id: int | None = None,
    db_path: str | None = None,
    conn=None,
) -> None:
    canal_cfg = (reg.get("canal") or "app").strip().lower()
    destino = (reg.get("destino") or "").strip()
    if not canal_cfg or canal_cfg == "app":
        return
    canais = [c.strip() for c in canal_cfg.split("+") if c.strip() and c.strip() != "app"]
    for ch in canais:
        if ch in ("smtp", "email") and destino:
            enfileirar_notificacao(
                canal="smtp",
                destino=destino,
                assunto=f"[Carteirada] {titulo}",
                corpo_texto=f"{titulo}\n{mensagem}\n\nAviso: alerta informativo local, sem recomendação.",
                chave_dedup=chave_dedup,
                disparo_id=disparo_id,
                db_path=db_path, conn=conn,
            )
        elif ch == "whatsapp":
            # vai para a conversa ou o grupo que o usuário escolheu ao conectar o WhatsApp dele
            if ticker.upper() in ("CARTEIRA", "MERCADO"):
                from db import get_config
                if get_config("wpp_esconder_valores", "0", db_path=db_path) == "1":   # grupo com mais gente: não mostra quanto a pessoa tem
                    import re as _re
                    mensagem = _re.sub(r"[+−-]?R\$ ?[\d.]+,\d{2}", "R$ •••", mensagem)
            enfileirar_notificacao(
                canal="whatsapp", destino=destino or "conversa escolhida", assunto=titulo,
                corpo_texto=f"*{titulo}*\n{mensagem}", chave_dedup=chave_dedup, disparo_id=disparo_id, db_path=db_path, conn=conn,
            )
        elif ch == "whatsapp_simulado":
            san = sanitizar_mensagem_externa({
                "ticker": ticker,
                "regra": titulo,
                "valores_publicos": mensagem,
                "fonte": "Carteirada Local",
            })
            enfileirar_notificacao(
                canal="whatsapp_simulado",
                destino=destino or "Compartilhamento simulado",
                assunto=titulo,
                corpo_texto=san["mensagem"],
                chave_dedup=chave_dedup,
                disparo_id=disparo_id,
                db_path=db_path, conn=conn,
            )


def _avaliar_regra_visual(reg: dict, db_path: str | None, agora_dt: datetime | None = None) -> bool:
    """Avalia regra visual (AST) via motor único com disparo por transição, rearme e supressão de evento defasado."""
    tk = (reg.get("ticker") or "").strip().upper()
    ast_regra = reg.get("regra_visual")
    if not tk or not ast_regra:
        return False

    tf = (reg.get("parametros") or {}).get("timeframe","1D")
    candles = serie_da_regra(tk,tf,db_path)[-500:]
    if not candles:
        return False

    # Supressão de evento defasado (opcional, ex.: max_dias_defasagem nos parâmetros)
    p = reg.get("parametros") or {}
    max_defas = p.get("max_dias_defasagem")
    instante = str(candles[-1]["t"])
    ultima_data_s = instante[:10]
    if max_defas is not None and ultima_data_s:
        try:
            dt_ult = datetime.strptime(ultima_data_s, "%Y-%m-%d").date()
            ref_hoje = (agora_dt.date() if agora_dt else date.today())
            if (ref_hoje - dt_ult).days > int(max_defas):
                return False
        except ValueError:
            pass

    from regras_motor import listar_desenhos_graficos
    from functools import lru_cache
    desenhos_map = {int(d["id"]):d for d in listar_desenhos_graficos(ticker=tk,timeframe=tf,db_path=db_path)}
    fund = lru_cache(maxsize=20)(lambda t: dados_na_data(tk,t,db_path))
    ctx = enriquecer_contexto_candles(candles, extras=fund)
    ev = avaliar_regra(ast_regra, ctx, desenhos_map=desenhos_map)
    if ev.get("status") == "INDISPONIVEL":
        return False

    estado_atual = 1 if ev.get("aprovado") else 0
    estado_anterior = reg.get("ultimo_estado_bool")
    modo = (reg.get("modo_disparo") or "transicao").strip().lower()

    # Persiste estado atual para sobreviver a reinícios e controlar rearme
    with conectar(db_path) as conn:
        conn.execute("UPDATE alertas_regras SET ultimo_estado_bool = ? WHERE id = ?", (estado_atual, reg["id"]))

    if estado_atual == 0:
        return False

    # Modo transição: só dispara se era False (0) ou primeira avaliação (None) -> True (1).
    # Se já estava True (1), exige retorno a False (rearme) antes de disparar de novo.
    if modo == "transicao" and estado_anterior == 1:
        return False

    resumo = resumir_regra_ptbr(ast_regra)
    titulo = f"Regra atendida em {tk} · {tf}"
    msg = f"{resumo} | Fechamento: R$ {ctx['atual'].get('fechamento')} em {instante} ({tf})."
    if ctx["atual"].get("volume_relativo_20") is not None:
        msg += f" Volume de {ctx['atual']['volume_relativo_20']:.2f} vezes a média das 20 velas anteriores."
    chave_extra = f"rv_{reg['id']}_{tf}_{instante}"
    disparou = _registrar_disparo(
        reg["id"], "regra_visual", tk, titulo, msg, "positivo", chave_extra=chave_extra, db_path=db_path,
    )
    return disparou


def avaliar_alertas(db_path: str | None = None, agora_dt: datetime | None = None) -> dict:
    """Avalia todas as regras ativas nos 14 gatilhos + regras visuais respeitando deduplicação, cooldown e horário silencioso."""
    regras = [r for r in listar_regras_alertas(db_path=db_path) if r["ativo"]]
    novos = 0

    # 1) Alertas automáticos do calendário de proventos (próximos 7 dias)
    cal = calendario_proventos(visao="lista", escopo="carteira", db_path=db_path)
    for al in cal.get("alertas_proximos_7d") or []:
        tp = "data_com_proxima" if "Data-Com" in al["evento"] else "pagamento_proximo"
        dia = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso and len(iso) >= 10 else "sem data"
        por_acao = "R$ " + f"{float(al['valor_por_ativo'] or 0):.4f}".rstrip("0").rstrip(".").replace(".", ",")
        if _registrar_disparo(
            None, tp, al["ticker"], f"{al['evento']}: {al['ticker']}",
            f"{al['ticker']} paga {por_acao} por ação em {dia(al['data_pagamento'])}. Vale para quem tinha o papel em {dia(al['data_com'])} (data-com).",
            "info", uma_vez=True, chave_extra=f"{al['data_com']}|{al['data_pagamento']}", db_path=db_path,
        ):
            novos += 1

    # 2) Avalia todas as 14 categorias + regra_visual
    radar_cache: list = []
    avaliadores = {
        "dividendo_anunciado": lambda r: _avaliar_dividendo_anunciado(r, db_path),
        "data_com_proxima": lambda r: _avaliar_data_com_proxima(r, db_path),
        "pagamento_proximo": lambda r: _avaliar_pagamento_proximo(r, db_path),
        "reducao_dividendo": lambda r: _avaliar_variacao_dividendo(r, "reducao", db_path),
        "aumento_dividendo": lambda r: _avaliar_variacao_dividendo(r, "aumento", db_path),
        "alteracao_payout": lambda r: _avaliar_alteracao_payout(r, db_path),
        "preco_teto": lambda r: _avaliar_preco_teto(r, db_path),
        "fundamento": lambda r: _avaliar_fundamento(r, db_path),
        "cruzamento_tecnico": lambda r: _avaliar_tecnico_direto(r, "cruzamento_tecnico", radar_cache, db_path),
        "volatilidade": lambda r: _avaliar_tecnico_direto(r, "volatilidade", radar_cache, db_path),
        "volume": lambda r: _avaliar_tecnico_direto(r, "volume", radar_cache, db_path),
        "rompimento": lambda r: _avaliar_tecnico_direto(r, "rompimento", radar_cache, db_path),
        "noticia": lambda r: _avaliar_noticia(r, db_path),
        "demonstracao": lambda r: _avaliar_demonstracao(r, db_path),
        "regra_visual": lambda r: _avaliar_regra_visual(r, db_path, agora_dt=agora_dt),
        "preco_alvo": lambda r: _avaliar_preco_alvo(r, db_path),
        "variacao_dia": lambda r: _avaliar_variacao_dia(r, db_path),
        "carteira_dia": lambda r: _avaliar_carteira_dia(r, db_path),
        "noticia_carteira": lambda r: _avaliar_noticia_carteira(r, db_path),
        "crise": lambda r: _avaliar_crise(r, db_path),
    }

    suprimidos_silencio = 0
    for reg in regras:
        if _em_horario_silencioso(reg.get("horario_silencioso") or "", agora_dt=agora_dt):
            suprimidos_silencio += 1
            continue
        if _em_cooldown(reg.get("ultimo_disparo_em") or "", int(reg.get("intervalo_min") or 60)):
            continue
        fn = avaliadores.get(reg["tipo"])
        if not fn:
            continue
        if fn(reg):
            novos += 1
            with conectar(db_path) as conn:
                conn.execute("UPDATE alertas_regras SET ultimo_disparo_em = ? WHERE id = ?", (agora_iso(), reg["id"]))

    return {
        "ok": True,
        "novos_disparos": novos,
        "regras_avaliadas": len(regras),
        "suprimidos_horario_silencioso": suprimidos_silencio,
        "gatilhos_suportados": len(TIPOS_ALERTAS_14),
        "suporta_regra_visual": True,
    }


def listar_alertas(apenas_nao_lidos: bool = False, db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        q = "SELECT * FROM alertas_disparos"
        if apenas_nao_lidos:
            q += " WHERE lido = 0"
        q += " ORDER BY id DESC LIMIT 100"
        return [dict(r) for r in conn.execute(q).fetchall()]


def marcar_alerta_lido(alerta_id: int, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        cur = conn.execute("UPDATE alertas_disparos SET lido = 1 WHERE id = ?", (int(alerta_id),))
    return {"ok": cur.rowcount > 0, "id": alerta_id}
