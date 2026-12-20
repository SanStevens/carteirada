"""Robô da carteira: entende mensagem em português e age na carteira.

Serve o WhatsApp (o grupo ou a conversa que o usuário escolheu), a caixa de teste na tela de Alertas e os bots de
fora (API e MCP). A regra de escrita é uma só, a de src/lancamentos.py: a posição muda por compra ou venda lançada.

Como decide:
- "comprei 10 PETR4 a 40,50": tem tudo e o código do ativo é exato -> anota na hora e avisa como desfazer.
- faltou o preço, ou o ativo veio por nome ("vigia" -> VGIA11), ou quem entendeu foi a IA -> pergunta antes
  e só anota com SIM. Nada entra na carteira por palpite.
- "recebi 28,30 de PETR4": confere com o provento esperado, com e sem imposto de renda.
"""
import difflib
import json
import re
import unicodedata
from datetime import date, datetime, timedelta

from db import conectar, agora_iso
import lancamentos
from regras_ir import TICKER_B3

VALIDADE_PENDENTE_MIN = 30


# ----------------------------------------------------------------- utilidades de texto e número
def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", _sem_acento(s).lower()).strip()


def brl(v) -> str:
    try:
        return "R$ " + f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return "R$ —"


def _qtd(v) -> str:
    f = float(v)
    return f"{int(f):,}".replace(",", ".") if f == int(f) else f"{f:,.4f}".rstrip("0").replace(",", "X").replace(".", ",").replace("X", ".")


def _unit(v) -> str:
    """Valor por cota ou ação: mostra as casas que existem (0,2025 não vira 0,20)."""
    t = f"{float(v):.6f}".rstrip("0")
    inteiro, _, dec = t.partition(".")
    return "R$ " + inteiro + "," + dec.ljust(2, "0")


def _valor(txt: str):
    """Número escrito à brasileira: 1.250,50 · 7,67 · 40.5 · 1.000"""
    t = (txt or "").strip().strip(".,")
    if not t:
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


_POR_EXTENSO = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
                "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15,
                "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30, "quarenta": 40,
                "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90, "cem": 100, "duzentas": 200,
                "duzentos": 200, "trezentas": 300, "trezentos": 300, "quinhentas": 500, "quinhentos": 500, "mil": 1000}


def _hoje() -> date:
    return date.today()


def _data_da_frase(n: str) -> tuple[str, str]:
    """Devolve (data ISO, frase sem o trecho da data). Sem data dita, é hoje."""
    hoje = _hoje()
    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", n)
    if m:
        ano = int(m.group(3)) if m.group(3) else hoje.year
        ano += 2000 if ano < 100 else 0
        try:
            return date(ano, int(m.group(2)), int(m.group(1))).isoformat(), n.replace(m.group(0), " ")
        except ValueError:
            pass
    for palavra, dias in (("anteontem", 2), ("antes de ontem", 2), ("ontem", 1), ("hoje", 0), ("agora", 0)):
        if re.search(rf"\b{palavra}\b", n):
            return (hoje - timedelta(days=dias)).isoformat(), re.sub(rf"\b{palavra}\b", " ", n)
    return hoje.isoformat(), n


# ----------------------------------------------------------------- qual ativo a pessoa quis dizer
def _carteira_tickers(db_path=None) -> list[str]:
    with conectar(db_path) as conn:
        return [r["ticker"] for r in conn.execute("SELECT ticker FROM ativos")]


def _na_memoria(ticker: str, db_path=None) -> dict | None:
    try:
        from memoria_mercado import buscar_ativos_memoria
        for x in buscar_ativos_memoria(query=ticker, escopo="todos", limite=5, db_path=db_path).get("itens") or []:
            if x.get("ticker") == ticker:
                return x
    except Exception:
        pass
    return None


def preco_de(ticker: str, db_path=None):
    x = _na_memoria(ticker, db_path)
    if x and x.get("preco"):
        return float(x["preco"])
    try:
        from lobos import consolidar_carteira
        for i in consolidar_carteira(db_path=db_path).get("itens") or []:
            if i.get("ticker") == ticker and i.get("preco_atual"):
                return float(i["preco_atual"])
    except Exception:
        pass
    return None


def resolver_ticker(trecho: str, db_path=None) -> dict | None:
    """Acha o ativo num pedaço de frase. certeza: 'exato' (código completo), 'carteira' (raiz que só um ativo seu tem),
    'parecido' (ditado ou apelido que lembra um ativo seu) ou 'nome' (busca pelo nome da empresa na bolsa)."""
    bruto = (trecho or "").strip()
    if not bruto:
        return None
    meus = _carteira_tickers(db_path)
    m = re.search(rf"\b({TICKER_B3})F?\b", _sem_acento(bruto).upper())
    if m:
        tk = m.group(1)
        if tk in meus or _na_memoria(tk, db_path):
            return {"ticker": tk, "certeza": "exato"}
    palavras = [w for w in re.findall(r"[a-z]{3,}", _norm(bruto)) if w not in _PALAVRAS_VAZIAS]
    for w in palavras:
        if len(w) == 4:
            achados = [t for t in meus if t[:4].lower() == w]
            if len(achados) == 1:
                return {"ticker": achados[0], "certeza": "carteira"}
    melhor, nota = None, 0.0
    for w in palavras:
        for t in meus:
            r = difflib.SequenceMatcher(None, w, re.sub(r"[^a-z]", "", t.lower())).ratio()
            if r > nota:
                melhor, nota = t, r
    if melhor and nota >= 0.8:
        return {"ticker": melhor, "certeza": "parecido"}
    try:
        from memoria_mercado import buscar_ativos_memoria
        itens = buscar_ativos_memoria(query=" ".join(palavras) or bruto, escopo="todos", limite=3, db_path=db_path).get("itens") or []
        if itens:
            return {"ticker": itens[0]["ticker"], "certeza": "nome", "nome": itens[0].get("nome") or ""}
    except Exception:
        pass
    return None


