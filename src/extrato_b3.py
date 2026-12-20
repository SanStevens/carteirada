"""Importa o extrato da Área do Investidor da B3 para o livro de movimentações.

Aceita os dois arquivos que a B3 deixa baixar (Excel .xlsx ou CSV):
- "Negociação": cada compra e venda com a data do pregão. É o melhor para a data com, porque vale o dia do negócio.
- "Movimentação": liquidações, desdobros, grupamentos, bonificações, frações. A liquidação sai na data em que o
  dinheiro trocou de mão (D+2), então a data do negócio é reconstruída voltando 2 pregões no calendário da B3.

Regras:
- Desdobro e grupamento chegam como ações creditadas/debitadas; no livro viram o fator, calculado com a posição
  do papel naquele dia (o livro guarda "1 virou N", que é o que a conta da data com precisa).
- Importar o mesmo arquivo duas vezes não duplica nada: o que já está no livro (mesmo papel, dia, tipo e
  quantidade) é pulado, respeitando quantas vezes aparece (duas compras iguais no mesmo dia são reais).
- Subscrição: o recibo entra como compra do papel definitivo pelo preço da subscrição (ITSA9 → ITSA3, XPML13 →
  XPML11); o direito (final 1, 2 ou 12) vendido é lucro com custo zero. Incorporação e troca de código (as duas pontas
  no mesmo dia) passam o custo do papel velho para o novo, sem venda.
- Linha que não é ação/FII/ETF (Tesouro, CDB, empréstimo de ações, transferência entre
  corretoras) é contada e listada como ignorada, nunca some sem aviso.
- A carteira (tabela de ativos) não é alterada: o resultado mostra onde a posição do extrato difere dela.

O .xlsx é lido com a biblioteca padrão (é um zip de XML), sem dependência nova.
"""
from __future__ import annotations

import base64
import csv
import io
import re
import unicodedata
import zipfile
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

from db import agora_iso, conectar
from regras_ir import TICKER_B3

TICKER_RE = re.compile(rf"^{TICKER_B3}[A-Z]?$")
# opção sobre ação: raiz do papel, letra da série (A a L compra, M a X venda, pelo mês) e número; W1..W5 nas semanais.
# O "E" no fim é como a B3 escreve a opção na linha de exercício.
OPCAO_RE = re.compile(r"^(?=[A-Z0-9]{0,3}[A-Z])([A-Z0-9]{4})([A-X])(\d{1,4})(W\d)?E?$")
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


# ---------------------------------------------------------------- leitura do arquivo
def _norm(t) -> str:
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _col(ref: str) -> int:
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return n - 1


def ler_xlsx(dados: bytes) -> list[list]:
    """Linhas da primeira planilha de um .xlsx (strings e números), sem openpyxl."""
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nomes = z.namelist()
        compartilhadas = []
        if "xl/sharedStrings.xml" in nomes:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(_NS + "si"):
                compartilhadas.append("".join(t.text or "" for t in si.iter(_NS + "t")))
        planilhas = sorted(n for n in nomes if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        if not planilhas:
            raise ValueError("Planilha vazia.")
        raiz = ET.fromstring(z.read(planilhas[0]))
    linhas = []
    for row in raiz.iter(_NS + "row"):
        vals: dict[int, object] = {}
        for c in row.iter(_NS + "c"):
            tipo, ref = c.get("t"), c.get("r") or ""
            v = c.find(_NS + "v")
            if tipo == "s" and v is not None:
                val = compartilhadas[int(v.text)]
            elif tipo == "inlineStr":
                val = "".join(t.text or "" for t in c.iter(_NS + "t"))
            elif v is not None and v.text is not None:
                try:
                    val = float(v.text)
                except ValueError:
                    val = v.text
            else:
                val = ""
            vals[_col(ref) if ref else len(vals)] = val
        if vals:
            linhas.append([vals.get(i, "") for i in range(max(vals) + 1)])
    return linhas


def ler_csv(texto: str) -> list[list]:
    amostra = texto[:2000]
    sep = ";" if amostra.count(";") > amostra.count(",") else ","
    return [r for r in csv.reader(io.StringIO(texto), delimiter=sep)]


def ler_arquivo(dados: bytes) -> list[list]:
    if dados[:2] == b"PK":
        return ler_xlsx(dados)
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return ler_csv(dados.decode(enc))
        except UnicodeDecodeError:
            continue
    raise ValueError("Arquivo não reconhecido: use o Excel (.xlsx) ou CSV baixado da Área do Investidor.")


def _num(v) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v or "").replace("R$", "").replace("\xa0", "").strip()
    if not t or t == "-":
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _data(v) -> str | None:
    if isinstance(v, (int, float)) and 20000 < v < 80000:  # número de série do Excel
        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
    t = str(v or "").strip()[:10]
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _ticker(v) -> str | None:
    t = str(v or "").strip().upper().split(" - ")[0].strip()
    if len(t) in (6, 7) and t.endswith("F") and TICKER_RE.match(t[:-1]):
        t = t[:-1]  # mercado fracionário: é o mesmo papel
    if not TICKER_RE.match(t):
        return None
    import regras_ir
    # recibo de subscrição é o papel subscrito, pelo preço da subscrição: entra (e sai, se vendido) no código definitivo.
    # Direito de subscrição (final 1, 2 ou 12) fica com o próprio código: vendido, é lucro inteiro (custo zero).
    return regras_ir.base_do_recibo(t) or t


