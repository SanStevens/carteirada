"""Lançamentos da carteira: a posição só muda por compra ou venda registrada.

Regra de negócio: quantidade e preço médio não são campos editáveis. Cada compra entra no livro
(`movimentacoes`) e recalcula o preço médio; cada venda sai pelo preço médio e deixa o resultado
apurado. O histórico fica inteiro, e é dele que proventos e imposto fazem a conta.

Quem já tinha a posição cadastrada sem histórico ganha, no primeiro lançamento, uma linha de
"posição inicial" com a quantidade e o preço médio que estavam na tela, para o livro começar certo.
"""
from __future__ import annotations

from datetime import date

from db import conectar, agora_iso

EPS = 1e-9


def _posicao_livro(ticker: str, ate: str | None = None) -> dict:
    """Quantidade e custo do papel pelo livro (mesma conta do imposto), até o dia pedido."""
    import imposto
    movs = [m for m in imposto._movimentos_completos() if str(m["ticker"]).upper() == ticker]
    if not movs:
        return {"qtd": 0.0, "custo": 0.0, "linhas": 0}
    p = imposto.posicao_em(imposto.processar(movs)["posicoes"], ate or date.today().isoformat()).get(ticker) or {}
    return {"qtd": float(p.get("qtd") or 0.0), "custo": float(p.get("custo") or 0.0), "linhas": len(movs)}


def _resultado_vendas(ticker: str, dia: str) -> float:
    """Resultado apurado nas vendas do papel naquele dia, pela conta do imposto (day trade incluído)."""
    import imposto
    movs = [m for m in imposto._movimentos_completos() if str(m["ticker"]).upper() == ticker]
    if not movs:
        return 0.0
    return sum(float(v.get("resultado") or 0.0) for v in imposto.processar(movs)["vendas"] if v["data"] == dia)


def _ativo(conn, ticker: str):
    return conn.execute(
        "SELECT id, ticker, nome, classe, quantidade, preco_medio, criado_em FROM ativos WHERE UPPER(ticker) = ? AND classe != 'renda_fixa' ORDER BY id LIMIT 1",
        (ticker,)).fetchone()


def _classificar(conn, ticker: str) -> tuple[str, str, str]:
    m = conn.execute("SELECT nome_comercial, classe, setor FROM mercado_ativos WHERE ticker = ?", (ticker,)).fetchone()
    if m:
        nome, classe, setor = m[0] or ticker, m[1] or "acao_br", m[2] or "Geral"
    else:
        try:
            from identidade import identificar_ativo
            ident = identificar_ativo(ticker)
        except Exception:
            ident = {}
        nome, classe, setor = ident.get("companhia") or ticker, ident.get("classe") or "acao_br", ident.get("setor_nome") or "Geral"
    classe = {"fiagro": "fii", "fi_infra": "fii", "bdr": "exterior"}.get(classe, classe)
    if classe not in ("acao_br", "fii", "exterior", "cripto"):
        classe = "acao_br"
    return nome, classe, setor


def _num(v: float) -> str:
    return f"{v:,.4f}".rstrip("0").rstrip(".").replace(",", "X").replace(".", ",").replace("X", ".")


def _invalidar():
    try:
        import vivo
        vivo.invalidar()
    except Exception:
        pass


def sincronizar_posicao(ticker: str, db_path: str | None = None) -> dict:
    """Deixa a posição da carteira igual à do livro para um papel (cria, atualiza ou tira quando zera)."""
    tk = ticker.strip().upper()
    p = _posicao_livro(tk)
    with conectar(db_path) as conn:
        a = _ativo(conn, tk)
        if p["qtd"] <= EPS:
            if a:
                conn.execute("DELETE FROM ativos WHERE id = ?", (a["id"],))
            _invalidar()
            return {"quantidade": 0.0, "preco_medio": 0.0, "zerou": True}
        pm = round(p["custo"] / p["qtd"], 6)
        if a:
            conn.execute("UPDATE ativos SET quantidade = ?, preco_medio = ? WHERE id = ?", (p["qtd"], pm, a["id"]))
        else:
            nome, classe, setor = _classificar(conn, tk)
            conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                         (tk, nome, classe, setor, p["qtd"], pm, agora_iso()))
    _invalidar()
    return {"quantidade": p["qtd"], "preco_medio": pm, "zerou": False}


