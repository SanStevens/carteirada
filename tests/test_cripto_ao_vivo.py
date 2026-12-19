import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import cripto_ao_vivo as c


class TestCriptoAoVivo(unittest.TestCase):
    def setUp(self):
        c._PARES.update({"quando": 9e18, "bases": {"BTC", "ETH", "SOL"}})
        c._VELAS.clear()

    def test_reconhece_cripto_sem_confundir_com_b3(self):
        self.assertTrue(c.eh_cripto("btc"))
        self.assertTrue(c.eh_cripto("ETHBRL"))
        self.assertFalse(c.eh_cripto("PETR4"))
        self.assertFalse(c.eh_cripto("XYZ"))

    def test_snapshot_tem_delta_exato_e_lado_da_corretora(self):
        ini = c._inicio_dia_ms()
        # vela: [abertura_ms, o, h, l, c, volume, fecha_ms, financeiro, negócios, volume comprador agressor, ...]
        velas = [[ini, "100", "101", "99", "100.5", "2.0", 0, "200", 10, "1.5", "150", "0"],
                 [ini + 60_000, "100.5", "102", "100", "101", "1.0", 0, "101", 4, "0.25", "25", "0"]]
        trades = [{"id": 1, "price": "101", "qty": "0.1", "time": ini + 61_000, "isBuyerMaker": True},
                  {"id": 2, "price": "101.5", "qty": "0.2", "time": ini + 62_000, "isBuyerMaker": False}]
        livro = {"bids": [["101", "3"]], "asks": [["102", "1"]]}

        def falso(caminho, timeout=8):
            if caminho.startswith("klines"):
                return velas if f"startTime={ini}&" in caminho else velas[-1:]
            return trades if caminho.startswith("trades") else livro

        with mock.patch.object(c, "_get", side_effect=falso):
            s = c.snapshot("BTC", minutos=1)
            s5 = c.snapshot("BTC", minutos=5)
        self.assertTrue(s["ok"] and s["cripto"])
        self.assertEqual([x["saldo"] for x in s["candles"]], [1.0, -0.5])  # 2×1,5−2 e 2×0,25−1
        self.assertEqual(len(s5["candles"]), 1)
        self.assertAlmostEqual(s5["candles"][0]["saldo"], 0.5)
        self.assertEqual([n["lado"] for n in s["negocios"]], [1, -1])  # mais recente primeiro; isBuyerMaker = venda agressora
        r = s["resumo"]
        self.assertEqual((r["abertura"], r["maxima"], r["minima"], r["ultimo"]), (100.0, 102.0, 99.0, 101.5))
        self.assertAlmostEqual(r["agressao_compra"], 1.75)
        self.assertAlmostEqual(r["agressao_venda"], 1.25)
        self.assertEqual(r["variacao_pct"], 1.5)
        self.assertEqual(s["livro"]["spread"], 1.0)
        self.assertEqual(s["livro"]["desequilibrio_pct"], 50.0)

    def test_falha_da_binance_vira_mensagem(self):
        with mock.patch.object(c, "_get", side_effect=OSError("rede")):
            s = c.snapshot("BTC")
        self.assertFalse(s["ok"])
        self.assertIn("Binance", s["erro"])


if __name__ == "__main__":
    unittest.main()
