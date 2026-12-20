"""Lançamentos da carteira: a posição só muda por compra ou venda registrada.

Regra de negócio: quantidade e preço médio não são campos editáveis. Cada compra entra no livro
(`movimentacoes`) e recalcula o preço médio; cada venda sai pelo preço médio e deixa o resultado
apurado. O histórico fica inteiro, e é dele que proventos e imposto fazem a conta.

Quem já tinha a posição cadastrada sem histórico ganha, no primeiro lançamento, uma linha de
"posição inicial" com a quantidade e o preço médio que estavam na tela, para o livro começar certo.
"""
from __future__ import annotations

from datetime import date, timedelta

from db import conectar, agora_iso

EPS = 1e-9
OBS_INICIAL = "posição inicial (já estava na carteira)"


def _posicao_livro(ticker: str, ate: str | None = None) -> dict:
    """Quantidade e custo do papel pelo livro (mesma conta do imposto), até o dia pedido."""
    import imposto
    todos = imposto._movimentos_completos()
    movs = [m for m in todos if str(m["ticker"]).upper() == ticker]
    if not movs:
        return {"qtd": 0.0, "custo": 0.0, "linhas": 0}
    import livro
    base = todos if livro.tem_incorporacao(movs) else movs   # incorporação traz o custo de outro papel: conta com o livro todo
    p = imposto.posicao_em(imposto.processar(base)["posicoes"], ate or date.today().isoformat()).get(ticker) or {}
    return {"qtd": float(p.get("qtd") or 0.0), "custo": float(p.get("custo") or 0.0), "linhas": len(movs)}


def _posicao_com(movs: list[dict], ticker: str) -> dict:
    """Posição de hoje de um papel a partir de uma lista de linhas (com os eventos de quantidade da memória da bolsa)."""
    import imposto
    if not movs:
        return {"qtd": 0.0, "custo": 0.0, "leiloes": 0}
    try:
        import livro_eventos
        completo = livro_eventos.completar(movs)
    except Exception:
        completo = movs
    p = imposto.posicao_em(imposto.processar(completo)["posicoes"], date.today().isoformat()).get(ticker) or {}
    return {"qtd": float(p.get("qtd") or 0.0), "custo": float(p.get("custo") or 0.0),
            "leiloes": sum(1 for m in completo if m.get("leilao_fracoes"))}


