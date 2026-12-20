import sys, os, unittest
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import livro_eventos as le
import imposto as ir


def mv(tk, d, tipo, q, p=0.0, i=0):
    return {"id": i, "ticker": tk, "data": d, "tipo": tipo, "quantidade": q, "preco_unitario": p, "valor_total": round(q * p, 2)}


class TestLivroEventos(unittest.TestCase):
    def test_grupamento_depois_da_compra_vira_fracao_vendida_em_leilao(self):
        movs = [mv("AMER3", "2024-08-16", "compra", 32, 0.14, 1)]
        ev = [{"ticker": "AMER3", "tipo": "grupamento", "data": "2024-08-27", "fator": 0.01, "proporcao": "1:100", "fonte": "yahoo"}]
        out = le.completar(movs, eventos=ev, preco=lambda tk, d: 7.0, hoje=date(2026, 12, 18))
        sint = [m for m in out if m.get("sintetico")]
        self.assertEqual([m["tipo"] for m in sint], ["grupamento", "venda"])
        self.assertEqual(sint[0]["quantidade"], 100.0)
        self.assertAlmostEqual(sint[1]["quantidade"], 0.32)
        self.assertAlmostEqual(sint[1]["valor_total"], 2.24)
        r = ir.processar(out)
        self.assertAlmostEqual(ir.posicao_em(r["posicoes"], "2026-12-31").get("AMER3", {"qtd": 0})["qtd"], 0.0)
        venda = r["vendas"][0]
        self.assertAlmostEqual(venda["custo"], 4.48, places=2)          # custo inteiro sai com a fração
        self.assertAlmostEqual(venda["resultado"], 2.24 - 4.48, places=2)

    def test_evento_que_ja_esta_no_livro_nao_duplica(self):
        movs = [mv("ABCD3", "2024-01-10", "compra", 100, 10, 1), mv("ABCD3", "2024-03-02", "desdobramento", 2, 0, 2)]
        ev = [{"ticker": "ABCD3", "tipo": "desdobramento", "data": "2024-03-01", "fator": 2.0, "proporcao": "2:1", "fonte": "yahoo"}]
        self.assertEqual(le.completar(movs, eventos=ev, preco=lambda *a: 5.0, hoje=date(2026, 1, 1)), movs)

    def test_evento_antes_da_compra_ou_sem_posicao_nao_entra(self):
        movs = [mv("ABCD3", "2024-05-10", "compra", 100, 10, 1), mv("ABCD3", "2024-06-10", "venda", 100, 11, 2)]
        ev = [{"ticker": "ABCD3", "tipo": "desdobramento", "data": "2024-03-01", "fator": 2.0, "proporcao": "", "fonte": "yahoo"},
              {"ticker": "ABCD3", "tipo": "grupamento", "data": "2024-09-01", "fator": 0.1, "proporcao": "", "fonte": "yahoo"}]
        self.assertEqual(le.completar(movs, eventos=ev, preco=lambda *a: 5.0, hoje=date(2026, 1, 1)), movs)

    def test_bonificacao_entra_inteira_e_a_fracao_vai_para_leilao(self):
        movs = [mv("ITSA4", "2025-01-10", "compra", 105, 10, 1)]
        ev = [{"ticker": "ITSA4", "tipo": "bonificacao", "data": "2025-12-01", "fator": 1.10, "proporcao": "10%", "fonte": "fundamentus"}]
        out = le.completar(movs, eventos=ev, preco=lambda *a: 9.0, hoje=date(2026, 1, 1))
        sint = [m for m in out if m.get("sintetico")]
        self.assertEqual(sint[0]["tipo"], "bonificacao")
        self.assertAlmostEqual(sint[0]["quantidade"], 10.5)   # entra com a fração, que o leilão tira logo em seguida
        self.assertAlmostEqual(sint[1]["quantidade"], 0.5)
        import imposto
        pos = imposto.posicao_em(imposto.processar(out)["posicoes"], "2026-01-01")["ITSA4"]
        self.assertAlmostEqual(pos["qtd"], 115.0)             # 105 + 10 inteiras: a fração virou dinheiro, não meia ação a menos

    def test_bonificacao_sem_preco_para_o_leilao_entra_so_com_as_inteiras(self):
        movs = [mv("ITSA4", "2025-01-10", "compra", 105, 10, 1)]
        ev = [{"ticker": "ITSA4", "tipo": "bonificacao", "data": "2025-12-01", "fator": 1.10, "proporcao": "10%", "fonte": "fundamentus"}]
        out = le.completar(movs, eventos=ev, preco=lambda *a: None, hoje=date(2026, 1, 1))
        sint = [m for m in out if m.get("sintetico")]
        self.assertEqual([(m["tipo"], m["quantidade"]) for m in sint], [("bonificacao", 10.0)])
        import imposto
        self.assertAlmostEqual(imposto.posicao_em(imposto.processar(out)["posicoes"], "2026-01-01")["ITSA4"]["qtd"], 115.0)


if __name__ == "__main__":
    unittest.main()
