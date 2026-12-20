"""ETF com classe própria e Tesouro a mercado, conferidos como o investidor confere: o valor certo foi calculado à mão
(R$ aplicados ÷ PU de compra do dia × PU de resgate de hoje) e não pelo que o código já fazia."""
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

CAB = "Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;PU Compra Manha;PU Venda Manha;PU Base Manha\n"
# planilha pequena no formato do Tesouro Transparente (vírgula decimal, data dd/mm/aaaa, linhas fora de ordem)
CSV = CAB + "\n".join([
    "Tesouro IPCA+;15/05/2035;18/12/2026;7,42;7,54;2640,67;2613,47;2613,47",
    "Tesouro IPCA+;15/05/2035;02/06/2025;7,16;7,28;2279,12;2253,15;2253,15",
    "Tesouro IPCA+;15/05/2035;03/11/2025;7,48;7,60;2306,35;2281,37;2281,37",
    "Tesouro IPCA+ com Juros Semestrais;15/05/2035;18/12/2026;7,30;7,42;4300,00;4280,00;4280,00",
    "Tesouro IPCA+ com Juros Semestrais;15/05/2035;02/06/2025;7,00;7,12;4100,00;4080,00;4080,00",
    "Tesouro Selic;01/03/2029;02/06/2025;0,10;0,11;16609,84;16594,54;16594,54",
    "Tesouro Selic;01/03/2029;18/12/2026;0,05;0,06;20529,33;20514,34;20514,34",
    "Tesouro Prefixado;01/01/2024;02/01/2023;12,00;12,10;900,00;899,00;899,00",
]) + "\n"


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.p = str(Path(pasta.name) / "t.db")
        env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": self.p, "CARTEIRADA_BOLSA_DB_PATH": str(Path(pasta.name) / "b.db"),
                                           "CARTEIRADA_CACHE_VIVO_DIR": str(Path(pasta.name) / "vivo")})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(popular_exemplos=False)
        rede_fora = mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede no teste"))
        rede_fora.start()
        self.addCleanup(rede_fora.stop)

    def catalogo(self, tk, classe, nome=""):
        with db.conectar() as c:
            c.execute("INSERT OR REPLACE INTO mercado_ativos (ticker, classe, nome_comercial, setor, status_negociacao, primeira_coleta_em, "
                      "atualizado_em) VALUES (?, ?, ?, 'Geral', 'ATIVO', '2025-01-01', '2025-01-01')", (tk, classe, nome or tk))

    def ativo(self, tk, classe, q, pm, nome=None, **rf):
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, indexador, taxa_anual, exemplo, criado_em, "
                      "data_aplicacao, data_vencimento) VALUES (?, ?, ?, 'Geral', ?, ?, ?, ?, 0, ?, ?, ?)",
                      (tk, nome or tk, classe, q, pm, rf.get("indexador", ""), rf.get("taxa", 0), db.agora_iso(),
                       rf.get("aplicacao", ""), rf.get("vencimento", "")))
            return c.execute("SELECT id FROM ativos WHERE ticker = ?", (tk,)).fetchone()[0]


