"""Camada de leitura da memória da bolsa: identidade, séries ajustadas e análises de renda.

Tudo aqui é derivado das tabelas brutas (pregao, evento, ticker_isin, indicador) do banco da bolsa:
nada é copiado, então um evento novo corrige na hora todos os números que dependem dele.

  linha_do_ativo  : os tickers que um mesmo papel já teve (PET4 -> PETR4), ligados pelo ISIN
  serie           : preço nominal, ajustado por desdobramento e ajustado por proventos (retorno total)
  renda_por_ano   : proventos por ano na base de ações de hoje, DY e sequência de pagamentos
  bola_de_neve    : quantas ações e quanta renda um investimento teria virado reinvestindo os proventos
  ranking_renda   : a bolsa inteira ordenada por consistência de pagamento
  verificar       : confere eventos contra o preço e aponta o que parece faltar
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta

import bolsa_historica as bh
import bolsa_indicadores as bi
from bolsa_eventos import TIPOS_DINHEIRO

# renda = o que a empresa distribui do lucro. Amortização devolve capital: é dinheiro no bolso (entra na bola de
# neve e no retorno total), mas não é renda (fica fora do DY, da sequência de anos pagando e da renda mensal)
TIPOS_RENDA = ("dividendo", "jcp", "rendimento")

LIMITE_SALTO = 0.45          # variação diária acima disso, sem evento, vira aviso
PROPORCOES_LIMPAS = [2, 3, 4, 5, 8, 10, 20, 25, 50, 100, 200, 500, 1000]
TOLERANCIA_INFERIDO = 0.03
MERCADO_CALMO = 0.05  # só deduz desdobramento em dia em que a ação mediana andou menos que isso
_MEDIANAS: dict[int, float | None] = {}  # proporção a até 3% de uma exata vira desdobramento inferido


def _br(n: int) -> str:
    t = str(n)
    return f"{t[6:]}/{t[4:6]}/{t[:4]}"


def _d(n: int) -> str:
    s = str(n)
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"


def _dt(n: int) -> date:
    return datetime.strptime(str(n), "%Y%m%d").date()


def _tk(ticker: str) -> str:
    tk = (ticker or "").upper().strip()
    return tk if tk.isalnum() else ""


# ------------------------------------------------------------------ identidade
GAP_CONTINUIDADE_DIAS = 45  # dois períodos "encostados" (troca de código/ticker sem buraco no histórico)


def _gap_dias(a_fim: int, b_ini: int) -> int:
    return abs((_dt(b_ini) - _dt(a_fim)).days)


def linha_do_ativo(conn: sqlite3.Connection, ticker: str, _vistos: set | None = None) -> list[dict]:
    """Linha do papel (ver `_linha_base`) mais os antecessores por troca de ticker (tabela `sucessao`).

    O primeiro período do ticker novo ganha a chave `sucede` {antigo, fator, data}: `_eventos` transforma a
    troca num desdobramento quando a proporção não é 1:1. Antecessor de antecessor também entra (VVAR3 -> VIIA3 -> BHIA3).
    """
    base = _linha_base(conn, ticker)
    if not base:
        return base
    vistos = set(_vistos or ()) | {sg["ticker"] for sg in base}
    tks = sorted({sg["ticker"] for sg in base})
    try:
        trocas = conn.execute(
            f"SELECT antigo, novo, fator, data FROM sucessao WHERE status = 'ok' AND novo IN ({','.join('?' * len(tks))})",
            tks).fetchall()
    except sqlite3.OperationalError:
        trocas = []
    antes = []
    for antigo, novo, fator, data in trocas:
        if antigo in vistos or not data:
            continue
        ant = linha_do_ativo(conn, antigo, vistos)
        vistos |= {sg["ticker"] for sg in ant}
        antes += [dict(sg, ate=min(sg["ate"], data - 1)) for sg in ant if sg["de"] < data]
        primeiro = min((sg for sg in base if sg["ticker"] == novo), key=lambda sg: sg["de"], default=None)
        if primeiro is not None:
            primeiro["sucede"] = {"antigo": antigo, "fator": float(fator), "data": int(data)}
    linha = sorted(antes, key=lambda sg: (sg["de"], sg["ate"])) + base
    return linha if _vistos is not None else _cortar_emendas(conn, linha)


SALTO_EMENDA = 3.0  # emenda entre códigos diferentes com salto maior que isso, sem evento que explique, é corte


def _cortar_emendas(conn: sqlite3.Connection, linha: list[dict]) -> list[dict]:
    """Confere o preço em cada emenda entre dois códigos da linha; corta tudo antes de uma emenda que não fecha.

    Código antigo que a cadeia ligou por engano (ou dado podre dos anos 90) aparece como um salto enorme no dia
    da troca. Troca de ticker com proporção (sucessão) espera o salto da proporção; desdobramento registrado
    perto da emenda também explica o salto."""
    corte = 0
    for k in range(1, len(linha)):
        a, b = linha[k - 1], linha[k]
        if a["ate"] >= b["de"] or (a["ticker"], a["isin"]) == (b["ticker"], b["isin"]):
            continue
        pa = conn.execute("SELECT fechamento FROM pregao WHERE ticker = ? AND data = ?", (a["ticker"], a["ate"])).fetchone()
        pb = conn.execute("SELECT fechamento FROM pregao WHERE ticker = ? AND data = ?", (b["ticker"], b["de"])).fetchone()
        if not pa or not pb or not pa[0] or not pb[0]:
            continue
        esperado = b["sucede"]["fator"] if b.get("sucede") and b["sucede"]["antigo"] == a["ticker"] else 1.0
        r = (pa[0] / pb[0]) / esperado
        if 1 / SALTO_EMENDA <= r <= SALTO_EMENDA:
            continue
        de = int((_dt(b["de"]) - timedelta(days=7)).strftime("%Y%m%d"))
        ate = int((_dt(b["de"]) + timedelta(days=7)).strftime("%Y%m%d"))
        tks = sorted({sg["ticker"] for sg in linha})
        fatores = [x[0] for x in conn.execute(
            f"""SELECT fator FROM evento WHERE ticker IN ({','.join('?' * len(tks))}) AND fator > 0
                AND tipo IN ('desdobramento', 'grupamento', 'bonificacao') AND data_ex BETWEEN ? AND ?""", (*tks, de, ate))]
        if any(1 / 1.35 <= r / f <= 1.35 for f in fatores):
            continue
        corte = k
    if corte:
        for sg in linha[corte:]:
            sg.setdefault("cortado_antes", linha[corte - 1]["ate"])
    return linha[corte:]


def _linha_base(conn: sqlite3.Connection, ticker: str) -> list[dict]:
    """Todos os períodos (ticker, código, de, até) do mesmo papel, ligados em cadeia.

    Passo 1: o ISIN atual liga os tickers que o papel teve (PET4 -> PETR4 em 1998).
    Passo 2: o mesmo ticker liga códigos diferentes (antes de 1997 a B3 usava um código antigo no lugar
    do ISIN), mas só quando os períodos encostam um no outro: ticker reaproveitado por outra empresa,
    anos depois, fica de fora.
    """
    tk = _tk(ticker)
    if not tk:
        return []
    r = conn.execute("SELECT isin FROM ticker_isin WHERE ticker = ? ORDER BY ultimo DESC LIMIT 1", (tk,)).fetchone()
    if not r:
        r2 = conn.execute("SELECT primeiro_pregao, ultimo_pregao FROM ativo_b3 WHERE ticker = ?", (tk,)).fetchone()
        return [{"ticker": tk, "isin": "", "de": r2[0], "ate": r2[1]}] if r2 else []
    codigos = {r[0]}
    for _ in range(6):
        marcas = ",".join("?" * len(codigos))
        segs = conn.execute(f"SELECT ticker, isin, primeiro, ultimo FROM ticker_isin WHERE isin IN ({marcas})", tuple(codigos)).fetchall()
        novos = set()
        for t, cod, ini, fim in segs:
            for t2, cod2, ini2, fim2 in conn.execute("SELECT ticker, isin, primeiro, ultimo FROM ticker_isin WHERE ticker = ? AND isin != ?", (t, cod)):
                if cod2 in codigos:
                    continue
                encosta = _gap_dias(fim2, ini) <= GAP_CONTINUIDADE_DIAS or _gap_dias(fim, ini2) <= GAP_CONTINUIDADE_DIAS or (ini2 <= fim and ini <= fim2)
                if encosta:
                    novos.add(cod2)
        if not novos:
            break
        codigos |= novos
    marcas = ",".join("?" * len(codigos))
    rows = conn.execute(f"SELECT ticker, isin, primeiro, ultimo FROM ticker_isin WHERE isin IN ({marcas}) ORDER BY primeiro, ultimo", tuple(codigos)).fetchall()
    return [{"ticker": x[0], "isin": x[1], "de": x[2], "ate": x[3]} for x in rows]


TIPOS_DESDOBRAMENTO = ("desdobramento", "grupamento", "bonificacao")
MARGEM_RESERVA_DIAS = 20   # o Yahoo preenche antes do primeiro provento do Fundamentus (com folga)...
MARGEM_DEPOIS_DIAS = 45    # ...e depois do último, quando o Fundamentus parou de atualizar (Fiagro)


def _eventos(conn: sqlite3.Connection, linha: list[dict], ate: int | None = None) -> tuple[list, list, list]:
    """Desdobramentos (data_ex, fator), proventos em dinheiro e a lista completa, para a linha do ativo.

    - Vale o histórico da empresa inteira: o Fundamentus guarda os proventos de antes da troca de ticker no
      ticker novo (ITUB4 tem os do Itaú desde 1996).
    - Proventos: o Fundamentus manda. O Yahoo ('yahoo_div') entra para quem o Fundamentus não cobre (Fiagro) e
      para o período anterior ao primeiro registro do Fundamentus.
    - O mesmo provento vindo de dois tickers da linha conta uma vez.
    - Troca de ticker com proporção diferente de 1:1 vira desdobramento no primeiro pregão do ticker novo
      (substitui o que o Yahoo tiver registrado perto dessa data com a mesma proporção).
    """
    tickers = list(dict.fromkeys(sg["ticker"] for sg in linha))
    brutos = []
    for tk in tickers:
        for e in conn.execute(
            """SELECT tipo, tipo_original, data_com, data_ex, data_pagamento, valor, fator, proporcao, fonte
               FROM evento WHERE ticker = ? ORDER BY data_ex""", (tk,)):
            e = dict(e)
            e["ticker"] = tk
            brutos.append(e)
    fund = sorted(e["data_ex"] for e in brutos if e["fonte"] == "fundamentus" and e["tipo"] in TIPOS_DINHEIRO)
    import bisect

    def reserva_vale(dex: int) -> bool:
        """Provento do Yahoo só entra onde o Fundamentus não tem nada perto e está fora do período dele."""
        if not fund:
            return True
        d = _dt(dex)
        if not (d < _dt(fund[0]) - timedelta(days=MARGEM_RESERVA_DIAS) or d > _dt(fund[-1]) + timedelta(days=MARGEM_DEPOIS_DIAS)):
            return False
        i = bisect.bisect_left(fund, dex)
        vizinhos = [fund[j] for j in (i - 1, i) if 0 <= j < len(fund)]
        return all(abs((_dt(v) - d).days) > MARGEM_RESERVA_DIAS for v in vizinhos)
    # contagem por ticker: dois pagamentos idênticos no mesmo dia do mesmo ticker são reais; entre tickers, repetição
    por_chave: dict[tuple, dict[str, list]] = {}
    outros = []
    for e in brutos:
        if e["tipo"] in TIPOS_DINHEIRO:
            if e["fonte"] == "yahoo_div" and not reserva_vale(e["data_ex"]):
                continue
            k = (e["data_ex"], e["tipo"], round(float(e["valor"] or 0), 6))
            por_chave.setdefault(k, {}).setdefault(e["ticker"], []).append(e)
        else:
            outros.append(e)
    todos = list(outros)
    for k, por_tk in por_chave.items():
        todos += max(por_tk.values(), key=len)
    # trocas de ticker com proporção
    for sg in linha:
        t = sg.get("sucede")
        if not t or abs(t["fator"] - 1) < 1e-9:
            continue
        perto = lambda e: (e["tipo"] in TIPOS_DESDOBRAMENTO and e["fator"]  # noqa: E731
                           and abs((_dt(e["data_ex"]) - _dt(t["data"])).days) <= 7
                           and abs(float(e["fator"]) / t["fator"] - 1) <= 0.03)
        todos = [e for e in todos if not perto(e)]
        todos.append({"tipo": "desdobramento" if t["fator"] > 1 else "grupamento",
                      "tipo_original": f"Troca {t['antigo']} → {sg['ticker']}", "data_com": None, "data_ex": t["data"],
                      "data_pagamento": None, "valor": None, "fator": t["fator"], "ticker": sg["ticker"],
                      "proporcao": f"{t['fator']:g}:1" if t["fator"] > 1 else f"1:{1 / t['fator']:g}", "fonte": "sucessao"})
    _estimar_pagamentos(brutos, todos)
    todos.sort(key=lambda e: (e["data_ex"], e["tipo"]))
    splits, cash = [], []
    for e in todos:
        if ate is not None and e["data_ex"] > ate:
            e["futuro"] = True
            continue
        if e["tipo"] in TIPOS_DESDOBRAMENTO and e["fator"]:
            splits.append((e["data_ex"], float(e["fator"])))
        elif e["tipo"] in TIPOS_DINHEIRO and e["valor"]:
            cash.append((e["data_ex"], float(e["valor"])))
    # o mesmo desdobramento pode vir de dois tickers da linha: um por data
    splits = sorted({d: f for d, f in splits}.items())
    return splits, sorted(cash), todos


def _estimar_pagamentos(brutos: list, todos: list) -> None:
    """Provento do Yahoo (que nunca traz data de pagamento) ganha uma estimativa: data ex + o prazo típico do próprio
    papel (mediana dos últimos 12 pagamentos com as duas datas). Sem histórico de prazo, fica sem data."""
    prazos = sorted(((e["data_ex"], (_dt(e["data_pagamento"]) - _dt(e["data_ex"])).days) for e in brutos
                     if e["tipo"] in TIPOS_DINHEIRO and e.get("data_pagamento") and e.get("data_ex")
                     and e["data_pagamento"] >= e["data_ex"]))[-12:]
    if not prazos:
        return
    dias = sorted(p for _, p in prazos)[len(prazos) // 2]
    for e in todos:
        # só o Yahoo: no Fundamentus, pagamento vazio quer dizer "a definir" pela empresa, e inventar data ali engana
        if (e.get("fonte") == "yahoo_div" and e["tipo"] in TIPOS_DINHEIRO and e.get("valor")
                and not e.get("data_pagamento") and e.get("data_ex")):
            d = _dt(e["data_ex"]) + timedelta(days=dias)
            while d.weekday() >= 5:
                d += timedelta(days=1)
            e["data_pagamento"] = int(d.strftime("%Y%m%d"))
            e["pagamento_estimado"] = True
            e["prazo_tipico_dias"] = dias


def _splits_de(eventos: list) -> list[tuple[int, float]]:
    s = [(e["data_ex"], float(e["fator"])) for e in eventos
         if not e.get("futuro") and e["tipo"] in TIPOS_DESDOBRAMENTO and e["fator"]]
    return sorted({d: f for d, f in s}.items())


def _conferir_herdados(linha: list[dict], datas: list[int], fech: list[float], eventos: list) -> tuple[list, list, list]:
    """Desdobramento datado antes de o ticker dele existir (herdado da empresa antecessora) só entra se o salto
    do preço na linha costurada confirmar. O Yahoo guarda no ticker novo eventos de outras classes da empresa
    antiga que não aconteceram na linha que seguimos (ABEV3: um 1:5 em 2000 sem mexer no preço da AMBV4)."""
    inicio = {}
    for sg in linha:
        inicio[sg["ticker"]] = min(inicio.get(sg["ticker"], sg["de"]), sg["de"])
    idx = {d: i for i, d in enumerate(datas)}
    manter, descartados = [], []
    for e in eventos:
        herdado = (e["tipo"] in TIPOS_DESDOBRAMENTO and e["fator"] and not e.get("futuro")
                   and e.get("fonte") not in ("sucessao", "inferido") and e["data_ex"] < inicio.get(e["ticker"], 0))
        if herdado and datas and datas[0] < e["data_ex"] <= datas[-1]:
            i = idx.get(e["data_ex"]) or next((k for k, d in enumerate(datas) if d >= e["data_ex"]), None)
            salto = fech[i - 1] / fech[i] if i and fech[i] else 0
            f = float(e["fator"])
            if not salto or not (f / 1.35 <= salto <= f * 1.35):
                descartados.append({"data": e["data_ex"], "variacao": round(salto, 4),
                                    "motivo": f"{e.get('proporcao') or f'{f:g}:1'} do {e.get('fonte')} em {_d(e['data_ex'])} ignorado: "
                                              f"veio da empresa antecessora e o preço da linha mudou {salto:.4g}x"})
                continue
        manter.append(e)
    return _splits_de(manter), manter, descartados


def tem_proventos(cobertura: dict) -> bool:
    """Alguma fonte de proventos respondeu para o papel (Fundamentus, ou o Yahoo como reserva)."""
    def ok(f):
        c = cobertura.get(f)
        return bool(c) and (c.get("status") if isinstance(c, dict) else "ok") == "ok"
    return ok("fundamentus") or (ok("yahoo_div") and (cobertura.get("yahoo_div") or {}).get("eventos", 1) > 0)


def _pregoes(conn: sqlite3.Connection, linha: list[dict]) -> list[tuple]:
    out: dict[int, tuple] = {}
    for seg in linha:
        for r in conn.execute(
            "SELECT data, abertura, maxima, minima, fechamento, volume FROM pregao WHERE ticker = ? AND data BETWEEN ? AND ? AND fechamento > 0 ORDER BY data",
            (seg["ticker"], seg["de"], seg["ate"]),
        ):
            out[r[0]] = tuple(r)
    return [out[k] for k in sorted(out)]


# ------------------------------------------------------------------ séries ajustadas
def _ajustar(datas: list[int], fech: list[float], splits: list, cash: list) -> tuple[list, list, list]:
    """Fatores de trás para frente: c = preço / desdobramentos futuros; a = c × (1 − D/P) de cada provento futuro."""
    n = len(datas)
    c, a = [0.0] * n, [0.0] * n
    ignorados = []
    cum_s, cum_d = 1.0, 1.0
    js, jc = len(splits) - 1, len(cash) - 1
    for i in range(n - 1, -1, -1):
        d = datas[i]
        while js >= 0 and splits[js][0] > d:
            cum_s *= splits[js][1]
            js -= 1
        while jc >= 0 and cash[jc][0] > d:
            ex, valor = cash[jc]
            p = fech[i]  # último fechamento antes da data ex, na mesma base nominal do provento
            if p > 0 and valor / p < 0.9:
                cum_d *= 1 - valor / p
            else:
                ignorados.append(ex)
            jc -= 1
        c[i] = fech[i] / cum_s
        a[i] = c[i] * cum_d
    return c, a, ignorados


SALTO_INEXPLICADO = 10.0  # depois do ajuste, salto de 10x num pregão sem evento: o que vem antes não serve


def _inicio_confiavel(c: list[float]) -> int:
    """Índice a partir do qual a série ajustada não tem nenhum salto absurdo sem explicação."""
    ini = 0
    for i in range(1, len(c)):
        if c[i - 1] > 0 and c[i] > 0:
            r = c[i] / c[i - 1]
            if r > SALTO_INEXPLICADO or r < 1 / SALTO_INEXPLICADO:
                ini = i
    return ini


_SERIE_CACHE: dict = {}
SERIE_CACHE_MAX = 1200
_SERIE_TRAVA = threading.Lock()


_VERSAO_MEMO: dict = {}   # arquivo → (assinatura do arquivo, versão): seis contagens por série custavam minutos com 1.700 papéis


def _versao_memoria(conn: sqlite3.Connection) -> tuple:
    """Versão da memória, relida só quando o arquivo do banco mudou (pregão ou evento novo invalida as séries)."""
    arq = _arquivo(conn)
    assinatura = _assinatura_arquivo(arq)
    m = _VERSAO_MEMO.get(arq)
    if m and assinatura is not None and m[0] == assinatura and conn.total_changes == 0:
        return m[1]
    v = _versao_memoria_ler(conn)
    _VERSAO_MEMO[arq] = (assinatura, v)
    return v


def _assinatura_arquivo(arq: str):
    """Muda a cada gravação no banco (arquivo principal ou WAL): a versão é relida só quando algo mudou."""
    try:
        a = os.stat(arq)
        try:
            w = os.stat(arq + "-wal")
            return (a.st_mtime_ns, a.st_size, w.st_mtime_ns, w.st_size)
        except OSError:
            return (a.st_mtime_ns, a.st_size)
    except (OSError, TypeError):
        return None


def _versao_memoria_ler(conn: sqlite3.Connection) -> tuple:
    """Muda sempre que entra pregão ou evento novo: invalida o cache das séries sem precisar avisar ninguém."""
    a = conn.execute("SELECT MAX(data) FROM calendario").fetchone()[0]
    b = conn.execute("SELECT COUNT(*), MAX(id) FROM evento").fetchone()
    c = conn.execute("SELECT COUNT(*) FROM ticker_isin").fetchone()[0]
    d = conn.execute("SELECT COUNT(*), COALESCE(SUM(data), 0) FROM anomalia").fetchone()
    e = conn.execute("SELECT COUNT(*), COALESCE(SUM(data), 0) FROM sucessao WHERE status = 'ok'").fetchone()
    m = conn.execute("SELECT COUNT(*) FROM marca_ano").fetchone()[0]
    return (_arquivo(conn), a, b[0], b[1], c, d[0], d[1], e[0], e[1], m)


def _arquivo(conn: sqlite3.Connection) -> str:
    return conn.execute("PRAGMA database_list").fetchone()[2]


def serie(ticker: str, desde: int | None = None, conn: sqlite3.Connection | None = None, inteira: bool = False) -> dict:
    """Série do papel com os três preços e os eventos usados (resultado tratado como somente leitura).

    Começa depois do último salto absurdo sem explicação (dado podre antigo); `inteira=True` devolve tudo,
    para a conferência conseguir deduzir desdobramentos onde a série ainda não fecha."""
    tk = _tk(ticker)
    if not tk:
        return {"ok": False, "erro": "Ticker inválido."}
    fechar = conn is None
    conn = conn or bh.conectar()
    try:
        chave = (tk, desde, inteira, _versao_memoria(conn))
        with _SERIE_TRAVA:
            if chave in _SERIE_CACHE:
                r = _SERIE_CACHE.pop(chave)
                _SERIE_CACHE[chave] = r   # volta para o fim da fila (usado agora)
                return r
        r = _serie(conn, tk, desde, inteira)
        with _SERIE_TRAVA:
            # LRU: com mais papéis que o limite, sai só o mais antigo (antes apagava tudo e nunca acertava)
            while len(_SERIE_CACHE) >= SERIE_CACHE_MAX:
                _SERIE_CACHE.pop(next(iter(_SERIE_CACHE)))
            _SERIE_CACHE[chave] = r
        return r
    finally:
        if fechar:
            conn.close()


def _serie(conn: sqlite3.Connection, tk: str, desde: int | None, inteira: bool = False) -> dict:
    if True:
        linha = linha_do_ativo(conn, tk)
        rows = _pregoes(conn, linha)
        if not rows:
            return {"ok": False, "erro": f"{tk} não tem pregões na memória da bolsa."}
        datas = [r[0] for r in rows]
        fech = [r[4] for r in rows]
        splits, cash, eventos = _eventos(conn, linha, ate=datas[-1])
        splits, eventos, descartados = _conferir_herdados(linha, datas, fech, eventos)
        c, a, ignorados = _ajustar(datas, fech, splits, cash)
        cob = {r[0]: dict(r) for r in conn.execute(
            "SELECT fonte, status, eventos, atualizado_em FROM cobertura_evento WHERE ticker = ?", (tk,))}
        anomalias = [dict(r) for r in conn.execute("SELECT data, variacao, motivo FROM anomalia WHERE ticker = ? ORDER BY data", (tk,))]
    i0 = 0 if inteira else _inicio_confiavel(c)
    cortado = datas[i0] if i0 else None
    if desde:
        while i0 < len(datas) and datas[i0] < desde:
            i0 += 1
    avisos = []
    if cortado:
        avisos.append(f"O histórico antes de {_br(cortado)} tem um salto de preço sem explicação (dado antigo da B3): a série começa aí.")
    if not tem_proventos(cob):
        avisos.append("Proventos ainda não coletados para este ativo: o ajuste por proventos chega em instantes.")
    if ignorados:
        avisos.append(f"{len(ignorados)} provento(s) maiores que 90% do preço foram ignorados no ajuste (dado suspeito).")
    return {
        "ok": True,
        "ticker": tk,
        "linha": linha,
        "datas": datas[i0:],
        "nominal": fech[i0:],
        "volume": [r[5] for r in rows][i0:],
        "ajustado_desdobramento": [round(x, 6) for x in c[i0:]],
        "ajustado_total": [round(x, 6) for x in a[i0:]],
        "eventos": eventos,
        "cobertura": cob,
        "anomalias": anomalias,
        "avisos": avisos,
        "descartados": descartados,
        "inicio_confiavel": cortado,
    }


def precos_para_pagina(ticker: str) -> dict | None:
    """Mesmo formato que a página do ativo usava do Yahoo, agora da memória local. None se não cobre o ativo."""
    try:
        s = serie(ticker)
    except sqlite3.Error:
        return None
    if not s.get("ok") or not tem_proventos(s["cobertura"]) or len(s["datas"]) < 30:
        return None
    hoje = date.today()
    if (hoje - _dt(s["datas"][-1])).days > 10:
        return None  # parou de negociar ou a memória está atrasada: deixa a fonte online responder
    splits = [(e["data_ex"], float(e["fator"])) for e in s["eventos"] if not e.get("futuro") and e["tipo"] in ("desdobramento", "grupamento", "bonificacao") and e["fator"]]

    def base_hoje(data_ex: int, valor: float) -> float:
        f = 1.0
        for d, fat in splits:
            if d > data_ex:
                f *= fat
        return valor / f

    provs = sorted(
        (_d(e["data_ex"]), round(base_hoje(e["data_ex"], float(e["valor"])), 6))
        for e in s["eventos"] if not e.get("futuro") and e["tipo"] in TIPOS_DINHEIRO and e["valor"]
    )
    desd = sorted((_d(e["data_ex"]), e.get("proporcao") or f"{e['fator']:g}:1") for e in s["eventos"] if e["tipo"] in ("desdobramento", "grupamento", "bonificacao"))
    return {
        "ok": True,
        "t": [_d(x) for x in s["datas"]],
        "c": [round(x, 4) for x in s["ajustado_desdobramento"]],
        "a": [round(x, 4) for x in s["ajustado_total"]],
        "proventos": provs,
        "desdobramentos": desd,
        "fonte": "B3 (série histórica oficial) + Fundamentus + Yahoo, guardados no seu computador",
        "avisos_memoria": s["avisos"],
    }


# ------------------------------------------------------------------ renda (a lente do investidor de dividendos)
def ultimos_proventos(ticker: str, limite: int = 8) -> dict:
    """Os últimos proventos em dinheiro que a memória da bolsa conhece de um papel, do mais novo para o mais velho.

    Serve para preencher o registro manual sem a pessoa digitar valor e datas: o valor é o por ação
    como foi anunciado (sem ajuste por desdobramento), que é o que aparece no aviso da empresa.
    """
    s = serie(ticker)
    if not s.get("ok"):
        return s
    evs = [e for e in s["eventos"] if e["tipo"] in TIPOS_DINHEIRO and e.get("valor")]
    evs.sort(key=lambda e: e.get("data_ex") or 0, reverse=True)
    itens = [{"tipo": e["tipo"], "valor": round(float(e["valor"]), 6), "data_com": e.get("data_com"), "data_ex": e.get("data_ex"),
              "pagamento": e.get("data_pagamento"), "futuro": bool(e.get("futuro"))} for e in evs[:max(1, min(limite, 30))]]
    return {"ok": True, "ticker": s.get("ticker") or ticker.upper(), "itens": itens}


def renda_por_ano(ticker: str, conn: sqlite3.Connection | None = None) -> dict:
    """Proventos por ano (data ex) na base de ações de hoje, DY do ano e sequência de pagamentos."""
    fechar = conn is None
    conn = conn or bh.conectar()
    try:
        s = serie(ticker, conn=conn)
        marcados = marcas_por_ano(conn, s["linha"]) if s.get("ok") else {}
    finally:
        if fechar:
            conn.close()
    if not s.get("ok"):
        return s
    datas, c = s["datas"], s["ajustado_desdobramento"]
    splits = [(e["data_ex"], float(e["fator"])) for e in s["eventos"] if not e.get("futuro") and e["tipo"] in ("desdobramento", "grupamento", "bonificacao") and e["fator"]]

    def base_hoje(data_ex: int, valor: float) -> float:
        f = 1.0
        for d, fat in splits:
            if d > data_ex:
                f *= fat
        return valor / f

    fim_ano: dict[int, float] = {}
    for d, px in zip(datas, c):
        fim_ano[d // 10000] = px
    anos: dict[int, dict] = {}
    anos_amort: dict[int, float] = {}
    a_receber = []
    provisionados = []  # data ex já passou, pagamento ainda vai cair: quem tinha na data com recebe
    hoje_int = int(date.today().strftime("%Y%m%d"))
    for e in s["eventos"]:
        if e["tipo"] not in TIPOS_DINHEIRO or not e["valor"]:
            continue
        v = base_hoje(e["data_ex"], float(e["valor"]))
        if e.get("futuro"):
            a_receber.append({"tipo": e["tipo"], "data_com": e["data_com"], "data_ex": e["data_ex"], "pagamento": e["data_pagamento"], "valor": round(v, 6)})
            continue
        if e["data_pagamento"] and e["data_pagamento"] > hoje_int:
            provisionados.append({"tipo": e["tipo"], "data_com": e["data_com"], "data_ex": e["data_ex"], "pagamento": e["data_pagamento"], "valor": round(v, 6)})
        ano = e["data_ex"] // 10000
        if e["tipo"] not in TIPOS_RENDA:
            y = anos_amort.setdefault(ano, 0.0)
            anos_amort[ano] = y + v
            continue
        x = anos.setdefault(ano, {"ano": ano, "valor": 0.0, "pagamentos": 0, "tipos": {}})
        x["valor"] += v
        x["pagamentos"] += 1
        x["tipos"][e["tipo"]] = round(x["tipos"].get(e["tipo"], 0.0) + v, 6)
    hoje = date.today()
    if not anos:
        return {"ok": True, "ticker": s["ticker"], "anos": [], "sequencia": 0, "desde": None, "a_receber": a_receber,
                "provisionados": provisionados, "cobertura": s["cobertura"]}
    primeiro_valor = min(anos)
    # antes do primeiro valor registrado, a marca de data ex da B3 prova que houve provento (sem o valor)
    antigos = {a: n for a, n in marcados.items() if a < primeiro_valor}
    primeiro = min([primeiro_valor, *antigos])
    lista = []
    for ano in range(primeiro, hoje.year + 1):
        x = anos.get(ano, {"ano": ano, "valor": 0.0, "pagamentos": 0, "tipos": {}})
        px = fim_ano.get(ano)
        x["valor"] = round(x["valor"], 6)
        x["dy"] = round(x["valor"] / px * 100, 2) if px and ano < hoje.year and x["valor"] else None
        x["parcial"] = ano == hoje.year
        if anos_amort.get(ano):
            x["amortizacao"] = round(anos_amort[ano], 6)
        if ano in antigos:
            x["marcado"] = True  # a B3 marcou ex-provento; o valor não chegou até nós
            x["pagamentos"] = antigos[ano]
        lista.append(x)
    # sequência: anos completos seguidos pagando, contando para trás a partir do ano passado
    seq, desde = 0, None
    for x in reversed([y for y in lista if not y["parcial"]]):
        if x["valor"] > 0 or x.get("marcado"):
            seq += 1
            desde = x["ano"]
        else:
            break
    completos = [y for y in lista if not y["parcial"]]
    ult10 = completos[-11:]
    cortes = sum(1 for a, b in zip(ult10, ult10[1:]) if a["valor"] > 0 and b["valor"] < a["valor"] * 0.75)
    cresceu = sum(1 for a, b in zip(ult10, ult10[1:]) if a["valor"] > 0 and b["valor"] > a["valor"])

    def cagr(n: int):
        if len(completos) <= n:
            return None
        ini, fim = completos[-1 - n]["valor"], completos[-1]["valor"]
        return round(((fim / ini) ** (1 / n) - 1) * 100, 2) if ini > 0 and fim > 0 else None

    um_ano = int((hoje - timedelta(days=365)).strftime("%Y%m%d"))
    soma12 = sum(base_hoje(e["data_ex"], float(e["valor"])) for e in s["eventos"]
                 if e["tipo"] in TIPOS_RENDA and e["valor"] and not e.get("futuro") and e["data_ex"] >= um_ano)
    dys = [y["dy"] for y in completos[-5:] if y["dy"] is not None]
    return {
        "ok": True,
        "ticker": s["ticker"],
        "anos": lista,
        "sequencia": seq,
        "desde": desde,
        "registro_desde": primeiro,
        "valores_desde": primeiro_valor,
        "cortes_10a": cortes,
        "anos_crescendo_10a": cresceu,
        "cagr_5a": cagr(5),
        "cagr_10a": cagr(10),
        "dpa_12m": round(soma12, 6),
        "dy_12m": round(soma12 / c[-1] * 100, 2) if c and c[-1] else None,
        "dy_medio_5a": round(sum(dys) / len(dys), 2) if dys else None,
        "preco": c[-1] if c else None,
        "a_receber": a_receber,
        "provisionados": sorted(provisionados, key=lambda x: x["pagamento"]),
        "cobertura": s["cobertura"],
    }


def bonus_marcados(conn: sqlite3.Connection, linha: list[dict]) -> set[int]:
    """Datas em que a B3 marcou ex-bonificação (EB) em algum segmento da linha do papel."""
    out: set[int] = set()
    for sg in linha:
        try:
            out.update(r[0] for r in conn.execute(
                "SELECT data FROM marca_bonus WHERE ticker = ? AND data BETWEEN ? AND ?", (sg["ticker"], sg["de"], sg["ate"])))
        except sqlite3.OperationalError:
            return set()
    return out


def marcas_por_ano(conn: sqlite3.Connection, linha: list[dict]) -> dict[int, int]:
    """Quantas datas ex de provento em dinheiro a B3 marcou por ano na linha do papel.

    A marca fica alguns pregões seguidos depois da data ex: um provento novo começa depois de mais de 5 dias
    corridos sem marca (fim de semana e feriado não quebram a sequência)."""
    out: dict[int, int] = {}
    for sg in linha:
        try:
            datas = [r[0] for r in conn.execute(
                "SELECT data FROM marca_ex WHERE ticker = ? AND data BETWEEN ? AND ? ORDER BY data",
                (sg["ticker"], sg["de"], sg["ate"]))]
        except sqlite3.OperationalError:
            return {}
        ant = None
        for d in datas:
            if ant is None or (_dt(d) - _dt(ant)).days > 5:
                out[d // 10000] = out.get(d // 10000, 0) + 1
            ant = d
    return out


IR_JCP = 0.15  # imposto retido na fonte sobre JCP (pessoa física) pago até 2025; dividendos e rendimentos de FII: isentos
IR_JCP_2026 = 0.175  # JCP pago de 01/01/2026 em diante (Lei Complementar 224/2025)


def _data_int(v) -> int:
    try:
        return int(str(v or "").replace("-", "")[:8])
    except ValueError:
        return 0


def ir_jcp(pagamento, credito=None) -> float:
    """Retenção do JCP na data em que ele é pago ou creditado, o que vier primeiro: 15% até 2025, 17,5% de 2026 em
    diante (LC 224/2025). JCP creditado em dezembro de 2025 e pago em 2026 retém 15%. A mesma regra em todas as telas."""
    datas = [d for d in (_data_int(pagamento), _data_int(credito)) if d]
    d = min(datas) if datas else 0
    return IR_JCP_2026 if d >= 20260101 else IR_JCP


def bruto_do_credito(valor: float, quantidade: float, valor_unitario: float, tipo: str, data, credito=None) -> float:
    """Valor bruto de um provento a partir do crédito do extrato da B3, que traz o que caiu na conta: no JCP (e no
    dividendo acima de R$ 50 mil no mês) já sem o IR. Quantidade × valor por papel dá o bruto quando vem preenchido."""
    cheio = quantidade * valor_unitario if quantidade and valor_unitario else 0.0
    if cheio and valor < cheio * 0.97:
        return cheio                       # valor por papel bruto, crédito líquido
    if tipo == "jcp":                      # o JCP cai sempre líquido: valor por papel igual ao crédito é líquido também
        return valor / (1 - ir_jcp(data, credito))
    return valor


LIMITE_DIVIDENDO_MES = 50000.0  # Lei 15.270/2025: acima disso no mês, a mesma empresa retém 10% sobre o total pago
IR_DIVIDENDO_ACIMA = 0.10


_APROVACOES: dict[str, tuple[float, list[tuple[int, int]]]] = {}


def _aprovacoes_do_papel(ticker: str) -> list[tuple[int, int]]:
    """(data com, aprovado em) dos dividendos do papel, pela página da empresa na B3 (tabela aprovacao_b3)."""
    tk = (ticker or "").strip().upper()
    agora = time.monotonic()
    p = bh.caminho_banco()
    chave = f"{p}|{tk}"
    if chave in _APROVACOES and agora - _APROVACOES[chave][0] < 60:
        return _APROVACOES[chave][1]
    lst: list[tuple[int, int]] = []
    try:
        if os.path.exists(p):
            c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
            try:
                lst = [(int(r[0]), int(r[1])) for r in c.execute(
                    "SELECT a.data_com, a.aprovado_em FROM aprovacao_b3 a JOIN ativo_b3 t ON t.isin = a.isin "
                    "WHERE t.ticker = ? AND a.tipo = 'dividendo'", (tk,))]
            finally:
                c.close()
    except sqlite3.Error:
        lst = []
    _APROVACOES[chave] = (agora, lst)
    return lst


def aprovado_ate_2025(credito, ticker: str | None = None) -> bool:
    """Transição da Lei 15.270/2025 (art. 6º-A, § 3º, da Lei 9.250/1995): dividendo de lucro até 2025 com distribuição
    aprovada até 31/12/2025, pago nos termos da aprovação, não tem os 10%. Vale a data de aprovação que a B3 publica (o
    Itaú aprovou em dezembro de 2025 proventos com data com em 2026 inteiro). Sem ela, a data com: a aprovação vem antes
    dela, então data com até 31/12/2025 é aprovação em 2025; com data com em 2026 o app conta a retenção."""
    d = _data_int(credito)
    if ticker and d:
        perto = [ap for dc, ap in _aprovacoes_do_papel(ticker) if abs((_dt(dc) - _dt(d)).days) <= 3]
        if perto:
            return max(perto) < 20260101   # dois dividendos na mesma data com, um aprovado em 2026: conta a retenção
    return bool(d) and d < 20260101


def _iso_pag(pagamento) -> str:
    s = str(pagamento or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return s[:10]


def empresa_do_papel(ticker: str) -> str:
    """PETR3 e PETR4 são a mesma empresa (o limite de R$ 50 mil é por empresa pagadora, não por papel)."""
    return (ticker or "").strip().upper()[:4]


def dividendos_acima_do_limite(pagamentos) -> set:
    """Recebe (ticker, tipo, pagamento, bruto, fii[, data com]) de cada provento e devolve as (empresa, mês) em que os
    dividendos pagos a partir de 2026 passam de R$ 50 mil: nesses meses a empresa retém 10% sobre o total do mês, não só
    sobre o que passa. JCP tem regra própria, rendimento de FII/Fiagro fica de fora, e dividendo aprovado até 2025
    (data com até 31/12/2025) também, pela regra de transição."""
    total: dict[tuple, float] = {}
    for tk, tipo, pag, bruto, fii, *resto in pagamentos:
        p = _iso_pag(pag)
        if tipo != "dividendo" or fii or p < "2026-01-01" or not bruto or (resto and aprovado_ate_2025(resto[0], tk)):
            continue
        k = (empresa_do_papel(tk), p[:7])
        total[k] = total.get(k, 0.0) + float(bruto)
    return {k for k, v in total.items() if v > LIMITE_DIVIDENDO_MES + 1e-9}


_NAO_EMPRESA: dict[str, bool] = {}


def nao_e_empresa(ticker: str) -> bool:
    """FII, Fiagro, fundo de infraestrutura, ETF e BDR não entram na regra dos R$ 50 mil (ela é para lucro de empresa)."""
    tk = (ticker or "").strip().upper()
    if tk not in _NAO_EMPRESA:
        try:
            import imposto
            _NAO_EMPRESA[tk] = imposto.classificar(tk)["tipo"] not in ("acao", "unit")
        except Exception:
            return False
    return _NAO_EMPRESA[tk]


def ir_dividendo(ticker: str, pagamento, acima: set, credito=None) -> float:
    if aprovado_ate_2025(credito, ticker):
        return 0.0
    return IR_DIVIDENDO_ACIMA if (empresa_do_papel(ticker), _iso_pag(pagamento)[:7]) in acima else 0.0


def ir_provento(ticker: str, tipo: str, pagamento, acima: set, fii: bool = False, credito=None) -> float:
    """Alíquota retida na fonte de um provento de pessoa física residente: JCP pela data do pagamento ou do crédito (data
    com), a que vier primeiro; dividendo de empresa acima de R$ 50 mil no mês (2026 em diante) a 10%; o resto isento."""
    if tipo == "jcp":
        return ir_jcp(pagamento, credito)
    if tipo == "dividendo" and not fii:
        return ir_dividendo(ticker, pagamento, acima, credito)
    return 0.0


def bola_de_neve(ticker: str, desde: int, valor_inicial: float = 10000.0, aporte_mensal: float = 0.0,
                 reinvestir: bool = True, conn: sqlite3.Connection | None = None) -> dict:
    """Simula comprar em `desde` e segurar até hoje, do jeito que acontece na vida real.

    - Só compra ações inteiras; o troco fica em caixa e entra na próxima compra.
    - Provento entra no caixa no dia do pagamento (JCP já líquido de IR) e é reinvestido no mesmo dia.
    - Desdobramento e grupamento multiplicam a quantidade; fração de bonificação vira dinheiro (leilão da B3).
    - Separa as ações compradas com o seu dinheiro das que os próprios proventos compraram: essa é a bola de neve.
    - Compara com o mesmo dinheiro no CDI e com a inflação do período, e roda a versão "gastando os proventos".
    """
    fechar = conn is None
    conn = conn or bh.conectar()
    try:
        tk = _tk(ticker)
        linha = linha_do_ativo(conn, tk)
        rows = _pregoes(conn, linha)
        if not rows:
            return {"ok": False, "erro": f"{tk} não tem pregões na memória da bolsa."}
        splits, _, eventos = _eventos(conn, linha, ate=rows[-1][0])
        splits, eventos, _ = _conferir_herdados(linha, [r[0] for r in rows], [r[4] for r in rows], eventos)
        c_aj, _, _ = _ajustar([r[0] for r in rows], [r[4] for r in rows], splits, [])
        i_ok = _inicio_confiavel(c_aj)
        cortado = rows[i_ok][0] if i_ok else None
        rows = rows[i_ok:]
        cobertura = {r[0] for r in conn.execute("SELECT fonte FROM cobertura_evento WHERE ticker = ? AND status = 'ok'", (tk,))}
        rows_todas = rows
        rows = [r for r in rows if r[0] >= desde]
        if len(rows) < 2:
            return {"ok": False, "erro": "Sem pregões suficientes depois dessa data."}
        cash_evs = [e for e in eventos if not e.get("futuro") and e["tipo"] in TIPOS_DINHEIRO and e["valor"] and e["data_ex"] > rows[0][0]]
        registro = min((e["data_ex"] for e in eventos if e["tipo"] in TIPOS_DINHEIRO), default=None)
        reinv = _simular(rows, splits, cash_evs, valor_inicial, aporte_mensal, True, ticker)
        gasto = _simular(rows, splits, cash_evs, valor_inicial, aporte_mensal, False, ticker)
        sim = reinv if reinvestir else gasto
        ini, fim = rows[0][0], rows[-1][0]

        # mesmos aportes no CDI e corrigidos pela inflação (dia a dia / mês a mês do Banco Central)
        cdi = _fluxo_corrigido(conn, "cdi", sim["fluxos"], fim)
        ipca = _fluxo_corrigido(conn, "ipca", sim["fluxos"], fim)
        avisos = []
        if not cobertura & {"fundamentus", "yahoo_div"}:
            avisos.append("Os proventos deste ativo ainda não foram coletados: a simulação fica sem renda.")
        elif registro and (_dt(registro) - _dt(ini)).days > 400:
            avisos.append(f"A fonte só registra proventos a partir de {_d(registro)[:4]}: antes disso a renda está subestimada.")
        for sg in linha:
            t = sg.get("sucede")
            if t and t["data"] > ini:
                troca = "1:1" if abs(t["fator"] - 1) < 1e-9 else f"1 {t['antigo']} = {t['fator']:g} {sg['ticker']}"
                avisos.append(f"Inclui o histórico de {t['antigo']}, que virou {sg['ticker']} em {_br(t['data'])} (troca {troca}).")
        if any(e.get("fonte") == "yahoo_div" for e in cash_evs):
            ys = [e for e in cash_evs if e.get("fonte") == "yahoo_div"]
            est = next((e.get("prazo_tipico_dias") for e in ys if e.get("pagamento_estimado")), None)
            avisos.append("Parte dos proventos vem do Yahoo (reserva): sem separar JCP de dividendo (entram como dividendo) e "
                          + (f"sem data de pagamento, estimada em {est} dias depois da data ex (o prazo de costume do papel)."
                             if est is not None else "sem data de pagamento, então entram no dia ex."))
        if (_dt(ini) - _dt(desde)).days > 10:
            primeiro = rows_todas[0][0] if rows_todas else ini
            if cortado and cortado > desde:
                avisos.append(f"O histórico de {tk} antes de {_br(cortado)} tem um salto de preço sem explicação "
                              "(dado antigo da B3): a simulação começa nesse dia.")
            elif primeiro > desde:
                avisos.append(f"{tk} só negocia (com esse código e os antigos ligados a ele) desde {_br(primeiro)}: a simulação começa nesse dia.")
            else:
                avisos.append(f"Sem pregão de {tk} entre {_br(desde)} e {_br(ini)}: a simulação começa no primeiro pregão depois da data.")
        if ini < 19940701:
            avisos.append("Começo antes do Plano Real: os valores em reais de hoje (IPCA) são a comparação que faz sentido.")
        return {
            "ok": True,
            "ticker": tk,
            "desde": ini,
            "ate": fim,
            "preco_inicial": rows[0][4],
            "preco_final": rows[-1][4],
            "reinvestindo": reinvestir,
            **{k: v for k, v in sim.items() if k != "fluxos"},
            "comparacao": {
                "gastando_os_proventos": {k: gasto[k] for k in ("quantidade_final", "renda_mensal", "patrimonio", "recebido_total")},
                "reinvestindo": {k: reinv[k] for k in ("quantidade_final", "renda_mensal", "patrimonio", "recebido_total")},
                "cdi_mesmo_dinheiro": round(cdi, 2) if cdi else None,
                "investido_em_reais_de_hoje": round(ipca, 2) if ipca else None,
            },
            "avisos": avisos,
        }
    finally:
        if fechar:
            conn.close()


def _simular(rows: list, splits: list, cash_evs: list, valor_inicial: float, aporte_mensal: float, reinvestir: bool,
             ticker: str = "") -> dict:
    px = {r[0]: r[4] for r in rows}
    datas = [r[0] for r in rows]
    split_dia = dict(splits)
    por_ex: dict[int, list] = {}
    for e in cash_evs:
        por_ex.setdefault(e["data_ex"], []).append(e)

    caixa = valor_inicial
    q_seu, q_prov = 0.0, 0.0        # ações compradas com o seu dinheiro / com proventos
    caixa_seu, caixa_prov = valor_inicial, 0.0
    a_pagar: list[tuple[int, float]] = []
    investido = valor_inicial
    recebido = 0.0
    fluxos = [(datas[0], valor_inicial)]
    anos: dict[int, dict] = {}
    marcos = []
    mes = datas[0] // 100
    devolveu = False
    pago = 0.0  # o que já caiu na conta (o marco conta dinheiro na mão, não direito a receber)
    regs_div: list[tuple] = []
    ir_div_pendente: dict[str, float] = {}   # 10% ainda não retidos dos dividendos de cada mês (se o mês passar de R$ 50 mil)

    def comprar(d: int):
        nonlocal caixa, q_seu, q_prov, caixa_seu, caixa_prov
        p = px[d]
        n = int(caixa // p) if p > 0 else 0
        if n <= 0:
            return
        # atribui as ações novas na proporção do caixa de cada origem
        frac_seu = caixa_seu / caixa if caixa > 0 else 1.0
        q_seu += n * frac_seu
        q_prov += n * (1 - frac_seu)
        gasto = n * p
        caixa -= gasto
        caixa_seu -= gasto * frac_seu
        caixa_prov -= gasto * (1 - frac_seu)

    comprar(datas[0])
    q_inicial = q_seu
    for d in datas:
        ano = d // 10000
        a = anos.setdefault(ano, {"ano": ano, "renda": 0.0, "aportes": 0.0, "compradas_seu": 0.0, "compradas_prov": 0.0})
        if d // 100 != mes:
            mes = d // 100
            if aporte_mensal > 0:
                caixa += aporte_mensal
                caixa_seu += aporte_mensal
                investido += aporte_mensal
                a["aportes"] += aporte_mensal
                fluxos.append((d, aporte_mensal))
        if d in split_dia:
            f = split_dia[d]
            total = (q_seu + q_prov) * f
            inteiro = float(int(total + 1e-9))
            sobra = total - inteiro  # fração de bonificação/grupamento: a B3 leiloa e paga em dinheiro
            fator_int = inteiro / (q_seu + q_prov) if (q_seu + q_prov) else 0
            q_seu, q_prov = q_seu * fator_int, q_prov * fator_int
            if sobra > 0:
                caixa += sobra * px[d]
                caixa_prov += sobra * px[d]
        if d in por_ex:
            qtd = q_seu + q_prov  # quem tinha na data com (último pregão antes da data ex)
            # os R$ 50 mil são por mês de pagamento: somam proventos de datas ex diferentes que caem no mesmo mês
            regs_div += [(ticker, e["tipo"], e.get("data_pagamento") or e["data_ex"], qtd * float(e["valor"]), nao_e_empresa(ticker),
                          e.get("data_com")) for e in por_ex[d]]
            acima = dividendos_acima_do_limite(regs_div)
            for e in por_ex[d]:
                bruto = qtd * float(e["valor"])
                pag_e = e.get("data_pagamento") or e["data_ex"]
                liquido = bruto * (1 - ir_provento(ticker, e["tipo"], pag_e, acima, credito=e.get("data_com")))
                if e["tipo"] == "dividendo" and ir_dividendo(ticker, pag_e, acima, e.get("data_com")):
                    # o mês acabou de passar dos R$ 50 mil: a retenção de 10% vale sobre o total do mês, e a parte dos
                    # dividendos anteriores do mesmo mês sai deste pagamento
                    chave = str(pag_e)[:6]
                    liquido -= ir_div_pendente.pop(chave, 0.0)
                elif (e["tipo"] == "dividendo" and not nao_e_empresa(ticker) and _iso_pag(pag_e) >= "2026-01-01"
                      and not (e.get("data_com") and aprovado_ate_2025(e["data_com"], ticker))):
                    chave = str(pag_e)[:6]
                    ir_div_pendente[chave] = ir_div_pendente.get(chave, 0.0) + bruto * IR_DIVIDENDO_ACIMA
                recebido += liquido
                if e["tipo"] in TIPOS_RENDA:
                    a["renda"] += liquido
                a_pagar.append((e["data_pagamento"] or d, liquido))
        if a_pagar:
            resto = []
            for pag, v in a_pagar:
                if pag <= d:
                    pago += v
                    if reinvestir:
                        caixa += v
                        caixa_prov += v
                else:
                    resto.append((pag, v))
            a_pagar = resto
        if reinvestir or aporte_mensal > 0 or d == datas[0]:
            antes_s, antes_p = q_seu, q_prov
            comprar(d)
            a["compradas_seu"] += q_seu - antes_s
            a["compradas_prov"] += q_prov - antes_p
        if not devolveu and pago >= investido > 0:
            devolveu = True
            marcos.append({"data": d, "tipo": "devolveu", "texto": "Os proventos já devolveram tudo o que você investiu"})
        a["q_seu"], a["q_prov"], a["preco"], a["investido"], a["recebido"] = q_seu, q_prov, px[d], investido, recebido

    # renda dos últimos 12 meses com a quantidade de hoje (é o que ela paga agora)
    ult = datas[-1]
    um_ano = int((_dt(ult) - timedelta(days=365)).strftime("%Y%m%d"))
    qtd = q_seu + q_prov
    fat_depois = lambda dex: _prod(f for dd, f in splits if dd > dex)
    evs_12m = [e for e in cash_evs if e["data_ex"] > um_ano and e["tipo"] in TIPOS_RENDA]
    acima = dividendos_acima_do_limite((ticker, e["tipo"], e.get("data_pagamento") or e["data_ex"],
                                        qtd * float(e["valor"]) / fat_depois(e["data_ex"]), nao_e_empresa(ticker), e.get("data_com")) for e in evs_12m)
    renda_12m = sum(qtd * float(e["valor"]) / fat_depois(e["data_ex"]) * (1 - ir_provento(ticker, e["tipo"], e.get("data_pagamento") or e["data_ex"], acima, credito=e.get("data_com")))
                    for e in evs_12m)
    nao_reinvestido = 0.0 if reinvestir else recebido
    lista = []
    virou = None
    for k in sorted(anos):
        v = anos[k]
        if aporte_mensal > 0 and virou is None and k < ult // 10000 and v["renda"] >= aporte_mensal * 12:
            virou = k
        # na base de ações de hoje: desdobramentos e grupamentos depois do ano não podem distorcer as barras
        base = fat_depois(k * 10000 + 1231)
        lista.append({
            "ano": k,
            "acoes_seu_dinheiro": round(v.get("q_seu", 0) * base, 2),
            "acoes_dos_proventos": round(v.get("q_prov", 0) * base, 2),
            "acoes_na_epoca": round(v.get("q_seu", 0) + v.get("q_prov", 0), 2),
            "renda": round(v["renda"], 2),
            "renda_mensal": round(v["renda"] / 12, 2),
            "aportes": round(v["aportes"], 2),
            "investido": round(v.get("investido", 0), 2),
            "recebido_acumulado": round(v.get("recebido", 0), 2),
            "patrimonio": round((v.get("q_seu", 0) + v.get("q_prov", 0)) * v.get("preco", 0), 2),
            "parcial": k == ult // 10000,
        })
    if virou:
        marcos.append({"data": virou * 10000 + 1231, "tipo": "virada",
                       "texto": "A renda do ano passou a ser maior que tudo que você aportou no ano"})
    marcos.sort(key=lambda m: m["data"])
    return {
        "quantidade_inicial": round(q_inicial, 2),
        "quantidade_final": round(qtd, 2),
        "acoes_seu_dinheiro": round(q_seu, 2),
        "acoes_dos_proventos": round(q_prov, 2),
        "investido": round(investido, 2),
        "patrimonio": round(qtd * px[ult] + caixa + nao_reinvestido, 2),
        "caixa": round(caixa, 2),
        "recebido_total": round(recebido, 2),
        "renda_12m": round(renda_12m, 2),
        "renda_mensal": round(renda_12m / 12, 2),
        "yield_on_cost": round(renda_12m / investido * 100, 2) if investido else None,
        "anos": lista,
        "marcos": marcos,
        "fluxos": fluxos,
    }


def _fluxo_corrigido(conn: sqlite3.Connection, serie_: str, fluxos: list, ate: int) -> float | None:
    """Quanto os mesmos aportes valeriam em `ate` corrigidos pela série (CDI ou IPCA)."""
    if not fluxos:
        return 0.0
    # uma leitura da série + produto acumulado; cada aporte vira fator(fim) / fator(início)
    total_ate = bi.fator(conn, serie_, fluxos[0][0], ate)
    if total_ate is None:
        return None
    if serie_ == "ipca":
        chave = lambda d: (d // 100) * 100 + 99  # noqa: E731  (o IPCA do mês de d não entra)
        lim = (ate // 100) * 100 + 1
    else:
        chave = lambda d: d  # noqa: E731
        lim = ate
    ini = chave(fluxos[0][0])
    rows = conn.execute("SELECT data, valor FROM indicador WHERE serie = ? AND data > ? AND data <= ? ORDER BY data",
                        (serie_, ini, lim)).fetchall()
    import bisect
    datas_s = [r[0] for r in rows]
    acum, f = [], 1.0
    for _, v in rows:
        f *= 1 + v / 100.0
        acum.append(f)
    fim = acum[-1] if acum else 1.0
    total = 0.0
    for d, v in fluxos:
        i = bisect.bisect_right(datas_s, chave(d))  # índices >= i entram na correção deste aporte
        antes = acum[i - 1] if i > 0 else 1.0
        total += v * (fim / antes)
    return total


def _prod(it) -> float:
    f = 1.0
    for x in it:
        f *= x
    return f


# ------------------------------------------------------------------ ranking da bolsa inteira
_RANK_CACHE: dict = {"chave": None, "dados": None, "em": 0.0}
_RANK_TRAVA = threading.Lock()


def _chave_ranking(conn: sqlite3.Connection) -> list:
    ev = conn.execute("SELECT COUNT(*), MAX(coletado_em) FROM evento").fetchone()
    ult = conn.execute("SELECT MAX(data) FROM calendario").fetchone()[0]
    return [_arquivo(conn), ev[0], ev[1], ult]


LIQ_PREGOES = 30        # negociou em pelo menos metade dos últimos 60 pregões...
LIQ_VOLUME = 20000.0    # ...com R$ 20 mil por dia em média
DY_SUSPEITO = 30.0      # DY de 12 meses acima disso: confira antes de acreditar


def _calcular_ranking(conn: sqlite3.Connection) -> list:
    tks = [r[0] for r in conn.execute(
        """SELECT c.ticker FROM cobertura_evento c JOIN ativo_b3 a ON a.ticker = c.ticker
           WHERE c.fonte IN ('fundamentus', 'yahoo_div') AND c.status = 'ok' AND c.eventos > 0
           GROUP BY c.ticker""")]
    meta = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT ticker, nome, codbdi FROM ativo_b3")}
    # liquidez dos últimos 60 pregões: fundo que quase não negocia tem preço (e DY) que não quer dizer nada
    ref = conn.execute("SELECT data FROM calendario ORDER BY data DESC LIMIT 1 OFFSET 59").fetchone()
    liq = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT ticker, COUNT(*), AVG(volume) FROM pregao WHERE data >= ? GROUP BY ticker", (ref[0] if ref else 0,))}
    dados = []
    for tk in tks:
        r = renda_por_ano(tk, conn=conn)
        if not r.get("ok") or not r["anos"]:
            continue
        nome, bdi = meta.get(tk, ("", ""))
        dados.append({
            "ticker": tk, "nome": nome, "tipo": "fii" if bdi in ("12", "13", "14") else "acao",
            "anos_seguidos": r["sequencia"], "desde": r["desde"], "registro_desde": r["registro_desde"],
            "dy_12m": r["dy_12m"], "dy_medio_5a": r["dy_medio_5a"], "cagr_5a": r["cagr_5a"],
            "cortes_10a": r["cortes_10a"], "anos_crescendo_10a": r["anos_crescendo_10a"], "preco": r["preco"],
            "valores_desde": r.get("valores_desde"),
            "pregoes_60d": liq.get(tk, (0, 0))[0], "volume_medio_60d": round(liq.get(tk, (0, 0))[1] or 0),
            "liquido": liq.get(tk, (0, 0))[0] >= LIQ_PREGOES and (liq.get(tk, (0, 0))[1] or 0) >= LIQ_VOLUME,
            "suspeito": bool(r["dy_12m"] and r["dy_12m"] > DY_SUSPEITO),
        })
    return dados


def atualizar_ranking(conn: sqlite3.Connection | None = None) -> list:
    """Recalcula o ranking e guarda o retrato pronto em `meta`, para a tela abrir na hora."""
    fechar = conn is None
    conn = conn or bh.conectar()
    try:
        chave = _chave_ranking(conn)
        dados = _calcular_ranking(conn)
        conn.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES ('ranking_renda', ?)",
                     (json.dumps({"chave": chave, "dados": dados}, ensure_ascii=False),))
        conn.commit()
        with _RANK_TRAVA:
            _RANK_CACHE.update(chave=chave, dados=dados, em=time.time())
        return dados
    finally:
        if fechar:
            conn.close()


def _recalcular_em_segundo_plano() -> None:
    if _RANK_CACHE.get("rodando"):
        return
    _RANK_CACHE["rodando"] = True

    def tarefa():
        try:
            atualizar_ranking()
        except Exception:
            pass
        finally:
            _RANK_CACHE["rodando"] = False
    threading.Thread(target=tarefa, name="ranking-renda", daemon=True).start()


def ranking_renda(min_anos: int = 1, tipo: str = "todos", limite: int = 200, incluir_iliquidos: bool = False,
                  esperar: bool = True) -> dict:
    """Ativos vivos com proventos coletados, ordenados por anos seguidos pagando, depois menos cortes e DY médio.

    Lê o retrato guardado (feito pela sincronização); se ficou velho, entrega o que tem e refaz por trás.
    Sem retrato nenhum (instalação nova, antes de a sincronização terminar) a conta leva perto de um minuto:
    com `esperar=False` ela roda atrás, uma vez só, e a resposta sai na hora com `preparando` para a tela avisar
    e perguntar de novo. Antes cada clique num filtro segurava a tela 40 s e disparava uma conta igual em paralelo."""
    conn = bh.conectar()
    try:
        chave = _chave_ranking(conn)
        with _RANK_TRAVA:
            dados, atual = _RANK_CACHE.get("dados"), _RANK_CACHE.get("chave") == chave
        if dados is None:
            linha = conn.execute("SELECT valor FROM meta WHERE chave = 'ranking_renda'").fetchone()
            if linha:
                salvo = json.loads(linha[0])
                dados, atual = salvo["dados"], salvo["chave"] == chave
                with _RANK_TRAVA:
                    _RANK_CACHE.update(chave=salvo["chave"], dados=dados, em=time.time())
    finally:
        conn.close()
    if dados is None and not esperar:
        _recalcular_em_segundo_plano()
        return {"ok": True, "total": 0, "itens": [], "pouco_negociados": 0, "atualizando": True, "preparando": True}
    if dados is None:
        dados = atualizar_ranking()
    elif not atual:
        _recalcular_em_segundo_plano()
    itens = [x for x in dados if x["anos_seguidos"] >= min_anos and (tipo == "todos" or x["tipo"] == tipo)]
    ocultos = sum(1 for x in itens if not x.get("liquido", True))
    if not incluir_iliquidos:
        itens = [x for x in itens if x.get("liquido", True)]
    itens.sort(key=lambda x: (-x["anos_seguidos"], x["cortes_10a"], -(x["dy_medio_5a"] or 0)))
    return {"ok": True, "total": len(itens), "itens": itens[:limite], "pouco_negociados": ocultos,
            "atualizando": not atual and dados is not None}


# ------------------------------------------------------------------ verificação (amarração preço × evento)
def mediana_mercado(conn: sqlite3.Connection, data: int) -> float | None:
    """Variação da ação mediana da bolsa (lote padrão) no pregão `data`, contra o pregão anterior."""
    if data in _MEDIANAS:
        return _MEDIANAS[data]
    ant = conn.execute("SELECT MAX(data) FROM calendario WHERE data < ?", (data,)).fetchone()[0]
    rs = []
    if ant:
        rs = sorted(r[0] for r in conn.execute(
            """SELECT p2.fechamento / p1.fechamento FROM pregao p1
               JOIN pregao p2 ON p2.ticker = p1.ticker AND p2.data = ?
               JOIN ativo_b3 a ON a.ticker = p1.ticker AND a.codbdi = '02'
               WHERE p1.data = ? AND p1.fechamento > 0""", (data, ant)))
    med = rs[len(rs) // 2] - 1 if len(rs) >= 20 else None
    _MEDIANAS[data] = med
    return med


def verificar(conn: sqlite3.Connection, ticker: str) -> list[dict]:
    """Confere cada desdobramento contra o salto do preço e aponta saltos sem evento. Grava em `anomalia`.

    Salto com proporção exata (2:1, 3:1, 1:100...) e volume de ações acompanhando, sem nenhuma fonte ter
    registrado, vira evento com fonte 'inferido'. Os outros saltos ficam só como aviso.
    """
    from bolsa_eventos import gravar_eventos
    tk = _tk(ticker)
    with conn:
        conn.execute("DELETE FROM evento WHERE ticker = ? AND fonte = 'inferido'", (tk,))
    s = serie(tk, conn=conn, inteira=True)
    if not s.get("ok"):
        return []
    datas, nom, c, vol = s["datas"], s["nominal"], s["ajustado_desdobramento"], s["volume"]
    bonus_b3 = bonus_marcados(conn, linha_do_ativo(conn, tk))
    splits = {e["data_ex"]: float(e["fator"]) for e in s["eventos"] if not e.get("futuro") and e["tipo"] in ("desdobramento", "grupamento", "bonificacao") and e["fator"]}
    rotulo = {e["data_ex"]: (e.get("proporcao") or f"{e['fator']:g}:1") for e in s["eventos"]
              if e["data_ex"] in splits and e["tipo"] in ("desdobramento", "grupamento", "bonificacao") and e["fator"]}
    achados, inferidos = [], []
    idx = {d: i for i, d in enumerate(datas)}
    for dex, f in splits.items():
        i = idx.get(dex) or next((k for k, d in enumerate(datas) if d >= dex), None)
        if not i:
            continue
        salto = nom[i - 1] / nom[i] if nom[i] else 0
        if salto and not (f / 1.35 <= salto <= f * 1.35):
            achados.append({"data": datas[i], "variacao": round(salto, 4),
                            "motivo": f"{rotulo.get(dex, f'{f:g}:1')} registrado em {_d(dex)}, mas o preço mudou {salto:.4g}x nesse dia"})

    def qtd_media(a: int, b: int) -> float:
        xs = [vol[k] / nom[k] for k in range(max(a, 0), min(b, len(datas))) if nom[k] > 0 and vol[k] > 0]
        return sum(xs) / len(xs) if xs else 0.0

    for i in range(1, len(datas)):
        if not c[i - 1]:
            continue
        r = c[i] / c[i - 1]
        if 1 - LIMITE_SALTO <= r <= 1 + 2 * LIMITE_SALTO:
            continue
        if any(abs(idx.get(d, -999) - i) <= 3 for d in splits):
            continue
        inv = 1 / r if r else 0
        alvo = inv if r < 1 else r
        limpa = min(PROPORCOES_LIMPAS, key=lambda p: abs(alvo - p) / p)
        erro = abs(alvo - limpa) / limpa
        sentido = "desdobramento" if r < 1 else "grupamento"
        fator = float(limpa) if r < 1 else 1.0 / limpa
        q_antes, q_depois = qtd_media(i - 10, i), qtd_media(i, i + 10)
        volume_confirma = q_antes > 0 and q_depois > 0 and fator / 3 <= q_depois / q_antes <= fator * 3
        med = mediana_mercado(conn, datas[i])
        mercado_mexeu = med is not None and abs(med) > MERCADO_CALMO
        b3_marcou = r < 1 and any(d in bonus_b3 for d in datas[max(i - 1, 0):i + 2])
        if b3_marcou and 1.5 <= alvo <= 100000 and q_antes > 0 and q_depois > 0 and q_depois / q_antes >= 1.5:
            # a B3 marcou ex-bonificação nesse dia e a quantidade de ações negociadas subiu junto: é bonificação.
            # A proporção oficial se perdeu; sai do preço (arredondada só quando cai perto de um número redondo).
            prop = float(limpa) if erro <= TOLERANCIA_INFERIDO else (float(round(alvo)) if alvo >= 3 else round(alvo, 2))
            exata = False  # mesmo caindo num número redondo, a proporção veio do preço: nunca mostrar como oficial
            inferidos.append({"tipo": "bonificacao", "data_ex": datas[i], "fator": prop,
                              "proporcao": f"{'' if exata else '~'}{prop:g}:1"})
            achados.append({"data": datas[i], "variacao": round(r, 4),
                            "motivo": f"Bonificação de {'' if exata else '~'}{prop:g}:1 deduzida: a B3 marcou ex-bonificação em "
                                      f"{_br(datas[i])} e a proporção saiu do preço (nenhuma fonte registrou o número)"})
        elif mercado_mexeu:
            achados.append({"data": datas[i], "variacao": round(r, 4),
                            "motivo": f"Variação de {(r - 1) * 100:+.0f}% num dia em que a bolsa inteira andou {med * 100:+.0f}% (ação mediana)"})
        elif erro <= TOLERANCIA_INFERIDO and volume_confirma:
            inferidos.append({"tipo": sentido, "data_ex": datas[i], "fator": fator, "proporcao": f"{limpa}:1" if r < 1 else f"1:{limpa}"})
            achados.append({"data": datas[i], "variacao": round(r, 4),
                            "motivo": f"{sentido.capitalize()} de {limpa}:1 deduzido pelo preço e pelo volume (nenhuma fonte registrou)"})
        elif erro <= 0.05:
            achados.append({"data": datas[i], "variacao": round(r, 4), "motivo": f"Possível {sentido} de {limpa}:1 sem registro (preço mudou {r:.3f}x)"})
        else:
            achados.append({"data": datas[i], "variacao": round(r, 4), "motivo": f"Variação de {(r - 1) * 100:+.0f}% em um pregão, sem evento registrado"})
    achados += s.get("descartados") or []
    if inferidos:
        gravar_eventos(conn, tk, inferidos, "inferido")
    with conn:
        conn.execute("DELETE FROM anomalia WHERE ticker = ?", (tk,))
        conn.executemany("INSERT OR REPLACE INTO anomalia (ticker, data, variacao, motivo) VALUES (?,?,?,?)",
                         [(tk, a["data"], a["variacao"], a["motivo"]) for a in achados])
    return achados
