import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

HOJE = date.today().isoformat()
ONTEM = (date.today() - timedelta(days=1)).isoformat()
ANTES = (date.today() - timedelta(days=30)).isoformat()


class TestLancamentos(unittest.TestCase):
    """A posição não se edita: muda por compra ou venda lançada, e o histórico fica."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": os.path.join(self.tmp.name, "p.db"),
                                                "CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db")})
        self.env.start()
        from db import init_db, conectar, agora_iso
        init_db(popular_exemplos=False)
        with conectar() as c:   # posição cadastrada à mão, sem histórico
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('WEGE3','WEG','acao_br','Bens',60,44,0,?)", (ANTES + "T10:00:00",))
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('TESOURO','Tesouro','renda_fixa','RF',1,15000,0,?)", (agora_iso(),))

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _pos(self, tk):
        from db import conectar
        with conectar() as c:
            r = c.execute("SELECT quantidade, preco_medio FROM ativos WHERE ticker = ?", (tk,)).fetchone()
        return (r[0], r[1]) if r else None

    def test_compra_recalcula_preco_medio_e_guarda_posicao_inicial(self):
        import lancamentos as L
        self.assertTrue(L.situacao("WEGE3")["precisa_inicial"])
        r = L.lancar("WEGE3", "compra", HOJE, 40, 50)
        self.assertTrue(r["ok"] and r["registrou_inicial"])
        q, pm = self._pos("WEGE3")
        self.assertEqual(q, 100)
        self.assertAlmostEqual(pm, (60 * 44 + 40 * 50) / 100)
        s = L.situacao("WEGE3")
        self.assertFalse(s["precisa_inicial"])
        self.assertEqual(len(s["movimentacoes"]), 2)   # posição inicial + a compra

    def test_venda_apura_resultado_pelo_preco_medio_e_zera_a_posicao(self):
        import lancamentos as L
        r = L.lancar("WEGE3", "venda", HOJE, 20, 54)
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["resultado"], 20 * (54 - 44))
        self.assertEqual(self._pos("WEGE3"), (40, 44))   # venda não muda o preço médio
        r = L.lancar("WEGE3", "venda", HOJE, 40, 54)
        self.assertTrue(r["posicao"]["zerou"])
        self.assertIsNone(self._pos("WEGE3"))
        self.assertEqual(len(L.situacao("WEGE3")["movimentacoes"]), 3)   # o histórico continua

    def test_recusa_vender_mais_do_que_tem_data_futura_e_numeros_invalidos(self):
        import lancamentos as L
        self.assertFalse(L.lancar("WEGE3", "venda", HOJE, 61, 50)["ok"])
        self.assertFalse(L.lancar("WEGE3", "compra", (date.today() + timedelta(days=2)).isoformat(), 1, 50)["ok"])
        self.assertFalse(L.lancar("WEGE3", "compra", HOJE, 0, 50)["ok"])
        self.assertFalse(L.lancar("WEGE3", "compra", HOJE, "x", 50)["ok"])
        self.assertFalse(L.lancar("WEGE3", "troca", HOJE, 1, 50)["ok"])
        self.assertEqual(self._pos("WEGE3"), (60, 44))
        self.assertEqual(L.situacao("WEGE3")["movimentacoes"], [])   # recusa não escreve nada no livro

    def test_apagar_lancamento_refaz_a_posicao(self):
        import lancamentos as L
        r = L.lancar("WEGE3", "compra", HOJE, 40, 50)
        L.apagar(r["id"])
        self.assertEqual(self._pos("WEGE3"), (60, 44))

    def test_ativo_novo_entra_pela_primeira_compra(self):
        import lancamentos as L
        with mock.patch("lancamentos._classificar", return_value=("Itaú", "acao_br", "Bancos")):
            r = L.registrar("ITUB4", ONTEM, "compra", 10, 30)
        self.assertTrue(r["ok"])
        self.assertEqual(self._pos("ITUB4"), (10, 30))

    def test_renda_fixa_aplica_e_resgata(self):
        import lancamentos as L
        from db import conectar
        with conectar() as c:
            aid = c.execute("SELECT id FROM ativos WHERE ticker = 'TESOURO'").fetchone()[0]
        self.assertEqual(L.movimentar_renda_fixa(aid, "aporte", 1000)["aplicado"], 16000)
        self.assertFalse(L.movimentar_renda_fixa(aid, "resgate", 20000)["ok"])
        self.assertTrue(L.movimentar_renda_fixa(aid, "resgate", 16000)["zerou"])
        self.assertIsNone(self._pos("TESOURO"))


if __name__ == "__main__":
    unittest.main()
