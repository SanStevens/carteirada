"""Renda passiva da carteira do usuário, montada a partir da memória da bolsa.

Responde o que o investidor de dividendos pergunta primeiro: quanto a carteira paga por mês, quanto ela
rende sobre o que ele pagou (yield on cost), o que já está marcado para cair na conta e mês a mês o que caiu.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import bolsa_ajuste as ba
import bolsa_historica as bh
from bolsa_eventos import TIPOS_DINHEIRO
from db import conectar as conectar_principal

IR_JCP = ba.IR_JCP


def _iso(n):
    return f"{str(n)[:4]}-{str(n)[4:6]}-{str(n)[6:]}" if n else ""


def _livro(c) -> dict[str, list[tuple[int, str, float]]]:
    """Movimentações (compra, venda...) por ticker, em ordem: a quantidade que você tinha em cada data com."""
    out: dict[str, list] = {}
    try:
        rows = c.execute("SELECT ticker, data, tipo, quantidade FROM movimentacoes ORDER BY data, id").fetchall()
    except Exception:
        return out
    for r in rows:
        d = (r["data"] or "")[:10].replace("-", "")
        if len(d) == 8 and d.isdigit():
            out.setdefault((r["ticker"] or "").upper(), []).append((int(d), (r["tipo"] or "").lower(), float(r["quantidade"] or 0)))
    return out


def quantidade_na_data(movs: list, ate_inclusive: int, splits: list[tuple[int, float]]) -> float:
    """Ações (na base da época) ao fim do pregão `ate_inclusive`.

    Desdobramentos da memória são aplicados no dia ex, antes das movimentações desse dia, a não ser que o
    próprio livro já registre desdobramentos/grupamentos (aí ele manda, para não contar duas vezes)."""
    livro_tem_split = any(t in ("desdobramento", "grupamento") for _, t, _ in movs)
    linha = [(d, 0, "split", f) for d, f in splits if d <= ate_inclusive and not livro_tem_split]
    linha += [(d, 1, t, q) for d, t, q in movs if d <= ate_inclusive]
    q = 0.0
    for d, _, t, x in sorted(linha):
        if t == "split":
            q *= x
        elif t in ("compra", "bonificacao", "aporte", "subscricao"):
            q += x
        elif t in ("venda", "resgate"):
            q = max(0.0, q - x)
        elif t == "desdobramento" and x > 0:
            q *= x
        elif t == "grupamento" and x > 0:
            q /= x
    return q


def renda_da_carteira(hoje: date | None = None) -> dict:
    hoje = hoje or date.today()
    hoje_i = int(hoje.strftime("%Y%m%d"))
    um_ano = int((hoje - timedelta(days=365)).strftime("%Y%m%d"))
    with conectar_principal() as c:
        ativos = [dict(r) for r in c.execute(
            "SELECT ticker, nome, classe, quantidade, preco_medio FROM ativos WHERE classe != 'renda_fixa' AND quantidade > 0")]
        livro = _livro(c)
    # papel que já saiu da carteira mas está no histórico: o que ele pagou enquanto era seu conta no recebido,
    # como na aba Proventos (não entra na lista de ativos nem no rendimento da carteira de hoje)
    na_carteira = {(a["ticker"] or "").upper() for a in ativos}
    ativos += [{"ticker": tk, "nome": tk, "classe": "", "quantidade": 0.0, "preco_medio": 0.0, "vendido": True}
               for tk in sorted(livro) if tk not in na_carteira]
    conn = bh.conectar()
    itens, proximos, sem_dados = [], [], []
    recebido_12m = 0.0
    por_mes: dict[str, float] = {}
    try:
        for a in ativos:
            tk = (a["ticker"] or "").upper()
            qtd = float(a["quantidade"] or 0)
            s = ba.serie(tk, conn=conn)
            if not s.get("ok") or not ba.tem_proventos(s["cobertura"]):
                if not a.get("vendido"):
                    sem_dados.append(tk)
                continue
            splits = [(e["data_ex"], float(e["fator"])) for e in s["eventos"]
                      if not e.get("futuro") and e["tipo"] in ("desdobramento", "grupamento", "bonificacao") and e["fator"]]

            def base_hoje(dex, v):
                f = 1.0
                for d, fat in splits:
                    if d > dex:
                        f *= fat
                return v / f

            movs = livro.get(tk) or []

            def acoes_com_direito(e) -> float:
                """Com livro: quantas você tinha na data com (base da época). Sem livro: a de hoje, na base de hoje."""
                if not movs:
                    return qtd
                try:   # o mesmo livro da aba Proventos e do Imposto: as três telas contam a mesma quantidade na data-com
                    import dividendos
                    linhas = dividendos._livro_do_papel(tk)
                    if linhas:
                        return dividendos._quantidade_em(linhas, _iso(e["data_com"]), _iso(e["data_ex"]))[0]
                except Exception:
                    pass
                if e["data_com"]:
                    lim = min(e["data_com"], hoje_i)
                else:  # sem data com: valem as compras até o pregão anterior à data ex
                    lim = min(int((ba._dt(e["data_ex"]) - timedelta(days=1)).strftime("%Y%m%d")), hoje_i)
                return quantidade_na_data(movs, lim, splits)

            renda_12m = 0.0
            for e in s["eventos"]:
                if e["tipo"] not in TIPOS_DINHEIRO or not e["valor"]:
                    continue
                por_acao = float(e["valor"]) if movs else base_hoje(e["data_ex"], float(e["valor"]))
                liquido = por_acao * acoes_com_direito(e) * ((1 - ba.ir_jcp(e["data_pagamento"] or e["data_ex"])) if e["tipo"] == "jcp" else 1.0)
                if liquido <= 0:
                    continue
                pag = e["data_pagamento"] or e["data_ex"]
                eh_renda = e["tipo"] in ba.TIPOS_RENDA  # amortização é capital de volta: aparece nos próximos, não na renda
                if eh_renda and not e.get("futuro") and e["data_ex"] > um_ano:
                    renda_12m += liquido
                if eh_renda and um_ano <= pag <= hoje_i and not e.get("futuro"):
                    recebido_12m += liquido   # o que já caiu na conta nos últimos 365 dias (a mesma janela da aba Proventos)
                if eh_renda and um_ano < pag <= hoje_i and not e.get("futuro"):
                    chave = f"{str(pag)[:4]}-{str(pag)[4:6]}"
                    por_mes[chave] = por_mes.get(chave, 0.0) + liquido
                if pag > hoje_i:
                    # a quantidade de hoje é a melhor estimativa de quanto você tinha (ou terá) na data com
                    proximos.append({"ticker": tk, "tipo": e["tipo"], "data_com": _iso(e["data_com"]), "data_ex": _iso(e["data_ex"]),
                                     "pagamento": _iso(pag), "por_acao": round(base_hoje(e["data_ex"], float(e["valor"])), 6),
                                     "valor": round(liquido, 2), "_exato": liquido, "confirmado": not e.get("futuro"),
                                     "pagamento_estimado": bool(e.get("pagamento_estimado"))})
            if a.get("vendido"):
                continue
            r = ba.renda_por_ano(tk, conn=conn)
            pm = float(a["preco_medio"] or 0)
            preco = r.get("preco") or (s["nominal"][-1] if s["nominal"] else None)
            itens.append({
                "ticker": tk, "nome": a.get("nome") or tk, "classe": a["classe"], "quantidade": qtd, "preco_medio": pm,
                "preco": preco, "renda_12m": round(renda_12m, 2), "renda_mensal": round(renda_12m / 12, 2),
                "yield_on_cost": round(renda_12m / (qtd * pm) * 100, 2) if qtd and pm else None,
                "dy_atual": round(renda_12m / (qtd * preco) * 100, 2) if qtd and preco else None,
                "anos_seguidos": r.get("sequencia"), "desde": r.get("desde"), "cortes_10a": r.get("cortes_10a"),
                "base_quantidade": "livro" if movs else "atual",
            })
    finally:
        conn.close()
    total_12m = sum(i["renda_12m"] for i in itens)
    custo = sum(i["quantidade"] * i["preco_medio"] for i in itens if i["preco_medio"])
    valor = sum(i["quantidade"] * (i["preco"] or 0) for i in itens)
    meses = []
    d = date(hoje.year, hoje.month, 1)
    for _ in range(12):
        chave = f"{d.year}-{d.month:02d}"
        meses.append({"mes": chave, "valor": round(por_mes.get(chave, 0.0), 2)})
        d = (d - timedelta(days=1)).replace(day=1)
    proximos.sort(key=lambda x: x["pagamento"])
    itens.sort(key=lambda x: -x["renda_12m"])
    return {
        "ok": True,
        "renda_12m": round(total_12m, 2),
        "renda_mensal": round(total_12m / 12, 2),
        # renda_12m é o que foi anunciado em 12 meses (base do rendimento sobre o custo); recebido_12m é o que já foi pago
        "recebido_12m": round(recebido_12m, 2),
        "recebido_mensal": round(round(recebido_12m, 2) / 12, 2),
        "yield_on_cost": round(total_12m / custo * 100, 2) if custo else None,
        "dy_carteira": round(total_12m / valor * 100, 2) if valor else None,
        # soma primeiro e arredonda depois, como a aba Proventos: somar valores já arredondados dava um centavo de diferença
        "a_receber_total": round(sum(p.pop("_exato") for p in proximos), 2),
        "proximos": proximos[:40],
        "meses": list(reversed(meses)),
        "itens": itens,
        "sem_dados": sem_dados,
        "nota": "Valores líquidos: JCP com 15% de IR retido; dividendos e rendimentos de FII isentos.",
        "base_quantidade": ("livro" if all(i["base_quantidade"] == "livro" for i in itens) else
                            "misto" if any(i["base_quantidade"] == "livro" for i in itens) else "atual") if itens else "atual",
    }
