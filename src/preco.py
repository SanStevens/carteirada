"""Um preço só para o app inteiro: o mais fresco entre as fontes, sempre com horário e origem.

Antes cada tela lia uma tabela (varredura do TradingView, cotação da carteira, fechamento da B3) e o mesmo
papel aparecia com três preços. Ordem de confiança quando os horários empatam: ao vivo > carteira > varredura > fechamento.

Vale para qualquer ativo aberto em qualquer tela, esteja ou não na carteira: B3 (ações, FII, ETF, BDR, índices),
cripto (Binance) e exterior (TradingView). Cada preço sai com:
- quando: horário EFETIVO do dado (não a hora em que consultamos);
- atraso_min: atraso informado pela fonte (B3 e TradingView: 15 min; Binance: 0);
- estado_mercado: aberto / pré-abertura / after-market / fechado, lido do calendário da própria bolsa no dia
  (período de negociação publicado pelo Yahoo), nunca de horário fixo no código; sem essa informação: "não confirmado";
- status_preco: ao vivo / atrasado pela fonte / fechamento do último pregão / desatualizado / indisponível.
Cache antigo nunca sai rotulado como ao vivo: a situação é recalculada pela idade real do dado.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from regras_ir import TICKER_B3

_B3: dict[str, tuple[float, dict | None]] = {}
TTL_B3_S = 60


_POOL = None
_EM_BUSCA: set = set()
_POOL_TRAVA = threading.Lock()


_B3_SEM_NEGOCIO: set = set()   # a B3 respondeu, mas o papel não negociou hoje


def _buscar_b3(tk: str) -> None:
    try:
        from pregao_ao_vivo import consultar_cotacao
        q = consultar_cotacao(tk)
        if q is None:
            _B3_SEM_NEGOCIO.add(tk)
        else:
            _B3_SEM_NEGOCIO.discard(tk)
    except Exception:
        q = None
        _B3_SEM_NEGOCIO.discard(tk)
    _B3[tk] = (time.time(), q)
    with _POOL_TRAVA:
        _EM_BUSCA.discard(tk)


def _b3_agora(tk: str, esperar: bool = False) -> dict | None:
    """Cotação contínua do site da B3 (15 min de atraso), guardada 60 s.

    Entrega primeiro: sem cotação fresca guardada, devolve o que tem (ou nada) e busca em segundo plano,
    até 6 de cada vez. Antes cada papel esperava a rede em fila: 1.700 papéis = minutos de tela parada."""
    global _POOL
    agora = time.time()
    c = _B3.get(tk)
    if c and agora - c[0] < TTL_B3_S:
        return c[1]
    if esperar:
        _buscar_b3(tk)
        return _B3[tk][1]
    with _POOL_TRAVA:
        if tk not in _EM_BUSCA:
            _EM_BUSCA.add(tk)
            if _POOL is None:
                from concurrent.futures import ThreadPoolExecutor
                _POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="preco-b3")
            _POOL.submit(_buscar_b3, tk)
    return c[1] if c else None


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:19], f)
        except ValueError:
            continue
    return None


INDICES_B3 = {"IBOV", "IFIX", "SMLL", "IDIV", "IBXX", "IBXL", "IBRA", "IMAT", "ICON", "IFNC", "UTIL", "IEEX", "IMOB", "INDX", "BDRX", "IGCX", "ISEE"}
_RE_B3 = re.compile(rf"{TICKER_B3}[A-Z]?")
_UA = {"User-Agent": "Mozilla/5.0 (Carteirada local)"}


def tipo_ativo(ticker: str) -> str | None:
    """b3 (ações, FII, ETF, BDR, índices), cripto, exterior ou None. Papel da B3 sempre tem número; cripto é o
    que tem par em real na Binance; o resto (1 a 5 letras) é tratado como ação/ETF dos EUA."""
    t = (ticker or "").strip().upper()
    if t in INDICES_B3 or _RE_B3.fullmatch(t):
        return "b3"
    try:
        from cripto_ao_vivo import eh_cripto
        if eh_cripto(t):
            return "cripto"
    except Exception:
        pass
    return "exterior" if re.fullmatch(r"[A-Z]{1,5}", t) else None


def _get(url: str, corpo: dict | None = None, timeout: int = 8):
    h = dict(_UA, **({"Content-Type": "application/json"} if corpo else {}))
    req = urllib.request.Request(url, json.dumps(corpo).encode() if corpo else None, h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ---------------------------------------------------------------- calendário do dia, lido da fonte
_SESSAO: dict = {}
SESSAO_TTL_S = 900
_SIMBOLO_SESSAO = {"b3": "^BVSP", "exterior": "SPY"}


# ---------------------------------------------------------------- calendário oficial da B3
# Tabela da B3 (Horários de negociação no mercado de ações): pré-abertura 9:45–10:00, negociação 10:00–17:55,
# call de fechamento 17:55–18:00, after-market sem negociação. Os negócios gravados pelo app confirmam: contínuo até
# 17:54 e os negócios do leilão saindo até ~18:10. O Yahoo publica 10h–17h para o ^BVSP, errado; por isso a B3 não
# usa mais o calendário dele (só o horário do último negócio, opcional).
# Horário de verão americano (2º domingo de março ao 1º domingo de novembro): a B3 adianta o pregão em uma hora.
# A página atual não traz essa regra; ela fica como premissa e é conferida pelos negócios do último pregão gravado.
_BRT = timezone(timedelta(hours=-3))   # B3 = horário de Brasília, sem horário de verão desde 2019


def _domingo(ano: int, mes: int, n: int) -> date:
    d = date(ano, mes, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _verao_eua(d: date) -> bool:
    return _domingo(d.year, 3, 2) < d <= _domingo(d.year, 11, 1)   # vale do pregão seguinte à troca


_OBS = {"ts": 0.0, "v": None}


def _regime_observado() -> tuple[date, bool] | None:
    """(dia, pregão terminou 1 h antes) pelos negócios gravados do último pregão completo antes de hoje."""
    if time.time() - _OBS["ts"] < 3600:
        return _OBS["v"]
    v = None
    try:
        from db import conectar
        with conectar() as c:
            r = c.execute("SELECT data FROM negocios_b3 WHERE data < ? GROUP BY data HAVING COUNT(*) >= 500 "
                          "ORDER BY data DESC LIMIT 1", (date.today().isoformat(),)).fetchone()
            if r:
                h = lambda hh, mm: (hh * 60 + mm) * 60000
                tarde = c.execute("SELECT COUNT(*) FROM negocios_b3 WHERE data = ? AND ms BETWEEN ? AND ?", (r[0], h(17, 5), h(17, 50))).fetchone()[0]
                cedo = c.execute("SELECT COUNT(*) FROM negocios_b3 WHERE data = ? AND ms BETWEEN ? AND ?", (r[0], h(16, 0), h(16, 50))).fetchone()[0]
                if tarde > 20 or cedo > 20:
                    v = (date.fromisoformat(r[0]), tarde <= 20)
    except Exception:
        v = None
    _OBS.update(ts=time.time(), v=v)
    return v


def _b3_adiantado(d: date) -> bool:
    regra = _verao_eua(d)
    obs = _regime_observado()
    if obs and _verao_eua(obs[0]) == regra and obs[1] != _verao_eua(obs[0]):
        return not regra   # o pregão observado no mesmo regime contradiz a premissa: vale o observado
    return regra


def _dia_pregao_b3(d: date) -> bool:
    from opcoes import dia_util
    return dia_util(d)


def sessao_b3(dia: date | None = None) -> dict:
    """Sessão oficial da B3 no dia (ou no último pregão, se o dia não tem pregão), em horário local da máquina."""
    d = dia or datetime.now(_BRT).date()
    while not _dia_pregao_b3(d):
        d -= timedelta(days=1)
    from opcoes import _pascoa
    cinzas = d == _pascoa(d.year) - timedelta(days=46)   # quarta-feira de cinzas: pregão começa às 13h
    k = -1 if _b3_adiantado(d) else 0
    loc = lambda hh, mm: (datetime(d.year, d.month, d.day, hh, mm, tzinfo=_BRT) + timedelta(hours=k)).astimezone().replace(tzinfo=None)
    return {"dia": d, "ini_pre": loc(12, 45) if cinzas else loc(9, 45), "ini": loc(13, 0) if cinzas else loc(10, 0),
            "fim": loc(18, 0), "fim_pos": loc(18, 30), "adiantado_verao_eua": bool(k)}


def sessao(tipo: str) -> dict | None:
    """Período de negociação de hoje (ou do último pregão) e o horário do último negócio do pregão regular.
    B3: calendário oficial (acima). Exterior: o período publicado pela fonte (feriado, pregão reduzido)."""
    if tipo == "b3":
        out = sessao_b3()
        y = _sessao_fonte("b3")
        out["ultimo_negocio"] = y.get("ultimo_negocio") if y else None
        return out
    return _sessao_fonte(tipo)


def _sessao_fonte(tipo: str) -> dict | None:
    simb = _SIMBOLO_SESSAO.get(tipo)
    if not simb:
        return None
    c = _SESSAO.get(tipo)
    if c and time.time() - c[0] < SESSAO_TTL_S:
        return c[1]
    out = None
    for host in ("query1", "query2"):
        try:
            m = _get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(simb)}?range=1d&interval=1d")["chart"]["result"][0]["meta"]
            p = m["currentTradingPeriod"]
            f = datetime.fromtimestamp
            out = {"ini_pre": f(p["pre"]["start"]), "ini": f(p["regular"]["start"]), "fim": f(p["regular"]["end"]),
                   "fim_pos": f(p["post"]["end"]), "ultimo_negocio": f(m["regularMarketTime"]) if m.get("regularMarketTime") else None}
            break
        except Exception:
            continue
    _SESSAO[tipo] = (time.time(), out)
    return out


# B3: o call de fechamento ocupa os últimos 5 minutos do pregão regular (regra da bolsa, relativa ao fim publicado
# para o dia; muda junto quando o pregão é reduzido ou o horário muda). Preço nesse intervalo é teórico de leilão.
LEILAO_FECHAMENTO_MIN = 5


def estado_mercado(tipo: str, agora: datetime | None = None) -> str:
    if tipo == "cripto":
        return "aberto (24 h)"
    s = sessao(tipo)
    if not s:
        return "não confirmado"
    agora = agora or datetime.now()
    if tipo == "b3" and s["fim"] - timedelta(minutes=LEILAO_FECHAMENTO_MIN) <= agora < s["fim"]:
        return "leilão de fechamento"
    if s["ini"] <= agora < s["fim"]:
        return "aberto"
    if s["ini_pre"] <= agora < s["ini"]:
        return "pré-abertura" if tipo != "b3" else "leilão de abertura"
    if s["fim"] <= agora < s["fim_pos"]:
        # B3 não tem after-market com negociação: é a janela em que o leilão de fechamento é apurado e publicado
        return "pós-fechamento" if tipo == "b3" else "after-market"
    return "fechado"


# ---------------------------------------------------------------- ao vivo: cripto e exterior
_EXT: dict[str, tuple[float, dict | None]] = {}
TTL_EXT_S = {"cripto": 10, "exterior": 60}


def _ler_cripto(tk: str) -> dict | None:
    base = tk[:-3] if tk.endswith("BRL") else tk
    for par, moeda in ((base + "BRL", "BRL"), (base + "USDT", "USD")):
        try:
            d = _get(f"https://api.binance.com/api/v3/ticker/24hr?symbol={par}", timeout=6)
            if d.get("lastPrice") is not None:
                return {"preco": float(d["lastPrice"]), "variacao_pct": round(float(d.get("priceChangePercent") or 0), 2),
                        "quando": datetime.fromtimestamp(d["closeTime"] / 1000), "moeda": moeda, "atraso_min": 0,
                        "fonte": f"Binance {par} (tempo real)"}
        except Exception:
            continue
    return None


def _ler_exterior(tk: str) -> dict | None:
    try:
        d = _get("https://scanner.tradingview.com/america/scan",
                 {"symbols": {"tickers": [f"{b}:{tk}" for b in ("NASDAQ", "NYSE", "AMEX")]},
                  "columns": ["close", "change", "update_mode", "exchange", "currency"]})
    except Exception:
        return None
    for row in d.get("data") or []:
        v = row.get("d") or []
        if v and v[0] is not None:
            m = re.search(r"(\d+)$", str(v[2] or ""))
            atraso = int(m.group(1)) // 60 if m else 0
            agora = datetime.now()
            quando = agora - timedelta(minutes=atraso)
            s = sessao("exterior")
            if s and estado_mercado("exterior", agora) != "aberto" and s.get("ultimo_negocio"):
                quando = min(quando, s["ultimo_negocio"])       # fora do pregão o preço é o do último negócio regular
            return {"preco": float(v[0]), "variacao_pct": round(float(v[1] or 0), 2), "quando": quando,
                    "moeda": v[4] or "USD", "atraso_min": atraso, "fonte": f"TradingView {v[3] or ''} (atraso {atraso} min)".replace("  ", " "),
                    "estimado": not s}
    return None


def _buscar_ext(tk: str, tipo: str) -> None:
    try:
        q = _ler_cripto(tk) if tipo == "cripto" else _ler_exterior(tk)
    except Exception:
        q = None
    _EXT[tk] = (time.time(), q)
    with _POOL_TRAVA:
        _EM_BUSCA.discard(tk)


def _ext_agora(tk: str, tipo: str, esperar: bool = False) -> dict | None:
    global _POOL
    c = _EXT.get(tk)
    if c and time.time() - c[0] < TTL_EXT_S.get(tipo, 60):
        return c[1]
    if esperar:
        _buscar_ext(tk, tipo)
        return _EXT[tk][1]
    with _POOL_TRAVA:
        if tk not in _EM_BUSCA:
            _EM_BUSCA.add(tk)
            if _POOL is None:
                from concurrent.futures import ThreadPoolExecutor
                _POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="preco-vivo")
            _POOL.submit(_buscar_ext, tk, tipo)
    return c[1] if c else None


def _situacao(tipo: str, quando: datetime, atraso: int, agora: datetime) -> tuple[str, str, bool]:
    """(estado do mercado, situação do preço, ao_vivo). A idade do dado decide, nunca a etiqueta da fonte."""
    est = estado_mercado(tipo, agora)
    idade = (agora - quando).total_seconds() / 60
    if tipo == "cripto":
        return est, ("ao vivo" if idade <= 3 else "desatualizado"), idade <= 3
    if est in ("aberto", "leilão de fechamento"):
        if idade <= atraso + 5:
            return est, (f"atrasado {atraso} min pela fonte" if atraso else "ao vivo"), True
        return est, "desatualizado", False
    s = sessao(tipo)
    ult = s.get("ultimo_negocio") if s else None
    fim = s.get("fim") if s else None
    # pregão encerrado, mas o feed atrasado ainda está entregando os últimos minutos (antes do leilão de fechamento)
    if fim and quando < fim - timedelta(minutes=1) and fim <= agora < fim + timedelta(minutes=atraso + 15) and quando.date() == fim.date():
        return est, f"atrasado {atraso} min pela fonte · pregão encerrado às {fim:%H:%M}", True
    if ult and quando >= ult - timedelta(minutes=30):
        return est, "fechamento do último pregão", False
    if est == "não confirmado" and idade <= atraso + 5:
        return est, f"atrasado {atraso} min pela fonte", True
    return est, "desatualizado", False


def preco_atual(ticker: str, buscar_b3: bool = True, esperar: bool = False) -> dict | None:
    """O preço mais fresco de qualquer ativo. buscar_b3=False: só o que já está gravado (contas pesadas).
    esperar=True: a tela de um ativo só espera a rede na primeira vez; as outras recebem o gravado e a busca
    roda atrás."""
    tk = ticker.strip().upper()
    tipo = tipo_ativo(tk) or "b3"
    agora = datetime.now()
    cands: list[tuple[datetime, int, dict]] = []
    if buscar_b3 and tipo == "b3":
        q = _b3_agora(tk, esperar=esperar)
        if q:
            quando = _dt(f"{q['data']} {q['hora_dado']}")
            if quando:
                s = sessao("b3") if esperar or tk in INDICES_B3 else _SESSAO.get("b3", (0, None))[1]
                if s and s.get("ultimo_negocio") and estado_mercado("b3", agora) not in ("aberto", "leilão de fechamento"):
                    quando = min(quando, s["ultimo_negocio"])   # depois do fechamento, fim de semana: vale o último negócio
                cands.append((quando, 3, {"preco": q["ultimo"], "variacao_pct": q.get("variacao_pct"), "quando": quando,
                                          "fonte": "B3 (cotação com 15 min de atraso)", "atraso_min": 15, "moeda": "BRL"}))
    elif buscar_b3 and tipo in ("cripto", "exterior"):
        q = _ext_agora(tk, tipo, esperar=esperar)
        if q:
            cands.append((q["quando"], 3, dict(q)))
    try:
        from db import conectar
        with conectar() as c:
            r = c.execute("SELECT preco_publico, variacao_pct, atualizado_em, fonte_publica FROM cotacoes WHERE ticker = ?", (tk,)).fetchone()
            if r and r["preco_publico"]:
                quando = _dt(r["atualizado_em"])
                if quando and "atraso" in (r["fonte_publica"] or "").lower():
                    from datetime import timedelta
                    quando -= timedelta(minutes=15)  # gravado na hora da consulta; o preço é de 15 min antes
                if quando:
                    cands.append((quando, 2, {"preco": r["preco_publico"], "variacao_pct": r["variacao_pct"], "quando": quando,
                                              "fonte": re.sub(r"\s*\((tempo real|público)\)", "", r["fonte_publica"] or "cotação da carteira") + " · valor gravado",
                                              "atraso_min": 15 if "atraso" in (r["fonte_publica"] or "").lower() else 0}))
            r = c.execute("SELECT preco, variacao_pct, data_ref, atualizado_em FROM mercado_cotacoes WHERE ticker = ? ORDER BY atualizado_em DESC LIMIT 1", (tk,)).fetchone()
            if r and r["preco"]:
                # a varredura grava data_ref do pregão anterior mesmo quando roda durante o dia: vale o menor dos dois
                quando = min(x for x in (_dt(r["atualizado_em"]), _dt(r["data_ref"] + " 18:00:00")) if x)
                cands.append((quando, 1, {"preco": r["preco"], "variacao_pct": r["variacao_pct"], "quando": quando,
                                          "fonte": "TradingView (varredura do mercado) · valor gravado", "atraso_min": 15}))
    except Exception:
        pass
    try:
        import bolsa_historica as bh
        conn = bh.conectar()
        try:
            from bolsa_ajuste import linha_do_ativo
            linha = linha_do_ativo(conn, tk)
            if linha:
                seg = linha[-1]
                r = conn.execute("SELECT data, fechamento FROM pregao WHERE ticker = ? ORDER BY data DESC LIMIT 2", (seg["ticker"],)).fetchall()
                if r:
                    d = str(r[0][0])
                    quando = _dt(f"{d[:4]}-{d[4:6]}-{d[6:]} 18:00:00")
                    var = (r[0][1] / r[1][1] - 1) * 100 if len(r) > 1 and r[1][1] else None
                    cands.append((quando, 0, {"preco": r[0][1], "variacao_pct": round(var, 2) if var is not None else None, "quando": quando,
                                              "fonte": "B3 (fechamento oficial)", "atraso_min": 0, "oficial": True}))
        finally:
            conn.close()
    except Exception:
        pass
    if not cands:
        return None
    cands.sort(key=lambda x: (x[0], x[1]))
    melhor = dict(cands[-1][2])
    if tipo != "b3":
        melhor.pop("oficial", None)
    melhor.setdefault("moeda", "USD" if tipo == "exterior" else "BRL")
    melhor.setdefault("atraso_min", 0)
    est, sit, vivo = _situacao(tipo, melhor["quando"], int(melhor["atraso_min"] or 0), agora)
    if tipo == "b3" and tk in _B3_SEM_NEGOCIO and melhor["quando"].date() < agora.date() and est in ("aberto", "leilão de fechamento", "after-market"):
        # a B3 respondeu e o papel não negociou hoje: é a idade do último negócio, não falha do feed
        sit, vivo = f"sem negócio hoje · último em {melhor['quando']:%d/%m}", False
    elif melhor.get("oficial") and sit == "desatualizado" and est != "aberto":
        sit = "fechamento oficial"
    melhor.update(tipo=tipo, estado_mercado=est, status_preco=sit, ao_vivo=vivo,
                  idade_min=max(0, round((agora - melhor["quando"]).total_seconds() / 60)))
    melhor["quando"] = melhor["quando"].strftime("%Y-%m-%d %H:%M:%S")
    return melhor


def precos_agora(tickers: list[str]) -> dict:
    """Preço de vários ativos visíveis numa tela (no máximo 40 por pedido); o primeiro pedido de cada um espera a rede."""
    out = {}
    for tk in [t.strip().upper() for t in tickers if t.strip()][:40]:
        try:
            out[tk] = preco_atual(tk, esperar=True)
        except Exception:
            out[tk] = None
    return out
