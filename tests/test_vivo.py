import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import vivo


class TestVivo(unittest.TestCase):
    def setUp(self):
        vivo.PASTA = tempfile.mkdtemp()
        vivo._itens.clear()
        vivo._calculando.clear()

    def test_primeira_vez_calcula_depois_entrega_na_hora(self):
        n = []
        def lento():
            n.append(1)
            time.sleep(0.2)
            return {"v": len(n)}
        self.assertEqual(vivo.servir("a", lento, 60)["v"], 1)
        t0 = time.time()
        r = vivo.servir("a", lento, 60)
        self.assertLess(time.time() - t0, 0.05)
        self.assertEqual(r["v"], 1)
        self.assertIn("idade_s", r["_vivo"])

    def test_vencido_entrega_o_antigo_e_recalcula_atras_uma_vez(self):
        n = []
        def fn():
            n.append(1)
            time.sleep(0.15)
            return {"v": len(n)}
        vivo.servir("b", fn, 0)
        time.sleep(0.5)                                   # passa de 3x o custo da conta (prazo adaptativo)
        t0 = time.time()
        rs = [vivo.servir("b", fn, 0) for _ in range(10)]
        self.assertLess(time.time() - t0, 0.1)            # ninguém esperou
        self.assertTrue(all(r["v"] == 1 for r in rs))
        time.sleep(0.4)
        self.assertEqual(len(n), 2)                       # dez pedidos, um recálculo só
        self.assertEqual(vivo.servir("b", fn, 60)["v"], 2)

    def test_mudanca_sua_recalcula_na_hora(self):
        estado = {"x": 1}
        vivo.servir("c", lambda: dict(estado), 3600)
        estado["x"] = 2
        vivo.invalidar()
        self.assertEqual(vivo.servir("c", lambda: dict(estado), 3600)["x"], 2)

    def test_disco_serve_na_abertura_mas_nao_depois_de_mudanca(self):
        vivo.servir("d", lambda: {"v": "velho"}, 3600)
        vivo._itens.clear()                                # simula reiniciar o app
        r = vivo.servir("d", lambda: {"v": "novo"}, 3600)
        self.assertEqual(r["v"], "velho")
        self.assertTrue(r["_vivo"]["do_disco"])
        vivo.invalidar()
        vivo._itens.clear()
        self.assertEqual(vivo.servir("d", lambda: {"v": "novo"}, 3600)["v"], "novo")


    def test_servir_json_reaproveita_o_texto_e_anexa_o_leve(self):
        import json
        n = []
        def fn():
            n.append(1)
            return {"pesado": list(range(5))}
        b1 = vivo.servir_json("e", fn, 3600, {"alertas": 2})
        b2 = vivo.servir_json("e", fn, 3600, {"alertas": 3})
        d1, d2 = json.loads(b1), json.loads(b2)
        self.assertEqual(d1["pesado"], [0, 1, 2, 3, 4])
        self.assertEqual((d1["alertas"], d2["alertas"]), (2, 3))
        self.assertIn("idade_s", d2["_vivo"])
        self.assertEqual(len(n), 1)
        self.assertIs(vivo._itens["e"]["json"], vivo._itens["e"]["json"])


    def test_prazo_se_adapta_ao_custo_da_conta(self):
        n = []
        def lento():
            n.append(1)
            time.sleep(0.2)
            return {"v": len(n)}
        vivo.servir("f", lento, 0.05)
        time.sleep(0.1)                     # passou do prazo, mas não de 3x o custo (0,6 s)
        vivo.servir("f", lento, 0.05)
        time.sleep(0.05)
        self.assertEqual(len(n), 1)


if __name__ == "__main__":
    unittest.main()