_PALAVRAS_VAZIAS = {"acoes", "acao", "cotas", "cota", "papeis", "papel", "unidades", "unidade", "comprei", "vendi", "compra", "venda", "comprar", "vender", "analisa", "analise", "analisar", "acha", "voce", "sobre", "opiniao", "avalia", "comenta", "explica", "como", "anda", "vale", "pena", "risco", "riscos",
                    "hoje", "ontem", "cada", "por", "reais", "real", "mais", "acabei", "acabo", "agora", "das", "dos", "uma", "uns",
                    "umas", "recebi", "provento", "proventos", "dividendo", "dividendos", "jcp", "juros", "rendimento", "rendimentos",
                    "caiu", "entrou", "pingou", "zerei", "tudo", "toda", "todas", "minha", "minhas", "meu", "meus", "posicao", "preco",
                    "cotacao", "quanto", "tenho", "esta", "estao", "qual", "valor", "que", "com", "sem", "pra", "para", "aluguel",
                    "fundo", "empresa", "tambem", "ainda", "confirma", "confere", "conferir", "carteira", "mesmo", "chega", "isso"}

_COMPRA = r"\b(comprei|compramos|comprar|comprando|compra de|compra|adquiri|peguei|aportei|entrei em)\b"
_VENDA = r"\b(vendi|vendemos|vender|vendendo|venda de|venda|zerei|me desfiz|sai de|liquidei)\b"
_ANALISE = r"\b(analis\w+|o que (?:voce |vc |tu )?ach\w+|opiniao|avali\w+|coment\w+|explic\w+|como (?:esta|ta|anda|vai|estao)|vale a pena|riscos?|pontos? (?:fortes?|fracos?))\b"
_RECEBI = r"\b(recebi|recebemos|caiu|pingou|entrou)\b"
_PROVENTO = r"\b(provento|proventos|dividendo|dividendos|jcp|juros sobre capital|rendimento|rendimentos|aluguel)\b"


def _operacao(frase: str, tipo: str, db_path=None) -> dict:
    n = _norm(frase)
    data, n = _data_da_frase(n)
    op = {"acao": tipo, "data": data, "duvidas": [], "frase": frase.strip()}
    achado = resolver_ticker(frase, db_path)
    if achado:
        op.update(ticker=achado["ticker"], certeza=achado["certeza"])
        if achado["certeza"] in ("parecido", "nome"):
            op["duvidas"].append("ativo")
        n = re.sub(rf"\b{achado['ticker'].lower()}f?\b", " ", n)
    else:
        op["duvidas"].append("sem_ativo")
    # preço: "a 40,50", "por R$ 40,50", "@ 40,5", "preço 40"
    m = re.search(r"(?:\ba\b|\bpor\b|@|\bpreco(?: de| medio)?\b|\bcada(?: uma?)? (?:a|por)\b)\s*r?\$?\s*(\d[\d.,]*)", n) or re.search(r"r\$\s*(\d[\d.,]*)", n)
    if m:
        op["preco"] = _valor(m.group(1))
        n = n.replace(m.group(0), " ")
    # quantidade: primeiro número que sobrou, ou por extenso; "zerei" e "vendi tudo" valem a posição inteira
    m = re.search(r"(\d[\d.,]*)", n)
    if m:
        op["quantidade"] = _valor(m.group(1))
    else:
        for w in n.split():
            if w in _POR_EXTENSO:
                op["quantidade"] = float(_POR_EXTENSO[w])
                break
    if tipo == "venda" and "quantidade" not in op and re.search(r"\b(zerei|tudo|toda|todas)\b", n) and op.get("ticker"):
        pos = lancamentos.situacao(op["ticker"], db_path=db_path)["carteira"]
        if pos and pos.get("quantidade"):
            op["quantidade"] = float(pos["quantidade"])
            op["tudo"] = True
    if not op.get("quantidade"):
        op["duvidas"].append("sem_quantidade")
    if not op.get("preco"):
        op["duvidas"].append("sem_preco")
    return op


