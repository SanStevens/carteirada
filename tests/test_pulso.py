import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))


class TestPulso(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": os.path.join(self.tmp.name, "p.db"),
                                                "CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db")})
        self.env.start()
        from db import init_db
        init_db(popular_exemplos=False)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_impressao_muda_so_quando_o_dado_muda(self):
        import pulso
        from db import conectar, agora_iso
        a = pulso.pulso_dados()
        self.assertEqual(set(a), {"estado", "alertas", "mercado", "bolsa"})
        self.assertEqual(a, pulso.pulso_dados())          # nada mudou: mesma impressão
        with conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, quantidade, preco_medio, criado_em) VALUES ('PETR4','Petrobras','acao_br',10,30,?)", (agora_iso(),))
        b = pulso.pulso_dados()
        self.assertNotEqual(a["estado"], b["estado"])     # carteira mudou: a tela de início recarrega
        self.assertEqual(a["alertas"], b["alertas"])      # o resto não


if __name__ == "__main__":
    unittest.main()
