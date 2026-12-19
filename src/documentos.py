import json
import re
import urllib.request
from db import conectar, agora_iso

HEADERS = {"User-Agent": "Mozilla/5.0 (Carteirada-PDF/0.1)"}

ALERTAS_REGRAS = [
    ("Inadimplência / Calote", "critico", r"\b(inadimpl[eê]nc|calote|atraso no pagamento|parcela vencida|execu[cç][aã]o de garantia|recupera[cç][aã]o judicial)\b"),
    ("Dividendo / Provento", "positivo", r"\b(dividendo|jcp|juros sobre capital|rendimento por cota|distribui[cç][aã]o de rendimentos|data-base)\b"),
    ("Emissão / Diluição", "atencao", r"\b(emiss[aã]o de cotas|aumento de capital|subscri[cç][aã]o|follow-on|dilui[cç][aã]o)\b"),
    ("Grupamento / Desdobramento", "atencao", r"\b(grupamento|desdobramento|split|inplit)\b"),
    ("Dívida / Alavancagem", "atencao", r"\b(alavancagem|d[ií]vida l[ií]quida|deb[eê]nture|covenant|reperfilamento)\b"),
    ("Processo / Investigação", "critico", r"\b(investiga[cç][aã]o|processo administrativo|multa cvm|bloqueio judicial|arbitragem)\b"),
    ("Aquisição / Venda de Ativo", "info", r"\b(aquisi[cç][aã]o|aliena[cç][aã]o|venda de im[oó]vel|fus[aã]o|incorpora[cç][aã]o)\b"),
]


def _extrair_texto_pdf_bytes(raw: bytes) -> tuple[str, int]:
    """Extrai texto usando PyMuPDF se disponivel; fallback para regex simples em streams de texto."""
    try:
        import pymupdf  # type: ignore

        doc = pymupdf.open(stream=raw, filetype="pdf")
        partes = [p.get_text("text") for p in doc[:25]]
        n = len(doc)
        doc.close()
        return "\n".join(partes), n
    except Exception:
        # Fallback sem dependencias externas: extrai strings legiveis basicas
        txt = raw.decode("latin1", errors="ignore")
        pedacos = re.findall(r"\(([^()]{4,200})\)", txt)
        limpo = " ".join(p for p in pedacos if re.search(r"[A-Za-zÀ-Úà-ú]{3,}", p))
        return limpo[:20000], 0


def detectar_alertas(texto: str) -> list[dict]:
    low = texto.lower()
    achados = []
    for rotulo, nivel, pat in ALERTAS_REGRAS:
        matches = list(re.finditer(pat, low))
        if matches:
            ini = max(0, matches[0].start() - 70)
            fim = min(len(texto), matches[0].end() + 110)
            evidencia = re.sub(r"\s+", " ", texto[ini:fim]).strip()
            achados.append(
                {
                    "rotulo": rotulo,
                    "nivel": nivel,
                    "ocorrencias": len(matches),
                    "evidencia": evidencia,
                }
            )
    return achados


def analisar_documento(ticker: str, titulo: str, url: str = "", texto_colado: str = "") -> dict:
    tk = (ticker or "GERAL").strip().upper()
    tit = (titulo or f"Documento {tk}").strip()
    paginas = 0
    texto = (texto_colado or "").strip()

    if not texto and url:
        req = urllib.request.Request(url.strip(), headers=HEADERS)
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read(15_000_000)
        if raw[:4] == b"%PDF" or url.lower().endswith(".pdf"):
            texto, paginas = _extrair_texto_pdf_bytes(raw)
        else:
            texto = re.sub(r"<[^>]+>", " ", raw.decode("utf-8", errors="ignore"))
            texto = re.sub(r"\s+", " ", texto).strip()

    if not texto:
        return {"ok": False, "erro": "Não foi possível extrair texto. Cole o texto do comunicado ou informe um link PDF válido."}

    alertas = detectar_alertas(texto)
    trecho = re.sub(r"\s+", " ", texto).strip()[:600]
    now = agora_iso()

    with conectar() as conn:
        cur = conn.execute(
            """
            INSERT INTO documentos (ticker, titulo, url, alertas, trecho, paginas, criado_em)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (tk, tit, url.strip(), json.dumps(alertas, ensure_ascii=False), trecho, paginas, now),
        )
        doc_id = cur.lastrowid

    return {
        "ok": True,
        "id": doc_id,
        "ticker": tk,
        "titulo": tit,
        "paginas": paginas,
        "alertas": alertas,
        "trecho": trecho,
        "criado_em": now,
    }


def listar_documentos() -> list[dict]:
    with conectar() as conn:
        rows = conn.execute("SELECT * FROM documentos ORDER BY id DESC LIMIT 30").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["alertas"] = json.loads(d["alertas"] or "[]")
        out.append(d)
    return out
