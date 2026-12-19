"""Motor de Análise Técnica & 28+ Indicadores Matemáticos — Carteirada V3.0 (Etapas 13–14).

Implementação 100% Python stdlib com convenções matemáticas documentadas:
- Tendência: SMA, EMA, WMA, MACD, ADX/DMI, Ichimoku Cloud, Supertrend, Parabolic SAR.
- Momentum: RSI (Wilder), Estocástico (%K/%D), Stochastic RSI, ROC, Momentum, CCI, Williams %R.
- Volatilidade: True Range, ATR (Wilder), Bandas de Bollinger, Keltner, Donchian, Desvio-Padrão.
- Volume: VWAP, OBV, MFI, A/D, Volume Relativo, CMF, Volume Profile.
- Heikin-Ashi, agregação 1S/1M, importador CSV OHLCV, estudos gráficos persistidos.
- Regra estrita: NUNCA fabrica candles intradiários (1m..4h) a partir de dados diários!
"""
import csv
import io
import json
import math
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from db import conectar, agora_iso

TIMEFRAMES_INTRADIARIOS = {"1m", "5m", "15m", "30m", "1h", "4h"}
TIMEFRAMES_DIARIOS_SUP = {"1D", "1S", "1M"}
MINUTOS_TIMEFRAME = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240}


def validar_candles(candles: list[dict]) -> list[dict]:
    """Filtra candles incompletos/inválidos preservando ordem cronológica."""
    out = []
    for c in candles:
        o, h, l, cl = c.get("o"), c.get("h"), c.get("l"), c.get("c")
        if None in (o, h, l, cl):
            continue
        o, h, l, cl = float(o), float(h), float(l), float(cl)
        if cl <= 0 or h < l:
            continue
        out.append({
            "t": c.get("t") or c.get("data") or "",
            "o": o, "h": h, "l": l, "c": cl,
            "v": max(0.0, float(c.get("v") or c.get("volume") or 0.0)),
        })
    return out


def converter_heikin_ashi(candles: list[dict]) -> list[dict]:
    cs = validar_candles(candles)
    if not cs:
        return []
    ha = []
    for i, c in enumerate(cs):
        ha_c = (c["o"] + c["h"] + c["l"] + c["c"]) / 4.0
        ha_o = (c["o"] + c["c"]) / 2.0 if i == 0 else (ha[i - 1]["o"] + ha[i - 1]["c"]) / 2.0
        ha_h = max(c["h"], ha_o, ha_c)
        ha_l = min(c["l"], ha_o, ha_c)
        ha.append({"t": c["t"], "o": round(ha_o, 4), "h": round(ha_h, 4), "l": round(ha_l, 4), "c": round(ha_c, 4), "v": c["v"]})
    return ha


def agregar_timeframe(candles_diarios: list[dict], timeframe: str) -> dict:
    """Agrega candles diários para 1D, 1S ou 1M. Rejeita intradiário sem fonte intradiária real!"""
    if timeframe in TIMEFRAMES_INTRADIARIOS:
        return {
            "ok": False,
            "status": "INDISPONIVEL",
            "erro": f"Timeframe intradiário ({timeframe}) não pode ser fabricado a partir de dados diários. Use fonte intradiária ou importe CSV OHLCV.",
            "candles": [],
        }
    cs = validar_candles(candles_diarios)
    if timeframe == "1D" or not cs:
        return {"ok": True, "timeframe": "1D", "candles": cs}

    grupos: dict[str, list[dict]] = {}
    for c in cs:
        dt_s = str(c["t"])[:10]
        try:
            dt = datetime.strptime(dt_s, "%Y-%m-%d").date()
        except ValueError:
            continue
        if timeframe == "1S":
            y, w, _ = dt.isocalendar()
            chave = f"{y}-S{w:02d}"
        else:
            chave = dt_s[:7]
        grupos.setdefault(chave, []).append(c)

    out = []
    for k, lst in sorted(grupos.items()):
        out.append({
            "t": lst[-1]["t"],
            "o": lst[0]["o"],
            "h": max(x["h"] for x in lst),
            "l": min(x["l"] for x in lst),
            "c": lst[-1]["c"],
            "v": sum(x["v"] for x in lst),
        })
    return {"ok": True, "timeframe": timeframe, "candles": out}


# ============================================================================
# TENDÊNCIA: SMA, EMA, WMA, MACD, ADX/DMI, ICHIMOKU, SUPERTREND, PARABOLIC SAR
# ============================================================================

