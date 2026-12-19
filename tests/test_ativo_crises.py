import os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.setdefault("CARTEIRADA_DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))
import ativo_crises as A


def semanal(inicio, precos):
    return [(inicio + timedelta(weeks=i), p) for i, p in enumerate(precos)]


class TestComportamentoCrise(unittest.TestCase):
    def test_queda_fundo_e_recuperacao(self):
        s = semanal(date(2019, 1, 7), [100] * 60 + [80, 60, 50, 70, 90, 101, 110])
        ini = s[59][0]
        r = A._comportamento(s, ini, ini + timedelta(weeks=3))
        self.assertEqual(r["queda_max_pct"], -50.0)
        self.assertEqual(r["data_fundo"], s[62][0].isoformat())
        self.assertTrue(r["recuperou"])
        self.assertEqual(r["data_recuperacao"], s[65][0].isoformat())
        self.assertAlmostEqual(r["desde_inicio_ate_hoje_pct"], 10.0)

    def test_sem_recuperacao(self):
        s = semanal(date(2019, 1, 7), [100] * 10 + [70, 60, 65, 66])
        r = A._comportamento(s, s[9][0], s[11][0])
        self.assertFalse(r["recuperou"])
        self.assertIsNone(r["meses_ate_recuperar"])

    def test_nao_caiu(self):
        s = semanal(date(2019, 1, 7), [100] * 10 + [105, 110, 120])
        r = A._comportamento(s, s[9][0], s[11][0])
        self.assertEqual(r["queda_max_pct"], 0.0)
        self.assertTrue(r["recuperou"])
        self.assertIn("Não ficou abaixo", A._leitura(r, None))

    def test_ativo_ainda_nao_existia(self):
        s = semanal(date(2010, 1, 4), [10] * 30)
        self.assertIsNone(A._comportamento(s, date(2008, 9, 15), date(2008, 10, 27)))

    def test_leitura_usa_virgula_e_prazo(self):
        a = {"queda_max_pct": -30.5, "recuperou": True, "meses_ate_recuperar": 26.0}
        txt = A._leitura(a, {"queda_max_pct": -10.0})
        self.assertIn("-30,5%", txt)
        self.assertIn("2 anos e 2 meses", txt)


if __name__ == "__main__":
    unittest.main()
