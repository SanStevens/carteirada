"""Tesouro Direto a mercado: quanto o título vale se você vender hoje, pelo preço público do Tesouro Nacional.

Na curva (a taxa que você contratou) é o que o título paga se você levar até o vencimento. A mercado é o que o Tesouro
paga se você vender antes: num IPCA+ ou Prefixado, juro do mercado subiu, o título vale menos; juro caiu, vale mais.
O patrimônio da carteira usa o valor a mercado, porque é o dinheiro que existe hoje. A curva continua na tela.

Fonte: "Preços e taxas dos títulos ofertados pelo Tesouro Direto", Tesouro Transparente (dados abertos, sem chave,
atualizado a cada dia útil com o fechamento da manhã). Uma linha por título por dia, desde 2002.
- PU Compra Manhã: o preço que o investidor paga para comprar naquele dia;
- PU Venda Manhã: o preço que o Tesouro paga quando o investidor vende (resgate antecipado).

Quantos títulos a pessoa tem sai do que ela aplicou e de quando: R$ aplicados ÷ PU de compra do dia da aplicação,
somando os aportes e tirando os resgates (R$ resgatados ÷ PU de venda do dia). Assim funciona igual para quem
cadastrou "1 × R$ 15.000" e para quem cadastrou "2,35 títulos × PU pago".
"""
from __future__ import annotations

import csv
import io
import re
import urllib.error
import urllib.request
from datetime import date

from db import conectar, agora_iso

URL = ("https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/"
       "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/PrecoTaxaTesouroDireto.csv")
FONTE = "Tesouro Transparente (preço de resgate do Tesouro Direto)"

IPCA_P, IPCA_J = "Tesouro IPCA+", "Tesouro IPCA+ com Juros Semestrais"
PRE_P, PRE_J = "Tesouro Prefixado", "Tesouro Prefixado com Juros Semestrais"
SELIC, IGPM, RENDA, EDUCA = "Tesouro Selic", "Tesouro IGPM+ com Juros Semestrais", "Tesouro Renda+ Aposentadoria Extra", "Tesouro Educa+"


def _tabela(c) -> None:
    c.execute("""CREATE TABLE IF NOT EXISTS tesouro_precos (
                     tipo TEXT NOT NULL, vencimento TEXT NOT NULL, data TEXT NOT NULL,
                     taxa_compra REAL, taxa_venda REAL, pu_compra REAL, pu_venda REAL,
                     PRIMARY KEY (tipo, vencimento, data))""")


def eh_tesouro(ativo: dict) -> bool:
    return (ativo.get("classe") == "renda_fixa"
            and ("TESOURO" in str(ativo.get("ticker") or "").upper() or "TESOURO" in str(ativo.get("nome") or "").upper()))


def tem_tesouro_na_carteira(db_path: str | None = None) -> bool:
    with conectar(db_path) as c:
        return c.execute("SELECT 1 FROM ativos WHERE classe = 'renda_fixa' AND (UPPER(ticker) LIKE '%TESOURO%' "
                         "OR UPPER(nome) LIKE '%TESOURO%') LIMIT 1").fetchone() is not None


def _iso(br: str) -> str:
    d, m, a = br.strip().split("/")
    return f"{a}-{m}-{d}"


def _num(v: str):
    v = (v or "").strip()
    return float(v.replace(".", "").replace(",", ".")) if v else None


def gravar_csv(texto: str, db_path: str | None = None) -> int:
    """Troca a tabela inteira pelo arquivo novo (o Tesouro às vezes corrige dias passados)."""
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    cab = [h.strip().lower() for h in next(leitor)]
    i = {k: cab.index(k) for k in ("tipo titulo", "data vencimento", "data base", "taxa compra manha", "taxa venda manha",
                                    "pu compra manha", "pu venda manha")}
    linhas = []
    for ln in leitor:
        if len(ln) < len(cab) or not ln[i["tipo titulo"]].strip():
            continue
        try:
            linhas.append((ln[i["tipo titulo"]].strip(), _iso(ln[i["data vencimento"]]), _iso(ln[i["data base"]]),
                           _num(ln[i["taxa compra manha"]]), _num(ln[i["taxa venda manha"]]),
                           _num(ln[i["pu compra manha"]]), _num(ln[i["pu venda manha"]])))
        except (ValueError, IndexError):
            continue
    if not linhas:
        raise ValueError("arquivo do Tesouro sem linhas de preço")
    with conectar(db_path) as c:
        _tabela(c)
        c.execute("DELETE FROM tesouro_precos")
        c.executemany("INSERT OR REPLACE INTO tesouro_precos VALUES (?, ?, ?, ?, ?, ?, ?)", linhas)
    return len(linhas)


def sincronizar(db_path: str | None = None, forcar: bool = False) -> dict:
    """Baixa o arquivo público só se ele mudou desde a última vez (If-Modified-Since) e só se há Tesouro na carteira."""
    if not forcar and not tem_tesouro_na_carteira(db_path):
        return {"ok": True, "pulado": "sem Tesouro na carteira"}
    with conectar(db_path) as c:
        _tabela(c)
        r = c.execute("SELECT valor FROM config WHERE chave = 'tesouro_precos_modificado'").fetchone()
        vazio = c.execute("SELECT 1 FROM tesouro_precos LIMIT 1").fetchone() is None
    cab = {"User-Agent": "Mozilla/5.0 (Carteirada)"}
    if r and not vazio and not forcar:
        cab["If-Modified-Since"] = r["valor"]
    try:
        with urllib.request.urlopen(urllib.request.Request(URL, headers=cab), timeout=120) as resp:
            texto = resp.read().decode("utf-8", errors="replace")
            modificado = resp.headers.get("Last-Modified") or ""
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return {"ok": True, "sem_mudanca": True}
        raise
    n = gravar_csv(texto, db_path)
    with conectar(db_path) as c:
        c.execute("INSERT OR REPLACE INTO config (chave, valor) VALUES ('tesouro_precos_modificado', ?)", (modificado,))
        c.execute("INSERT OR REPLACE INTO config (chave, valor) VALUES ('tesouro_precos_em', ?)", (agora_iso(),))
    return {"ok": True, "linhas": n}