def posicao_inicial_para(ticker: str, desde: str, falta: float, preco_medio: float) -> dict:
    """As linhas de posição inicial que, depois dos desdobramentos, grupamentos e bonificações entre `desde` e hoje,
    deixam o livro com exatamente `falta` papéis a mais do que ele já explica, pelo mesmo custo total.

    Quem diz "tenho 200 desde 2019" e passou por um desdobramento de 1 para 2 tinha 100 naquela data: a linha entra
    com 100. Quando a conta não fecha em número inteiro (bonificação de 10% nunca dá 100 redondo), a maior parte
    entra na data informada e o que sobra entra no dia seguinte ao último evento, como compra feita depois."""
    import imposto
    tk = ticker.upper()
    hoje = date.today().isoformat()
    base_movs = [m for m in imposto._movimentos() if str(m["ticker"]).upper() == tk]
    base = _posicao_com(base_movs, tk)
    alvo = base["qtd"] + falta
    custo_alvo = preco_medio * falta

    def linha(dia: str, x: float, px: float, n: int) -> dict:
        return {"id": -1000 - n, "ticker": tk, "data": dia, "tipo": "compra", "quantidade": x, "preco_unitario": px, "valor_total": x * px}

    def depois(linhas: list[dict]) -> dict:
        return _posicao_com(base_movs + linhas, tk)

    fator = (depois([linha(desde, 1_000_000.0, 1.0, 0)])["qtd"] - base["qtd"]) / 1_000_000.0
    if fator <= 0:
        return {"ok": False, "erro": f"Não consegui refazer a posição de {tk} a partir de {desde[8:10]}/{desde[5:7]}/{desde[:4]}."}
    x0 = falta / fator
    partes = None
    for x in dict.fromkeys((round(x0, 6), float(round(x0)), float(int(x0)), float(int(x0) + 1))):
        if x > 0 and abs(depois([linha(desde, x, 1.0, 0)])["qtd"] - alvo) <= 1e-6:
            partes = [(desde, x)]
            break
    if partes is None:   # não fecha em número inteiro: o que sobra entra no dia do último evento de quantidade
        try:
            import livro_eventos
            eventos = [e["data"] for e in livro_eventos.eventos_da_bolsa([tk]) if desde < e["data"] <= hoje]
        except Exception:
            eventos = []
        ultimo = max(eventos) if eventos else None
        if ultimo:   # no dia seguinte ao evento: no mesmo dia a compra casaria com o leilão da fração e viraria day trade
            dia_seg = date.fromisoformat(ultimo) + timedelta(days=1)
            while dia_seg.weekday() >= 5:   # não cai em sábado nem domingo
                dia_seg += timedelta(days=1)
            ultimo = min(dia_seg.isoformat(), hoje)
        x = float(int(x0))
        while ultimo and x >= 1:
            sobra = alvo - depois([linha(desde, x, 1.0, 0)])["qtd"]
            if sobra >= -1e-6:
                cand = [(desde, x)] + ([(ultimo, round(sobra, 6))] if sobra > 1e-6 else [])
                if abs(depois([linha(d, q, 1.0, i) for i, (d, q) in enumerate(cand)])["qtd"] - alvo) <= 1e-6:
                    partes = cand
                    break
            x -= 1
    if partes is None:
        return {"ok": False, "erro": f"{tk} teve grupamento, desdobramento ou bonificação depois de {desde[8:10]}/{desde[5:7]}/{desde[:4]} e a conta não fecha "
                                     f"em {_num(falta)} hoje. Lance as compras uma a uma, com a quantidade de cada época."}
    # preço: o custo de hoje (preço médio x quantidade) repartido pelas linhas; a escala acerta o que o leilão de frações tira
    total_q = sum(q for _, q in partes)
    px = custo_alvo / total_q if total_q else 0.0
    custo = depois([linha(d, q, px, i) for i, (d, q) in enumerate(partes)])["custo"] - base["custo"]
    if custo > 0 and custo_alvo > 0:
        px *= custo_alvo / custo
    return {"ok": True, "data": desde, "linhas": [{"data": d, "quantidade": q, "preco": round(px, 6)} for d, q in partes],
            "quantidade": partes[0][1], "ajustada": len(partes) > 1 or abs(partes[0][1] - falta) > 1e-6, "quantidade_hoje": falta}


def preco_no_dia(ticker: str, dia: str) -> dict:
    """Quanto o papel custava no dia informado, já na medida das ações de hoje: o fechamento daquele pregão dividido
    pelos desdobramentos, grupamentos e bonificações que vieram depois. Serve para preencher o preço pago no cadastro."""
    tk = (ticker or "").strip().upper()
    d0 = (dia or "").strip()[:10]
    try:
        date.fromisoformat(d0)
    except ValueError:
        return {"ok": False, "erro": "Data inválida."}
    try:
        import bolsa_ajuste as ba
        serie = ba.serie(tk)
        alvo = int(d0.replace("-", ""))
        achado = None
        for d, n in zip(serie["datas"], serie["nominal"]):
            if int(d) > alvo:
                break
            if n:
                achado = (int(d), float(n))
        if not achado or alvo - achado[0] > 10000:   # nada até um ano antes: o papel ainda não era negociado
            return {"ok": True, "ticker": tk, "preco": None}
        fator = 1.0
        import livro_eventos
        for e in livro_eventos.eventos_da_bolsa([tk]):
            if d0 < e["data"] <= date.today().isoformat():
                fator *= e["fator"]
        dp = str(achado[0])
        return {"ok": True, "ticker": tk, "preco": round(achado[1] / fator, 2) if fator > 0 else round(achado[1], 2),
                "fechamento": round(achado[1], 2), "pregao": f"{dp[:4]}-{dp[4:6]}-{dp[6:8]}", "ajustado": abs(fator - 1.0) > 1e-9}
    except Exception:
        return {"ok": True, "ticker": tk, "preco": None}


