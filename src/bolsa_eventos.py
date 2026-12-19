"""Eventos corporativos da bolsa inteira: proventos (dividendo, JCP, rendimento, amortização)
e mudanças na quantidade de ações (desdobramento, grupamento, bonificação).

Fontes, cada uma no que ela faz melhor:
  - Fundamentus: proventos com data com, tipo, pagamento e valor nominal da época.
  - Yahoo Finance: desdobramentos e grupamentos (data ex e proporção).
  - B3 (tabela local de proventos do Carteirada), quando houver.

Tudo vai para a tabela `evento` do banco da bolsa (data/bolsa.db), com chave de deduplicação,
e a tabela `cobertura_evento` diz o que já foi coletado de cada ativo e quando.
"""
from __future__ import annotations

import html
import json
import os
import re
import sqlite3
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
URL_FUND_ACAO = "https://www.fundamentus.com.br/proventos.php?papel={tk}&tipo=2"
URL_FUND_FII = "https://www.fundamentus.com.br/fii_proventos.php?papel={tk}&tipo=2"
URL_YAHOO = "https://{host}/v8/finance/chart/{tk}.SA?period1=0&period2={p2}&interval=1mo&events=div%7Csplit"

PAUSA_FUNDAMENTUS_S = 0.8  # educado com o site: no máximo ~1 pedido por segundo
PAUSA_YAHOO_S = 0.4
VALIDADE_DIAS = 7          # recoleta semanal (novos anúncios)
VALIDADE_CARTEIRA_DIAS = 1  # ativos da carteira do usuário: todo dia
VALIDADE_ANTIGOS_DIAS = 90  # tickers que deixaram de existir numa troca: o histórico não muda mais

CODBDI_ACAO = ("02",)
CODBDI_FII = ("12", "13", "14")  # FII, Fiagro e FI-Infra (14 também traz ETFs: a coleta só não acha proventos)
TIPOS_DINHEIRO = ("dividendo", "jcp", "rendimento", "amortizacao")


# ------------------------------------------------------------------ util
def _get(url: str, timeout: int = 15, tentativas: int = 2, ua: str = UA) -> bytes | None:
    """GET com nova tentativa (espera mais quando o site pede calma, HTTP 429). None se não existe (404)."""
    ultimo = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Language": "pt-BR,pt;q=0.9"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            ultimo = e
            if e.code == 429:
                time.sleep(8.0 * (i + 1))
                continue
        except Exception as e:
            ultimo = e
        time.sleep(1.0 * (i + 1))
    raise ultimo  # type: ignore[misc]


def _data_br(s: str) -> int | None:
    s = (s or "").strip()
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", s)
    return int(m.group(3) + m.group(2) + m.group(1)) if m else None


def _num_br(s: str) -> float | None:
    s = (s or "").strip().replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def tipo_normalizado(bruto: str) -> str:
    t = (bruto or "").upper()
    t = t.replace("Ó", "O").replace("Ç", "C").replace("Ã", "A")
    if "JRS" in t or "JUROS" in t or "JCP" in t:
        return "jcp"
    if "DIVID" in t:
        return "dividendo"
    if "RENDIMENTO" in t:
        return "rendimento"
    if "AMORTIZA" in t:
        return "amortizacao"
    if "RESTITUI" in t:
        return "amortizacao"
    return "outro"


# ------------------------------------------------------------------ parsers (puros, testáveis)
def _linhas_tabela(pagina: str) -> list[list[str]]:
    linhas = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", pagina, re.S | re.I):
        cels = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
        if cels:
            linhas.append(cels)
    return linhas


