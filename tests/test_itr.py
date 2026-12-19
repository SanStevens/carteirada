import io
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

CAB = "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;DT_INI_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA\n"


NOMES = {"3.01": "Receita de Venda de Bens e/ou Serviços", "3.11": "Lucro/Prejuízo Consolidado do Período",
         "6.01": "Caixa Líquido Atividades Operacionais", "2.03": "Patrimônio Líquido Consolidado", "1": "Ativo Total"}


def linha(ref, ver, ini, fim, conta, valor, ordem="ÚLTIMO"):
    return f"11.111.111/0001-11;{ref};{ver};TESTE SA;9999;x;REAL;MIL;{ordem};{ini};{fim};{conta};{NOMES.get(conta, 'x')};{valor};S\n"


def zip_itr(caminho, ano):
    dre = CAB
    dfc = CAB
    bpp = CAB
    bpa = CAB
    # 1º tri: versão 1 errada e versão 2 (reapresentação) certa
    dre += linha(f"{ano}-03-31", 1, f"{ano}-01-01", f"{ano}-03-31", "3.01", 999)
    dre += linha(f"{ano}-03-31", 2, f"{ano}-01-01", f"{ano}-03-31", "3.01", 100)
    dre += linha(f"{ano}-03-31", 2, f"{ano}-01-01", f"{ano}-03-31", "3.11", 10)
    dre += linha(f"{ano}-03-31", 2, f"{ano - 1}-01-01", f"{ano - 1}-03-31", "3.01", 80, "PENÚLTIMO")
    # 2º e 3º tri: trimestre isolado + acumulado
    for ref, ini_t, tri, acum, ll, ll_ac in ((f"{ano}-06-30", f"{ano}-04-01", 120, 220, 12, 22), (f"{ano}-09-30", f"{ano}-07-01", 130, 350, 13, 35)):
        dre += linha(ref, 1, ini_t, ref, "3.01", tri) + linha(ref, 1, f"{ano}-01-01", ref, "3.01", acum)
        dre += linha(ref, 1, ini_t, ref, "3.11", ll) + linha(ref, 1, f"{ano}-01-01", ref, "3.11", ll_ac)
    # caixa operacional só acumulado: 50, 110, 180 -> trimestres 50, 60, 70
    for ref, v, ver in ((f"{ano}-03-31", 50, 2), (f"{ano}-06-30", 110, 1), (f"{ano}-09-30", 180, 1)):
        dfc += linha(ref, ver, f"{ano}-01-01", ref, "6.01", v)
        bpp += linha(ref, ver, "", ref, "2.03", 500)
        bpa += linha(ref, ver, "", ref, "1", 1000)
    idx = "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;CATEG_DOC;ID_DOC;DT_RECEB;LINK_DOC\n"
    idx += f"11.111.111/0001-11;{ano}-03-31;1;TESTE SA;9999;ITR;1;{ano}-05-01;x\n"
    idx += f"11.111.111/0001-11;{ano}-03-31;2;TESTE SA;9999;ITR;2;{ano}-05-20;x\n"
    idx += f"11.111.111/0001-11;{ano}-06-30;1;TESTE SA;9999;ITR;3;{ano}-08-05;x\n"
    idx += f"11.111.111/0001-11;{ano}-09-30;1;TESTE SA;9999;ITR;4;{ano}-11-05;x\n"
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr(f"itr_cia_aberta_{ano}.csv", idx.encode("latin1"))
        z.writestr(f"itr_cia_aberta_DRE_con_{ano}.csv", dre.encode("latin1"))
        z.writestr(f"itr_cia_aberta_DFC_MI_con_{ano}.csv", dfc.encode("latin1"))
        z.writestr(f"itr_cia_aberta_BPP_con_{ano}.csv", bpp.encode("latin1"))
        z.writestr(f"itr_cia_aberta_BPA_con_{ano}.csv", bpa.encode("latin1"))


