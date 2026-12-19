"""Manchete automática da página do ativo.

Lê cotação, indicadores e mediana do setor e escolhe o contraste mais
importante para mostrar em uma frase ("Preço em alta, lucro em queda"),
com a explicação em números logo abaixo. Só usa dados presentes: se faltar
algo, a regra simplesmente não dispara. Não é recomendação.
"""
from __future__ import annotations


def _f(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _pct(v: float, casas: int = 1) -> str:
    s = f"{abs(v):.{casas}f}".replace(".", ",")
    return s + "%"


def _num(v: float, casas: int = 1) -> str:
    # padrão brasileiro: ponto no milhar, vírgula no decimal (158.150,00)
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def gerar_manchete(raiox: dict) -> dict:
    cot = raiox.get("cotacao_atual") or {}
    ind = raiox.get("indicadores_atuais") or {}
    cs = ((raiox.get("comparacao_setorial_e_concorrentes") or {}).get("comparativo_setorial")) or {}
    tk = raiox.get("ticker") or cot.get("ticker") or ""

    preco = _f(cot.get("preco"))
    p1a, p1m = _f(cot.get("perf_1a")), _f(cot.get("perf_1m"))
    mx, mn = _f(cot.get("maxima_52s")), _f(cot.get("minima_52s"))
    sma200 = _f(cot.get("sma200"))
    lucro, receita = _f(ind.get("cresc_lucro_yoy")), _f(ind.get("cresc_receita_yoy"))
    pl, dy, divpl = _f(ind.get("pl")), _f(ind.get("dy_pct")), _f(ind.get("div_pl"))
    payout = None
    for s in ((raiox.get("dividendos") or {}).get("serie_historica") or [])[:1]:
        payout = _f(s.get("payout_pct"))
    med_pl = _f((cs.get("pl") or {}).get("mediana_setor"))
    med_dy = _f((cs.get("dy_pct") or {}).get("mediana_setor"))

    vg = raiox.get("visao_geral") or {}
    setor_txt = f"{vg.get('setor', '')} {vg.get('subsetor', '')}".lower()
    financeira = vg.get("classe") == "fii" or any(p in setor_txt for p in ("banc", "bank", "financ", "segur", "insur", "fii"))

    cands: list[tuple[int, dict]] = []

    def add(peso, titulo, texto, tom, metricas):
        cands.append((peso, {"titulo": titulo, "texto": texto, "tom": tom, "metricas": metricas}))

    if p1a is not None and lucro is not None:
        if p1a >= 15 and lucro <= -10:
            add(100, "Preço em alta, lucro em queda",
                f"A ação subiu {_pct(p1a)} em 12 meses, mas o lucro caiu {_pct(lucro)} no último ano. "
                "Vale entender o que o mercado está antecipando antes de confiar no P/L.",
                "alerta", [("12 meses", f"+{_pct(p1a)}"), ("Lucro (ano)", f"−{_pct(lucro)}")])
        elif p1a <= -15 and lucro >= 10:
            add(95, "Preço em queda, lucro em alta",
                f"A ação caiu {_pct(p1a)} em 12 meses enquanto o lucro cresceu {_pct(lucro)}. "
                "Ou o mercado vê um risco que o balanço ainda não mostra, ou há um descompasso.",
                "positivo", [("12 meses", f"−{_pct(p1a)}"), ("Lucro (ano)", f"+{_pct(lucro)}")])

    if receita is not None and lucro is not None and receita >= 10 and lucro <= -15:
        add(85, "Vende mais, lucra menos",
            f"A receita cresceu {_pct(receita)}, mas o lucro caiu {_pct(lucro)}. Custos ou dívida estão comendo a margem.",
            "alerta", [("Receita (ano)", f"+{_pct(receita)}"), ("Lucro (ano)", f"−{_pct(lucro)}")])

    if lucro is not None and lucro <= -100:
        add(82, "Lucro virou prejuízo",
            "O resultado do último ano ficou negativo. Sem lucro, P/L e dividend yield deixam de servir como régua.",
            "alerta", [("Lucro (ano)", f"−{_pct(lucro)}")])
    elif lucro is not None and lucro <= -40:
        add(80, "Lucro despencou",
            f"O lucro caiu {_pct(lucro)} no último ano. Indicadores como P/L e dividend yield ficam distorcidos até o resultado se estabilizar.",
            "alerta", [("Lucro (ano)", f"−{_pct(lucro)}")])

    if dy is not None and med_dy and dy >= 6 and dy >= 2 * med_dy:
        vezes = dy / med_dy
        extra = ""
        tom = "neutro"
        if payout is not None and payout > 100:
            extra = f" O payout de {_pct(payout, 0)} indica que paga mais do que lucra: confira se é sustentável."
            tom = "alerta"
        add(75, f"Dividendo {_num(vezes, 0)}× maior que o do setor",
            f"Dividend yield de {_pct(dy)} contra mediana de {_pct(med_dy)} nas comparáveis.{extra}",
            tom, [("DY 12m", _pct(dy)), ("Mediana do setor", _pct(med_dy))])

    if pl is not None and med_pl and pl > 0 and lucro is not None and lucro >= 20 and pl <= 0.85 * med_pl:
        add(70, "Lucro crescendo e P/L abaixo do setor",
            f"O lucro cresceu {_pct(lucro)} e o P/L de {_num(pl)} está abaixo da mediana de {_num(med_pl)} do setor.",
            "positivo", [("P/L", _num(pl)), ("Mediana do setor", _num(med_pl)), ("Lucro (ano)", f"+{_pct(lucro)}")])

    if divpl is not None and divpl >= 2.5 and not financeira:  # em banco, dívida é matéria-prima
        add(65, "Dívida pesada",
            f"A dívida é {_num(divpl)}× o patrimônio. Em juros altos, isso pressiona o lucro e os dividendos.",
            "alerta", [("Dívida/PL", _num(divpl, 2))])

    if preco and mn and mx and mx > mn and mn * 0.5 <= preco <= mx * 2:
        pos = (preco - mn) / (mx - mn)
        if pos <= 0.1:
            add(60, "Perto da mínima do ano",
                f"Cotada a R$ {_num(preco, 2)}, a {_pct((preco / mn - 1) * 100)} da mínima de 52 semanas (R$ {_num(mn, 2)}).",
                "neutro", [("Mínima 52s", f"R$ {_num(mn, 2)}"), ("Máxima 52s", f"R$ {_num(mx, 2)}")])
        elif pos >= 0.9:
            add(55, "Perto da máxima do ano",
                f"Cotada a R$ {_num(preco, 2)}, a {_pct((1 - preco / mx) * 100)} da máxima de 52 semanas (R$ {_num(mx, 2)}).",
                "neutro", [("Mínima 52s", f"R$ {_num(mn, 2)}"), ("Máxima 52s", f"R$ {_num(mx, 2)}")])

    if p1a is not None and p1m is not None and p1a >= 15 and p1m <= -8:
        abaixo = f" e já está abaixo da média de 200 dias (R$ {_num(sma200, 2)})" if sma200 and preco and preco < sma200 else ""
        add(50, "Subiu no ano, devolveu no mês",
            f"Alta de {_pct(p1a)} em 12 meses, mas queda de {_pct(p1m)} só no último mês{abaixo}.",
            "neutro", [("12 meses", f"+{_pct(p1a)}"), ("1 mês", f"−{_pct(p1m)}")])

    if not cands:
        return {"ok": False, "ticker": tk}
    cands.sort(key=lambda x: -x[0])
    principal = cands[0][1]
    outros = [c[1]["titulo"] for c in cands[1:4]]
    principal["metricas"] = [{"rotulo": r, "valor": v} for r, v in principal["metricas"]]
    return {"ok": True, "ticker": tk, **principal, "tambem": outros,
            "aviso": "Leitura automática dos números. Não é recomendação."}
