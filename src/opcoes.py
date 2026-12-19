"""Opções da B3: cadeia diária, volatilidade implícita, gregas (1ª e 2ª ordem) e exposição GEX/DEX.

Fontes públicas, sem chave:
- Cadeia: arquivo diário oficial da B3 (COTAHIST_D), mercados 070 (compra/call) e 080 (venda/put),
  com preço de exercício, vencimento, último preço e número de negócios. O mesmo arquivo traz o fechamento
  do papel-base (mercado 010), ligado pela ISIN: preço da opção e do papel saem do mesmo pregão.
- Posição em aberto por série: arquivo DerivativesOpenPositionFile da B3 (contratos em aberto, cobertos,
  descobertos e travados).
- Spot ao vivo: preço único do app (cotação B3 com atraso de ~15 min no pregão).

Modelo: Black-Scholes. Na B3 o preço de exercício é ajustado pelos proventos em dinheiro, então o dividendo
não tira valor da call (q = 0). Tempo em dias úteis da B3 / 252. Juro contínuo = ln(1 + Selic).
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import sqlite3
import threading
import urllib.request
import zipfile
from datetime import date, datetime, timedelta

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTA = os.path.join(BASE_DIR, "data", "b3_opcoes")
URL_DIA = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_D{ddmmaaaa}.ZIP"
URL_POS = "https://arquivos.b3.com.br/api/download/requestname?fileName=DerivativesOpenPositionFile&date={iso}"
URL_TOKEN = "https://arquivos.b3.com.br/api/download/?token={token}"
UA = {"User-Agent": "Mozilla/5.0 (Carteirada local)"}
DIAS_GUARDADOS = 60
_TRAVA = threading.Lock()


# ------------------------------------------------------------------ calendário da B3
def _pascoa(ano: int) -> date:
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


_FERIADOS: dict[int, set] = {}


def feriados_b3(ano: int) -> set:
    if ano not in _FERIADOS:
        p = _pascoa(ano)
        fixos = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 24), (12, 25), (12, 31)]
        if ano >= 2024:
            fixos.append((11, 20))  # Consciência Negra, feriado nacional desde 2024
        _FERIADOS[ano] = {date(ano, m, d) for m, d in fixos} | {
            p - timedelta(days=48), p - timedelta(days=47),  # carnaval
            p - timedelta(days=2),                           # sexta-feira santa
            p + timedelta(days=60),                          # Corpus Christi
        }
    return _FERIADOS[ano]


def dia_util(d: date) -> bool:
    return d.weekday() < 5 and d not in feriados_b3(d.year)


def dias_uteis(de: date, ate: date) -> int:
    """Pregões depois de `de` até `ate`, inclusive (o dia do vencimento conta)."""
    n, d = 0, de
    while d < ate:
        d += timedelta(days=1)
        n += dia_util(d)
    return n


# ------------------------------------------------------------------ Black-Scholes
def _N(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _n(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def preco_bs(tipo: str, S: float, K: float, T: float, r: float, vol: float, q: float = 0.0) -> float:
    if T <= 0 or vol <= 0:
        return max(0.0, S - K) if tipo == "C" else max(0.0, K - S)
    st = vol * math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * vol * vol) * T) / st
    d2 = d1 - st
    if tipo == "C":
        return S * math.exp(-q * T) * _N(d1) - K * math.exp(-r * T) * _N(d2)
    return K * math.exp(-r * T) * _N(-d2) - S * math.exp(-q * T) * _N(-d1)


def vol_implicita(tipo: str, preco: float, S: float, K: float, T: float, r: float, q: float = 0.0) -> float | None:
    """Volatilidade que faz o modelo dar o preço negociado (bisseção, 0,5% a 500% a.a.)."""
    if not preco or preco <= 0 or T <= 0 or S <= 0 or K <= 0:
        return None
    lo, hi = 0.005, 5.0
    if preco < preco_bs(tipo, S, K, T, r, lo, q) - 1e-6 or preco > preco_bs(tipo, S, K, T, r, hi, q):
        return None  # abaixo do valor intrínseco ou absurdo: não há volatilidade que explique
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if preco_bs(tipo, S, K, T, r, mid, q) > preco:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-6:
            break
    return 0.5 * (lo + hi)


def gregas(tipo: str, S: float, K: float, T: float, r: float, vol: float, q: float = 0.0) -> dict:
    """Unidades de mesa: theta e charm por pregão (1/252), vega/vanna/vomma por 1 ponto de vol, rho por 1 p.p."""
    if T <= 0 or vol <= 0 or S <= 0 or K <= 0:
        itm = (S > K) if tipo == "C" else (S < K)
        return {"delta": (1.0 if itm else 0.0) * (1 if tipo == "C" else -1), "gamma": 0.0, "theta": 0.0, "vega": 0.0,
                "rho": 0.0, "vanna": 0.0, "charm": 0.0, "vomma": 0.0}
    rt = math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * vol * vol) * T) / (vol * rt)
    d2 = d1 - vol * rt
    eq, er = math.exp(-q * T), math.exp(-r * T)
    nd1 = _n(d1)
    gamma = eq * nd1 / (S * vol * rt)
    vega = S * eq * nd1 * rt
    if tipo == "C":
        delta = eq * _N(d1)
        theta = -S * eq * nd1 * vol / (2 * rt) - r * K * er * _N(d2) + q * S * eq * _N(d1)
        rho = K * T * er * _N(d2)
        charm = q * eq * _N(d1) - eq * nd1 * (2 * (r - q) * T - d2 * vol * rt) / (2 * T * vol * rt)
    else:
        delta = -eq * _N(-d1)
        theta = -S * eq * nd1 * vol / (2 * rt) + r * K * er * _N(-d2) - q * S * eq * _N(-d1)
        rho = -K * T * er * _N(-d2)
        charm = -q * eq * _N(-d1) - eq * nd1 * (2 * (r - q) * T - d2 * vol * rt) / (2 * T * vol * rt)
    vanna = -eq * nd1 * d2 / vol
    vomma = vega * d1 * d2 / vol
    return {"delta": delta, "gamma": gamma, "theta": theta / 252, "vega": vega / 100, "rho": rho / 100,
            "vanna": vanna / 100, "charm": charm / 252, "vomma": vomma / 10000}


# ------------------------------------------------------------------ banco
def _conectar() -> sqlite3.Connection:
    from bolsa_historica import conectar
    c = conectar()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS opcoes_serie (
            data INTEGER, ticker TEXT, isin_base TEXT, tipo TEXT, estilo TEXT, strike REAL, venc INTEGER,
            abertura REAL, maxima REAL, minima REAL, medio REAL, ultimo REAL, negocios INTEGER, quantidade INTEGER, volume REAL,
            PRIMARY KEY (data, ticker));
        CREATE INDEX IF NOT EXISTS ix_opcoes_base ON opcoes_serie (isin_base, data);
        CREATE TABLE IF NOT EXISTS opcoes_base (data INTEGER, isin TEXT, ticker TEXT, fechamento REAL, PRIMARY KEY (data, isin, ticker));
        CREATE TABLE IF NOT EXISTS opcoes_posicao (
            data INTEGER, ticker TEXT, base TEXT, aberto INTEGER, coberto INTEGER, descoberto INTEGER, travado INTEGER,
            PRIMARY KEY (data, ticker));
        CREATE TABLE IF NOT EXISTS opcoes_arquivo (data INTEGER, tipo TEXT, linhas INTEGER, baixado_em TEXT, PRIMARY KEY (data, tipo));
    """)
    return c