def sma(vals: list[float], n: int = 20) -> list[float | None]:
    if n < 1:
        return [None] * len(vals)
    out: list[float | None] = [None] * len(vals)
    acc = 0.0
    for i, v in enumerate(vals):
        acc += v
        if i >= n:
            acc -= vals[i - n]
        if i >= n - 1:
            out[i] = round(acc / n, 6)
    return out


def ema(vals: list[float], n: int = 20) -> list[float | None]:
    if n < 1 or len(vals) < n:
        return [None] * len(vals)
    out: list[float | None] = [None] * len(vals)
    k = 2.0 / (n + 1.0)
    prev = sum(vals[:n]) / n
    out[n - 1] = round(prev, 6)
    for i in range(n, len(vals)):
        prev = vals[i] * k + prev * (1.0 - k)
        out[i] = round(prev, 6)
    return out


def wma(vals: list[float], n: int = 20) -> list[float | None]:
    if n < 1 or len(vals) < n:
        return [None] * len(vals)
    out: list[float | None] = [None] * len(vals)
    denom = n * (n + 1) / 2.0
    for i in range(n - 1, len(vals)):
        s = sum(vals[i - n + 1 + j] * (j + 1) for j in range(n))
        out[i] = round(s / denom, 6)
    return out


def macd(vals: list[float], rapido: int = 12, lento: int = 26, sinal: int = 9) -> dict:
    e_r = ema(vals, rapido)
    e_l = ema(vals, lento)
    linha: list[float | None] = [
        round(e_r[i] - e_l[i], 6) if (e_r[i] is not None and e_l[i] is not None) else None
        for i in range(len(vals))
    ]
    valid_vals = [x for x in linha if x is not None]
    sig_raw = ema(valid_vals, sinal)
    sig: list[float | None] = [None] * len(vals)
    hist: list[float | None] = [None] * len(vals)
    j = 0
    for i in range(len(vals)):
        if linha[i] is not None:
            if j < len(sig_raw) and sig_raw[j] is not None:
                sig[i] = sig_raw[j]
                hist[i] = round(linha[i] - sig_raw[j], 6)
            j += 1
    return {"macd": linha, "sinal": sig, "histograma": hist}


def true_range(candles: list[dict]) -> list[float]:
    cs = validar_candles(candles)
    if not cs:
        return []
    tr = [cs[0]["h"] - cs[0]["l"]]
    for i in range(1, len(cs)):
        h, l, pc = cs[i]["h"], cs[i]["l"], cs[i - 1]["c"]
        tr.append(max(h - l, abs(h - pc), abs(l - pc)))
    return tr


def atr(candles: list[dict], n: int = 14) -> list[float | None]:
    tr = true_range(candles)
    if len(tr) < n or n < 1:
        return [None] * len(tr)
    out: list[float | None] = [None] * len(tr)
    prev = sum(tr[:n]) / n
    out[n - 1] = round(prev, 6)
    for i in range(n, len(tr)):
        prev = (prev * (n - 1) + tr[i]) / n
        out[i] = round(prev, 6)
    return out


def adx_dmi(candles: list[dict], n: int = 14) -> dict:
    cs = validar_candles(candles)
    m = len(cs)
    if m < n * 2:
        return {"adx": [None] * m, "di_pos": [None] * m, "di_neg": [None] * m}
    tr = true_range(cs)
    dm_p = [0.0]
    dm_n = [0.0]
    for i in range(1, m):
        up = cs[i]["h"] - cs[i - 1]["h"]
        dn = cs[i - 1]["l"] - cs[i]["l"]
        dm_p.append(up if (up > dn and up > 0) else 0.0)
        dm_n.append(dn if (dn > up and dn > 0) else 0.0)

    tr_s = sum(tr[:n])
    dp_s = sum(dm_p[:n])
    dn_s = sum(dm_n[:n])
    di_pos: list[float | None] = [None] * m
    di_neg: list[float | None] = [None] * m
    dx_list: list[float] = []
    adx_out: list[float | None] = [None] * m

    for i in range(n - 1, m):
        if i > n - 1:
            tr_s = tr_s - (tr_s / n) + tr[i]
            dp_s = dp_s - (dp_s / n) + dm_p[i]
            dn_s = dn_s - (dn_s / n) + dm_n[i]
        pdi = (100.0 * dp_s / tr_s) if tr_s > 1e-12 else 0.0
        ndi = (100.0 * dn_s / tr_s) if tr_s > 1e-12 else 0.0
        di_pos[i] = round(pdi, 2)
        di_neg[i] = round(ndi, 2)
        dx = (100.0 * abs(pdi - ndi) / (pdi + ndi)) if (pdi + ndi) > 1e-12 else 0.0
        dx_list.append(dx)
        if len(dx_list) == n:
            adx_out[i] = round(sum(dx_list) / n, 2)
        elif len(dx_list) > n and adx_out[i - 1] is not None:
            adx_out[i] = round((adx_out[i - 1] * (n - 1) + dx) / n, 2)
    return {"adx": adx_out, "di_pos": di_pos, "di_neg": di_neg}


