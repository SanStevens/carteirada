"""Imposto de renda do investidor pessoa física: apuração mensal (DARF) e dados para a declaração anual (IRPF).

Base: livro de movimentações (extrato da B3: compras, vendas, bonificações, desdobramentos e grupamentos) e a
memória da bolsa (proventos por tipo, com data com e data de pagamento).

Regras aplicadas (pessoa física, mercado à vista na B3):
- Operações comuns (swing trade): 15% sobre o ganho líquido do mês. Ações (ON/PN) ficam isentas no mês em que
  o total vendido em ações, fora do day trade, não passa de R$ 20.000. A isenção não vale para ETF, BDR, opções,
  FII e Fiagro. Units: tratadas sem isenção (posição conservadora, a Receita não deixa claro).
- Day trade: 20%, com prejuízo compensado só com day trade. É compra e venda do mesmo papel no mesmo dia na MESMA
  corretora: comprar numa e vender noutra no mesmo dia é operação comum (a venda sai do que você já tinha).
- Direito de subscrição recebido da empresa: custo zero; a venda é lucro inteiro, a 15%, sem a isenção.
- FII e Fiagro: 20%, sem isenção, com prejuízo compensado só entre eles.
- FI-Infra: ganho isento para pessoa física.
- Prejuízo acumula entre meses e anos, separado por categoria.
- IRRF ("dedo-duro"): 0,005% sobre as vendas comuns e 1% sobre o resultado positivo do day trade. Abate o IR do
  mês, e o que sobra abate os meses seguintes do mesmo ano.
- DARF código 6015, vencimento no último dia útil do mês seguinte. Abaixo de R$ 10 não se paga: soma com o mês
  seguinte.
- Custo: preço médio ponderado. Desdobramento e grupamento mudam a quantidade, não o custo total. Bonificação
  soma o custo por ação que a empresa atribui (informado por você). Amortização de FII/Fiagro diminui o custo.
- Venda sem preço no histórico (fração leiloada): pelo fechamento do dia; sem ele, fica fora com aviso.
"""
from __future__ import annotations

import re
from collections import OrderedDict, defaultdict
from datetime import date, timedelta

ALIQ = {"comum": 0.15, "day_trade": 0.20, "fii": 0.20}
LIMITE_ISENCAO = 20000.0
DARF_MINIMO = 10.0
CODIGO_DARF = "6015"
IRRF_SWING = 0.00005
IRRF_DT = 0.01
ROTULO = {"comum": "Operações comuns (15%)", "day_trade": "Day trade (20%)", "fii": "FII e Fiagro (20%)"}
_OPCAO = re.compile(r"^[A-Z]{4}[A-X]\d{1,4}(W\d)?$")


# ------------------------------------------------------------------ classificação do papel
def classificar(ticker: str) -> dict:
    """tipo: acao | unit | etf | bdr | opcao | fii | fiagro | fi_infra | outro; categoria: comum | fii | isento."""
    tk = ticker.upper().strip()
    classe = subtipo = None
    try:
        from db import conectar
        with conectar() as c:
            r = c.execute("SELECT classe, subtipo FROM mercado_ativos WHERE ticker=?", (tk,)).fetchone()
            if not r:
                r = c.execute("SELECT classe, '' FROM ativos WHERE ticker=?", (tk,)).fetchone()
        if r:
            classe, subtipo = r[0], (r[1] or "").upper()
    except Exception:
        pass
    import regras_ir
    if _OPCAO.match(tk):
        tipo = "opcao"
    elif regras_ir.eh_direito_de_subscricao(tk):
        tipo = "direito"
    elif classe == "acao_br":
        tipo = "unit" if subtipo == "UNIT" else "acao"
    elif classe in ("etf", "bdr", "fii", "fiagro", "fi_infra"):
        tipo = classe
    elif re.search(r"(32|33|34|35|39)$", tk):
        tipo = "bdr"
    elif re.search(r"[3-8]$", tk):
        tipo = "acao"
    else:
        tipo = "outro"
    rg = regras_ir.regra(tipo)
    return {"ticker": tk, "tipo": tipo, "categoria": rg.categoria, "isencao_20k": rg.isencao_20k, "provento": rg.provento,
            "custo_zero_sem_compra": rg.custo_zero_sem_compra}


# ------------------------------------------------------------------ calendário
def ultimo_dia_util(ano: int, mes: int) -> date:
    from opcoes import dia_util
    d = (date(ano + (mes == 12), mes % 12 + 1, 1) - timedelta(days=1))
    while not dia_util(d):
        d -= timedelta(days=1)
    return d


def vencimento_darf(mes: str) -> date:
    a, m = int(mes[:4]), int(mes[5:7])
    return ultimo_dia_util(a + (m == 12), m % 12 + 1)


# ------------------------------------------------------------------ motor
def _movimentos(conn=None) -> list[dict]:
    from db import conectar
    with conectar() as c:
        return [dict(r) for r in c.execute(
            "SELECT id, ticker, data, tipo, quantidade, preco_unitario, valor_total, COALESCE(instituicao, '') AS instituicao "
            "FROM movimentacoes ORDER BY data, id")]


