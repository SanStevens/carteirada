"""Testes do Construtor de Múltiplas Carteiras e Rebalanceamento — Carteirada V3.0."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db
from carteiras import (
    criar_carteira, listar_carteiras, duplicar_carteira, excluir_carteira,
    exportar_carteira, importar_carteira, simular_rebalanceamento, comparar_carteiras,
)


class TestConstrutorCarteirasV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_cart_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_crud_duplicar_exportar_importar_comparar_e_rebalancear(self):
        db = self._tmp_db()
        itens = [
            {"ticker": "PETR4", "classe": "acao_br", "setor": "Petróleo", "quantidade": 100, "preco_medio": 40.0, "peso_alvo_pct": 50.0},
            {"ticker": "ITUB4", "classe": "acao_br", "setor": "Bancos", "quantidade": 50, "preco_medio": 20.0, "peso_alvo_pct": 50.0},
        ]
        c1 = criar_carteira("Dividendos BR", tipo="dividendos", capital_inicial=5000, itens=itens, db_path=db)
        c2 = duplicar_carteira(c1["id"], "Cópia Div", db_path=db)
        self.assertEqual(len(listar_carteiras(db_path=db)), 2)

        exp = exportar_carteira(c1["id"], db_path=db)
        imp = importar_carteira(exp, db_path=db)
        # o que a tela faz: exportar em texto (JSON e CSV) e colar de volta no importar
        for fmt in ("json", "csv"):
            txt = exportar_carteira(c1["id"], db_path=db, formato=fmt)["conteudo"]
            r = importar_carteira(conteudo=txt, formato=fmt, nome="Volta " + fmt, db_path=db)
            self.assertTrue(r.get("ok", r.get("id")), r)
            volta = next(x for x in listar_carteiras(db_path=db) if x["nome"] == "Volta " + fmt)
            self.assertEqual(sorted((i["ticker"], i["quantidade"]) for i in volta["itens"]),
                             sorted((str(i["ticker"]).upper(), float(i.get("quantidade") or 0)) for i in itens))
        self.assertTrue(imp["ok"])
        self.assertEqual(len(listar_carteiras(db_path=db)), 5)  # 2 criadas + importada + volta json + volta csv

        comp = comparar_carteiras([c1["id"], c2["id"]], db_path=db)
        self.assertEqual(len(comp["comparacao"]), 2)

        # Excluir sem confirmacao falha; com confirmacao funciona
        self.assertFalse(excluir_carteira(imp["id"], confirmacao=False, db_path=db)["ok"])
        self.assertTrue(excluir_carteira(imp["id"], confirmacao=True, db_path=db)["ok"])

        # Rebalanceamento por novos aportes (zero vendas) e pesos iguais
        reb_ap = simular_rebalanceamento(itens, modo="novos_aportes", novo_aporte=1000.0, db_path=db)
        self.assertTrue(reb_ap["simulacao_apenas"])
        for o in reb_ap["ordens_simuladas"]:
            self.assertGreaterEqual(o["ajuste_rs"], 0.0)
        reb_eq = simular_rebalanceamento(itens, modo="pesos_iguais", db_path=db)
        self.assertAlmostEqual(reb_eq["ordens_simuladas"][0]["peso_alvo_pct"], 50.0)
