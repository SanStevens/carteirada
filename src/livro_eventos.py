"""Completa o livro de movimentações com os eventos que mudam a quantidade.

O extrato de Negociação da B3 traz só compras e vendas. Grupamento, desdobramento e
bonificação ficam no extrato de Movimentação, que nem todo mundo baixa. Sem eles a
quantidade do livro fica errada: 32 ações compradas antes de um grupamento de 100:1
viram 0,32 ação, e não 32. Esse erro passa para o imposto, para Bens e Direitos e
para a rentabilidade.

Aqui os eventos vêm da memória da bolsa (tabela evento do bolsa.db) e entram como
movimentos marcados `sintetico`, a menos que o próprio livro já tenha o evento
(quem importou o extrato de Movimentação). A fração que sobra de um grupamento ou de
uma bonificação a B3 vende em leilão e deposita o dinheiro: entra como venda da
fração pelo fechamento da data ex (o preço do leilão sai semanas depois e é parecido).
Eventos só "inferidos" pela série de preço ficam de fora: não entram em imposto sem fonte.
"""
from __future__ import annotations

import math
from datetime import date

TIPOS = ("grupamento", "desdobramento", "bonificacao")
JANELA_DIAS = 10   # evento do livro até 10 dias da data ex conta como o mesmo
ORDEM = {"grupamento": 0, "desdobramento": 0, "bonificacao": 0, "compra": 1, "venda": 1}


def _iso(d) -> str:
    s = str(d)
    return s if "-" in s else f"{s[:4]}-{s[4:6]}-{s[6:8]}"


def _dias(a: str, b: str) -> int:
    return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)


def eventos_da_bolsa(tickers: list[str], conn=None) -> list[dict]:
    """Eventos de quantidade dos papéis, um por data (as fontes repetem o mesmo evento)."""
    if not tickers:
        return []
    import bolsa_historica as bh
    fechar = conn is None
    conn = conn or bh.conectar()
    try:
        marcas = ",".join("?" * len(tickers))
        linhas = conn.execute(
            f"SELECT ticker, tipo, data_ex, data_com, fator, proporcao, fonte FROM evento "
            f"WHERE ticker IN ({marcas}) AND tipo IN ('grupamento','desdobramento','bonificacao') "
            f"AND COALESCE(fonte,'') != 'inferido' AND fator > 0 ORDER BY ticker, data_ex", tickers).fetchall()
    finally:
        if fechar:
            conn.close()
    saida: list[dict] = []
    for tk, tipo, dex, dcom, fator, prop, fonte in linhas:
        d = dex or dcom
        if not d:
            continue
        d = _iso(d)
        if any(e["ticker"] == tk and e["tipo"] == tipo and _dias(e["data"], d) <= 5 for e in saida):
            continue
        saida.append({"ticker": tk, "tipo": tipo, "data": d, "fator": float(fator), "proporcao": prop or "", "fonte": fonte or ""})
    return saida


def _preco_no_dia(tk: str, dia: str) -> float | None:
    try:
        import bolsa_ajuste as ba
        r = ba.serie(tk)
        alvo = int(dia.replace("-", ""))
        melhor = None
        for d, n in zip(r["datas"], r["nominal"]):
            if int(d) <= alvo and n:
                melhor = n
            elif int(d) > alvo:
                if melhor is None and n:
                    melhor = n
                break
        return float(melhor) if melhor else None
    except Exception:
        return None


def amortizacoes_da_bolsa(tickers: list[str], conn=None) -> list[dict]:
    """Amortizações de FII/Fiagro (capital devolvido por cota), uma por data ex."""
    if not tickers:
        return []
    import bolsa_historica as bh
    fechar = conn is None
    conn = conn or bh.conectar()
    try:
        marcas = ",".join("?" * len(tickers))
        linhas = conn.execute(
            f"SELECT ticker, data_ex, valor, fonte FROM evento WHERE ticker IN ({marcas}) AND tipo = 'amortizacao' "
            f"AND valor > 0 AND COALESCE(fonte, '') != 'inferido' ORDER BY ticker, data_ex, fonte", tickers).fetchall()
    finally:
        if fechar:
            conn.close()
    saida, vistos = [], set()
    for tk, dex, valor, fonte in linhas:
        if not dex or (tk, dex) in vistos:
            continue
        vistos.add((tk, dex))
        saida.append({"ticker": tk, "data": _iso(dex), "valor": float(valor), "fonte": fonte or ""})
    return saida


