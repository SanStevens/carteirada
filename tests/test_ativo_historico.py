import os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.setdefault("CARTEIRADA_DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))
import ativo_historico as H


def tv_falso(ticker, colunas):
    """Resposta no formato do scanner: listas do mais recente para o mais antigo."""
    if "fiscal_period_fy_h" not in colunas:
        return [5e9, 1.1, 1_000_000, 20.0]  # market cap, vol rel, volume médio, fechamento
    dados = {
        "fiscal_period_fy_h": [2025, 2024, 2023],
        "total_revenue_fy_h": [1200.0, 1000.0, 800.0],
        "net_income_fy_h": [120.0, 100.0, -50.0],
        "gross_profit_fy_h": [600.0, 500.0, 400.0],
        "ebitda_fy_h": [300.0, 250.0, 100.0],
        "total_debt_fy_h": [600.0, 500.0, 500.0],
        "free_cash_flow_fy_h": [90.0, 80.0, -10.0],
        "total_assets_fy_h": [2400.0, 2000.0, 1800.0],
        "earnings_per_share_diluted_fy_h": [2.0, 1.0, -0.5],
        "earnings_per_share_basic_fy_h": [2.0, 1.0, -0.5],
        "dps_common_stock_prim_issue_fy_h": [1.0, 0.5, 0.0],
        "total_revenue_fq_h": [310.0, 300.0, 295.0, 290.0, 280.0],
        "net_income_fq_h": [31.0, 30.0, 29.0, 28.0, 27.0],
        "fiscal_period_current": "2026-Q3",
    }
    return [dados.get(c) for c in colunas]


PRECOS = {
    "ok": True,
    "t": ["2023-12-28", "2024-06-03", "2024-12-30", "2025-06-02", "2025-12-30", "2026-03-02"],
    "c": [10.0, 15.0, 20.0, 18.0, 25.0, 26.0],
    "a": [9.0, 14.0, 19.0, 17.5, 25.0, 26.0],
    "proventos": [["2024-04-10", 0.4], ["2024-10-10", 0.6], ["2025-04-10", 1.25], ["2026-02-10", 0.3]],
    "desdobramentos": [],
    "fonte": "teste",
}


class TestHistorico(unittest.TestCase):
    def setUp(self):
        H._garantir_tabela()
        with H.conectar() as c:
            c.execute("DELETE FROM ativo_cache")
        self.p1 = mock.patch.object(H, "_tv_scan", side_effect=tv_falso)
        self.p2 = mock.patch.object(H, "baixar_precos", return_value=dict(PRECOS))
        mock.patch("bolsa_ajuste.precos_para_pagina", return_value=None).start()  # isola da memória local da bolsa
        mock.patch.object(H, "_proventos_memoria", return_value=[]).start()
        self.p1.start(); self.p2.start()

    def tearDown(self):
        mock.patch.stopall()

    def test_anos_em_ordem_e_indicadores_calculados(self):
        h = H.historico_ativo("TEST3")
        self.assertTrue(h["ok"])
        self.assertEqual([a["ano"] for a in h["anos"]], [2023, 2024, 2025])
        a25 = h["anos"][-1]
        self.assertEqual(a25["margem_liquida"], 10.0)
        self.assertEqual(a25["margem_bruta"], 50.0)
        self.assertEqual(a25["preco_fim"], 25.0)
        self.assertEqual(a25["pl"], 12.5)          # 25 / 2,00
        self.assertEqual(a25["payout"], 50.0)      # 1,00 / 2,00
        self.assertEqual(a25["div_ebitda"], 2.0)   # 600 / 300
        self.assertEqual(a25["dy"], 5.0)           # 1,25 / 25
        self.assertEqual(a25["cresc_lucro"], 20.0)

    def test_crescimento_sobre_prejuizo_fica_vazio(self):
        h = H.historico_ativo("TEST3")
        a24 = h["anos"][1]
        self.assertIsNone(a24["cresc_lucro"])      # 2023 teve prejuízo
        self.assertEqual(a24["cresc_receita"], 25.0)
        self.assertIsNone(h["anos"][0]["pl"])      # LPA negativo não gera P/L

    def test_dividendos_por_ano_e_meses(self):
        h = H.historico_ativo("TEST3")
        dy = {d["ano"]: d for d in h["dy_anos"]}
        self.assertAlmostEqual(dy[2024]["valor"], 1.0)
        self.assertEqual(dy[2024]["dy"], 5.0)     # 1,00 / 20
        self.assertTrue(dy[2026]["parcial"])
        self.assertEqual(h["meses_pagamento"][3], 2)  # abril em 2024 e 2025
        self.assertEqual(h["meses_pagamento"][9], 1)

    def test_trimestres_rotulados_do_mais_antigo_ao_recente(self):
        h = H.historico_ativo("TEST3")
        self.assertEqual([t["rotulo"] for t in h["trimestres"]], ["3T25", "4T25", "1T26", "2T26", "3T26"])
        self.assertEqual(h["trimestres"][-1]["receita"], 310.0)

    def test_cache_evita_novo_download(self):
        H.historico_ativo("TEST3")
        H.historico_ativo("TEST3")
        self.assertEqual(H.baixar_precos.call_count, 1)

    def test_ticker_invalido(self):
        self.assertFalse(H.historico_ativo("PETR4;DROP")["ok"])


class TestRotulos(unittest.TestCase):
    def test_virada_de_ano(self):
        self.assertEqual(H._rotulos_trimestre("2026-Q1", 3), ["1T26", "4T25", "3T25"])

    def test_formato_inesperado(self):
        self.assertEqual(H._rotulos_trimestre(None, 2), ["T-0", "T-1"])


class TestCagr(unittest.TestCase):
    def test_cagr_5_anos(self):
        serie = [(2020, 100.0), (2021, 110.0), (2022, 120.0), (2023, 130.0), (2024, 140.0), (2025, 161.05)]
        self.assertAlmostEqual(H._cagr(serie, 5), 10.0, places=1)

    def test_cagr_com_base_negativa(self):
        self.assertIsNone(H._cagr([(2020, -5.0), (2025, 10.0)], 5))


class TestEstrategiasDoAtivo(unittest.TestCase):
    def setUp(self):
        H._garantir_tabela()
        mock.patch.object(H, "_tv_scan", side_effect=tv_falso).start()
        mock.patch.object(H, "baixar_precos", return_value=dict(PRECOS)).start()
        mock.patch("bolsa_ajuste.precos_para_pagina", return_value=None).start()
        mock.patch.object(H, "_proventos_memoria", return_value=[]).start()
        mock.patch.object(H, "_base_magic_formula", return_value=[]).start()
        self.meta = {"ticker": "TEST3", "pl": 12.0, "pvp": 1.2, "roe": 18.0, "roic": 16.0, "margem_liquida": 11.0, "div_pl": 0.5, "dy_pct": 4.0}

    def tearDown(self):
        mock.patch.stopall()

    def test_vereditos_validos_e_alocacao_separada(self):
        with mock.patch("backtest._carregar_meta_ativo", return_value=dict(self.meta)):
            r = H.estrategias_do_ativo("TEST3")
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["estrategias"]), 24)
        validos = {"aprova", "reprova", "ranking", "sem_dados", "alocacao"}
        self.assertTrue(all(x["veredito"] in validos for x in r["estrategias"]))
        aloc = {x["id"] for x in r["estrategias"] if x["veredito"] == "alocacao"}
        self.assertEqual(aloc, H.ESTRATEGIAS_ALOCACAO)
        self.assertEqual(r["aprovam"], sum(1 for x in r["estrategias"] if x["veredito"] == "aprova"))

    def test_magic_formula_usa_posicao_no_mercado(self):
        """Sozinha ela seria sempre a 1ª do ranking; com 25 ações melhores, tem que reprovar."""
        melhores = [[f"M{i:02d}3", "industria", 90.0 - i, 90.0 - i] for i in range(25)]
        meta = {"ticker": "TEST3", "ebit_ev": 5.0, "roic": 5.0, "setor_id": "varejo"}
        with mock.patch.object(H, "_base_magic_formula", return_value=melhores), \
             mock.patch("backtest._carregar_meta_ativo", return_value=dict(meta)):
            r = H.estrategias_do_ativo("TEST3")
        mf = next(x for x in r["estrategias"] if x["id"] == "magic_formula")
        self.assertEqual(mf["veredito"], "reprova")
        self.assertIn("26º de 26", mf["motivo"])


class TestPosicaoMagic(unittest.TestCase):
    def test_posicao_contra_o_mercado(self):
        base = [["AAA3", "industria", 20.0, 30.0], ["BBB3", "industria", 5.0, 5.0], ["CCC3", "bancos", 50.0, 50.0]]
        with mock.patch.object(H, "_base_magic_formula", return_value=base):
            pos = H._posicao_magic_formula("TEST3", {"ebit_ev": 10.0, "roic": 10.0, "setor_id": "varejo"})
        self.assertEqual(pos, (2, 3))  # banco fica fora; TEST3 entre AAA3 e BBB3

    def test_setor_excluido(self):
        with mock.patch.object(H, "_base_magic_formula", return_value=[]):
            self.assertIsNone(H._posicao_magic_formula("ITUB4", {"ebit_ev": 10.0, "roic": 10.0, "setor_id": "bancos"}))


if __name__ == "__main__":
    unittest.main()
