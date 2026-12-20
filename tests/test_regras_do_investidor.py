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

MOV = "Entrada/Saída;Data;Movimentação;Produto;Instituição;Quantidade;Preço unitário;Valor da Operação\n"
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

    def importar_mov(self, linhas):
        return extrato_b3.importar_extrato_b3((MOV + linhas).encode())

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


class TestCorretoraDigitada(Investidor):
    """Quem lança à mão ou cola CSV também diz a corretora; o nome digitado bate com o do extrato da B3."""

    def setUp(self):
        super().setUp()
        self.classe("WEGE3", "acao_br")
        self.importar("02/02/2024;Compra;Mercado à Vista;-;XP INVESTIMENTOS CCTVM S/A;WEGE3;300;9,00;2700,00\n"
                      "04/03/2025;Venda;Mercado à Vista;-;XP INVESTIMENTOS CCTVM S/A;WEGE3;100;12,00;1200,00\n")

    def lancar(self, corretora):
        import lancamentos
        return lancamentos.lancar("WEGE3", "compra", "2025-03-04", 100, 10.0, corretora=corretora)

    def test_xp_digitado_e_a_mesma_xp_do_extrato(self):
        self.assertTrue(self.lancar("xp")["ok"])
        dt = self.mes(2025, 3)["categorias"]["day_trade"]
        self.assertEqual((dt["resultado"], dt["imposto"]), (200.0, 40.0))

    def test_outra_corretora_digitada_e_operacao_comum(self):
        self.assertTrue(self.lancar("Nu Invest")["ok"])
        m = self.mes(2025, 3)
        self.assertEqual(m["categorias"]["day_trade"]["resultado"], 0)
        self.assertEqual(m["ganho_isento_acoes"], 300.0)   # vendeu 100 das que tinha a R$ 9, por R$ 12

    def test_sem_corretora_vai_para_a_unica_do_dia_e_avisa(self):
        self.lancar("")
        ap = imposto.apurar(2025)
        self.assertEqual(self.mes(2025, 3)["categorias"]["day_trade"]["resultado"], 200.0)
        self.assertTrue(any("sem corretora" in a for a in ap["avisos"]))

    def test_informar_depois_desfaz_o_day_trade(self):
        from dividendos import corretoras_usadas, informar_corretora
        mid = self.lancar("")["id"]
        self.assertTrue(informar_corretora(mid, "nu invest")["ok"])
        self.assertEqual(self.mes(2025, 3)["categorias"]["day_trade"]["resultado"], 0)
        self.assertEqual(corretoras_usadas(), ["XP INVESTIMENTOS CCTVM S/A", "NU INVEST"])

    def test_sem_corretora_entre_duas_corretoras_pede_a_corretora(self):
        self.importar("04/03/2025;Compra;Mercado à Vista;-;NU INVEST CORRETORA DE VALORES S.A.;WEGE3;50;10,00;500,00\n")
        self.lancar("")
        self.assertTrue(any("mais de uma corretora" in a for a in imposto.apurar(2025)["avisos"]))

    def test_csv_com_corretora_e_formato_antigo_com_moeda(self):
        from dividendos import importar_movimentacoes_csv
        r = importar_movimentacoes_csv("WEGE3,2025-03-04,compra,100,10.00,Nu Invest\nWEGE3,2025-05-02,compra,10,11.00,BRL")
        self.assertEqual(r["importados"], 2)
        with db.conectar() as c:
            linhas = [tuple(x) for x in c.execute("SELECT data, instituicao, moeda FROM movimentacoes WHERE observacao = 'CSV' ORDER BY data")]
        self.assertEqual(linhas, [("2025-03-04", "NU INVEST", "BRL"), ("2025-05-02", "", "BRL")])
        self.assertEqual(self.mes(2025, 3)["categorias"]["day_trade"]["resultado"], 0)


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


