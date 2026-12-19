"""Empresas que trocaram de ticker por fusão, incorporação ou reorganização (ITAU4 -> ITUB4, AMBV4 -> ABEV3).

A B3 trata cada troca como um papel novo (ISIN novo), então a cadeia de identidade não consegue ligar sozinha.
A lista abaixo é curada à mão, mas nenhuma ligação entra só porque está na lista: cada uma é conferida contra
os pregões reais. Os dois períodos precisam encostar (no máximo 10 dias de diferença), o ticker novo não pode
ter negociado junto com o antigo, e o último preço do antigo dividido pelo primeiro do novo precisa bater com
a proporção da troca (com a mesma folga de 35% usada para desdobramentos). O que não bate fica "recusada",
com o motivo, e não entra em cálculo nenhum.

`fator` = quantas ações novas cada ação antiga virou. Uma troca com fator diferente de 1 entra no ajuste como um
desdobramento (ou grupamento) na data do primeiro pregão do ticker novo.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

# (antigo, novo, fator, nota). Um antecessor por ticker novo: é a linha de preço que a bola de neve segue.
SUCESSOES: list[tuple[str, str, float, str]] = [
    ("ITAU4", "ITUB4", 1.0, "Itaú Holding vira Itaú Unibanco Holding (2009)"),
    ("ITAU3", "ITUB3", 1.0, "Itaú Holding vira Itaú Unibanco Holding (2009)"),
    ("AMBV4", "ABEV3", 5.0, "AmBev (Companhia de Bebidas das Américas) incorporada pela Ambev S.A.: 1 AMBV4 = 5 ABEV3 (2013)"),
    ("BVMF3", "B3SA3", 1.0, "BM&FBovespa vira B3 (2018)"),
    ("PRGA3", "BRFS3", 1.0, "Perdigão vira BRF (2009)"),
    ("TIMP3", "TIMS3", 1.0, "TIM Participações incorporada pela TIM S.A. (2020)"),
    ("TBLE3", "EGIE3", 1.0, "Tractebel vira Engie Brasil (2016)"),
    ("KROT3", "COGN3", 1.0, "Kroton vira Cogna (2019)"),
    ("TLPP4", "VIVT4", 1.0, "Telesp vira Telefônica Brasil (2011)"),
    ("TLPP3", "VIVT3", 1.0, "Telesp vira Telefônica Brasil (2011)"),
    ("BRDT3", "VBBR3", 1.0, "BR Distribuidora vira Vibra (2021)"),
    ("BTOW3", "AMER3", 1.0, "B2W vira Americanas S.A. (2021)"),
    ("VVAR3", "VIIA3", 1.0, "Via Varejo vira Via (2021)"),
    ("VIIA3", "BHIA3", 1.0, "Via vira Grupo Casas Bahia (2023)"),
    ("ALSO3", "ALOS3", 1.0, "Aliansce Sonae vira Allos (2023)"),
    ("ARZZ3", "AZZA3", 1.0, "Arezzo vira Azzas 2154 (2024)"),
    ("TRPL4", "ISAE4", 1.0, "ISA CTEEP vira ISA Energia (2024)"),
    ("TRPL3", "ISAE3", 1.0, "ISA CTEEP vira ISA Energia (2024)"),
    ("RRRP3", "BRAV3", 1.0, "3R Petroleum vira Brava Energia (2024)"),
    ("WIZS3", "WIZC3", 1.0, "Wiz Soluções troca de ticker (2021)"),
    ("MRFG3", "MBRF3", 1.0, "Marfrig vira MBRF após incorporar a BRF (2025)"),
    ("CCRO3", "MOTV3", 1.0, "CCR vira Motiva (2025)"),
    ("EMBR3", "EMBJ3", 1.0, "Embraer troca de ticker (2025)"),
    ("ELET3", "AXIA3", 1.0, "Eletrobras vira Axia Energia (2025)"),
    ("ELET6", "AXIA6", 1.0, "Eletrobras vira Axia Energia (2025)"),
]

GAP_MAX_DIAS = 10
FOLGA_PRECO = 1.35


def _dt(n: int) -> date:
    return datetime.strptime(str(n), "%Y%m%d").date()


def conferir(conn: sqlite3.Connection, antigo: str, novo: str, fator: float) -> dict:
    """Confere uma troca de ticker contra os pregões. Não grava nada."""
    fim_antigo = conn.execute("SELECT MAX(data) FROM pregao WHERE ticker = ?", (antigo,)).fetchone()[0]
    ini_novo = conn.execute("SELECT MIN(data) FROM pregao WHERE ticker = ?", (novo,)).fetchone()[0]
    base = {"antigo": antigo, "novo": novo, "fator": fator, "data": ini_novo}
    if not fim_antigo or not ini_novo:
        return {**base, "status": "sem_dados", "detalhe": "um dos dois tickers não tem pregões na memória"}
    if ini_novo <= fim_antigo:
        return {**base, "status": "recusada", "detalhe": f"{novo} já negociava ({ini_novo}) antes de {antigo} parar ({fim_antigo})"}
    gap = (_dt(ini_novo) - _dt(fim_antigo)).days
    if gap > GAP_MAX_DIAS:
        return {**base, "status": "recusada", "detalhe": f"{gap} dias entre o último pregão de {antigo} e o primeiro de {novo}"}
    p_antigo = conn.execute("SELECT fechamento FROM pregao WHERE ticker = ? AND data = ?", (antigo, fim_antigo)).fetchone()[0]
    p_novo = conn.execute("SELECT fechamento FROM pregao WHERE ticker = ? AND data = ?", (novo, ini_novo)).fetchone()[0]
    if not p_antigo or not p_novo:
        return {**base, "status": "recusada", "detalhe": "preço zerado na troca"}
    razao = p_antigo / p_novo
    if not (fator / FOLGA_PRECO <= razao <= fator * FOLGA_PRECO):
        return {**base, "status": "recusada",
                "detalhe": f"preço mudou {razao:.3g}x na troca, a proporção registrada é {fator:g}:1"}
    return {**base, "status": "ok", "detalhe": f"{antigo} R$ {p_antigo:.2f} → {novo} R$ {p_novo:.2f} ({razao:.3g}x, troca {fator:g}:1)"}


def verificar_sucessoes(conn: sqlite3.Connection, lista: list | None = None) -> list[dict]:
    """Confere a lista inteira e grava o resultado em `sucessao` (inclusive as recusadas, com o motivo)."""
    lista = SUCESSOES if lista is None else lista
    out, vistos = [], set()
    for antigo, novo, fator, nota in lista:
        if novo in vistos:
            continue  # um antecessor por ticker novo
        r = conferir(conn, antigo, novo, fator)
        if r["status"] == "ok":
            vistos.add(novo)
        r["nota"] = nota
        out.append(r)
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO sucessao (antigo, novo, fator, data, status, detalhe, nota) VALUES (?,?,?,?,?,?,?)",
            [(r["antigo"], r["novo"], r["fator"], r["data"], r["status"], r["detalhe"], r["nota"]) for r in out],
        )
    return out


# ---------------------------------------------------------------------------------------------------------------
# Detector: acha trocas de ticker que ainda não estão na lista e sugere. Nada entra no cálculo sem confirmação.
# ---------------------------------------------------------------------------------------------------------------
PROPORCOES_TROCA = (1.0, 2.0, 3.0, 4.0, 5.0, 10.0, 0.5, 0.25, 0.2, 0.1)  # ações novas por ação antiga
FOLGA_SUGESTAO = 0.10        # preço precisa cair a até 10% de uma proporção redonda
VOLUME_MIN_SUGESTAO = 300000.0  # só empresas que negociavam de verdade (R$ por dia, média dos últimos 20 pregões)
BDI_ACAO, BDI_FUNDO = ("02",), ("12", "13", "14")


GENERICOS = {"FII", "FIAGRO", "FIAGRO-FII", "FI", "INFRA", "TRD", "INVESTO", "ETF", "IT", "NOW", "S/A", "SA", "CIA", "PART", "BCO", "BANCO"}


def _nome_base(nome: str | None) -> str:
    """Primeira palavra que identifica de fato a empresa/gestora ("FII RIOB FF" -> "RIOB")."""
    for p in (nome or "").upper().replace(".", " ").split():
        if p not in GENERICOS and len(p) >= 3:
            return p
    return ""


def _classe(tk: str) -> str:
    return "".join(ch for ch in tk if ch.isdigit())


def _media(conn: sqlite3.Connection, tk: str, de_tras: bool) -> tuple[float, float]:
    """(volume médio, fechamento da ponta) dos 20 pregões do fim (de_tras) ou do começo da vida do papel."""
    rs = conn.execute(f"SELECT volume, fechamento FROM pregao WHERE ticker = ? AND fechamento > 0 "
                      f"ORDER BY data {'DESC' if de_tras else 'ASC'} LIMIT 20", (tk,)).fetchall()
    if not rs:
        return 0.0, 0.0
    return sum(r[0] or 0 for r in rs) / len(rs), rs[0][1]


def sugerir_sucessoes(conn: sqlite3.Connection, gravar: bool = True) -> list[dict]:
    """Papel que parou de negociar + papel que estreou em até 10 dias, mesma família (ação ou fundo), preço batendo
    com uma proporção redonda e volume parecido. Grava como 'sugerida' (não muda nenhum cálculo)."""
    ult = conn.execute("SELECT MAX(data) FROM calendario").fetchone()[0]
    if not ult:
        return []
    corte = int((_dt(ult).toordinal() - 15))
    ja = {(r[0], r[1]): r[2] for r in conn.execute("SELECT antigo, novo, status FROM sucessao")}
    com_antecessor = {n for (a, n), st in ja.items() if st == "ok"}
    sucedidos = {a for (a, n), st in ja.items() if st == "ok"}
    isins = {}
    for tk, isin in conn.execute("SELECT ticker, isin FROM ticker_isin"):
        isins.setdefault(tk, set()).add(isin)
    papeis = conn.execute("SELECT ticker, nome, codbdi, primeiro_pregao, ultimo_pregao FROM ativo_b3 "
                          "WHERE codbdi IN ('02','12','13','14') AND primeiro_pregao IS NOT NULL").fetchall()
    estreias = sorted((p for p in papeis), key=lambda p: p[3])
    datas_estreia = [p[3] for p in estreias]
    import bisect
    out = []
    for tk, nome, bdi, _, fim in papeis:
        if tk in sucedidos or _dt(fim).toordinal() > corte:
            continue
        vol_a, p_a = _media(conn, tk, True)
        if vol_a < VOLUME_MIN_SUGESTAO or not p_a:
            continue
        familia = BDI_ACAO if bdi in BDI_ACAO else BDI_FUNDO
        limite = int(date.fromordinal(_dt(fim).toordinal() + GAP_MAX_DIAS).strftime("%Y%m%d"))
        k = bisect.bisect_right(datas_estreia, fim)
        while k < len(estreias) and estreias[k][3] <= limite:
            novo, nome_n, bdi_n, ini, _ = estreias[k]
            k += 1
            if novo == tk or novo in com_antecessor or bdi_n not in familia or (isins.get(tk, set()) & isins.get(novo, set())):
                continue
            if (tk, novo) in ja:
                continue  # já conferida, confirmada ou descartada antes
            vol_n, p_n = _media(conn, novo, False)
            if not p_n or not (vol_a / 5 <= vol_n <= vol_a * 5):
                continue
            razao = p_a / p_n
            fator = min(PROPORCOES_TROCA, key=lambda f: abs(razao - f) / f)
            erro = abs(razao - fator) / fator
            if erro > FOLGA_SUGESTAO:
                continue
            pistas = []
            if _classe(tk) == _classe(novo):
                pistas.append("mesma classe")
            if tk[:4] == novo[:4] or (_nome_base(nome) and _nome_base(nome) == _nome_base(nome_n)):
                pistas.append("mesmo nome")
            # sem nome em comum, só sugere quando todo o resto bate quase exato (a troca de nome é justamente o caso)
            if "mesmo nome" not in pistas and not ("mesma classe" in pistas and erro <= 0.02 and vol_a / 2 <= vol_n <= vol_a * 2):
                continue
            # código antigo de 3 letras (antes de 03/1998): no dia da troca de formato todo mundo "morre" e "nasce"
            if "mesmo nome" not in pistas and sum(ch.isalpha() for ch in tk) < 4:
                continue
            out.append({"antigo": tk, "novo": novo, "fator": fator, "data": ini, "erro": round(erro, 4),
                        "pistas": pistas, "nome_antigo": nome, "nome_novo": nome_n,
                        "detalhe": f"{tk} R$ {p_a:.2f} em {fim} → {novo} R$ {p_n:.2f} em {ini} ({razao:.3g}x)"
                                   f"{' · ' + ', '.join(pistas) if pistas else ''}"})
    out.sort(key=lambda s: (-len(s["pistas"]), s["erro"]))
    # uma sugestão por papel antigo e por papel novo: a melhor (a linha de preço só segue um antecessor)
    usados_a, usados_n, unicas = set(), set(), []
    for x in out:
        if x["antigo"] in usados_a or x["novo"] in usados_n:
            continue
        usados_a.add(x["antigo"]); usados_n.add(x["novo"]); unicas.append(x)
    out = unicas
    if gravar and out:
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO sucessao (antigo, novo, fator, data, status, detalhe, nota) VALUES (?,?,?,?,?,?,?)",
                [(s["antigo"], s["novo"], s["fator"], s["data"], "sugerida", s["detalhe"],
                  f"{s['nome_antigo'] or ''} → {s['nome_novo'] or ''}".strip()) for s in out])
    return out


def listar_sugestoes(conn: sqlite3.Connection) -> list[dict]:
    cols = ("antigo", "novo", "fator", "data", "status", "detalhe", "nota")
    return [dict(zip(cols, r)) for r in conn.execute(
        "SELECT antigo, novo, fator, data, status, detalhe, nota FROM sucessao WHERE status = 'sugerida' ORDER BY data DESC")]


def decidir_sugestao(conn: sqlite3.Connection, antigo: str, novo: str, aceitar: bool, fator: float | None = None) -> dict:
    """Confirmar passa pela mesma conferência de preço da lista curada. Descartar não volta a ser sugerido."""
    antigo, novo = antigo.strip().upper(), novo.strip().upper()
    row = conn.execute("SELECT fator, status FROM sucessao WHERE antigo = ? AND novo = ?", (antigo, novo)).fetchone()
    if not row:
        return {"ok": False, "erro": "Sugestão não encontrada."}
    if not aceitar:
        with conn:
            conn.execute("UPDATE sucessao SET status = 'descartada' WHERE antigo = ? AND novo = ?", (antigo, novo))
        return {"ok": True, "status": "descartada"}
    if conn.execute("SELECT 1 FROM sucessao WHERE novo = ? AND status = 'ok' AND antigo != ?", (novo, antigo)).fetchone():
        return {"ok": False, "erro": f"{novo} já tem um antecessor ligado."}
    r = conferir(conn, antigo, novo, float(fator or row[0]))
    if r["status"] != "ok":
        return {"ok": False, "erro": r["detalhe"]}
    with conn:
        conn.execute("UPDATE sucessao SET status = 'ok', fator = ?, data = ?, detalhe = ?, nota = COALESCE(nota, '') || ' (confirmada por você)' "
                     "WHERE antigo = ? AND novo = ?", (r["fator"], r["data"], r["detalhe"], antigo, novo))
    return {"ok": True, "status": "ok", "detalhe": r["detalhe"]}