def _movimentos_completos() -> list[dict]:
    """Livro + grupamentos, desdobramentos e bonificações que o extrato de Negociação não traz (memória da bolsa)."""
    movs = _movimentos()
    try:
        import livro_eventos
        return livro_eventos.completar(movs)
    except Exception:
        return movs


def _fechamento_no_dia(tk: str, dia: str) -> float | None:
    try:
        import livro_eventos
        return livro_eventos._preco_no_dia(tk, dia)
    except Exception:
        return None


def processar(movs: list[dict], preco_do_dia=None) -> dict:
    """Percorre o livro em ordem e devolve as vendas com resultado, as posições por dia e os avisos.

    Venda gravada sem preço (a fração que a B3 leiloa chega assim no extrato de Movimentação, e um CSV pode trazer
    preço zero) nunca vira prejuízo do tamanho do custo: entra pelo fechamento do dia e, sem ele, fica fora do imposto
    com aviso, saindo da posição pelo preço médio."""
    preco_do_dia = preco_do_dia or _fechamento_no_dia
    pos: dict[str, dict] = {}  # ticker → {qtd, custo}
    vendas: list[dict] = []
    historico_pos: list[tuple[str, dict]] = []  # (data, foto das posições no fim do dia)
    avisos: list[str] = []
    por_dia: "OrderedDict[str, list]" = OrderedDict()
    movs = sorted(movs, key=lambda m: (m["data"][:10], m.get("id") or 0))  # o extrato da B3 vem do mais novo para o mais velho
    for m in movs:
        por_dia.setdefault(m["data"][:10], []).append(m)
    cls_cache: dict[str, dict] = {}
    bonus_sem_custo: list[dict] = []

    def cl(tk):
        if tk not in cls_cache:
            cls_cache[tk] = classificar(tk)
        return cls_cache[tk]

    for dia, lista in por_dia.items():
        # eventos de quantidade primeiro (valem para o dia todo)
        for m in lista:
            tk, t, x = m["ticker"].upper(), m["tipo"], float(m["quantidade"] or 0)
            p = pos.setdefault(tk, {"qtd": 0.0, "custo": 0.0})
            if t == "desdobramento" and x > 0:
                p["qtd"] *= x
            elif t == "grupamento" and x > 0:
                p["qtd"] /= x
            elif t == "amortizacao":
                # FII/Fiagro devolveu capital: o custo das cotas diminui (não é rendimento); só quem tinha na data-com recebe
                por_cota = float(m["preco_unitario"] or 0)
                devolvido = p["qtd"] * por_cota
                if devolvido > 0:
                    abate = min(devolvido, p["custo"])
                    p["custo"] -= abate
                    if devolvido - abate > 0.005:
                        avisos.append(f"{tk}: a amortização de {dia[8:10]}/{dia[5:7]}/{dia[:4]} devolveu R$ {devolvido - abate:.2f} acima do custo "
                                      "das cotas; essa parte é ganho e o fundo retém 20% na fonte. Confira no informe do fundo.")
            elif t == "bonificacao":
                custo = float(m["valor_total"] or 0) or x * float(m["preco_unitario"] or 0)
                p["qtd"] += x
                p["custo"] += custo
                if custo == 0 and x > 0:
                    bonus_sem_custo.append({"ticker": tk, "data": dia, "quantidade": x})
        # compras e vendas do dia por papel e corretora: day trade é o que casa no mesmo dia NA MESMA corretora
        # (Lei 9.959/2000, art. 8º); comprar numa e vender noutra no mesmo dia é operação comum
        dia_tk: dict[tuple, dict] = defaultdict(lambda: {"cq": 0.0, "cv": 0.0, "vq": 0.0, "vv": 0.0})
        sem_preco: list[tuple[str, float]] = []
        for m in lista:
            if m["tipo"] not in ("compra", "venda"):
                continue
            x = float(m["quantidade"] or 0)
            valor = abs(float(m["valor_total"] or 0)) or x * float(m["preco_unitario"] or 0)
            if m["tipo"] == "venda" and valor <= 0 and x > 0:
                tk0 = m["ticker"].upper()
                px = preco_do_dia(tk0, dia)
                if px:
                    valor = x * px
                    avisos.append(f"{tk0}: venda de {x:g} em {dia[8:10]}/{dia[5:7]}/{dia[:4]} sem preço no histórico (a fração leiloada pela B3 "
                                  f"chega assim no extrato): entrou pelo fechamento do dia, R$ {px:.2f}. O valor exato está no extrato, "
                                  "na linha \"Leilão de fração\".")
                else:
                    sem_preco.append((tk0, x))
                    continue
            d = dia_tk[(m["ticker"].upper(), m.get("instituicao") or "")]
            if m["tipo"] == "compra":
                d["cq"] += x; d["cv"] += valor
            else:
                d["vq"] += x; d["vv"] += valor
        sobras: dict[str, dict] = defaultdict(lambda: {"cq": 0.0, "cv": 0.0, "vq": 0.0, "vv": 0.0})
        for (tk, _corretora), d in dia_tk.items():
            info = cl(tk)
            pc = d["cv"] / d["cq"] if d["cq"] else 0.0
            pv = d["vv"] / d["vq"] if d["vq"] else 0.0
            dt = min(d["cq"], d["vq"])
            if dt > 0:
                vendas.append({"data": dia, "ticker": tk, "tipo": info["tipo"], "categoria": "isento" if info["categoria"] == "isento" else "day_trade",
                               "quantidade": dt, "valor_venda": round(dt * pv, 2), "custo": round(dt * pc, 2),
                               "resultado": round(dt * (pv - pc), 2), "isencao_20k": False, "day_trade": True})
            g = sobras[tk]
            g["cq"] += d["cq"] - dt
            g["cv"] += (d["cq"] - dt) * pc
            g["vq"] += d["vq"] - dt
            g["vv"] += (d["vq"] - dt) * pv

        def vender(tk, info, q, pv):
            """Venda comum pelo preço médio. O que o livro não cobre: direito recebido da empresa tem custo zero; o resto
            fica fora do imposto até a compra entrar (nunca custo zero inventado)."""
            p = pos.setdefault(tk, {"qtd": 0.0, "custo": 0.0})
            coberta = min(q, max(p["qtd"], 0.0))
            falta = q - coberta if q - coberta > 1e-9 else 0.0
            if coberta > 0:
                pm = p["custo"] / p["qtd"] if p["qtd"] else 0.0
                custo = coberta * pm
                p["qtd"] -= coberta
                p["custo"] -= custo
                if p["qtd"] < 1e-9:
                    p["qtd"], p["custo"] = 0.0, 0.0
                vendas.append({"data": dia, "ticker": tk, "tipo": info["tipo"], "categoria": info["categoria"],
                               "quantidade": coberta, "valor_venda": round(coberta * pv, 2), "custo": round(custo, 2),
                               "resultado": round(coberta * pv - custo, 2), "isencao_20k": info["isencao_20k"], "day_trade": False})
            if falta and info.get("custo_zero_sem_compra"):
                avisos.append(f"{tk}: venda de {falta:g} direitos de subscrição em {dia[8:10]}/{dia[5:7]}/{dia[:4]} com custo zero (direito recebido "
                              "da empresa): o valor da venda é lucro, a 15%, sem a isenção de R$ 20 mil. Se você comprou esses direitos, lance a compra.")
                vendas.append({"data": dia, "ticker": tk, "tipo": info["tipo"], "categoria": info["categoria"], "quantidade": falta,
                               "valor_venda": round(falta * pv, 2), "custo": 0.0, "resultado": round(falta * pv, 2),
                               "isencao_20k": False, "day_trade": False, "custo_zero": True})
            elif falta:
                # vendeu mais do que o livro mostra comprado: a compra é anterior ao extrato. Sem custo não há como
                # saber o lucro, então essa parte fica FORA do imposto até a compra entrar no livro (nunca custo zero).
                avisos.append(f"{tk}: vendeu {falta:g} em {dia[8:10]}/{dia[5:7]}/{dia[:4]} sem compra correspondente no livro. "
                              "A compra é anterior ao extrato importado: baixe o extrato de antes ou registre a compra à mão.")
                vendas.append({"data": dia, "ticker": tk, "tipo": info["tipo"], "categoria": info["categoria"],
                               "quantidade": falta, "valor_venda": round(falta * pv, 2), "custo": None,
                               "resultado": None, "sem_custo": True, "isencao_20k": info["isencao_20k"], "day_trade": False})

        for tk, g in sobras.items():
            p = pos.setdefault(tk, {"qtd": 0.0, "custo": 0.0})
            info = cl(tk)
            pv = g["vv"] / g["vq"] if g["vq"] > 1e-12 else 0.0
            # a venda sai do que você já tinha; a compra do mesmo dia em outra corretora entra depois (é outra custódia).
            # Só o que a posição de ontem não cobre usa a compra do dia.
            ja = min(g["vq"], max(p["qtd"], 0.0)) if g["vq"] > 1e-9 else 0.0
            if ja > 1e-9:
                vender(tk, info, ja, pv)
            if g["cq"] > 1e-9:
                p["qtd"] += g["cq"]
                p["custo"] += g["cv"]
            resto = g["vq"] - ja
            if resto > 1e-9:
                vender(tk, info, resto, pv)
        for tk, x in sem_preco:
            p = pos.setdefault(tk, {"qtd": 0.0, "custo": 0.0})
            info = cl(tk)
            sai = min(x, max(p["qtd"], 0.0))
            custo = sai * (p["custo"] / p["qtd"]) if p["qtd"] else 0.0
            p["qtd"] -= sai
            p["custo"] -= custo
            if p["qtd"] < 1e-9:
                p["qtd"], p["custo"] = 0.0, 0.0
            avisos.append(f"{tk}: venda de {x:g} em {dia[8:10]}/{dia[5:7]}/{dia[:4]} sem preço no histórico e sem cotação do dia na memória "
                          "da bolsa: ficou fora do imposto. Corrija o preço da venda em Compras e vendas.")
            vendas.append({"data": dia, "ticker": tk, "tipo": info["tipo"], "categoria": info["categoria"], "quantidade": x,
                           "valor_venda": 0.0, "custo": round(custo, 2), "resultado": None, "sem_preco": True,
                           "isencao_20k": info["isencao_20k"], "day_trade": False})
        historico_pos.append((dia, {k: dict(v) for k, v in pos.items() if v["qtd"] > 1e-9}))
    if bonus_sem_custo:
        avisos.append("Bonificação sem o custo por ação que a empresa atribui (" + ", ".join(sorted({b["ticker"] for b in bonus_sem_custo}))
                      + "): as ações novas entraram com custo zero e o preço médio ficou baixo, o que aumenta o imposto na venda. "
                        "Informe o custo no card \"Bonificações sem custo\"; ele está no aviso aos acionistas da empresa.")
    return {"vendas": vendas, "posicoes": historico_pos, "avisos": list(dict.fromkeys(avisos)), "classes": cls_cache,
            "bonificacoes_sem_custo": bonus_sem_custo}


