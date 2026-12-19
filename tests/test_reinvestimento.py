"""Testes do Simulador de Reinvestimento de Dividendos — Carteirada V3.0."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dividendos import simular_reinvestimento


class TestReinvestimentoV3(unittest.TestCase):
    def test_reinvestimento_integral_supera_sem_reinvestimento(self):
        res = simular_reinvestimento({
            "capital_inicial": 10000, "preco_inicial": 20, "aporte_mensal": 500,
            "dy_anual_pct": 8.0, "reinvestimento_pct": 50.0, "prazo_anos": 10,
        })
        self.assertEqual(res["tipo"], "SIMULACAO_HIPOTETICA")
        s0 = res["cenarios"]["sem_reinvestimento"]["resumo_final"]["patrimonio_nominal"]
        s50 = res["cenarios"]["reinvestimento_parcial"]["resumo_final"]["patrimonio_nominal"]
        s100 = res["cenarios"]["reinvestimento_integral"]["resumo_final"]["patrimonio_nominal"]
        sap = res["cenarios"]["reinvestimento_com_aportes"]["resumo_final"]["patrimonio_nominal"]
        self.assertGreater(s50, s0)
        self.assertGreater(s100, s50)
        self.assertGreater(sap, s100)
