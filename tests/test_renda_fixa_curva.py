"""Renda fixa conferida à mão: o dinheiro rende a taxa do dia da aplicação até a véspera de hoje, no calendário da
ANBIMA; IPCA pro rata pelos dias úteis; IR regressivo e IOF no resgate."""
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import db  # noqa: E402
import renda_fixa as rf  # noqa: E402


class TestCurva(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": str(Path(pasta.name) / "t.db"),
                                           "CARTEIRADA_BOLSA_DB_PATH": str(Path(pasta.name) / "b.db")})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(popular_exemplos=False)

    def serie(self, chave, pares):
        with db.conectar() as c:
            c.executemany("INSERT INTO macro_historico (chave, data, valor, atualizado_em) VALUES (?, ?, ?, 'x')",
                          [(chave, d, v) for d, v in pares])

    def test_calendario_tem_carnaval_e_corpus_christi(self):
        self.assertEqual(rf.dias_uteis_entre(date(2025, 2, 28), date(2025, 3, 31)), 19)    # 21 dias de semana − Carnaval (3 e 4/3)
        self.assertEqual(rf.dias_uteis_entre(date(2025, 6, 18), date(2025, 6, 20)), 1)     # 19/6 é Corpus Christi
        self.assertTrue(rf.dia_util(date(2025, 12, 24)))                                   # banco abre: o CDI corre

    def test_cdi_do_dia_da_aplicacao_ate_a_vespera(self):
        self.serie("cdi_diario", [("2025-06-02", 0.05), ("2025-06-03", 0.05), ("2025-06-04", 0.10)])
        r = rf.marcar_na_curva_por_competencia(1000.0, "CDI", 100.0, "2025-06-02", data_ref=date(2025, 6, 4))
        self.assertEqual((r["valor_curva"], r["dias_uteis_observados"]), (round(1000 * 1.0005 ** 2, 2), 2))

    def test_dia_sem_cdi_publicado_repete_o_ultimo(self):
        self.serie("cdi_diario", [("2025-06-02", 0.05)])
        r = rf.marcar_na_curva_por_competencia(1000.0, "CDI", 110.0, "2025-06-02", data_ref=date(2025, 6, 4))
        self.assertEqual(r["valor_curva"], round(1000 * (1 + 0.0005 * 1.1) ** 2, 2))
        self.assertIn("1 dia(s) ainda sem taxa publicada", r["nota"])

    def test_ipca_pro_rata_no_mes_da_aplicacao(self):
        # aplicou em 17/03/2025: dos 19 dias úteis de março, o dinheiro esteve aplicado em 11
        self.serie("ipca_mensal", [("2025-03-01", 1.0)])
        r = rf.marcar_na_curva_por_competencia(1000.0, "IPCA", 0.0, "2025-03-17", data_ref=date(2025, 4, 1))
        self.assertEqual(r["valor_curva"], round(1000 * 1.01 ** (11 / 19), 2))


class TestImpostoNoResgate(unittest.TestCase):
    def test_iof_e_ir_antes_de_30_dias(self):
        t = rf.imposto_no_resgate(100.0, 10)          # 10º dia: IOF de 66% do rendimento; IR de 22,5% sobre o resto
        self.assertEqual((t["iof_rs"], t["ir_rs"]), (66.0, 7.65))

    def test_tabela_regressiva(self):
        self.assertEqual([rf.imposto_no_resgate(100.0, d)["ir_rs"] for d in (180, 181, 361, 721)], [22.5, 20.0, 17.5, 15.0])

    def test_isentos(self):
        self.assertTrue(all(rf.isento_de_ir(n) for n in ("LCA Banco X 95% CDI", "LCI", "CRA Raízen", "Debênture incentivada", "Poupança")))
        self.assertFalse(any(rf.isento_de_ir(n) for n in ("CDB Banco X", "Tesouro IPCA+ 2035", "CRIPTO", "LIGHT")))
        self.assertEqual(rf.imposto_no_resgate(100.0, 400, isento=True)["ir_rs"], 0.0)


if __name__ == "__main__":
    unittest.main()
