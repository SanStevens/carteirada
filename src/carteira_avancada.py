"""Carteira avançada: posições por classe com a nota dos Lobos, % ideal e "comprar?", rentabilidade mês a mês × CDI,
patrimônio aplicado × ganho e aportes.

Regras de honestidade:
- A nota dos Lobos é "lentes que aprovam ÷ lentes que deu para calcular", com o critério de cada lente à mostra.
  Nunca um número de 0 a 10 sem explicação.
- Rentabilidade mensal vem do registro diário por papel, encadeada dia a dia (compra e venda não viram ganho).
  Antes do primeiro registro não inventamos nada: a tela diz desde quando há dado.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from datetime import date

from db import conectar, agora_iso

_LENTES: dict = {}
_LOCK = threading.Lock()

from classes_carteira import ORDEM as ORDEM_CLASSES, ROTULO as ROTULO_CLASSES   # a mesma lista do importador e do cadastro

ROTULO_EXPOSICAO_ETF = {"acao_br": "ETF de bolsa Brasil", "exterior": "ETF de exterior (dólar)", "renda_fixa": "ETF de renda fixa",
                        "cripto": "ETF de cripto"}


def _garantir_tabela() -> None:
    with conectar() as c:
        c.execute("CREATE TABLE IF NOT EXISTS alocacao_ideal (ticker TEXT PRIMARY KEY, pct REAL NOT NULL, atualizado_em TEXT NOT NULL)")


def definir_ideal(ticker: str, pct: float | None) -> dict:
    _garantir_tabela()
    tk = ticker.strip().upper()
    with conectar() as c:
        if pct is None or pct <= 0:
            c.execute("DELETE FROM alocacao_ideal WHERE ticker = ?", (tk,))
        else:
            c.execute("INSERT INTO alocacao_ideal (ticker, pct, atualizado_em) VALUES (?, ?, ?) "
                      "ON CONFLICT(ticker) DO UPDATE SET pct = excluded.pct, atualizado_em = excluded.atualizado_em",
                      (tk, float(min(pct, 100.0)), agora_iso()))
        total = c.execute("SELECT COALESCE(SUM(pct), 0) FROM alocacao_ideal").fetchone()[0]
    return {"ok": True, "ticker": tk, "pct": pct, "soma_ideal_pct": round(total, 2)}


PREFIXO_CLASSE = "CLASSE:"


def definir_ideal_classes(classes: dict) -> dict:
    """Carteira ideal por classe (ações, FIIs, ETFs, exterior, cripto, renda fixa), em % do patrimônio.

    O ideal de cada ativo sai sozinho: a fatia da classe dividida por igual entre os ativos dela.
    Classe com 0 ou vazio sai da carteira ideal. Os percentuais por papel gravados antes ficam guardados,
    mas deixam de valer enquanto a classe tiver uma fatia definida.
    """
    _garantir_tabela()
    limpo = {}
    for cl in ORDEM_CLASSES:
        v = (classes or {}).get(cl)
        try:
            v = float(str(v).replace(",", ".")) if v not in (None, "") else 0.0
        except (TypeError, ValueError):
            return {"ok": False, "erro": f"Valor inválido em {ROTULO_CLASSES[cl]}."}
        if v < 0 or v > 100:
            return {"ok": False, "erro": f"{ROTULO_CLASSES[cl]} precisa ficar entre 0 e 100%."}
        limpo[cl] = round(v, 2)
    soma = round(sum(limpo.values()), 2)
    if soma > 100.01:
        return {"ok": False, "erro": f"A soma deu {soma:g}%. Ela precisa fechar em 100%."}
    with conectar() as c:
        for cl, v in limpo.items():
            if v <= 0:
                c.execute("DELETE FROM alocacao_ideal WHERE ticker = ?", (PREFIXO_CLASSE + cl,))
            else:
                c.execute("INSERT INTO alocacao_ideal (ticker, pct, atualizado_em) VALUES (?, ?, ?) "
                          "ON CONFLICT(ticker) DO UPDATE SET pct = excluded.pct, atualizado_em = excluded.atualizado_em",
                          (PREFIXO_CLASSE + cl, v, agora_iso()))
        c.execute("DELETE FROM config WHERE chave = 'aviso_meta_exterior'")   # a pessoa revisou a carteira ideal
    return {"ok": True, "classes": limpo, "soma_ideal_pct": soma}


def _ideais() -> dict[str, float]:
    _garantir_tabela()
    with conectar() as c:
        return {r["ticker"]: r["pct"] for r in c.execute("SELECT ticker, pct FROM alocacao_ideal")}


# ---------------------------------------------------------------- nota dos Lobos

def _criterios(m: dict, selic: float) -> list[dict]:
    """Uma linha por lente calculada: aprovou ou não, e por quê (o critério fica escrito)."""
    out = []

    def add(nome, ok, regra, valor):
        out.append({"lente": nome, "aprova": bool(ok), "regra": regra, "valor": valor})

    g = m.get("graham") or {}
    if g.get("status") == "CALCULADO" and g.get("margem_seguranca_pct") is not None:
        add("Graham", g["margem_seguranca_pct"] > 0, "preço abaixo do valor intrínseco", f"margem {g['margem_seguranca_pct']:.1f}%")
    b = m.get("buffett") or {}
    if b.get("status") == "CALCULADO" and b.get("roic_pct") is not None:
        add("Buffett", b["roic_pct"] >= 15, "retorno sobre o capital (ROIC) de 15% ou mais", f"ROIC {b['roic_pct']:.1f}%")
    p = m.get("piotroski") or {}
    if p.get("pontos") is not None and (p.get("avaliados") or 0) >= 5:
        ok = p["pontos"] / p["avaliados"] >= 7 / 9
        add("Piotroski", ok, "7 de 9 sinais de saúde contábil (ou proporção igual)", f"{p['pontos']}/{p['avaliados']}")
    a = m.get("altman") or {}
    if a.get("status") == "CALCULADO" and a.get("z_score") is not None:
        add("Altman", a["z_score"] >= 2.99, "Z-Score na zona segura (2,99 ou mais)", f"Z {a['z_score']:.2f}")
    gr = m.get("greenblatt") or {}
    if gr.get("status") == "CALCULADO" and gr.get("earnings_yield_pct") is not None:
        add("Greenblatt", gr["earnings_yield_pct"] >= selic, f"lucro operacional sobre o valor da firma acima da Selic ({selic:.2f}%)",
            f"EY {gr['earnings_yield_pct']:.1f}%")
    ly = m.get("lynch") or {}
    if ly.get("status") == "CALCULADO" and ly.get("peg") is not None:
        add("Lynch", 0 < ly["peg"] < 1, "PEG abaixo de 1 (preço barato para o crescimento)", f"PEG {ly['peg']:.2f}")
    bz = m.get("bazin") or {}
    if bz.get("status") == "CALCULADO" and bz.get("margem_teto_pct") is not None:
        add("Bazin", bz["margem_teto_pct"] >= 0, "preço até o preço-teto de 6% de dividendos", f"teto R$ {bz.get('preco_teto', 0):.2f}")
    f = m.get("fundo") or {}
    if f.get("p_vp") is not None:
        ok = f["p_vp"] <= 1.0 and (f.get("variacao_vp_12m_pct") is None or f["variacao_vp_12m_pct"] > -5)
        add("Fundo", ok, "P/VP até 1 sem a cota patrimonial encolher mais de 5% em 12 meses", f"P/VP {f['p_vp']:.2f}")
    return out


def nota_lobos(ticker: str, classe: str, selic: float) -> dict | None:
    if classe not in ("acao_br", "fii"):
        return None
    chave = (ticker, classe, date.today().isoformat(), round(selic, 2))
    with _LOCK:
        if chave in _LENTES:
            return _LENTES[chave]
    try:
        from lobos_v2 import cruzar_lentes_empresa
        r = cruzar_lentes_empresa(ticker, classe=classe)
        crit = _criterios(r.get("metodologias") or {}, selic)
        nota = {"aprovam": sum(1 for c in crit if c["aprova"]), "calculadas": len(crit), "criterios": crit,
                "divergencias": r.get("divergencias") or []}
    except Exception as e:
        nota = {"aprovam": 0, "calculadas": 0, "criterios": [], "erro": e.__class__.__name__}
    with _LOCK:
        _LENTES[chave] = nota
    return nota


# ---------------------------------------------------------------- rentabilidade, patrimônio e aportes

def _int(d: str) -> int:
    return int(d.replace("-", "")[:8])


def _cdi_entre(d0: str, d1: str) -> float | None:
    try:
        import bolsa_historica as bh
        from bolsa_indicadores import fator
        conn = bh.conectar()
        try:
            f = fator(conn, "cdi", _int(d0), _int(d1))
        finally:
            conn.close()
        return (f - 1) * 100 if f else None
    except Exception:
        return None


def _retorno_do_dia(p0: dict, p1: dict) -> float | None:
    """Rentabilidade de um dia só com os papéis dos dois dias, pelo preço por unidade (compra/venda não vira ganho)."""
    base = soma = 0.0
    for tk, (q0, v0) in p0.items():
        if tk not in p1:
            continue
        q1, v1 = p1[tk]
        if not q0 or not q1 or not v0 or v0 <= 0 or v1 is None:
            continue
        base += v0
        soma += v0 * ((v1 / q1) / (v0 / q0))
    return (soma / base - 1) if base > 0 else None


def historico_pelo_livro(movs: list[dict]) -> dict | None:
    """Rentabilidade desde a primeira compra, reconstruída pelo livro (extrato da B3) e pela memória da bolsa.

    Cada pregão: retorno de cada papel pelo preço ajustado (com proventos e desdobramentos) e peso pelo valor
    que a pessoa tinha no fechamento anterior. Compra e venda mudam o peso do dia seguinte, nunca o retorno.
    Mede só papéis da B3 que têm série na memória da bolsa."""
    from bolsa_ajuste import ir_jcp, serie
    tickers = sorted({m["ticker"].upper() for m in movs if m["tipo"] in ("compra", "venda", "bonificacao")})
    series = {}
    # o preço ajustado reinveste o provento bruto (padrão de mercado, bom para o gráfico do papel); na SUA carteira o JCP
    # chega com o IR descontado: no dia ex, o retorno do papel troca o reinvestimento bruto pelo líquido
    jcp_ex: dict[str, dict[int, tuple[float, float]]] = {}
    for tk in tickers:
        try:
            r = serie(tk)
        except Exception:
            r = None
        if r and r.get("ok") and r.get("datas"):
            series[tk] = {d: (n, a, c) for d, n, a, c in zip(r["datas"], r["nominal"], r["ajustado_total"], r["ajustado_desdobramento"])}
            for e in r.get("eventos") or []:
                if e.get("tipo") == "jcp" and e.get("valor") and not e.get("futuro"):
                    v0, _ = jcp_ex.setdefault(tk, {}).get(e["data_ex"], (0.0, 0.0))
                    jcp_ex[tk][e["data_ex"]] = (v0 + float(e["valor"]), ir_jcp(e.get("data_pagamento"), e.get("data_com")))
    if not series:
        return None
    eventos: dict[int, list] = {}
    for m in movs:
        if m["ticker"].upper() in series:
            eventos.setdefault(int(m["data"].replace("-", "")[:8]), []).append(m)
    inicio = min(eventos)
    datas = sorted({d for s_ in series.values() for d in s_ if d >= inicio})
    qtd: dict[str, float] = {}
    aplicado = 0.0
    ultimo_preco: dict[str, tuple] = {}
    por_mes: "OrderedDict[str, dict]" = OrderedDict()
    pend = sorted(eventos)
    ip = 0
    d_ant = None   # pregão anterior: o retorno de um dia vai do fechamento dele ao de hoje, e o CDI tem de cobrir o mesmo trecho
    for d in datas:
        # 1) retorno do dia com o que a pessoa tinha no fechamento anterior
        base = soma_total = soma_preco = 0.0
        for tk, q in qtd.items():
            if q <= 0 or tk not in ultimo_preco or d not in series[tk]:
                continue
            n0, a0, c0 = ultimo_preco[tk]
            n1, a1, c1 = series[tk][d]
            if n0 <= 0 or a0 <= 0 or c0 <= 0:
                continue
            v0 = q * n0
            base += v0
            k = 1.0
            jcp = jcp_ex.get(tk, {}).get(d)
            if jcp and jcp[0] / n0 < 0.9:
                k = (1 - jcp[0] / n0) / (1 - jcp[0] * (1 - jcp[1]) / n0)
            soma_total += v0 * (a1 / a0) * k
            soma_preco += v0 * (c1 / c0)
        mes = f"{str(d)[:4]}-{str(d)[4:6]}"
        m = por_mes.setdefault(mes, {"fator": 1.0, "fator_preco": 1.0, "dias": 0, "de": None, "ate": None, "cdi_de": None})
        if base > 0:
            m["fator"] *= soma_total / base
            m["fator_preco"] *= soma_preco / base
            m["dias"] += 1
            m["de"] = m["de"] or d
            m["cdi_de"] = m["cdi_de"] or d_ant or d
            m["ate"] = d
        # 2) movimentos do dia (valem a partir do próximo pregão)
        while ip < len(pend) and pend[ip] <= d:
            for mv in eventos[pend[ip]]:
                tk, t, x = mv["ticker"].upper(), mv["tipo"], float(mv["quantidade"] or 0)
                import livro
                if t not in ("aporte", "resgate"):   # aporte e resgate de renda fixa mudam o valor aplicado, não a quantidade
                    qtd[tk] = livro.aplicar(qtd.get(tk, 0.0), t, x)
                if t == "compra":
                    aplicado += abs(mv["valor_total"] or x * (mv["preco_unitario"] or 0))
                elif t == "venda":
                    aplicado -= abs(mv["valor_total"] or x * (mv["preco_unitario"] or 0))
            ip += 1
        for tk in qtd:
            if d in series.get(tk, {}):
                ultimo_preco[tk] = series[tk][d]
        m["patrimonio"] = sum(q * ultimo_preco[tk][0] for tk, q in qtd.items() if q > 0 and tk in ultimo_preco)
        m["aplicado"] = aplicado
        d_ant = d
    return {"inicio": inicio, "por_mes": por_mes, "medidos": sorted(series), "fora": sorted(set(tickers) - set(series))}


def historico_mensal() -> dict:
    import json
    with conectar() as c:
        snaps = [dict(r) for r in c.execute("SELECT data, valor_total_brl AS v, total_investido_brl AS i, detalhe_json FROM snapshots_patrimonio ORDER BY data")]
        movs = [dict(r) for r in c.execute("SELECT ticker, data, tipo, valor_total, quantidade, preco_unitario FROM movimentacoes ORDER BY data, id")]
    if movs:
        try:  # grupamentos/desdobramentos/bonificações que o extrato de Negociação não traz
            import livro_eventos
            movs = livro_eventos.completar(movs)
        except Exception:
            pass
    livro = historico_pelo_livro(movs) if movs else None
    if livro:
        return _meses_do_livro(livro, snaps, movs)
    if not snaps:
        return {"desde": None, "meses": [], "aviso": "O app ainda não registrou nenhum dia do seu patrimônio."}
    for s in snaps:
        try:
            s["pos"] = json.loads(s.pop("detalhe_json") or "{}").get("posicoes")
        except Exception:
            s["pos"] = None
    medindo_desde = next((s["data"] for s in snaps if s["pos"]), None)
    por_mes: "OrderedDict[str, dict]" = OrderedDict()
    anterior = None
    for s in snaps:
        m = por_mes.setdefault(s["data"][:7], {"mes": s["data"][:7], "fator": 1.0, "dias": 0, "de": None, "ate": None, "ultimo": s})
        m["ultimo"] = s
        if anterior is not None and anterior["pos"] and s["pos"]:
            r = _retorno_do_dia(anterior["pos"], s["pos"])
            if r is not None:
                m["fator"] *= 1 + r
                m["dias"] += 1
                m["de"] = m["de"] or anterior["data"]
                m["ate"] = s["data"]
        anterior = s
    meses = []
    acum = acum_cdi = 1.0
    for mes, m in por_mes.items():
        r = (m["fator"] - 1) * 100 if m["dias"] else None
        cdi = _cdi_entre(m["de"], m["ate"]) if m["dias"] else None
        if r is not None:
            acum *= 1 + r / 100
        if cdi is not None:
            acum_cdi *= 1 + cdi / 100
        fim = m["ultimo"]
        meses.append({
            "mes": mes, "de": m["de"], "ate": m["ate"], "dias_medidos": m["dias"],
            "rentabilidade_pct": round(r, 2) if r is not None else None,
            "cdi_pct": round(cdi, 2) if cdi is not None else None,
            "acumulado_pct": round((acum - 1) * 100, 2), "cdi_acumulado_pct": round((acum_cdi - 1) * 100, 2),
            "patrimonio": round(fim["v"], 2), "aplicado": round(fim["i"], 2), "ganho": round(fim["v"] - fim["i"], 2),
            "parcial": mes == date.today().strftime("%Y-%m"),
        })
    # aportes: pelo livro de compras e vendas quando existe; senão, pela variação do valor aplicado
    aportes: "OrderedDict[str, dict]" = OrderedDict()
    if movs:
        for mv in movs:
            x = aportes.setdefault(mv["data"][:7], {"mes": mv["data"][:7], "compras": 0.0, "vendas": 0.0})
            valor = abs(mv["valor_total"] or (mv["quantidade"] or 0) * (mv["preco_unitario"] or 0))
            if mv["tipo"] == "compra":
                x["compras"] += valor
            elif mv["tipo"] == "venda":
                x["vendas"] += valor
        fonte_aportes = "livro de compras e vendas"
    else:
        ant = None
        for s in snaps:
            if ant is not None and abs(s["i"] - ant["i"]) > 0.005:
                x = aportes.setdefault(s["data"][:7], {"mes": s["data"][:7], "compras": 0.0, "vendas": 0.0})
                d = s["i"] - ant["i"]
                x["compras" if d > 0 else "vendas"] += abs(d)
            ant = s
        fonte_aportes = "variação do valor aplicado no registro diário"
    avisos = []
    if not medindo_desde:
        avisos.append("A rentabilidade começa a ser medida a partir de hoje: os dias anteriores foram registrados sem o detalhe por papel.")
    elif medindo_desde != snaps[0]["data"]:
        avisos.append(f"Rentabilidade medida desde {medindo_desde[8:10]}/{medindo_desde[5:7]}/{medindo_desde[:4]}: os dias anteriores não têm o detalhe por papel.")
    if not movs:
        avisos.append("Sem livro de compras e vendas: importe o extrato da B3 para ter o histórico desde a primeira compra.")
    return {
        "desde": snaps[0]["data"], "medindo_desde": medindo_desde, "dias_registrados": len(snaps), "meses": meses,
        "aportes": [{**v, "compras": round(v["compras"], 2), "vendas": round(v["vendas"], 2)} for v in aportes.values()],
        "fonte_aportes": fonte_aportes,
        "metodo": "Encadeada dia a dia: cada dia compara o preço por unidade dos papéis que estavam na carteira nos dois dias. "
                  "Comprar ou vender não conta como ganho. É a rentabilidade de preço; os proventos aparecem no card ao lado.",
        "aviso": " ".join(avisos) or None,
    }


def _meses_do_livro(livro: dict, snaps: list, movs: list) -> dict:
    meses = []
    acum = acum_p = acum_cdi = 1.0
    hoje = date.today().strftime("%Y-%m")
    def iso(i):
        t = str(i)
        return f"{t[:4]}-{t[4:6]}-{t[6:8]}"
    for mes, m in livro["por_mes"].items():
        r = (m["fator"] - 1) * 100 if m["dias"] else None
        rp = (m["fator_preco"] - 1) * 100 if m["dias"] else None
        cdi = _cdi_entre(iso(m.get("cdi_de") or m["de"]), iso(m["ate"])) if m["dias"] else None
        acum *= m["fator"] if m["dias"] else 1
        acum_p *= m["fator_preco"] if m["dias"] else 1
        if cdi is not None:
            acum_cdi *= 1 + cdi / 100
        meses.append({
            "mes": mes, "de": iso(m["de"]) if m["de"] else None, "ate": iso(m["ate"]) if m["ate"] else None, "dias_medidos": m["dias"],
            "rentabilidade_pct": round(r, 2) if r is not None else None,
            "rentabilidade_preco_pct": round(rp, 2) if rp is not None else None,
            "cdi_pct": round(cdi, 2) if cdi is not None else None,
            "acumulado_pct": round((acum - 1) * 100, 2), "acumulado_preco_pct": round((acum_p - 1) * 100, 2),
            "cdi_acumulado_pct": round((acum_cdi - 1) * 100, 2),
            "patrimonio": round(m.get("patrimonio", 0.0), 2), "aplicado": round(m.get("aplicado", 0.0), 2),
            "ganho": round(m.get("patrimonio", 0.0) - m.get("aplicado", 0.0), 2), "parcial": mes == hoje,
        })
    aportes: "OrderedDict[str, dict]" = OrderedDict()
    for mv in movs:
        x = aportes.setdefault(mv["data"][:7], {"mes": mv["data"][:7], "compras": 0.0, "vendas": 0.0})
        valor = abs(mv["valor_total"] or (mv["quantidade"] or 0) * (mv["preco_unitario"] or 0))
        if mv["tipo"] == "compra":
            x["compras"] += valor
        elif mv["tipo"] == "venda":
            x["vendas"] += valor
    ini = str(livro["inicio"])
    aviso = []
    if livro["fora"]:
        aviso.append("Fora da conta por não terem série na memória da bolsa: " + ", ".join(livro["fora"]) + ".")
    aviso.append("Renda fixa, exterior e cripto não entram nesta conta: ela mede os papéis da B3 do seu extrato.")
    return {
        "desde": f"{ini[:4]}-{ini[4:6]}-{ini[6:8]}", "medindo_desde": f"{ini[:4]}-{ini[4:6]}-{ini[6:8]}",
        "dias_registrados": len(snaps), "meses": meses, "com_proventos": True,
        "aportes": [{**v, "compras": round(v["compras"], 2), "vendas": round(v["vendas"], 2)} for v in aportes.values()],
        "fonte_aportes": "livro de compras e vendas (extrato da B3)",
        "metodo": "Reconstruída desde a primeira compra do extrato da B3: em cada pregão, o retorno de cada papel pelo preço ajustado "
                  "(proventos reinvestidos, o JCP pelo líquido, sem o IR retido, e desdobramentos) pesado pelo valor que você tinha no fechamento anterior. Compra e venda mudam "
                  "o peso do dia seguinte, nunca o retorno. A coluna \"Carteira\" inclui os proventos; \"Só preço\" mostra sem eles.",
        "aviso": " ".join(aviso),
    }


# ---------------------------------------------------------------- visão completa

def visao_avancada() -> dict:
    from lobos import consolidar_carteira
    cart = consolidar_carteira()
    selic = float(((cart.get("macro") or {}).get("selic") or {}).get("valor") or 12.0)
    total = cart["resumo"]["total_atual"] or 0.0
    gravados = _ideais()
    ideal_classe = {k[len(PREFIXO_CLASSE):]: v for k, v in gravados.items() if k.startswith(PREFIXO_CLASSE)}
    ideal_papel = {k: v for k, v in gravados.items() if not k.startswith(PREFIXO_CLASSE)}
    qtd_na_classe: dict[str, int] = {}
    for it in cart["itens"]:
        qtd_na_classe[it["classe"]] = qtd_na_classe.get(it["classe"], 0) + 1
    # ideal de cada papel: a fatia da classe dividida por igual; sem fatia de classe, vale o que foi gravado por papel
    ideais = {}
    for it in cart["itens"]:
        if it["classe"] in ideal_classe:
            ideais[it["ticker"]] = round(ideal_classe[it["classe"]] / qtd_na_classe[it["classe"]], 2)
        elif it["ticker"] in ideal_papel:
            ideais[it["ticker"]] = ideal_papel[it["ticker"]]
    try:
        from renda_carteira import renda_da_carteira
        renda = renda_da_carteira()
    except Exception:
        renda = {}
    renda_por_tk = {i.get("ticker"): i for i in (renda.get("itens") or [])}

    classes: dict[str, dict] = {}
    posicoes = []
    for it in cart["itens"]:
        tk, cl = it["ticker"], it["classe"]
        peso = it.get("peso_pct") or 0.0
        ideal = ideais.get(tk)
        comprar = None
        if ideal is not None:
            falta = ideal - peso
            comprar = {"sim": falta > 0.5, "falta_pct": round(falta, 2), "falta_rs": round(max(falta, 0) / 100 * total, 2)}
        preco = it.get("preco_publico") or it.get("preco_referencia")
        p = {
            "ticker": tk, "nome": it.get("nome"), "classe": cl,
            # ETF: no lugar do setor (que ETF não tem), o que ele carrega
            "setor": (ROTULO_EXPOSICAO_ETF.get(it.get("classe_risco") or "") if cl == "etf" else None) or it.get("setor_nome") or it.get("setor"),
            "quantidade": it.get("quantidade"), "preco_medio": it.get("preco_medio"), "preco": preco,
            "variacao_dia_pct": it.get("variacao_pct"), "valor": it.get("valor_atual"), "investido": it.get("investido"),
            "resultado_rs": it.get("lucro_rs"), "resultado_pct": it.get("lucro_pct"), "peso_pct": peso, "ideal_pct": ideal,
            "comprar": comprar, "horario_preco": it.get("horario_publico"), "fonte_preco": it.get("fonte_publica") or it.get("origem_preco"),
            "proventos_12m": (renda_por_tk.get(tk) or {}).get("renda_12m"),
            "lobos": nota_lobos(tk, cl, selic),
            "exemplo": bool(it.get("exemplo")),
            "id": it.get("id"),
            # comparação com a API que a pessoa configurou (quando há) e o detalhe da renda fixa
            "preco_api": it.get("preco_api"), "fonte_api": it.get("fonte_api"),
            "indexador": it.get("indexador"), "taxa_estimada_aa": it.get("taxa_estimada_aa"),
            "taxa_anual": it.get("taxa_anual"), "data_aplicacao": it.get("data_aplicacao"), "data_vencimento": it.get("data_vencimento"),
            "duration": (it.get("renda_fixa_detalhe") or {}).get("duration_modificada"),
            "status_rf": (it.get("renda_fixa_detalhe") or {}).get("status"),
            # Tesouro: na curva (levando até o vencimento) e a mercado (vendendo hoje); o saldo usa o a mercado
            "rf_curva": (it.get("renda_fixa_detalhe") or {}).get("valor_curva"),
            "rf_mercado": (it.get("renda_fixa_detalhe") or {}).get("mercado"),
        }
        posicoes.append(p)
        c = classes.setdefault(cl, {"classe": cl, "rotulo": ROTULO_CLASSES.get(cl, it.get("classe_rotulo") or cl), "ativos": 0,
                                    "valor": 0.0, "investido": 0.0, "ideal_pct": None, "posicoes": []})
        c["ativos"] += 1
        c["valor"] += p["valor"] or 0.0
        c["investido"] += p["investido"] or 0.0
        if ideal is not None:
            c["ideal_pct"] = (c["ideal_pct"] or 0.0) + ideal
        c["posicoes"].append(p)
    lista_classes = []
    for cl in sorted(classes, key=lambda k: ORDEM_CLASSES.index(k) if k in ORDEM_CLASSES else 99):
        c = classes[cl]
        c["peso_pct"] = round(c["valor"] / total * 100, 2) if total else 0.0
        if cl in ideal_classe:
            c["ideal_pct"] = ideal_classe[cl]
        c["resultado_pct"] = round((c["valor"] / c["investido"] - 1) * 100, 2) if c["investido"] else None
        c["valor"], c["investido"] = round(c["valor"], 2), round(c["investido"], 2)
        c["posicoes"].sort(key=lambda p: -(p["valor"] or 0))
        lista_classes.append(c)

    # atual × ideal por classe, incluindo classe que a pessoa quer ter e ainda não tem
    alocacao = []
    for cl in ORDEM_CLASSES:
        c = classes.get(cl)
        ideal = ideal_classe.get(cl) if cl in ideal_classe else (c or {}).get("ideal_pct")
        if not c and ideal is None:
            continue
        atual = c["peso_pct"] if c else 0.0
        falta = None if ideal is None else round(ideal - atual, 2)
        alocacao.append({
            "classe": cl, "rotulo": ROTULO_CLASSES[cl], "ativos": c["ativos"] if c else 0, "valor": c["valor"] if c else 0.0,
            "atual_pct": atual, "ideal_pct": ideal, "falta_pct": falta,
            "falta_rs": None if falta is None else round(falta / 100 * total, 2),
            "definido_por": "classe" if cl in ideal_classe else ("papel" if ideal is not None else None),
        })
    soma_ideal = round(sum(a["ideal_pct"] or 0 for a in alocacao), 2) if any(a["ideal_pct"] is not None for a in alocacao) else None
    avisos_ideal = []
    with conectar() as c:
        if c.execute("SELECT 1 FROM config WHERE chave = 'aviso_meta_exterior'").fetchone() and "exterior" in ideal_classe:
            avisos_ideal.append("Os ETFs agora têm classe própria. A sua meta de Exterior foi definida quando os ETFs ficavam "
                                "junto com ela: confira se ela ainda diz o que você quer e dê uma fatia aos ETFs.")

    com_res = [p for p in posicoes if p["resultado_pct"] is not None]
    melhor = max(com_res, key=lambda p: p["resultado_pct"], default=None)
    pior = min(com_res, key=lambda p: p["resultado_pct"], default=None)
    no_lucro = sum(1 for p in com_res if p["resultado_pct"] > 0)
    oportunidades = [p["ticker"] for p in posicoes if p["comprar"] and p["comprar"]["sim"]]
    hist = historico_mensal()
    ult = next((m for m in reversed(hist["meses"]) if m["rentabilidade_pct"] is not None), None)
    return {
        "ok": True,
        "resumo": {
            "patrimonio": round(total, 2), "investido": cart["resumo"]["total_investido"],
            "ganho_capital": cart["resumo"]["lucro_rs"], "ganho_capital_pct": cart["resumo"]["lucro_pct"],
            "proventos_12m": renda.get("recebido_12m"), "renda_mensal_media": renda.get("recebido_mensal"),
            "a_receber": renda.get("a_receber_total"), "yield_on_cost": renda.get("yield_on_cost"),
            "rentabilidade_acumulada_pct": ult["acumulado_pct"] if ult else None,
            "cdi_acumulado_pct": ult["cdi_acumulado_pct"] if ult else None, "medindo_desde": hist.get("medindo_desde"),
            "proventos_base": renda.get("nota"),
        },
        "destaques": {
            "melhor": {"ticker": melhor["ticker"], "resultado_pct": melhor["resultado_pct"]} if melhor else None,
            "pior": {"ticker": pior["ticker"], "resultado_pct": pior["resultado_pct"]} if pior else None,
            "no_lucro": no_lucro, "total": len(com_res), "oportunidades": oportunidades,
            "soma_ideal_pct": soma_ideal,
        },
        "alocacao": alocacao,
        "avisos_ideal": avisos_ideal,
        "ideal_por_classe": {cl: ideal_classe.get(cl) for cl in ORDEM_CLASSES},
        "classes": lista_classes,
        "historico": hist,
        "selic": selic,
        "regra_nota": "Nota = lentes que aprovam ÷ lentes que deu para calcular. Cada critério aparece ao passar o mouse.",
    }