def ichimoku(candles: list[dict], tenkan_p: int = 9, kijun_p: int = 26, senkou_b_p: int = 52) -> dict:
    cs = validar_candles(candles)
    m = len(cs)
    def _mid(p: int) -> list[float | None]:
        out: list[float | None] = [None] * m
        for i in range(p - 1, m):
            hi = max(cs[j]["h"] for j in range(i - p + 1, i + 1))
            lo = min(cs[j]["l"] for j in range(i - p + 1, i + 1))
            out[i] = round((hi + lo) / 2.0, 4)
        return out
    tenkan = _mid(tenkan_p)
    kijun = _mid(kijun_p)
    senkou_a = [round((tenkan[i] + kijun[i]) / 2.0, 4) if (tenkan[i] is not None and kijun[i] is not None) else None for i in range(m)]
    senkou_b = _mid(senkou_b_p)
    return {"tenkan": tenkan, "kijun": kijun, "senkou_a": senkou_a, "senkou_b": senkou_b}


def supertrend(candles: list[dict], n: int = 10, mult: float = 3.0) -> dict:
    cs = validar_candles(candles)
    m = len(cs)
    a = atr(cs, n)
    st: list[float | None] = [None] * m
    direcao: list[int | None] = [None] * m
    for i in range(m):
        if a[i] is None:
            continue
        hl2 = (cs[i]["h"] + cs[i]["l"]) / 2.0
        up = hl2 + mult * a[i]
        dn = hl2 - mult * a[i]
        if i == 0 or st[i - 1] is None:
            direcao[i] = 1
            st[i] = round(dn, 4)
        else:
            prev_d = direcao[i - 1] or 1
            if cs[i]["c"] > st[i - 1]:
                direcao[i] = 1
                st[i] = round(max(dn, st[i - 1]) if prev_d == 1 else dn, 4)
            else:
                direcao[i] = -1
                st[i] = round(min(up, st[i - 1]) if prev_d == -1 else up, 4)
    return {"supertrend": st, "direcao": direcao}


def parabolic_sar(candles: list[dict], step: float = 0.02, max_step: float = 0.20) -> list[float | None]:
    cs = validar_candles(candles)
    m = len(cs)
    if m < 2:
        return [None] * m
    sar = [cs[0]["l"]]
    bull = True
    ep = cs[0]["h"]
    af = step
    for i in range(1, m):
        prev = sar[-1]
        nxt = prev + af * (ep - prev)
        if bull:
            if cs[i]["l"] < nxt:
                bull = False; nxt = ep; ep = cs[i]["l"]; af = step
            else:
                if cs[i]["h"] > ep:
                    ep = cs[i]["h"]; af = min(max_step, af + step)
        else:
            if cs[i]["h"] > nxt:
                bull = True; nxt = ep; ep = cs[i]["h"]; af = step
            else:
                if cs[i]["l"] < ep:
                    ep = cs[i]["l"]; af = min(max_step, af + step)
        sar.append(round(nxt, 4))
    return sar


# ============================================================================
# MOMENTUM: RSI, ESTOCÁSTICO, STOCH RSI, ROC, MOMENTUM, CCI, WILLIAMS %R
# ============================================================================

def rsi(vals: list[float], n: int = 14) -> list[float | None]:
    m = len(vals)
    if m <= n or n < 1:
        return [None] * m
    out: list[float | None] = [None] * m
    gains, losses = [], []
    for i in range(1, n + 1):
        d = vals[i] - vals[i - 1]
        gains.append(max(0.0, d))
        losses.append(max(0.0, -d))
    ag = sum(gains) / n
    al = sum(losses) / n
    if ag == 0.0 and al == 0.0:
        out[n] = 50.0  # serie constante -> neutro 50 (nunca ZeroDivisionError)
    elif al == 0.0:
        out[n] = 100.0
    else:
        out[n] = round(100.0 - 100.0 / (1.0 + ag / al), 2)
    for i in range(n + 1, m):
        d = vals[i] - vals[i - 1]
        ag = (ag * (n - 1) + max(0.0, d)) / n
        al = (al * (n - 1) + max(0.0, -d)) / n
        if ag == 0.0 and al == 0.0:
            out[i] = 50.0
        elif al == 0.0:
            out[i] = 100.0
        else:
            out[i] = round(100.0 - 100.0 / (1.0 + ag / al), 2)
    return out


