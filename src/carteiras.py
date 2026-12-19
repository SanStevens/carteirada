"""Construtor de Múltiplas Carteiras e Simulador de Rebalanceamento — Carteirada V3.0 (Etapa 10).

Permite criar, duplicar, editar, excluir, comparar, exportar e importar carteiras
independentes (real, simulada, dividendos, crescimento, internacional, FIIs, personalizada
ou baseada em estratégia), além de simular rebalanceamento por 6 metodologias sem executar
nenhuma operação real.
"""
import json
from db import conectar, agora_iso, hoje_iso
from identidade import identificar_ativo
from dados import carregar_serie_precos
from quant import volatilidade_anualizada, retornos_simples, concentracao_multidimensional

TIPOS_CARTEIRA = {
    "real", "simulada", "dividendos", "crescimento",
    "internacional", "fiis", "personalizada", "estrategia",
}


def criar_carteira(
    nome: str,
    tipo: str = "simulada",
    capital_inicial: float = 10000.0,
    data_inicial: str = "",
    estrategia_id: str = "",
    benchmark: str = "IBOV",
    itens: list[dict] | None = None,
    db_path: str | None = None,
) -> dict:
    tp = tipo if tipo in TIPOS_CARTEIRA else "simulada"
    now = agora_iso()
    d_ini = data_inicial or hoje_iso()
    with conectar(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO carteiras (
                nome, tipo, estrategia_id, capital_inicial, data_inicial, benchmark, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (nome.strip(), tp, estrategia_id, float(capital_inicial or 10000.0), d_ini, benchmark.upper(), now, now),
        )
        cid = cur.lastrowid
        for it in (itens or []):
            conn.execute(
                """
                INSERT INTO carteira_itens (
                    carteira_id, ticker, nome, classe, setor, quantidade, preco_medio, peso_alvo_pct, criado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cid,
                    str(it["ticker"]).strip().upper(),
                    str(it.get("nome") or it["ticker"]).strip(),
                    str(it.get("classe") or "acao_br"),
                    str(it.get("setor") or "Geral"),
                    float(it.get("quantidade") or 0),
                    float(it.get("preco_medio") or 0),
                    float(it.get("peso_alvo_pct") or 0),
                    now,
                ),
            )
    return {"ok": True, "id": cid, "nome": nome.strip(), "tipo": tp}


def listar_carteiras(db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        carts = [dict(r) for r in conn.execute("SELECT * FROM carteiras ORDER BY id DESC").fetchall()]
        for c in carts:
            c["itens"] = [
                dict(r)
                for r in conn.execute("SELECT * FROM carteira_itens WHERE carteira_id = ? ORDER BY ticker", (c["id"],)).fetchall()
            ]
            c["politica_aportes"] = json.loads(c.get("politica_aportes") or "{}")
            c["politica_reinvestimento"] = json.loads(c.get("politica_reinvestimento") or "{}")
            c["politica_rebalanceamento"] = json.loads(c.get("politica_rebalanceamento") or "{}")
    return carts


def duplicar_carteira(carteira_id: int, novo_nome: str = "", db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        c = conn.execute("SELECT * FROM carteiras WHERE id = ?", (carteira_id,)).fetchone()
        if not c:
            return {"ok": False, "erro": "Carteira não encontrada."}
        itens = [dict(r) for r in conn.execute("SELECT * FROM carteira_itens WHERE carteira_id = ?", (carteira_id,)).fetchall()]
    return criar_carteira(
        nome=novo_nome or f"{c['nome']} (Cópia)",
        tipo=c["tipo"],
        capital_inicial=c["capital_inicial"],
        data_inicial=c["data_inicial"],
        estrategia_id=c["estrategia_id"],
        benchmark=c["benchmark"],
        itens=itens,
        db_path=db_path,
    )


def excluir_carteira(carteira_id: int, confirmacao: bool = False, db_path: str | None = None) -> dict:
    if not confirmacao:
        return {"ok": False, "erro": "Confirmação explícita obrigatória para excluir a carteira."}
    with conectar(db_path) as conn:
        cur = conn.execute("DELETE FROM carteiras WHERE id = ?", (int(carteira_id),))
    return {"ok": cur.rowcount > 0, "id": carteira_id}


_CAMPOS_CSV = ("ticker", "nome", "classe", "setor", "quantidade", "preco_medio", "peso_alvo_pct")


def exportar_carteira(carteira_id: int, db_path: str | None = None, formato: str = "json") -> dict:
    """Carteira em JSON (reimportável inteira) ou CSV (itens, separador ';', abre no Excel/Sheets)."""
    import csv, io, json as _json
    for c in listar_carteiras(db_path=db_path):
        if c["id"] == carteira_id:
            if (formato or "json").lower() == "csv":
                buf = io.StringIO()
                w = csv.writer(buf, delimiter=";", lineterminator="\n")
                w.writerow(_CAMPOS_CSV)
                for it in c.get("itens") or []:
                    w.writerow([it.get(k, "") for k in _CAMPOS_CSV])
                conteudo = buf.getvalue()
            else:
                conteudo = _json.dumps({"versao_exportacao": "3.0", "carteira": c}, ensure_ascii=False, indent=1, default=str)
            return {"ok": True, "versao_exportacao": "3.0", "carteira": c, "formato": formato, "conteudo": conteudo}
    return {"ok": False, "erro": "Carteira não encontrada."}


def importar_carteira(payload: dict | None = None, db_path: str | None = None, conteudo: str = "",
                      formato: str = "json", nome: str = "") -> dict:
    """Importa o que exportar_carteira gera: JSON inteiro, ou CSV de itens (com ';' ou ',')."""
    import csv, io, json as _json
    if payload is None:
        txt = (conteudo or "").strip()
        if not txt:
            return {"ok": False, "erro": "Cole o conteúdo exportado (JSON ou CSV)."}
        if (formato or "").lower() == "csv" or not txt.startswith("{"):
            sep = ";" if txt.splitlines()[0].count(";") >= txt.splitlines()[0].count(",") else ","
            itens = []
            for row in csv.DictReader(io.StringIO(txt), delimiter=sep):
                row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
                if not row.get("ticker"):
                    continue
                num = lambda v: float(str(v).replace(",", ".")) if v not in (None, "") else 0.0
                try:
                    itens.append({**row, "quantidade": num(row.get("quantidade")), "preco_medio": num(row.get("preco_medio")),
                                  "peso_alvo_pct": num(row.get("peso_alvo_pct"))})
                except ValueError:
                    return {"ok": False, "erro": f"Número inválido na linha de {row.get('ticker')}."}
            if not itens:
                return {"ok": False, "erro": "CSV sem linhas com ticker (cabeçalho esperado: " + ";".join(_CAMPOS_CSV) + ")."}
            payload = {"carteira": {"nome": nome or "Carteira Importada", "itens": itens}}
        else:
            try:
                payload = _json.loads(txt)
            except ValueError as e:
                return {"ok": False, "erro": f"JSON inválido: {e}"}
            if nome:
                (payload.get("carteira") if "carteira" in payload else payload)["nome"] = nome
    c = payload.get("carteira") if "carteira" in payload else payload
    if not c or not c.get("nome"):
        return {"ok": False, "erro": "Payload de importação inválido."}
    return criar_carteira(
        nome=c["nome"],
        tipo=c.get("tipo", "simulada"),
        capital_inicial=float(c.get("capital_inicial") or 10000.0),
        data_inicial=c.get("data_inicial", ""),
        estrategia_id=c.get("estrategia_id", ""),
        benchmark=c.get("benchmark", "IBOV"),
        itens=c.get("itens") or [],
        db_path=db_path,
    )


def simular_rebalanceamento(
    itens: list[dict],
    modo: str = "pesos_iguais",
    novo_aporte: float = 0.0,
    banda_desvio_pct: float = 5.0,
    db_path: str | None = None,
) -> dict:
    """Simula rebalanceamento (100% fictício) por 6 metodologias:
    - `pesos_iguais`: 1/N
    - `pesos_personalizados`: usa `peso_alvo_pct` informado
    - `novos_aportes`: direciona 100% do `novo_aporte` apenas para ativos abaixo do alvo (zero vendas!)
    - `volatilidade`: inverso da volatilidade histórica (1 / σ_i)
    - `contribuicao_risco`: aproxima paridade de risco (1 / σ_i normalizado)
    - `desvio_percentual`: só rebalanceia ativos cujo |peso_atual - peso_alvo| >= banda_desvio_pct
    """
    validos = [dict(it) for it in itens if float(it.get("valor_atual") or (float(it.get("quantidade") or 0) * float(it.get("preco_medio") or 0))) >= 0]
    if not validos:
        return {"ok": False, "erro": "Sem ativos para rebalancear."}

    for it in validos:
        if "valor_atual" not in it or it["valor_atual"] is None:
            it["valor_atual"] = float(it.get("quantidade") or 0) * float(it.get("preco_medio") or 0)
        it["valor_atual"] = float(it["valor_atual"])

    total_atual = sum(it["valor_atual"] for it in validos)
    total_final = total_atual + max(0.0, float(novo_aporte or 0.0))
    if total_final <= 0:
        return {"ok": False, "erro": "Patrimônio total nulo."}

    n = len(validos)
    # Define pesos-alvo conforme modo
    if modo == "pesos_iguais":
        alvos = [100.0 / n] * n
    elif modo in ("volatilidade", "contribuicao_risco"):
        inv_vols = []
        for it in validos:
            pts = carregar_serie_precos(it["ticker"], dias=260, db_path=db_path)
            vol = volatilidade_anualizada(retornos_simples([p["preco"] for p in pts])) if len(pts) >= 20 else None
            # Se sem historico, usa volatilidade conservadora (25% RV, 2% RF)
            v_ef = vol if (vol and vol > 0.005) else (0.02 if it.get("classe") == "renda_fixa" else 0.25)
            inv_vols.append(1.0 / v_ef)
        s_iv = sum(inv_vols) or 1.0
        alvos = [(iv / s_iv) * 100.0 for iv in inv_vols]
    else:
        brutos = [max(0.0, float(it.get("peso_alvo_pct") or 0.0)) for it in validos]
        sb = sum(brutos)
        alvos = [(b / sb) * 100.0 for b in brutos] if sb > 0 else ([100.0 / n] * n)

    ordens = []
    if modo == "novos_aportes":
        aporte = max(0.0, float(novo_aporte or 0.0))
        deficits = []
        for it, alvo in zip(validos, alvos):
            val_alvo = total_final * (alvo / 100.0)
            deficits.append(max(0.0, val_alvo - it["valor_atual"]))
        s_def = sum(deficits)
        for it, alvo, df in zip(validos, alvos, deficits):
            comprar = (aporte * (df / s_def)) if s_def > 0 else (aporte / n)
            peso_at = (it["valor_atual"] / total_atual * 100.0) if total_atual > 0 else 0.0
            peso_pos = ((it["valor_atual"] + comprar) / total_final * 100.0)
            ordens.append({
                "ticker": it["ticker"],
                "peso_atual_pct": round(peso_at, 2),
                "peso_alvo_pct": round(alvo, 2),
                "peso_pos_pct": round(peso_pos, 2),
                "ajuste_rs": round(comprar, 2),
                "acao_simulada": "APORTAR" if comprar > 0.01 else "MANTER",
            })
    else:
        for it, alvo in zip(validos, alvos):
            peso_at = (it["valor_atual"] / total_atual * 100.0) if total_atual > 0 else 0.0
            desvio = peso_at - alvo
            val_alvo = total_final * (alvo / 100.0)
            if modo == "desvio_percentual" and abs(desvio) < banda_desvio_pct:
                ajuste = 0.0
            else:
                ajuste = val_alvo - it["valor_atual"]
            ordens.append({
                "ticker": it["ticker"],
                "peso_atual_pct": round(peso_at, 2),
                "peso_alvo_pct": round(alvo, 2),
                "desvio_pp": round(desvio, 2),
                "ajuste_rs": round(ajuste, 2),
                "acao_simulada": "COMPRAR_SIMULADO" if ajuste > 0.01 else ("VENDER_SIMULADO" if ajuste < -0.01 else "MANTER"),
            })

    return {
        "ok": True,
        "simulacao_apenas": True,
        "aviso": "Simulação matemática de rebalanceamento — nenhuma ordem real é executada.",
        "modo": modo,
        "total_atual": round(total_atual, 2),
        "novo_aporte": round(max(0.0, float(novo_aporte or 0.0)), 2),
        "total_final": round(total_final, 2),
        "ordens_simuladas": ordens,
    }


def comparar_carteiras(carteiras_ids: list[int], db_path: str | None = None) -> dict:
    todas = {c["id"]: c for c in listar_carteiras(db_path=db_path)}
    out = []
    for cid in carteiras_ids:
        c = todas.get(cid)
        if not c:
            continue
        itens_enr = []
        for it in c["itens"]:
            ident = identificar_ativo(it["ticker"], nome=it.get("nome", ""), classe=it.get("classe", "acao_br"), setor_informado=it.get("setor", ""))
            d = dict(it)
            d["emissor_id"] = ident["emissor_id"]
            d["setor_id"] = ident["setor_id"]
            d["valor_atual"] = float(it.get("quantidade") or 0) * float(it.get("preco_medio") or 0)
            itens_enr.append(d)
        conc = concentracao_multidimensional(itens_enr)
        out.append({
            "id": c["id"],
            "nome": c["nome"],
            "tipo": c["tipo"],
            "benchmark": c["benchmark"],
            "qtd_ativos": len(itens_enr),
            "valor_total": round(sum(x["valor_atual"] for x in itens_enr), 2),
            "hhi_emissor": conc["por_emissor"]["hhi"],
            "hhi_setor": conc["por_setor"]["hhi"],
            "n_efetivo": conc["por_emissor"]["n_efetivo"],
        })
    return {"ok": True, "comparacao": out}
