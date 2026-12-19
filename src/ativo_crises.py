"""Como cada empresa passou por cada crise.

Usa histórico semanal longo (Yahoo, range=max, preço ajustado por proventos e
desdobramentos) do ativo e do Ibovespa. Para cada crise com dados disponíveis:
  - preço de referência: último fechamento até a data de início da crise
  - fundo: menor fechamento entre o início e (fundo do mercado + 90 dias)
  - queda máxima = fundo / referência - 1
  - recuperação: primeira semana após o fundo com fechamento >= referência
O mesmo cálculo é feito para o Ibovespa, para comparar.
"""
from __future__ import annotations

import urllib.parse
from datetime import date, datetime, timedelta, timezone

from db import conectar, agora_iso
from dados import http_get_json, _simbolo_yahoo
from crises import CRISES_HISTORICAS

# Eventos brasileiros recentes que não estão na lista global de crises
EVENTOS_BR = [
    {"id": "joesley_day_2017", "ano": "2017 (maio)", "titulo": "Joesley Day (circuit breaker)", "tipo": "Choque político doméstico",
     "data_inicio": "2017-05-17", "data_fundo_mercado": "2017-05-18",
     "resumo": "Gravação envolvendo o presidente derrubou o Ibovespa ~9% num dia e acionou circuit breaker."},
    {"id": "greve_caminhoneiros_2018", "ano": "2018 (maio)", "titulo": "Greve dos caminhoneiros", "tipo": "Choque doméstico / intervenção",
     "data_inicio": "2018-05-18", "data_fundo_mercado": "2018-06-18",
     "resumo": "Paralisação nacional e mudança na política de preços da Petrobras derrubaram estatais e o real."},
]

MARGEM_FUNDO_DIAS = 90
MIN_JANELA_DIAS = 60
VALIDADE_CACHE_DIAS = 7