class TestMesIsentoPeloLiquido(Investidor):
    def setUp(self):
        super().setUp()
        for tk in ("WEGE3", "ABEV3", "ITUB4"):
            self.classe(tk, "acao_br")

    def test_lucro_e_prejuizo_do_mesmo_mes_se_compensam_antes_de_isentar(self):
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;WEGE3;100;40,00;4000,00\n"
                      "02/01/2025;Compra;Mercado à Vista;-;C;ABEV3;400;14,00;5600,00\n"
                      "03/03/2025;Venda;Mercado à Vista;-;C;WEGE3;100;50,00;5000,00\n"     # +1.000
                      "03/03/2025;Venda;Mercado à Vista;-;C;ABEV3;400;13,00;5200,00\n")    # −400
        m = self.mes(2025, 3)
        self.assertEqual(m["ganho_isento_acoes"], 600.0)          # antes: 1.000 isento e 400 guardados
        self.assertEqual(m["categorias"]["comum"]["prejuizo_a_compensar"], 0.0)

    def test_mes_isento_no_prejuizo_guarda_para_o_lucro_tributavel(self):
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;ABEV3;400;14,00;5600,00\n"
                      "02/01/2025;Compra;Mercado à Vista;-;C;ITUB4;1000;30,00;30000,00\n"
                      "03/03/2025;Venda;Mercado à Vista;-;C;ABEV3;400;13,00;5200,00\n"     # −400, mês isento
                      "02/06/2025;Venda;Mercado à Vista;-;C;ITUB4;1000;31,00;31000,00\n")  # +1.000, mês tributável
        self.assertEqual(self.mes(2025, 3)["categorias"]["comum"]["prejuizo_a_compensar"], 400.0)
        jun = self.mes(2025, 6)["categorias"]["comum"]
        self.assertEqual((jun["compensado"], jun["base"], jun["imposto"]), (400.0, 600.0, 90.0))


class TestJcpNoAnoDoCredito(Investidor):
    def test_jcp_creditado_em_dezembro_e_pago_em_fevereiro(self):
        self.classe("ITSA4", "acao_br")
        self.evento("ITSA4", "jcp", 20251222, valor=1.0, data_com=20251219, pagamento=20260227)
        self.importar("02/06/2025;Compra;Mercado à Vista;-;C;ITSA4;100;10,00;1000,00\n")
        d25, d26 = imposto.declaracao(2025), imposto.declaracao(2026)
        self.assertEqual(d25["tributacao_exclusiva"]["jcp_bruto"], 100.0)     # entra no ano do crédito
        self.assertEqual(d26["tributacao_exclusiva"]["jcp_bruto"], 0.0)       # não conta de novo quando cai na conta
        b25 = [b for b in d25["bens_e_direitos"] if b["grupo"] == "99"][0]
        b26 = [b for b in d26["bens_e_direitos"] if b["grupo"] == "99"][0]
        self.assertEqual((b25["codigo"], b25["situacao_anterior"], b25["situacao_atual"]), ("07", 0.0, 85.0))   # líquido de 15%
        self.assertEqual((b26["situacao_anterior"], b26["situacao_atual"]), (85.0, 0.0))


class TestObrigadoADeclarar(Investidor):
    def test_vendas_acima_de_40_mil_no_ano(self):
        self.classe("ITUB4", "acao_br")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;ITUB4;2000;30,00;60000,00\n"
                      "02/02/2025;Venda;Mercado à Vista;-;C;ITUB4;600;29,00;17400,00\n"
                      "02/03/2025;Venda;Mercado à Vista;-;C;ITUB4;600;29,00;17400,00\n"
                      "02/04/2025;Venda;Mercado à Vista;-;C;ITUB4;600;29,00;17400,00\n")
        ob = imposto.declaracao(2025)["obrigatoriedade"]
        self.assertTrue(ob["obrigado_pela_bolsa"])          # sem lucro nenhum, mas vendeu R$ 52.200
        self.assertEqual(ob["vendas_no_ano"], 52200.0)


