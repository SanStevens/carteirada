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
- Linha que não é ação/FII/ETF (Tesouro, CDB, direitos de subscrição, empréstimo de ações, transferência entre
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

TICKER_RE = re.compile(r"^[A-Z]{4}\d{1,2}[A-Z]?$")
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
    if t[4:6] in ("12", "13", "14", "15") and len(t) == 6:
        return None  # direitos e recibos de subscrição: não são a ação ainda
    return t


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
            if not tk:
                ignorar(f"não é ação/FII/ETF: {str(get(ln, 'codigo de negociacao'))[:30]}")
                continue
            if not dia or not q:
                ignorar("linha sem data ou quantidade")
                continue
            if tipo.startswith("compra"):
                movs.append({"ticker": tk, "data": dia, "tipo": "compra", "quantidade": q, "preco": px or 0.0, "origem": "B3 negociação"})
            elif tipo.startswith("venda"):
                movs.append({"ticker": tk, "data": dia, "tipo": "venda", "quantidade": q, "preco": px or 0.0, "origem": "B3 negociação"})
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
            movs.append({"ticker": tk, "data": _pregoes_antes(dia, 2, cal), "tipo": "compra" if credito else "venda",
                         "quantidade": q, "preco": px or 0.0, "origem": "B3 movimentação (data do negócio = liquidação − 2 pregões)"})
        elif mov.startswith("desdobro") or mov.startswith("grupamento"):
            eventos.append({"ticker": tk, "data": dia, "tipo": "desdobramento" if mov.startswith("desdobro") else "grupamento",
                            "delta": (q or 0.0) * (1 if credito else -1)})
        elif mov.startswith("bonificacao"):
            if q and credito:
                movs.append({"ticker": tk, "data": dia, "tipo": "bonificacao", "quantidade": q, "preco": 0.0, "origem": "B3 movimentação"})
        elif mov.startswith("fracao em ativos"):
            if q and not credito:  # fração que a B3 leiloou: sai da posição (o dinheiro vem no "leilão de fração")
                movs.append({"ticker": tk, "data": dia, "tipo": "venda", "quantidade": q, "preco": 0.0, "origem": "B3 movimentação (fração)"})
        elif mov.startswith("resgate") and q and not credito:
            movs.append({"ticker": tk, "data": dia, "tipo": "venda", "quantidade": q, "preco": px or 0.0, "origem": "B3 movimentação (resgate)"})
        elif any(mov.startswith(p) for p in ("dividendo", "juros sobre capital", "rendimento", "leilao de fracao",
                                             "amortizacao", "restituicao")):
            ignorar("provento em dinheiro (a renda é calculada pela memória da bolsa)")
        else:
            ignorar(f"movimentação {mov or '?'}")
    return {"formato": formato, "movs": movs, "eventos": eventos, "ignoradas": ignoradas}


def _posicao(movs: list[dict], ate: str) -> float:
    q = 0.0
    for m in sorted(movs, key=lambda m: (m["data"], m["tipo"] not in ("desdobramento", "grupamento"))):
        if m["data"] > ate:
            break
        t, x = m["tipo"], m["quantidade"]
        if t in ("compra", "bonificacao"):
            q += x
        elif t == "venda":
            q = max(0.0, q - x)
        elif t == "desdobramento":
            q *= x
        elif t == "grupamento":
            q /= x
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


def importar_extrato_b3(dados: bytes, db_path: str | None = None) -> dict:
    try:
        linhas = ler_arquivo(dados)
        r = interpretar(linhas)
    except (ValueError, zipfile.BadZipFile, ET.ParseError) as e:
        return {"ok": False, "erro": str(e)}
    with conectar(db_path) as conn:
        existentes: dict[str, list[dict]] = {}
        contagem: dict[tuple, int] = {}
        for row in conn.execute("SELECT ticker, data, tipo, quantidade FROM movimentacoes"):
            tk, d, t, q = row[0], row[1], row[2], float(row[3])
            existentes.setdefault(tk, []).append({"ticker": tk, "data": d, "tipo": t, "quantidade": q})
            k = (tk, d, t, round(q, 6))
            contagem[k] = contagem.get(k, 0) + 1
        repetidas = 0

        def sem_repetidas(ms: list[dict]) -> list[dict]:
            nonlocal repetidas
            out = []
            for m in sorted(ms, key=lambda m: m["data"]):
                k = (m["ticker"], m["data"], m["tipo"], round(m["quantidade"], 6))
                if contagem.get(k, 0) > 0:
                    contagem[k] -= 1
                    repetidas += 1
                    continue
                out.append(m)
            return out
        # primeiro tira o que já está no livro; só então calcula a proporção de desdobros com a posição verdadeira
        gravar = sem_repetidas(r["movs"])
        eventos, problemas = _resolver_eventos(gravar, r["eventos"], existentes)
        gravar += sem_repetidas(eventos)
        todos = r["movs"] + eventos
        agora = agora_iso()
        conn.executemany(
            """INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, moeda, observacao, criado_em)
               VALUES (?, ?, ?, ?, ?, ?, 'BRL', ?, ?)""",
            [(m["ticker"], m["data"], m["tipo"], m["quantidade"], m["preco"], round(m["quantidade"] * m["preco"], 4),
              m["origem"], agora) for m in gravar])
        # posição do livro x carteira cadastrada
        livro: dict[str, list[dict]] = {}
        for row in conn.execute("SELECT ticker, data, tipo, quantidade FROM movimentacoes"):
            livro.setdefault(row[0], []).append({"ticker": row[0], "data": row[1], "tipo": row[2], "quantidade": float(row[3])})
        carteira = {row[0]: float(row[1]) for row in conn.execute(
            "SELECT ticker, SUM(quantidade) FROM ativos WHERE classe != 'renda_fixa' GROUP BY ticker")}
    hoje = date.today().isoformat()
    afetados = sorted({m["ticker"] for m in todos})
    divergencias = []
    for tk in afetados:
        q_livro = round(_posicao(livro.get(tk, []), hoje), 4)
        q_cart = carteira.get(tk)
        if q_cart is None or abs(q_cart - q_livro) > 1e-6:
            divergencias.append({"ticker": tk, "extrato": q_livro, "carteira": q_cart})
    try:
        from dividendos import recalcular_elegibilidade_proventos
        for tk in {m["ticker"] for m in gravar}:
            recalcular_elegibilidade_proventos(tk, db_path=db_path)
    except Exception:
        pass
    return {
        "ok": True, "formato": r["formato"], "importadas": len(gravar), "repetidas": repetidas,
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
    import imposto
    from identidade import identificar_ativo
    movs = imposto._movimentos_completos()
    if not movs:
        return {"ok": False, "erro": "Nenhum extrato importado ainda."}
    pos = imposto.posicao_em(imposto.processar(movs)["posicoes"], date.today().isoformat())
    abertas = {tk: p for tk, p in pos.items() if p.get("qtd", 0) > 1e-9}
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
            # classes da carteira: as mesmas do cadastro (Ação Brasil, FII/Fiagro, Exterior/ETF Dólar)
            classe = {"fiagro": "fii", "fi_infra": "fii", "bdr": "exterior"}.get(classe, classe)
            if classe not in ("acao_br", "fii", "exterior", "cripto", "renda_fixa"):
                classe = "acao_br"   # ETF de bolsa brasileira e unit: renda variável Brasil
            conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
                         (tk, nome, classe, setor, p["qtd"], pm, agora))
    try:
        import vivo
        vivo.invalidar()
    except Exception:
        pass
    return {"ok": True, "posicoes": [{"ticker": tk, "quantidade": p["qtd"], "preco_medio": round(p["custo"] / p["qtd"], 4)} for tk, p in sorted(abertas.items())],
            "exemplos_removidos": removidos, "vendidos_removidos": zerados}