# ------------------------------------------------------------------ leitura dos arquivos
def _num(s: str, casas: int = 2) -> float:
    try:
        return int(s) / (10 ** casas)
    except ValueError:
        return 0.0


def ler_cotahist(texto: str) -> tuple[int | None, list[dict], list[tuple]]:
    """Séries de opção (070/080) e o fechamento dos papéis à vista (010) do mesmo pregão."""
    series, bases, data = [], [], None
    for l in texto.splitlines():
        if l[:2] != "01" or len(l) < 245:
            continue
        tp = l[24:27]
        data = data or int(l[2:10])
        tk = l[12:24].strip()
        isin = l[230:242].strip()
        if tp == "010":
            bases.append((int(l[2:10]), isin, tk, _num(l[108:121])))
        elif tp in ("070", "080"):
            nome = l[27:39].split()
            raiz = tk[:4]
            series.append({
                "data": int(l[2:10]), "ticker": tk, "isin_base": isin, "tipo": "C" if tp == "070" else "P",
                "estilo": "E" if nome and nome[0] == raiz + "E" else "A",
                "strike": _num(l[188:201]), "venc": int(l[202:210]),
                "abertura": _num(l[56:69]), "maxima": _num(l[69:82]), "minima": _num(l[82:95]),
                "medio": _num(l[95:108]), "ultimo": _num(l[108:121]),
                "negocios": int(l[147:152] or 0), "quantidade": int(l[152:170] or 0), "volume": _num(l[170:188]),
            })
    return data, series, bases