class TestSubscricao(Investidor):
    def test_direito_de_fii_vendido_no_extrato_entra_com_custo_zero(self):
        r = self.importar("10/06/2025;Venda;Mercado à Vista;-;C;XPML12;30;2,00;60,00\n")
        self.assertEqual(r["importadas"], 1)                 # antes: descartado, lucro sumia
        v = self.vendas("XPML12")[0]
        self.assertEqual((v["custo"], v["resultado"], v["categoria"]), (0.0, 60.0, "comum"))
        self.assertFalse(any(d["ticker"] == "XPML12" for d in r["divergencias"]))

    def test_recibo_vira_compra_do_fundo_e_a_atualizacao_nao_dobra(self):
        self.classe("XPML11", "fii", "FII")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;XPML11;100;110,00;11000,00\n")
        self.importar_mov("Credito;20/06/2025;Recibo de Subscrição;XPML13 - XP MALLS;C;10;100,00;1000,00\n"
                          "Debito;15/07/2025;Atualização;XPML13 - XP MALLS;C;10;-;-\n"
                          "Credito;15/07/2025;Atualização;XPML11 - XP MALLS;C;10;-;-\n")
        p = imposto.posicao_em(imposto.processar(imposto._movimentos_completos())["posicoes"], "2025-12-31")["XPML11"]
        self.assertEqual((p["qtd"], p["custo"]), (110.0, 12000.0))


class TestIncorporacao(Investidor):
    def test_troca_de_codigo_leva_o_custo_sem_venda(self):
        self.classe("VELH3", "acao_br")
        self.classe("NOVA3", "acao_br")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;VELH3;100;20,00;2000,00\n")
        self.importar_mov("Debito;01/08/2025;Incorporação;VELH3 - VELHA SA;C;100;-;-\n"
                          "Credito;01/08/2025;Incorporação;NOVA3 - NOVA SA;C;50;-;-\n")
        pos = imposto.posicao_em(imposto.processar(imposto._movimentos_completos())["posicoes"], "2025-12-31")
        self.assertEqual(pos["NOVA3"], {"qtd": 50.0, "custo": 2000.0})
        self.assertEqual(pos.get("VELH3", {"qtd": 0.0})["qtd"], 0.0)
        self.assertEqual(self.vendas("VELH3") + self.vendas("NOVA3"), [])      # não é venda: sem imposto, sem volume
        self.importar("01/10/2025;Venda;Mercado à Vista;-;C;NOVA3;50;50,00;2500,00\n")
        self.assertEqual(self.vendas("NOVA3")[0]["resultado"], 500.0)

    def test_ponta_solta_nao_muda_nada(self):
        r = self.importar_mov("Credito;01/08/2025;Incorporação;NOVA3 - NOVA SA;C;50;-;-\n")
        self.assertEqual(r["importadas"], 0)


class TestCustosDaNota(Investidor):
    def test_custos_entram_no_preco_medio_e_saem_da_venda(self):
        import lancamentos
        from dividendos import detalhar_lancamento
        self.classe("ITUB4", "acao_br")
        self.assertTrue(lancamentos.lancar("ITUB4", "compra", "2025-01-02", 1000, 30.0, custos="10,00")["ok"])
        r = lancamentos.lancar("ITUB4", "venda", "2025-06-02", 1000, 31.0)
        detalhar_lancamento(r["id"], custos="8,00")
        v = self.vendas("ITUB4")[0]
        self.assertEqual((v["custo"], v["valor_venda"], v["resultado"]), (30010.0, 30992.0, 982.0))


class TestDarfVencido(Investidor):
    def test_multa_e_juros(self):
        with bh.conectar() as c:
            c.executemany("INSERT INTO indicador (serie, data, valor) VALUES ('selic_mensal', ?, ?)",
                          [(20250501, 1.14), (20250601, 1.10)])
        a = imposto.acrescimos_darf(1000.0, imposto.date(2025, 4, 30), imposto.date(2025, 7, 15))
        # 76 dias × 0,33% = 25,08% → teto de 20%; juros: maio 1,14 + junho 1,10 + 1% de julho
        self.assertEqual((a["dias"], a["multa_pct"], a["multa"], a["juros_pct"], a["juros"], a["total"]),
                         (76, 20.0, 200.0, 3.24, 32.4, 1232.4))
        self.assertFalse(a["juros_estimado"])
        b = imposto.acrescimos_darf(1000.0, imposto.date(2025, 4, 30), imposto.date(2025, 5, 10))
        self.assertEqual((b["multa_pct"], b["juros_pct"]), (3.3, 1.0))