def interpretar(texto: str, db_path=None) -> list[dict]:
    """Quebra a mensagem em pedidos. Cada pedido é um dicionário com 'acao' e o que foi entendido."""
    bruto = (texto or "").strip()
    n = _norm(bruto)
    if not n:
        return []
    if re.fullmatch(r"(sim|s|isso|confirmo|confirma|pode|ok|certo|manda|anota)[.! ]*", n):
        return [{"acao": "sim"}]
    if re.fullmatch(r"(nao|n|cancela|cancelar|errado|deixa|esquece)[.! ]*", n):
        return [{"acao": "nao"}]
    if re.search(r"\b(desfaz|desfazer|desfaca|apaga o ultimo|apagar o ultimo|errei)\b", n):
        return [{"acao": "desfazer"}]
    partes = [x for x in re.split(r"\s*(?:;|\n|\.\s+| e (?=(?:comprei|vendi|compra|venda|zerei|recebi|peguei)\b)|, (?=(?:comprei|vendi|zerei|recebi)\b))\s*", bruto) if x and x.strip()]
    pedidos = []
    for parte in partes:
        p = _norm(parte)
        if re.search(_RECEBI, p) and (re.search(_PROVENTO, p) or re.search(r"\d", p)):
            op = {"acao": "provento", "frase": parte.strip(), "duvidas": []}
            achado = resolver_ticker(parte, db_path)
            if achado:
                op.update(ticker=achado["ticker"], certeza=achado["certeza"])
                p = re.sub(rf"\b{achado['ticker'].lower()}f?\b", " ", p)
            m = re.search(r"r?\$?\s*(\d[\d.,]*)", p)
            if m:
                op["valor"] = _valor(m.group(1))
            pedidos.append(op)
        elif re.search(_COMPRA, p):
            pedidos.append(_operacao(parte, "compra", db_path))
        elif re.search(_VENDA, p):
            pedidos.append(_operacao(parte, "venda", db_path))
    if pedidos:
        return pedidos
    if re.search(_ANALISE, n):
        a = resolver_ticker(bruto, db_path)
        return [{"acao": "analisar", "ticker": a["ticker"] if a else "", "pergunta": bruto}]
    if re.search(r"\b(ajuda|menu|comandos|o que voce faz|como funciona|oi|ola|bom dia|boa tarde|boa noite)\b", n):
        return [{"acao": "ajuda"}]
    if re.search(_PROVENTO, n):
        return [{"acao": "proventos"}]
    if re.search(r"\b(cotacao|preco|quanto (esta|ta|vale)|a quanto)\b", n):
        a = resolver_ticker(bruto, db_path)
        if a:
            return [{"acao": "cotacao", "ticker": a["ticker"]}]
    if re.search(r"\b(posicao|quanto(s|as)? tenho|tenho de|preco medio)\b", n):
        a = resolver_ticker(bruto, db_path)
        if a:
            return [{"acao": "posicao", "ticker": a["ticker"]}]
    if re.search(r"\b(carteira|patrimonio|resumo|como (esta|ta|estou)|saldo)\b", n):
        return [{"acao": "carteira"}]
    a = resolver_ticker(bruto, db_path) if len(n.split()) <= 3 else None
    if a and a["certeza"] in ("exato", "carteira"):
        return [{"acao": "cotacao", "ticker": a["ticker"]}]
    return []


def _interpretar_com_ia(texto: str, db_path=None) -> list[dict]:
    """Quando a regra não entende, pede para a IA ligada em Conexões transformar a frase em pedidos. O que a IA
    devolve passa pela mesma validação e sempre pede SIM antes de entrar na carteira."""
    try:
        from cenarios import chamar_ia
    except Exception:
        return []
    meus = ", ".join(_carteira_tickers(db_path)) or "nenhum"
    prompt = ("Transforme a mensagem de um investidor brasileiro em JSON. Responda SOMENTE com uma lista JSON, sem texto em volta.\n"
              'Cada item: {"acao": "compra"|"venda"|"provento"|"cotacao"|"posicao"|"carteira"|"proventos"|"analisar", "ticker": "código da B3 ou vazio", '
              '"quantidade": número ou null, "preco": número ou null, "valor": número ou null, "data": "AAAA-MM-DD" ou null}.\n'
              "Não invente número que a mensagem não diz. Se não for nada disso, responda [].\n"
              f"Hoje é {_hoje().isoformat()}. Ativos que ele já tem: {meus}.\nMensagem: {texto}")
    r = chamar_ia(prompt, db_path=db_path, max_tokens=400, timeout=30)
    if not r.get("ok"):
        return []
    m = re.search(r"\[.*\]", r.get("resposta") or "", re.S)
    try:
        itens = json.loads(m.group(0)) if m else []
    except (ValueError, AttributeError):
        return []
    saida = []
    for it in itens if isinstance(itens, list) else []:
        if not isinstance(it, dict) or it.get("acao") not in ("compra", "venda", "provento", "cotacao", "posicao", "carteira", "proventos", "analisar"):
            continue
        op = {"acao": it["acao"], "via_ia": True, "duvidas": ["ia"], "frase": texto.strip(), "pergunta": texto.strip()}
        a = resolver_ticker(str(it.get("ticker") or ""), db_path) if it.get("ticker") else None
        if a:
            op.update(ticker=a["ticker"], certeza=a["certeza"])
        elif it["acao"] in ("compra", "venda", "provento", "cotacao", "posicao"):
            op["duvidas"].append("sem_ativo")
        for campo in ("quantidade", "preco", "valor"):
            try:
                if it.get(campo) is not None and float(it[campo]) > 0:
                    op[campo] = float(it[campo])
            except (TypeError, ValueError):
                pass
        dt = str(it.get("data") or "")
        op["data"] = dt if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dt) and dt <= _hoje().isoformat() else _hoje().isoformat()
        if it["acao"] in ("compra", "venda"):
            if not op.get("quantidade"):
                op["duvidas"].append("sem_quantidade")
            if not op.get("preco"):
                op["duvidas"].append("sem_preco")
        saida.append(op)
    return saida