# ---------------------------------------------------------------- interpretação
def _cabecalho(linhas: list[list]) -> tuple[int, dict[str, int], str]:
    for i, ln in enumerate(linhas[:15]):
        cols = {_norm(c): j for j, c in enumerate(ln) if str(c).strip()}
        if "codigo de negociacao" in cols and ("tipo de movimentacao" in cols or "data do negocio" in cols):
            return i, cols, "negociacao"
        if "produto" in cols and "movimentacao" in cols:
            return i, cols, "movimentacao"
    raise ValueError("Não achei as colunas do extrato da B3 (Negociação ou Movimentação).")


def _pregoes_antes(dia: str, n: int, calendario: list[int]) -> str:
    """Volta n pregões (calendário real da B3 quando houver; senão, só dias úteis)."""
    d = int(dia.replace("-", ""))
    if calendario:
        import bisect
        i = bisect.bisect_left(calendario, d)
        if calendario[-1] >= d and i - n >= 0:
            s = str(calendario[i - n])
            return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    x = date.fromisoformat(dia)
    while n:
        x -= timedelta(days=1)
        if x.weekday() < 5:
            n -= 1
    return x.isoformat()


def _calendario() -> list[int]:
    try:
        import bolsa_historica as bh
        conn = bh.conectar()
        try:
            return [r[0] for r in conn.execute("SELECT data FROM calendario ORDER BY data")]
        finally:
            conn.close()
    except Exception:
        return []