class TestEtfDeRendaFixa(Investidor):
    def test_venda_nao_gera_darf_e_vai_para_exclusiva(self):
        with db.conectar() as c:
            c.execute("INSERT OR REPLACE INTO mercado_ativos (ticker, classe, subtipo, nome_empresarial, primeira_coleta_em, atualizado_em) "
                      "VALUES ('IMAB11', 'etf', 'ETF', 'IT NOW ID ETF IMA-B Fundo De Indice', ?, ?)", (db.agora_iso(), db.agora_iso()))
            c.execute("INSERT OR REPLACE INTO mercado_ativos (ticker, classe, subtipo, nome_empresarial, primeira_coleta_em, atualizado_em) "
                      "VALUES ('MATB11', 'etf', 'ETF', 'IT NOW IMAT Fundo de Indice Cotas', ?, ?)", (db.agora_iso(), db.agora_iso()))
        self.assertEqual(imposto.classificar("IMAB11")["tipo"], "etf_rf")
        self.assertEqual(imposto.classificar("MATB11")["tipo"], "etf")      # IMAT é índice de materiais, não IMA-B
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;IMAB11;200;80,00;16000,00\n"
                      "02/06/2025;Venda;Mercado à Vista;-;C;IMAB11;100;90,00;9000,00\n")
        m = self.mes(2025, 6)
        self.assertEqual((m["categorias"]["comum"]["imposto"], m["darf"], m["resultado_retido_na_fonte"]), (0.0, None, 1000.0))
        d = imposto.declaracao(2025)
        self.assertEqual(d["tributacao_exclusiva"]["etf_renda_fixa_resultado"], 1000.0)
        self.assertEqual([(b["grupo"], b["codigo"]) for b in d["bens_e_direitos"] if b["ticker"] == "IMAB11"], [("07", "08")])


class TestEtfMisto(Investidor):
    def test_etf_misto_avisa(self):
        with db.conectar() as c:
            c.execute("INSERT OR REPLACE INTO mercado_ativos (ticker, classe, subtipo, nome_empresarial, primeira_coleta_em, atualizado_em) "
                      "VALUES ('FDIV11', 'etf', 'ETF', 'Fundo de Indice Dividendos e Renda Fixa IMA-B', ?, ?)", (db.agora_iso(), db.agora_iso()))
        c = imposto.classificar("FDIV11")
        self.assertEqual((c["tipo"], c["etf_misto"]), ("etf", True))
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;FDIV11;10;100,00;1000,00\n")
        self.assertTrue(any("mistura renda fixa e ações (FDIV11)" in a for a in imposto.declaracao(2025)["avisos"]))


class TestTipoPeloHistoricoDaB3(Investidor):
    def b3(self, tk, codbdi, nome, espec="CI"):
        with bh.conectar() as c:
            c.execute("INSERT INTO ativo_b3 (ticker, nome, especificacao, codbdi, isin, primeiro_pregao, ultimo_pregao) "
                      "VALUES (?, ?, ?, ?, '', 20190101, 20250101)", (tk, nome, espec, codbdi))

    def catalogo(self, tk, classe, nome):
        with db.conectar() as c:
            c.execute("INSERT OR REPLACE INTO mercado_ativos (ticker, classe, subtipo, nome_empresarial, primeira_coleta_em, atualizado_em) "
                      "VALUES (?, ?, '', ?, ?, ?)", (tk, classe, nome, db.agora_iso(), db.agora_iso()))

    def test_fii_que_saiu_da_bolsa_paga_20(self):
        self.b3("HGPO11", "12", "FII HGPO PAX")
        self.assertEqual(imposto.classificar("HGPO11")["categoria"], "fii")
        self.importar("02/01/2024;Compra;Mercado à Vista;-;C;HGPO11;100;100,00;10000,00\n"
                      "02/06/2025;Venda;Mercado à Vista;-;C;HGPO11;100;110,00;11000,00\n")
        m = self.mes(2025, 6)
        self.assertEqual((m["categorias"]["fii"]["base"], m["categorias"]["comum"]["base"]), (1000.0, 0.0))
        self.assertFalse(any("não conseguiu identificar" in a for a in imposto.apurar(2025)["avisos"]))

    def test_b3_corrige_o_catalogo(self):
        self.b3("TTEN3", "02", "3TENTOS", "ON      NM")
        self.catalogo("TTEN3", "fiagro", "Tres Tentos Agroindustrial SA")
        self.b3("ISEN11", "14", "ISENTO MAR29")
        self.catalogo("ISEN11", "fii", "Itau Isento Marco 29 Fundo de Investimento em Cotas de Fundos Incentivados de Investimento")
        self.b3("CPHG11", "12", "FII CPHG")
        self.catalogo("CPHG11", "etf", "FII CPHG CI")
        self.b3("FNAM11", "14", "FINAM", "CI *")
        self.catalogo("FNAM11", "fii", "Fundo de Investimento da Amazonia Cotas")
        t = {tk: imposto.classificar(tk)["tipo"] for tk in ("TTEN3", "ISEN11", "CPHG11", "FNAM11")}
        self.assertEqual(t, {"TTEN3": "acao", "ISEN11": "fi_infra", "CPHG11": "fii", "FNAM11": "outro"})

    def test_papel_desconhecido_na_carteira_nao_vira_acao(self):
        with db.conectar() as c:   # o importador põe em Ações o papel que não acha no catálogo
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) "
                      "VALUES ('XYZW11', 'XYZW11', 'acao_br', 'Geral', 10, 10, 0, ?)", (db.agora_iso(),))
        c = imposto.classificar("XYZW11")
        self.assertEqual((c["tipo"], c["isencao_20k"]), ("outro", False))

    def test_sem_historico_da_b3_segue_o_catalogo(self):
        self.classe("MXRF11", "fii")
        self.assertEqual(imposto.classificar("MXRF11")["tipo"], "fii")