class TestEtfClassePropria(Base):
    def test_extrato_importado_poe_etf_na_classe_etfs_e_a_meta_enxerga(self):
        self.catalogo("BOVA11", "etf", "iShares Ibovespa Fundo de Indice")
        self.catalogo("IVVB11", "etf", "iShares S&P 500 Fundo de Indice - Investimento no Exterior")
        self.catalogo("B5P211", "etf", "IT Now IMA-B5 P2 Fundo de Indice")
        self.catalogo("PETR4", "acao_br", "Petrobras")
        with db.conectar() as c:
            for tk, q, px in (("BOVA11", 100, 120.0), ("IVVB11", 50, 300.0), ("B5P211", 100, 100.0), ("PETR4", 300, 35.0)):
                c.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, moeda, observacao, criado_em) "
                          "VALUES (?, '2025-03-10', 'compra', ?, ?, ?, 'BRL', '', '2025-03-10')", (tk, q, px, q * px))
        import extrato_b3
        extrato_b3.montar_carteira_do_livro()
        with db.conectar() as c:
            classes = dict(c.execute("SELECT ticker, classe FROM ativos").fetchall())
        self.assertEqual(classes, {"BOVA11": "etf", "IVVB11": "etf", "B5P211": "etf", "PETR4": "acao_br"})
        import carteira_avancada as ca
        ca.definir_ideal_classes({"acao_br": 30, "etf": 70})
        al = {a["classe"]: a for a in ca.visao_avancada()["alocacao"]}
        # ETFs: 12.000 + 15.000 + 10.000 = 37.000 de 47.500 (sem cotação no teste, vale o preço médio)
        self.assertAlmostEqual(al["etf"]["valor"], 37000.0)
        self.assertAlmostEqual(al["etf"]["atual_pct"], 77.89, places=2)
        self.assertEqual(al["etf"]["ideal_pct"], 70.0)
        self.assertAlmostEqual(al["acao_br"]["atual_pct"], 22.11, places=2)

    def test_risco_conta_o_que_o_etf_carrega(self):
        self.catalogo("BOVA11", "etf", "iShares Ibovespa Fundo de Indice")
        self.catalogo("IVVB11", "etf", "iShares S&P 500 - Investimento no Exterior")
        self.catalogo("B5P211", "etf", "IT Now IMA-B5 P2 Fundo de Indice")
        for tk, nome in (("BOVA11", "iShares Ibovespa Fundo de Indice"), ("IVVB11", "iShares S&P 500 - Investimento no Exterior"),
                         ("B5P211", "IT Now IMA-B5 P2 Fundo de Indice")):
            self.ativo(tk, "etf", 100, 100.0, nome=nome)
        self.ativo("HASH11", "etf", 100, 100.0, nome="HASH11")   # sem nome: o código basta
        from lobos import consolidar_carteira
        cart = consolidar_carteira()
        risco = {i["ticker"]: i["classe_risco"] for i in cart["itens"]}
        self.assertEqual(risco, {"BOVA11": "acao_br", "IVVB11": "exterior", "B5P211": "renda_fixa", "HASH11": "cripto"})
        # cripto entra na camada de renda variável, como a cripto comprada direto
        self.assertEqual(cart["markowitz"]["exposicao"], {"renda_variavel": 20000.0, "renda_fixa": 10000.0, "exterior": 10000.0})

    def test_etf_tem_cotacao_da_b3(self):
        from coletor import _eh_ativo_b3
        self.assertTrue(_eh_ativo_b3("BOVA11", "etf"))

    def test_lancamento_manual_usa_a_mesma_regra(self):
        self.catalogo("SMAL11", "etf", "iShares Small Cap")
        import lancamentos
        with db.conectar() as c:
            self.assertEqual(lancamentos._classificar(c, "SMAL11")[1], "etf")

    def test_banco_antigo_migra_uma_vez_e_depois_respeita_a_escolha(self):
        from classes_carteira import reclassificar_etfs
        with db.conectar() as c:
            c.execute("DELETE FROM config WHERE chave = 'etf_classe_propria'")
        self.catalogo("BOVA11", "etf")
        self.catalogo("IVVB11", "etf")
        self.ativo("BOVA11", "acao_br", 10, 100.0)
        self.ativo("IVVB11", "exterior", 10, 100.0)
        import carteira_avancada as ca
        ca.definir_ideal_classes({"acao_br": 70, "exterior": 30})
        self.assertEqual(reclassificar_etfs(), 2)
        with db.conectar() as c:
            self.assertEqual(dict(c.execute("SELECT ticker, classe FROM ativos").fetchall()), {"BOVA11": "etf", "IVVB11": "etf"})
            c.execute("UPDATE ativos SET classe = 'acao_br' WHERE ticker = 'BOVA11'")   # a pessoa quis assim
        self.assertEqual(reclassificar_etfs(), 0)
        with db.conectar() as c:
            self.assertEqual(c.execute("SELECT classe FROM ativos WHERE ticker = 'BOVA11'").fetchone()[0], "acao_br")
        self.assertEqual(len(ca.visao_avancada()["avisos_ideal"]), 1)   # a meta de Exterior era de quando os ETFs moravam ali
        ca.definir_ideal_classes({"acao_br": 50, "etf": 30, "exterior": 20})
        self.assertEqual(ca.visao_avancada()["avisos_ideal"], [])

    def test_catalogo_vazio_espera_para_migrar(self):
        from classes_carteira import reclassificar_etfs
        with db.conectar() as c:
            c.execute("DELETE FROM config WHERE chave = 'etf_classe_propria'")
        self.ativo("BOVA11", "acao_br", 10, 100.0)
        self.assertEqual(reclassificar_etfs(), 0)
        self.catalogo("BOVA11", "etf")
        self.assertEqual(reclassificar_etfs(), 1)