def ler_posicoes(texto: str) -> list[tuple]:
    out = []
    for r in csv.DictReader(io.StringIO(texto), delimiter=";"):
        seg = (r.get("SgmtNm") or "").upper()
        if not seg.endswith(("CALL", "PUT")):
            continue
        n = lambda k: int(float((r.get(k) or "0").replace(",", ".") or 0))
        try:
            dt = int((r.get("RptDt") or "").replace("-", ""))
        except ValueError:
            continue
        out.append((dt, r["TckrSymb"], r.get("Asst"), n("TtlPos"), n("CvrdQty"), n("UcvrdQty"), n("TtlBlckdPos")))
    return out


def _get(url: str, timeout: int = 60) -> bytes | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.read()
    except Exception:
        return None


def baixar_cotahist(d: date) -> str | None:
    os.makedirs(PASTA, exist_ok=True)
    destino = os.path.join(PASTA, f"COTAHIST_D{d:%d%m%Y}.ZIP")
    raw = open(destino, "rb").read() if os.path.exists(destino) else _get(URL_DIA.format(ddmmaaaa=d.strftime("%d%m%Y")))
    if not raw or raw[:2] != b"PK":
        return None
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        texto = z.open(z.namelist()[0]).read().decode("latin1")
    except Exception:
        return None
    if not os.path.exists(destino):
        open(destino, "wb").write(raw)
    return texto


def baixar_posicoes(d: date) -> str | None:
    bruto = _get(URL_POS.format(iso=d.isoformat()), timeout=20)
    try:
        token = json.loads(bruto)["redirectUrl"].split("token=", 1)[1]
    except Exception:
        return None
    raw = _get(URL_TOKEN.format(token=token), timeout=90)
    if not raw:
        return None
    if raw[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(raw))
        raw = z.open(z.namelist()[0]).read()
    texto = raw.decode("latin1")
    return texto if texto.startswith("RptDt") else None


def sincronizar(dias: int = 5, hoje: date | None = None) -> dict:
    """Busca os pregões recentes que faltam (cadeia e posição em aberto). Idempotente."""
    hoje = hoje or date.today()
    feitos = {"cadeia": [], "posicao": []}
    with _TRAVA, _conectar() as c:
        tem = {(r[0], r[1]) for r in c.execute("SELECT data, tipo FROM opcoes_arquivo")}
        d, vistos = hoje, 0
        while vistos < dias:
            if dia_util(d):
                vistos += 1
                k = int(d.strftime("%Y%m%d"))
                if (k, "cadeia") not in tem:
                    txt = baixar_cotahist(d)
                    if txt:
                        dt, series, bases = ler_cotahist(txt)
                        if series:
                            c.executemany("INSERT OR REPLACE INTO opcoes_serie VALUES (:data,:ticker,:isin_base,:tipo,:estilo,:strike,:venc,"
                                          ":abertura,:maxima,:minima,:medio,:ultimo,:negocios,:quantidade,:volume)", series)
                            c.executemany("INSERT OR REPLACE INTO opcoes_base VALUES (?,?,?,?)", bases)
                            c.execute("INSERT OR REPLACE INTO opcoes_arquivo VALUES (?,?,?,?)", (k, "cadeia", len(series), datetime.now().isoformat(timespec="seconds")))
                            feitos["cadeia"].append(k)
                if (k, "posicao") not in tem:
                    txt = baixar_posicoes(d)
                    pos = ler_posicoes(txt) if txt else []
                    if pos:
                        c.executemany("INSERT OR REPLACE INTO opcoes_posicao VALUES (?,?,?,?,?,?,?)", pos)
                        c.execute("INSERT OR REPLACE INTO opcoes_arquivo VALUES (?,?,?,?)", (k, "posicao", len(pos), datetime.now().isoformat(timespec="seconds")))
                        feitos["posicao"].append(k)
            d -= timedelta(days=1)
        corte = int((hoje - timedelta(days=DIAS_GUARDADOS)).strftime("%Y%m%d"))
        for t in ("opcoes_serie", "opcoes_base", "opcoes_posicao", "opcoes_arquivo"):
            c.execute(f"DELETE FROM {t} WHERE data < ?", (corte,))
    return {"ok": True, **feitos}


