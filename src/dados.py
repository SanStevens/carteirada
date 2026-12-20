"""Motor Central de Dados Financeiros — Carteirada V2.0.

Responsabilidades:
- Envelope padronizado de qualidade de dados (valor, unidade, fonte, datas, metodologia, status).
- HTTP com retry + backoff exponencial, rate limit leve e resiliência offline (falha de uma
  fonte nunca derruba o sistema).
- Armazenamento incremental de séries históricas OHLCV + eventos corporativos (dividendos,
  desdobramentos) em SQLite sem dupla contabilização.
- Coleta de séries macroeconômicas históricas (BCB SGS, FRED público, AwesomeAPI, Yahoo).
- Reconstrução de histórico patrimonial separando explicitamente:
  1) Histórico efetivamente registrado (`snapshots_patrimonio`),
  2) Reconstrução por movimentações (`movimentacoes`),
  3) Simulação retrospectiva usando preços reais individuais de cada ativo + câmbio USD/BRL
     + curva real de renda fixa (eliminando o uso silencioso do Ibovespa),
  4) Benchmarks comparativos (Ibovespa, CDI, Dólar).
"""
import csv
import io
import json
import threading
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone, timedelta

import rede  # noqa: F401  (conexão que não empaca em endereço morto)
from db import conectar, agora_iso, hoje_iso
from renda_fixa import avaliar_renda_fixa
from regras_ir import TICKER_B3

BRT = timezone(timedelta(hours=-3))
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}

STATUS_VALIDOS = {"OBSERVADO", "CALCULADO", "ESTIMADO", "APROXIMADO", "DESATUALIZADO", "INDISPONIVEL"}


def dado_envelope(
    valor,
    unidade: str = "",
    fonte: str = "",
    data_referencia: str = "",
    data_publicacao: str = "",
    data_coleta: str = "",
    metodologia: str = "",
    status: str = "OBSERVADO",
) -> dict:
    """Cria envelope padronizado de qualidade diferenciando zero de ausência (None)."""
    if valor is None:
        st = "INDISPONIVEL"
    else:
        st = status if status in STATUS_VALIDOS else "APROXIMADO"
    return {
        "valor": valor,
        "unidade": unidade,
        "fonte": fonte,
        "data_referencia": data_referencia,
        "data_publicacao": data_publicacao,
        "data_coleta": data_coleta or agora_iso(),
        "metodologia": metodologia,
        "status": st,
    }


def http_get_bytes(
    url: str,
    timeout: int = 10,
    data: bytes | None = None,
    extra_headers: dict | None = None,
    tentativas: int = 2,
) -> bytes:
    """Requisição HTTP com novas tentativas e espera progressiva."""
    h = {**HEADERS, **(extra_headers or {})}
    last_err = None
    for i in range(max(1, tentativas)):
        try:
            req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as e:
            last_err = e
            if i < tentativas - 1:
                time.sleep(0.5 * (2 ** i))
    raise last_err  # type: ignore


def http_get_json(url: str, timeout: int = 10, data: bytes | None = None, extra_headers: dict | None = None, tentativas: int = 2):
    raw = http_get_bytes(url, timeout=timeout, data=data, extra_headers=extra_headers, tentativas=tentativas)
    return json.loads(raw.decode("utf-8"))


def _simbolo_yahoo(ticker: str, classe: str = "acao_br") -> str:
    tk = (ticker or "").strip().upper()
    if tk in ("IBOV", "^BVSP"):
        return "^BVSP"
    if tk in ("SP500", "SPX", "^GSPC"):
        return "^GSPC"
    if tk in ("USD", "USDBRL", "USD/BRL", "USDBRL=X"):
        return "USDBRL=X"
    if tk in ("BRENT", "BZ=F"):
        return "BZ=F"
    if tk in ("OURO", "GOLD", "GC=F"):
        return "GC=F"
    if tk in ("VIX", "^VIX"):
        return "^VIX"
    if tk in ("US10Y", "^TNX"):
        return "^TNX"
    if classe == "cripto" or tk in ("BTC", "ETH", "SOL", "BNB", "XRP"):
        base = tk.replace("-USD", "").replace("-BRL", "")
        return f"{base}-USD"
    if classe in ("acao_br", "fii") or re.fullmatch(TICKER_B3, tk):
        return f"{tk}.SA"
    return tk