def informar_custo_bonificacao(itens: list[dict]) -> dict:
    """Grava o custo por ação das bonificações (ticker, data, custo). Custo zero ou vazio apaga o que estava."""
    from db import agora_iso, conectar
    feitos, erros = [], []
    with conectar() as c:
        for it in itens or []:
            tk = str(it.get("ticker") or "").strip().upper()
            d = str(it.get("data") or "")[:10]
            try:
                date.fromisoformat(d)
                v = float(str(it.get("custo") or "0").replace(",", "."))
            except ValueError:
                erros.append(f"{tk or '?'}: data ou custo inválido.")
                continue
            if not tk or v < 0:
                erros.append(f"{tk or '?'}: custo inválido.")
                continue
            if v == 0:
                c.execute("DELETE FROM custo_bonificacao WHERE ticker = ? AND data = ?", (tk, d))
            else:
                c.execute("INSERT INTO custo_bonificacao (ticker, data, custo_por_acao, atualizado_em) VALUES (?, ?, ?, ?) "
                          "ON CONFLICT(ticker, data) DO UPDATE SET custo_por_acao = excluded.custo_por_acao, atualizado_em = excluded.atualizado_em",
                          (tk, d, v, agora_iso()))
            feitos.append(tk)
    try:
        import lancamentos
        lancamentos._invalidar()
    except Exception:
        pass
    return {"ok": bool(feitos) and not erros, "feitos": feitos, "erros": erros}


