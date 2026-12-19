import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import opcoes as o


def linha_cotahist(tk, tpmerc, nomres, isin, ult, strike=0.0, venc="99991231", neg=1, data="20261217"):
    l = [" "] * 245
    def put(i, j, v):
        v = str(v)
        l[i:j] = list(v.ljust(j - i)[: j - i]) if not v.isdigit() else list(v.rjust(j - i, "0"))
    put(0, 2, "01"); put(2, 10, data); put(12, 24, tk); put(24, 27, tpmerc); put(27, 39, nomres)
    put(108, 121, str(int(round(ult * 100)))); put(147, 152, str(neg)); put(152, 170, "100"); put(170, 188, "1000")
    put(188, 201, str(int(round(strike * 100)))); put(202, 210, venc); put(230, 242, isin)
    return "".join(l)


class TestBlackScholes(unittest.TestCase):
    # referência clássica: S=K=100, T=1, r=5%, vol=20% → call 10,4506; put 5,5735; delta 0,6368; gama 0,01876; vega 37,52
    def test_preco_e_gregas_de_referencia(self):
        self.assertAlmostEqual(o.preco_bs("C", 100, 100, 1, 0.05, 0.2), 10.4506, places=3)
        self.assertAlmostEqual(o.preco_bs("P", 100, 100, 1, 0.05, 0.2), 5.5735, places=3)
        g = o.gregas("C", 100, 100, 1, 0.05, 0.2)
        self.assertAlmostEqual(g["delta"], 0.6368, places=3)
        self.assertAlmostEqual(g["gamma"], 0.01876, places=4)
        self.assertAlmostEqual(g["vega"], 0.3752, places=3)          # por 1 ponto de vol
        self.assertAlmostEqual(g["theta"], -6.414 / 252, places=4)  # por pregão
        self.assertAlmostEqual(o.gregas("P", 100, 100, 1, 0.05, 0.2)["delta"], 0.6368 - 1, places=3)

    def test_gregas_secundarias_batem_com_diferenca_finita(self):
        S, K, T, r, v = 40.0, 42.0, 0.1, 0.12, 0.35
        g = o.gregas("C", S, K, T, r, v)
        h = 1e-4
        vanna = (o.gregas("C", S, K, T, r, v + h)["delta"] - o.gregas("C", S, K, T, r, v - h)["delta"]) / (2 * h) / 100
        vomma = (o.gregas("C", S, K, T, r, v + h)["vega"] - o.gregas("C", S, K, T, r, v - h)["vega"]) / (2 * h) / 100
        charm = (o.gregas("C", S, K, T - 1 / 252, r, v)["delta"] - g["delta"])  # mudança do delta em um pregão
        self.assertAlmostEqual(g["vanna"], vanna, places=5)
        self.assertAlmostEqual(g["vomma"], vomma, places=6)
        self.assertAlmostEqual(g["charm"], charm, places=3)

    def test_vol_implicita_recupera_a_vol_e_recusa_preco_impossivel(self):
        p = o.preco_bs("P", 30, 32, 0.25, 0.13, 0.41)
        self.assertAlmostEqual(o.vol_implicita("P", p, 30, 32, 0.25, 0.13), 0.41, places=4)
        self.assertIsNone(o.vol_implicita("C", 0.5, 50, 40, 0.1, 0.1))  # abaixo do intrínseco

    def test_calendario_b3(self):
        self.assertFalse(o.dia_util(date(2026, 12, 25)))
        self.assertFalse(o.dia_util(date(2026, 2, 17)))   # carnaval 2026
        self.assertFalse(o.dia_util(date(2026, 11, 20)))  # Consciência Negra
        self.assertEqual(o.dias_uteis(date(2026, 12, 18), date(2026, 12, 23)), 3)
        self.assertEqual(o.dias_uteis(date(2026, 12, 23), date(2026, 12, 30)), 3)  # 24, 25 e 26/27 fora