def coletar_historico_binance(ticker: str, dias: int = 365, db_path: str | None = None) -> int:
    """Coleta histórico diário de criptoativo direto da Binance e salva em precos_historicos."""
    tk = ticker.strip().upper().replace("-USD", "").replace("-BRL", "")
    lim = min(1000, max(30, dias))
    now = agora_iso()
    for par, moeda in ((f"{tk}USDT", "USD"), (f"{tk}BRL", "BRL")):
        try:
            url = f"https://api.binance.com/api/v3/klines?symbol={urllib.parse.quote(par)}&interval=1d&limit={lim}"
            arr = http_get_json(url, timeout=8, tentativas=2)
            rows = []
            for k in arr:
                dt = datetime.fromtimestamp(k[0] / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
                o, h, l, c, v = float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])
                rows.append((tk, dt, o, h, l, c, c, v, moeda, None, f"Binance ({par})", "OBSERVADO", now))
            if rows:
                with conectar(db_path) as conn:
                    conn.executemany(
                        """
                        INSERT INTO precos_historicos (
                            ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado,
                            volume, moeda, taxa_cambial, fonte, status, atualizado_em
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(ticker, data) DO UPDATE SET
                            abertura = excluded.abertura, maxima = excluded.maxima,
                            minima = excluded.minima, fechamento = excluded.fechamento,
                            fechamento_ajustado = excluded.fechamento_ajustado,
                            volume = excluded.volume, moeda = excluded.moeda,
                            fonte = excluded.fonte, status = excluded.status,
                            atualizado_em = excluded.atualizado_em
                        """,
                        rows,
                    )
                return len(rows)
        except Exception:
            continue
    return 0


