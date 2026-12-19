import os
import tempfile
import unittest

from src import logos

BOM = b'<svg xmlns="http://www.w3.org/2000/svg" width="56" height="56"><path fill="#F80132" d="M0 0h56v56H0z"/></svg>'


class TestLogos(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._antes = logos.PASTA
        logos.PASTA = self.dir

    def tearDown(self):
        logos.PASTA = self._antes

    def test_svg_seguro_barra_conteudo_ativo(self):
        self.assertTrue(logos.svg_seguro(BOM))
        for ruim in [b'<svg><script>alert(1)</script></svg>', b'<svg onload="x()"></svg>', b'<svg><a href="javascript:x"/></svg>',
                     b'<svg><foreignObject><div/></foreignObject></svg>', b'<svg><image href="https://x.com/a.png"/></svg>',
                     b'<html><body>oi</body></html>', b'']:
            self.assertFalse(logos.svg_seguro(ruim), ruim)

    def test_baixa_uma_vez_e_depois_le_do_disco(self):
        chamadas = []
        def baixar(tk):
            chamadas.append(tk)
            return BOM
        self.assertEqual(logos.logo("petr4", baixar), BOM)
        self.assertEqual(logos.logo("PETR4", baixar), BOM)
        self.assertEqual(chamadas, ["PETR4"])
        self.assertTrue(os.path.isfile(os.path.join(self.dir, "PETR4.svg")))

    def test_sem_logo_fica_anotado_e_tenta_outra_classe(self):
        chamadas = []
        def baixar(tk):
            chamadas.append(tk)
            return BOM if tk == "ABCD3" else None
        self.assertEqual(logos.logo("ABCD4", baixar), BOM)   # cai para ABCD3
        chamadas.clear()
        self.assertIsNone(logos.logo("ZZZZ3", lambda tk: chamadas.append(tk)))
        n = len(chamadas)
        self.assertIsNone(logos.logo("ZZZZ3", lambda tk: chamadas.append(tk)))
        self.assertEqual(len(chamadas), n)   # não pergunta de novo

    def test_svg_inseguro_nao_vai_para_o_disco(self):
        self.assertIsNone(logos.logo("EVIL3", lambda tk: b'<svg><script>x</script></svg>'))
        self.assertFalse(os.path.isfile(os.path.join(self.dir, "EVIL3.svg")))

    def test_ignora_o_que_nao_e_ticker(self):
        self.assertIsNone(logos.logo("../etc", lambda tk: BOM))
        self.assertIsNone(logos.logo("BTC", lambda tk: BOM))


if __name__ == "__main__":
    unittest.main()