class TestCodigoComNumeroNaRaiz(Investidor):
    def test_extrato_traz_b3sa3_b5p211_e_bdr(self):
        self.classe("B3SA3", "acao_br")
        r = self.importar("02/01/2025;Compra;Mercado à Vista;-;C;B3SA3;100;12,00;1200,00\n"
                          "02/01/2025;Compra;Mercado Fracionário;-;C;B3SA3F;5;12,00;60,00\n"
                          "03/01/2025;Compra;Mercado à Vista;-;C;B5P211;10;100,00;1000,00\n"
                          "03/01/2025;Compra;Mercado à Vista;-;C;M1TA34;10;50,00;500,00\n")
        self.assertFalse(any("B3SA3" in k or "B5P211" in k or "M1TA34" in k for k in r.get("ignoradas", {})))
        pos = imposto.posicao_em(imposto.processar(imposto._movimentos_completos(), preco_do_dia=lambda t, d: None)["posicoes"], "2025-12-31")
        self.assertEqual({tk: p["qtd"] for tk, p in pos.items()}, {"B3SA3": 105.0, "B5P211": 10.0, "M1TA34": 10.0})

    def test_preco_reconhece_como_b3(self):
        import preco
        self.assertEqual([preco.tipo_ativo(t) for t in ("B3SA3", "B5P211", "M1TA34", "AAPL")], ["b3", "b3", "b3", "exterior"])