def interpretar(linhas: list[list]) -> dict:
    """Converte as linhas do extrato em movimentações do livro (ainda sem gravar)."""
    i0, cols, formato = _cabecalho(linhas)
    get = lambda ln, *nomes: next((ln[cols[n]] for n in nomes if n in cols and cols[n] < len(ln)), "")  # noqa: E731
    movs, ignoradas, eventos = [], {}, []
    opcoes: list[dict] = []
    leiloes: list[dict] = []
    conversoes: list[dict] = []
    proventos: list[dict] = []
    cal = _calendario() if formato == "movimentacao" else []

    def ignorar(motivo: str):
        ignoradas[motivo] = ignoradas.get(motivo, 0) + 1

    for ln in linhas[i0 + 1:]:
        if not any(str(c).strip() for c in ln):
            continue
        if formato == "negociacao":
            tk = _ticker(get(ln, "codigo de negociacao"))
            dia = _data(get(ln, "data do negocio", "data"))
            tipo = _norm(get(ln, "tipo de movimentacao", "tipo"))
            q, px = _num(get(ln, "quantidade")), _num(get(ln, "preco", "preco unitario"))
            mercado = _norm(get(ln, "mercado"))
            cod = str(get(ln, "codigo de negociacao") or "").strip().upper()
            mo = OPCAO_RE.match(cod)
            if ("opcao" in mercado or "exercicio" in mercado) and (mo or tk) and dia and q and tipo.startswith(("compra", "venda")):
                lado = "compra" if tipo.startswith("compra") else "venda"
                inst = _corretora(get(ln, "instituicao"))
                if "exercicio" in mercado:
                    # exercício: a ação muda de mão pelo preço de exercício; o prêmio da opção entra no custo ou na venda
                    papel = tk if (tk and not mo) else _subjacente(mo.group(1))
                    if not papel:
                        ignorar(f"exercício de opção sem o papel: {cod[:20]}")
                        continue
                    serie = cod[:-1] if mo and cod.endswith("E") and not cod[-2:-1].isalpha() else cod
                    movs.append({"ticker": papel, "data": dia, "tipo": lado, "quantidade": q, "preco": px or 0.0,
                                 "origem": f"B3 negociação (exercício de opção {serie if mo else ''})".replace(" )", ")"),
                                 "instituicao": inst, "opcao": serie if mo else f"*{papel[:4]}"})
                else:
                    opcoes.append({"ticker": cod, "data": dia, "tipo": lado, "quantidade": q, "preco": px or 0.0,
                                   "vencimento": _data(get(ln, "prazo vencimento")) or "", "instituicao": inst,
                                   "origem": "B3 negociação (opção)"})
                continue
            if not tk:
                ignorar(f"não é ação/FII/ETF: {str(get(ln, 'codigo de negociacao'))[:30]}")
                continue
            if not dia or not q:
                ignorar("linha sem data ou quantidade")
                continue
            inst = _corretora(get(ln, "instituicao"))
            if tipo.startswith("compra"):
                movs.append({"ticker": tk, "data": dia, "tipo": "compra", "quantidade": q, "preco": px or 0.0, "origem": "B3 negociação", "instituicao": inst})
            elif tipo.startswith("venda"):
                movs.append({"ticker": tk, "data": dia, "tipo": "venda", "quantidade": q, "preco": px or 0.0, "origem": "B3 negociação", "instituicao": inst})
            else:
                ignorar(f"tipo {tipo or '?'}")
            continue
        # movimentação
        tk = _ticker(get(ln, "produto"))
        mov = _norm(get(ln, "movimentacao"))
        sentido = _norm(get(ln, "entrada saida"))
        credito = sentido.startswith("cred")
        dia = _data(get(ln, "data"))
        q, px = _num(get(ln, "quantidade")), _num(get(ln, "preco unitario"))
        if not tk:
            ignorar(f"não é ação/FII/ETF: {str(get(ln, 'produto'))[:30]}")
            continue
        if not dia:
            ignorar("linha sem data")
            continue
        if mov.startswith("transferencia liquidacao"):
            if not q:
                ignorar("liquidação sem quantidade")
                continue
            prazo = _prazo_liquidacao(dia)
            movs.append({"ticker": tk, "data": _pregoes_antes(dia, prazo, cal), "tipo": "compra" if credito else "venda",
                         "quantidade": q, "preco": px or 0.0, "origem": f"B3 movimentação (data do negócio = liquidação − {prazo} pregões)",
                         "instituicao": _corretora(get(ln, "instituicao"))})
        elif mov.startswith("desdobro") or mov.startswith("grupamento"):
            eventos.append({"ticker": tk, "data": dia, "tipo": "desdobramento" if mov.startswith("desdobro") else "grupamento",
                            "delta": (q or 0.0) * (1 if credito else -1)})
        elif mov.startswith("bonificacao"):
            if q and credito:
                movs.append({"ticker": tk, "data": dia, "tipo": "bonificacao", "quantidade": q, "preco": 0.0, "origem": "B3 movimentação"})
        elif mov.startswith("fracao em ativos"):
            if q and not credito:  # fração que a B3 leiloou: sai da posição (o dinheiro vem no "leilão de fração")
                movs.append({"ticker": tk, "data": dia, "tipo": "venda", "quantidade": q, "preco": 0.0, "origem": "B3 movimentação (fração)"})
        elif mov.startswith("leilao de fracao") and credito:
            valor = _num(get(ln, "valor da operacao", "valor"))
            if not valor and q and px:
                valor = q * px
            leiloes.append({"ticker": tk, "data": dia, "quantidade": q or 0.0, "valor": valor or 0.0})
        elif mov.startswith("recibo de subscricao") and credito:
            # subscrição exercida: o recibo (já no código definitivo) entra como compra pelo preço da subscrição. As linhas
            # de "Atualização" (recibo → papel) e de exercício do direito não mudam nada e são ignoradas
            if not q:
                ignorar("recibo sem quantidade")
                continue
            valor = _num(get(ln, "valor da operacao", "valor"))
            preco = px or (valor / q if valor else 0.0)
            movs.append({"ticker": tk, "data": dia, "tipo": "compra", "quantidade": q, "preco": preco or 0.0,
                         "origem": "B3 movimentação (subscrição)" if preco else "B3 movimentação (subscrição sem preço: informe o preço pago)",
                         "instituicao": _corretora(get(ln, "instituicao"))})
        elif (mov.startswith("incorporacao") or mov.startswith("atualizacao")) and q:
            # incorporação ou troca de código: sai um papel e entra outro no mesmo dia; o custo passa de um para o outro
            conversoes.append({"ticker": tk, "data": dia, "tipo": "incorporacao_entrada" if credito else "incorporacao_saida",
                               "quantidade": q, "preco": 0.0, "origem": f"B3 movimentação ({'incorporação' if mov.startswith('incorporacao') else 'atualização'})",
                               "instituicao": _corretora(get(ln, "instituicao"))})
        elif mov.startswith("resgate") and q and not credito:
            movs.append({"ticker": tk, "data": dia, "tipo": "venda", "quantidade": q, "preco": px or 0.0, "origem": "B3 movimentação (resgate)"})
        elif credito and any(mov.startswith(p) for p in ("dividendo", "juros sobre capital", "rendimento")):
            # o que de fato caiu na conta: vira a referência dos proventos na declaração (a memória da bolsa é estimativa)
            valor = _num(get(ln, "valor da operacao", "valor"))
            if valor:
                proventos.append({"ticker": tk, "data": dia, "tipo": "jcp" if mov.startswith("juros") else "rendimento" if mov.startswith("rendimento") else "dividendo",
                                  "quantidade": q or 0.0, "valor_unitario": px or 0.0, "valor": valor, "instituicao": _corretora(get(ln, "instituicao"))})
            else:
                ignorar("provento sem valor")
        elif any(mov.startswith(p) for p in ("leilao de fracao", "amortizacao", "restituicao")):
            ignorar("capital devolvido (amortização e restituição entram pela memória da bolsa)")
        else:
            ignorar(f"movimentação {mov or '?'}")
    # conversão só vale com as duas pontas no mesmo dia (sai um papel, entra outro); a ponta solta não muda nada
    for dia in sorted({c["data"] for c in conversoes}):
        do_dia = [c for c in conversoes if c["data"] == dia]
        sai = [c for c in do_dia if c["tipo"] == "incorporacao_saida"]
        entra = [c for c in do_dia if c["tipo"] == "incorporacao_entrada"]
        mesmo = {c["ticker"] for c in sai} == {c["ticker"] for c in entra} and \
            all(abs(sum(x["quantidade"] for x in sai if x["ticker"] == t) - sum(x["quantidade"] for x in entra if x["ticker"] == t)) < 1e-9
                for t in {c["ticker"] for c in sai})
        if sai and entra and not mesmo:
            movs.extend(sai + entra)
        else:
            for c in do_dia:
                ignorar("conversão sem as duas pontas no mesmo dia" if not (sai and entra) else "atualização do recibo para o papel (já contado na subscrição)")
    sobrando = _precificar_fracoes(movs, leiloes)
    return {"formato": formato, "movs": movs, "eventos": eventos, "ignoradas": ignoradas, "leiloes": sobrando, "proventos": proventos,
            "opcoes": opcoes}