def interpretar_fundamentus(pagina: str, fii: bool = False) -> list[dict]:
    """Extrai proventos da página do Fundamentus (ação: Data, Valor, Tipo, Pagamento, Por quantas ações;
    FII: Última Data Com, Tipo, Pagamento, Valor). Valores nominais da época, por ação."""
    out = []
    for c in _linhas_tabela(pagina):
        if fii:
            if len(c) < 4:
                continue
            data_com, tipo, pag, valor, por = _data_br(c[0]), c[1], _data_br(c[2]), _num_br(c[3]), 1.0
        else:
            if len(c) < 5:
                continue
            data_com, valor, tipo, pag = _data_br(c[0]), _num_br(c[1]), c[2], _data_br(c[3])
            por = _num_br(c[4]) or 1.0
        if not data_com or valor is None or valor <= 0:
            continue
        out.append({
            "tipo": tipo_normalizado(tipo),
            "tipo_original": tipo,
            "data_com": data_com,
            "data_pagamento": pag,
            "valor": valor / (por or 1.0),
        })
    return out


def interpretar_yahoo_desdobramentos(dados: dict) -> list[dict]:
    """Desdobramentos/grupamentos/bonificações do Yahoo: data ex e fator (ações novas por ação antiga)."""
    res = ((dados.get("chart") or {}).get("result") or [None])[0] or {}
    out = []
    for v in ((res.get("events") or {}).get("splits") or {}).values():
        num, den = float(v.get("numerator") or 0), float(v.get("denominator") or 0)
        if num <= 0 or den <= 0 or num == den:
            continue
        f = num / den
        inteiro = abs(f - round(f)) < 1e-9 or abs(1 / f - round(1 / f)) < 1e-9
        tipo = "desdobramento" if f > 1 and inteiro else "grupamento" if f < 1 else "bonificacao"
        # o Yahoo marca a data ex no começo do pregão (10h de Brasília = 13h UTC): a data UTC é a data ex
        d = datetime.fromtimestamp(int(v["date"]), tz=timezone.utc)
        out.append({"tipo": tipo, "data_ex": int(d.strftime("%Y%m%d")), "fator": f, "proporcao": v.get("splitRatio") or f"{num:g}:{den:g}"})
    return sorted(out, key=lambda e: e["data_ex"])


def interpretar_yahoo_dividendos(dados: dict, fii: bool = False) -> list[dict]:
    """Proventos do Yahoo de volta ao valor da época (base nominal, como o Fundamentus).

    O Yahoo divide os proventos antigos pelos desdobramentos que vieram depois; aqui multiplica de volta.
    Não separa dividendo de JCP: entra como dividendo (rendimento, se for FII). Data ex = data UTC."""
    res = ((dados.get("chart") or {}).get("result") or [None])[0] or {}
    evs = res.get("events") or {}
    splits = interpretar_yahoo_desdobramentos(dados)
    out = []
    for v in (evs.get("dividends") or {}).values():
        valor = float(v.get("amount") or 0)
        if valor <= 0:
            continue
        dex = int(datetime.fromtimestamp(int(v["date"]), tz=timezone.utc).strftime("%Y%m%d"))
        f = 1.0
        for sp in splits:
            if sp["data_ex"] > dex:
                f *= sp["fator"]
        out.append({"tipo": "rendimento" if fii else "dividendo", "tipo_original": "Yahoo", "data_ex": dex,
                    "valor": round(valor * f, 8)})
    return sorted(out, key=lambda e: e["data_ex"])


# ------------------------------------------------------------------ gravação
def proximo_pregao(conn: sqlite3.Connection, data_int: int) -> int:
    """Data ex = primeiro pregão depois da data com (calendário real da B3; dia útil se ainda não houve)."""
    r = conn.execute("SELECT MIN(data) FROM calendario WHERE data > ?", (data_int,)).fetchone()
    if r and r[0]:
        return int(r[0])
    d = datetime.strptime(str(data_int), "%Y%m%d").date() + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return int(d.strftime("%Y%m%d"))