def informar_datas(datas: dict, db_path: str | None = None) -> dict:
    """Recebe {papel: data} e grava a posição inicial de cada um. Devolve o que entrou, o que falhou e os avisos."""
    feitos, erros, avisos = [], [], []
    for tk, d in (datas or {}).items():
        if not str(d or "").strip():
            continue
        r = registrar_inicial(str(tk), str(d), db_path=db_path)
        if r.get("ok"):
            feitos.append(r["ticker"])
            if r.get("aviso"):
                avisos.append(r["aviso"])
        else:
            erros.append(f"{r.get('ticker') or tk}: {r.get('erro')}")
    return {"ok": bool(feitos) or not erros, "feitos": feitos, "erros": erros, "avisos": avisos, "faltam": sem_data(db_path)}


def sem_data(db_path: str | None = None) -> list[dict]:
    """Papéis da carteira que o livro não explica: foram digitados sem dizer desde quando a pessoa os tem.
    Sem essa data, proventos e imposto não sabem o que ela tinha em cada data-com. Exemplos e renda fixa ficam de fora."""
    import imposto
    with conectar(db_path) as conn:
        ativos = conn.execute("SELECT ticker, nome, quantidade, preco_medio, criado_em FROM ativos "
                              "WHERE classe != 'renda_fixa' AND COALESCE(exemplo, 0) = 0 ORDER BY ticker, id").fetchall()
    if not ativos:
        return []
    movs = imposto._movimentos_completos()
    livro = imposto.posicao_em(imposto.processar(movs)["posicoes"], date.today().isoformat()) if movs else {}
    out, vistos = [], set()
    for a in ativos:
        tk = str(a["ticker"]).upper()
        if tk in vistos:
            continue
        vistos.add(tk)
        qtd = float(a["quantidade"] or 0.0)
        falta = qtd - float((livro.get(tk) or {}).get("qtd") or 0.0)
        if falta > 1e-6:
            out.append({"ticker": tk, "nome": a["nome"] or tk, "quantidade": round(falta, 6), "na_carteira": qtd,
                        "preco_medio": float(a["preco_medio"] or 0.0), "cadastrado_em": (a["criado_em"] or "")[:10]})
    return out


def registrar_inicial(ticker: str, desde: str, db_path: str | None = None) -> dict:
    """Grava no livro, com a data que a pessoa informou, a posição que já está na carteira e o livro não explica."""
    from dividendos import registrar_movimentacao
    tk = (ticker or "").strip().upper()
    d0 = (desde or "").strip()[:10]
    try:
        date.fromisoformat(d0)
    except ValueError:
        return {"ok": False, "ticker": tk, "erro": "Informe a data em que você comprou."}
    if d0 > date.today().isoformat():
        return {"ok": False, "ticker": tk, "erro": "A data não pode ser no futuro."}
    with conectar(db_path) as conn:
        a = _ativo(conn, tk)
    if not a:
        return {"ok": False, "ticker": tk, "erro": f"{tk} não está na carteira."}
    livro = _posicao_livro(tk)
    falta = float(a["quantidade"] or 0.0) - livro["qtd"]
    if falta <= 1e-6:
        return {"ok": True, "ticker": tk, "ja_estava": True}
    # o que falta leva o custo que falta: com parte das compras já no livro (extrato de um período só), o preço médio
    # da carteira continua o que a pessoa digitou
    pm = float(a["preco_medio"] or 0.0)
    resto = float(a["quantidade"] or 0.0) * pm - livro["custo"]
    if livro["qtd"] > 1e-9 and resto > 0:
        pm = resto / falta
    ini = posicao_inicial_para(tk, d0, falta, pm)
    if not ini.get("ok"):
        return {**ini, "ticker": tk}
    r = {}
    for i, ln in enumerate(ini["linhas"]):
        r = registrar_movimentacao(tk, ln["data"], "compra", ln["quantidade"], ln["preco"], observacao=_obs_inicial(ini, i), db_path=db_path)
        if not r.get("ok"):
            return {**r, "ticker": tk}
    _invalidar()
    out = {"ok": True, "ticker": tk, "id": r.get("id"), "desde": d0, "quantidade": ini["quantidade"]}
    if ini["ajustada"]:
        out["aviso"] = _aviso_ajuste(tk, d0, falta, ini)
    return out