def _custos_de_bonificacao() -> dict[str, list[tuple[str, float]]]:
    """Custo por ação das bonificações, como a pessoa informou (vem no aviso aos acionistas da empresa)."""
    try:
        from db import conectar
        with conectar() as c:
            out: dict[str, list[tuple[str, float]]] = {}
            for tk, d, v in c.execute("SELECT ticker, data, custo_por_acao FROM custo_bonificacao"):
                out.setdefault(str(tk).upper(), []).append((d, float(v)))
            return out
    except Exception:
        return {}


def completar(movs: list[dict], eventos: list[dict] | None = None, preco=None, hoje: date | None = None,
              amortizacoes: list[dict] | None = None, custos_bonificacao: dict | None = None) -> list[dict]:
    """Livro + o que muda quantidade ou custo e o extrato de Negociação não traz: grupamento, desdobramento,
    bonificação (com o custo que a empresa atribui, quando informado), venda da fração em leilão e amortização de
    fundo (devolve capital: diminui o custo). Não mexe nos movimentos de origem."""
    if not movs:
        return movs
    hoje = hoje or date.today()
    saida = list(_completar_quantidade(movs, eventos=eventos, preco=preco, hoje=hoje))   # cópia: a lista de quem chamou não muda
    primeiro: dict[str, str] = {}
    for m in movs:
        if m["tipo"] in ("compra", "bonificacao"):
            tk = m["ticker"].upper()
            primeiro[tk] = min(primeiro.get(tk, "9999"), m["data"][:10])
    if amortizacoes is None:
        try:
            amortizacoes = amortizacoes_da_bolsa(sorted(primeiro))
        except Exception:
            amortizacoes = []
    ja_no_livro = {(m["ticker"].upper(), m["data"][:10]) for m in movs if m["tipo"] == "amortizacao"}
    seq = -100000
    for a in amortizacoes:
        tk = a["ticker"].upper()
        if tk in primeiro and primeiro[tk] < a["data"] <= hoje.isoformat() and (tk, a["data"]) not in ja_no_livro:
            seq -= 1
            saida.append({"id": seq, "ticker": tk, "data": a["data"], "tipo": "amortizacao", "quantidade": 0.0,
                          "preco_unitario": a["valor"], "valor_total": 0.0, "sintetico": True,
                          "nota": f"{tk}: amortização de R$ {_n(round(a['valor'], 4))} por cota em {_br(a['data'])}: capital devolvido, "
                                  "abatido do custo das cotas (memória da bolsa)."})
    custos = _custos_de_bonificacao() if custos_bonificacao is None else custos_bonificacao
    if custos:
        com_custo = []
        for m in saida:
            if m["tipo"] == "bonificacao" and not float(m.get("valor_total") or 0) and not float(m.get("preco_unitario") or 0):
                achado = next((v for d, v in custos.get(m["ticker"].upper(), []) if _dias(d, m["data"]) <= JANELA_DIAS), None)
                if achado:
                    m = {**m, "preco_unitario": achado, "valor_total": round(float(m["quantidade"] or 0) * achado, 4), "custo_informado": True}
            com_custo.append(m)
        saida = com_custo
    return saida