def _subjacente(raiz: str) -> str | None:
    """Papel de uma opção pela raiz do código (PETR → PETR4): entre os papéis da raiz no histórico da B3, o mais
    negociado no último ano, que é onde as opções são lançadas. Sem o histórico, o catálogo (PN, depois ON, depois unit)."""
    raiz = (raiz or "").upper()
    try:
        import bolsa_historica as bh
        c = bh.conectar()
        try:
            r = c.execute("SELECT a.ticker FROM ativo_b3 a LEFT JOIN pregao p ON p.ticker = a.ticker AND p.data >= "
                          "(SELECT COALESCE(MAX(data), 0) - 10000 FROM pregao) WHERE a.ticker GLOB ? AND a.codbdi IN ('02', '14') "
                          "AND length(a.ticker) <= 6 GROUP BY a.ticker ORDER BY COALESCE(SUM(p.volume), 0) DESC, a.ultimo_pregao DESC LIMIT 1",
                          (raiz + "[0-9]*",)).fetchone()
        finally:
            c.close()
        if r:
            return r[0]
    except Exception:
        pass
    try:
        with conectar() as c:
            tks = {row[0] for row in c.execute("SELECT ticker FROM mercado_ativos WHERE ticker GLOB ?", (raiz + "[0-9]*",))}
    except Exception:
        tks = set()
    return next((raiz + f for f in ("4", "3", "11", "5", "6") if raiz + f in tks), None)


def _corretora(v) -> str:
    import regras_ir
    return regras_ir.nome_corretora(v)


def _prazo_liquidacao(dia_liquidacao: str) -> int:
    """A B3 liquidava em D+3 e passou a D+2 nos negócios de 27/05/2019 em diante (liquidados a partir de 29/05/2019,
    mesmo dia dos negócios de 24/05, ainda em D+3: esse único dia fica com D+2)."""
    return 3 if dia_liquidacao < "2019-05-29" else 2


def _precificar_fracoes(movs: list[dict], leiloes: list[dict]) -> list[dict]:
    """A fração debitada chega sem preço; o dinheiro dela vem semanas depois na linha "Leilão de fração". Junta as duas
    para a venda da fração ter o preço que de fato pagaram. Sem a linha do leilão (ainda não saiu, ou o período baixado
    não pega), usa o fechamento do dia; sem isso, a venda fica sem preço e o imposto a deixa de fora com aviso."""
    usados = set()
    for m in movs:
        if m["origem"] != "B3 movimentação (fração)" or m["preco"]:
            continue
        cand = [(i, l) for i, l in enumerate(leiloes) if i not in usados and l["ticker"] == m["ticker"] and l["valor"] > 0
                and m["data"] <= l["data"] <= (date.fromisoformat(m["data"]) + timedelta(days=120)).isoformat()]
        cand.sort(key=lambda x: (abs(x[1]["quantidade"] - m["quantidade"]) > 1e-6, x[1]["data"]))
        if cand:
            i, l = cand[0]
            usados.add(i)
            m["preco"] = round(l["valor"] / m["quantidade"], 6)
            m["origem"] = "B3 movimentação (fração, preço do leilão)"
            continue
        try:
            import livro_eventos
            px = livro_eventos._preco_no_dia(m["ticker"], m["data"])
        except Exception:
            px = None
        if px:
            m["preco"] = round(px, 6)
            m["origem"] = "B3 movimentação (fração, preço do fechamento: o leilão não está no extrato)"
    return [l for i, l in enumerate(leiloes) if i not in usados and l["valor"] > 0]