def posicao_em(historico_pos: list[tuple[str, dict]], dia: str) -> dict:
    atual: dict = {}
    for d, foto in historico_pos:
        if d > dia:
            break
        atual = foto
    return atual


def apurar(ano: int | None = None, movs: list[dict] | None = None, hoje: date | None = None) -> dict:
    hoje = hoje or date.today()
    movs = _movimentos_completos() if movs is None else movs
    if not movs:
        return {"ok": True, "vazio": True, "meses": [], "anos": [],
                "aviso": "Sem compras e vendas no histórico. Importe o extrato da B3 (Carteira › Compras e vendas › Importar extrato da B3) para apurar o imposto."}
    r = processar(movs)
    anos = sorted({int(v["data"][:4]) for v in r["vendas"]} | {int(m["data"][:4]) for m in movs})
    ano = ano or anos[-1]
    meses_com_venda = sorted({v["data"][:7] for v in r["vendas"]})
    prejuizo = {"comum": 0.0, "day_trade": 0.0, "fii": 0.0}
    prejuizo_no_ano = dict(prejuizo)
    irrf_saldo = 0.0
    acumulado_darf = 0.0
    saida = []
    todos = sorted(set(meses_com_venda) | {f"{ano}-{m:02d}" for m in range(1, 13) if date(ano, m, 1) <= hoje})
    ano_irrf = None
    for mes in todos:
        if int(mes[:4]) != ano_irrf:
            ano_irrf, irrf_saldo = int(mes[:4]), 0.0  # IRRF que sobra não passa de um ano para o outro (vai para a declaração)
        vs = [v for v in r["vendas"] if v["data"][:7] == mes]
        vendas_acoes = sum(v["valor_venda"] for v in vs if v["isencao_20k"] and not v["day_trade"])
        isento_mes = vendas_acoes <= LIMITE_ISENCAO
        res = {"comum": 0.0, "day_trade": 0.0, "fii": 0.0}
        ganho_isento = 0.0
        isento_infra = 0.0
        sem_custo = [v for v in vs if v.get("sem_custo") or v.get("sem_preco")]
        for v in vs:
            if v.get("sem_custo") or v.get("sem_preco"):
                continue
            if v["categoria"] == "isento":
                isento_infra += v["resultado"]
            elif v["day_trade"]:
                res["day_trade"] += v["resultado"]
            elif v["categoria"] == "fii":
                res["fii"] += v["resultado"]
            elif v["isencao_20k"] and isento_mes and v["resultado"] > 0:
                ganho_isento += v["resultado"]  # lucro de ações em mês com vendas até R$ 20 mil: isento
            else:
                res["comum"] += v["resultado"]  # prejuízo de ações conta sempre (pode compensar)
        cats = {}
        ir_mes = 0.0
        for k in ("comum", "day_trade", "fii"):
            antes = prejuizo[k]
            if res[k] > 0:
                usado = min(antes, res[k])
                prejuizo[k] = antes - usado
            else:
                usado = 0.0
                prejuizo[k] = antes - res[k]  # res negativo aumenta o prejuízo
            base = max(0.0, res[k] - usado) if res[k] > 0 else 0.0
            imposto = base * ALIQ[k]
            ir_mes += imposto
            cats[k] = {"resultado": round(res[k], 2), "prejuizo_anterior": round(antes, 2), "compensado": round(usado, 2),
                       "base": round(base, 2), "aliquota_pct": ALIQ[k] * 100, "imposto": round(imposto, 2), "prejuizo_a_compensar": round(prejuizo[k], 2)}
        vendas_swing = sum(v["valor_venda"] for v in vs if not v["day_trade"] and v["categoria"] != "isento")
        irrf_swing = vendas_swing * IRRF_SWING
        if irrf_swing <= 1.0:
            irrf_swing = 0.0  # retenção igual ou menor que R$ 1 é dispensada
        dt_pos = defaultdict(float)
        for v in vs:
            if v["day_trade"] and v["categoria"] != "isento":
                dt_pos[v["data"]] += v["resultado"]
        irrf_dt = sum(max(0.0, x) for x in dt_pos.values()) * IRRF_DT
        irrf_saldo += irrf_swing + irrf_dt
        abatido = min(irrf_saldo, ir_mes)
        irrf_saldo -= abatido
        devido = ir_mes - abatido + acumulado_darf
        venc = vencimento_darf(mes)
        if devido >= DARF_MINIMO:
            darf = {"valor": round(devido, 2), "codigo": CODIGO_DARF, "periodo_apuracao": (date(int(mes[:4]) + (mes[5:7] == "12"), int(mes[5:7]) % 12 + 1, 1) - timedelta(days=1)).isoformat(),
                    "vencimento": venc.isoformat(), "vencido": venc < hoje,
                    "inclui_meses_anteriores": round(acumulado_darf, 2)}
            acumulado_darf = 0.0
        else:
            darf = None
            acumulado_darf = devido
        if int(mes[:4]) <= ano:
            prejuizo_no_ano = dict(prejuizo)  # saldo no fim do ano escolhido (os meses seguintes não entram no card)
        if int(mes[:4]) == ano:
            saida.append({
                "mes": mes, "vendas_acoes_swing": round(vendas_acoes, 2), "isento_20k": isento_mes and vendas_acoes > 0,
                "ganho_isento_acoes": round(ganho_isento, 2), "ganho_isento_fi_infra": round(isento_infra, 2),
                "vendas_total": round(sum(v["valor_venda"] for v in vs), 2),
                "categorias": cats, "ir_bruto": round(ir_mes, 2),
                "irrf": {"swing": round(irrf_swing, 2), "day_trade": round(irrf_dt, 2), "abatido": round(abatido, 2), "saldo_a_compensar": round(irrf_saldo, 2)},
                "incompleto": bool(sem_custo), "vendas_sem_custo": round(sum(v["valor_venda"] for v in sem_custo), 2),
                "darf": darf, "acumulado_para_proximo": round(acumulado_darf, 2) if darf is None and acumulado_darf > 0 else 0.0,
                "operacoes": vs,
            })
    total_darf = sum(m["darf"]["valor"] for m in saida if m["darf"])
    avisos = [m["nota"] for m in movs if m.get("sintetico") and m.get("nota")] + list(r["avisos"])
    avisos.append("Os custos da nota de corretagem (corretagem, emolumentos e taxa de liquidação) não vêm no extrato da B3. Eles entram no "
                  "custo da compra e diminuem o preço da venda, ou seja, reduzem o imposto: o valor aqui é o teto. O IR retido na fonte "
                  "(\"dedo-duro\": 0,005% nas vendas comuns, 1% no day trade) também só aparece na nota e pode ser descontado do DARF. "
                  "Para fechar a declaração, confira com as notas de corretagem e o informe de rendimentos da corretora.")
    if any(v["tipo"] == "unit" for v in r["vendas"]):
        avisos.append("Units foram tratadas sem a isenção de R$ 20 mil (posição conservadora): a Receita não deixa claro e há contadores que consideram isenta.")
    if any(v["tipo"] == "outro" for v in r["vendas"]):
        avisos.append("Há papéis sem classificação conhecida, tratados como operação comum (15%): " +
                      ", ".join(sorted({v['ticker'] for v in r['vendas'] if v['tipo'] == 'outro'})) + ".")
    return {
        "ok": True, "ano": ano, "anos": anos, "meses": saida,
        "resumo": {"darf_total": round(total_darf, 2), "darfs": sum(1 for m in saida if m["darf"]),
                   "abaixo_de_10_guardado": round(saida[-1]["acumulado_para_proximo"], 2) if saida else 0.0,
                   "ganho_isento": round(sum(m["ganho_isento_acoes"] + m["ganho_isento_fi_infra"] for m in saida), 2),
                   "prejuizo_a_compensar": {k: round(v, 2) for k, v in prejuizo_no_ano.items()},
                   "irrf_sobra_para_declaracao": round(saida[-1]["irrf"]["saldo_a_compensar"], 2) if saida else 0.0},
        "avisos": avisos,
        "bonificacoes_sem_custo": r.get("bonificacoes_sem_custo", []),
        "regras": __doc__.split("Regras aplicadas", 1)[1].strip(),
    }