def estocastico(candles: list[dict], k_p: int = 14, d_p: int = 3) -> dict:
    cs = validar_candles(candles)
    m = len(cs)
    k_vals: list[float | None] = [None] * m
    for i in range(k_p - 1, m):
        hi = max(cs[j]["h"] for j in range(i - k_p + 1, i + 1))
        lo = min(cs[j]["l"] for j in range(i - k_p + 1, i + 1))
        span = hi - lo
        k_vals[i] = round(((cs[i]["c"] - lo) / span) * 100.0, 2) if span > 1e-12 else 50.0
    valid_k = [x for x in k_vals if x is not None]
    d_raw = sma(valid_k, d_p)
    d_vals: list[float | None] = [None] * m
    j = 0
    for i in range(m):
        if k_vals[i] is not None:
            d_vals[i] = round(d_raw[j], 2) if d_raw[j] is not None else None
            j += 1
    return {"k": k_vals, "d": d_vals}


def stoch_rsi(vals: list[float], n: int = 14) -> list[float | None]:
    r = rsi(vals, n)
    m = len(vals)
    out: list[float | None] = [None] * m
    for i in range(n * 2 - 1, m):
        win = [x for x in r[i - n + 1: i + 1] if x is not None]
        if len(win) < n:
            continue
        hi, lo = max(win), min(win)
        out[i] = round(((r[i] - lo) / (hi - lo)) * 100.0, 2) if (hi - lo) > 1e-12 else 50.0
    return out


def roc(vals: list[float], n: int = 12) -> list[float | None]:
    out: list[float | None] = [None] * len(vals)
    for i in range(n, len(vals)):
        out[i] = round(((vals[i] / vals[i - n]) - 1.0) * 100.0, 2) if vals[i - n] > 1e-12 else None
    return out


def momentum_ind(vals: list[float], n: int = 10) -> list[float | None]:
    return [round(vals[i] - vals[i - n], 4) if i >= n else None for i in range(len(vals))]


def cci(candles: list[dict], n: int = 20) -> list[float | None]:
    cs = validar_candles(candles)
    m = len(cs)
    tp = [(c["h"] + c["l"] + c["c"]) / 3.0 for c in cs]
    out: list[float | None] = [None] * m
    for i in range(n - 1, m):
        win = tp[i - n + 1: i + 1]
        mean = sum(win) / n
        md = sum(abs(x - mean) for x in win) / n
        out[i] = round((tp[i] - mean) / (0.015 * md), 2) if md > 1e-12 else 0.0
    return out


def williams_r(candles: list[dict], n: int = 14) -> list[float | None]:
    cs = validar_candles(candles)
    m = len(cs)
    out: list[float | None] = [None] * m
    for i in range(n - 1, m):
        hi = max(cs[j]["h"] for j in range(i - n + 1, i + 1))
        lo = min(cs[j]["l"] for j in range(i - n + 1, i + 1))
        out[i] = round(((hi - cs[i]["c"]) / (hi - lo)) * -100.0, 2) if (hi - lo) > 1e-12 else -50.0
    return out


# ============================================================================
# VOLATILIDADE: BOLLINGER, KELTNER, DONCHIAN, DESVIO-PADRÃO
# ============================================================================

def bollinger(vals: list[float], n: int = 20, k: float = 2.0) -> dict:
    mid = sma(vals, n)
    m = len(vals)
    sup: list[float | None] = [None] * m
    inf: list[float | None] = [None] * m
    bw: list[float | None] = [None] * m
    for i in range(n - 1, m):
        win = vals[i - n + 1: i + 1]
        avg = mid[i]
        sd = math.sqrt(sum((x - avg) ** 2 for x in win) / n)
        sup[i] = round(avg + k * sd, 4)
        inf[i] = round(avg - k * sd, 4)
        bw[i] = round(((sup[i] - inf[i]) / avg) * 100.0, 2) if avg and avg > 1e-12 else 0.0
    return {"media": mid, "superior": sup, "inferior": inf, "largura_pct": bw}


def keltner(candles: list[dict], n: int = 20, mult: float = 2.0) -> dict:
    cs = validar_candles(candles)
    mid = ema([c["c"] for c in cs], n)
    a = atr(cs, n)
    sup = [round(mid[i] + mult * a[i], 4) if (mid[i] is not None and a[i] is not None) else None for i in range(len(cs))]
    inf = [round(mid[i] - mult * a[i], 4) if (mid[i] is not None and a[i] is not None) else None for i in range(len(cs))]
    return {"media": mid, "superior": sup, "inferior": inf}