def _garantir_tabela() -> None:
    with conectar() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS precos_semanais_longos (
                ticker TEXT NOT NULL,
                data TEXT NOT NULL,
                fechamento REAL,
                fechamento_ajustado REAL,
                atualizado_em TEXT,
                PRIMARY KEY (ticker, data)
            )
            """
        )


def _ler(ticker: str) -> list[tuple[date, float]]:
    with conectar() as conn:
        rows = conn.execute(
            "SELECT data, COALESCE(fechamento_ajustado, fechamento) AS px FROM precos_semanais_longos WHERE ticker=? ORDER BY data",
            (ticker,),
        ).fetchall()
    return [(datetime.strptime(r["data"], "%Y-%m-%d").date(), float(r["px"])) for r in rows if r["px"]]


def _cache_valido(ticker: str) -> bool:
    with conectar() as conn:
        r = conn.execute("SELECT MAX(atualizado_em) AS u, COUNT(*) AS n FROM precos_semanais_longos WHERE ticker=?", (ticker,)).fetchone()
    if not r or not r["n"] or not r["u"]:
        return False
    try:
        u = datetime.fromisoformat(r["u"].replace("Z", "+00:00"))
        if u.tzinfo is None:
            u = u.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - u < timedelta(days=VALIDADE_CACHE_DIAS)
    except ValueError:
        return False


def baixar_historico_longo(ticker: str, classe: str = "acao_br") -> int:
    """Baixa o histórico semanal máximo do Yahoo. Devolve quantas semanas salvou."""
    sym = "^BVSP" if ticker.upper() in ("IBOV", "^BVSP") else _simbolo_yahoo(ticker, classe)
    chave = "IBOV" if sym == "^BVSP" else ticker.upper()
    ultimo_erro = None
    for host in ("query2.finance.yahoo.com", "query1.finance.yahoo.com"):
        # period1/period2 (e não range=max): com range=max o Yahoo rebaixa para intervalo mensal
        p2 = int(datetime.now(timezone.utc).timestamp())
        url = f"https://{host}/v8/finance/chart/{urllib.parse.quote(sym)}?period1=0&period2={p2}&interval=1wk&events=div%2Csplit"
        try:
            data = http_get_json(url, timeout=15, tentativas=2)
            res = data["chart"]["result"][0]
            ts = res.get("timestamp") or []
            closes = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
            adj = ((res.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose") or []
            agora = agora_iso()
            rows = []
            for i, t in enumerate(ts):
                c = closes[i] if i < len(closes) else None
                if c is None or c <= 0:
                    continue
                a = adj[i] if i < len(adj) and adj[i] else c
                d = datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")
                rows.append((chave, d, float(c), float(a), agora))
            if rows:
                with conectar() as conn:
                    conn.executemany(
                        """INSERT INTO precos_semanais_longos (ticker, data, fechamento, fechamento_ajustado, atualizado_em)
                           VALUES (?,?,?,?,?)
                           ON CONFLICT(ticker, data) DO UPDATE SET fechamento=excluded.fechamento,
                             fechamento_ajustado=excluded.fechamento_ajustado, atualizado_em=excluded.atualizado_em""",
                        rows,
                    )
                return len(rows)
        except Exception as e:  # tenta o outro host
            ultimo_erro = e
    if ultimo_erro:
        raise ultimo_erro
    return 0


def serie_longa(ticker: str, classe: str = "acao_br") -> list[tuple[date, float]]:
    _garantir_tabela()
    chave = "IBOV" if ticker.upper() in ("IBOV", "^BVSP") else ticker.upper()
    if not _cache_valido(chave):
        try:
            baixar_historico_longo(chave, classe)
        except Exception:
            pass  # usa o que houver no cache
    return _ler(chave)


def _comportamento(serie: list[tuple[date, float]], inicio: date, fundo_mercado: date) -> dict | None:
    if not serie or serie[0][0] > inicio - timedelta(days=7):
        return None  # ativo ainda não negociava (ou sem dados) antes da crise
    antes = [p for p in serie if p[0] <= inicio]
    if not antes:
        return None
    d_ref, ref = antes[-1]
    if (inicio - d_ref).days > 21:
        return None  # buraco nos dados perto do início
    fim_janela = max(fundo_mercado + timedelta(days=MARGEM_FUNDO_DIAS), inicio + timedelta(days=MIN_JANELA_DIAS))
    janela = [p for p in serie if inicio < p[0] <= fim_janela]
    if not janela:
        return None
    d_fundo, px_fundo = min(janela, key=lambda p: p[1])
    queda = min(0.0, px_fundo / ref - 1)  # se nunca ficou abaixo do preço de antes, não houve queda
    if queda == 0.0:
        d_fundo, px_fundo = d_ref, ref
    recup = None if queda == 0.0 else next((p for p in serie if p[0] > d_fundo and p[1] >= ref), None)
    meses_recup = round((recup[0] - inicio).days / 30.44, 1) if recup else None
    atual = serie[-1][1]
    return {
        "preco_referencia": round(ref, 4),
        "data_referencia": d_ref.isoformat(),
        "data_fundo": d_fundo.isoformat(),
        "queda_max_pct": round(queda * 100, 1),
        "recuperou": bool(recup) or queda == 0.0,
        "data_recuperacao": recup[0].isoformat() if recup else None,
        "meses_ate_recuperar": 0.0 if queda == 0.0 else meses_recup,
        "desde_inicio_ate_hoje_pct": round((atual / ref - 1) * 100, 1),
    }


def crises_do_ativo(ticker: str, classe: str = "acao_br") -> dict:
    tk = ticker.strip().upper()
    serie = serie_longa(tk, classe)
    ibov = serie_longa("IBOV")
    if not serie:
        return {"ok": False, "ticker": tk, "erro": "Sem histórico longo disponível para este ativo (Yahoo não respondeu ou o ativo não existe lá)."}
    eventos = [*CRISES_HISTORICAS, *EVENTOS_BR]
    out = []
    for cr in eventos:
        try:
            ini = datetime.strptime(cr["data_inicio"], "%Y-%m-%d").date()
            fundo = datetime.strptime(cr.get("data_fundo_mercado") or cr["data_inicio"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            continue
        a = _comportamento(serie, ini, fundo)
        if not a:
            continue
        b = _comportamento(ibov, ini, fundo) if ibov else None
        rel = None
        if b:
            rel = round(a["queda_max_pct"] - b["queda_max_pct"], 1)
        out.append({
            "id": cr["id"], "ano": cr.get("ano"), "titulo": cr.get("titulo"), "tipo": cr.get("tipo"),
            "resumo": cr.get("resumo"), "data_inicio": cr["data_inicio"],
            "ativo": a, "ibov": b,
            "vs_ibov_pp": rel,  # positivo = caiu menos que o Ibovespa
            "leitura": _leitura(a, b),
        })
    out.sort(key=lambda x: x["data_inicio"], reverse=True)
    resumo = _resumo(out)
    return {
        "ok": True, "ticker": tk,
        "inicio_historico": serie[0][0].isoformat(), "semanas": len(serie),
        "crises": out, "resumo": resumo,
        "fonte": "Yahoo Finance (semanal, preço ajustado) · Ibovespa ^BVSP",
        "metodo": "Queda = menor fechamento semanal entre o início da crise e 90 dias após o fundo do mercado, contra o último fechamento antes do início. Recuperação = primeira semana de volta ao preço de antes.",
    }


def _p(v: float) -> str:
    return f"{v:+.1f}%".replace(".", ",")


def _leitura(a: dict, b: dict | None) -> str:
    partes = []
    if b:
        d = a["queda_max_pct"] - b["queda_max_pct"]
        if d >= 5:
            partes.append(f"Caiu bem menos que o Ibovespa ({_p(a['queda_max_pct'])} vs {_p(b['queda_max_pct'])}).")
        elif d <= -5:
            partes.append(f"Caiu mais que o Ibovespa ({_p(a['queda_max_pct'])} vs {_p(b['queda_max_pct'])}).")
        else:
            partes.append(f"Caiu parecido com o Ibovespa ({_p(a['queda_max_pct'])} vs {_p(b['queda_max_pct'])}).")
    else:
        partes.append(f"Queda máxima de {_p(a['queda_max_pct'])}.")
    if a["queda_max_pct"] == 0:
        return "Não ficou abaixo do preço de antes da crise." + (f" Ibovespa: {_p(b['queda_max_pct'])}." if b else "")
    if a["recuperou"]:
        m = max(1, round(a["meses_ate_recuperar"]))
        prazo = f"{m} mês" if m == 1 else (f"{m} meses" if m < 24 else f"{m // 12} anos e {m % 12} meses" if m % 12 else f"{m // 12} anos")
        partes.append(f"Voltou ao preço de antes em {prazo}.")
    else:
        partes.append("Ainda não voltou ao preço de antes da crise.")
    return " ".join(partes)


def _resumo(lista: list[dict]) -> dict:
    if not lista:
        return {"crises_analisadas": 0}
    quedas = [x["ativo"]["queda_max_pct"] for x in lista]
    rel = [x["vs_ibov_pp"] for x in lista if x["vs_ibov_pp"] is not None]
    recup = [x["ativo"]["meses_ate_recuperar"] for x in lista if x["ativo"]["meses_ate_recuperar"] is not None]
    pior = min(lista, key=lambda x: x["ativo"]["queda_max_pct"])
    return {
        "crises_analisadas": len(lista),
        "queda_media_pct": round(sum(quedas) / len(quedas), 1),
        "pior_crise": pior["titulo"], "pior_queda_pct": pior["ativo"]["queda_max_pct"],
        "vezes_melhor_que_ibov": sum(1 for r in rel if r > 0),
        "comparaveis_ibov": len(rel),
        "meses_medios_recuperacao": round(sum(recup) / len(recup), 1) if recup else None,
        "nao_recuperou": sum(1 for x in lista if not x["ativo"]["recuperou"]),
    }
