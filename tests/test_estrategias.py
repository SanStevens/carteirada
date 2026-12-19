"""Testes das 24 Estratégias e Identificador de Aderência — Carteirada V3.0."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db
from estrategias import listar_estrategias, obter_estrategia, identificar_estrategia_carteira


class TestEstrategiasV3(unittest.TestCase):
    def _tmp_db(self, exemplos=False):
        fd, p = tempfile.mkstemp(prefix="v3_est_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=exemplos)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_24_estrategias_obrigatorias_e_estrutura(self):
        ests = listar_estrategias()
        self.assertEqual(len(ests), 24)
        for e in ests:
            for k in ("id", "nome", "autor", "tipo_origem", "filosofia", "formula", "riscos", "limitacoes"):
                self.assertTrue(e.get(k), f"Campo {k} ausente em {e.get('id')}")
        self.assertIsNotNone(obter_estrategia("value_graham"))
        self.assertIsNotNone(obter_estrategia("coffee_can"))

    def test_identificador_com_carteira_vazia_e_populada(self):
        db_vazio = self._tmp_db(exemplos=False)
        res_v = identificar_estrategia_carteira(db_path=db_vazio)
        self.assertEqual(res_v["status"], "INDISPONIVEL")

        db_pop = self._tmp_db(exemplos=True)
        res_p = identificar_estrategia_carteira(db_path=db_pop)
        self.assertEqual(res_p["status"], "CALCULADO")
        self.assertEqual(len(res_p["ranking"]), 24)
        self.assertIn("aderencia_pct", res_p["melhor_aderencia"])