def donchian(candles: list[dict], n: int = 20) -> dict:
    cs = validar_candles(candles)
    m = len(cs)
    sup: list[float | None] = [None] * m
    inf: list[float | None] = [None] * m
    for i in range(n - 1, m):
        sup[i] = round(max(cs[j]["h"] for j in range(i - n + 1, i + 1)), 4)
        inf[i] = round(min(cs[j]["l"] for j in range(i - n + 1, i + 1)), 4)
    return {"superior": sup, "inferior": inf}


# ============================================================================
# VOLUME: VWAP, OBV, MFI, A/D, VOLUME RELATIVO, CMF, VOLUME PROFILE
# ============================================================================

def vwap(candles: list[dict]) -> list[float | None]:
    cs = validar_candles(candles)
    out: list[float | None] = []
    cum_pv = 0.0
    cum_v = 0.0
    for c in cs:
        tp = (c["h"] + c["l"] + c["c"]) / 3.0
        cum_pv += tp * c["v"]
        cum_v += c["v"]
        out.append(round(cum_pv / cum_v, 4) if cum_v > 0 else None)
    return out


def obv(candles: list[dict]) -> list[float]:
    cs = validar_candles(candles)
    if not cs:
        return []
    out = [0.0]
    for i in range(1, len(cs)):
        if cs[i]["c"] > cs[i - 1]["c"]:
            out.append(out[-1] + cs[i]["v"])
        elif cs[i]["c"] < cs[i - 1]["c"]:
            out.append(out[-1] - cs[i]["v"])
        else:
            out.append(out[-1])
    return out


def mfi(candles: list[dict], n: int = 14) -> list[float | None]:
    cs = validar_candles(candles)
    m = len(cs)
    if m <= n:
        return [None] * m
    tp = [(c["h"] + c["l"] + c["c"]) / 3.0 for c in cs]
    pos_f = [0.0]
    neg_f = [0.0]
    for i in range(1, m):
        mf = tp[i] * cs[i]["v"]
        pos_f.append(mf if tp[i] > tp[i - 1] else 0.0)
        neg_f.append(mf if tp[i] < tp[i - 1] else 0.0)
    out: list[float | None] = [None] * m
    for i in range(n, m):
        sp = sum(pos_f[i - n + 1: i + 1])
        sn = sum(neg_f[i - n + 1: i + 1])
        if sp == 0.0 and sn == 0.0:
            out[i] = 50.0
        elif sn == 0.0:
            out[i] = 100.0
        else:
            out[i] = round(100.0 - 100.0 / (1.0 + sp / sn), 2)
    return out


def ad_line(candles: list[dict]) -> list[float]:
    cs = validar_candles(candles)
    out = []
    acc = 0.0
    for c in cs:
        span = c["h"] - c["l"]
        mfm = (((c["c"] - c["l"]) - (c["h"] - c["c"])) / span) if span > 1e-12 else 0.0
        acc += mfm * c["v"]
        out.append(round(acc, 2))
    return out


def cmf(candles: list[dict], n: int = 20) -> list[float | None]:
    cs = validar_candles(candles)
    m = len(cs)
    mfv = []
    for c in cs:
        span = c["h"] - c["l"]
        mfm = (((c["c"] - c["l"]) - (c["h"] - c["c"])) / span) if span > 1e-12 else 0.0
        mfv.append(mfm * c["v"])
    out: list[float | None] = [None] * m
    for i in range(n - 1, m):
        sv = sum(cs[j]["v"] for j in range(i - n + 1, i + 1))
        out[i] = round(sum(mfv[i - n + 1: i + 1]) / sv, 4) if sv > 0 else 0.0
    return out


def volume_relativo(candles: list[dict], n: int = 20) -> list[float | None]:
    cs = validar_candles(candles)
    vols = [c["v"] for c in cs]
    mv = sma(vols, n)
    return [round(vols[i] / mv[i], 2) if (mv[i] and mv[i] > 0) else None for i in range(len(cs))]


def volume_profile(candles: list[dict], bins: int = 12) -> list[dict]:
    cs = validar_candles(candles)
    if len(cs) < 5:
        return []
    lo = min(c["l"] for c in cs)
    hi = max(c["h"] for c in cs)
    if hi - lo < 1e-12:
        return [{"faixa_min": lo, "faixa_max": hi, "volume": sum(c["v"] for c in cs)}]
    step = (hi - lo) / bins
    acum = [0.0] * bins
    for c in cs:
        idx = min(bins - 1, max(0, int((c["c"] - lo) / step)))
        acum[idx] += c["v"]
    return [
        {"faixa_min": round(lo + i * step, 2), "faixa_max": round(lo + (i + 1) * step, 2), "volume": round(acum[i], 2)}
        for i in range(bins)
    ]