# ------------------------------------------------------------------ declaração anual
def _bens(tipo: str):
    import regras_ir
    return regras_ir.regra(tipo).bens


def _eventos_da_carteira(tk: str) -> list[dict]:
    """Proventos que o app já buscou para os papéis da carteira (tabela proventos), no formato da memória da bolsa.
    Servem enquanto a memória da bolsa ainda não baixou os proventos daquele papel."""
    num = lambda d: int(str(d)[:10].replace("-", "")) if d else None
    try:
        from db import conectar
        with conectar() as c:
            linhas = c.execute("SELECT tipo_evento, data_com, data_ex, data_pagamento, valor_por_ativo, fonte FROM proventos "
                               "WHERE UPPER(ticker) = ? AND status != 'CANCELADO' AND valor_por_ativo > 0 "
                               "AND tipo_evento IN ('dividendo','jcp','rendimento_fii','rendimento')", (tk,)).fetchall()
    except Exception:
        return []
    evs, vistos = [], set()
    for tipo, dcom, dex, dpag, valor, fonte in linhas:
        if not (dex or dcom):
            continue
        chave = (tipo, num(dcom), num(dex), round(float(valor), 8))
        if chave in vistos:
            continue
        vistos.add(chave)
        evs.append({"tipo": "rendimento" if tipo.startswith("rendimento") else tipo, "tipo_original": tipo, "data_com": num(dcom),
                    "data_ex": num(dex) or num(dcom), "data_pagamento": num(dpag), "valor": float(valor),
                    "fonte": "fundamentus" if str(fonte or "").lower().startswith("fundamentus") else str(fonte or "")})
    return evs


