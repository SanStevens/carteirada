"""Testes do Radar de Oportunidades de Dividendos e Fórmulas — Carteirada V3.0."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db
from dividendos import calcular_metricas_dividendos, radar_dividendos, salvar_filtro_dividendos


class TestRadarDividendosV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_rad_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_formulas_payout_negativo_fcf_negativo_bazin_configuravel(self):
        m = calcular_metricas_dividendos(
            dpa_12m=1.20, preco_atual=15.0, custo_aquisicao=12.0,
            dividendos_totais=100.0, lucro_liquido=-50.0, fcf=-20.0,
            dpa_inicial=0.80, dpa_final=1.20, anos_cagr=4, taxa_bazin=0.08,
        )
        self.assertEqual(m["dy_pct"], 8.0)
        self.assertEqual(m["yoc_pct"], 10.0)
        self.assertIsNone(m["payout_pct"])
        self.assertEqual(m["payout_status"], "LUCRO_NEGATIVO_OU_NULO")
        self.assertIsNone(m["cash_payout_pct"])
        self.assertEqual(m["cash_payout_status"], "FCF_NEGATIVO_OU_NULO")
        self.assertEqual(m["preco_teto_bazin"], 15.0)

    def test_filtros_combinaveis_e_salvar_filtro(self):
        db = self._tmp_db()
        uni = [
            {"ticker": "TAEE11", "nome": "Taesa", "setor_nome": "Energia", "preco": 35.0, "dy_12m": 9.5, "payout": 75.0, "roe": 18.0, "fcf": 100.0, "margem_bazin_pct": 25.0, "piotroski": 7},
            {"ticker": "RUIM3", "nome": "Ruim", "setor_nome": "Varejo", "preco": 10.0, "dy_12m": 2.0, "payout": 150.0, "roe": 3.0, "fcf": -50.0, "margem_bazin_pct": -40.0, "piotroski": 2},
        ]
        res = radar_dividendos(ranking="dy_12m", filtros={"dy_min": 6.0, "payout_max": 90.0, "fcf_positivo": True, "piotroski_min": 5}, universo_override=uni, db_path=db)
        self.assertEqual(res["total_filtrados"], 1)
        self.assertEqual(res["itens"][0]["ticker"], "TAEE11")
        sf = salvar_filtro_dividendos("Meus Dividendos", {"dy_min": 6.0}, db_path=db)
        self.assertTrue(sf["ok"])
