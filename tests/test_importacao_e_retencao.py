"""Importar os dois extratos da B3 (ou colar o mesmo CSV duas vezes) não dobra a posição; a fração que a B3 leiloa
entra com o preço do leilão; a retenção de 10% sobre dividendos acima de R$ 50 mil no mês da mesma empresa vale nas
telas e nas linhas gravadas; a cotação da API própria não some quando ela falha numa rodada."""
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import bolsa_ajuste as ba  # noqa: E402
import coletor  # noqa: E402
import db  # noqa: E402
import dividendos  # noqa: E402
import extrato_b3  # noqa: E402
import imposto  # noqa: E402

NEG = "Data do Negócio;Tipo de Movimentação;Mercado;Prazo/Vencimento;Instituição;Código de Negociação;Quantidade;Preço;Valor\n"
MOV = "Entrada/Saída;Data;Movimentação;Produto;Instituição;Quantidade;Preço unitário;Valor da Operação\n"
SEM_COTACAO = lambda tk, dia: None  # noqa: E731


class Base(unittest.TestCase):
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

    def qtd(self, tk):
        return round(sum(m["quantidade"] * (1 if m["tipo"] == "compra" else -1) for m in imposto._movimentos()
                         if m["ticker"] == tk and m["tipo"] in ("compra", "venda")), 6)

    def importar(self, texto):
        return extrato_b3.importar_extrato_b3(texto.encode())


class TestDoisExtratosSemDuplicar(Base):
    NEGOCIOS = NEG + "03/02/2025;Compra;Mercado à Vista;-;C;PETR4;100;36,00;3600,00\n03/02/2025;Compra;Mercado à Vista;-;C;PETR4;50;36,10;1805,00\n"
    LIQUIDACAO = MOV + "Credito;05/02/2025;Transferência - Liquidação;PETR4 - PETROBRAS;C;150;36,03;5405,00\n"

    def test_negociacao_depois_movimentacao_depois_negociacao(self):
        self.importar(self.NEGOCIOS)
        r = self.importar(self.LIQUIDACAO)
        self.assertEqual(r["importadas"], 0)
        self.importar(self.NEGOCIOS)
        self.assertEqual(self.qtd("PETR4"), 150)

    def test_movimentacao_primeiro(self):
        self.importar(self.LIQUIDACAO)
        r = self.importar(self.NEGOCIOS)
        self.assertEqual((r["importadas"], r["repetidas"]), (0, 2))
        self.assertEqual(self.qtd("PETR4"), 150)

    def test_negocio_que_o_livro_nao_tinha_entra(self):
        self.importar(MOV + "Credito;07/04/2025;Transferência - Liquidação;VALE3 - VALE;C;300;55,00;16500,00\n")
        self.importar(NEG + "03/04/2025;Compra;Mercado à Vista;-;C;VALE3;200;55,00;11000,00\n"
                            "03/04/2025;Compra;Mercado à Vista;-;C;VALE3;100;55,00;5500,00\n"
                            "03/04/2025;Compra;Mercado à Vista;-;C;VALE3;100;55,00;5500,00\n")
        self.assertEqual(self.qtd("VALE3"), 400)

    def test_duas_compras_iguais_no_mesmo_dia_valem(self):
        self.importar(NEG + "03/02/2025;Compra;Mercado à Vista;-;C;ITSA4;100;10,00;1000,00\n03/02/2025;Compra;Mercado à Vista;-;C;ITSA4;100;10,00;1000,00\n")
        self.assertEqual(self.qtd("ITSA4"), 200)

    def test_liquidacao_antes_de_maio_de_2019_era_d_mais_3(self):
        linhas = [l.split(";") for l in (MOV + "Credito;10/12/2018;Transferência - Liquidação;ITUB4 - ITAU;C;10;30,00;300,00\n"
                                               "Credito;31/05/2019;Transferência - Liquidação;ITUB4 - ITAU;C;10;30,00;300,00\n").strip().split("\n")]
        datas = [m["data"] for m in extrato_b3.interpretar(linhas)["movs"]]
        self.assertEqual(datas, ["2018-12-05", "2019-05-29"])


class TestDigitadoAMaoEDepoisExtrato(Base):
    def carteira(self, tk, q, pm):
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES (?,?,'acao_br','x',?,?,0,?)",
                      (tk, tk, q, pm, db.agora_iso()))

    def test_extrato_que_explica_tudo_substitui_a_posicao_digitada(self):
        import lancamentos
        self.carteira("VALE3", 100, 60)
        lancamentos.registrar_inicial("VALE3", "2024-01-10")
        r = self.importar(NEG + "10/01/2024;Compra;Mercado à Vista;-;C;VALE3;60;58,00;3480,00\n05/03/2025;Compra;Mercado à Vista;-;C;VALE3;40;62,00;2480,00\n")
        self.assertEqual((r["posicao_digitada_substituida"], r["posicao_digitada_mantida"], r["divergencias"]), (["VALE3"], [], []))
        self.assertEqual(self.qtd("VALE3"), 100)   # antes: 100 digitadas + 100 do extrato

    def test_extrato_de_um_periodo_so_mantem_o_que_veio_antes(self):
        import lancamentos
        self.carteira("PETR4", 100, 60)
        lancamentos.registrar_inicial("PETR4", "2022-01-10")
        r = self.importar(NEG + "02/05/2024;Compra;Mercado à Vista;-;C;PETR4;30;38,00;1140,00\n")
        self.assertEqual(r["posicao_digitada_mantida"], ["PETR4"])
        self.assertEqual(self.qtd("PETR4"), 100)
        p = imposto.posicao_em(imposto.processar(imposto._movimentos())["posicoes"], "2026-12-31")["PETR4"]
        self.assertAlmostEqual(p["custo"] / p["qtd"], 60.0, places=4)   # o preço médio digitado continua valendo