class TestJcpNaViradaDoAno(Investidor):
    def test_jcp_creditado_em_dezembro_e_pago_no_ano_seguinte_entra_uma_vez(self):
        self.classe("ITUB4", "acao_br")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;ITUB4;100;30,00;3000,00\n")
        self.evento("ITUB4", "jcp", 20251222, valor=1.00, data_com=20251219, pagamento=20260415)
        self.importar_mov("Credito;15/04/2026;Juros Sobre Capital Próprio;ITUB4 - ITAU;C;100;1,00;85,00\n")
        self.assertEqual(imposto.declaracao(2025)["tributacao_exclusiva"]["jcp_bruto"], 100.0)
        self.assertEqual(imposto.declaracao(2026)["tributacao_exclusiva"]["jcp_bruto"], 0)

    def test_dividendo_acima_de_50_mil_aprovado_em_2025_nao_retem(self):
        self.classe("PETR4", "acao_br")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;PETR4;100000;30,00;3000000,00\n")
        self.evento("PETR4", "dividendo", 20251216, valor=1.00, data_com=20251215, pagamento=20260310)   # aprovado em 2025
        self.evento("PETR4", "dividendo", 20260311, valor=1.00, data_com=20260310, pagamento=20260420)   # aprovado em 2026
        provs = {p["pagamento"]: p["irrf"] for p in imposto.declaracao(2026)["proventos"]}
        self.assertEqual(provs, {"2026-03-10": 0.0, "2026-04-20": 10000.0})

    def test_data_de_aprovacao_da_b3_manda(self):
        import bolsa_eventos as be
        bruto = ('"[{\\"cashDividends\\":[{\\"label\\":\\"DIVIDENDO\\",\\"approvedOn\\":\\"09/12/2025\\",\\"lastDatePrior\\":\\"10/03/2026\\",'
                 '\\"paymentDate\\":\\"20/04/2026\\",\\"rate\\":\\"1,00\\",\\"isinCode\\":\\"BRPETRACNPR6\\"}]}]"').encode()
        regs = be.interpretar_aprovacoes_b3(bruto)
        self.assertEqual([(r["isin"], r["tipo"], r["data_com"], r["aprovado_em"]) for r in regs], [("BRPETRACNPR6", "dividendo", 20260310, 20251209)])
        with bh.conectar() as c:
            c.execute("INSERT INTO ativo_b3 (ticker, nome, especificacao, codbdi, isin, primeiro_pregao, ultimo_pregao) "
                      "VALUES ('PETR4', 'PETROBRAS', 'PN', '02', 'BRPETRACNPR6', 20000101, 20261218)")
            c.execute("INSERT INTO aprovacao_b3 (isin, tipo, data_com, data_pagamento, aprovado_em, valor) VALUES ('BRPETRACNPR6', 'dividendo', 20260310, 20260420, 20251209, 1.0)")
        ba._APROVACOES.clear()
        self.classe("PETR4", "acao_br")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;PETR4;100000;30,00;3000000,00\n")
        self.evento("PETR4", "dividendo", 20260311, valor=1.00, data_com=20260310, pagamento=20260420)   # data com 2026, aprovado em 2025
        self.assertEqual([p["irrf"] for p in imposto.declaracao(2026)["proventos"]], [0.0])

    def test_data_com_estimada_e_o_pregao_anterior(self):
        self.assertEqual([imposto._dia_util_anterior(d) for d in (20250303, 20260102)], [20250228, 20251230])