def _completar_quantidade(movs: list[dict], eventos: list[dict] | None = None, preco=None, hoje: date | None = None) -> list[dict]:
    if not movs:
        return movs
    hoje = hoje or date.today()
    preco = preco or _preco_no_dia
    primeiro: dict[str, str] = {}
    for m in movs:
        tk = m["ticker"].upper()
        if m["tipo"] in ("compra", "bonificacao"):
            primeiro[tk] = min(primeiro.get(tk, "9999"), m["data"][:10])
    if eventos is None:
        eventos = eventos_da_bolsa(sorted(primeiro))
    ja_no_livro = [(m["ticker"].upper(), m["tipo"], m["data"][:10]) for m in movs if m["tipo"] in TIPOS]
    faltam = [e for e in eventos
              if e["ticker"] in primeiro and primeiro[e["ticker"]] < e["data"] <= hoje.isoformat()
              and not any(t == e["ticker"] and tp == e["tipo"] and _dias(d, e["data"]) <= JANELA_DIAS for t, tp, d in ja_no_livro)]
    if not faltam:
        return movs

    # percorre só a quantidade, em ordem, para saber o efeito de cada evento
    linha = [("m", m) for m in movs] + [("e", e) for e in faltam]
    linha.sort(key=lambda x: (x[1]["data"][:10], 0 if x[0] == "e" else ORDEM.get(x[1]["tipo"], 1), x[1].get("id") or 0))
    qtd: dict[str, float] = {}
    novos: list[dict] = []
    seq = 0
    for k, m in linha:
        tk = m["ticker"].upper()
        q = qtd.get(tk, 0.0)
        if k == "m":
            x = float(m.get("quantidade") or 0)
            if m["tipo"] in ("compra", "bonificacao"):
                q += x
            elif m["tipo"] == "venda":
                q -= x
            elif m["tipo"] == "desdobramento" and x > 0:
                q *= x
            elif m["tipo"] == "grupamento" and x > 0:
                q /= x
            qtd[tk] = q
            continue
        if q <= 1e-9:
            continue
        seq += 1
        base = {"id": -seq, "ticker": tk, "data": m["data"], "preco_unitario": 0.0, "valor_total": 0.0, "sintetico": True}
        prop = f" ({m['proporcao']})" if m["proporcao"] else ""
        if m["tipo"] == "grupamento":
            divisor = 1.0 / m["fator"]
            novo_q = q / divisor
            novos.append({**base, "tipo": "grupamento", "quantidade": divisor,
                          "nota": f"{tk}: grupamento de {divisor:g} para 1{prop} em {_br(m['data'])}, aplicado pela memória da bolsa "
                                  f"(o extrato de Negociação não traz): {_n(q)} ações viraram {_n(novo_q)}."})
        elif m["tipo"] == "desdobramento":
            novo_q = q * m["fator"]
            novos.append({**base, "tipo": "desdobramento", "quantidade": m["fator"],
                          "nota": f"{tk}: desdobramento de 1 para {m['fator']:g}{prop} em {_br(m['data'])}, aplicado pela memória da bolsa: "
                                  f"{_n(q)} ações viraram {_n(novo_q)}."})
        else:
            ganho = q * (m["fator"] - 1)
            inteiro = math.floor(ganho + 1e-9)
            novo_q = q + ganho
            sobra_bonus = novo_q - math.floor(novo_q + 1e-9)
            p_bonus = preco(tk, m["data"]) if sobra_bonus > 1e-6 else None
            # com leilão da fração, a bonificação entra inteira com a fração (10,5) e o leilão tira a fração (0,5): sobram
            # as ações inteiras. Sem preço para o leilão, entram só as inteiras e a posição não fica quebrada.
            entra = round(ganho, 6) if p_bonus else float(inteiro)
            if not p_bonus:
                novo_q = q + inteiro
            if entra > 0:
                novos.append({**base, "tipo": "bonificacao", "quantidade": entra,
                              "nota": f"{tk}: bonificação{prop} em {_br(m['data'])}, aplicada pela memória da bolsa: +{inteiro} ações, "
                                      "com custo zero até você informar o custo atribuído pela empresa."})
        # fração: a B3 vende em leilão e deposita o valor
        frac = novo_q - math.floor(novo_q + 1e-9)
        if frac > 1e-6:
            p = preco(tk, m["data"])
            if p:
                seq += 1
                novos.append({**base, "id": -seq, "tipo": "venda", "quantidade": round(frac, 6), "preco_unitario": p,
                              "valor_total": round(frac * p, 2), "leilao_fracoes": True,
                              "nota": f"{tk}: a fração de {_n(frac)} ação que sobrou foi vendida pela B3 em leilão; entrou pelo fechamento "
                                      f"de {_br(m['data'])} (R$ {_n(round(p, 2))}), estimado. O valor certo está no extrato de Movimentação."})
                novo_q -= frac
        qtd[tk] = novo_q
    return movs + novos


def _n(x: float) -> str:
    return f"{x:.4g}".replace(".", ",")


def _br(d: str) -> str:
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}"


def notas(movs: list[dict]) -> list[str]:
    return [m["nota"] for m in movs if m.get("sintetico") and m.get("nota")]