def _origens_do_livro() -> dict[str, list[tuple[str, str]]]:
    """Por papel, a data e a observação de cada compra do livro: diz se a posição veio do extrato ou de uma data informada."""
    out: dict[str, list[tuple[str, str]]] = defaultdict(list)
    try:
        from db import conectar
        with conectar() as c:
            for tk, dia, obs in c.execute("SELECT ticker, data, COALESCE(observacao, '') FROM movimentacoes WHERE tipo = 'compra'"):
                out[str(tk).upper()].append((str(dia)[:10], obs))
    except Exception:
        pass
    return out


def _origem(compras: list[tuple[str, str]], data_com: str) -> str:
    """extrato: a posição na data-com vem do extrato da B3; informada: de uma data que a pessoa informou; lancada: de compras digitadas."""
    ate = [obs for dia, obs in compras if dia <= data_com]
    if any(o.startswith("posição inicial") for o in ate):
        return "informada"
    if ate and all(o.startswith("B3") for o in ate):
        return "extrato"
    return "lancada"


def _proventos_do_ano(ano: int, historico_pos: list, tickers: set) -> list[dict]:
    """Proventos pagos no ano (pela data de pagamento), na quantidade que a pessoa tinha na data com."""
    from bolsa_historica import conectar as conectar_bolsa
    out = []
    ini, fim = ano * 10000 + 101, ano * 10000 + 1231
    origens = _origens_do_livro()
    try:
        c = conectar_bolsa()
    except Exception:
        c = None
    try:
        for tk in sorted(tickers):
            evs = []
            if c is not None:
                # a lista já combinada da memória da bolsa, a mesma do card da carteira e da aba Proventos: o Fundamentus
                # manda e o Yahoo entra só onde ele não tem nada (antes do primeiro registro, depois do último, Fiagro)
                combinados = None
                try:
                    import bolsa_ajuste as ba
                    serie = ba.serie(tk, conn=c)
                    if serie.get("ok"):
                        combinados = [{"tipo": e["tipo"], "tipo_original": e.get("tipo_original"), "data_com": e.get("data_com"), "data_ex": e["data_ex"],
                                       "data_pagamento": e.get("data_pagamento"), "valor": float(e["valor"]), "fonte": e.get("fonte") or "",
                                       "pagamento_estimado": bool(e.get("pagamento_estimado"))}
                                      for e in serie.get("eventos") or [] if e.get("tipo") in ("dividendo", "jcp", "rendimento") and e.get("valor")]
                except Exception:
                    combinados = None
                if combinados is not None:
                    evs = combinados
                else:   # papel sem cotação na memória: lê os registros direto
                    try:
                        evs = [dict(zip(("tipo", "tipo_original", "data_com", "data_ex", "data_pagamento", "valor", "fonte"), r)) for r in c.execute(
                            "SELECT tipo, tipo_original, data_com, data_ex, data_pagamento, valor, fonte FROM evento WHERE ticker=? AND tipo IN "
                            "('dividendo','jcp','rendimento') AND valor > 0", (tk,))]
                    except Exception:
                        evs = []
                    if any(e["fonte"] == "fundamentus" for e in evs):
                        evs = [e for e in evs if e["fonte"] == "fundamentus"]  # o Yahoo junta tipos e repete o que já está aqui
            if not evs:   # a memória da bolsa ainda não tem os proventos deste papel: usa os que o app já buscou para a carteira
                evs = _eventos_da_carteira(tk)
                if any(e["fonte"] == "fundamentus" for e in evs):
                    evs = [e for e in evs if e["fonte"] == "fundamentus"]
            for e in evs:
                pag = e["data_pagamento"] or e["data_ex"]
                if not pag or not (ini <= pag <= fim):
                    continue
                dc = e["data_com"] or e["data_ex"] - 1
                dcs = f"{str(dc)[:4]}-{str(dc)[4:6]}-{str(dc)[6:8]}"
                q = posicao_em(historico_pos, dcs).get(tk, {}).get("qtd", 0.0)
                if q <= 0:
                    continue
                bruto = q * e["valor"]
                out.append({"ticker": tk, "tipo": e["tipo"], "data_com": dcs,
                            "pagamento": f"{str(pag)[:4]}-{str(pag)[4:6]}-{str(pag)[6:8]}", "estimado_pagamento": not e["data_pagamento"] or bool(e.get("pagamento_estimado")),
                            "quantidade": q, "valor_por_papel": e["valor"], "bruto": round(bruto, 2), "_bruto": bruto,
                            "tipo_incerto": e["fonte"] != "fundamentus", "origem": _origem(origens.get(tk, []), dcs)})
    finally:
        if c is not None:
            c.close()
    # retenção depois de juntar todos: os 10% sobre dividendos dependem do total do mês na mesma empresa (a mesma regra
    # da aba Proventos e do card da carteira)
    import bolsa_ajuste as ba
    acima = ba.dividendos_acima_do_limite((p["ticker"], p["tipo"], p["pagamento"], p["_bruto"], ba.nao_e_empresa(p["ticker"])) for p in out)
    for p in out:
        aliq = ba.ir_provento(p["ticker"], p["tipo"], p["pagamento"], acima, ba.nao_e_empresa(p["ticker"]))
        b = p.pop("_bruto")
        p["irrf"] = round(b * aliq, 2)
        p["liquido"] = round(b - b * aliq, 2)
        p["ficha"] = _ficha_do_provento(p["ticker"], p["tipo"])
    return out