def situacao(ticker: str, db_path: str | None = None) -> dict:
    """O que a gaveta de lançamento precisa saber: posição na carteira, posição no livro e as linhas do papel."""
    from dividendos import listar_movimentacoes
    tk = ticker.strip().upper()
    with conectar(db_path) as conn:
        a = _ativo(conn, tk)
    livro = _posicao_livro(tk)
    qtd = float(a["quantidade"]) if a else 0.0
    return {"ok": True, "ticker": tk,
            "carteira": {"quantidade": qtd, "preco_medio": float(a["preco_medio"]) if a else 0.0, "desde": (a["criado_em"] or "")[:10] if a else ""},
            "livro": {"quantidade": livro["qtd"], "linhas": livro["linhas"]},
            # a posição cadastrada tem papéis que o livro não explica: o primeiro lançamento registra a posição inicial
            "precisa_inicial": bool(a) and qtd - livro["qtd"] > 1e-6,
            "movimentacoes": listar_movimentacoes(tk, db_path=db_path)}


def lancar(ticker: str, tipo: str, data: str, quantidade: float, preco: float, desde: str = "", db_path: str | None = None) -> dict:
    from dividendos import registrar_movimentacao
    tk = (ticker or "").strip().upper()
    tipo = (tipo or "").strip().lower()
    dia = (data or "").strip()[:10]
    hoje = date.today().isoformat()
    if tipo not in ("compra", "venda"):
        return {"ok": False, "erro": "Escolha compra ou venda."}
    if not tk:
        return {"ok": False, "erro": "Informe o código do ativo."}
    try:
        date.fromisoformat(dia)
    except ValueError:
        return {"ok": False, "erro": "Informe a data da operação."}
    if dia > hoje:
        return {"ok": False, "erro": "A data não pode ser no futuro."}
    try:
        qtd, px = float(quantidade), float(preco)
    except (TypeError, ValueError):
        return {"ok": False, "erro": "Quantidade e preço precisam ser números."}
    if qtd <= 0 or px <= 0:
        return {"ok": False, "erro": "Quantidade e preço precisam ser maiores que zero."}

    with conectar(db_path) as conn:
        a = _ativo(conn, tk)
    livro = _posicao_livro(tk)
    na_carteira = float(a["quantidade"]) if a else 0.0
    falta = na_carteira - livro["qtd"]
    inicial = None
    if a and falta > 1e-6:   # o livro não conhece o que já estava cadastrado: registra a posição inicial primeiro
        d0 = (desde or "").strip()[:10] or (a["criado_em"] or hoje)[:10]
        try:
            date.fromisoformat(d0)
        except ValueError:
            return {"ok": False, "erro": "Informe desde quando você tem a posição atual."}
        if d0 > dia:
            return {"ok": False, "erro": f"A posição que você já tinha começa em {d0[8:10]}/{d0[5:7]}/{d0[:4]}; a operação não pode ser antes disso."}
        inicial = {"data": d0, "quantidade": falta, "preco": float(a["preco_medio"])}

    if tipo == "venda":
        disponivel = _posicao_livro(tk, dia)["qtd"] + (inicial["quantidade"] if inicial else 0.0)
        if qtd - disponivel > 1e-6:
            return {"ok": False, "erro": f"Em {dia[8:10]}/{dia[5:7]}/{dia[:4]} você tinha {_num(disponivel)} de {tk}. Não dá para vender {_num(qtd)}."}

    if inicial:
        registrar_movimentacao(tk, inicial["data"], "compra", inicial["quantidade"], inicial["preco"],
                               observacao="posição inicial (já estava na carteira)", db_path=db_path)
    apurado_antes = _resultado_vendas(tk, dia)
    r = registrar_movimentacao(tk, dia, tipo, qtd, px, db_path=db_path)
    if not r.get("ok"):
        return r
    pos = sincronizar_posicao(tk, db_path=db_path)
    out = {"ok": True, "id": r["id"], "ticker": tk, "tipo": tipo, "posicao": pos, "registrou_inicial": bool(inicial)}
    if tipo == "venda":
        out["resultado"] = round(_resultado_vendas(tk, dia) - apurado_antes, 2)   # o mesmo número que o imposto apura
    return out