class TestITR(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": os.path.join(self.tmp.name, "f.db"),
                                                "CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db")})
        self.env.start()
        from db import init_db
        init_db(popular_exemplos=False)
        import demonstracoes
        self.d = demonstracoes
        os.makedirs(os.path.join(self.tmp.name, "data", "cvm_cache"))
        zip_itr(os.path.join(self.tmp.name, "data", "cvm_cache", "itr_cia_aberta_2025.zip"), 2025)
        self.p = [mock.patch.object(demonstracoes, "BASE_DIR", self.tmp.name),
                  mock.patch.object(demonstracoes, "_mapa_cvm_tickers", return_value={"CVM:9999": ["TEST3"]}),
                  mock.patch.object(demonstracoes, "_baixar_cvm", return_value=True)]
        for x in self.p:
            x.start()
        from db import conectar
        with conectar() as c:  # DFP anual 2025 para derivar o 4º trimestre
            c.execute("INSERT INTO demonstracoes (ticker, periodo, tipo_periodo, data_referencia, moeda, receita, lucro_liquido, fco, "
                      "patrimonio_liquido, ativo_total, fonte, status, atualizado_em) VALUES ('TEST3','2025','anual','2025-12-31','BRL',"
                      "500000,50000,260000,520000,1100000,'CVM Dados Abertos (DFP 2025 Consolidado)','OBSERVADO','x')")
        self.r = demonstracoes.coletar_cvm_itr(anos=[2025])

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.env.stop()
        self.tmp.cleanup()

    def _tri(self):
        from db import conectar
        with conectar() as c:
            return {r["periodo"]: dict(r) for r in c.execute("SELECT * FROM demonstracoes WHERE tipo_periodo='trimestral'")}

    def test_reapresentacao_trimestre_isolado_e_caixa_por_diferenca(self):
        t = self._tri()
        self.assertEqual([t[p]["receita"] for p in ("2025T1", "2025T2", "2025T3")], [100000, 120000, 130000])
        self.assertEqual([t[p]["fco"] for p in ("2025T1", "2025T2", "2025T3")], [50000, 60000, 70000])
        self.assertIn("versão 2", t["2025T1"]["fonte"])
        self.assertIn("entregue em 20/05/2025", t["2025T1"]["fonte"])

    def test_quarto_trimestre_e_anual_menos_nove_meses(self):
        t = self._tri()["2025T4"]
        self.assertEqual((t["receita"], t["lucro_liquido"], t["fco"]), (150000, 15000, 80000))
        self.assertIn("derivado", t["fonte"])

    def test_ttm_soma_quatro_trimestres_seguidos(self):
        tri = list(self._tri().values())
        ttm = self.d.ttm_oficial(tri)
        self.assertEqual((ttm["receita"], ttm["lucro_liquido"], ttm["ate"]), (500000, 50000, "4T25"))
        self.assertIsNone(self.d.ttm_oficial([x for x in tri if x["periodo"] != "2025T2"]))  # buraco: não inventa 12 meses

    def test_carregar_demonstracao_usa_oficial_e_refaz_indices(self):
        r = self.d.carregar_demonstracao("TEST3")
        self.assertEqual(r["ttm"]["ate"], "4T25")
        self.assertAlmostEqual(r["extras"]["margem_liquida"], 10.0)
        self.assertEqual(len(r["trimestres"]), 4)
        self.assertTrue(all(a.get("tipo_periodo") != "trimestral" for a in r["anteriores"]))


class TestPlanoDeContas(unittest.TestCase):
    def test_banco_seguradora_e_industria_pelo_nome_da_conta(self):
        import demonstracoes as d
        banco = d.contas_padrao(
            {"1": 3000, "2.03": 2400, "2.08": 240, "3.01": 110, "3.03": 39, "3.09": 12.3, "3.09.01": 12.0, "3.09.02": 0.3},
            {"2.03": "Passivos Financeiros ao Custo Amortizado", "2.08": "Patrimônio Líquido Consolidado",
             "3.01": "Receitas da Intermediação Financeira", "3.03": "Resultado Bruto Intermediação Financeira",
             "3.09": "Lucro/Prejuízo Consolidado do Período", "3.09.01": "Atribuído a Sócios da Empresa Controladora",
             "3.09.02": "Atribuído a Sócios Não Controladores"})
        self.assertEqual((banco["patrimonio_liquido"], banco["lucro_liquido"], banco["ebit"]), (240, 12.0, None))
        seg = d.contas_padrao({"3.01": 0, "3.11": 2.3, "3.13": 2.4}, {"3.01": "Receitas das Atividades Seguradoras",
                              "3.11": "Resultado Líquido das Operações Continuadas", "3.13": "Lucro/Prejuízo Consolidado do Período"})
        self.assertEqual((seg["receita"], seg["lucro_liquido"]), (None, 2.4))   # receita zerada = não se aplica
        ind = d.contas_padrao({"2.03": 200, "3.05": 7, "3.11": 6.5, "2.01.04": 10, "2.02.01": 30},
                              {"2.03": "Patrimônio Líquido Consolidado", "3.05": "Resultado Antes do Resultado Financeiro e dos Tributos",
                               "3.11": "Lucro/Prejuízo Consolidado do Período", "2.01.04": "Empréstimos e Financiamentos",
                               "2.02.01": "Empréstimos e Financiamentos"})
        self.assertEqual((ind["patrimonio_liquido"], ind["ebit"], ind["lucro_liquido"], ind["divida_total"]), (200, 7, 6.5, 40))


if __name__ == "__main__":
    unittest.main()
