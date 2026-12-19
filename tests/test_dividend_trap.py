"""Testes do Detector de Dividend Trap (14 critérios adaptados por classe) — Carteirada V3.0."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from dividendos import detectar_dividend_trap


class TestDividendTrapV3(unittest.TestCase):
    def test_armadilha_classica_vs_banco_sem_fcf_industrial(self):
        trap = detectar_dividend_trap("TRAP3", classe="acao_br", setor="Varejo", dados_override={
            "dy_divulgado": 18.0, "dy_historico": 6.0, "queda_cotacao_12m_pct": -55.0,
            "payout_pct": 140.0, "lucro_negativo": False, "fcf": -100.0, "div_pagos": 200.0,
            "divida_cresceu": True, "ebit_caiu": True, "tem_extraordinario": True,
            "piotroski_pontos": 2, "piotroski_avaliados": 8, "anos_historico": 1,
        })
        self.assertEqual(trap["nivel_risco"], "ALTO_RISCO")
        self.assertGreaterEqual(len(trap["evidencias_risco"]), 5)
        self.assertLess(trap["dy_recorrente_estimado"], trap["dy_divulgado"])

        # Banco NAO deve receber alerta de FCF industrial
        bco = detectar_dividend_trap("ITUB4", classe="acao_br", setor="Bancos", dados_override={
            "dy_divulgado": 7.5, "dy_historico": 7.0, "queda_cotacao_12m_pct": 5.0,
            "payout_pct": 45.0, "lucro_negativo": False, "fcf": -10.0, "div_pagos": 50.0,
            "divida_cresceu": True, "ebit_caiu": False, "tem_extraordinario": False,
            "piotroski_pontos": 6, "piotroski_avaliados": 8, "anos_historico": 5,
        })
        self.assertEqual(bco["classe_adaptada"], "BANCO_SEGURADORA")
        self.assertEqual(bco["nivel_risco"], "BAIXO_RISCO_OBSERVADO")