def ja_na_carteira(ticker: str, db_path: str | None = None):
    """A posição que a pessoa já tem deste papel (carteira de exemplo e renda fixa não contam), ou None."""
    with conectar(db_path) as conn:
        return conn.execute("SELECT id, ticker, quantidade, preco_medio FROM ativos WHERE UPPER(ticker) = ? AND classe != 'renda_fixa' "
                            "AND COALESCE(exemplo, 0) = 0 ORDER BY id LIMIT 1", ((ticker or "").strip().upper(),)).fetchone()


def somar_na_posicao(ticker: str, quantidade: float, preco: float, desde: str = "", db_path: str | None = None) -> dict:
    """Quem adiciona um papel que já está na carteira não ganha uma segunda linha: a quantidade soma na posição e o
    preço médio é refeito. Com a data, o lote novo entra no histórico a partir dela (é assim que se registra quem
    comprou em mais de uma data); sem a data, o lote fica na carteira e o card "Faltam as datas" pede a data dele."""
    from dividendos import registrar_movimentacao
    tk = (ticker or "").strip().upper()
    a = ja_na_carteira(tk, db_path)
    if not a:
        return {"ok": False, "ticker": tk, "erro": f"{tk} não está na carteira."}
    try:
        n, px = float(quantidade), float(preco or 0)
    except (TypeError, ValueError):
        return {"ok": False, "ticker": tk, "erro": "Quantidade e preço precisam ser números."}
    if n <= 0 or px < 0:
        return {"ok": False, "ticker": tk, "erro": "A quantidade precisa ser maior que zero."}
    q0, pm0 = float(a["quantidade"] or 0.0), float(a["preco_medio"] or 0.0)
    sem_data_antes = q0 - _posicao_livro(tk)["qtd"]   # o que já estava na carteira e ainda não tem data
    d0 = (desde or "").strip()[:10]
    aviso = ""
    if d0:
        try:
            date.fromisoformat(d0)
        except ValueError:
            return {"ok": False, "ticker": tk, "erro": "Informe a data em que você comprou."}
        if d0 > date.today().isoformat():
            return {"ok": False, "ticker": tk, "erro": "A data não pode ser no futuro."}
        ini = posicao_inicial_para(tk, d0, n, px)
        if not ini.get("ok"):
            return {**ini, "ticker": tk}
        for i, ln in enumerate(ini["linhas"]):
            r = registrar_movimentacao(tk, ln["data"], "compra", ln["quantidade"], ln["preco"], observacao=_obs_inicial(ini, i), db_path=db_path)
            if not r.get("ok"):
                return {**r, "ticker": tk}
        if ini["ajustada"]:
            aviso = _aviso_ajuste(tk, d0, n, ini)
    q1 = q0 + n
    pm1 = round((q0 * pm0 + n * px) / q1, 6) if q1 else 0.0
    with conectar(db_path) as conn:
        conn.execute("UPDATE ativos SET quantidade = ?, preco_medio = ? WHERE id = ?", (q1, pm1, a["id"]))
    _invalidar()
    falta = (sem_data_antes if sem_data_antes > 1e-6 else 0.0) + (0.0 if d0 else n)
    return {"ok": True, "ticker": tk, "somou": True, "antes": q0, "quantidade": q1, "preco_medio": pm1, "aviso": aviso,
            "sem_data": round(falta, 6)}


def _obs_inicial(ini: dict, i: int) -> str:
    """O que fica escrito na linha do histórico. Quando a quantidade foi refeita para a época, a linha diz por quê:
    o aviso da tela some em segundos, e quem abrir o histórico meses depois precisa entender o número que está lá."""
    if not ini.get("ajustada"):
        return OBS_INICIAL
    if i == 0:
        return (f"{OBS_INICIAL}: eram {_num(ini['quantidade'])} nesta data, antes de desdobramento, grupamento ou bonificação; "
                f"hoje são {_num(ini['quantidade_hoje'])}")
    return f"{OBS_INICIAL}: o que sobrou da conta da bonificação, lançado como compra no dia seguinte a ela"


