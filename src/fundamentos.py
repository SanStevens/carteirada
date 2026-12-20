import json
import math
import re
import urllib.request
from db import conectar, agora_iso
from identidade import identificar_ativo
from regras_ir import TICKER_B3

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Content-Type": "application/json",
}

COLS = [
    "close",
    "price_earnings_ttm",
    "price_book_fq",
    "return_on_equity",
    "return_on_invested_capital",
    "earnings_per_share_basic_ttm",
    "debt_to_equity",
]


def _scan(mercado: str, syms: list[str]) -> list[dict]:
    if not syms:
        return []
    body = json.dumps({"symbols": {"tickers": syms}, "columns": COLS}).encode("utf-8")
    req = urllib.request.Request(
        f"https://scanner.tradingview.com/{mercado}/scan",
        data=body,
        headers=HEADERS,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8")).get("data") or []
    except Exception:
        return []


def atualizar_fundamentos() -> dict:
    with conectar() as conn:
        rows = conn.execute(
            "SELECT DISTINCT ticker, classe FROM ativos WHERE classe IN ('acao_br', 'exterior')"
        ).fetchall()

    br_syms = []
    us_syms = []
    for r in rows:
        tk = r["ticker"].strip().upper()
        if r["classe"] == "acao_br":
            br_syms.append(f"BMFBOVESPA:{tk}")
        elif not re.fullmatch(TICKER_B3, tk):
            us_syms.append(f"NASDAQ:{tk}")
            us_syms.append(f"NYSE:{tk}")

    dados = []
    for row in _scan("brazil", br_syms):
        dados.append((row["s"].split(":")[-1].upper(), row["d"], "TradingView B3"))
    for row in _scan("america", us_syms):
        dados.append((row["s"].split(":")[-1].upper(), row["d"], "TradingView EUA"))

    now = agora_iso()
    salvos = 0
    with conectar() as conn:
        for tk, vals, fonte in dados:
            if not vals or vals[0] is None:
                continue
            preco = float(vals[0])
            pl = float(vals[1]) if vals[1] is not None else None
            pvp = float(vals[2]) if vals[2] is not None else None
            roe = float(vals[3]) if vals[3] is not None else None
            roic = float(vals[4]) if vals[4] is not None else None
            lpa = float(vals[5]) if vals[5] is not None else None
            div_pl = float(vals[6]) if vals[6] is not None else None
            vpa = round(preco / pvp, 2) if (pvp and pvp > 0) else None

            graham_vi = None
            graham_margem = None
            if lpa and lpa > 0 and vpa and vpa > 0:
                graham_vi = round(math.sqrt(22.5 * lpa * vpa), 2)
                graham_margem = round((graham_vi - preco) / graham_vi * 100.0, 1)

            conn.execute(
                """
                INSERT INTO fundamentos (
                    ticker, preco, pl, pvp, roe, roic, lpa, vpa, div_pl,
                    graham_vi, graham_margem_pct, fonte, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    preco = excluded.preco, pl = excluded.pl, pvp = excluded.pvp,
                    roe = excluded.roe, roic = excluded.roic, lpa = excluded.lpa,
                    vpa = excluded.vpa, div_pl = excluded.div_pl,
                    graham_vi = excluded.graham_vi, graham_margem_pct = excluded.graham_margem_pct,
                    fonte = excluded.fonte, atualizado_em = excluded.atualizado_em
                """,
                (
                    tk,
                    round(preco, 2),
                    round(pl, 2) if pl is not None else None,
                    round(pvp, 2) if pvp is not None else None,
                    round(roe, 1) if roe is not None else None,
                    round(roic, 1) if roic is not None else None,
                    round(lpa, 2) if lpa is not None else None,
                    vpa,
                    round(div_pl, 2) if div_pl is not None else None,
                    graham_vi,
                    graham_margem,
                    fonte,
                    now,
                ),
            )
            salvos += 1
    try:
        from demonstracoes import atualizar_demonstracoes
        atualizar_demonstracoes()
    except Exception:
        pass
    return {"fundamentos_atualizados": salvos, "em": now}


def listar_fundamentos_carteira() -> list[dict]:
    with conectar() as conn:
        rows = conn.execute(
            """
            SELECT a.ticker, a.nome, a.setor, a.classe, f.*
            FROM ativos a
            JOIN fundamentos f ON UPPER(a.ticker) = UPPER(f.ticker)
            GROUP BY UPPER(a.ticker)
            ORDER BY f.roic DESC
            """
        ).fetchall()

    out = []
    for r in rows:
        d = dict(r)
        ident = identificar_ativo(d["ticker"], nome=d.get("nome") or "", classe=d.get("classe") or "acao_br", setor_informado=d.get("setor") or "")
        sinais = []
        eh_fin = ident["eh_financeiro"]
        if d["roic"] is not None and d["roic"] >= 15:
            sinais.append(f"ROIC {d['roic']:.1f}% (verificar caixa/dívida)")
        if d["roe"] is not None and d["roe"] >= 15:
            sinais.append("ROE ≥ 15%")
        if d["graham_margem_pct"] is not None and d["graham_margem_pct"] >= 20:
            sinais.append(f"Graham: margem +{d['graham_margem_pct']}%")
        elif d["graham_margem_pct"] is not None and d["graham_margem_pct"] < 0:
            sinais.append("Graham: acima do VI clássico")
        if not eh_fin and d["div_pl"] is not None:
            if d["div_pl"] <= 1.0:
                sinais.append("Dív/PL ≤ 1")
            elif d["div_pl"] > 2.0:
                sinais.append("Atenção: alavancagem elevada")
        if eh_fin:
            sinais.append("Financeiro: Altman/Dív-PL não aplicáveis")
        d["setor_id"] = ident["setor_id"]
        d["setor_nome"] = ident["setor_nome"]
        d["emissor_id"] = ident["emissor_id"]
        d["eh_financeiro"] = bool(eh_fin)
        d["sinais"] = sinais
        out.append(d)
    return out