def _garantir() -> None:
    with _conectar() as c:
        ultimo = c.execute("SELECT MAX(data) FROM opcoes_arquivo WHERE tipo='cadeia'").fetchone()[0]
    if not ultimo:
        sincronizar()


# ------------------------------------------------------------------ consultas
def _selic() -> float:
    try:
        from db import conectar
        with conectar() as c:
            r = c.execute("SELECT valor FROM macro WHERE chave='selic'").fetchone()
        return float(r[0]) if r and r[0] else 12.0
    except Exception:
        return 12.0


def _d(i: int) -> date:
    return datetime.strptime(str(i), "%Y%m%d").date()


def ativos_com_opcoes(limite: int = 40) -> dict:
    _garantir()
    with _conectar() as c:
        dt = c.execute("SELECT MAX(data) FROM opcoes_arquivo WHERE tipo='cadeia'").fetchone()[0]
        if not dt:
            return {"ok": False, "erro": "Ainda não foi possível baixar a cadeia de opções da B3."}
        rows = c.execute("""
            SELECT b.ticker, SUM(s.negocios) neg, SUM(s.volume) vol, COUNT(*) series, MAX(b.fechamento) fech
            FROM opcoes_serie s JOIN opcoes_base b ON b.data = s.data AND b.isin = s.isin_base
            WHERE s.data = ? AND length(b.ticker) <= 6 GROUP BY b.ticker HAVING neg > 0 ORDER BY neg DESC LIMIT ?""", (dt, limite)).fetchall()
    return {"ok": True, "data": dt, "ativos": [{"ticker": r[0], "negocios": r[1], "volume": round(r[2] or 0, 2), "series": r[3], "fechamento": r[4]} for r in rows]}


def _interpolar(pontos: list[tuple[float, float]], k: float) -> float | None:
    if not pontos:
        return None
    if k <= pontos[0][0]:
        return pontos[0][1]
    if k >= pontos[-1][0]:
        return pontos[-1][1]
    for (k0, v0), (k1, v1) in zip(pontos, pontos[1:]):
        if k0 <= k <= k1:
            return v0 + (v1 - v0) * (k - k0) / (k1 - k0) if k1 > k0 else v0
    return None


def _gex_em(linhas: list[dict], S: float, r: float) -> float:
    tot = 0.0
    for x in linhas:
        if x["aberto"] and x["iv"] and x["T"] > 0:
            g = gregas(x["tipo"], S, x["strike"], x["T"], r, x["iv"])["gamma"]
            tot += (1 if x["tipo"] == "C" else -1) * g * x["aberto"] * S * S * 0.01
    return tot