# ----------------------------------------------------------------- memória da conversa (pendências, histórico, desfazer)
def _tabelas(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS robo_conversa (
        id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT NOT NULL, origem TEXT NOT NULL, remetente TEXT DEFAULT '',
        texto TEXT NOT NULL, resposta TEXT NOT NULL, acoes_json TEXT DEFAULT '[]', mov_ids TEXT DEFAULT '', desfeito INTEGER DEFAULT 0)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS robo_pendente (
        id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT NOT NULL, origem TEXT NOT NULL, pedidos_json TEXT NOT NULL)""")


def _pendente(origem: str, db_path=None):
    limite = (datetime.now() - timedelta(minutes=VALIDADE_PENDENTE_MIN)).strftime("%Y-%m-%d %H:%M:%S")
    with conectar(db_path) as conn:
        _tabelas(conn)
        conn.execute("DELETE FROM robo_pendente WHERE quando < ?", (limite,))
        r = conn.execute("SELECT id, pedidos_json FROM robo_pendente WHERE origem = ? ORDER BY id DESC LIMIT 1", (origem,)).fetchone()
    return (r["id"], json.loads(r["pedidos_json"])) if r else (None, [])


def _guardar_pendente(origem: str, pedidos: list[dict], db_path=None):
    with conectar(db_path) as conn:
        _tabelas(conn)
        conn.execute("DELETE FROM robo_pendente WHERE origem = ?", (origem,))
        if pedidos:
            conn.execute("INSERT INTO robo_pendente (quando, origem, pedidos_json) VALUES (?, ?, ?)",
                         (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), origem, json.dumps(pedidos, ensure_ascii=False)))


def _registrar(origem, remetente, texto, resposta, acoes, mov_ids, db_path=None):
    with conectar(db_path) as conn:
        _tabelas(conn)
        conn.execute("INSERT INTO robo_conversa (quando, origem, remetente, texto, resposta, acoes_json, mov_ids) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (agora_iso(), origem, remetente or "", texto, resposta, json.dumps(acoes, ensure_ascii=False), ",".join(str(i) for i in mov_ids)))


def historico(limite: int = 30, db_path=None) -> list[dict]:
    with conectar(db_path) as conn:
        _tabelas(conn)
        return [dict(r) for r in conn.execute("SELECT id, quando, origem, texto, resposta, mov_ids, desfeito FROM robo_conversa ORDER BY id DESC LIMIT ?",
                                              (max(1, min(200, int(limite))),))]


# ----------------------------------------------------------------- as ações
def _descrever(op: dict) -> str:
    verbo = "Compra" if op["acao"] == "compra" else "Venda"
    return f"{verbo} de {_qtd(op['quantidade'])} {op['ticker']} a {brl(op['preco'])} em {_data_br(op['data'])} (total {brl(op['quantidade'] * op['preco'])})"


def _data_br(iso: str) -> str:
    try:
        return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return iso


def _lancar(op: dict, db_path=None) -> tuple[str, int | None]:
    r = lancamentos.lancar(op["ticker"], op["acao"], op["data"], op["quantidade"], op["preco"], db_path=db_path)
    if not r.get("ok"):
        return f"Não anotei: {r.get('erro') or 'o lançamento foi recusado.'}", None
    pos = r.get("posicao") or {}
    linhas = [f"Anotado. {_descrever(op)}."]
    if op["acao"] == "venda" and r.get("resultado") is not None:
        res = float(r["resultado"])
        linhas.append(f"Resultado da venda: {'lucro' if res >= 0 else 'prejuízo'} de {brl(abs(res))}.")
    if pos.get("quantidade"):
        linhas.append(f"Agora você tem {_qtd(pos['quantidade'])} {op['ticker']} a preço médio {brl(pos['preco_medio'])}.")
    else:
        linhas.append(f"Você não tem mais {op['ticker']}; o histórico ficou guardado.")
    if r.get("registrou_inicial"):
        linhas.append("Como a posição não tinha histórico, registrei antes uma linha de posição inicial com o que já estava na carteira.")
    return " ".join(linhas), r.get("id")


def _conferir_provento(op: dict, db_path=None) -> str:
    tk, valor = op.get("ticker"), op.get("valor")
    if not tk:
        return "De qual ativo foi o provento? Mande, por exemplo: recebi 28,30 de PETR4."
    hoje = _hoje()
    with conectar(db_path) as conn:
        evs = [dict(r) for r in conn.execute(
            """SELECT tipo_evento, data_com, data_pagamento, valor_por_ativo, quantidade_elegivel, valor_bruto, imposto_retido, valor_liquido,
                      aliquota_ir_pct, status_direito FROM proventos
               WHERE ticker = ? AND data_pagamento BETWEEN ? AND ? ORDER BY data_pagamento DESC""",
            (tk, (hoje - timedelta(days=45)).isoformat(), (hoje + timedelta(days=5)).isoformat()))]
        at = conn.execute("SELECT quantidade FROM ativos WHERE ticker = ?", (tk,)).fetchone()
    if not evs:
        return f"Não achei provento de {tk} com pagamento nos últimos 45 dias. Se o pagamento é novo, atualize os proventos na aba Proventos e mande de novo."
    import bolsa_ajuste as ba
    for e in evs:
        if e["tipo_evento"] == "jcp":   # pago ou creditado, o que vier primeiro, como a aba Proventos
            e["aliquota_ir_pct"] = ba.ir_jcp(e["data_pagamento"] or e["data_com"], e["data_com"]) * 100
            if e["quantidade_elegivel"]:
                e["imposto_retido"] = round(float(e["valor_bruto"] or 0) * e["aliquota_ir_pct"] / 100.0, 2)
                e["valor_liquido"] = round(float(e["valor_bruto"] or 0) - e["imposto_retido"], 2)
        q = e["quantidade_elegivel"]
        if not q:  # sem extrato para saber a posição na data-com: estima com a posição de hoje
            q = float(at["quantidade"]) if at else 0.0
            e["estimado"] = True
            e["valor_bruto"] = round(q * float(e["valor_por_ativo"] or 0), 2)
            e["imposto_retido"] = round(e["valor_bruto"] * float(e["aliquota_ir_pct"] or 0) / 100.0, 2)
            e["valor_liquido"] = round(e["valor_bruto"] - e["imposto_retido"], 2)
        e["q"] = q
    e = min(evs, key=lambda x: abs((x["valor_liquido"] or 0) - valor)) if valor else evs[0]
    tipo = {"jcp": "JCP", "dividendo": "dividendo", "rendimento_fii": "rendimento", "rendimento_fiagro": "rendimento"}.get(e["tipo_evento"], e["tipo_evento"])
    conta = (f"{tipo} de {tk} com pagamento em {_data_br(e['data_pagamento'])}: {_qtd(e['q'])} × {_unit(e['valor_por_ativo'])} = "
             f"{brl(e['valor_bruto'])} sem imposto. Imposto de renda retido: {brl(e['imposto_retido'])}"
             f"{' (' + _qtd(e['aliquota_ir_pct']) + '%)' if e.get('aliquota_ir_pct') else ''}. Com imposto, cai na conta {brl(e['valor_liquido'])}.")
    if e.get("estimado"):
        conta += " Usei a sua posição de hoje, porque não há extrato para saber quanto você tinha na data-com."
    if not valor:
        return conta
    dif = round(valor - (e["valor_liquido"] or 0), 2)
    if abs(dif) <= max(0.02, 0.005 * abs(e["valor_liquido"] or 0)):
        return f"Bate. Você recebeu {brl(valor)} e era isso mesmo. {conta}"
    if abs(valor - (e["valor_bruto"] or 0)) <= 0.02:
        return f"Bate com o valor sem imposto ({brl(e['valor_bruto'])}). {conta}"
    return f"Não bate: você recebeu {brl(valor)} e eu esperava {brl(e['valor_liquido'])} (diferença de {brl(abs(dif))} {'a mais' if dif > 0 else 'a menos'}). {conta}"


def resumo_proventos(db_path=None) -> dict:
    """Proventos com e sem imposto de renda, com os mesmos números da aba Proventos."""
    from dividendos import dashboard_dividendos
    d = dashboard_dividendos(db_path=db_path)
    i = d.get("indicadores") or {}
    prox = sorted(d.get("proximos_pagamentos") or [], key=lambda x: x.get("data_pagamento") or "")
    return {"ano": _hoje().year,
            "recebido_bruto": i.get("recebidos_ano_bruto", 0.0), "recebido_ir": i.get("recebidos_ano_ir", 0.0), "recebido_liquido": i.get("recebidos_ano", 0.0),
            "a_receber": [{"ticker": p["ticker"], "tipo_evento": p["tipo_evento"], "data_pagamento": p["data_pagamento"],
                           "valor_bruto": p.get("valor_bruto_brl", p["valor_liquido_brl"]), "imposto_retido": p.get("imposto_brl", 0.0),
                           "valor_liquido": p["valor_liquido_brl"]} for p in prox],
            "a_receber_bruto": i.get("anunciados_bruto", 0.0), "a_receber_ir": i.get("anunciados_ir", 0.0), "a_receber_liquido": i.get("anunciados", 0.0)}


def _texto_proventos(db_path=None) -> str:
    r = resumo_proventos(db_path)
    linhas = [f"Proventos de {r['ano']}: {brl(r['recebido_bruto'])} sem imposto, {brl(r['recebido_ir'])} de imposto de renda retido, {brl(r['recebido_liquido'])} na conta."]
    if r["a_receber"]:
        linhas.append(f"A receber: {brl(r['a_receber_bruto'])} sem imposto, {brl(r['a_receber_liquido'])} com imposto.")
        for p in r["a_receber"][:5]:
            linhas.append(f"• {_data_br(p['data_pagamento'])} {p['ticker']}: {brl(p['valor_bruto'])} sem imposto, {brl(p['valor_liquido'])} com imposto")
    else:
        linhas.append("Nada anunciado para receber.")
    return "\n".join(linhas)


def _texto_carteira(db_path=None) -> str:
    from lobos import consolidar_carteira
    c = consolidar_carteira(db_path=db_path)
    r, itens = c.get("resumo") or {}, sorted(c.get("itens") or [], key=lambda i: -(i.get("valor_atual") or 0))
    if not itens:
        return "Sua carteira está vazia. Mande, por exemplo: comprei 10 PETR4 a 40,50."
    linhas = [f"Carteira: {brl(r.get('total_atual'))} em {len(itens)} ativos."]
    if r.get("total_investido"):
        ganho = (r.get("total_atual") or 0) - r["total_investido"]
        linhas.append(f"Aplicado {brl(r['total_investido'])}; resultado {'+' if ganho >= 0 else '−'}{brl(abs(ganho))[3:]} reais.")
    for i in itens[:6]:
        linhas.append(f"• {i['ticker']}: {brl(i.get('valor_atual'))} ({_qtd(i.get('peso_pct') or 0)}%)")
    return "\n".join(linhas)


def _texto_posicao(tk: str, db_path=None) -> str:
    pos = lancamentos.situacao(tk, db_path=db_path).get("carteira")
    if not pos or not pos.get("quantidade"):
        return f"Você não tem {tk} na carteira."
    p = preco_de(tk, db_path)
    txt = f"{tk}: {_qtd(pos['quantidade'])} a preço médio {brl(pos['preco_medio'])}."
    if p:
        v = pos["quantidade"] * p
        ganho = v - pos["quantidade"] * pos["preco_medio"]
        txt += f" Cotação {brl(p)}; vale {brl(v)} ({'lucro' if ganho >= 0 else 'prejuízo'} de {brl(abs(ganho))})."
    return txt


def _texto_cotacao(tk: str, db_path=None) -> str:
    x = _na_memoria(tk, db_path) or {}
    if not x.get("preco"):
        return f"Não tenho cotação de {tk} na memória da bolsa."
    var = x.get("variacao_pct")
    return f"{tk} ({x.get('nome') or ''}): {brl(x['preco'])}" + (f", {'+' if var >= 0 else '−'}{abs(var):.2f}% no dia.".replace(".", ",", 1) if var is not None else ".")


REGRA_ANALISE = ("Você analisa investimentos JUNTO com um investidor brasileiro, dentro do app Carteirada.\n"
                 "REGRAS: não recomende comprar, vender, manter, aumentar ou reduzir posição. Não dê preço-alvo nem previsão. "
                 "Use só os números abaixo; se faltar dado, diga que falta. Mostre o que os números dizem: o que está forte, "
                 "o que pede atenção e o que ainda seria bom olhar. Português simples, sem jargão sem explicação, sem markdown, "
                 "no máximo 130 palavras.\n\n")
AVISO_ANALISE = "Isto é análise dos números, não recomendação de compra ou venda."


def ficha_ativo(tk: str, db_path=None) -> dict:
    """O que o Carteirada já calculou sobre um ativo, em formato curto: é o que a IA recebe e o que vale sem IA."""
    x = _na_memoria(tk, db_path) or {}
    f = {"ticker": tk, "nome": x.get("nome") or "", "setor": x.get("setor") or "", "preco": x.get("preco"), "variacao_dia_pct": x.get("variacao_pct")}
    pos = lancamentos.situacao(tk, db_path=db_path).get("carteira") or {}
    if pos.get("quantidade"):
        f["posicao"] = {"quantidade": pos["quantidade"], "preco_medio": pos["preco_medio"]}
        if x.get("preco"):
            f["posicao"]["resultado_reais"] = round(pos["quantidade"] * (float(x["preco"]) - pos["preco_medio"]), 2)
    try:
        from lobos_v2 import cruzar_lentes_empresa
        lentes = {}
        for nome, m in (cruzar_lentes_empresa(tk, db_path=db_path).get("metodologias") or {}).items():
            if not isinstance(m, dict) or m.get("status") != "CALCULADO":
                continue
            nums = {k: v for k, v in m.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "preco_atual" and abs(v) < 1e7}
            lentes[m.get("metodologia") or nome] = {**dict(list(nums.items())[:7]), **({"resumo": m["resumo"]} if m.get("resumo") else {})}
        if lentes:
            f["metodos"] = lentes
    except Exception:
        pass
    with conectar(db_path) as conn:
        f["noticias"] = [{"titulo": r["titulo"], "direcao": r["direcao"] or "", "quando": (r["publicado_iso_brt"] or "")[:10]} for r in conn.execute(
            "SELECT titulo, direcao, publicado_iso_brt FROM noticias WHERE UPPER(ticker) = ? ORDER BY publicado_ts DESC LIMIT 5", (tk,))]
        f["proventos"] = [{"tipo": r["tipo_evento"], "pagamento": r["data_pagamento"], "por_acao": r["valor_por_ativo"]} for r in conn.execute(
            "SELECT tipo_evento, data_pagamento, valor_por_ativo FROM proventos WHERE ticker = ? AND status != 'CANCELADO' ORDER BY data_pagamento DESC LIMIT 4", (tk,))]
    return f


def _ficha_em_texto(f: dict) -> str:
    linhas = [f"{f['ticker']}" + (f" ({f['nome']})" if f.get("nome") else "") + (f": {brl(f['preco'])}" if f.get("preco") else "")
              + (f", {'+' if f['variacao_dia_pct'] >= 0 else '−'}{abs(f['variacao_dia_pct']):.2f}% no dia".replace(".", ",") if f.get("variacao_dia_pct") is not None else "") + "."]
    if f.get("posicao"):
        p = f["posicao"]
        linhas.append(f"Você tem {_qtd(p['quantidade'])} a preço médio {brl(p['preco_medio'])}"
                      + (f" ({'lucro' if p['resultado_reais'] >= 0 else 'prejuízo'} de {brl(abs(p['resultado_reais']))})" if "resultado_reais" in p else "") + ".")
    nomes = {"margem_seguranca_pct": "margem de segurança", "valor_intrinseco": "valor justo pela fórmula", "pl": "P/L", "pvp": "P/VP", "roe_pct": "ROE",
             "roic_pct": "ROIC", "margem_liquida_pct": "margem líquida", "preco_teto": "preço-teto", "margem_teto_pct": "distância do preço-teto",
             "dy_medio_pct": "dividendo médio", "pontos": "pontos"}
    for metodo, m in (f.get("metodos") or {}).items():
        partes = [f"{nomes[k]} {_qtd(round(v, 2))}{'%' if k.endswith('_pct') else ''}" for k, v in m.items() if k in nomes]
        if m.get("resumo"):
            partes.append(str(m["resumo"]))
        if partes:
            linhas.append(f"• {metodo}: {', '.join(partes[:4])}")
    for n in (f.get("noticias") or [])[:3]:
        linhas.append(f"• Notícia ({n['quando'][8:10]}/{n['quando'][5:7]}): {n['titulo']}")
    return "\n".join(linhas)


def analisar(ticker: str, pergunta: str, db_path=None) -> str:
    """Analisa junto com o investidor um ativo ou a carteira. Nunca recomenda: comenta os números que o app calculou."""
    try:
        from cenarios import chamar_ia, perguntar_ia
    except Exception:
        chamar_ia = perguntar_ia = None
    if not ticker:
        r = perguntar_ia(pergunta, db_path=db_path) if perguntar_ia else {"ok": False}
        if r.get("ok"):
            return f"{(r.get('resposta') or '').strip()}\n{AVISO_ANALISE}"
        return _texto_carteira(db_path) + "\nPara eu comentar esses números com você, ligue uma IA em Conexões (pode ser uma que roda no seu computador)."
    f = ficha_ativo(ticker, db_path)
    fatos = _ficha_em_texto(f)
    r = chamar_ia(REGRA_ANALISE + "Dados calculados pelo Carteirada:\n" + json.dumps(f, ensure_ascii=False, default=str)
                  + f"\n\nPergunta do investidor: {pergunta}", db_path=db_path, max_tokens=500) if chamar_ia else {"ok": False}
    if r.get("ok") and (r.get("resposta") or "").strip():
        return f"{r['resposta'].strip()}\n{AVISO_ANALISE}"
    return fatos + "\nEsses são os números que eu tenho. Para eu comentar com você, ligue uma IA em Conexões (pode ser uma que roda no seu computador)."


AJUDA = ("Sou o robô do Carteirada. Escreva como você fala:\n"
         "• comprei 10 PETR4 a 40,50\n• vendi 15 VGIA11 por 7,70 ontem\n• recebi 28,30 de PETR4 (confiro com e sem imposto)\n"
         "• proventos · carteira · posição ITUB4 · cotação VALE3\n• analisa PETR4 · o que você acha da minha carteira? (analiso junto, sem recomendar)\n• desfazer (apaga o último lançamento que eu fiz)\n"
         "Quando faltar o preço ou eu não tiver certeza do ativo, eu pergunto antes de anotar.")


def _perguntar(pedidos: list[dict], db_path=None) -> str:
    """Monta a pergunta de confirmação e completa o que dá para completar (preço de agora)."""
    linhas = []
    for op in pedidos:
        if "sem_ativo" in op["duvidas"]:
            linhas.append(f"Não entendi qual ativo em “{op.get('frase', '')}”. Mande o código, por exemplo PETR4.")
            op["descartar"] = True
            continue
        if "sem_quantidade" in op["duvidas"]:
            linhas.append(f"Quantas {op['ticker']} foram? Mande de novo com a quantidade.")
            op["descartar"] = True
            continue
        if "sem_preco" in op["duvidas"]:
            p = preco_de(op["ticker"], db_path)
            if not p:
                linhas.append(f"A que preço foi a {op['acao']} de {op['ticker']}? Mande de novo com o preço.")
                op["descartar"] = True
                continue
            op["preco"], op["preco_sugerido"] = p, True
        motivo = []
        if "ativo" in op["duvidas"]:
            motivo.append(f"entendi o ativo como {op['ticker']}")
        if op.get("preco_sugerido"):
            motivo.append(f"você não disse o preço, então usei a cotação de agora, {brl(op['preco'])}")
        if "ia" in op["duvidas"]:
            motivo.append("quem interpretou foi a IA")
        linhas.append(f"{_descrever(op)}" + (f" — {'; '.join(motivo)}" if motivo else "") + ".")
    vivos = [op for op in pedidos if not op.get("descartar")]
    if vivos:
        linhas.append("Responda SIM para anotar" + (", um preço (ex.: 7,65) para trocar o preço" if len(vivos) == 1 and vivos[0].get("preco_sugerido") else "") + " ou NÃO para cancelar.")
    return "\n".join(linhas)


def processar(texto: str, origem: str = "teste", remetente: str = "", db_path=None) -> dict:
    """Recebe uma mensagem e devolve {'resposta': texto, 'lancou': n}. É a única porta de entrada das conversas."""
    texto = (texto or "").strip()[:1000]
    pedidos = interpretar(texto, db_path)
    pend_id, pendentes = _pendente(origem, db_path)
    respostas, movs = [], []

    # resposta a uma pergunta minha: SIM, NÃO ou um preço
    so_numero = _valor(re.sub(r"^r\$\s*", "", _norm(texto))) if re.fullmatch(r"\s*(?:r\$)?\s*\d[\d.,]*\s*", texto, re.I) else None
    if pendentes and so_numero and len(pendentes) == 1 and pendentes[0].get("preco_sugerido"):
        pendentes[0]["preco"] = so_numero
        pedidos = [{"acao": "sim"}]
    if pedidos and pedidos[0]["acao"] == "sim":
        if not pendentes:
            respostas.append("Não tenho nada esperando confirmação. Mande, por exemplo: comprei 10 PETR4 a 40,50.")
        for op in pendentes:
            txt, mid = _lancar(op, db_path)
            respostas.append(txt)
            if mid:
                movs.append(mid)
        _guardar_pendente(origem, [], db_path)
        if movs:
            respostas.append("Para apagar, responda DESFAZER.")
    elif pedidos and pedidos[0]["acao"] == "nao":
        _guardar_pendente(origem, [], db_path)
        respostas.append("Cancelado. Não anotei nada." if pendentes else "Tudo bem, nada a cancelar.")
    elif pedidos and pedidos[0]["acao"] == "desfazer":
        respostas.append(_desfazer(origem, db_path))
    else:
        if not pedidos:
            pedidos = _interpretar_com_ia(texto, db_path)
        duvidosos = []
        for op in pedidos:
            a = op["acao"]
            if a in ("compra", "venda"):
                if op["duvidas"]:
                    duvidosos.append(op)
                else:
                    txt, mid = _lancar(op, db_path)
                    respostas.append(txt)
                    if mid:
                        movs.append(mid)
            elif a == "provento":
                respostas.append(_conferir_provento(op, db_path))
            elif a == "proventos":
                respostas.append(_texto_proventos(db_path))
            elif a == "carteira":
                respostas.append(_texto_carteira(db_path))
            elif a == "posicao" and op.get("ticker"):
                respostas.append(_texto_posicao(op["ticker"], db_path))
            elif a == "cotacao" and op.get("ticker"):
                respostas.append(_texto_cotacao(op["ticker"], db_path))
            elif a == "analisar":
                respostas.append(analisar(op.get("ticker") or "", op.get("pergunta") or texto, db_path))
            elif a == "ajuda":
                respostas.append(AJUDA)
        if duvidosos:
            respostas.append(_perguntar(duvidosos, db_path))
            _guardar_pendente(origem, [op for op in duvidosos if not op.get("descartar")], db_path)
        if movs:
            respostas.append("Para apagar, responda DESFAZER.")
        if not respostas:
            respostas.append("Não entendi. " + AJUDA)
    resposta = "\n".join(r for r in respostas if r)
    _registrar(origem, remetente, texto, resposta, [op for op in pedidos if isinstance(op, dict)], movs, db_path)
    return {"ok": True, "resposta": resposta, "lancou": len(movs)}


def _desfazer(origem: str, db_path=None) -> str:
    with conectar(db_path) as conn:
        _tabelas(conn)
        r = conn.execute("SELECT id, mov_ids FROM robo_conversa WHERE origem = ? AND mov_ids != '' AND desfeito = 0 ORDER BY id DESC LIMIT 1", (origem,)).fetchone()
    if not r:
        return "Não achei lançamento meu para desfazer nesta conversa."
    apagados = 0
    for mid in [int(x) for x in r["mov_ids"].split(",") if x]:
        if lancamentos.apagar(mid, db_path=db_path).get("ok"):
            apagados += 1
    with conectar(db_path) as conn:
        conn.execute("UPDATE robo_conversa SET desfeito = 1 WHERE id = ?", (r["id"],))
    return f"Desfeito: apaguei {apagados} lançamento{'s' if apagados != 1 else ''} e a carteira voltou ao que era." if apagados else "Não consegui apagar o lançamento; confira em Compras e vendas."


def executar(acao: dict, origem: str = "bot", db_path=None) -> dict:
    """Porta para bots (API e MCP): o pedido já vem estruturado, então é executado sem conversa.
    acao: {"acao": "compra"|"venda"|"carteira"|"posicao"|"cotacao"|"proventos"|"conferir_provento"|"analisar"|"desfazer"|"mensagem", ...}"""
    a = str(acao.get("acao") or "").lower()
    if a == "mensagem":
        return processar(str(acao.get("texto") or ""), origem=origem, db_path=db_path)
    if a in ("compra", "venda"):
        achado = resolver_ticker(str(acao.get("ticker") or ""), db_path)
        if not achado or achado["certeza"] not in ("exato", "carteira"):
            return {"ok": False, "erro": "Informe o código exato do ativo (ex.: PETR4)."}
        try:
            q, p = float(acao.get("quantidade")), float(acao.get("preco"))
        except (TypeError, ValueError):
            return {"ok": False, "erro": "Informe quantidade e preço em número."}
        op = {"acao": a, "ticker": achado["ticker"], "quantidade": q, "preco": p, "data": str(acao.get("data") or _hoje().isoformat())[:10], "duvidas": []}
        txt, mid = _lancar(op, db_path)
        _registrar(origem, "", json.dumps(acao, ensure_ascii=False), txt, [op], [mid] if mid else [], db_path)
        return {"ok": bool(mid), "resposta": txt, "movimentacao_id": mid, **({} if mid else {"erro": txt})}
    if a == "desfazer":
        return {"ok": True, "resposta": _desfazer(origem, db_path)}
    if a == "proventos":
        return {"ok": True, "resposta": _texto_proventos(db_path), "dados": resumo_proventos(db_path)}
    if a == "carteira":
        return {"ok": True, "resposta": _texto_carteira(db_path)}
    if a == "analisar":
        achado = resolver_ticker(str(acao.get("ticker") or ""), db_path) if acao.get("ticker") else None
        tk_a = achado["ticker"] if achado else ""
        return {"ok": True, "resposta": analisar(tk_a, str(acao.get("pergunta") or ""), db_path), **({"dados": ficha_ativo(tk_a, db_path)} if tk_a else {})}
    tk = resolver_ticker(str(acao.get("ticker") or ""), db_path)
    if a in ("posicao", "cotacao", "conferir_provento") and not tk:
        return {"ok": False, "erro": "Informe o código do ativo."}
    if a == "posicao":
        return {"ok": True, "resposta": _texto_posicao(tk["ticker"], db_path)}
    if a == "cotacao":
        return {"ok": True, "resposta": _texto_cotacao(tk["ticker"], db_path)}
    if a == "conferir_provento":
        return {"ok": True, "resposta": _conferir_provento({"ticker": tk["ticker"], "valor": acao.get("valor")}, db_path)}
    return {"ok": False, "erro": f"Ação desconhecida: {a or '(vazia)'}"}
