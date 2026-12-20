"""O imposto conferido como um investidor confere: cada teste é uma situação real da vida de quem investe na B3,
com o valor certo calculado à mão pela regra da Receita (regras_ir.py), e não pelo que o código já fazia."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import bolsa_ajuste as ba  # noqa: E402
import bolsa_historica as bh  # noqa: E402
import db  # noqa: E402
import extrato_b3  # noqa: E402
import imposto  # noqa: E402
import regras_ir  # noqa: E402

NEG = "Data do Negócio;Tipo de Movimentação;Mercado;Prazo/Vencimento;Instituição;Código de Negociação;Quantidade;Preço;Valor\n"


class Investidor(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.p = str(Path(pasta.name) / "t.db")
        env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": self.p, "CARTEIRADA_BOLSA_DB_PATH": str(Path(pasta.name) / "bolsa.db"),
                                           "CARTEIRADA_CACHE_VIVO_DIR": str(Path(pasta.name) / "vivo")})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(db_path=self.p, popular_exemplos=False)
        rede_fora = mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede no teste"))
        rede_fora.start()
        self.addCleanup(rede_fora.stop)
        ba._NAO_EMPRESA.clear()

    def classe(self, tk, classe, subtipo=""):
        with db.conectar() as c:
            c.execute("INSERT OR REPLACE INTO mercado_ativos (ticker, classe, subtipo, primeira_coleta_em, atualizado_em) VALUES (?, ?, ?, ?, ?)",
                      (tk, classe, subtipo, db.agora_iso(), db.agora_iso()))

    def evento(self, tk, tipo, data_ex, valor=None, fator=None, data_com=None, pagamento=None):
        with bh.conectar() as c:
            c.execute("INSERT INTO evento (ticker, tipo, tipo_original, data_com, data_ex, data_pagamento, valor, fator, proporcao, fonte, chave) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', 'fundamentus', ?)",
                      (tk, tipo, tipo, data_com, data_ex, pagamento, valor, fator, f"{tk}-{tipo}-{data_ex}-{valor}-{fator}"))

    def importar(self, linhas):
        return extrato_b3.importar_extrato_b3((NEG + linhas).encode())

    def vendas(self, tk):
        return [v for v in imposto.processar(imposto._movimentos_completos(), preco_do_dia=lambda t, d: None)["vendas"] if v["ticker"] == tk]

    def mes(self, ano, m):
        return [x for x in imposto.apurar(ano)["meses"] if x["mes"] == f"{ano}-{m:02d}"][0]


class TestDayTradeSoNaMesmaCorretora(Investidor):
    def test_trocar_de_corretora_no_mesmo_dia_e_operacao_comum(self):
        self.classe("WEGE3", "acao_br")
        self.importar("02/02/2024;Compra;Mercado à Vista;-;CORRETORA VELHA;WEGE3;300;9,00;2700,00\n"
                      "04/03/2025;Venda;Mercado à Vista;-;CORRETORA VELHA;WEGE3;300;10,50;3150,00\n"
                      "04/03/2025;Compra;Mercado à Vista;-;CORRETORA NOVA;WEGE3;300;10,40;3120,00\n")
        v = self.vendas("WEGE3")
        self.assertEqual(len(v), 1)
        self.assertFalse(v[0]["day_trade"])
        self.assertEqual((v[0]["custo"], v[0]["resultado"]), (2700.0, 450.0))   # vendeu as que já tinha, a R$ 9
        m = self.mes(2025, 3)
        self.assertEqual(m["ganho_isento_acoes"], 450.0)                       # vendas do mês abaixo de R$ 20 mil
        self.assertEqual(m["categorias"]["day_trade"]["resultado"], 0)
        p = imposto.posicao_em(imposto.processar(imposto._movimentos_completos())["posicoes"], "2025-12-31")["WEGE3"]
        self.assertAlmostEqual(p["custo"] / p["qtd"], 10.40)                   # preço médio novo é o da compra nova

    def test_mesma_corretora_continua_day_trade(self):
        self.classe("WEGE3", "acao_br")
        self.importar("02/02/2024;Compra;Mercado à Vista;-;CORRETORA A;WEGE3;300;9,00;2700,00\n"
                      "04/03/2025;Compra;Mercado à Vista;-;CORRETORA A;WEGE3;100;10,00;1000,00\n"
                      "04/03/2025;Venda;Mercado à Vista;-;CORRETORA A;WEGE3;100;12,00;1200,00\n")
        m = self.mes(2025, 3)
        self.assertEqual(m["categorias"]["day_trade"]["resultado"], 200.0)
        self.assertEqual(m["categorias"]["day_trade"]["imposto"], 40.0)

    def test_reimportar_completa_a_corretora_das_linhas_antigas(self):
        with db.conectar() as c:
            c.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, observacao, criado_em) "
                      "VALUES ('WEGE3', '2025-03-04', 'venda', 300, 10.5, 3150, 'B3 negociação', ?)", (db.agora_iso(),))
        r = self.importar("04/03/2025;Venda;Mercado à Vista;-;CORRETORA VELHA;WEGE3;300;10,50;3150,00\n")
        self.assertEqual(r["importadas"], 0)
        with db.conectar() as c:
            self.assertEqual(c.execute("SELECT instituicao FROM movimentacoes").fetchone()[0], "CORRETORA VELHA")


class TestAmortizacaoDeFundo(Investidor):
    def test_amortizacao_abate_o_custo_das_cotas(self):
        self.classe("XPTO11", "fii", "FII")
        self.evento("XPTO11", "amortizacao", 20261106, valor=5.80, pagamento=20261123)
        self.importar("05/01/2026;Compra;Mercado à Vista;-;C;XPTO11;100;100,00;10000,00\n"
                      "01/12/2026;Venda;Mercado à Vista;-;C;XPTO11;100;95,00;9500,00\n")
        v = self.vendas("XPTO11")[0]
        self.assertEqual((v["custo"], v["resultado"], v["categoria"]), (9420.0, 80.0, "fii"))
        self.assertEqual(self.mes(2026, 12)["categorias"]["fii"]["imposto"], 16.0)   # antes: prejuízo de R$ 500

    def test_quem_comprou_depois_da_data_ex_nao_abate(self):
        self.classe("XPTO11", "fii", "FII")
        self.evento("XPTO11", "amortizacao", 20261106, valor=5.80)
        self.importar("10/11/2026;Compra;Mercado à Vista;-;C;XPTO11;100;100,00;10000,00\n")
        p = imposto.posicao_em(imposto.processar(imposto._movimentos_completos())["posicoes"], "2026-12-31")["XPTO11"]
        self.assertEqual(p["custo"], 10000.0)


class TestDireitoDeSubscricao(Investidor):
    def test_direito_recebido_e_vendido_tem_custo_zero_e_sem_isencao(self):
        self.importar("10/06/2025;Venda;Mercado à Vista;-;C;MGLU1;50;0,40;20,00\n")
        v = self.vendas("MGLU1")[0]
        self.assertEqual((v["custo"], v["resultado"], v["isencao_20k"]), (0.0, 20.0, False))
        self.assertEqual(self.mes(2025, 6)["categorias"]["comum"]["resultado"], 20.0)

    def test_regra(self):
        self.assertTrue(regras_ir.eh_direito_de_subscricao("ITSA2"))
        self.assertFalse(regras_ir.eh_direito_de_subscricao("ITSA4"))
        self.assertFalse(regras_ir.eh_direito_de_subscricao("TAEE11"))


class TestBonificacaoComCusto(Investidor):
    def test_custo_informado_entra_no_preco_medio(self):
        self.classe("BLAU3", "acao_br")
        self.evento("BLAU3", "bonificacao", 20260106, fator=1.3)
        self.importar("02/06/2025;Compra;Mercado à Vista;-;C;BLAU3;100;10,00;1000,00\n")
        self.assertEqual([b["ticker"] for b in imposto.apurar(2026)["bonificacoes_sem_custo"]], ["BLAU3"])
        self.assertTrue(imposto.informar_custo_bonificacao([{"ticker": "BLAU3", "data": "2026-01-06", "custo": "4,00"}])["ok"])
        p = imposto.posicao_em(imposto.processar(imposto._movimentos_completos())["posicoes"], "2026-12-31")["BLAU3"]
        self.assertEqual((p["qtd"], p["custo"]), (130.0, 1120.0))
        self.assertEqual(imposto.apurar(2026)["bonificacoes_sem_custo"], [])


class TestDeclaracaoPorTipoDePapel(Investidor):
    def test_dividendo_de_bdr_nao_e_isento_e_codigos_de_bens(self):
        self.classe("AAPL34", "bdr", "BDR")
        self.classe("VGIA11", "fiagro", "FIAGRO")
        self.classe("PETR4", "acao_br")
        self.evento("AAPL34", "dividendo", 20260311, valor=0.5, data_com=20260310, pagamento=20260325)
        self.evento("PETR4", "dividendo", 20260311, valor=1.0, data_com=20260310, pagamento=20260325)
        self.importar("02/01/2026;Compra;Mercado à Vista;-;C;AAPL34;10;60,00;600,00\n"
                      "02/01/2026;Compra;Mercado à Vista;-;C;PETR4;10;35,00;350,00\n"
                      "02/01/2026;Compra;Mercado à Vista;-;C;VGIA11;10;9,00;90,00\n")
        d = imposto.declaracao(2026)
        self.assertEqual(d["rendimentos_isentos"]["dividendos"], 10.0)            # só a PETR4
        self.assertEqual(d["tributaveis_exterior"], {"bdr_dividendos": 5.0, "papeis": ["AAPL34"]})
        bens = {b["ticker"]: (b["grupo"], b["codigo"]) for b in d["bens_e_direitos"]}
        self.assertEqual(bens, {"AAPL34": ("04", "04"), "PETR4": ("03", "01"), "VGIA11": ("07", "02")})

    def test_etf_vendido_abaixo_de_20_mil_paga_15(self):
        self.classe("BOVA11", "etf", "ETF")
        self.importar("02/02/2026;Compra;Mercado à Vista;-;C;BOVA11;100;120,00;12000,00\n"
                      "02/03/2026;Venda;Mercado à Vista;-;C;BOVA11;100;136,00;13600,00\n")
        m = self.mes(2026, 3)
        self.assertEqual((m["categorias"]["comum"]["resultado"], m["categorias"]["comum"]["imposto"], m["ganho_isento_acoes"]), (1600.0, 240.0, 0.0))


if __name__ == "__main__":
    unittest.main()