def gravar_eventos(conn: sqlite3.Connection, ticker: str, eventos: list[dict], fonte: str) -> int:
    isin_row = conn.execute("SELECT isin FROM ativo_b3 WHERE ticker = ?", (ticker,)).fetchone()
    isin = (isin_row[0] if isin_row else "") or ""
    regs = []
    vistos: dict[str, int] = {}
    for e in eventos:
        data_ex = e.get("data_ex") or (proximo_pregao(conn, e["data_com"]) if e.get("data_com") else None)
        if not data_ex:
            continue
        base = f"{ticker}|{e['tipo']}|{e.get('data_com') or data_ex}|{round(float(e.get('valor') or e.get('fator') or 0), 8)}"
        # dois pagamentos idênticos na mesma data (acontece) não podem colidir
        n = vistos.get(base, 0)
        vistos[base] = n + 1
        regs.append((
            ticker, isin, e["tipo"], e.get("tipo_original", ""), e.get("data_com"), data_ex, e.get("data_pagamento"),
            e.get("valor"), e.get("fator"), e.get("proporcao", ""), fonte, f"{base}|{n}", _agora(),
        ))
    with conn:
        conn.execute("DELETE FROM evento WHERE ticker = ? AND fonte = ?", (ticker, fonte))
        conn.executemany(
            """INSERT OR REPLACE INTO evento (ticker, isin, tipo, tipo_original, data_com, data_ex, data_pagamento,
                   valor, fator, proporcao, fonte, chave, coletado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            regs,
        )
    return len(regs)


def marcar_cobertura(conn: sqlite3.Connection, ticker: str, fonte: str, status: str, n: int, erro: str = "") -> None:
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO cobertura_evento (ticker, fonte, status, eventos, erro, atualizado_em) VALUES (?,?,?,?,?,?)",
            (ticker, fonte, status, n, erro[:200], _agora()),
        )


# ------------------------------------------------------------------ coleta por ativo
def coletar_fundamentus(conn: sqlite3.Connection, ticker: str, fii: bool) -> int:
    url = (URL_FUND_FII if fii else URL_FUND_ACAO).format(tk=ticker)
    try:
        bruto = _get(url)
        if bruto is None:
            marcar_cobertura(conn, ticker, "fundamentus", "sem_dados", 0)
            return 0
        evs = interpretar_fundamentus(bruto.decode("latin-1", errors="replace"), fii=fii)
        n = gravar_eventos(conn, ticker, evs, "fundamentus")
        marcar_cobertura(conn, ticker, "fundamentus", "ok" if n else "sem_dados", n)
        return n
    except Exception as e:
        marcar_cobertura(conn, ticker, "fundamentus", "erro", 0, f"{e.__class__.__name__}: {e}")
        return 0


def coletar_yahoo(conn: sqlite3.Connection, ticker: str, fii: bool = False) -> int:
    p2 = int(time.time())
    ultimo = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            # o Yahoo recusa (429) o user-agent completo de navegador e aceita o genérico
            bruto = _get(URL_YAHOO.format(host=host, tk=ticker, p2=p2), timeout=10, tentativas=2, ua="Mozilla/5.0")
            if bruto is None:
                marcar_cobertura(conn, ticker, "yahoo", "sem_dados", 0)
                marcar_cobertura(conn, ticker, "yahoo_div", "sem_dados", 0)
                return 0
            dados = json.loads(bruto)
            n = gravar_eventos(conn, ticker, interpretar_yahoo_desdobramentos(dados), "yahoo")
            marcar_cobertura(conn, ticker, "yahoo", "ok", n)
            # proventos do Yahoo: reserva para quem o Fundamentus não cobre e para antes do registro dele
            nd = gravar_eventos(conn, ticker, interpretar_yahoo_dividendos(dados, fii), "yahoo_div")
            marcar_cobertura(conn, ticker, "yahoo_div", "ok" if nd else "sem_dados", nd)
            return n
        except Exception as e:
            ultimo = e
    marcar_cobertura(conn, ticker, "yahoo", "erro", 0, f"{ultimo.__class__.__name__}: {ultimo}")
    return 0


# ------------------------------------------------------------------ fila de prioridade
def tickers_da_carteira() -> list[str]:
    """Ativos da carteira do usuário (banco principal), coletados primeiro e todo dia."""
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = os.environ.get("CARTEIRADA_DB_PATH") or os.path.join(base, "data", "carteirada.db")
    if not os.path.exists(p):
        return []
    try:
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        rows = c.execute("SELECT DISTINCT UPPER(ticker) FROM ativos WHERE classe != 'renda_fixa'").fetchall()
        c.close()
        return [r[0] for r in rows if r[0]]
    except sqlite3.Error:
        return []


def fila_de_coleta(conn: sqlite3.Connection, fonte: str, hoje: date | None = None) -> list[tuple[str, bool]]:
    """(ticker, é_fii) na ordem: carteira do usuário, depois ações e FIIs vivos por volume negociado.

    Pula quem foi coletado dentro da validade. Ativos que não negociam há mais de 30 dias ficam de fora
    (não anunciam proventos novos); o histórico deles continua no banco.
    """
    hoje = hoje or date.today()
    ult = conn.execute("SELECT MAX(data) FROM calendario").fetchone()[0]
    if not ult:
        return []
    corte_vivo = int((datetime.strptime(str(ult), "%Y%m%d").date() - timedelta(days=30)).strftime("%Y%m%d"))
    corte_vol = int((datetime.strptime(str(ult), "%Y%m%d").date() - timedelta(days=365)).strftime("%Y%m%d"))
    bdis = CODBDI_ACAO + CODBDI_FII
    vivos = conn.execute(
        f"""SELECT a.ticker, a.codbdi,
                   (SELECT COALESCE(SUM(p.volume),0) FROM pregao p WHERE p.ticker = a.ticker AND p.data >= ?) AS vol
            FROM ativo_b3 a WHERE a.ultimo_pregao >= ? AND a.codbdi IN ({','.join('?' * len(bdis))})""",
        (corte_vol, corte_vivo, *bdis),
    ).fetchall()
    info = {r[0]: (r[1] in CODBDI_FII, r[2]) for r in vivos}
    cob = {r[0]: r[1] for r in conn.execute("SELECT ticker, atualizado_em FROM cobertura_evento WHERE fonte = ? AND status != 'erro'", (fonte,))}
    if fonte == "yahoo":
        # a coleta do Yahoo passou a trazer proventos também: quem só tem desdobramentos volta para a fila
        com_div = {r[0] for r in conn.execute("SELECT ticker FROM cobertura_evento WHERE fonte = 'yahoo_div' AND status != 'erro'")}
        cob = {tk: q for tk, q in cob.items() if tk in com_div}
    carteira = [t for t in tickers_da_carteira() if t in info or conn.execute("SELECT 1 FROM ativo_b3 WHERE ticker=?", (t,)).fetchone()]

    def vencido(tk: str, dias: int) -> bool:
        quando = cob.get(tk)
        if not quando:
            return True
        try:
            return datetime.fromisoformat(quando).date() <= hoje - timedelta(days=dias)
        except ValueError:
            return True

    fila, vistos = [], set()
    for tk in carteira:
        if vencido(tk, VALIDADE_CARTEIRA_DIAS):
            fila.append((tk, info.get(tk, (False, 0))[0]))
        vistos.add(tk)
    # tickers antigos de empresas que trocaram de ticker (TIMP3 -> TIMS3): histórico parado, coleta rara
    try:
        antigos = [r[0] for r in conn.execute("SELECT antigo FROM sucessao WHERE status = 'ok'")]
    except sqlite3.OperationalError:
        antigos = []
    for tk in antigos:
        if tk not in vistos and vencido(tk, VALIDADE_ANTIGOS_DIAS):
            bdi = conn.execute("SELECT codbdi FROM ativo_b3 WHERE ticker = ?", (tk,)).fetchone()
            fila.append((tk, bool(bdi) and bdi[0] in CODBDI_FII))
        vistos.add(tk)
    resto = sorted((tk for tk in info if tk not in vistos), key=lambda t: -info[t][1])
    for tk in resto:
        if vencido(tk, VALIDADE_DIAS):
            fila.append((tk, info[tk][0]))
    return fila