def calcular_pacote_tecnico(candles: list[dict], params: dict | None = None) -> dict:
    """Calcula pacote completo de indicadores configuráveis sobre uma série OHLCV."""
    p = params or {}
    cs = validar_candles(candles)
    if len(cs) < 5:
        return {"status": "INDISPONIVEL", "motivo": "Menos de 5 candles válidos."}
    closes = [c["c"] for c in cs]
    return {
        "status": "CALCULADO",
        "n_candles": len(cs),
        "sma20": sma(closes, int(p.get("sma_curta", 20))),
        "sma50": sma(closes, int(p.get("sma_media", 50))),
        "sma200": sma(closes, int(p.get("sma_longa", 200))),
        "ema21": ema(closes, int(p.get("ema", 21))),
        "wma20": wma(closes, 20),
        "macd": macd(closes),
        "adx_dmi": adx_dmi(cs, 14),
        "ichimoku": ichimoku(cs),
        "supertrend": supertrend(cs),
        "parabolic_sar": parabolic_sar(cs),
        "rsi": rsi(closes, int(p.get("rsi", 14))),
        "estocastico": estocastico(cs),
        "stoch_rsi": stoch_rsi(closes),
        "roc": roc(closes),
        "momentum": momentum_ind(closes),
        "cci": cci(cs),
        "williams_r": williams_r(cs),
        "atr": atr(cs, 14),
        "bollinger": bollinger(closes),
        "keltner": keltner(cs),
        "donchian": donchian(cs),
        "vwap": vwap(cs),
        "obv": obv(cs),
        "mfi": mfi(cs),
        "ad_line": ad_line(cs),
        "cmf": cmf(cs),
        "volume_relativo": volume_relativo(cs),
        "volume_profile": volume_profile(cs),
    }


def _parse_timestamp_intradiario(raw: str, tz_padrao: str = "America/Sao_Paulo") -> tuple[str, str, str] | None:
    """Converte timestamp textual em `(timestamp_utc, timezone_str, timestamp_original)` preservando horário original."""
    s = (raw or "").strip()
    if not s:
        return None
    s_iso = s.replace(" ", "T")
    if s_iso.endswith("Z"):
        s_iso = s_iso[:-1] + "+00:00"
    dt = None
    for fmt in (None, "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
        try:
            dt = datetime.fromisoformat(s_iso) if fmt is None else datetime.strptime(s, fmt)
            break
        except ValueError:
            continue
    if dt is None:
        return None
    if dt.tzinfo is None:
        try:
            tz_obj = ZoneInfo(tz_padrao)
            dt = dt.replace(tzinfo=tz_obj)
            tz_name = tz_padrao
        except Exception:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=-3)))
            tz_name = tz_padrao
    else:
        tz_name = str(dt.tzinfo) if dt.tzinfo != timezone.utc else "UTC"
    dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"), tz_name, s