class TestOpcoes(Investidor):
    """Opções pela regra da Receita: prêmio é resultado quando a posição fecha (venda, recompra ou vencimento); no
    exercício, ele entra no custo ou no valor de venda da ação."""
    def setUp(self):
        super().setUp()
        self.classe("PETR4", "acao_br")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;XP;PETR4;100;30,00;3000,00\n")

    def cats(self, ano, m):
        return self.mes(ano, m)["categorias"]

    def test_venda_coberta_que_vira_po(self):
        r = self.importar("01/12/2025;Venda;Opção de Compra;16/01/2026;XP;PETRA350;100;1,00;100,00\n")
        self.assertEqual(r["opcoes_importadas"], 1)
        self.assertEqual(self.importar("01/12/2025;Venda;Opção de Compra;16/01/2026;XP;PETRA350;100;1,00;100,00\n")["opcoes_importadas"], 0)
        self.assertEqual(self.cats(2025, 12)["comum"]["resultado"], 0.0)       # lançou: resultado só no fechamento
        self.assertEqual(self.cats(2026, 1)["comum"]["resultado"], 100.0)      # virou pó em 16/01: o prêmio é lucro
        self.assertEqual(self.mes(2025, 12)["vendas_total"], 100.0)            # a venda da opção conta no mês em que foi feita

    def test_venda_coberta_exercida_soma_o_premio_na_venda_da_acao(self):
        self.importar("01/12/2025;Venda;Opção de Compra;16/01/2026;XP;PETRA350;100;1,00;100,00\n"
                      "16/01/2026;Venda;Exercício de Opção de Compra;-;XP;PETRA350E;100;35,00;3500,00\n")
        v = [x for x in self.vendas("PETR4")]
        self.assertEqual([(x["valor_venda"], x["custo"], x["resultado"]) for x in v], [(3600.0, 3000.0, 600.0)])
        m = self.mes(2026, 1)
        self.assertEqual((m["ganho_isento_acoes"], m["categorias"]["comum"]["resultado"]), (600.0, 0.0))   # ação abaixo de R$ 20 mil

    def test_compra_e_venda_de_opcao(self):
        self.importar("05/03/2025;Compra;Opção de Compra;17/10/2025;XP;PETRJ320;100;2,00;200,00\n"
                      "20/05/2025;Venda;Opção de Compra;17/10/2025;XP;PETRJ320;100;3,00;300,00\n")
        self.assertEqual(self.cats(2025, 5)["comum"]["resultado"], 100.0)

    def test_lancador_recompra(self):
        self.importar("05/03/2025;Venda;Opção de Venda;17/10/2025;XP;PETRV280;100;1,50;150,00\n"
                      "20/05/2025;Compra;Opção de Venda;17/10/2025;XP;PETRV280;100;0,50;50,00\n")
        self.assertEqual((self.cats(2025, 3)["comum"]["resultado"], self.cats(2025, 5)["comum"]["resultado"]), (0.0, 100.0))

    def test_opcao_comprada_que_vence_vira_prejuizo(self):
        self.importar("05/03/2025;Compra;Opção de Compra;21/03/2025;XP;PETRC400;100;0,80;80,00\n")
        self.assertEqual(self.cats(2025, 3)["comum"]["resultado"], -80.0)

    def test_titular_que_exerce_compra_com_o_premio_no_custo(self):
        self.importar("05/03/2025;Compra;Opção de Compra;21/03/2025;XP;PETRC300;100;1,00;100,00\n"
                      "21/03/2025;Compra;Exercício de Opção de Compra;-;XP;PETRC300E;100;30,00;3000,00\n")
        pos = imposto.posicao_em(imposto.processar(imposto._movimentos_completos(), preco_do_dia=lambda t, d: None)["posicoes"], "2025-12-31")
        self.assertEqual((pos["PETR4"]["qtd"], round(pos["PETR4"]["custo"], 2)), (200.0, 6100.0))   # 3.000 + 3.000 + 100 de prêmio
        self.assertNotIn("PETRC300", pos)
        self.assertEqual(self.cats(2025, 3)["comum"]["resultado"], 0.0)       # exercida: a opção não dá resultado

    def test_exercicio_com_o_codigo_da_acao_acha_a_opcao(self):
        self.importar("01/12/2025;Venda;Opção de Compra;16/01/2026;XP;PETRA350;100;1,00;100,00\n"
                      "16/01/2026;Venda;Exercício de Opção de Compra;-;XP;PETR4;100;35,00;3500,00\n")
        self.assertEqual([x["valor_venda"] for x in self.vendas("PETR4")], [3600.0])
        self.assertEqual(self.cats(2026, 1)["comum"]["resultado"], 0.0)       # a opção saiu no exercício, não virou pó

    def test_opcao_nao_vira_posicao_da_carteira(self):
        self.importar("05/03/2025;Compra;Opção de Compra;17/10/2025;XP;PETRJ320;100;2,00;200,00\n")
        extrato_b3.montar_carteira_do_livro()
        with db.conectar() as c:
            self.assertEqual({r[0] for r in c.execute("SELECT ticker FROM ativos")}, {"PETR4"})