def coletar_historico_yahoo(
    ticker: str,
    classe: str = "acao_br",
    range_str: str = "2y",
    db_path: str | None = None,
) -> dict:
    """Coleta histórico diário OHLCV + fechamento ajustado + dividendos + desdobramentos."""
    tk = ticker.strip().upper()
    sym = _simbolo_yahoo(tk, classe)
    now = agora_iso()

    for host in ("query2.finance.yahoo.com", "query1.finance.yahoo.com"):
        url = (
            f"https://{host}/v8/finance/chart/{urllib.parse.quote(sym)}"
            f"?range={range_str}&interval=1d&events=div%2Csplit"
        )
        try:
            data = http_get_json(url, timeout=10, tentativas=2)
            res = data["chart"]["result"][0]
            meta = res.get("meta") or {}
            moeda = meta.get("currency") or ("BRL" if sym.endswith(".SA") or sym == "^BVSP" else "USD")
            ts_list = res.get("timestamp") or []
            q = (res.get("indicators", {}).get("quote") or [{}])[0]
            adj = (res.get("indicators", {}).get("adjclose") or [{}])[0].get("adjclose") or []
            opens = q.get("open") or []
            highs = q.get("high") or []
            lows = q.get("low") or []
            closes = q.get("close") or []
            vols = q.get("volume") or []

            rows = []
            for idx, t in enumerate(ts_list):
                c = closes[idx] if idx < len(closes) else None
                if c is None or c <= 0:
                    continue
                dt = datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")
                o = opens[idx] if idx < len(opens) else c
                h = highs[idx] if idx < len(highs) else c
                l = lows[idx] if idx < len(lows) else c
                v = vols[idx] if idx < len(vols) else 0
                ac = adj[idx] if (idx < len(adj) and adj[idx] is not None) else c
                rows.append((
                    tk, dt,
                    float(o) if o is not None else float(c),
                    float(h) if h is not None else float(c),
                    float(l) if l is not None else float(c),
                    float(c),
                    float(ac),
                    float(v or 0),
                    moeda,
                    None,
                    f"Yahoo Finance ({sym})",
                    "OBSERVADO",
                    now,
                ))

            # Eventos corporativos (dividendos e desdobramentos)
            eventos = res.get("events") or {}
            ev_rows = []
            for d_ev in (eventos.get("dividends") or {}).values():
                dt_ev = datetime.fromtimestamp(d_ev["date"], tz=timezone.utc).strftime("%Y-%m-%d")
                ev_rows.append((tk, dt_ev, "dividendo", float(d_ev["amount"]), None, moeda, f"Yahoo ({sym})", now))
            for s_ev in (eventos.get("splits") or {}).values():
                dt_ev = datetime.fromtimestamp(s_ev["date"], tz=timezone.utc).strftime("%Y-%m-%d")
                num = float(s_ev.get("numerator") or 1)
                den = float(s_ev.get("denominator") or 1)
                fator = (num / den) if den else 1.0
                tipo = "desdobramento" if fator >= 1.0 else "grupamento"
                ev_rows.append((tk, dt_ev, tipo, None, fator, moeda, f"Yahoo ({sym})", now))

            if rows:
                with conectar(db_path) as conn:
                    conn.executemany(
                        """
                        INSERT INTO precos_historicos (
                            ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado,
                            volume, moeda, taxa_cambial, fonte, status, atualizado_em
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(ticker, data) DO UPDATE SET
                            abertura = excluded.abertura, maxima = excluded.maxima,
                            minima = excluded.minima, fechamento = excluded.fechamento,
                            fechamento_ajustado = excluded.fechamento_ajustado,
                            volume = excluded.volume, moeda = excluded.moeda,
                            fonte = excluded.fonte, status = excluded.status,
                            atualizado_em = excluded.atualizado_em
                        """,
                        rows,
                    )
                    if ev_rows:
                        conn.executemany(
                            """
                            INSERT OR IGNORE INTO eventos_corporativos (
                                ticker, data, tipo, valor, fator, moeda, fonte, atualizado_em
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            ev_rows,
                        )
                return {"ok": True, "ticker": tk, "pontos": len(rows), "eventos": len(ev_rows), "fonte": f"Yahoo ({sym})"}
        except Exception:
            continue
    return {"ok": False, "ticker": tk, "pontos": 0, "eventos": 0}


def coletar_serie_bcb_sgs_paginada(
    chave: str,
    codigo_sgs: int,
    unidade: str,
    ano_inicio: int = 2015,
    passo_anos: int = 5,
    db_path: str | None = None,
) -> int:
    """Coleta retroativa incremental do Banco Central (SGS) com paginação em janelas e checkpoint.

    Nunca apaga séries anteriores quando uma janela falha.
    """
    hoje = date.today()
    # Checkpoint: retoma a partir do ultimo ano salvo se ja existir historico
    with conectar(db_path) as conn:
        row = conn.execute("SELECT MAX(data) AS max_d FROM macro_historico WHERE chave = ?", (chave,)).fetchone()
    if row and row["max_d"]:
        y_start = max(ano_inicio, int(row["max_d"][:4]))
    else:
        y_start = ano_inicio

    total_salvos = 0
    now = agora_iso()
    y = y_start
    while y <= hoje.year:
        y_end = min(hoje.year, y + passo_anos - 1)
        d_ini = f"01/01/{y}"
        d_fim = hoje.strftime("%d/%m/%Y") if y_end == hoje.year else f"31/12/{y_end}"
        url = (
            f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo_sgs}/dados"
            f"?formato=json&dataInicial={d_ini}&dataFinal={d_fim}"
        )
        try:
            arr = http_get_json(url, timeout=15, tentativas=2)
            rows = []
            for it in arr:
                d_raw = it.get("data") or ""
                v_raw = it.get("valor")
                if not d_raw or v_raw is None:
                    continue
                try:
                    dt = datetime.strptime(d_raw, "%d/%m/%Y").strftime("%Y-%m-%d")
                    val = float(str(v_raw).replace(",", "."))
                except ValueError:
                    continue
                rows.append((chave, dt, val, unidade, f"Banco Central SGS {codigo_sgs}", "OBSERVADO", now))
            if rows:
                with conectar(db_path) as conn:
                    conn.executemany(
                        """
                        INSERT INTO macro_historico (chave, data, valor, unidade, fonte, status, atualizado_em)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(chave, data) DO UPDATE SET
                            valor = excluded.valor, fonte = excluded.fonte,
                            status = excluded.status, atualizado_em = excluded.atualizado_em
                        """,
                        rows,
                    )
                total_salvos += len(rows)
        except Exception:
            # Falha em uma janela nao apaga dados anteriores nem interrompe as demais
            pass
        y = y_end + 1
    return total_salvos


def coletar_serie_bcb_sgs(chave: str, codigo_sgs: int, unidade: str, ultimos: int = 365, db_path: str | None = None) -> int:
    """Wrapper retrocompativel que usa coleta paginada BCB SGS."""
    return coletar_serie_bcb_sgs_paginada(chave, codigo_sgs, unidade, ano_inicio=2015, db_path=db_path)


def espelhar_preco_em_macro_historico(ticker: str, chave_macro: str, unidade: str, db_path: str | None = None) -> int:
    """Espelha série diária já coletada em `precos_historicos` para `macro_historico`."""
    now = agora_iso()
    with conectar(db_path) as conn:
        rows = conn.execute(
            "SELECT data, fechamento, fonte, status FROM precos_historicos WHERE UPPER(ticker) = ? ORDER BY data ASC",
            (ticker.upper(),),
        ).fetchall()
        if not rows:
            return 0
        payload = [(chave_macro, r["data"], float(r["fechamento"]), unidade, r["fonte"], r["status"], now) for r in rows]
        conn.executemany(
            """
            INSERT INTO macro_historico (chave, data, valor, unidade, fonte, status, atualizado_em)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(chave, data) DO UPDATE SET
                valor = excluded.valor, fonte = excluded.fonte,
                status = excluded.status, atualizado_em = excluded.atualizado_em
            """,
            payload,
        )
    return len(payload)


def atualizar_macro_historico_completo(ano_inicio: int = 2015, range_yahoo: str = "10y", db_path: str | None = None) -> dict:
    """Coleta histórico macroeconômico efetivo (BCB SGS + Yahoo Finance) com checkpoints."""
    resumo_series = {}

    # 1) BCB SGS oficial (Selic meta, Selic diaria, CDI diario, IPCA mensal, IPCA 12m, PTAX USD/BRL)
    series_bcb = [
        ("selic", 432, "% a.a."),
        ("selic_diaria", 11, "% a.d."),
        ("cdi_diario", 12, "% a.d."),
        ("ipca_mensal", 433, "% a.m."),
        ("ipca_12m", 13522, "% 12m"),
        ("usd_brl", 1, "R$"),
    ]
    for ch, sgs, un in series_bcb:
        n = coletar_serie_bcb_sgs_paginada(ch, sgs, un, ano_inicio=ano_inicio, db_path=db_path)
        resumo_series[ch] = n

    # 2) Series globais e de mercado via Yahoo (10 anos) espelhadas em precos_historicos + macro_historico
    series_mkt = [
        ("IBOV", "ibov", "pts"),
        ("SP500", "sp500", "pts"),
        ("USDBRL", "usd_brl_mkt", "R$"),
        ("BRENT", "brent", "US$"),
        ("VIX", "vix", "pts"),
        ("US10Y", "us10y", "%"),
        ("OURO", "ouro", "US$"),
    ]
    for tk, ch, un in series_mkt:
        coletar_historico_yahoo(tk, classe="exterior" if tk != "IBOV" else "acao_br", range_str=range_yahoo, db_path=db_path)
        resumo_series[ch] = espelhar_preco_em_macro_historico(tk, ch, un, db_path=db_path)

    return {"macro_historico_series": resumo_series, "em": agora_iso()}


def coletar_serie_fred_csv(chave: str, series_id: str, unidade: str, limite_dias: int = 500, db_path: str | None = None) -> int:
    """Coleta série pública do FRED (CSV sem chave de API) e salva em macro_historico."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={urllib.parse.quote(series_id)}"
    now = agora_iso()
    try:
        raw = http_get_bytes(url, timeout=10, tentativas=1).decode("utf-8", errors="ignore")
        reader = csv.reader(io.StringIO(raw))
        next(reader, None)
        rows = []
        for linha in reader:
            if len(linha) < 2 or not linha[1] or linha[1] == ".":
                continue
            rows.append((chave, linha[0], float(linha[1]), unidade, f"FRED ({series_id})", "OBSERVADO", now))
        rows = rows[-limite_dias:]
        if rows:
            with conectar(db_path) as conn:
                conn.executemany(
                    """
                    INSERT INTO macro_historico (chave, data, valor, unidade, fonte, status, atualizado_em)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chave, data) DO UPDATE SET
                        valor = excluded.valor, fonte = excluded.fonte,
                        status = excluded.status, atualizado_em = excluded.atualizado_em
                    """,
                    rows,
                )
        return len(rows)
    except Exception:
        return 0


def coletar_historico_ativo_politica(
    ticker: str,
    classe: str = "acao_br",
    db_path: str | None = None,
) -> dict:
    """Política centralizada de histórico (retroativa 10y -> incremental 1mo -> reparo de lacunas).

    Compartilhada por primeira inicialização, agendador, atualização manual e cadastro de ativos.
    Evita baixar 10 anos repetidamente usando checkpoints em `precos_historicos`.
    """
    tk = ticker.strip().upper()
    hoje = date.today()

    with conectar(db_path) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n, MIN(data) AS dmin, MAX(data) AS dmax FROM precos_historicos WHERE UPPER(ticker) = ?",
            (tk,),
        ).fetchone()
    n_exist = int(row["n"] or 0) if row else 0
    dmax = row["dmax"] if row else None

    dias_atraso = 9999
    if dmax:
        try:
            dias_atraso = (hoje - datetime.strptime(dmax[:10], "%Y-%m-%d").date()).days
        except ValueError:
            dias_atraso = 9999

    # Cache: se ja tem historico profundo e foi atualizado hoje (ou ontem em fim de semana), pula requisicao
    if n_exist >= 400 and dias_atraso <= 1:
        return {"ok": True, "ticker": tk, "modo": "cache", "pontos": 0, "total_local": n_exist}

    # Decide janela: retroativa (10y) se vazio/curto, reparo de lacuna (1y/2y), ou incremental (1mo)
    if n_exist < 400:
        modo = "retroativo_10y"
        rng_yahoo = "10y"
        dias_bin = 1000
    elif dias_atraso > 35:
        modo = "lacuna_2y"
        rng_yahoo = "2y"
        dias_bin = 365
    else:
        modo = "incremental_1mo"
        rng_yahoo = "1mo"
        dias_bin = 45

    time.sleep(0.12)  # limitacao leve de requisicoes
    if classe == "cripto":
        pts = coletar_historico_binance(tk, dias=dias_bin, db_path=db_path)
        if pts == 0:
            r = coletar_historico_yahoo(tk, classe="cripto", range_str=rng_yahoo, db_path=db_path)
            pts = r["pontos"]
        return {"ok": pts > 0 or n_exist > 0, "ticker": tk, "modo": modo, "pontos": pts, "total_local": n_exist + pts}

    r = coletar_historico_yahoo(tk, classe=classe, range_str=rng_yahoo, db_path=db_path)
    try:   # o Yahoo atrasou o último dia? o arquivo oficial da B3 que já está no computador completa
        oficiais = completar_com_pregao_oficial(tk, classe, db_path=db_path)
    except Exception:
        oficiais = 0
    return {"ok": r["ok"] or n_exist > 0, "ticker": tk, "modo": modo, "pontos": r["pontos"] + oficiais,
            "da_b3": oficiais, "total_local": n_exist + r["pontos"] + oficiais}