def _ficha_do_provento(ticker: str, tipo: str) -> str:
    """Onde o provento vai na declaração, pela regra do tipo de papel (regras_ir): dividendo de empresa brasileira é
    isento; JCP é tributação exclusiva; rendimento de FII/Fiagro é isento; dividendo de BDR é rendimento do exterior,
    tributável; ETF e papel sem regra conhecida ficam para conferir no informe (nunca isentos por padrão)."""
    prov = classificar(ticker).get("provento", "confira")
    if prov == "tributavel":
        return "tributavel_exterior"
    if prov == "confira":
        return "conferir"
    if tipo == "jcp":
        return "jcp"
    if tipo == "rendimento" or prov == "rendimento_isento":
        return "rendimento_isento"
    return "dividendo_isento"


def declaracao(ano: int, movs: list[dict] | None = None) -> dict:
    movs = _movimentos_completos() if movs is None else movs
    if not movs:
        return {"ok": True, "vazio": True, "aviso": "Sem livro de movimentações: importe o extrato da B3."}
    r = processar(movs)
    fim_ano, fim_ant = f"{ano}-12-31", f"{ano - 1}-12-31"
    pos_fim, pos_ant = posicao_em(r["posicoes"], fim_ano), posicao_em(r["posicoes"], fim_ant)
    nomes = {}
    try:
        from db import conectar
        with conectar() as c:
            for tk in set(pos_fim) | set(pos_ant):
                x = c.execute("SELECT nome_empresarial, nome_comercial, cnpj FROM mercado_ativos WHERE ticker=?", (tk,)).fetchone()
                nomes[tk] = {"nome": (x[0] or x[1]) if x else "", "cnpj": x[2] if x else ""}
    except Exception:
        pass
    def cnpj_de(tk: str, tipo: str) -> str:
        """CNPJ oficial: companhia pelo cadastro FCA da CVM, fundo pelo informe mensal da CVM."""
        try:
            if tipo in ("fii", "fiagro", "fi_infra", "etf"):
                from fii_cvm import dados_fundo
                d = dados_fundo(tk) or {}
                c = d.get("cnpj") if d.get("ok") else None
            else:
                from demonstracoes import mapa_ticker_cnpj
                c = mapa_ticker_cnpj().get(tk)
        except Exception:
            c = None
        c = re.sub(r"\D", "", c or "")
        return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if len(c) == 14 else ""

    bens = []
    for tk in sorted(set(pos_fim) | set(pos_ant)):
        info = classificar(tk)
        a, b = pos_ant.get(tk, {"qtd": 0, "custo": 0}), pos_fim.get(tk, {"qtd": 0, "custo": 0})
        g = _bens(info["tipo"])
        n = nomes.get(tk, {})
        pm = b["custo"] / b["qtd"] if b["qtd"] else 0
        tipo_txt = {"acao": "ações", "unit": "units", "fii": "cotas do FII", "fiagro": "cotas do Fiagro", "etf": "cotas do ETF",
                    "bdr": "BDRs", "fi_infra": "cotas do FI-Infra", "opcao": "opções"}.get(info["tipo"], "papéis")
        disc = (f"{b['qtd']:g} {tipo_txt} {tk}" + (f" de {n['nome']}" if n.get("nome") else "") +
                ", custo médio de R$ " + f"{pm:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") +
                ". Custódia na B3." if b["qtd"] else f"{tk}: posição zerada em {ano}.")
        bens.append({"ticker": tk, "tipo": info["tipo"], "grupo": g[0] if g else None, "codigo": g[1] if g else None,
                     "codigo_nome": g[2] if g else "Confira o grupo e o código no programa da Receita para este tipo de papel.",
                     "cnpj": cnpj_de(tk, info["tipo"]) or n.get("cnpj") or "", "quantidade": b["qtd"], "situacao_anterior": round(a["custo"], 2),
                     "situacao_atual": round(b["custo"], 2), "discriminacao": disc})
    tickers = {m["ticker"].upper() for m in movs}
    provs = _proventos_do_ano(ano, r["posicoes"], tickers)
    soma = lambda ficha, campo="liquido": round(sum(p[campo] for p in provs if p["ficha"] == ficha), 2)
    ap = apurar(ano, movs)
    ganho_isento = sum(m["ganho_isento_acoes"] for m in ap.get("meses", []))
    infra = sum(m["ganho_isento_fi_infra"] for m in ap.get("meses", []))
    acima_50k = sorted({f"{p['ticker'][:4]} em {p['pagamento'][5:7]}/{p['pagamento'][:4]}" for p in provs if p["tipo"] == "dividendo" and p["irrf"] > 0})
    avisos = []
    if acima_50k:
        avisos.append("Dividendos acima de R$ 50 mil no mês da mesma empresa, de 2026 em diante, têm 10% retidos na fonte sobre o total do mês "
                      "(Lei 15.270/2025), e já estão descontados aqui: " + ", ".join(acima_50k) + ". O valor retido é antecipação do imposto "
                      "mínimo anual; confira no informe de rendimentos da empresa onde ele entra na declaração.")
    if any(p["ficha"] == "tributavel_exterior" for p in provs):
        avisos.append("Dividendo de BDR é rendimento do exterior e é tributável: não entra nos isentos. Confira no informe da corretora "
                      "como declarar e se há imposto a pagar (as regras do IRPF para rendimentos do exterior mudaram com a Lei 14.754/2023).")
    if any(p["ficha"] == "conferir" for p in provs):
        avisos.append("Proventos de " + ", ".join(sorted({p["ticker"] for p in provs if p["ficha"] == "conferir"})) + " (ETF ou papel sem regra "
                      "conhecida) ficaram em \"a conferir\": o tratamento depende do tipo de fundo; veja no informe da administradora.")
    if any(p["tipo_incerto"] for p in provs):
        avisos.append("Alguns proventos vieram de fonte que não separa dividendo de JCP: confira no informe de rendimentos da corretora.")
    if any(p["estimado_pagamento"] for p in provs):
        avisos.append("Alguns proventos não têm data de pagamento publicada pela fonte: foram contados pela data estimada (prazo típico do papel) ou pela data ex.")
    informados = sorted({p["ticker"] for p in provs if p.get("origem") == "informada"})
    if informados:
        avisos.append("Proventos de " + ", ".join(informados) + " foram contados a partir da data que você informou para a posição, sem extrato "
                      "da B3: se houve compras em datas diferentes, importe o extrato para a conta ficar exata.")
    avisos.append("Os valores daqui conferem o informe de rendimentos da corretora e das empresas, que é o documento oficial: em diferença, vale o informe.")
    return {
        "ok": True, "ano": ano, "bens_e_direitos": bens,
        "rendimentos_isentos": {
            "dividendos": soma("dividendo_isento", "bruto"), "dividendos_irrf": soma("dividendo_isento", "irrf"),
            "rendimentos_fii_fiagro": soma("rendimento_isento"),
            "ganho_acoes_ate_20mil": round(ganho_isento, 2), "ganho_fi_infra": round(infra, 2)},
        "tributacao_exclusiva": {"jcp_liquido": soma("jcp"), "jcp_irrf": soma("jcp", "irrf"), "jcp_bruto": soma("jcp", "bruto")},
        # dividendo de BDR: rendimento do exterior, tributável (não vai em isentos); ETF e papel sem regra: confira no informe
        "tributaveis_exterior": {"bdr_dividendos": soma("tributavel_exterior", "bruto"),
                                 "papeis": sorted({p["ticker"] for p in provs if p["ficha"] == "tributavel_exterior"})},
        "a_conferir": {"valor": soma("conferir", "bruto"), "papeis": sorted({p["ticker"] for p in provs if p["ficha"] == "conferir"})},
        "renda_variavel": [{"mes": m["mes"], **{k: m["categorias"][k]["resultado"] for k in ("comum", "day_trade", "fii")},
                            "imposto_pago": m["darf"]["valor"] if m["darf"] else 0.0, "irrf": round(m["irrf"]["swing"] + m["irrf"]["day_trade"], 2)}
                           for m in ap.get("meses", [])],
        "proventos": provs, "avisos": r["avisos"] + avisos,
    }
