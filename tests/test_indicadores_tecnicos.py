"""Testes dos 28+ Indicadores Técnicos, Séries Constantes, Candles Incompletos e Intradiário."""
import math, os, sys, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from tecnica import (
    calcular_pacote_tecnico, converter_heikin_ashi, agregar_timeframe,
    validar_candles, rsi, bollinger,
)


def _candles_osc(n=80):
    d0 = date(2025, 1, 2)
    out = []
    for i in range(n):
        c = 30.0 + 3.0 * math.sin(i * 0.25) + i * 0.05
        out.append({"t": (d0 + timedelta(days=i)).strftime("%Y-%m-%d"), "o": c - 0.3, "h": c + 0.6, "l": c - 0.6, "c": c, "v": 10000 + i * 100})
    return out


class TestIndicadoresTecnicosV3(unittest.TestCase):
    def test_pacote_completo_e_heikin_ashi(self):
        cs = _candles_osc(80)
        pac = calcular_pacote_tecnico(cs)
        self.assertEqual(pac["status"], "CALCULADO")
        for k in ("sma20", "ema21", "wma20", "macd", "adx_dmi", "ichimoku", "supertrend", "parabolic_sar", "rsi", "estocastico", "atr", "bollinger", "keltner", "donchian", "vwap", "obv", "mfi", "cmf", "volume_profile"):
            self.assertIn(k, pac)
        ha = converter_heikin_ashi(cs)
        self.assertEqual(len(ha), len(cs))

    def test_series_constantes_candles_incompletos_e_rejeicao_intradiario(self):
        const = [{"t": f"2025-01-{i+1:02d}", "o": 10.0, "h": 10.0, "l": 10.0, "c": 10.0, "v": 100.0} for i in range(30)]
        self.assertEqual(rsi([10.0] * 30, 14)[-1], 50.0)
        self.assertEqual(bollinger([10.0] * 30, 20)["largura_pct"][-1], 0.0)
        self.assertEqual(calcular_pacote_tecnico(const)["status"], "CALCULADO")

        # Candles incompletos filtrados sem crash
        sujos = const[:5] + [{"t": "2025-02-01", "o": None, "h": 10, "l": 9, "c": 10}, {"t": "2025-02-02", "o": 10, "h": 8, "l": 12, "c": 10}]
        self.assertEqual(len(validar_candles(sujos)), 5)

        # Jamais fabrica intradiario a partir de dados diarios!
        res_5m = agregar_timeframe(const, "5m")
        self.assertFalse(res_5m["ok"])
        self.assertEqual(res_5m["status"], "INDISPONIVEL")