def _posicao(movs: list[dict], ate: str) -> float:
    q = 0.0
    for m in sorted(movs, key=lambda m: (m["data"], m["tipo"] not in ("desdobramento", "grupamento"))):
        if m["data"] > ate:
            break
        import livro
        q = livro.aplicar(q, m["tipo"], m["quantidade"], piso_zero=True)
    return q


def _resolver_eventos(movs: list[dict], eventos: list[dict], existentes: dict[str, list[dict]]) -> tuple[list, list]:
    """Desdobro/grupamento: ações creditadas/debitadas -> fator, com a posição do papel no dia anterior."""
    agrup: dict[tuple, float] = {}
    for e in eventos:
        agrup[(e["ticker"], e["data"], e["tipo"])] = agrup.get((e["ticker"], e["data"], e["tipo"]), 0.0) + e["delta"]
    novos, problemas = [], []
    for (tk, dia, tipo), delta in sorted(agrup.items(), key=lambda x: x[0][1]):
        base = existentes.get(tk, []) + [m for m in movs + novos if m["ticker"] == tk]
        antes = _posicao(base, (date.fromisoformat(dia) - timedelta(days=1)).isoformat())
        depois = antes + delta
        if antes <= 0 or depois <= 0:
            problemas.append(f"{tipo} de {tk} em {dia}: sem posição anterior no livro para calcular a proporção")
            continue
        fator = depois / antes if tipo == "desdobramento" else antes / depois
        if fator <= 1:
            problemas.append(f"{tipo} de {tk} em {dia}: a quantidade não bate ({antes:g} → {depois:g})")
            continue
        novos.append({"ticker": tk, "data": dia, "tipo": tipo, "quantidade": round(fator, 6), "preco": 0.0,
                      "origem": f"B3 movimentação ({antes:g} → {depois:g} ações)"})
    return novos, problemas


def _gravar_opcoes(conn, opcoes: list[dict], agora: str) -> int:
    """Negócios com opções na tabela própria. O mesmo arquivo de novo não duplica: cada negócio igual (dia, código, lado,
    quantidade, preço e corretora) só entra o tanto de vezes que falta (dois negócios iguais no mesmo dia continuam dois)."""
    from db import SQL_OPCOES_NEGOCIOS
    conn.execute(SQL_OPCOES_NEGOCIOS)
    chave = lambda tk, d, t, q, px, inst: (tk, d, t, round(float(q), 6), round(float(px), 6), inst or "")  # noqa: E731
    ja: dict[tuple, int] = {}
    for row in conn.execute("SELECT ticker, data, tipo, quantidade, preco_unitario, instituicao FROM opcoes_negocios"):
        k = chave(*row)
        ja[k] = ja.get(k, 0) + 1
    novos = []
    for o in opcoes:
        k = chave(o["ticker"], o["data"], o["tipo"], o["quantidade"], o["preco"], o["instituicao"])
        if ja.get(k, 0) > 0:
            ja[k] -= 1
            continue
        novos.append(o)
    conn.executemany("INSERT INTO opcoes_negocios (ticker, data, tipo, quantidade, preco_unitario, vencimento, instituicao, observacao, criado_em) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [(o["ticker"], o["data"], o["tipo"], o["quantidade"], o["preco"], o["vencimento"],
                                                            o["instituicao"] or "", o["origem"], agora) for o in novos])
    return len(novos)


