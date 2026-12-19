"""Testes do Reconhecimento Quantitativo de Padrões Gráficos sem Look-Ahead — Carteirada V3.0."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from padroes import detectar_padroes


class TestPadroesGraficosV3(unittest.TestCase):
    def test_engolfo_doji_gap_e_confirmacao_sem_look_ahead(self):
        cs = [
            {"t": "2025-01-02", "o": 20.0, "h": 21.0, "l": 19.0, "c": 20.05, "v": 1000},  # Doji
            {"t": "2025-01-03", "o": 20.5, "h": 20.6, "l": 19.2, "c": 19.5, "v": 1000},   # Baixa
            {"t": "2025-01-06", "o": 19.4, "h": 21.2, "l": 19.3, "c": 21.0, "v": 2000},   # Engolfo de Alta
            {"t": "2025-01-07", "o": 22.0, "h": 22.5, "l": 21.8, "c": 22.4, "v": 2000},   # Gap de Alta
            {"t": "2025-01-08", "o": 22.4, "h": 23.0, "l": 22.2, "c": 22.9, "v": 2000},
        ]
        res = detectar_padroes(cs)
        self.assertEqual(res["status"], "CALCULADO")
        nomes = {o["padrao"] for o in res["ocorrencias"]}
        self.assertIn("Doji", nomes)
        self.assertIn("Engolfo de Alta", nomes)
        self.assertIn("Gap de Alta", nomes)
        for o in res["ocorrencias"]:
            self.assertGreaterEqual(o["data_confirmacao"], o["data_formacao"])