class TestCsvColado(Base):
    def test_sem_cabecalho_como_a_tela_pede_e_sem_duplicar(self):
        a = dividendos.importar_movimentacoes_csv("BBAS3,2025-04-01,compra,80,25\nBBAS3,10/04/2025,compra,20,26")
        b = dividendos.importar_movimentacoes_csv("BBAS3,2025-04-01,compra,80,25\nBBAS3,10/04/2025,compra,20,26")
        self.assertEqual((a["importados"], b["importados"], b["repetidas"]), (2, 0, 2))
        self.assertEqual(self.qtd("BBAS3"), 100)

    def test_com_cabecalho_e_ponto_e_virgula(self):
        r = dividendos.importar_movimentacoes_csv("ticker;data;tipo;quantidade;preco_unitario\nWEGE3;2025-04-01;compra;10;40,50")
        self.assertEqual(r["importados"], 1)
        self.assertEqual(imposto._movimentos()[0]["preco_unitario"], 40.5)

    def test_compra_e_venda_sem_preco_sao_recusadas(self):
        r = dividendos.importar_movimentacoes_csv("BBAS3,2025-04-01,compra,80,0\nBBAS3,2025-04-02,venda,10,0")
        self.assertEqual((r["importados"], r["erros"]), (0, 2))
        self.assertIn("sem preço", r["detalhes"][0])

    def test_data_invalida_nao_grava(self):
        self.assertFalse(dividendos.registrar_movimentacao("BBAS3", "2025-13-45", "compra", 1, 10)["ok"])
        self.assertEqual(dividendos.registrar_movimentacao("BBAS3", "10/04/2025", "compra", 1, 10)["data"], "2025-04-10")


class TestFracaoLeiloada(Base):
    def vendas(self, tk, preco=SEM_COTACAO):
        return [v for v in imposto.processar(imposto._movimentos(), preco_do_dia=preco)["vendas"] if v["ticker"] == tk]

    def test_preco_do_leilao_no_mesmo_arquivo(self):
        self.importar(NEG + "10/01/2024;Compra;Mercado à Vista;-;C;ITSA4;105;10,00;1050,00\n")
        self.importar(MOV + "Credito;20/12/2024;Bonificação em Ativos;ITSA4 - ITAUSA;C;10,5;-;-\n"
                            "Debito;20/12/2024;Fração em Ativos;ITSA4 - ITAUSA;C;0,5;-;-\n"
                            "Credito;15/01/2025;Leilão de Fração;ITSA4 - ITAUSA;C;0,5;10,20;5,10\n")
        v = self.vendas("ITSA4")
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0]["valor_venda"], 5.10)
        self.assertGreater(v[0]["resultado"], 0)   # antes: venda a R$ 0 e prejuízo do tamanho do custo

    def test_linha_antiga_sem_preco_nao_vira_prejuizo(self):
        dividendos.registrar_movimentacao("WEGE3", "2024-01-10", "compra", 21, 40.0)
        dividendos.registrar_movimentacao("WEGE3", "2024-06-03", "venda", 0.5, 0)
        v = self.vendas("WEGE3")
        self.assertIsNone(v[0]["resultado"])
        self.assertTrue(v[0]["sem_preco"])
        mes = [m for m in imposto.apurar(2024, imposto._movimentos())["meses"] if m["mes"] == "2024-06"][0]
        self.assertTrue(mes["incompleto"])
        self.assertEqual(mes["categorias"]["comum"]["resultado"], 0)
        self.assertEqual(self.vendas("WEGE3", preco=lambda tk, dia: 42.0)[0]["resultado"], 1.0)

    def test_leilao_importado_depois_corrige_a_linha_antiga(self):
        dividendos.registrar_movimentacao("WEGE3", "2024-01-10", "compra", 21, 40.0)
        dividendos.registrar_movimentacao("WEGE3", "2024-06-03", "venda", 0.5, 0)
        r = self.importar(MOV + "Credito;01/07/2024;Leilão de Fração;WEGE3 - WEG;C;0,5;41,00;20,50\n")
        self.assertEqual(r["precos_corrigidos"], 1)
        self.assertEqual(self.vendas("WEGE3")[0]["resultado"], 0.5)


