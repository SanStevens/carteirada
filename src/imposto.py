"""Imposto de renda do investidor pessoa física: apuração mensal (DARF) e dados para a declaração anual (IRPF).

Base: livro de movimentações (extrato da B3: compras, vendas, bonificações, desdobramentos e grupamentos) e a
memória da bolsa (proventos por tipo, com data com e data de pagamento).

Regras aplicadas (pessoa física, mercado à vista na B3):
- Operações comuns (swing trade): 15% sobre o ganho líquido do mês. Ações (ON/PN) ficam isentas no mês em que
  o total vendido em ações, fora do day trade, não passa de R$ 20.000: o lucro e o prejuízo das ações desse mês se
  compensam primeiro; sobrando lucro, ele é isento; sobrando prejuízo, ele fica para abater lucros tributáveis. A isenção não vale para ETF, BDR, opções,
  FII e Fiagro. Units: tratadas sem isenção (posição conservadora, a Receita não deixa claro).
- Day trade: 20%, com prejuízo compensado só com day trade. É compra e venda do mesmo papel no mesmo dia na MESMA
  corretora: comprar numa e vender noutra no mesmo dia é operação comum (a venda sai do que você já tinha).
- Direito de subscrição recebido da empresa: custo zero; a venda é lucro inteiro, a 15%, sem a isenção.
- Opções (extrato de Negociação): 15% (20% no day trade), sem a isenção. O resultado sai quando a posição fecha: na
  venda do que comprou, na recompra do que lançou ou no vencimento sem exercício (quem comprou perde o prêmio, quem
  lançou ganha). Exercida, a opção não dá resultado: o prêmio entra no custo da ação comprada ou no valor da ação
  vendida (venda coberta exercida soma o prêmio à venda, que segue a regra da ação, com isenção até R$ 20 mil).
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

import regras_ir

ALIQ = {"comum": 0.15, "day_trade": 0.20, "fii": 0.20}
LIMITE_VENDAS_DECLARAR = 40000.0   # IRPF: soma das vendas em bolsa no ano acima disso obriga a declarar
LIMITE_ISENCAO = 20000.0
DARF_MINIMO = 10.0
CODIGO_DARF = "6015"
IRRF_SWING = 0.00005
IRRF_DT = 0.01
ROTULO = {"comum": "Operações comuns (15%)", "day_trade": "Day trade (20%)", "fii": "FII e Fiagro (20%)"}
_OPCAO = re.compile(r"^(?=[A-Z0-9]{0,3}[A-Z])[A-Z0-9]{4}[A-X]\d{1,4}(W\d)?$")


# ------------------------------------------------------------------ classificação do papel
def _registro_b3(tk: str) -> tuple[str, str, str] | None:
    """(codbdi, nome, especificação) do papel no histórico oficial de pregões da B3 (bolsa.db, desde 1986). Guarda
    também os papéis que já saíram da bolsa (fundo incorporado, empresa que fechou o capital). None sem o banco."""
    import os
    import sqlite3
    from bolsa_historica import caminho_banco
    p = caminho_banco()
    if not os.path.exists(p):
        return None
    try:
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            r = c.execute("SELECT codbdi, nome, especificacao FROM ativo_b3 WHERE ticker=?", (tk,)).fetchone()
        finally:
            c.close()
    except sqlite3.Error:
        return None
    return (str(r[0] or ""), (r[1] or "").upper(), (r[2] or "").upper().strip()) if r else None


_FUNDO_INFRA = re.compile(r"INCENTIVAD|\bINFRA", re.I)
_FUNDO_AGRO = re.compile(r"FIAGRO|CADEIAS PRODUTIVAS", re.I)
# ETF pelo nome: a B3 abrevia ("SAFRAIBOVEST", "TRD SPX USD", "META HASH", "BPTEVAETHE"), então vale o emissor ou o índice
_FUNDO_INDICE = re.compile(r"FUNDO DE [IÍ]NDICE|ETF|^(ISHARES?|IT NOW|TREND|TRD |INVESTO)|IBOV|\bSPX\b|S&P|NASDAQ|HASH|ETHE|BITCOIN|"
                           r"\bIMA-?B|IRF-?M|TESOURO", re.I)


def _tipo_pela_b3(reg: tuple[str, str, str], nome_catalogo: str, classe_catalogo: str | None) -> str | None:
    """Tipo do papel pelo código de distribuição (codbdi) da B3, que é como a própria bolsa separa o que negocia.
    None = a B3 não decide sozinha (fica o catálogo). "fundo" = fundo listado de tipo que o app não sabe tributar."""
    codbdi, nome_b3, espec = reg
    nomes = f"{nome_b3} {nome_catalogo}"
    if codbdi in ("02", "05", "06", "07", "08"):        # lote padrão (também em recuperação judicial/extrajudicial)
        if espec.startswith("UNT"):
            return "unit"
        if espec.startswith("DR"):                       # BDR antigo, negociado no lote padrão
            return "bdr"
        return "acao" if re.match(r"(ON|PN)", espec) else None
    if codbdi == "12":
        return "fii"
    if codbdi == "13":
        return "fiagro"
    if codbdi in ("34", "35", "36"):
        return "bdr"
    if codbdi == "22":                                   # bônus de subscrição: não é ação (Cosit 145/2021)
        return "direito"
    if codbdi == "14":                                   # fundos: ETF, FI-Infra, Fiagro, alguns FII e outros
        if nome_b3.startswith("FII ") or ("IMOBILIARIO" in nome_catalogo.upper() and not _FUNDO_AGRO.search(nomes)):
            return "fii"
        if _FUNDO_AGRO.search(nomes):
            return "fiagro"
        if classe_catalogo in ("etf", "fi_infra"):
            return None
        if _FUNDO_INDICE.search(nomes):
            return "etf"
        if _FUNDO_INFRA.search(nomes) and not re.search(r"\bFIP\b|PARTICIPA", nomes):
            return "fi_infra"
        return "fundo"
    return None


def classificar(ticker: str) -> dict:
    """tipo: acao | unit | etf | etf_rf | bdr | direito | opcao | fii | fiagro | fi_infra | outro;
    categoria: comum | fii | isento | retido_fonte (ver regras_ir).

    Fontes, nesta ordem: o catálogo do mercado (papéis listados hoje), conferido com o histórico de pregões da B3,
    que também tem os papéis que já saíram da bolsa; a classe da carteira só entra quando nenhum dos dois conhece o
    papel. O catálogo erra às vezes (já marcou ação como Fiagro e FI-Infra como FII): onde a B3 é clara, vale ela."""
    import regras_ir
    original = ticker.upper().strip()
    tk = regras_ir.base_do_recibo(original) or original   # recibo de subscrição é o papel subscrito (XPML13 → XPML11)
    classe = subtipo = None
    nome = ""
    carteira = None
    try:
        from db import conectar
        with conectar() as c:
            r = c.execute("SELECT classe, subtipo, COALESCE(nome_empresarial, '') || ' ' || COALESCE(nome_comercial, '') "
                          "FROM mercado_ativos WHERE ticker=?", (tk,)).fetchone()
            if not r:
                carteira = c.execute("SELECT classe, COALESCE(nome, '') FROM ativos WHERE ticker=?", (tk,)).fetchone()
        if r:
            classe, subtipo, nome = r[0], (r[1] or "").upper(), r[2] or ""
    except Exception:
        pass
    reg = _registro_b3(tk)
    pela_b3 = _tipo_pela_b3(reg, nome, classe) if reg else None
    if not nome and reg:
        nome = reg[1]
    if classe is None and carteira and not pela_b3:
        # a carteira junta Fiagro e FI-Infra em "fii" e põe papel desconhecido em Ações: só ETF e FII servem de pista
        if carteira[0] in ("etf", "fii"):
            classe, nome = carteira[0], nome or carteira[1]
    misto = False
    if _OPCAO.match(tk):
        tipo = "opcao"
    elif regras_ir.eh_direito_de_subscricao(tk):
        tipo = "direito"
    elif pela_b3 == "fundo":
        tipo = "outro"
    elif pela_b3 == "etf" or (pela_b3 is None and classe == "etf"):
        rf = regras_ir.etf_de_renda_fixa(nome)
        tipo, misto = ("etf_rf" if rf else "etf"), rf is None
    elif pela_b3:
        tipo = pela_b3
    elif classe == "acao_br":
        tipo = "unit" if subtipo == "UNIT" else "acao"
    elif classe == "etf":
        rf = regras_ir.etf_de_renda_fixa(nome)
        tipo, misto = ("etf_rf" if rf else "etf"), rf is None
    elif classe in ("bdr", "fii", "fiagro", "fi_infra"):
        tipo = classe
    elif re.search(r"(32|33|34|35|39)$", tk):
        tipo = "bdr"
    elif re.search(r"[3-8]$", tk):
        tipo = "acao"
    else:
        tipo = "outro"
    rg = regras_ir.regra(tipo)
    return {"ticker": original, "tipo": tipo, "categoria": rg.categoria, "isencao_20k": rg.isencao_20k, "provento": rg.provento,
            "custo_zero_sem_compra": rg.custo_zero_sem_compra, "etf_misto": misto}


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
    """Livro de movimentações e, para o imposto, os negócios com opções (tabela própria, ids negativos para não colidir)."""
    from db import conectar
    with conectar() as c:
        movs = [dict(r) for r in c.execute(
            "SELECT id, ticker, data, tipo, quantidade, preco_unitario, valor_total, COALESCE(instituicao, '') AS instituicao, "
            "COALESCE(custos, 0) AS custos, COALESCE(opcao, '') AS opcao "
            "FROM movimentacoes ORDER BY data, id")]
        try:
            movs += [dict(r) for r in c.execute(
                "SELECT -id - 1000000000 AS id, ticker, data, tipo, quantidade, preco_unitario, quantidade * preco_unitario AS valor_total, "
                "COALESCE(instituicao, '') AS instituicao, COALESCE(custos, 0) AS custos, '' AS opcao, COALESCE(vencimento, '') AS vencimento "
                "FROM opcoes_negocios")]
        except Exception:
            pass
    return movs


def vencimento_da_opcao(ticker: str, primeiro_negocio: str) -> str | None:
    """Vencimento pela letra da série (A/M janeiro ... L/X dezembro), no primeiro mês com essa letra a partir do primeiro
    negócio: terceira sexta-feira do mês (terceira segunda até abril de 2021), ou o pregão antes dela. Só quando o
    extrato não traz a coluna Prazo/Vencimento."""
    m = re.match(r"^[A-Z0-9]{4}([A-X])", ticker or "")
    if not m or not primeiro_negocio:
        return None
    mes = (ord(m.group(1)) - ord("A")) % 12 + 1
    d0 = date.fromisoformat(primeiro_negocio[:10])
    ano = d0.year + (mes < d0.month)
    for _ in range(2):
        dia_semana = 4 if (ano, mes) >= (2021, 5) else 0
        d = date(ano, mes, 1)
        d += timedelta(days=(dia_semana - d.weekday()) % 7 + 14)
        from opcoes import dia_util
        while not dia_util(d):
            d -= timedelta(days=1)
        if d >= d0:
            return d.isoformat()
        ano += 1
    return None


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

    def br(d: str) -> str:
        return f"{d[8:10]}/{d[5:7]}/{d[:4]}"

    def expirar(antes_de: str) -> None:
        """Opção que passou do vencimento sem ser exercida vira pó: quem comprou perde o prêmio pago, quem lançou ganha o
        prêmio recebido, no dia do vencimento (é quando a Receita apura)."""
        for tk, p in pos.items():
            venc = p.get("venc")
            if not venc or venc >= antes_de or abs(p["qtd"]) < 1e-9 or not _OPCAO.match(tk):
                continue
            info, q = cl(tk), abs(p["qtd"])
            if p["qtd"] > 0:
                reg = {"valor_venda": 0.0, "custo": round(p["custo"], 2), "resultado": round(-p["custo"], 2)}
                avisos.append(f"{tk}: {q:g} opções venceram sem exercício em {br(venc)}: o prêmio pago, R$ {p['custo']:.2f}, virou prejuízo.")
            else:
                reg = {"valor_venda": round(-p["custo"], 2), "custo": 0.0, "resultado": round(-p["custo"], 2)}
                avisos.append(f"{tk}: {q:g} opções lançadas venceram sem exercício em {br(venc)}: o prêmio recebido, R$ {-p['custo']:.2f}, virou lucro.")
            vendas.append({"data": venc, "ticker": tk, "tipo": info["tipo"], "categoria": info["categoria"], "quantidade": q, **reg,
                           "isencao_20k": False, "day_trade": False, "evento_opcao": True, "vencida": True})
            p["qtd"], p["custo"] = 0.0, 0.0

    def exercicio(m: dict, valor: float, dia: str) -> float:
        """Ação comprada ou vendida no exercício: o prêmio da opção entra no custo da compra ou no valor da venda (titular
        de compra: custo = exercício + prêmio pago; lançador coberto: venda = exercício + prêmio recebido; titular de venda:
        venda = exercício − prêmio pago; lançador de venda: custo = exercício − prêmio recebido). A opção sai sem resultado."""
        cod, tipo, x = m["opcao"].upper(), m["tipo"], float(m["quantidade"] or 0)
        cands = [cod] if not cod.startswith("*") else sorted(t for t in pos if _OPCAO.match(t) and t[:4] == cod[1:5])

        def serve(t: str) -> bool:
            p0 = pos.get(t)
            if not p0 or abs(p0["qtd"]) < 1e-9:
                return False
            call, comprado = t[4] <= "L", p0["qtd"] > 0
            return (tipo == "compra") == (call == comprado)
        t = next((c for c in cands if serve(c)), None)
        if not t:
            avisos.append(f"{m['ticker'].upper()}: exercício de opção em {br(dia)} sem a opção no livro ({cod.lstrip('*')}): o prêmio não entrou "
                          "no custo. Importe o extrato de Negociação do período em que a opção foi negociada.")
            return valor
        p0 = pos[t]
        q = min(x, abs(p0["qtd"]))
        premio = abs(p0["custo"]) / abs(p0["qtd"]) * q
        comprado = p0["qtd"] > 0
        ajuste = premio if comprado == (tipo == "compra") else -premio
        fatia = q / abs(p0["qtd"])
        p0["custo"] -= p0["custo"] * fatia
        p0["qtd"] -= p0["qtd"] * fatia
        if abs(p0["qtd"]) < 1e-9:
            p0["qtd"], p0["custo"] = 0.0, 0.0
        avisos.append(f"{m['ticker'].upper()}: {tipo} de {q:g} pelo exercício de {t} em {br(dia)}: o prêmio de R$ {premio:.2f} "
                      + ("entrou no custo das ações." if tipo == "compra" and ajuste > 0 else "saiu do custo das ações." if tipo == "compra"
                         else "entrou no valor da venda." if ajuste > 0 else "saiu do valor da venda."))
        return max(0.0, valor + ajuste)

    for dia, lista in por_dia.items():
        expirar(dia)
        venc_hoje = {m["ticker"].upper(): (m.get("vencimento") or vencimento_da_opcao(m["ticker"].upper(), dia) or "")[:10]
                     for m in lista if _OPCAO.match(m["ticker"].upper()) and m["tipo"] in ("compra", "venda")}
        # eventos de quantidade primeiro (valem para o dia todo). Incorporação ou troca de código: o custo das ações que
        # saem passa inteiro para as que entram, sem venda e sem imposto (só muda o papel e a quantidade)
        pote_incorp, entradas_incorp = 0.0, sum(float(m["quantidade"] or 0) for m in lista if m["tipo"] == "incorporacao_entrada")
        for m in sorted(lista, key=lambda m: m["tipo"] != "incorporacao_saida"):
            tk, t, x = m["ticker"].upper(), m["tipo"], float(m["quantidade"] or 0)
            p = pos.setdefault(tk, {"qtd": 0.0, "custo": 0.0})
            if t == "incorporacao_saida" and x > 0:
                fatia = min(1.0, x / p["qtd"]) if p["qtd"] > 1e-9 else 0.0
                pote_incorp += p["custo"] * fatia
                p["custo"] -= p["custo"] * fatia
                p["qtd"] = max(0.0, p["qtd"] - x)
                if fatia == 0.0:
                    avisos.append(f"{tk}: saída por incorporação em {dia[8:10]}/{dia[5:7]}/{dia[:4]} sem posição no histórico; confira o extrato.")
            elif t == "incorporacao_entrada" and x > 0:
                recebe = pote_incorp * (x / entradas_incorp) if entradas_incorp else 0.0
                p["qtd"] += x
                p["custo"] += recebe
                if recebe == 0:
                    avisos.append(f"{tk}: entrada por incorporação em {dia[8:10]}/{dia[5:7]}/{dia[:4]} sem o papel de origem no histórico: "
                                  "entrou com custo zero. Importe o extrato desde a compra do papel antigo.")
            elif t == "desdobramento" and x > 0:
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
        linhas_dia: list[tuple] = []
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
            # custos da nota (corretagem, emolumentos, liquidação): somam no custo da compra e saem do valor da venda
            custos = float(m.get("custos") or 0)
            valor = valor + custos if m["tipo"] == "compra" else max(0.0, valor - custos)
            if m.get("opcao"):
                valor = exercicio(m, valor, dia)
            linhas_dia.append((m["ticker"].upper(), m.get("instituicao") or "", m["tipo"], x, valor))
        # a mesma corretora com nomes diferentes ("XP" digitado, "XP INVESTIMENTOS CCTVM S/A" do extrato) é uma só;
        # linha sem corretora vai para a única corretora do dia naquele papel
        misturou: set[str] = set()
        for tk0 in {ln[0] for ln in linhas_dia}:
            nomes = [ln[1] for ln in linhas_dia if ln[0] == tk0]
            grupo, ambiguo = regras_ir.agrupar_corretoras(nomes)
            if any(not regras_ir.chave_corretora(n) for n in nomes) and any(regras_ir.chave_corretora(n) for n in nomes):
                misturou.add(tk0)
            if ambiguo:
                avisos.append(f"{tk0}: em {dia[8:10]}/{dia[5:7]}/{dia[:4]} há operação sem corretora e operações em mais de uma corretora. "
                              "Sem saber onde ela foi feita, a conta não separa o day trade; informe a corretora em Compras e vendas.")
            for t0, n0, tp0, x0, v0 in (ln for ln in linhas_dia if ln[0] == tk0):
                d = dia_tk[(tk0, grupo[n0])]
                if tp0 == "compra":
                    d["cq"] += x0; d["cv"] += v0
                else:
                    d["vq"] += x0; d["vv"] += v0
        sobras: dict[str, dict] = defaultdict(lambda: {"cq": 0.0, "cv": 0.0, "vq": 0.0, "vv": 0.0})
        for (tk, _corretora), d in dia_tk.items():
            info = cl(tk)
            pc = d["cv"] / d["cq"] if d["cq"] else 0.0
            pv = d["vv"] / d["vq"] if d["vq"] else 0.0
            dt = min(d["cq"], d["vq"])
            if dt > 0 and tk in misturou:
                avisos.append(f"{tk}: day trade em {dia[8:10]}/{dia[5:7]}/{dia[:4]} juntou operação sem corretora com a corretora do dia. "
                              "Se foi em outra corretora, informe em Compras e vendas: aí é operação comum.")
            if dt > 0:
                vendas.append({"data": dia, "ticker": tk, "tipo": info["tipo"], "categoria": info["categoria"] if info["categoria"] in ("isento", "retido_fonte") else "day_trade",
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
            if falta and info["tipo"] == "opcao":
                # lançamento: vender a opção sem ter é abrir posição vendida. O resultado sai quando ela é recomprada, exercida
                # ou vence; a venda entra agora no total vendido do mês (IRRF e obrigatoriedade), com resultado zero
                p["qtd"] -= falta
                p["custo"] -= falta * pv
                vendas.append({"data": dia, "ticker": tk, "tipo": info["tipo"], "categoria": info["categoria"], "quantidade": falta,
                               "valor_venda": round(falta * pv, 2), "custo": round(falta * pv, 2), "resultado": 0.0,
                               "isencao_20k": False, "day_trade": False, "abertura_lancador": True})
            elif falta and info.get("custo_zero_sem_compra"):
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
            cq, cv = g["cq"], g["cv"]
            if cq > 1e-9 and info["tipo"] == "opcao" and p["qtd"] < -1e-9:
                # recompra do que foi lançado: o resultado é o prêmio recebido menos o que pagou para zerar
                cobre = min(cq, -p["qtd"])
                pu, premio_u = cv / cq, p["custo"] / p["qtd"]
                vendas.append({"data": dia, "ticker": tk, "tipo": info["tipo"], "categoria": info["categoria"], "quantidade": cobre,
                               "valor_venda": round(cobre * premio_u, 2), "custo": round(cobre * pu, 2),
                               "resultado": round(cobre * (premio_u - pu), 2), "isencao_20k": False, "day_trade": False, "evento_opcao": True})
                p["custo"] -= p["custo"] * cobre / -p["qtd"]
                p["qtd"] += cobre
                if abs(p["qtd"]) < 1e-9:
                    p["qtd"], p["custo"] = 0.0, 0.0
                cq, cv = cq - cobre, cv - cobre * pu
            if cq > 1e-9:
                p["qtd"] += cq
                p["custo"] += cv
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
        for tk, venc in venc_hoje.items():
            if tk in pos and abs(pos[tk]["qtd"]) > 1e-9 and venc:
                pos[tk]["venc"] = venc
        historico_pos.append((dia, {k: dict(v) for k, v in pos.items() if v["qtd"] > 1e-9}))
    expirar(date.today().isoformat())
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


def acrescimos_darf(principal: float, vencimento: date, pagamento: date) -> dict:
    """DARF pago depois do vencimento (Lei 9.430/1996, art. 61): multa de 0,33% por dia de atraso, contada do dia
    seguinte ao vencimento, até 20%; juros = soma das Selic mensais do mês seguinte ao vencimento até o mês anterior ao
    pagamento, mais 1% no mês do pagamento. Conta para pagar no dia `pagamento`; o Sicalc da Receita confirma."""
    dias = max(0, (pagamento - vencimento).days)
    multa_pct = min(0.33 * dias, 20.0)
    meses = []
    a, m = vencimento.year, vencimento.month
    while True:
        m += 1
        if m > 12:
            a, m = a + 1, 1
        if (a, m) >= (pagamento.year, pagamento.month):
            break
        meses.append(f"{a}-{m:02d}")
    try:
        import bolsa_historica as bh
        import bolsa_indicadores as bi
        with bh.conectar() as c:
            selic, estimado = bi.selic_dos_meses(c, meses)
    except Exception:
        selic, estimado = 0.0, bool(meses)
    juros_pct = (selic + (1.0 if (pagamento.year, pagamento.month) > (vencimento.year, vencimento.month) else 0.0))
    multa, juros = principal * multa_pct / 100, principal * juros_pct / 100
    return {"pagando_em": pagamento.isoformat(), "dias": dias, "multa_pct": round(multa_pct, 2), "multa": round(multa, 2),
            "juros_pct": round(juros_pct, 2), "juros": round(juros, 2), "total": round(principal + multa + juros, 2),
            "juros_estimado": estimado}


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
        retido_fonte = 0.0   # ETF de renda fixa: a administradora retém o IR na venda; não entra no DARF
        sem_custo = [v for v in vs if v.get("sem_custo") or v.get("sem_preco")]
        acoes_mes = 0.0   # ganho líquido do mês nas ações com isenção: lucro e prejuízo do mesmo mês se compensam antes
        for v in vs:
            if v.get("sem_custo") or v.get("sem_preco"):
                continue
            if v["categoria"] == "isento":
                isento_infra += v["resultado"]
            elif v["categoria"] == "retido_fonte":
                retido_fonte += v["resultado"]
            elif v["day_trade"]:
                res["day_trade"] += v["resultado"]
            elif v["categoria"] == "fii":
                res["fii"] += v["resultado"]
            elif v["isencao_20k"] and isento_mes:
                acoes_mes += v["resultado"]
            else:
                res["comum"] += v["resultado"]
        # mês com vendas de ações até R$ 20 mil: o ganho LÍQUIDO do mês é isento; se o mês fechou no prejuízo, ele fica
        # guardado para abater lucro tributável depois (não dá para isentar o lucro de uma ação e guardar o prejuízo de outra)
        if acoes_mes > 0:
            ganho_isento += acoes_mes
        else:
            res["comum"] += acoes_mes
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
        # recompra e vencimento de opção não são venda (a venda do lançador já entrou no dia em que ele lançou)
        vendas_swing = sum(v["valor_venda"] for v in vs if not v["day_trade"] and v["categoria"] not in ("isento", "retido_fonte")
                           and not v.get("evento_opcao"))
        irrf_swing = vendas_swing * IRRF_SWING
        if irrf_swing <= 1.0:
            irrf_swing = 0.0  # retenção igual ou menor que R$ 1 é dispensada
        dt_pos = defaultdict(float)
        for v in vs:
            if v["day_trade"] and v["categoria"] not in ("isento", "retido_fonte"):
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
            if venc < hoje:
                darf["atraso"] = acrescimos_darf(devido, venc, hoje)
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
                "resultado_retido_na_fonte": round(retido_fonte, 2),
                "vendas_total": round(sum(v["valor_venda"] for v in vs if not v.get("evento_opcao")), 2),
                "categorias": cats, "ir_bruto": round(ir_mes, 2),
                "irrf": {"swing": round(irrf_swing, 2), "day_trade": round(irrf_dt, 2), "abatido": round(abatido, 2), "saldo_a_compensar": round(irrf_saldo, 2)},
                "incompleto": bool(sem_custo), "vendas_sem_custo": round(sum(v["valor_venda"] for v in sem_custo), 2),
                "darf": darf, "acumulado_para_proximo": round(acumulado_darf, 2) if darf is None and acumulado_darf > 0 else 0.0,
                "operacoes": vs,
            })
    total_darf = sum(m["darf"]["valor"] for m in saida if m["darf"])
    avisos = [m["nota"] for m in movs if m.get("sintetico") and m.get("nota")] + list(r["avisos"])
    sem_taxa = sum(1 for m in movs if m["tipo"] in ("compra", "venda") and not m.get("sintetico") and not float(m.get("custos") or 0))
    if sem_taxa:
        avisos.append(f"{sem_taxa} compra{'s' if sem_taxa > 1 else ''} e venda{'s' if sem_taxa > 1 else ''} sem os custos da nota de corretagem "
                      "(corretagem, emolumentos e taxa de liquidação): o extrato da B3 não traz esses valores. Eles entram no custo da compra e "
                      "diminuem o valor da venda, ou seja, reduzem o imposto: sem eles, o valor aqui é o teto. Informe os custos de cada nota "
                      "em Compras e vendas (campo \"Custos da nota\"). O IR retido na fonte (\"dedo-duro\") é calculado pela regra e confere com a nota.")
    if any(v["tipo"] == "unit" for v in r["vendas"]):
        avisos.append("Units foram tratadas sem a isenção de R$ 20 mil (posição conservadora): a Receita não deixa claro e há contadores que consideram isenta.")
    if any(v["tipo"] == "outro" for v in r["vendas"]):
        avisos.append("O app não conseguiu identificar o tipo destes papéis: " +
                      ", ".join(sorted({v['ticker'] for v in r['vendas'] if v['tipo'] == 'outro'})) +
                      ". A venda foi calculada como operação comum (15%), mas o imposto muda com o tipo: FII e Fiagro pagam 20%, "
                      "FI-Infra é isento e ETF de renda fixa tem o IR retido na fonte. Confira o tipo de cada um no informe da "
                      "corretora antes de declarar.")
    return {
        "ok": True, "ano": ano, "anos": anos, "meses": saida,
        "resumo": {"darf_total": round(total_darf, 2), "darfs": sum(1 for m in saida if m["darf"]),
                   "darf_total_hoje": round(sum((m["darf"].get("atraso") or {}).get("total", m["darf"]["valor"]) for m in saida if m["darf"]), 2),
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


def _dia_util_anterior(ymd: int) -> int:
    """Data com que a fonte não publicou: o pregão anterior à data ex (20250303 → 20250228; 20260102 → 20251230)."""
    from opcoes import dia_util
    s = str(ymd)
    d = date(int(s[:4]), int(s[4:6]), int(s[6:8])) - timedelta(days=1)
    while not dia_util(d):
        d -= timedelta(days=1)
    return int(d.strftime("%Y%m%d"))


def _proventos_do_ano(ano: int, historico_pos: list, tickers: set) -> list[dict]:
    """Proventos do ano, na quantidade que a pessoa tinha na data com: dividendo e rendimento pela data de pagamento,
    JCP pela data do crédito (data com), como no informe de rendimentos da empresa."""
    from bolsa_historica import conectar as conectar_bolsa
    out = []
    de_outro_ano: list[dict] = []   # JCP creditado no ano anterior e pago neste: já foi declarado lá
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
                dc = e["data_com"] or (_dia_util_anterior(e["data_ex"]) if e["data_ex"] else None)
                if not pag or not dc:
                    continue
                # JCP é do ano em que a empresa creditou (data com): creditado e não pago em 31/12 também vai em Bens e
                # Direitos (grupo 99, código 07). Dividendo e rendimento são do ano em que caíram na conta.
                if e["tipo"] == "jcp":
                    if not (ini <= int(dc) <= fim):
                        if int(dc) < ini and ini <= pag <= fim:
                            de_outro_ano.append({"ticker": tk, "pagamento": f"{str(pag)[:4]}-{str(pag)[4:6]}-{str(pag)[6:8]}"})
                        continue
                elif not (ini <= pag <= fim):
                    continue
                dcs = f"{str(dc)[:4]}-{str(dc)[4:6]}-{str(dc)[6:8]}"
                q = posicao_em(historico_pos, dcs).get(tk, {}).get("qtd", 0.0)
                if q <= 0:
                    continue
                bruto = q * e["valor"]
                out.append({"ticker": tk, "tipo": e["tipo"], "data_com": dcs,
                            "pagamento": f"{str(pag)[:4]}-{str(pag)[4:6]}-{str(pag)[6:8]}", "estimado_pagamento": not e["data_pagamento"] or bool(e.get("pagamento_estimado")),
                            "quantidade": q, "valor_por_papel": e["valor"], "bruto": round(bruto, 2), "_bruto": bruto,
                            "tipo_incerto": e["fonte"] != "fundamentus", "origem": _origem(origens.get(tk, []), dcs),
                            "a_receber_31_12": e["tipo"] == "jcp" and pag > fim})
    finally:
        if c is not None:
            c.close()
    out = _conferir_com_extrato(out, ano, tickers, de_outro_ano)
    # retenção depois de juntar todos: os 10% sobre dividendos dependem do total do mês na mesma empresa (a mesma regra
    # da aba Proventos e do card da carteira)
    import bolsa_ajuste as ba
    acima = ba.dividendos_acima_do_limite((p["ticker"], p["tipo"], p["pagamento"], p["_bruto"], ba.nao_e_empresa(p["ticker"]), p["data_com"])
                                          for p in out)
    for p in out:
        aliq = ba.ir_provento(p["ticker"], p["tipo"], p["pagamento"], acima, ba.nao_e_empresa(p["ticker"]), credito=p["data_com"])
        b = p.pop("_bruto")
        p["irrf"] = round(b * aliq, 2)
        p["liquido"] = round(b - b * aliq, 2)
        p["ficha"] = _ficha_do_provento(p["ticker"], p["tipo"])
    return out


def _proventos_do_extrato(tickers: set) -> dict[str, list[dict]]:
    """Créditos de provento do extrato de Movimentação, somados por papel, dia e tipo (a mesma ação em duas corretoras
    vira um pagamento só)."""
    try:
        from db import conectar
        with conectar() as c:
            linhas = c.execute("SELECT ticker, data, tipo, SUM(quantidade), MAX(valor_unitario), SUM(valor) FROM proventos_extrato "
                               "GROUP BY ticker, data, tipo").fetchall()
    except Exception:
        return {}
    out: dict[str, list[dict]] = {}
    for tk, d, t, q, vu, v in linhas:
        if tk in tickers:
            out.setdefault(tk, []).append({"data": d, "tipo": t, "quantidade": float(q or 0), "valor_unitario": float(vu or 0), "valor": float(v or 0)})
    return out


def _conferir_com_extrato(out: list[dict], ano: int, tickers: set, de_outro_ano: list[dict] | None = None) -> list[dict]:
    """O extrato de Movimentação diz o que caiu na conta; a memória da bolsa é estimativa. Pagamento achado nos dois
    (mesmo papel e tipo, até 7 dias de diferença) fica com o valor do extrato; o que só o extrato tem entra; o que só a
    memória tem fica, marcado, quando o extrato cobre aquele período (a pessoa confere)."""
    ext = _proventos_do_extrato(tickers)
    if not ext:
        return out
    import bolsa_ajuste as ba
    from datetime import date as _d
    usados: set[tuple] = set()
    compat = {"jcp": ("jcp",), "dividendo": ("dividendo", "rendimento"), "rendimento": ("rendimento", "dividendo")}
    for p in out:
        cands = [(i, e) for i, e in enumerate(ext.get(p["ticker"], [])) if (p["ticker"], i) not in usados
                 and e["tipo"] in compat.get(p["tipo"], (p["tipo"],)) and abs((_d.fromisoformat(e["data"]) - _d.fromisoformat(p["pagamento"])).days) <= 7]
        if not cands:
            datas = [e["data"] for e in ext.get(p["ticker"], [])]
            p["fora_do_extrato"] = bool(datas) and min(datas) <= p["pagamento"] <= max(datas)
            continue
        i, e = min(cands, key=lambda x: abs((_d.fromisoformat(x[1]["data"]) - _d.fromisoformat(p["pagamento"])).days))
        usados.add((p["ticker"], i))
        bruto = _bruto_do_extrato(e, p["ticker"], p["data_com"])
        p["memoria_bruto"], p["conferido_extrato"] = p["bruto"], True
        p["bruto"], p["_bruto"] = round(bruto, 2), bruto
        if e["quantidade"]:
            p["quantidade"] = e["quantidade"]
        if e["valor_unitario"]:
            p["valor_por_papel"] = e["valor_unitario"]
    # JCP creditado no ano anterior e pago neste: o crédito do extrato é dele, e ele já entrou na declaração do ano do
    # crédito. Sem isso o mesmo JCP entraria de novo aqui como "só no extrato".
    for j in de_outro_ano or []:
        cands = [i for i, e in enumerate(ext.get(j["ticker"], [])) if (j["ticker"], i) not in usados and e["tipo"] == "jcp"
                 and abs((_d.fromisoformat(e["data"]) - _d.fromisoformat(j["pagamento"])).days) <= 7]
        if cands:
            usados.add((j["ticker"], cands[0]))
    for tk, lst in ext.items():   # pago, mas a memória da bolsa não tem: entra pelo extrato
        for i, e in enumerate(lst):
            if (tk, i) in usados or not (f"{ano}-01-01" <= e["data"] <= f"{ano}-12-31"):
                continue
            bruto = _bruto_do_extrato(e, tk, e["data"])
            out.append({"ticker": tk, "tipo": e["tipo"], "data_com": e["data"], "pagamento": e["data"], "estimado_pagamento": False,
                        "quantidade": e["quantidade"], "valor_por_papel": e["valor_unitario"], "bruto": round(bruto, 2), "_bruto": bruto,
                        "tipo_incerto": False, "origem": "extrato", "conferido_extrato": True, "so_no_extrato": True,
                        "a_receber_31_12": False})
    return out


def _bruto_do_extrato(e: dict, ticker: str, credito: str) -> float:
    """Valor bruto de um crédito do extrato. O extrato traz o que caiu na conta: no JCP (e no dividendo acima de
    R$ 50 mil no mês), já sem o IR; quantidade × valor por papel dá o bruto quando vem preenchido."""
    import bolsa_ajuste as ba
    return ba.bruto_do_credito(e["valor"], e["quantidade"], e["valor_unitario"], e["tipo"], e["data"], credito)


def _bens_renda_fixa(ano: int) -> list[dict]:
    """Renda fixa da carteira em Bens e Direitos, pelo valor aplicado (custo) em 31/12: o aplicado de hoje refeito com
    os aportes e resgates lançados depois de cada data. Título vencido antes de 31/12 entra zerado."""
    import regras_ir
    try:
        from db import conectar
        with conectar() as c:
            ativos = [dict(x) for x in c.execute("SELECT ticker, nome, quantidade, preco_medio, indexador, taxa_anual, data_aplicacao, "
                                                  "data_vencimento, criado_em FROM ativos WHERE classe = 'renda_fixa' AND COALESCE(exemplo, 0) = 0")]
            movs = [dict(x) for x in c.execute("SELECT ticker, data, tipo, preco_unitario FROM movimentacoes WHERE tipo IN ('aporte', 'resgate')")]
    except Exception:
        return []
    out = []
    for a in ativos:
        hoje_aplicado = float(a["quantidade"] or 0) * float(a["preco_medio"] or 0)
        meus = [m for m in movs if m["ticker"] == a["ticker"]]
        def aplicado_em(dia: str) -> float:
            depois = sum((float(m["preco_unitario"] or 0) if m["tipo"] == "aporte" else -float(m["preco_unitario"] or 0))
                         for m in meus if m["data"][:10] > dia)
            inicio = (a["data_aplicacao"] or a["criado_em"] or "")[:10]
            if inicio and inicio > dia:
                return 0.0
            if a["data_vencimento"] and str(a["data_vencimento"])[:10] <= dia:
                return 0.0
            return max(0.0, hoje_aplicado - depois)
        atual, anterior = aplicado_em(f"{ano}-12-31"), aplicado_em(f"{ano - 1}-12-31")
        if not atual and not anterior:
            continue
        g = regras_ir.bens_renda_fixa(f"{a['ticker']} {a['nome'] or ''}")
        partes = [a["nome"] or a["ticker"]]
        if a["indexador"]:
            partes.append(f"indexador {a['indexador']}" + (f" {float(a['taxa_anual']):g}%" if a["taxa_anual"] else ""))
        if a["data_aplicacao"]:
            partes.append(f"aplicado em {_br_data(str(a['data_aplicacao'])[:10])}")
        if a["data_vencimento"]:
            partes.append(f"vencimento em {_br_data(str(a['data_vencimento'])[:10])}")
        out.append({"ticker": a["ticker"], "tipo": "renda_fixa", "grupo": g[0], "codigo": g[1], "codigo_nome": g[2], "cnpj": "",
                    "quantidade": float(a["quantidade"] or 0), "situacao_anterior": round(anterior, 2), "situacao_atual": round(atual, 2),
                    "discriminacao": ", ".join(partes) + ". Valor aplicado (custo); o CNPJ da instituição emissora está no informe do banco.",
                    "sem_data_aplicacao": not a["data_aplicacao"]})
    return out


def _br_data(d: str) -> str:
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if d and len(d) >= 10 else ""


def _ficha_do_provento(ticker: str, tipo: str) -> str:
    """Onde o provento vai na declaração, pela regra do tipo de papel (regras_ir): dividendo de empresa brasileira é
    isento; JCP é tributação exclusiva; rendimento de FII/Fiagro é isento; dividendo de BDR é rendimento do exterior,
    tributável; ETF e papel sem regra conhecida ficam para conferir no informe (nunca isentos por padrão)."""
    prov = classificar(ticker).get("provento", "confira")
    if prov == "tributavel":
        return "tributavel_exterior"
    if prov == "confira":
        return "conferir"
    if prov == "exclusiva_fonte":
        return "exclusiva_fonte"
    if tipo == "jcp":
        return "jcp"
    if tipo == "rendimento" or prov == "rendimento_isento":
        return "rendimento_isento"
    return "dividendo_isento"


def declaracao(ano: int, movs: list[dict] | None = None) -> dict:
    movs = _movimentos_completos() if movs is None else movs
    if not movs and not _bens_renda_fixa(ano):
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
            if tipo in ("fii", "fiagro", "fi_infra", "etf", "etf_rf"):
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

    corretoras_tk: dict[str, list[str]] = {}
    for m in movs:   # onde o papel está custodiado: as corretoras das compras, na ordem em que apareceram
        nome = regras_ir.nome_corretora(m.get("instituicao"))
        if nome and m["tipo"] == "compra" and m["data"][:10] <= fim_ano:
            lst = corretoras_tk.setdefault(m["ticker"].upper(), [])
            if nome not in lst:
                lst.append(nome)
    bens = []
    for tk in sorted(set(pos_fim) | set(pos_ant)):
        info = classificar(tk)
        a, b = pos_ant.get(tk, {"qtd": 0, "custo": 0}), pos_fim.get(tk, {"qtd": 0, "custo": 0})
        g = _bens(info["tipo"])
        n = nomes.get(tk, {})
        pm = b["custo"] / b["qtd"] if b["qtd"] else 0
        tipo_txt = {"acao": "ações", "unit": "units", "fii": "cotas do FII", "fiagro": "cotas do Fiagro", "etf": "cotas do ETF", "etf_rf": "cotas do ETF de renda fixa",
                    "bdr": "BDRs", "fi_infra": "cotas do FI-Infra", "opcao": "opções"}.get(info["tipo"], "papéis")
        disc = (f"{b['qtd']:g} {tipo_txt} {tk}" + (f" de {n['nome']}" if n.get("nome") else "") +
                ", custo médio de R$ " + f"{pm:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") +
                ". Custódia na B3" + (f", corretora {' / '.join(corretoras_tk[tk])}" if corretoras_tk.get(tk) else "") + "."
                if b["qtd"] else f"{tk}: posição zerada em {ano}.")
        bens.append({"ticker": tk, "tipo": info["tipo"], "grupo": g[0] if g else None, "codigo": g[1] if g else None,
                     "codigo_nome": g[2] if g else "Confira o grupo e o código no programa da Receita para este tipo de papel.",
                     "cnpj": cnpj_de(tk, info["tipo"]) or n.get("cnpj") or "", "quantidade": b["qtd"], "situacao_anterior": round(a["custo"], 2),
                     "situacao_atual": round(b["custo"], 2), "discriminacao": disc})
    bens += _bens_renda_fixa(ano)
    tickers = {m["ticker"].upper() for m in movs if m["tipo"] not in ("aporte", "resgate")}
    provs = _proventos_do_ano(ano, r["posicoes"], tickers)
    # JCP creditado e ainda não pago em 31/12: Bens e Direitos, grupo 99, código 07 (sai no ano em que for pago)
    jcp_ant: dict[str, float] = {}
    try:
        for p in _proventos_do_ano(ano - 1, r["posicoes"], tickers):
            if p.get("a_receber_31_12"):
                jcp_ant[p["ticker"]] = jcp_ant.get(p["ticker"], 0.0) + p["liquido"]
    except Exception:
        pass
    jcp_agora: dict[str, list] = {}
    for p in provs:
        if p.get("a_receber_31_12"):
            jcp_agora.setdefault(p["ticker"], []).append(p)
    for tk in sorted(set(jcp_agora) | set(jcp_ant)):
        atual = round(sum(p["liquido"] for p in jcp_agora.get(tk, [])), 2)
        anterior = round(jcp_ant.get(tk, 0.0), 2)
        n = nomes.get(tk) or {}
        quando = ", ".join(sorted({_br_data(p["pagamento"]) for p in jcp_agora.get(tk, [])}))
        bens.append({"ticker": tk, "tipo": "jcp_a_receber", "grupo": "99", "codigo": "07",
                     "codigo_nome": "Juros sobre capital próprio creditados, mas não pagos",
                     "cnpj": n.get("cnpj") or cnpj_de(tk, "acao") or "", "quantidade": 0, "situacao_anterior": anterior, "situacao_atual": atual,
                     "discriminacao": (f"JCP de {tk}" + (f" ({n['nome']})" if n.get("nome") else "") + f" creditado em {ano} e a receber"
                                       + (f" em {quando}" if quando else "") + ", valor líquido.") if atual else f"JCP de {tk} creditado em {ano - 1}, recebido em {ano}."})
    soma = lambda ficha, campo="liquido": round(sum(p[campo] for p in provs if p["ficha"] == ficha), 2)
    ap = apurar(ano, movs)
    ganho_isento = sum(m["ganho_isento_acoes"] for m in ap.get("meses", []))
    infra = sum(m["ganho_isento_fi_infra"] for m in ap.get("meses", []))
    acima_50k = sorted({f"{p['ticker'][:4]} em {p['pagamento'][5:7]}/{p['pagamento'][:4]}" for p in provs if p["tipo"] == "dividendo" and p["irrf"] > 0})
    avisos = []
    if acima_50k:
        avisos.append("Dividendos acima de R$ 50 mil no mês da mesma empresa, de 2026 em diante, têm 10% retidos na fonte sobre o total do mês "
                      "(Lei 15.270/2025), e já estão descontados aqui: " + ", ".join(acima_50k) + ". O valor retido é antecipação do imposto "
                      "mínimo anual; confira no informe de rendimentos da empresa onde ele entra na declaração. Dividendo aprovado até "
                      "31/12/2025 (data com até essa data) não tem a retenção, pela regra de transição da lei; com data com em 2026 o app "
                      "conta os 10%, e o informe diz se a aprovação foi antes.")
    if any(p["ficha"] == "tributavel_exterior" for p in provs):
        avisos.append("Dividendo de BDR é rendimento do exterior e é tributável: não entra nos isentos. Confira no informe da corretora "
                      "como declarar e se há imposto a pagar (as regras do IRPF para rendimentos do exterior mudaram com a Lei 14.754/2023).")
    if any(v["categoria"] == "retido_fonte" and v["data"][:4] == str(ano) for v in r["vendas"]) or any(p["ficha"] == "exclusiva_fonte" for p in provs):
        avisos.append("ETF de renda fixa: o IR da venda e das distribuições é retido na fonte pela administradora (15% a 25%, pelo prazo "
                      "médio da carteira), por isso não gera DARF. O ganho vai em Rendimentos Sujeitos à Tributação Exclusiva; o valor "
                      "líquido e o IR retido estão no informe de rendimentos da corretora.")
    if any(p["ficha"] == "conferir" for p in provs):
        avisos.append("Proventos de " + ", ".join(sorted({p["ticker"] for p in provs if p["ficha"] == "conferir"})) + " (ETF ou papel sem regra "
                      "conhecida) ficaram em \"a conferir\": o tratamento depende do tipo de fundo; veja no informe da administradora.")
    if any(b["tipo"] == "renda_fixa" for b in bens):
        avisos.append("Renda fixa em Bens e Direitos pelo valor aplicado (custo). Os rendimentos (resgates e vencimentos: CDB e Tesouro em "
                      "Tributação Exclusiva, código 06; LCI e LCA em Isentos, código 12) e o CNPJ do emissor estão no informe do banco ou da corretora."
                      + (" Títulos sem data de aplicação (" + ", ".join(b["ticker"] for b in bens if b.get("sem_data_aplicacao")) + ") foram contados "
                         "desde o cadastro no app: informe a data no título." if any(b.get("sem_data_aplicacao") for b in bens) else ""))
    mistos = sorted({tk for tk in {m["ticker"].upper() for m in movs if m["tipo"] not in ("aporte", "resgate") and m["data"][:4] <= str(ano)}
                     if classificar(tk).get("etf_misto")})
    if mistos:
        avisos.append(f"ETF que mistura renda fixa e ações ({', '.join(mistos)}): o app conta como ETF de ações (15% no DARF, sem isenção). "
                      "Se a administradora tributa como renda fixa (IR retido na fonte), o informe dela mostra; nesse caso não pague DARF por esse papel.")
    if any(p["ficha"] == "rendimento_isento" for p in provs):
        avisos.append("Rendimento de FII e Fiagro é isento para pessoa física quando o fundo tem cotas negociadas só em bolsa e pelo menos "
                      "100 cotistas, e você tem menos de 10% das cotas (Lei 11.033/2004, art. 3º, com as mudanças da Lei 14.754/2023). "
                      "Fora disso, o rendimento é tributado a 20% na fonte; o informe da administradora diz como ele foi tratado.")
    conferidos = [p for p in provs if p.get("conferido_extrato")]
    if conferidos:
        difere = [p for p in conferidos if p.get("memoria_bruto") is not None and abs(p["memoria_bruto"] - p["bruto"]) > max(0.05, p["bruto"] * 0.01)]
        so_ext = [p for p in conferidos if p.get("so_no_extrato")]
        txt = f"{len(conferidos)} de {len(provs)} proventos conferidos com o extrato de Movimentação da B3 (vale o que caiu na conta)."
        if difere:
            txt += " A estimativa da memória da bolsa era diferente em: " + ", ".join(
                f"{p['ticker']} {_br_data(p['pagamento'])} (estimado R$ {p['memoria_bruto']:.2f}, extrato R$ {p['bruto']:.2f})".replace(".", ",") for p in difere[:8]) + "."
        if so_ext:
            txt += " Entraram só pelo extrato: " + ", ".join(sorted({p["ticker"] for p in so_ext})) + "."
        avisos.append(txt)
    fora = sorted({f"{p['ticker']} {_br_data(p['pagamento'])}" for p in provs if p.get("fora_do_extrato")})
    if fora:
        avisos.append("Pagamentos que a memória da bolsa calcula mas o extrato de Movimentação não mostra, no período que ele cobre: "
                      + ", ".join(fora[:10]) + ". Confira no informe: pode ser posição diferente na data com ou ação emprestada.")
    if any(p["tipo_incerto"] for p in provs):
        avisos.append("Alguns proventos vieram de fonte que não separa dividendo de JCP: confira no informe de rendimentos da corretora.")
    if any(p["estimado_pagamento"] for p in provs):
        avisos.append("Alguns proventos não têm data de pagamento publicada pela fonte: foram contados pela data estimada (prazo típico do papel) ou pela data ex.")
    informados = sorted({p["ticker"] for p in provs if p.get("origem") == "informada"})
    if informados:
        avisos.append("Proventos de " + ", ".join(informados) + " foram contados a partir da data que você informou para a posição, sem extrato "
                      "da B3: se houve compras em datas diferentes, importe o extrato para a conta ficar exata.")
    # obrigatoriedade pela bolsa: vendas no ano acima de R$ 40 mil ou qualquer ganho tributável (o programa da Receita
    # pergunta por elas; as outras regras, como renda e patrimônio, o app não conhece)
    vendas_ano = round(sum(v["valor_venda"] for v in r["vendas"] if v["data"][:4] == str(ano) and not v.get("evento_opcao")), 2)
    ganho_tributavel = any(c["base"] > 0 or (k == "day_trade" and c["resultado"] > 0)
                           for m in ap.get("meses", []) for k, c in m["categorias"].items())
    motivos = []
    if ano <= 2021 and vendas_ano > 0:   # até o IRPF 2022, qualquer venda em bolsa obrigava; o limite de R$ 40 mil veio depois
        motivos.append("vendeu em bolsa no ano (até 2021 qualquer venda obrigava a declarar)")
    elif vendas_ano > LIMITE_VENDAS_DECLARAR:
        motivos.append(f"vendeu R$ {vendas_ano:,.2f} em bolsa no ano, acima de R$ {LIMITE_VENDAS_DECLARAR:,.0f}".replace(",", "X").replace(".", ",").replace("X", "."))
    if ganho_tributavel:
        motivos.append("teve ganho tributável em bolsa")
    if motivos:
        avisos.append(f"Pela bolsa, você é obrigado a declarar o IRPF de {ano}: " + " e ".join(motivos) + ".")
    avisos.append("Os valores daqui conferem o informe de rendimentos da corretora e das empresas, que é o documento oficial: em diferença, vale o informe.")
    return {
        "ok": True, "ano": ano, "bens_e_direitos": bens,
        "obrigatoriedade": {"obrigado_pela_bolsa": bool(motivos), "motivos": motivos, "vendas_no_ano": vendas_ano},
        "rendimentos_isentos": {
            "dividendos": soma("dividendo_isento", "bruto"), "dividendos_irrf": soma("dividendo_isento", "irrf"),
            "rendimentos_fii_fiagro": soma("rendimento_isento"),
            "ganho_acoes_ate_20mil": round(ganho_isento, 2), "ganho_fi_infra": round(infra, 2)},
        "tributacao_exclusiva": {"jcp_liquido": soma("jcp"), "jcp_irrf": soma("jcp", "irrf"), "jcp_bruto": soma("jcp", "bruto"),
                                 # ETF de renda fixa: resultado das vendas e distribuições, com o IR já retido pela administradora
                                 "etf_renda_fixa_resultado": round(sum(m.get("resultado_retido_na_fonte", 0) for m in ap.get("meses", [])), 2),
                                 "etf_renda_fixa_distribuicoes": soma("exclusiva_fonte", "bruto"),
                                 "etf_renda_fixa_papeis": sorted({v["ticker"] for v in r["vendas"] if v["categoria"] == "retido_fonte" and v["data"][:4] == str(ano)}
                                                                 | {p["ticker"] for p in provs if p["ficha"] == "exclusiva_fonte"})},
        # dividendo de BDR: rendimento do exterior, tributável (não vai em isentos); ETF e papel sem regra: confira no informe
        "tributaveis_exterior": {"bdr_dividendos": soma("tributavel_exterior", "bruto"),
                                 "papeis": sorted({p["ticker"] for p in provs if p["ficha"] == "tributavel_exterior"})},
        "a_conferir": {"valor": soma("conferir", "bruto"), "papeis": sorted({p["ticker"] for p in provs if p["ficha"] == "conferir"})},
        "renda_variavel": [{"mes": m["mes"], **{k: m["categorias"][k]["resultado"] for k in ("comum", "day_trade", "fii")},
                            "imposto_pago": m["darf"]["valor"] if m["darf"] else 0.0, "irrf": round(m["irrf"]["swing"] + m["irrf"]["day_trade"], 2)}
                           for m in ap.get("meses", [])],
        "proventos": provs, "avisos": r["avisos"] + avisos,
    }