def _tipo(nome: str, indexador: str) -> list[str]:
    """Família do título pelo nome que a pessoa escreveu e pelo indexador. Sem dizer "juros semestrais", é o Principal
    (o mais comprado na pessoa física); a tela mostra qual título foi usado para ela conferir."""
    n, idx = (nome or "").upper(), (indexador or "").upper()
    juros = "SEMESTR" in n or "NTN-F" in n or ("NTN-B" in n and "PRINCIPAL" not in n)
    if "RENDA+" in n or "APOSENTADORIA" in n:
        return [RENDA]
    if "EDUCA" in n:
        return [EDUCA]
    if "IGPM" in n or "IGP-M" in n:
        return [IGPM]
    if "SELIC" in n or idx == "SELIC":
        return [SELIC]
    if "IPCA" in n or idx == "IPCA":
        return [IPCA_J] if juros else [IPCA_P]
    if "PREFIX" in n or "LTN" in n or juros or idx == "PRE":
        return [PRE_J] if juros else [PRE_P]
    return []


def achar_titulo(ativo: dict, db_path: str | None = None) -> tuple[str, str] | None:
    """(tipo, vencimento) do título do Tesouro Direto que corresponde à aplicação."""
    tipos = _tipo(ativo.get("nome") or ativo.get("ticker") or "", ativo.get("indexador") or "")
    if not tipos:
        return None
    venc = str(ativo.get("data_vencimento") or "")[:10]
    with conectar(db_path) as c:
        _tabela(c)
        for t in tipos:
            vs = [r[0] for r in c.execute("SELECT DISTINCT vencimento FROM tesouro_precos WHERE tipo = ?", (t,))]
            if venc in vs:
                return t, venc
            # vencimento digitado aproximado (01/01/2035) ou só o ano no nome ("Tesouro IPCA+ 2035"): vale se o ano é único
            ano = venc[:4] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", venc) else ""
            if not ano:
                m = re.search(r"\b(20\d{2})\b", f"{ativo.get('nome') or ''} {ativo.get('ticker') or ''}")
                ano = m.group(1) if m else ""
            do_ano = [v for v in vs if v[:4] == ano]
            if len(do_ano) == 1:
                return t, do_ano[0]
    return None


def _pu(c, tipo: str, venc: str, dia: str, campo: str):
    r = c.execute(f"SELECT {campo}, data FROM tesouro_precos WHERE tipo = ? AND vencimento = ? AND data <= ? "
                  f"AND {campo} > 0 ORDER BY data DESC LIMIT 1", (tipo, venc, dia)).fetchone()
    return (float(r[0]), r[1]) if r else (None, None)


def valor_a_mercado(ativo: dict, tranches: list[tuple[str, float]], db_path: str | None = None,
                    hoje: date | None = None) -> dict:
    """tranches: [(data ISO, valor em R$)], positivo = aplicação/aporte, negativo = resgate.
    Devolve {"valor_mercado", "titulos", "pu_venda", "data_preco", "titulo"} ou {"motivo"} quando não dá para calcular."""
    tit = achar_titulo(ativo, db_path)
    if not tit:
        with conectar(db_path) as c:
            _tabela(c)
            vazio = c.execute("SELECT 1 FROM tesouro_precos LIMIT 1").fetchone() is None
        return {"motivo": "Os preços do Tesouro ainda não chegaram." if vazio else
                "Não achei esse título no Tesouro Direto: confira o nome (ex.: Tesouro IPCA+ 2035) e o vencimento."}
    tipo, venc = tit
    rotulo = f"{tipo} {venc[8:10]}/{venc[5:7]}/{venc[:4]}"
    hoje_s = (hoje or date.today()).isoformat()
    if venc <= hoje_s:
        return {"motivo": f"{rotulo} já venceu: o Tesouro pagou o valor na conta.", "titulo": rotulo}
    titulos = 0.0
    with conectar(db_path) as c:
        for dia, valor in tranches:
            if not dia:
                return {"motivo": "Falta a data da aplicação: com ela dá para saber quantos títulos você comprou.", "titulo": rotulo}
            pu, _ = _pu(c, tipo, venc, dia[:10], "pu_compra" if valor > 0 else "pu_venda")
            if not pu:
                return {"motivo": f"Sem preço do {rotulo} em {dia[8:10]}/{dia[5:7]}/{dia[:4]}.", "titulo": rotulo}
            titulos += valor / pu
        pu_hoje, data_preco = _pu(c, tipo, venc, hoje_s, "pu_venda")
        taxa = c.execute("SELECT taxa_venda FROM tesouro_precos WHERE tipo = ? AND vencimento = ? AND data = ?",
                         (tipo, venc, data_preco)).fetchone() if data_preco else None
    if not pu_hoje:
        return {"motivo": f"Sem preço de venda do {rotulo}.", "titulo": rotulo}
    if titulos <= 0:
        return {"motivo": "Os resgates passam do que foi aplicado: confira os lançamentos.", "titulo": rotulo}
    return {"valor_mercado": round(titulos * pu_hoje, 2), "titulos": round(titulos, 4), "pu_venda": pu_hoje,
            "data_preco": data_preco, "titulo": rotulo, "taxa_mercado_aa": float(taxa[0]) if taxa and taxa[0] is not None else None,
            "fonte": FONTE}