def _exposicao(linhas: list[dict], S: float, r: float) -> dict:
    por_strike: dict[float, dict] = {}
    for x in linhas:
        k = x["strike"]
        e = por_strike.setdefault(k, {"strike": k, "gex_call": 0.0, "gex_put": 0.0, "dex": 0.0, "oi_call": 0, "oi_put": 0})
        oi = x["aberto"] or 0
        e["oi_call" if x["tipo"] == "C" else "oi_put"] += oi
        if x.get("gamma") is not None and oi:
            g = x["gamma"] * oi * S * S * 0.01
            e["gex_call" if x["tipo"] == "C" else "gex_put"] += g if x["tipo"] == "C" else -g
            e["dex"] += x["delta"] * oi * S
    strikes = sorted(por_strike.values(), key=lambda e: e["strike"])
    for e in strikes:
        e["gex"] = e["gex_call"] + e["gex_put"]
        for k in ("gex_call", "gex_put", "gex", "dex"):
            e[k] = round(e[k], 2)
    gex = sum(e["gex"] for e in strikes)
    dex = sum(e["dex"] for e in strikes)
    oi_c = sum(e["oi_call"] for e in strikes)
    oi_p = sum(e["oi_put"] for e in strikes)
    # gamma flip: preço do papel em que o GEX total troca de sinal (o mais perto do preço atual)
    flip = None
    if any(x["aberto"] for x in linhas):
        grade = [S * (0.75 + 0.005 * i) for i in range(101)]
        vals = [_gex_em(linhas, s, r) for s in grade]
        trocas = [(grade[i] + (grade[i + 1] - grade[i]) * (-vals[i]) / (vals[i + 1] - vals[i]))
                  for i in range(len(grade) - 1) if vals[i] == 0 or (vals[i] < 0) != (vals[i + 1] < 0)]
        if trocas:
            flip = round(min(trocas, key=lambda p: abs(p - S)), 2)
    # dor máxima: preço no vencimento em que os titulares das opções recebem menos
    max_pain = None
    if strikes and (oi_c or oi_p):
        def pagamento(p):
            return sum(x["aberto"] * (max(0.0, p - x["strike"]) if x["tipo"] == "C" else max(0.0, x["strike"] - p)) for x in linhas if x["aberto"])
        max_pain = min((e["strike"] for e in strikes), key=pagamento)
    call_wall = max((e for e in strikes if e["oi_call"]), key=lambda e: e["oi_call"], default=None)
    put_wall = max((e for e in strikes if e["oi_put"]), key=lambda e: e["oi_put"], default=None)
    coberto = sum(x["coberto"] or 0 for x in linhas if x["tipo"] == "C")
    return {
        "gex_total": round(gex, 2), "dex_total": round(dex, 2), "gamma_flip": flip, "max_pain": max_pain,
        "call_wall": call_wall["strike"] if call_wall else None, "put_wall": put_wall["strike"] if put_wall else None,
        "oi_calls": oi_c, "oi_puts": oi_p, "pcr_oi": round(oi_p / oi_c, 2) if oi_c else None,
        "calls_cobertas_pct": round(coberto / oi_c * 100, 1) if oi_c else None,
        "regime": None if not strikes else ("gama positivo: a proteção dos formadores tende a amortecer o movimento" if gex > 0
                                             else "gama negativo: a proteção dos formadores tende a ampliar o movimento"),
        "por_strike": strikes,
    }