def agregar_candles_intradiarios(candles: list[dict], timeframe_destino: str = "5m") -> dict:
    """Agrega candles intradiários (ex.: 60 candles completos de 1m -> 12 candles de 5m)."""
    if timeframe_destino not in MINUTOS_TIMEFRAME:
        return {"ok": False, "erro": f"Timeframe intradiário inválido: {timeframe_destino}", "candles": []}
    step_min = MINUTOS_TIMEFRAME[timeframe_destino]
    if step_min == 1:
        return {"ok": True, "timeframe": "1m", "candles": validar_candles(candles)}

    buckets: dict[str, list[dict]] = {}
    for c in candles:
        ts_raw = c.get("timestamp_utc") or c.get("t") or ""
        parsed = _parse_timestamp_intradiario(ts_raw, c.get("timezone") or "UTC")
        if not parsed:
            continue
        ts_utc_str = parsed[0]
        dt_utc = datetime.strptime(ts_utc_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        total_min = dt_utc.hour * 60 + dt_utc.minute
        bucket_min = (total_min // step_min) * step_min
        dt_bucket = dt_utc.replace(hour=bucket_min // 60, minute=bucket_min % 60, second=0)
        chave = dt_bucket.strftime("%Y-%m-%dT%H:%M:%SZ")
        buckets.setdefault(chave, []).append({
            "t": c.get("timestamp_original") or c.get("t") or ts_utc_str,
            "timestamp_utc": ts_utc_str,
            "timezone": c.get("timezone") or parsed[1],
            "o": float(c["o"]), "h": float(c["h"]), "l": float(c["l"]), "c": float(c["c"]),
            "v": max(0.0, float(c.get("v") or 0.0)),
        })

    out = []
    for k, lst in sorted(buckets.items()):
        lst.sort(key=lambda x: x["timestamp_utc"])
        out.append({
            "t": lst[0]["t"],
            "timestamp_utc": k,
            "timestamp_original": lst[0]["t"],
            "timezone": lst[0]["timezone"],
            "o": lst[0]["o"],
            "h": max(x["h"] for x in lst),
            "l": min(x["l"] for x in lst),
            "c": lst[-1]["c"],
            "v": round(sum(x["v"] for x in lst), 4),
            "candles_origem": len(lst),
        })
    return {"ok": True, "timeframe": timeframe_destino, "candles": out}


def carregar_candles_intradiarios(
    ticker: str,
    timeframe: str = "1m",
    bolsa: str = "",
    d_ini: str = "",
    d_fim: str = "",
    db_path: str | None = None,
) -> list[dict]:
    """Carrega candles intradiários exclusivamente de `candles_intradiarios` (agrega 1m -> 5m..4h se necessário)."""
    tk = ticker.strip().upper()
    if timeframe not in TIMEFRAMES_INTRADIARIOS:
        return []

    def _query(tf: str) -> list[dict]:
        q = """
            SELECT timestamp_utc, timestamp_original, timezone, timeframe, bolsa,
                   abertura AS o, maxima AS h, minima AS l, fechamento AS c, volume AS v, fonte
            FROM candles_intradiarios
            WHERE UPPER(ticker) = ? AND timeframe = ?
        """
        params: list = [tk, tf]
        if bolsa:
            q += " AND UPPER(bolsa) = ?"
            params.append(bolsa.strip().upper())
        if d_ini:
            q += " AND substr(timestamp_utc, 1, 10) >= ?"
            params.append(d_ini[:10])
        if d_fim:
            q += " AND substr(timestamp_utc, 1, 10) <= ?"
            params.append(d_fim[:10])
        q += " ORDER BY timestamp_utc ASC"
        with conectar(db_path) as conn:
            rows = conn.execute(q, params).fetchall()
        return [
            {
                "t": r["timestamp_original"] or r["timestamp_utc"],
                "timestamp_utc": r["timestamp_utc"],
                "timestamp_original": r["timestamp_original"] or r["timestamp_utc"],
                "timezone": r["timezone"],
                "bolsa": r["bolsa"],
                "timeframe": r["timeframe"],
                "o": float(r["o"]), "h": float(r["h"]), "l": float(r["l"]), "c": float(r["c"]),
                "v": float(r["v"] or 0.0),
                "fonte": r["fonte"],
            }
            for r in rows
        ]

    diretos = _query(timeframe)
    if diretos or timeframe == "1m":
        return diretos
    base_1m = _query("1m")
    if not base_1m:
        return []
    agg = agregar_candles_intradiarios(base_1m, timeframe_destino=timeframe)
    return agg["candles"] if agg.get("ok") else []


def importar_csv_ohlcv(
    ticker: str,
    csv_texto: str,
    moeda: str = "BRL",
    timeframe: str = "1D",
    bolsa: str = "B3",
    tz_padrao: str = "America/Sao_Paulo",
    db_path: str | None = None,
) -> dict:
    """Importa séries OHLCV de CSV separando estritamente intradiário (`candles_intradiarios`) de diário (`precos_historicos`)."""
    tk = ticker.strip().upper()
    bolsa_u = (bolsa or "B3").strip().upper()
    tf = (timeframe or "1D").strip()
    reader = csv.DictReader(io.StringIO(csv_texto.strip()))
    now = agora_iso()
    raw_rows = list(reader)
    if not raw_rows:
        return {"ok": False, "erro": "CSV vazio ou sem cabeçalho válido."}

    # Detecta automaticamente se timestamps são intradiários (contém HH:MM)
    amostra_dt = (raw_rows[0].get("timestamp") or raw_rows[0].get("datetime") or raw_rows[0].get("data") or raw_rows[0].get("date") or raw_rows[0].get("Date") or "").strip()
    eh_intradiario = (tf in TIMEFRAMES_INTRADIARIOS) or (":" in amostra_dt and tf == "1D")
    if eh_intradiario and tf not in TIMEFRAMES_INTRADIARIOS:
        tf = "1m"

    if eh_intradiario:
        rows_intra = []
        vistos = set()
        for r in raw_rows:
            ts_raw = (r.get("timestamp") or r.get("datetime") or r.get("data") or r.get("date") or r.get("Date") or "").strip()
            tz_col = (r.get("timezone") or r.get("tz") or tz_padrao).strip() or tz_padrao
            parsed = _parse_timestamp_intradiario(ts_raw, tz_padrao=tz_col)
            if not parsed:
                continue
            ts_utc, tz_name, ts_orig = parsed
            try:
                o = float(r.get("abertura") or r.get("open") or r.get("Open") or 0)
                h = float(r.get("maxima") or r.get("high") or r.get("High") or 0)
                l = float(r.get("minima") or r.get("low") or r.get("Low") or 0)
                c = float(r.get("fechamento") or r.get("close") or r.get("Close") or 0)
                v = float(r.get("volume") or r.get("Volume") or 0)
            except ValueError:
                continue
            if c <= 0 or h < l:
                continue
            chave = (tk, bolsa_u, ts_utc, tf)
            if chave in vistos:
                continue
            vistos.add(chave)
            rows_intra.append((tk, bolsa_u, ts_utc, ts_orig, tz_name, tf, o, h, l, c, v, "CSV Importado", now))
        if not rows_intra:
            return {"ok": False, "erro": "Nenhuma linha OHLCV intradiária válida encontrada no CSV."}
        with conectar(db_path) as conn:
            conn.executemany(
                """
                INSERT INTO candles_intradiarios (
                    ticker, bolsa, timestamp_utc, timestamp_original, timezone, timeframe,
                    abertura, maxima, minima, fechamento, volume, fonte, atualizado_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker, bolsa, timestamp_utc, timeframe) DO UPDATE SET
                    timestamp_original = excluded.timestamp_original,
                    timezone = excluded.timezone,
                    abertura = excluded.abertura,
                    maxima = excluded.maxima,
                    minima = excluded.minima,
                    fechamento = excluded.fechamento,
                    volume = excluded.volume,
                    fonte = excluded.fonte,
                    atualizado_em = excluded.atualizado_em
                """,
                rows_intra,
            )
            total_armazenado = conn.execute(
                "SELECT COUNT(*) FROM candles_intradiarios WHERE ticker = ? AND bolsa = ? AND timeframe = ?",
                (tk, bolsa_u, tf),
            ).fetchone()[0]
        return {
            "ok": True,
            "ticker": tk,
            "bolsa": bolsa_u,
            "timeframe": tf,
            "tabela": "candles_intradiarios",
            "importados": len(rows_intra),
            "total_armazenado": int(total_armazenado),
        }

    rows = []
    for r in raw_rows:
        dt = (r.get("data") or r.get("date") or r.get("Date") or "").strip()[:10]
        if not dt:
            continue
        try:
            o = float(r.get("abertura") or r.get("open") or r.get("Open") or 0)
            h = float(r.get("maxima") or r.get("high") or r.get("High") or 0)
            l = float(r.get("minima") or r.get("low") or r.get("Low") or 0)
            c = float(r.get("fechamento") or r.get("close") or r.get("Close") or 0)
            v = float(r.get("volume") or r.get("Volume") or 0)
        except ValueError:
            continue
        if c <= 0 or h < l:
            continue
        rows.append((tk, dt, o, h, l, c, c, v, moeda.upper(), None, "CSV Importado", "OBSERVADO", now))
    if not rows:
        return {"ok": False, "erro": "Nenhuma linha OHLCV válida encontrada no CSV."}
    with conectar(db_path) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO precos_historicos (
                ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado,
                volume, moeda, taxa_cambial, fonte, status, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    return {"ok": True, "ticker": tk, "timeframe": "1D", "tabela": "precos_historicos", "importados": len(rows)}


def salvar_estudo_grafico(ticker: str, timeframe: str, nome: str, tipo: str, dados: dict, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO estudos_graficos (ticker, timeframe, nome, tipo, dados_json, criado_em) VALUES (?, ?, ?, ?, ?, ?)",
            (ticker.strip().upper(), timeframe, nome.strip(), tipo, json.dumps(dados, ensure_ascii=False), agora_iso()),
        )
    return {"ok": True, "id": cur.lastrowid}


def listar_estudos_graficos(ticker: str, db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        rows = conn.execute("SELECT * FROM estudos_graficos WHERE UPPER(ticker) = ? ORDER BY id DESC", (ticker.strip().upper(),)).fetchall()
    return [{**dict(r), "dados": json.loads(r["dados_json"] or "{}")} for r in rows]


def excluir_estudo_grafico(estudo_id: int, db_path: str | None = None) -> dict:
    with conectar(db_path) as conn:
        cur = conn.execute("DELETE FROM estudos_graficos WHERE id = ?", (int(estudo_id),))
    return {"ok": cur.rowcount > 0, "id": int(estudo_id)}