class TestRetencaoDeDezPorCento(Base):
    def ativo(self, tk, q):
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES (?,?,'acao_br','x',?,10,0,?)",
                      (tk, tk, q, db.agora_iso()))

    def test_regra(self):
        acima = ba.dividendos_acima_do_limite([("BBDC3", "dividendo", "2026-03-20", 40000, False), ("BBDC4", "dividendo", "2026-03-25", 20000, False),
                                               ("TAEE11", "dividendo", "2026-03-20", 49000, False), ("BBDC4", "dividendo", "2026-04-20", 20000, False),
                                               ("ITUB4", "jcp", "2026-03-20", 90000, False), ("HGLG11", "dividendo", "2026-03-20", 90000, True),
                                               ("PETR4", "dividendo", "2025-03-20", 90000, False)])
        self.assertEqual(acima, {("BBDC", "2026-03")})
        self.assertEqual(ba.ir_provento("BBDC4", "dividendo", "2026-03-25", acima), 0.10)
        self.assertEqual(ba.ir_provento("BBDC4", "dividendo", "2026-04-20", acima), 0.0)
        self.assertEqual(ba.ir_provento("ITUB4", "jcp", "2026-03-20", acima), 0.175)

    def test_aba_proventos_e_linhas_gravadas(self):
        for tk, q in (("BBDC3", 40000), ("BBDC4", 20000), ("TAEE11", 1000)):
            self.ativo(tk, q)
            dividendos.registrar_provento(tk, "dividendo", 1.0, data_com="2026-03-02", data_ex="2026-03-03", data_pagamento="2026-03-20", status="PAGO", fonte="teste")
        dividendos.registrar_provento("BBDC4", "dividendo", 1.0, data_com="2026-04-01", data_ex="2026-04-02", data_pagamento="2026-04-20", status="PAGO", fonte="teste")
        d = dividendos.dashboard_dividendos()["indicadores"]
        if d["recebidos_ano_bruto"]:   # o ano corrente do teste é 2026 ou o pagamento conta em "acumulados"
            self.assertAlmostEqual(d["recebidos_ano_ir"], 6000.0, places=2)
        self.assertAlmostEqual(d["acumulados_ir"], 6000.0, places=2)
        dividendos.aplicar_limite_dividendos()
        gravado = dict(((r[0], r[1]), r[2]) for r in sqlite3.connect(self.p).execute(
            "SELECT ticker, SUBSTR(data_pagamento, 1, 7), aliquota_ir_pct FROM proventos"))
        self.assertEqual(gravado, {("BBDC3", "2026-03"): 10.0, ("BBDC4", "2026-03"): 10.0, ("BBDC4", "2026-04"): 0.0, ("TAEE11", "2026-03"): 0.0})

    def test_jcp_antigo_gravado_a_15_vira_17_e_meio(self):
        self.ativo("PETR4", 100)
        with db.conectar() as c:
            aid = c.execute("SELECT id FROM ativos WHERE ticker = 'PETR4'").fetchone()[0]
            c.execute("""INSERT INTO proventos (ativo_id, ticker, emissor_id, data_coleta, tipo_evento, data_com, data_pagamento, valor_por_ativo, moeda, valor_bruto,
                         valor_liquido, imposto_retido, quantidade_elegivel, status, aliquota_ir_pct, regra_tributaria, chave_dedup)
                         VALUES (?, 'PETR4','PETR',?, 'jcp','2026-02-01','2026-03-01',1,'BRL',100,85,15,100,'PAGO',15,'BR_JCP_LEI_9249_15','x')""", (aid, db.agora_iso()))
        dividendos.aplicar_limite_dividendos()
        r = sqlite3.connect(self.p).execute("SELECT aliquota_ir_pct, valor_liquido FROM proventos").fetchone()
        self.assertEqual(r, (17.5, 82.5))


class TestCotacaoDaApi(Base):
    def test_falha_da_api_nao_apaga_o_ultimo_preco(self):
        self.ativo = None
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('VALE3','VALE3','acao_br','x',1,10,0,?)", (db.agora_iso(),))
            c.execute("INSERT OR REPLACE INTO config (chave, valor) VALUES ('brapi_token', 'teste')")
        pub = {"preco": 12.34, "variacao_pct": 1.0, "moeda": "BRL", "fonte": "B3", "horario": "agora"}
        with mock.patch.object(coletor, "buscar_tradingview_lote", return_value={"VALE3": pub}), \
                mock.patch.object(coletor, "buscar_brapi", return_value={"preco": 12.30, "fonte": "brapi", "horario": "10:00"}):
            coletor.atualizar_cotacoes()
        with mock.patch.object(coletor, "buscar_tradingview_lote", return_value={"VALE3": pub}), mock.patch.object(coletor, "buscar_brapi", return_value=None):
            coletor.atualizar_cotacoes()
        r = sqlite3.connect(self.p).execute("SELECT preco_publico, preco_api, horario_api FROM cotacoes WHERE ticker='VALE3'").fetchone()
        self.assertEqual(r, (12.34, 12.30, "10:00"))


if __name__ == "__main__":
    unittest.main()