def _aviso_ajuste(tk: str, d0: str, falta: float, ini: dict) -> str:
    br = lambda d: f"{d[8:10]}/{d[5:7]}/{d[:4]}"
    txt = (f"{tk}: entre {br(d0)} e hoje o papel teve desdobramento, grupamento ou bonificação. "
           f"Suas {_num(falta)} de hoje eram {_num(ini['quantidade'])} naquela data, e é assim que entraram no histórico.")
    if len(ini["linhas"]) > 1:
        s2 = ini["linhas"][1]
        txt += f" As {_num(s2['quantidade'])} que a conta não explica entraram como compra em {br(s2['data'])}."
    return txt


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
    from classes_carteira import classe_da_carteira
    classe = classe_da_carteira(classe)
    if classe == "renda_fixa":   # renda fixa tem cadastro próprio (indexador e taxa); compra na bolsa nunca cai nela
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
    from dividendos import corretoras_usadas, listar_movimentacoes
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
            "movimentacoes": listar_movimentacoes(tk, db_path=db_path),
            "corretoras": corretoras_usadas(db_path=db_path)}


def lancar(ticker: str, tipo: str, data: str, quantidade: float, preco: float, desde: str = "", db_path: str | None = None,
           corretora: str = "", custos=0) -> dict:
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
        inicial = posicao_inicial_para(tk, d0, falta, float(a["preco_medio"]))
        if not inicial.get("ok"):
            return inicial

    if tipo == "venda":
        disponivel = _posicao_livro(tk, dia)["qtd"] + (inicial["quantidade_hoje"] if inicial else 0.0)
        if qtd - disponivel > 1e-6:
            return {"ok": False, "erro": f"Em {dia[8:10]}/{dia[5:7]}/{dia[:4]} você tinha {_num(disponivel)} de {tk}. Não dá para vender {_num(qtd)}."}

    if inicial:
        for i, ln in enumerate(inicial["linhas"]):
            registrar_movimentacao(tk, ln["data"], "compra", ln["quantidade"], ln["preco"], observacao=_obs_inicial(inicial, i), db_path=db_path)
    apurado_antes = _resultado_vendas(tk, dia)
    try:
        from dividendos import _numero
        taxa = _numero(custos) if custos not in (None, "") else 0.0
    except ValueError:
        return {"ok": False, "erro": "Os custos da nota precisam ser um valor em reais, como 4,90."}
    if taxa < 0:
        return {"ok": False, "erro": "Os custos da nota não podem ser negativos."}
    r = registrar_movimentacao(tk, dia, tipo, qtd, px, db_path=db_path, instituicao=corretora, custos=taxa)
    if not r.get("ok"):
        return r
    pos = sincronizar_posicao(tk, db_path=db_path)
    out = {"ok": True, "id": r["id"], "ticker": tk, "tipo": tipo, "posicao": pos, "registrou_inicial": bool(inicial)}
    if tipo == "venda":
        out["resultado"] = round(_resultado_vendas(tk, dia) - apurado_antes, 2)   # o mesmo número que o imposto apura
    return out


def registrar(ticker: str, data: str, tipo: str, quantidade, preco_unitario=0, observacao: str = "", db_path: str | None = None,
              corretora: str = "", custos=0) -> dict:
    """Entrada única do livro pela tela: compra e venda seguem a regra da posição; desdobramento, grupamento e
    bonificação entram no livro e a carteira acompanha quando já acompanhava o livro nesse papel."""
    from dividendos import registrar_movimentacao
    tipo = (tipo or "compra").strip().lower()
    if tipo in ("compra", "venda"):
        return lancar(ticker, tipo, data, quantidade, preco_unitario, db_path=db_path, corretora=corretora, custos=custos)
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