class TestProventosDoExtrato(Investidor):
    def setUp(self):
        super().setUp()
        self.classe("PETR4", "acao_br")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;PETR4;100;30,00;3000,00\n")

    def test_valor_do_extrato_manda_e_a_memoria_vira_estimativa(self):
        self.evento("PETR4", "dividendo", 20250602, valor=1.00, data_com=20250530, pagamento=20250620)
        r = self.importar_mov("Credito;20/06/2025;Dividendo;PETR4 - PETROBRAS;C;100;1,10;110,00\n")
        self.assertEqual(r["proventos_do_extrato"], 1)
        self.assertEqual(self.importar_mov("Credito;20/06/2025;Dividendo;PETR4 - PETROBRAS;C;100;1,10;110,00\n")["proventos_do_extrato"], 0)
        d = imposto.declaracao(2025)
        self.assertEqual(d["rendimentos_isentos"]["dividendos"], 110.0)
        p = d["proventos"][0]
        self.assertTrue(p["conferido_extrato"])
        self.assertEqual(p["memoria_bruto"], 100.0)
        self.assertTrue(any("conferidos com o extrato" in a and "estimado R$ 100,00" in a for a in d["avisos"]))

    def test_jcp_do_extrato_vem_liquido(self):
        self.evento("PETR4", "jcp", 20250602, valor=1.00, data_com=20250530, pagamento=20250620)
        self.importar_mov("Credito;20/06/2025;Juros Sobre Capital Próprio;PETR4 - PETROBRAS;C;100;1,00;85,00\n")
        te = imposto.declaracao(2025)["tributacao_exclusiva"]
        self.assertEqual((te["jcp_bruto"], te["jcp_irrf"], te["jcp_liquido"]), (100.0, 15.0, 85.0))

    def test_jcp_com_valor_por_papel_liquido(self):
        self.evento("PETR4", "jcp", 20250602, valor=1.00, data_com=20250530, pagamento=20250620)
        self.importar_mov("Credito;20/06/2025;Juros Sobre Capital Próprio;PETR4 - PETROBRAS;C;100;0,85;85,00\n")
        te = imposto.declaracao(2025)["tributacao_exclusiva"]
        self.assertEqual((te["jcp_bruto"], te["jcp_irrf"], te["jcp_liquido"]), (100.0, 15.0, 85.0))

    def test_pagamento_que_so_o_extrato_tem_entra(self):
        self.importar_mov("Credito;20/09/2025;Dividendo;PETR4 - PETROBRAS;C;100;0,50;50,00\n")
        d = imposto.declaracao(2025)
        self.assertEqual(d["rendimentos_isentos"]["dividendos"], 50.0)
        self.assertTrue(d["proventos"][0]["so_no_extrato"])


class TestRendaFixaNaDeclaracao(Investidor):
    def test_cdb_e_lci_com_codigos_e_valor_aplicado_em_31_12(self):
        import lancamentos
        with db.conectar() as c:
            for tk, nome, ap in (("CDB BANCO X", "CDB Banco X 110% CDI", "2024-03-10"), ("LCI BANCO Y", "LCI Banco Y", "2025-02-01")):
                c.execute("INSERT INTO ativos (ticker, nome, classe, quantidade, preco_medio, indexador, data_aplicacao, criado_em) "
                          "VALUES (?, ?, 'renda_fixa', 1, 10000, 'CDI', ?, ?)", (tk, nome, ap, db.agora_iso()))
            aid = c.execute("SELECT id FROM ativos WHERE ticker = 'CDB BANCO X'").fetchone()[0]
        lancamentos.movimentar_renda_fixa(aid, "aporte", 5000, "2025-06-01")
        bens = {b["ticker"]: b for b in imposto.declaracao(2025)["bens_e_direitos"]}
        cdb, lci = bens["CDB BANCO X"], bens["LCI BANCO Y"]
        self.assertEqual((cdb["grupo"], cdb["codigo"], cdb["situacao_anterior"], cdb["situacao_atual"]), ("04", "02", 10000.0, 15000.0))
        self.assertEqual((lci["grupo"], lci["codigo"], lci["situacao_anterior"], lci["situacao_atual"]), ("04", "03", 0.0, 10000.0))


class TestAbaProventosComOExtrato(Investidor):
    def test_aba_proventos_mostra_o_valor_do_extrato(self):
        from dividendos import aplicar_extrato_nos_proventos, registrar_provento
        self.classe("PETR4", "acao_br")
        self.importar("02/01/2025;Compra;Mercado à Vista;-;C;PETR4;100;30,00;3000,00\n")
        registrar_provento("PETR4", "dividendo", 1.0, data_com="2025-05-30", data_ex="2025-06-02", data_pagamento="2025-06-20", status="PAGAMENTO_CONFIRMADO")
        self.importar_mov("Credito;20/06/2025;Dividendo;PETR4 - PETROBRAS;C;100;1,10;110,00\n")
        with db.conectar() as c:
            r = c.execute("SELECT valor_bruto, valor_liquido, evidencia_pagamento FROM proventos WHERE ticker = 'PETR4'").fetchone()
        self.assertEqual((r[0], r[1], r[2]), (110.0, 110.0, "Extrato de Movimentação da B3"))


if __name__ == "__main__":
    unittest.main()