def importar_extrato_b3(dados: bytes, db_path: str | None = None) -> dict:
    try:
        linhas = ler_arquivo(dados)
        r = interpretar(linhas)
    except (ValueError, zipfile.BadZipFile, ET.ParseError) as e:
        return {"ok": False, "erro": str(e)}
    proventos_gravados = 0
    with conectar(db_path) as conn:
        if r.get("proventos"):
            conn.execute("""CREATE TABLE IF NOT EXISTS proventos_extrato (
                                ticker TEXT NOT NULL, data TEXT NOT NULL, tipo TEXT NOT NULL, quantidade REAL DEFAULT 0,
                                valor_unitario REAL DEFAULT 0, valor REAL NOT NULL, instituicao TEXT DEFAULT '', importado_em TEXT NOT NULL,
                                PRIMARY KEY (ticker, data, tipo, instituicao, quantidade, valor))""")
        for p in r.get("proventos") or []:   # mesma linha de novo (outro arquivo do mesmo período) não duplica
            cur = conn.execute("INSERT OR IGNORE INTO proventos_extrato (ticker, data, tipo, quantidade, valor_unitario, valor, instituicao, importado_em) "
                               "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (p["ticker"], p["data"], p["tipo"], p["quantidade"], p["valor_unitario"],
                                                                 round(p["valor"], 2), p["instituicao"], agora_iso()))
            proventos_gravados += cur.rowcount
    with conectar(db_path) as conn:
        existentes: dict[str, list[dict]] = {}
        contagem: dict[tuple, int] = {}
        saldo_dia: dict[tuple, float] = {}       # (papel, dia, compra|venda) → quanto já está no livro
        sem_preco: dict[tuple, list[int]] = {}   # vendas gravadas a R$ 0 (fração de importação antiga)
        no_arquivo = {m["ticker"] for m in r["movs"]} | {e["ticker"] for e in r["eventos"]}
        tapa_buraco: dict[str, str] = {}   # papel → data que a pessoa informou ao digitar a posição sem extrato
        for row in conn.execute("SELECT id, ticker, data FROM movimentacoes WHERE observacao LIKE 'posição inicial%'"):
            if row[1] in no_arquivo:
                tapa_buraco[row[1]] = min(tapa_buraco.get(row[1], "9999"), row[2])
        if tapa_buraco:
            conn.executemany("DELETE FROM movimentacoes WHERE ticker = ? AND observacao LIKE 'posição inicial%'", [(tk,) for tk in tapa_buraco])
        sem_corretora: dict[tuple, list[int]] = {}   # linha gravada antes de o app guardar a corretora
        for row in conn.execute("SELECT id, ticker, data, tipo, quantidade, preco_unitario, COALESCE(instituicao, '') FROM movimentacoes"):
            mid, tk, d, t, q, px = row[0], row[1], row[2], row[3], float(row[4]), float(row[5] or 0)
            if t in ("compra", "venda") and not row[6]:
                sem_corretora.setdefault((tk, d, t, round(q, 6)), []).append(mid)
            existentes.setdefault(tk, []).append({"ticker": tk, "data": d, "tipo": t, "quantidade": q})
            k = (tk, d, t, round(q, 6))
            contagem[k] = contagem.get(k, 0) + 1
            if t in ("compra", "venda"):
                saldo_dia[(tk, d, t)] = saldo_dia.get((tk, d, t), 0.0) + q
            if t == "venda" and px <= 0:
                sem_preco.setdefault(k, []).append(mid)
        repetidas = 0
        precos_corrigidos = 0

        def corrigir_preco(m: dict) -> None:
            """A mesma fração já estava no livro sem preço: agora o arquivo traz o preço, então ele entra na linha que existe."""
            nonlocal precos_corrigidos
            ids = sem_preco.get((m["ticker"], m["data"], m["tipo"], round(m["quantidade"], 6)))
            if m["tipo"] == "venda" and m.get("preco") and ids:
                conn.execute("UPDATE movimentacoes SET preco_unitario = ?, valor_total = ?, observacao = ? WHERE id = ?",
                             (m["preco"], round(m["quantidade"] * m["preco"], 4), m["origem"], ids.pop()))
                precos_corrigidos += 1

        def sem_repetidas(ms: list[dict]) -> list[dict]:
            """O que já está no livro não entra de novo. Compra e venda contam pela soma do dia no papel: o extrato de
            Negociação traz cada negócio (100 + 50) e o de Movimentação a liquidação do dia somada (150), e os dois
            são o mesmo negócio. Duas compras iguais no mesmo dia continuam valendo: só pula o que o livro já cobre."""
            nonlocal repetidas
            out = []
            for m in sorted(ms, key=lambda m: m["data"]):
                k = (m["ticker"], m["data"], m["tipo"], round(m["quantidade"], 6))
                kd = (m["ticker"], m["data"], m["tipo"])
                if contagem.get(k, 0) > 0:
                    contagem[k] -= 1
                    if kd in saldo_dia:
                        saldo_dia[kd] = max(0.0, saldo_dia[kd] - m["quantidade"])
                    repetidas += 1
                    corrigir_preco(m)
                    ids = sem_corretora.get(k)
                    if m.get("instituicao") and ids:
                        conn.execute("UPDATE movimentacoes SET instituicao = ? WHERE id = ?", (m["instituicao"], ids.pop(0)))
                    continue
                if m["tipo"] in ("compra", "venda") and saldo_dia.get(kd, 0.0) > 1e-9:
                    coberto = min(saldo_dia[kd], m["quantidade"])
                    saldo_dia[kd] -= coberto
                    if m["quantidade"] - coberto <= 1e-9:
                        repetidas += 1
                        continue
                    m = {**m, "quantidade": round(m["quantidade"] - coberto, 6)}   # só a parte que o livro ainda não tem
                out.append(m)
            return out
        # primeiro tira o que já está no livro; só então calcula a proporção de desdobros com a posição verdadeira
        gravar = sem_repetidas(r["movs"])
        eventos, problemas = _resolver_eventos(gravar, r["eventos"], existentes)
        gravar += sem_repetidas(eventos)
        todos = r["movs"] + eventos
        for l in r.get("leiloes") or []:
            alvo = conn.execute(
                "SELECT id, quantidade FROM movimentacoes WHERE ticker = ? AND tipo = 'venda' AND COALESCE(preco_unitario, 0) <= 0 "
                "AND data <= ? AND data >= ? ORDER BY ABS(quantidade - ?), data DESC LIMIT 1",
                (l["ticker"], l["data"], (date.fromisoformat(l["data"]) - timedelta(days=120)).isoformat(), l["quantidade"])).fetchone()
            if alvo and float(alvo[1]) > 0:
                px = round(l["valor"] / float(alvo[1]), 6)
                conn.execute("UPDATE movimentacoes SET preco_unitario = ?, valor_total = ?, observacao = ? WHERE id = ?",
                             (px, round(l["valor"], 4), "B3 movimentação (fração, preço do leilão)", alvo[0]))
                precos_corrigidos += 1
        agora = agora_iso()
        conn.executemany(
            """INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, moeda, observacao, criado_em, instituicao, opcao)
               VALUES (?, ?, ?, ?, ?, ?, 'BRL', ?, ?, ?, ?)""",
            [(m["ticker"], m["data"], m["tipo"], m["quantidade"], m["preco"], round(m["quantidade"] * m["preco"], 4),
              m["origem"], agora, m.get("instituicao") or "", m.get("opcao") or "") for m in gravar])
        # exercício que já estava no livro (pelo extrato de Movimentação, sem o código da opção): ganha o vínculo
        for m in r["movs"]:
            if m.get("opcao") and m not in gravar:
                conn.execute("UPDATE movimentacoes SET opcao = ? WHERE id = (SELECT id FROM movimentacoes WHERE ticker = ? AND data = ? "
                             "AND tipo = ? AND COALESCE(opcao, '') = '' ORDER BY ABS(quantidade - ?) LIMIT 1)",
                             (m["opcao"], m["ticker"], m["data"], m["tipo"], m["quantidade"]))
        opcoes_gravadas = _gravar_opcoes(conn, r.get("opcoes") or [], agora)
    # a posição digitada à mão era o lugar do extrato que faltava: o que o extrato agora explica sai; o resto (compras
    # anteriores ao período baixado) volta com a data que a pessoa informou
    refeitas = []
    if tapa_buraco:
        import lancamentos
        with conectar(db_path) as conn:
            primeira = {row[0]: row[1] for row in conn.execute(
                "SELECT ticker, MIN(data) FROM movimentacoes WHERE tipo IN ('compra', 'bonificacao', 'incorporacao_entrada') GROUP BY ticker")}
        for tk, d0 in sorted(tapa_buraco.items()):
            if d0 < primeira.get(tk, "9999"):
                rr = lancamentos.registrar_inicial(tk, d0, db_path=db_path)
                if rr.get("ok") and not rr.get("ja_estava"):
                    refeitas.append(tk)
    with conectar(db_path) as conn:
        # posição do livro x carteira cadastrada
        livro: dict[str, list[dict]] = {}
        for row in conn.execute("SELECT ticker, data, tipo, quantidade FROM movimentacoes"):
            livro.setdefault(row[0], []).append({"ticker": row[0], "data": row[1], "tipo": row[2], "quantidade": float(row[3])})
        carteira = {row[0]: float(row[1]) for row in conn.execute(
            "SELECT ticker, SUM(quantidade) FROM ativos WHERE classe != 'renda_fixa' GROUP BY ticker")}
    hoje = date.today().isoformat()
    afetados = sorted({m["ticker"] for m in todos})
    divergencias = []
    try:   # a mesma conta do imposto e da carteira: com desdobramentos e bonificações da memória da bolsa
        import imposto
        hoje_livro = imposto.posicao_em(imposto.processar(imposto._movimentos_completos())["posicoes"], hoje)
    except Exception:
        hoje_livro = None
    for tk in afetados:
        q_livro = round(float((hoje_livro.get(tk) or {}).get("qtd") or 0.0) if hoje_livro is not None else _posicao(livro.get(tk, []), hoje), 4)
        q_cart = carteira.get(tk)
        import regras_ir
        if regras_ir.eh_direito_de_subscricao(tk) and q_livro <= 1e-9 and not q_cart:
            continue   # direito recebido e vendido: não é posição da carteira
        if q_cart is None or abs(q_cart - q_livro) > 1e-6:
            divergencias.append({"ticker": tk, "extrato": q_livro, "carteira": q_cart})
    try:
        from dividendos import aplicar_extrato_nos_proventos, recalcular_elegibilidade_proventos
        for tk in {m["ticker"] for m in gravar}:
            recalcular_elegibilidade_proventos(tk, db_path=db_path)
        if proventos_gravados:
            aplicar_extrato_nos_proventos(db_path)
    except Exception:
        pass
    return {
        "ok": True, "formato": r["formato"], "importadas": len(gravar) + opcoes_gravadas, "repetidas": repetidas, "precos_corrigidos": precos_corrigidos,
        "opcoes_importadas": opcoes_gravadas,
        "proventos_do_extrato": proventos_gravados,
        "posicao_digitada_substituida": sorted(tapa_buraco), "posicao_digitada_mantida": refeitas,
        "ignoradas": [{"motivo": k, "linhas": v} for k, v in sorted(r["ignoradas"].items(), key=lambda x: -x[1])],
        "problemas": problemas, "divergencias": divergencias, "ativos": afetados,
    }