def cadeia(ativo: str, venc: int | None = None, ao_vivo: bool = True, hoje: date | None = None) -> dict:
    ativo = ativo.upper().strip()
    _garantir()
    hoje = hoje or date.today()
    with _conectar() as c:
        c.row_factory = sqlite3.Row
        base = c.execute("SELECT data, isin, fechamento FROM opcoes_base WHERE ticker=? AND data IN (SELECT data FROM opcoes_arquivo WHERE tipo='cadeia') "
                         "ORDER BY data DESC LIMIT 1", (ativo,)).fetchone()
        if not base:
            return {"ok": False, "erro": f"{ativo} não tem opções no último arquivo da B3."}
        dt, isin, fech = base["data"], base["isin"], base["fechamento"]
        series = [dict(r) for r in c.execute("SELECT * FROM opcoes_serie WHERE data=? AND isin_base=? AND venc>=? ORDER BY venc, strike, tipo",
                                             (dt, isin, int(hoje.strftime("%Y%m%d")))).fetchall()]
        dt_pos = c.execute("SELECT MAX(data) FROM opcoes_posicao WHERE data<=?", (max(dt, int(hoje.strftime('%Y%m%d'))),)).fetchone()[0]
        pos = {r[0]: r[1:] for r in c.execute("SELECT ticker, aberto, coberto, descoberto, travado FROM opcoes_posicao WHERE data=? AND base=?",
                                               (dt_pos, ativo[:4]))} if dt_pos else {}
    if not series:
        return {"ok": False, "erro": f"Nenhuma série de {ativo} a vencer."}
    r = math.log(1 + _selic() / 100)
    d_ref = _d(dt)
    spot, spot_fonte, spot_quando = fech, "fechamento B3", d_ref.strftime("%d/%m/%Y")
    if ao_vivo:
        try:
            from preco import preco_atual
            p = preco_atual(ativo)
            if p and p.get("preco") and (p.get("quando") or "")[:10] >= d_ref.isoformat():
                spot, spot_fonte, spot_quando = float(p["preco"]), p.get("fonte") or "ao vivo", p.get("quando") or ""
        except Exception:
            pass
    d_greg = hoje if spot_fonte != "fechamento B3" else d_ref
    # 1) volatilidade implícita pelo último negócio, com o fechamento do papel do mesmo pregão
    for x in series:
        x["T_ref"] = dias_uteis(d_ref, _d(x["venc"])) / 252
        x["T"] = dias_uteis(d_greg, _d(x["venc"])) / 252
        x["iv"] = vol_implicita(x["tipo"], x["ultimo"], fech, x["strike"], x["T_ref"], r) if x["negocios"] > 0 else None
        x["iv_origem"] = "negócio" if x["iv"] else None
        p = pos.get(x["ticker"])
        x["aberto"], x["coberto"], x["descoberto"], x["travado"] = p if p else (0, 0, 0, 0)
    # 2) séries sem negócio: volatilidade do sorriso do mesmo vencimento (interpolada pelo strike, opções fora do dinheiro)
    for v in {x["venc"] for x in series}:
        pts = sorted({(x["strike"], x["iv"]) for x in series if x["venc"] == v and x["iv"] and
                      ((x["tipo"] == "C" and x["strike"] >= fech) or (x["tipo"] == "P" and x["strike"] <= fech))})
        if len(pts) < 2:
            pts = sorted({(x["strike"], x["iv"]) for x in series if x["venc"] == v and x["iv"]})
        for x in series:
            if x["venc"] == v and not x["iv"]:
                x["iv"] = _interpolar(pts, x["strike"])
                x["iv_origem"] = "interpolada" if x["iv"] else None
    # 3) gregas no preço do papel agora (ao vivo quando há) com a volatilidade do último pregão
    for x in series:
        g = gregas(x["tipo"], spot, x["strike"], x["T"], r, x["iv"]) if x["iv"] else {}
        x.update({k: (float(f"{v:.5g}") if v is not None else None) for k, v in g.items()})
        if not g:
            x.update({k: None for k in ("delta", "gamma", "theta", "vega", "rho", "vanna", "charm", "vomma")})
        x["teorico"] = round(preco_bs(x["tipo"], spot, x["strike"], x["T"], r, x["iv"]), 2) if x["iv"] else None
        x["iv_pct"] = round(x["iv"] * 100, 2) if x["iv"] else None
    vencs = []
    for v in sorted({x["venc"] for x in series}):
        s = [x for x in series if x["venc"] == v]
        vencs.append({"venc": v, "dias_uteis": dias_uteis(d_greg, _d(v)), "series": len(s),
                      "negocios": sum(x["negocios"] for x in s), "aberto": sum(x["aberto"] for x in s)})
    if venc is None or venc not in {v["venc"] for v in vencs}:
        venc = next((v["venc"] for v in vencs if v["dias_uteis"] >= 1 and v["negocios"] > 0), vencs[0]["venc"])
    sel = [x for x in series if x["venc"] == venc]
    perto = [x for x in series if x["T"] > 0 and x["T"] <= 0.5]  # até ~6 meses para a exposição total
    # cadeia em linhas por strike: compra à esquerda, venda à direita (uma linha por strike e estilo)
    linhas: dict[float, dict] = {}
    for x in sel:
        lin = linhas.setdefault(x["strike"], {"strike": x["strike"], "C": None, "P": None, "outras": 0})
        atual = lin[x["tipo"]]
        if atual is not None:
            lin["outras"] += 1  # mesma strike com outra série (estilo ou formador): fica a de mais contratos em aberto
        if atual is None or (x["aberto"], x["negocios"]) > (atual["aberto"], atual["negocios"]):
            lin[x["tipo"]] = {k: x[k] for k in ("ticker", "estilo", "ultimo", "negocios", "volume", "aberto", "coberto", "descoberto", "travado",
                                                  "iv_pct", "iv_origem", "teorico", "delta", "gamma", "theta", "vega", "rho", "vanna", "charm", "vomma")}
    atm = min((x["strike"] for x in sel), key=lambda k: abs(k - spot)) if sel else None
    pc = [x for x in sel if x["tipo"] == "C" and x["strike"] == atm and x["iv"]]
    avisos = ["Gregas calculadas por Black-Scholes. Na B3 o preço de exercício é descontado dos proventos, então dividendo não entra na conta."]
    if any(x["estilo"] == "A" and x["tipo"] == "P" and x["aberto"] for x in sel):
        avisos.append("Há puts americanas neste vencimento: com Selic alta, o exercício antecipado pode valer algo que o modelo europeu não mede.")
    if dt_pos and dt_pos != dt:
        avisos.append(f"Posição em aberto de {_d(dt_pos):%d/%m} e preços de {d_ref:%d/%m}: a B3 publica os dois em horários diferentes.")
    if not pos:
        avisos.append("Sem posição em aberto: GEX, DEX, paredes e dor máxima ficam sem base.")
    return {
        "ok": True, "ativo": ativo, "data_cadeia": dt, "data_posicao": dt_pos,
        "spot": round(spot, 2), "spot_fonte": spot_fonte, "spot_quando": spot_quando, "fechamento_ref": fech,
        "selic_pct": round(_selic(), 2), "juro_continuo": round(r, 5),
        "vencimentos": vencs, "venc": venc, "atm": atm, "iv_atm_pct": round(pc[0]["iv"] * 100, 2) if pc else None,
        "linhas": sorted(linhas.values(), key=lambda l: l["strike"]),
        "exposicao": _exposicao(sel, spot, r),
        "exposicao_total": {k: v for k, v in _exposicao(perto, spot, r).items() if k != "por_strike"},
        "avisos": avisos,
        "metodo": {
            "volatilidade": "Implícita no último negócio de cada série, com o fechamento do papel no mesmo pregão. Série sem negócio usa o "
                            "sorriso do mesmo vencimento (interpolado pelo strike, só opções fora do dinheiro).",
            "gregas": "Black-Scholes no preço do papel agora, com a volatilidade do último pregão. Delta e gama por R$ 1 do papel, theta e charm "
                      "por pregão, vega, vanna e vomma por 1 ponto de volatilidade, rho por 1 p.p. de juro.",
            "tempo_e_juro": f"Dias úteis da B3 até o vencimento ÷ 252. Juro contínuo ln(1 + Selic {_selic():.2f}%).",
            "gex": "Gama × contratos em aberto × preço² × 1%: quanto os formadores de mercado comprariam ou venderiam, em R$, a cada 1% de "
                   "movimento. Calls somam e puts subtraem: isso SUPÕE que os formadores estão comprados nas calls e vendidos nas puts. "
                   "É hipótese de mercado, não posição medida: a B3 não publica quem está de cada lado.",
            "dex": "Delta × contratos em aberto × preço: exposição em R$ ao papel de quem está comprado nas opções. "
                   "Estimativa: os contratos em aberto são observados (B3), o delta é calculado (Black-Scholes com a volatilidade "
                   "implícita) e o lado de cada participante é premissa, porque a B3 não publica quem está comprado ou vendido.",
            "gamma_flip": "Preço do papel em que o GEX total troca de sinal (procurado entre −25% e +25%).",
            "dor_maxima": "Preço no vencimento em que os titulares das opções, somados, recebem menos.",
            "paredes": "Strike com mais calls em aberto (parede de compra) e com mais puts em aberto (parede de venda).",
        },
        "fontes": "Cadeia e fechamento: arquivo diário oficial da B3 (COTAHIST). Posição em aberto: B3, DerivativesOpenPositionFile. "
                  f"Preço do papel: {spot_fonte}.",
    }


def ao_vivo(tickers: list[str]) -> dict:
    """Último preço de séries específicas pela cotação da B3 (atraso ~15 min), para comparar com o teórico."""
    from pregao_ao_vivo import consultar_cotacao
    out = {}
    for tk in tickers[:20]:
        try:
            q = consultar_cotacao(tk)
        except Exception:
            q = None
        if q:
            out[tk.upper()] = {"ultimo": q["ultimo"], "variacao_pct": q.get("variacao_pct"), "hora": q.get("hora_dado")}
    return {"ok": True, "cotacoes": out}
