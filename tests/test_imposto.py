import os
import sys
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import imposto as ir

TIPOS = {"PETR4": "acao", "VALE3": "acao", "BOVA11": "etf", "MXRF11": "fii", "TAEE11": "unit"}


def fake_classificar(tk):
    t = TIPOS.get(tk, "acao")
    return {"ticker": tk, "tipo": t, "categoria": "fii" if t == "fii" else "comum", "isencao_20k": t == "acao"}


def mv(tk, data, tipo, q, preco):
    return {"id": 0, "ticker": tk, "data": data, "tipo": tipo, "quantidade": q, "preco_unitario": preco, "valor_total": q * preco}


class TestImposto(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.object(ir, "classificar", side_effect=fake_classificar)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def apurar(self, movs, ano=2026):
        return {m["mes"]: m for m in ir.apurar(ano, movs, hoje=date(2026, 12, 18))["meses"]}

    def test_isencao_ate_20_mil_e_imposto_acima(self):
        movs = [mv("PETR4", "2026-01-05", "compra", 1000, 30), mv("PETR4", "2026-02-10", "venda", 500, 36),  # vende 18 mil: isento
                mv("PETR4", "2026-03-10", "venda", 500, 42)]                                                  # vende 21 mil: tributa
        m = self.apurar(movs)
        self.assertTrue(m["2026-02"]["isento_20k"])
        self.assertEqual(m["2026-02"]["ganho_isento_acoes"], 3000.0)
        self.assertIsNone(m["2026-02"]["darf"])
        self.assertEqual(m["2026-03"]["categorias"]["comum"]["base"], 6000.0)
        self.assertEqual(m["2026-03"]["ir_bruto"], 900.0)
        self.assertAlmostEqual(m["2026-03"]["irrf"]["swing"], 1.05)    # 0,005% de 21 mil
        self.assertEqual(m["2026-03"]["darf"]["valor"], 898.95)
        self.assertEqual(m["2026-03"]["darf"]["vencimento"], "2026-04-30")
        self.assertEqual(m["2026-03"]["darf"]["codigo"], "6015")

    def test_prejuizo_compensa_e_etf_nao_tem_isencao(self):
        movs = [mv("BOVA11", "2026-01-05", "compra", 100, 120), mv("BOVA11", "2026-01-20", "venda", 100, 100),  # −2.000
                mv("BOVA11", "2026-02-02", "compra", 100, 100), mv("BOVA11", "2026-02-20", "venda", 100, 130)]  # +3.000 em venda de 13 mil
        m = self.apurar(movs)
        self.assertEqual(m["2026-01"]["categorias"]["comum"]["prejuizo_a_compensar"], 2000.0)
        c = m["2026-02"]["categorias"]["comum"]
        self.assertFalse(m["2026-02"]["isento_20k"])      # ETF não entra na isenção
        self.assertEqual((c["compensado"], c["base"], c["imposto"]), (2000.0, 1000.0, 150.0))

    def test_day_trade_fii_e_darf_minimo(self):
        movs = [mv("VALE3", "2026-04-07", "compra", 100, 50), mv("VALE3", "2026-04-07", "venda", 100, 52),   # day trade +200
                mv("MXRF11", "2026-05-04", "compra", 100, 10), mv("MXRF11", "2026-05-25", "venda", 100, 10.3),  # FII +30 → IR 6 (< R$ 10)
                mv("MXRF11", "2026-06-01", "compra", 100, 10), mv("MXRF11", "2026-06-20", "venda", 100, 10.3)]  # mais 6 → DARF de 12
        m = self.apurar(movs)
        dt = m["2026-04"]["categorias"]["day_trade"]
        self.assertEqual((dt["base"], dt["imposto"]), (200.0, 40.0))
        self.assertEqual(m["2026-04"]["irrf"]["day_trade"], 2.0)       # 1% do resultado do dia
        self.assertEqual(m["2026-04"]["darf"]["valor"], 38.0)
        self.assertIsNone(m["2026-05"]["darf"])
        self.assertEqual(m["2026-05"]["acumulado_para_proximo"], 6.0)
        self.assertEqual(m["2026-06"]["darf"]["valor"], 12.0)
        self.assertEqual(m["2026-06"]["darf"]["inclui_meses_anteriores"], 6.0)

    def test_desdobramento_mantem_custo_e_unit_sem_isencao(self):
        movs = [mv("TAEE11", "2026-01-05", "compra", 100, 40), {**mv("TAEE11", "2026-02-02", "desdobramento", 2, 0), "valor_total": 0},
                mv("TAEE11", "2026-03-03", "venda", 200, 21)]  # custo 4.000 vira 200 a 20; vende a 21: +200, venda de 4.200
        m = self.apurar(movs)
        self.assertFalse(m["2026-03"]["isento_20k"])
        self.assertEqual(m["2026-03"]["categorias"]["comum"]["base"], 200.0)
        self.assertEqual(m["2026-03"]["ir_bruto"], 30.0)

    def test_extrato_fora_de_ordem_e_venda_sem_compra_no_livro(self):
        # o extrato da B3 vem do mais novo para o mais velho; e a compra de 2 cotas é anterior ao extrato
        movs = [mv("BOVA11", "2026-07-06", "venda", 25, 38.72), mv("BOVA11", "2026-03-02", "compra", 23, 51.45)]
        m = self.apurar(movs)["2026-07"]
        c = m["categorias"]["comum"]
        self.assertAlmostEqual(c["resultado"], round(23 * 38.72 - 23 * 51.45, 2))  # só a parte com custo conhecido
        self.assertEqual(c["imposto"], 0.0)
        self.assertTrue(m["incompleto"])
        self.assertEqual(m["vendas_sem_custo"], 77.44)                             # 2 × 38,72 fora do cálculo, nunca custo zero

    def test_card_de_prejuizo_mostra_o_fim_do_ano_escolhido(self):
        movs = [mv("BOVA11", "2025-01-05", "compra", 100, 120), mv("BOVA11", "2025-01-20", "venda", 100, 100),   # −2.000 em 2025
                mv("BOVA11", "2026-02-02", "compra", 100, 100), mv("BOVA11", "2026-02-20", "venda", 100, 110)]   # +1.000 em 2026
        self.assertEqual(ir.apurar(2025, movs, hoje=date(2026, 12, 18))["resumo"]["prejuizo_a_compensar"]["comum"], 2000.0)
        self.assertEqual(ir.apurar(2026, movs, hoje=date(2026, 12, 18))["resumo"]["prejuizo_a_compensar"]["comum"], 1000.0)

    def test_bens_e_direitos_pelo_custo(self):
        movs = [mv("PETR4", "2025-03-03", "compra", 100, 30), mv("PETR4", "2026-02-02", "compra", 100, 40),
                mv("PETR4", "2026-06-01", "venda", 50, 45)]
        with mock.patch.object(ir, "_proventos_do_ano", return_value=[]):
            d = ir.declaracao(2026, movs)
        b = d["bens_e_direitos"][0]
        self.assertEqual((b["grupo"], b["codigo"]), ("03", "01"))
        self.assertEqual(b["situacao_anterior"], 3000.0)
        self.assertEqual(b["situacao_atual"], 5250.0)   # 150 ações a R$ 35 de preço médio
        self.assertIn("150 ações PETR4", b["discriminacao"])

    def test_vencimento_cai_no_ultimo_dia_util(self):
        self.assertEqual(ir.vencimento_darf("2026-04"), date(2026, 5, 29))   # 31/05/2026 é domingo
        self.assertEqual(ir.vencimento_darf("2026-11"), date(2026, 12, 30))  # 31/12 a B3 fecha


if __name__ == "__main__":
    unittest.main()