class TestCadeia(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": os.path.join(self.tmp.name, "p.db"),
                                                "CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_le_cotahist_e_monta_exposicao(self):
        S, r, T = 100.0, o.math.log(1.1375), o.dias_uteis(date(2026, 12, 17), date(2027, 1, 15)) / 252
        isin = "BRXXXXACNPR0"
        txt = "\n".join([
            "00COTAHIST.2026BOVESPA 20261217" + " " * 214,
            linha_cotahist("XXXX4", "010", "XXXX", isin, S),
            linha_cotahist("XXXXA100", "070", "XXXX", isin, round(o.preco_bs("C", S, 100, T, r, 0.3), 2), 100, "20270115", 10),
            linha_cotahist("XXXXA110", "070", "XXXX", isin, round(o.preco_bs("C", S, 110, T, r, 0.3), 2), 110, "20270115", 5),
            linha_cotahist("XXXXM90", "080", "XXXXE", isin, round(o.preco_bs("P", S, 90, T, r, 0.3), 2), 90, "20270115", 8),
            linha_cotahist("XXXXM100", "080", "XXXXE", isin, 0.0, 100, "20270115", 0),
        ])
        dt, series, bases = o.ler_cotahist(txt)
        self.assertEqual(dt, 20261217)
        self.assertEqual([(s["tipo"], s["estilo"], s["strike"]) for s in series], [("C", "A", 100), ("C", "A", 110), ("P", "E", 90), ("P", "E", 100)])
        self.assertEqual(bases, [(20261217, isin, "XXXX4", 100.0)])
        pos = o.ler_posicoes("RptDt;TckrSymb;ISIN;Asst;XprtnCd;SgmtNm;OpnIntrst;VartnOpnIntrst;DstrbtnId;CvrdQty;TtlBlckdPos;UcvrdQty;TtlPos;BrrwrQty;LndrQty;CurQty;FwdPric\n"
                             "2026-12-17;XXXXA100;I;XXXX;;EQUITY CALL;;;1;300;0;700;1000;1;1;;\n"
                             "2026-12-17;XXXXM90;I;XXXX;;EQUITY PUT;;;1;0;0;4000;4000;1;1;;\n"
                             "2026-12-17;XXXX4T;I;XXXX;;EQUITY FORWARD;2;;;;;;;;;400;10\n")
        self.assertEqual(pos, [(20261217, "XXXXA100", "XXXX", 1000, 300, 700, 0), (20261217, "XXXXM90", "XXXX", 4000, 0, 4000, 0)])
        with o._conectar() as c:
            c.executemany("INSERT INTO opcoes_serie VALUES (:data,:ticker,:isin_base,:tipo,:estilo,:strike,:venc,:abertura,:maxima,:minima,:medio,:ultimo,:negocios,:quantidade,:volume)", series)
            c.executemany("INSERT INTO opcoes_base VALUES (?,?,?,?)", bases)
            c.executemany("INSERT INTO opcoes_posicao VALUES (?,?,?,?,?,?,?)", pos)
            c.execute("INSERT INTO opcoes_arquivo VALUES (20261217,'cadeia',4,'x')")
        with mock.patch.object(o, "_selic", return_value=13.75):
            d = o.cadeia("XXXX4", ao_vivo=False, hoje=date(2026, 12, 17))
        self.assertTrue(d["ok"])
        lin = {l["strike"]: l for l in d["linhas"]}
        self.assertAlmostEqual(lin[100]["C"]["iv_pct"], 30.0, delta=0.3)
        self.assertEqual(lin[100]["P"]["iv_origem"], "interpolada")  # sem negócio: usa o sorriso
        self.assertEqual(lin[100]["C"]["estilo"], "A")
        x = d["exposicao"]
        self.assertEqual(x["call_wall"], 100)
        self.assertEqual(x["put_wall"], 90)
        self.assertAlmostEqual(x["pcr_oi"], 4.0)
        self.assertAlmostEqual(x["calls_cobertas_pct"], 30.0)
        self.assertEqual(x["max_pain"], 90)  # 4000 puts em 90 pesam mais que 1000 calls em 100
        g100 = next(p for p in x["por_strike"] if p["strike"] == 100)
        self.assertGreater(g100["gex"], 0)  # call soma
        g90 = next(p for p in x["por_strike"] if p["strike"] == 90)
        self.assertLess(g90["gex"], 0)      # put subtrai


if __name__ == "__main__":
    unittest.main()
