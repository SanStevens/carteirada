import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from ativo_manchete import gerar_manchete


def rx(cot=None, ind=None, setor=None, payout=None):
    return {"ticker": "TEST3", "cotacao_atual": cot or {}, "indicadores_atuais": ind or {},
            "comparacao_setorial_e_concorrentes": {"comparativo_setorial": setor or {}},
            "dividendos": {"serie_historica": [{"payout_pct": payout}] if payout is not None else []}}


class TestManchete(unittest.TestCase):
    def test_preco_alta_lucro_queda_tem_prioridade(self):
        m = gerar_manchete(rx({"perf_1a": 39.6}, {"cresc_lucro_yoy": -37, "dy_pct": 12}, {"dy_pct": {"mediana_setor": 3}}))
        self.assertEqual(m["titulo"], "Preço em alta, lucro em queda")
        self.assertEqual(m["tom"], "alerta")
        self.assertIn("39,6%", m["texto"])
        self.assertTrue(any("Dividendo" in t for t in m["tambem"]))

    def test_dividendo_com_payout_acima_de_100(self):
        m = gerar_manchete(rx({}, {"dy_pct": 14}, {"dy_pct": {"mediana_setor": 4}}, payout=130))
        self.assertTrue(m["titulo"].startswith("Dividendo 4×"))
        self.assertEqual(m["tom"], "alerta")
        self.assertIn("paga mais do que lucra", m["texto"])

    def test_perto_da_minima(self):
        m = gerar_manchete(rx({"preco": 10.2, "minima_52s": 10, "maxima_52s": 20}))
        self.assertEqual(m["titulo"], "Perto da mínima do ano")

    def test_banco_nao_recebe_alerta_de_divida(self):
        d = rx({}, {"div_pl": 6})
        self.assertTrue(gerar_manchete(d)["ok"])
        d["visao_geral"] = {"setor": "Financeiro", "subsetor": "Banks"}
        self.assertFalse(gerar_manchete(d)["ok"])

    def test_prejuizo(self):
        self.assertEqual(gerar_manchete(rx({}, {"cresc_lucro_yoy": -103}))["titulo"], "Lucro virou prejuízo")

    def test_sem_dados_nao_inventa(self):
        self.assertFalse(gerar_manchete(rx())["ok"])

    def test_metricas_no_formato_da_tela(self):
        m = gerar_manchete(rx({"perf_1a": -20}, {"cresc_lucro_yoy": 25}))
        self.assertEqual(m["titulo"], "Preço em queda, lucro em alta")
        self.assertEqual(m["metricas"][0], {"rotulo": "12 meses", "valor": "−20,0%"})


if __name__ == "__main__":
    unittest.main()