class TestTesouroAMercado(Base):
    def setUp(self):
        super().setUp()
        import tesouro
        self.t = tesouro
        tesouro.gravar_csv(CSV)

    def mercado(self, tk):
        from lobos import consolidar_carteira
        it = next(i for i in consolidar_carteira()["itens"] if i["ticker"] == tk)
        return it, it["renda_fixa_detalhe"]

    def test_ipca_com_aporte_vale_o_preco_de_resgate(self):
        aid = self.ativo("TESOURO-IPCA35", "renda_fixa", 1, 8000, nome="Tesouro IPCA+ 2035", indexador="IPCA", taxa=7.16,
                         aplicacao="2025-06-02", vencimento="2035-05-15")
        import lancamentos
        lancamentos.movimentar_renda_fixa(aid, "aporte", 2000, "2025-11-03")
        it, rf = self.mercado("TESOURO-IPCA35")
        titulos = 8000 / 2279.12 + 2000 / 2306.35           # à mão: R$ ÷ PU de compra de cada dia
        self.assertAlmostEqual(rf["mercado"]["titulos"], round(titulos, 4), places=4)
        self.assertAlmostEqual(it["valor_atual"], round(titulos * 2613.47, 2), places=2)   # × PU de resgate de hoje
        self.assertEqual(rf["mercado"]["titulo"], "Tesouro IPCA+ 15/05/2035")
        self.assertEqual(rf["mercado"]["taxa_mercado_aa"], 7.54)
        self.assertNotEqual(it["valor_atual"], rf["valor_curva"])   # a curva continua no detalhe

    def test_resgate_sai_pelo_preco_de_venda_do_dia(self):
        aid = self.ativo("TESOURO-SELIC29", "renda_fixa", 1, 15000, nome="Tesouro Selic 2029", indexador="SELIC", taxa=0.1,
                         aplicacao="2025-06-02", vencimento="2029-03-01")
        import lancamentos
        lancamentos.movimentar_renda_fixa(aid, "resgate", 5000, "2026-12-18")
        it, rf = self.mercado("TESOURO-SELIC29")
        # o resgate de R$ 5.000 baixa o aplicado para 10.000; a aplicação inicial continua sendo 15.000
        titulos = 15000 / 16609.84 - 5000 / 20514.34
        self.assertAlmostEqual(it["valor_atual"], round(titulos * 20514.34, 2), places=2)

    def test_juros_semestrais_pelo_nome_e_vencimento_pelo_ano(self):
        self.ativo("NTNB35", "renda_fixa", 1, 4100, nome="Tesouro IPCA+ com Juros Semestrais 2035", indexador="IPCA", taxa=7,
                   aplicacao="2025-06-02", vencimento="2035-01-01")   # vencimento digitado aproximado
        it, rf = self.mercado("NTNB35")
        self.assertEqual(rf["mercado"]["titulo"], "Tesouro IPCA+ com Juros Semestrais 15/05/2035")
        self.assertAlmostEqual(it["valor_atual"], 4280.00, places=2)   # 1 título comprado a 4.100, resgate hoje 4.280

    def test_sem_data_fica_na_curva_e_diz_o_que_falta(self):
        self.ativo("TESOURO-X", "renda_fixa", 1, 5000, nome="Tesouro IPCA+ 2035", indexador="IPCA", taxa=7)
        it, rf = self.mercado("TESOURO-X")
        self.assertEqual(it["valor_atual"], rf["valor_curva"])
        self.assertIn("data da aplicação", rf["mercado"]["motivo"])

    def test_cdb_nao_tem_marcacao_a_mercado(self):
        self.ativo("CDB-X", "renda_fixa", 1, 10000, nome="CDB Banco X", indexador="CDI", taxa=100, aplicacao="2025-06-02")
        it, rf = self.mercado("CDB-X")
        self.assertNotIn("mercado", rf)
        self.assertEqual(it["valor_atual"], rf["valor_curva"])

    def test_titulo_vencido_nao_inventa_preco(self):
        r = self.t.valor_a_mercado({"classe": "renda_fixa", "nome": "Tesouro Prefixado 2024", "indexador": "PRE",
                                    "data_vencimento": "2024-01-01"}, [("2023-01-02", 900.0)], hoje=date(2026, 12, 20))
        self.assertIn("venceu", r["motivo"])

    def test_so_baixa_quando_ha_tesouro_na_carteira(self):
        with db.conectar() as c:
            c.execute("DELETE FROM ativos")
        self.assertEqual(self.t.sincronizar()["pulado"], "sem Tesouro na carteira")


class TestCurvaPorAporte(Base):
    def test_aporte_rende_so_desde_o_dia_em_que_entrou(self):
        aid = self.ativo("PRE-X", "renda_fixa", 1, 10000, nome="CDB Prefixado", indexador="PRE", taxa=12.0, aplicacao="2025-01-02")
        import lancamentos
        from renda_fixa import avaliar_renda_fixa
        lancamentos.movimentar_renda_fixa(aid, "aporte", 10000, "2026-12-01")
        from lobos import consolidar_carteira
        it = next(i for i in consolidar_carteira()["itens"] if i["ticker"] == "PRE-X")
        um = avaliar_renda_fixa(10000, "PRE", 12.0, 12.0, 4.5, data_aplicacao="2025-01-02")["valor_curva"]
        dois = avaliar_renda_fixa(10000, "PRE", 12.0, 12.0, 4.5, data_aplicacao="2026-12-01")["valor_curva"]
        self.assertAlmostEqual(it["valor_atual"], round(um + dois, 2), places=2)
        self.assertLess(it["valor_atual"], 2 * um)   # antes: os 20.000 rendiam desde 2025


if __name__ == "__main__":
    unittest.main()