def importar_extrato_b3_base64(conteudo: str, db_path: str | None = None) -> dict:
    try:
        dados = base64.b64decode(conteudo.split(",", 1)[-1], validate=False)
    except (ValueError, TypeError):
        return {"ok": False, "erro": "Arquivo inválido."}
    if len(dados) > 20 * 1024 * 1024:
        return {"ok": False, "erro": "Arquivo grande demais (máximo 20 MB)."}
    return importar_extrato_b3(dados, db_path=db_path)


def montar_carteira_do_livro(db_path: str | None = None) -> dict:
    """Carteira = posição do livro (extratos importados) hoje: quantidade e preço médio pela mesma conta do imposto.

    Tira os ativos de exemplo; renda fixa e ativos cadastrados à mão que não estão no livro ficam como estão.
    Ação explícita do usuário (botão), nunca automática: a carteira cadastrada é dele."""
    from classes_carteira import classe_da_carteira
    import imposto
    from identidade import identificar_ativo
    movs = imposto._movimentos_completos()
    if not movs:
        return {"ok": False, "erro": "Nenhum extrato importado ainda."}
    pos = imposto.posicao_em(imposto.processar(movs)["posicoes"], date.today().isoformat())
    abertas = {tk: p for tk, p in pos.items() if p.get("qtd", 0) > 1e-9 and not OPCAO_RE.match(tk)}   # opção não é posição da carteira
    agora = agora_iso()
    with conectar(db_path) as conn:
        removidos = conn.execute("DELETE FROM ativos WHERE exemplo = 1").rowcount
        zerados = 0
        no_livro = {tk for tk in pos}
        for (tk,) in conn.execute("SELECT DISTINCT ticker FROM ativos WHERE classe != 'renda_fixa'").fetchall():
            if tk in no_livro and tk not in abertas:   # vendido por completo no livro
                conn.execute("DELETE FROM ativos WHERE ticker = ? AND classe != 'renda_fixa'", (tk,))
                zerados += 1
        for tk, p in sorted(abertas.items()):
            pm = round(p["custo"] / p["qtd"], 6)
            existe = conn.execute("SELECT id FROM ativos WHERE ticker = ? AND classe != 'renda_fixa'", (tk,)).fetchone()
            if existe:
                conn.execute("UPDATE ativos SET quantidade = ?, preco_medio = ?, exemplo = 0 WHERE id = ?", (p["qtd"], pm, existe[0]))
                continue
            m = conn.execute("SELECT nome_comercial, classe, setor FROM mercado_ativos WHERE ticker = ?", (tk,)).fetchone()
            if m:
                nome, classe, setor = m[0] or tk, m[1] or "acao_br", m[2] or "Geral"
            else:
                try:
                    ident = identificar_ativo(tk)
                except Exception:
                    ident = {}
                nome, classe, setor = ident.get("companhia") or tk, ident.get("classe") or "acao_br", ident.get("setor_nome") or "Geral"
            classe = classe_da_carteira(classe)   # a mesma regra do lançamento manual (ETF tem classe própria)
            conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                         (tk, nome, classe, setor, p["qtd"], pm, agora))
    try:
        import vivo
        vivo.invalidar()
    except Exception:
        pass
    return {"ok": True, "posicoes": [{"ticker": tk, "quantidade": p["qtd"], "preco_medio": round(p["custo"] / p["qtd"], 4)} for tk, p in sorted(abertas.items())],
            "exemplos_removidos": removidos, "vendidos_removidos": zerados}