def registrar(ticker: str, data: str, tipo: str, quantidade, preco_unitario=0, observacao: str = "", db_path: str | None = None) -> dict:
    """Entrada única do livro pela tela: compra e venda seguem a regra da posição; desdobramento, grupamento e
    bonificação entram no livro e a carteira acompanha quando já acompanhava o livro nesse papel."""
    from dividendos import registrar_movimentacao
    tipo = (tipo or "compra").strip().lower()
    if tipo in ("compra", "venda"):
        return lancar(ticker, tipo, data, quantidade, preco_unitario, db_path=db_path)
    tk = (ticker or "").strip().upper()
    with conectar(db_path) as conn:
        a = _ativo(conn, tk)
    antes = _posicao_livro(tk)
    acompanhava = a is not None and abs(float(a["quantidade"]) - antes["qtd"]) <= 1e-6
    try:
        r = registrar_movimentacao(tk, data, tipo, float(quantidade or 0), float(preco_unitario or 0), observacao=observacao, db_path=db_path)
    except (TypeError, ValueError):
        return {"ok": False, "erro": "Quantidade e preço precisam ser números."}
    if r.get("ok") and acompanhava:
        r["posicao"] = sincronizar_posicao(tk, db_path=db_path)
    return r


def apagar(mov_id: int, db_path: str | None = None) -> dict:
    """Apaga uma linha do livro. Se a carteira acompanhava o livro nesse papel, continua acompanhando."""
    from dividendos import excluir_movimentacao
    with conectar(db_path) as conn:
        row = conn.execute("SELECT ticker FROM movimentacoes WHERE id = ?", (int(mov_id),)).fetchone()
        if not row:
            return {"ok": False, "erro": "Movimentação não encontrada."}
        tk = str(row["ticker"]).upper()
        a = _ativo(conn, tk)
    antes = _posicao_livro(tk)
    acompanhava = (a is not None and abs(float(a["quantidade"]) - antes["qtd"]) <= 1e-6) or (a is None and antes["qtd"] <= EPS)
    r = excluir_movimentacao(int(mov_id), db_path=db_path)
    if r.get("ok") and acompanhava:
        r["posicao"] = sincronizar_posicao(tk, db_path=db_path)
    _invalidar()
    return r


def movimentar_renda_fixa(ativo_id: int, tipo: str, valor: float, data: str = "", db_path: str | None = None) -> dict:
    """Renda fixa: aplicar mais ou resgatar muda o valor aplicado e fica registrado no livro."""
    from dividendos import registrar_movimentacao
    tipo = (tipo or "").strip().lower()
    if tipo not in ("aporte", "resgate"):
        return {"ok": False, "erro": "Escolha aplicar ou resgatar."}
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return {"ok": False, "erro": "Informe o valor em reais."}
    if v <= 0:
        return {"ok": False, "erro": "O valor precisa ser maior que zero."}
    dia = (data or "").strip()[:10] or date.today().isoformat()
    with conectar(db_path) as conn:
        a = conn.execute("SELECT id, ticker, quantidade, preco_medio FROM ativos WHERE id = ? AND classe = 'renda_fixa'", (int(ativo_id),)).fetchone()
        if not a:
            return {"ok": False, "erro": "Essa aplicação não existe mais."}
        q = float(a["quantidade"] or 1) or 1.0
        aplicado = q * float(a["preco_medio"] or 0)
        novo = aplicado + v if tipo == "aporte" else aplicado - v
        if novo < -0.005:
            return {"ok": False, "erro": f"O valor aplicado é R$ {_num(round(aplicado, 2))}. Não dá para resgatar mais que isso."}
        if novo <= 0.005:
            conn.execute("DELETE FROM ativos WHERE id = ?", (a["id"],))
        else:
            conn.execute("UPDATE ativos SET preco_medio = ? WHERE id = ?", (round(novo / q, 6), a["id"]))
    registrar_movimentacao(a["ticker"], dia, tipo, 1, v, db_path=db_path)
    _invalidar()
    return {"ok": True, "ticker": a["ticker"], "aplicado": round(max(novo, 0.0), 2), "zerou": novo <= 0.005}