TIPOS_QUE_MUDAM_O_PRECO = ("desdobramento", "grupamento", "bonificacao")
TOLERANCIA_EMENDA = 0.02   # o fechamento da B3 e o do Yahoo no último dia em comum têm de bater (2%)


def completar_com_pregao_oficial(ticker: str, classe: str = "acao_br", db_path: str | None = None,
                                 bolsa_path: str | None = None) -> int:
    """Completa os ÚLTIMOS dias do histórico com o arquivo oficial de pregões da B3 que já está no computador.

    O Yahoo às vezes atrasa um dia para um ativo (IVVB11 parou em 17/12/2026 enquanto o resto tinha o dia 18):
    o gráfico do patrimônio repetia o preço velho naquele dia. Aqui só entra o que vem DEPOIS do último dia que
    o histórico tem, nunca substitui linha do Yahoo, e só quando é seguro emendar:
      - o fechamento oficial e o do Yahoo batem no último dia em comum (mesmo papel, mesma base de preço);
      - não há desdobramento, grupamento nem bonificação depois desse dia (o preço oficial é nominal).
    Quando o Yahoo entrega o dia, a linha dele substitui esta. Devolve quantos dias entraram."""
    from coletor import _eh_ativo_b3
    import bolsa_historica as bh

    tk = ticker.strip().upper()
    caminho = bolsa_path or bh.caminho_banco()
    if not _eh_ativo_b3(tk, classe) or not os.path.exists(caminho):
        return 0
    with conectar(db_path) as conn:
        ult = conn.execute(
            "SELECT data, fechamento, moeda FROM precos_historicos WHERE UPPER(ticker) = ? ORDER BY data DESC LIMIT 1", (tk,)
        ).fetchone()
    if not ult or (ult["moeda"] or "BRL") != "BRL":
        return 0
    dia = int(ult["data"][:10].replace("-", ""))
    b = bh.conectar(caminho)
    try:
        oficial = b.execute("SELECT fechamento FROM pregao WHERE ticker = ? AND data = ?", (tk, dia)).fetchone()
        if not oficial or not oficial[0] or not ult["fechamento"]:
            return 0
        if abs(float(oficial[0]) / float(ult["fechamento"]) - 1) > TOLERANCIA_EMENDA:
            return 0
        marcas = ",".join("?" * len(TIPOS_QUE_MUDAM_O_PRECO))
        if b.execute(f"SELECT 1 FROM evento WHERE ticker = ? AND data_ex > ? AND tipo IN ({marcas}) LIMIT 1",
                     (tk, dia, *TIPOS_QUE_MUDAM_O_PRECO)).fetchone():
            return 0
        novos = b.execute(
            "SELECT data, abertura, maxima, minima, fechamento, quantidade FROM pregao "
            "WHERE ticker = ? AND data > ? AND fechamento > 0 ORDER BY data", (tk, dia)).fetchall()
    finally:
        b.close()
    if not novos:
        return 0
    agora = agora_iso()
    linhas = []
    for r in novos:
        d = str(r["data"])
        f = float(r["fechamento"])
        linhas.append((tk, f"{d[:4]}-{d[4:6]}-{d[6:]}", float(r["abertura"] or f), float(r["maxima"] or f),
                       float(r["minima"] or f), f, f, float(r["quantidade"] or 0), "BRL", None,
                       "B3 (arquivo oficial de pregões)", "OBSERVADO", agora))
    with conectar(db_path) as conn:
        antes = conn.total_changes
        conn.executemany(
            """INSERT OR IGNORE INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento,
               fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", linhas)
        return conn.total_changes - antes


def completar_carteira_com_pregao_oficial(db_path: str | None = None) -> int:
    """O mesmo para todos os ativos da carteira (chamado quando a sincronização da bolsa termina)."""
    with conectar(db_path) as conn:
        ativos = conn.execute("SELECT DISTINCT ticker, classe FROM ativos WHERE classe != 'renda_fixa'").fetchall()
    total = 0
    for a in ativos:
        try:
            total += completar_com_pregao_oficial(a["ticker"], a["classe"], db_path=db_path)
        except Exception:
            pass
    return total


def atualizar_historicos_carteira_e_fatores(range_str: str = "10y", db_path: str | None = None) -> dict:
    """Atualiza séries históricas individuais de todos os ativos da carteira + fatores macro via política centralizada."""
    with conectar(db_path) as conn:
        ativos = conn.execute(
            "SELECT DISTINCT ticker, classe FROM ativos WHERE classe != 'renda_fixa'"
        ).fetchall()

    salvos_ativos = 0
    detalhes_ativos = {}
    for a in ativos:
        tk = a["ticker"].upper()
        cls = a["classe"]
        res = coletar_historico_ativo_politica(tk, classe=cls, db_path=db_path)
        detalhes_ativos[tk] = res["modo"]
        if res["ok"]:
            salvos_ativos += 1

    # Fatores economicos para sensibilidade multifatorial e benchmarks (usa mesma politica incremental!)
    fatores_yahoo = [
        ("IBOV", "acao_br"),
        ("SP500", "exterior"),
        ("USDBRL", "exterior"),
        ("BRENT", "exterior"),
        ("OURO", "exterior"),
        ("VIX", "exterior"),
        ("US10Y", "exterior"),
    ]
    salvos_fatores = 0
    for ftk, fcls in fatores_yahoo:
        res = coletar_historico_ativo_politica(ftk, classe=fcls, db_path=db_path)
        if res["ok"]:
            salvos_fatores += 1

    # Macro historico completo (BCB SGS paginado com checkpoint + espelhamento dos fatores Yahoo)
    mh = atualizar_macro_historico_completo(ano_inicio=2015, range_yahoo=range_str, db_path=db_path)

    return {
        "historicos_ativos": salvos_ativos,
        "historicos_fatores": salvos_fatores,
        "politica_ativos": detalhes_ativos,
        "macro_historico_series": mh["macro_historico_series"],
        "em": agora_iso(),
    }


def carregar_serie_precos(
    ticker: str,
    dias: int = 365,
    usar_ajustado: bool = True,
    db_path: str | None = None,
) -> list[dict]:
    """Lê série diária do SQLite ordenada por data crescente.

    A mesma tela pede o mesmo papel várias vezes (histórico de 4 períodos + Markowitz): a janela maior é lida
    uma vez e as menores saem dela. Qualquer gravação no banco invalida (assinatura do arquivo e do WAL)."""
    tk = ticker.strip().upper()
    alvo = db_path or os.environ.get("CARTEIRADA_DB_PATH") or ""
    assinatura = _assinatura_banco(alvo)
    chave = (alvo, tk, usar_ajustado)
    if assinatura is not None:
        c = _SERIES_MEMO.get(chave)
        if c and c[0] == assinatura and c[1] >= dias:
            return [dict(p) for p in c[2][-dias:]] if dias > 0 else []
    janela = max(dias, SERIE_JANELA_MIN)
    out = _ler_serie_precos(tk, janela, usar_ajustado, db_path)
    if assinatura is not None:
        with _SERIES_TRAVA:
            while len(_SERIES_MEMO) >= SERIES_MEMO_MAX:
                _SERIES_MEMO.pop(next(iter(_SERIES_MEMO)))
            # janela pedida maior que o que existe no banco: guarda como "tudo" para não reler
            _SERIES_MEMO[chave] = (assinatura, janela if len(out) < janela else janela, out)
    return [dict(p) for p in out[-dias:]] if dias > 0 else []


_SERIES_MEMO: dict = {}
_SERIES_TRAVA = threading.Lock()
SERIES_MEMO_MAX = 4000
SERIE_JANELA_MIN = 400


def _assinatura_banco(caminho: str):
    try:
        from db import get_db_path
        arq = caminho or get_db_path()
        a = os.stat(arq)
        try:
            w = os.stat(arq + "-wal")
            return (arq, a.st_mtime_ns, a.st_size, w.st_mtime_ns, w.st_size)
        except OSError:
            return (arq, a.st_mtime_ns, a.st_size)
    except Exception:
        return None


def _ler_serie_precos(tk: str, dias: int, usar_ajustado: bool, db_path: str | None) -> list[dict]:
    with conectar(db_path) as conn:
        rows = conn.execute(
            """
            SELECT data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, fonte, status
            FROM precos_historicos
            WHERE UPPER(ticker) = ?
            ORDER BY data DESC
            LIMIT ?
            """,
            (tk, dias),
        ).fetchall()
    out = []
    for r in reversed(rows):
        d = dict(r)
        d["preco"] = d["fechamento_ajustado"] if (usar_ajustado and d["fechamento_ajustado"]) else d["fechamento"]
        out.append(d)
    return out


def registrar_snapshot_patrimonio(total_atual: float, total_investido: float, detalhe: dict, db_path: str | None = None) -> None:
    """Registra snapshot diário real do patrimônio para construir histórico observado genuíno."""
    if total_atual <= 0 and total_investido <= 0:
        return
    with conectar(db_path) as conn:
        conn.execute(
            """
            INSERT INTO snapshots_patrimonio (data, valor_total_brl, total_investido_brl, detalhe_json, criado_em)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(data) DO UPDATE SET
                valor_total_brl = excluded.valor_total_brl,
                total_investido_brl = excluded.total_investido_brl,
                detalhe_json = excluded.detalhe_json,
                criado_em = excluded.criado_em
            """,
            (hoje_iso(), round(total_atual, 2), round(total_investido, 2), json.dumps(detalhe, ensure_ascii=False), agora_iso()),
        )


def reconstruir_historico_patrimonio(
    itens_consolidados: list[dict],
    macro: dict,
    periodo: str = "3m",
    db_path: str | None = None,
) -> dict:
    """Constrói histórico patrimonial rigoroso sem usar Ibovespa silenciosamente como proxy.

    Separa claramente:
    - `historico_observado`: snapshots diários efetivamente registrados.
    - `simulacao_retrospectiva`: evolução das posições atuais usando preços históricos
      REAIS de cada ativo, conversão cambial USD/BRL diária para ativos em USD, e
      capitalização na curva real para renda fixa.
    - `benchmarks`: Ibovespa e Dólar no mesmo eixo de datas para comparação explícita.
    """
    dias_map = {"1m": 30, "3m": 90, "6m": 180, "1y": 365}
    dias = dias_map.get(periodo, 90)
    hoje = date.today()
    data_corte = (hoje - timedelta(days=dias)).strftime("%Y-%m-%d")

    selic = float((macro.get("selic") or {}).get("valor") or 12.0)
    ipca = float((macro.get("ipca_12m") or {}).get("valor") or 4.5)
    usd_atual = float((macro.get("usd_brl") or {}).get("valor") or 5.5)

    # 1) Snapshots observados
    with conectar(db_path) as conn:
        snaps = [
            dict(r)
            for r in conn.execute(
                "SELECT data, valor_total_brl, total_investido_brl FROM snapshots_patrimonio WHERE data >= ? ORDER BY data ASC",
                (data_corte,),
            ).fetchall()
        ]
        movs_count = conn.execute("SELECT COUNT(*) FROM movimentacoes").fetchone()[0]

    if not itens_consolidados:
        return {
            "periodo": periodo,
            "modo": "INDISPONIVEL",
            "status": "INDISPONIVEL",
            "cobertura_pct": 0.0,
            "aviso": "Carteira vazia — sem histórico para exibir.",
            "historico_observado": snaps,
            "movimentacoes_registradas": movs_count,
            "simulacao_retrospectiva": [],
            "benchmarks": {},
        }

    # 2) Carrega serie historica de USD/BRL (precos_historicos OU macro_historico — NUNCA usa dolar atual!)
    serie_usd = {}
    with conectar(db_path) as conn:
        for r in conn.execute(
            "SELECT data, valor FROM macro_historico WHERE chave IN ('usd_brl', 'usd_brl_mkt') AND data >= ? ORDER BY data ASC",
            ((hoje - timedelta(days=dias + 30)).strftime("%Y-%m-%d"),),
        ).fetchall():
            serie_usd[r["data"]] = float(r["valor"])
    for p in carregar_serie_precos("USDBRL", dias=dias + 30, db_path=db_path):
        serie_usd[p["data"]] = float(p["preco"])

    serie_ibov = {p["data"]: p["preco"] for p in carregar_serie_precos("IBOV", dias=dias + 30, db_path=db_path)}

    # 3) Carrega serie real de cada ativo de renda variavel (SEM preencher datas anteriores a 1a cotacao!)
    series_ativos = {}
    primeira_data_ativo = {}
    datas_uniao = set()
    valor_total_atual = sum(float(it.get("valor_atual") or 0) for it in itens_consolidados)
    sem_historico = []

    for it in itens_consolidados:
        tk = it["ticker"].upper()
        if it["classe"] == "renda_fixa":
            continue
        pts = [p for p in carregar_serie_precos(tk, dias=dias + 30, db_path=db_path) if p["data"] >= data_corte]
        if len(pts) >= 2:
            series_ativos[tk] = {p["data"]: (p["preco"], (p.get("moeda") or it.get("moeda") or "BRL").upper()) for p in pts}
            primeira_data_ativo[tk] = min(series_ativos[tk].keys())
            datas_uniao.update(series_ativos[tk].keys())
        else:
            sem_historico.append(tk)

    # Se a carteira for 100% renda fixa, gera grade de datas uteis para curva real
    if not datas_uniao and any(it["classe"] == "renda_fixa" for it in itens_consolidados):
        cur = hoje - timedelta(days=dias)
        while cur <= hoje:
            if cur.weekday() < 5:
                datas_uniao.add(cur.strftime("%Y-%m-%d"))
            cur += timedelta(days=1)

    datas_ord = sorted(d for d in datas_uniao if d >= data_corte)

    if len(datas_ord) < 2:
        return {
            "periodo": periodo,
            "modo": "INDISPONIVEL",
            "status": "INDISPONIVEL",
            "cobertura_pct": 0.0,
            "ativos_sem_historico": sem_historico,
            "aviso": "Histórico individual insuficiente no banco local. Execute a atualização de históricos.",
            "historico_observado": snaps,
            "movimentacoes_registradas": movs_count,
            "simulacao_retrospectiva": [],
            "benchmarks": {},
        }

    # ZERO VAZAMENTO FUTURO (P0.4):
    # - ultimo_usd inicia como None (so recebe cotacao de datas <= d_str).
    # - ultimo_preco inicia vazio (ativo so entra a partir de sua primeira_data_ativo <= d_str).
    # - Renda fixa usa marcar_na_curva_por_competencia (series historicas reais em macro_historico).
    ultimo_usd: float | None = None
    # Permite carregar a ultima cotacao de cambio ANTERIOR a data_corte (passado valido, nao futuro!)
    usd_antes = [d for d in serie_usd.keys() if d <= datas_ord[0]]
    if usd_antes:
        ultimo_usd = serie_usd[max(usd_antes)]

    ultimo_preco: dict[str, tuple[float, str]] = {}
    pontos = []
    ibov_pts = []
    usd_pts = []
    ultimo_ibov = None
    coberturas_datas = []

    for d_str in datas_ord:
        if d_str in serie_usd:
            ultimo_usd = serie_usd[d_str]
        if d_str in serie_ibov:
            ultimo_ibov = serie_ibov[d_str]

        d_obj = datetime.strptime(d_str, "%Y-%m-%d").date()
        total_dia = 0.0
        peso_coberto_dia = 0.0
        ativos_cobertos_dia = []
        ativos_sem_dados_dia = []

        for it in itens_consolidados:
            tk = it["ticker"].upper()
            qtd = float(it.get("quantidade") or 0)
            val_ref_peso = float(it.get("valor_atual") or 0)

            if it["classe"] == "renda_fixa":
                d_apl_str = it.get("data_aplicacao") or ""
                if d_apl_str and d_str < d_apl_str[:10]:
                    # Antes da aplicacao o titulo nao existia na carteira
                    ativos_sem_dados_dia.append(tk)
                    continue
                rf_info = avaliar_renda_fixa(
                    capital_investido=float(it.get("investido") or 0),
                    indexador=it.get("indexador") or "PRE",
                    taxa_anual=float(it.get("taxa_anual") or 0),
                    selic_aa=selic,
                    ipca_12m=ipca,
                    data_aplicacao=d_apl_str,
                    data_vencimento=it.get("data_vencimento") or "",
                    data_ref=d_obj,
                    db_path=db_path,
                )
                if not d_apl_str:
                    # Sem data_aplicacao, nao inventa taxa passada sobre historico
                    ativos_sem_dados_dia.append(tk)
                    continue
                total_dia += rf_info["valor_curva"]
                peso_coberto_dia += val_ref_peso
                ativos_cobertos_dia.append(tk)
            elif tk in series_ativos:
                # Nunca usa preco futuro antes da primeira cotacao do ativo!
                if d_str < primeira_data_ativo[tk]:
                    ativos_sem_dados_dia.append(tk)
                    continue
                if d_str in series_ativos[tk]:
                    ultimo_preco[tk] = series_ativos[tk][d_str]
                if tk not in ultimo_preco:
                    ativos_sem_dados_dia.append(tk)
                    continue
                px, moeda = ultimo_preco[tk]
                if moeda == "USD":
                    if ultimo_usd is None:
                        # Cambio historico indisponivel: nao usa dolar de hoje silenciosamente!
                        ativos_sem_dados_dia.append(f"{tk} (sem USD/BRL histórico)")
                        continue
                    total_dia += qtd * px * ultimo_usd
                else:
                    total_dia += qtd * px
                peso_coberto_dia += val_ref_peso
                ativos_cobertos_dia.append(tk)
            else:
                ativos_sem_dados_dia.append(tk)

        cob_dia = round((peso_coberto_dia / valor_total_atual * 100.0), 1) if valor_total_atual > 0 else 0.0
        coberturas_datas.append(cob_dia)

        lbl_full = d_obj.strftime("%d/%m/%Y")
        lbl_short = d_obj.strftime("%d/%m")
        pontos.append({
            "data": d_str,
            "label": lbl_full,
            "short": lbl_short,
            "valor": round(total_dia, 2) if cob_dia > 0 else None,
            "cobertura_pct": cob_dia,
            "ativos_cobertos": ativos_cobertos_dia,
            "ativos_sem_dados": ativos_sem_dados_dia,
        })
        if ultimo_ibov is not None:
            ibov_pts.append({"data": d_str, "valor": round(ultimo_ibov, 2)})
        if ultimo_usd is not None:
            usd_pts.append({"data": d_str, "valor": round(ultimo_usd, 4)})

    cobertura_pct = round(sum(coberturas_datas) / len(coberturas_datas), 1) if coberturas_datas else 0.0
    if cobertura_pct <= 0.0:
        status = "INDISPONIVEL"
        aviso = "Nenhum ativo possui histórico e câmbio válidos nas datas da janela selecionada."
    elif cobertura_pct >= 99.0:
        status = "CALCULADO"
        aviso = f"Simulação retrospectiva sem vazamento futuro (cobertura média: {cobertura_pct:.1f}%)."
    else:
        status = "PARCIAL"
        aviso = f"Cobertura parcial ({cobertura_pct:.1f}% média): datas anteriores ao início de ativos ou sem câmbio histórico foram excluídas."

    return {
        "periodo": periodo,
        "modo": "SIMULACAO_RETROSPECTIVA_POSICOES_ATUAIS",
        "status": status,
        "cobertura_pct": cobertura_pct,
        "ativos_sem_historico": sem_historico,
        "aviso": aviso,
        "historico_observado": snaps,
        "movimentacoes_registradas": movs_count,
        "simulacao_retrospectiva": pontos,
        "benchmarks": {
            "ibov": ibov_pts,
            "usd_brl": usd_pts,
        },
    }
