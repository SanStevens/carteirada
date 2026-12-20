"""Papel digitado à mão entra no livro com a data que a pessoa informa, e daí em diante Proventos e Imposto
fazem a mesma conta: a quantidade em cada data-com sai do mesmo livro, com desdobramento e bonificação no meio."""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import bolsa_historica as bh  # noqa: E402
import db  # noqa: E402
import dividendos  # noqa: E402
import imposto  # noqa: E402
import lancamentos  # noqa: E402

ANO = date.today().year


class ComCarteira(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.p = str(Path(pasta.name) / "t.db")
        self.bolsa = str(Path(pasta.name) / "bolsa.db")
        env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": self.p, "CARTEIRADA_BOLSA_DB_PATH": self.bolsa,
                                           "CARTEIRADA_CACHE_VIVO_DIR": str(Path(pasta.name) / "vivo")})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(db_path=self.p, popular_exemplos=False)
        dividendos._LIVRO_MEMO.clear()
        rede_fora = mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede no teste"))
        rede_fora.start()
        self.addCleanup(rede_fora.stop)

    def ativo(self, tk, qtd, pm, exemplo=0):
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES (?, ?, 'acao_br', 'Geral', ?, ?, ?, ?)",
                      (tk, tk, qtd, pm, exemplo, db.agora_iso()))

    def evento(self, tk, tipo, data_ex, valor=None, fator=None, data_com=None, pagamento=None, fonte="fundamentus"):
        with bh.conectar() as c:
            c.execute("INSERT INTO evento (ticker, tipo, tipo_original, data_com, data_ex, data_pagamento, valor, fator, proporcao, fonte, chave) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)",
                      (tk, tipo, tipo, data_com, data_ex, pagamento, valor, fator, fonte, f"{tk}-{tipo}-{data_ex}-{valor}-{fator}"))

    def livro(self, tk):
        with db.conectar() as c:
            return [tuple(r) for r in c.execute("SELECT data, quantidade, preco_unitario, observacao FROM movimentacoes WHERE ticker = ? ORDER BY data, id", (tk,))]


class TestPapelSemData(ComCarteira):
    def test_papel_digitado_pede_a_data_e_exemplo_nao(self):
        self.ativo("PETR4", 200, 32.0)
        self.ativo("VALE3", 10, 60.0, exemplo=1)
        self.assertEqual([x["ticker"] for x in lancamentos.sem_data()], ["PETR4"])

    def test_data_informada_entra_no_livro_e_o_papel_para_de_pedir(self):
        self.ativo("PETR4", 200, 32.0)
        r = lancamentos.informar_datas({"PETR4": "2022-01-10"})
        self.assertEqual((r["feitos"], r["erros"], r["faltam"]), (["PETR4"], [], []))
        self.assertEqual(self.livro("PETR4"), [("2022-01-10", 200.0, 32.0, lancamentos.OBS_INICIAL)])
        pos = lancamentos._posicao_livro("PETR4")
        self.assertAlmostEqual(pos["qtd"], 200.0)
        self.assertAlmostEqual(pos["custo"], 6400.0)

    def test_data_no_futuro_ou_invalida_nao_entra(self):
        self.ativo("PETR4", 200, 32.0)
        self.assertFalse(lancamentos.registrar_inicial("PETR4", "2999-01-01")["ok"])
        self.assertFalse(lancamentos.registrar_inicial("PETR4", "ontem")["ok"])
        self.assertEqual(self.livro("PETR4"), [])

    def test_desdobramento_depois_da_data_entra_com_a_quantidade_da_epoca(self):
        self.ativo("WEGE3", 50, 40.0)
        self.evento("WEGE3", "desdobramento", 20210428, fator=2.0)
        r = lancamentos.registrar_inicial("WEGE3", "2020-06-15")
        self.assertTrue(r["ok"])
        self.assertIn("eram 25 naquela data", r["aviso"])
        (dia, q, px, obs), = self.livro("WEGE3")
        self.assertEqual((dia, q, px), ("2020-06-15", 25.0, 80.0))
        # a explicação fica na linha do histórico (o aviso da tela some) e a linha segue reconhecida como posição inicial
        self.assertTrue(obs.startswith(lancamentos.OBS_INICIAL))
        self.assertIn("eram 25 nesta data", obs)
        self.assertIn("hoje são 50", obs)
        pos = lancamentos._posicao_livro("WEGE3")
        self.assertAlmostEqual(pos["qtd"], 50.0)       # o livro, com o desdobramento, dá a quantidade de hoje
        self.assertAlmostEqual(pos["custo"], 2000.0)   # e o custo total é o mesmo: 50 x 40

    def test_bonificacao_que_nao_fecha_redondo_vira_duas_linhas_sem_day_trade(self):
        # 10 ações hoje com uma bonificação de 10% no meio: 9 viram 9 e 10 viram 11, nenhuma quantidade antiga dá 10
        self.ativo("ITUB4", 10, 30.0)
        self.evento("ITUB4", "bonificacao", 20250318, fator=1.10)
        r = lancamentos.registrar_inicial("ITUB4", "2021-03-01")
        self.assertTrue(r["ok"], r)
        linhas = self.livro("ITUB4")
        self.assertEqual([(d, q) for d, q, _, _ in linhas], [("2021-03-01", 9.0), ("2025-03-19", 1.0)])   # a sobra entra no dia seguinte ao evento
        self.assertIn("eram 9 nesta data", linhas[0][3])
        self.assertIn("sobrou da conta da bonificação", linhas[1][3])
        self.assertTrue(all(o.startswith(lancamentos.OBS_INICIAL) for _, _, _, o in linhas))
        pos = lancamentos._posicao_livro("ITUB4")
        self.assertAlmostEqual(pos["qtd"], 10.0)
        self.assertAlmostEqual(pos["custo"], 300.0, places=2)
        vendas = imposto.processar(imposto._movimentos_completos())["vendas"]
        self.assertFalse(any(v.get("day_trade") for v in vendas))

    def test_lancar_compra_em_papel_sem_data_usa_a_mesma_conta(self):
        self.ativo("WEGE3", 50, 40.0)
        self.evento("WEGE3", "desdobramento", 20210428, fator=2.0)
        r = lancamentos.lancar("WEGE3", "compra", date.today().isoformat(), 10, 45.0, desde="2020-06-15")
        self.assertTrue(r["ok"], r)
        self.assertAlmostEqual(r["posicao"]["quantidade"], 60.0)   # 50 que já tinha + 10, e não 100 + 10


class TestProventosEImpostoNaMesmaConta(ComCarteira):
    def setUp(self):
        super().setUp()
        self.ativo("PETR4", 200, 32.0)
        # dois proventos pagos no ano e um ainda por pagar; um JCP para conferir a retenção
        self.pagos = [("dividendo", f"{ANO}-01-10", f"{ANO}-01-11", f"{ANO}-01-20", 0.50),
                      ("jcp", f"{ANO}-01-10", f"{ANO}-01-11", f"{ANO}-01-21", 0.40)]
        for tipo, com, ex, pag, valor in self.pagos:
            self.evento("PETR4", tipo, int(ex.replace("-", "")), valor=valor, data_com=int(com.replace("-", "")), pagamento=int(pag.replace("-", "")))
            dividendos.registrar_provento("PETR4", tipo, valor, data_com=com, data_ex=ex, data_pagamento=pag, status="PAGO", fonte="Fundamentus")

    def test_sem_data_o_imposto_nao_conta_e_o_painel_diz_quanto_e_estimativa(self):
        d = imposto.declaracao(ANO)
        self.assertTrue(d.get("vazio"))   # sem livro nenhum, o imposto não tem o que apurar
        painel = dividendos.dashboard_dividendos()
        self.assertEqual(painel["estimado_posicao_atual"]["papeis"], ["PETR4"])
        self.assertAlmostEqual(painel["estimado_posicao_atual"]["recebidos_ano"], painel["indicadores"]["recebidos_ano"])

    def test_com_a_data_as_duas_telas_mostram_o_mesmo_valor(self):
        lancamentos.registrar_inicial("PETR4", f"{ANO - 2}-03-01")
        d = imposto.declaracao(ANO)
        self.assertEqual(len(d["proventos"]), 2)
        self.assertTrue(all(p["origem"] == "informada" for p in d["proventos"]))
        self.assertTrue(any("data que você informou" in a for a in d["avisos"]))
        painel = dividendos.dashboard_dividendos()
        self.assertEqual(painel["estimado_posicao_atual"], {"papeis": [], "recebidos_ano": 0.0})
        self.assertAlmostEqual(painel["indicadores"]["recebidos_ano"], sum(p["liquido"] for p in d["proventos"]), places=2)

    def test_data_depois_da_data_com_nao_da_direito_em_nenhuma_das_duas(self):
        lancamentos.registrar_inicial("PETR4", f"{ANO}-06-01")   # comprou depois da data-com de janeiro
        self.assertEqual(imposto.declaracao(ANO)["proventos"], [])
        self.assertAlmostEqual(dividendos.dashboard_dividendos()["indicadores"]["recebidos_ano"], 0.0)

    def test_memoria_da_bolsa_sem_o_papel_usa_os_proventos_que_o_app_ja_buscou(self):
        with bh.conectar() as c:
            c.execute("DELETE FROM evento")   # como numa instalação nova, antes de a memória da bolsa terminar de baixar
        lancamentos.registrar_inicial("PETR4", f"{ANO - 2}-03-01")
        d = imposto.declaracao(ANO)
        self.assertEqual(sorted(p["tipo"] for p in d["proventos"]), ["dividendo", "jcp"])
        self.assertAlmostEqual(sum(p["bruto"] for p in d["proventos"]), 200 * 0.50 + 200 * 0.40, places=2)

    def test_papel_vendido_no_ano_continua_contando_o_que_recebeu(self):
        lancamentos.registrar_inicial("PETR4", f"{ANO - 2}-03-01")
        r = lancamentos.lancar("PETR4", "venda", f"{ANO}-02-15", 200, 40.0)
        self.assertTrue(r["ok"] and r["posicao"]["zerou"], r)
        painel = dividendos.dashboard_dividendos()
        esperado = sum(p["liquido"] for p in imposto.declaracao(ANO)["proventos"])
        self.assertGreater(esperado, 0)
        self.assertAlmostEqual(painel["indicadores"]["recebidos_ano"], esperado, places=2)


class TestPapelRepetidoSomaNaPosicao(ComCarteira):
    def linhas_do_papel(self, tk):
        with db.conectar() as c:
            return [tuple(r) for r in c.execute("SELECT quantidade, preco_medio FROM ativos WHERE ticker = ?", (tk,))]

    def test_com_data_soma_na_posicao_e_entra_no_historico(self):
        self.ativo("PETR4", 200, 32.0)
        lancamentos.registrar_inicial("PETR4", "2022-01-10")
        r = lancamentos.somar_na_posicao("PETR4", 100, 38.0, "2024-05-10")
        self.assertTrue(r["ok"] and r["somou"], r)
        self.assertEqual(self.linhas_do_papel("PETR4"), [(300.0, 34.0)])   # uma linha só: 200 a 32 + 100 a 38
        self.assertEqual([(d, q) for d, q, _, _ in self.livro("PETR4")], [("2022-01-10", 200.0), ("2024-05-10", 100.0)])
        self.assertAlmostEqual(lancamentos._posicao_livro("PETR4")["qtd"], 300.0)
        self.assertEqual((r["sem_data"], lancamentos.sem_data()), (0.0, []))

    def test_sem_data_soma_e_o_lote_novo_fica_pedindo_a_data(self):
        self.ativo("PETR4", 200, 32.0)
        lancamentos.registrar_inicial("PETR4", "2022-01-10")
        r = lancamentos.somar_na_posicao("PETR4", 100, 38.0)
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.linhas_do_papel("PETR4"), [(300.0, 34.0)])
        self.assertEqual([(x["ticker"], x["quantidade"]) for x in lancamentos.sem_data()], [("PETR4", 100.0)])

    def test_posicao_antiga_sem_data_continua_pedindo_a_dela(self):
        self.ativo("PETR4", 200, 32.0)
        r = lancamentos.somar_na_posicao("PETR4", 100, 38.0, "2024-05-10")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["sem_data"], 200.0)
        self.assertEqual([(d, q) for d, q, _, _ in self.livro("PETR4")], [("2024-05-10", 100.0)])
        self.assertEqual([(x["ticker"], x["quantidade"]) for x in lancamentos.sem_data()], [("PETR4", 200.0)])

    def test_data_no_futuro_nao_muda_nada(self):
        self.ativo("PETR4", 200, 32.0)
        self.assertFalse(lancamentos.somar_na_posicao("PETR4", 100, 38.0, "2999-01-01")["ok"])
        self.assertEqual(self.linhas_do_papel("PETR4"), [(200.0, 32.0)])
        self.assertEqual(self.livro("PETR4"), [])

    def test_papel_que_so_existe_na_carteira_de_exemplo_nao_e_somado(self):
        self.ativo("PETR4", 100, 30.0, exemplo=1)
        self.assertIsNone(lancamentos.ja_na_carteira("PETR4"))


class TestTresTelasComOsMesmosProventos(ComCarteira):
    """Fundo que o Fundamentus parou de atualizar: o Yahoo continua publicando. O card da carteira e o Imposto leem a
    memória da bolsa e contavam; a aba Proventos descartava o Yahoo inteiro e mostrava menos."""

    def setUp(self):
        super().setUp()
        import bolsa_eventos as be
        self.be = be
        hoje = date.today()
        dias, d = [], hoje
        while len(dias) < 420:
            if d.weekday() < 5:
                dias.append(int(d.strftime("%Y%m%d")))
            d -= timedelta(days=1)
        self.dias = dias[::-1]
        with bh.conectar() as c:
            c.executemany("INSERT OR REPLACE INTO pregao VALUES (?,?,?,?,?,?,?,?,?,?)", [("FIAG11", x, 10, 10, 10, 10, 10, 10, 1e5, 1e6) for x in self.dias])
            c.executemany("INSERT OR IGNORE INTO calendario VALUES (?)", [(x,) for x in self.dias])
            c.execute("INSERT OR REPLACE INTO ticker_isin VALUES (?,?,?,?)", ("FIAG11", "BRFIAGCTF001", self.dias[0], self.dias[-1]))
            c.execute("INSERT OR REPLACE INTO ativo_b3 VALUES (?,?,?,?,?,?,?)", ("FIAG11", "FIAG11", "CI", "12", "BRFIAGCTF001", self.dias[0], self.dias[-1]))
            # Fundamentus: dois rendimentos antigos e depois silêncio; Yahoo: os mesmos dois e mais quatro recentes
            antigos = [self.dias[40], self.dias[60]]
            self.recentes = [self.dias[300], self.dias[330], self.dias[360], self.dias[390]]
            self.fund = lambda datas: [{"tipo": "rendimento", "data_com": self.dias[self.dias.index(x) - 1], "data_ex": x,
                                        "data_pagamento": self.dias[self.dias.index(x) + 5], "valor": 0.10} for x in datas]
            self.antigos = antigos
            be.gravar_eventos(c, "FIAG11", self.fund(antigos), "fundamentus")
            be.marcar_cobertura(c, "FIAG11", "fundamentus", "ok", 2)
            be.gravar_eventos(c, "FIAG11", [{"tipo": "rendimento", "data_ex": x, "valor": 0.10} for x in antigos + self.recentes], "yahoo_div")
            be.marcar_cobertura(c, "FIAG11", "yahoo_div", "ok", 6)
        with db.conectar() as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('FIAG11', 'Fiagro', 'fii', 'Fiagro', 300, 9.0, 0, ?)", (db.agora_iso(),))

    def na_aba(self):
        with db.conectar() as c:
            return [dict(r) for r in c.execute("SELECT data_ex, data_pagamento, status, fonte FROM proventos WHERE ticker = 'FIAG11' ORDER BY data_ex")]

    def test_aba_proventos_recebe_o_que_o_yahoo_tem_depois_do_fundamentus(self):
        dividendos.sincronizar_proventos_de_eventos()
        linhas = self.na_aba()
        self.assertEqual(len(linhas), 6)                                   # nada duplicado: os dois antigos vêm do Fundamentus
        self.assertEqual([x["fonte"] for x in linhas].count("Fundamentus"), 2)
        do_yahoo = [x for x in linhas if x["fonte"] == dividendos.FONTE_RESERVA]
        self.assertEqual(len(do_yahoo), 4)
        self.assertTrue(all(x["data_pagamento"] for x in do_yahoo))        # pagamento estimado pelo prazo típico do papel
        dividendos.sincronizar_proventos_de_eventos()                      # rodar de novo não cria linha
        self.assertEqual(len(self.na_aba()), 6)

    def test_card_da_carteira_e_aba_mostram_o_mesmo_valor(self):
        import renda_carteira
        dividendos.sincronizar_proventos_de_eventos()
        card = renda_carteira.renda_da_carteira()
        aba = dividendos.dashboard_dividendos()["indicadores"]
        self.assertGreater(card["recebido_12m"], 0)
        self.assertAlmostEqual(card["recebido_mensal"], aba["media_mensal_12m"], places=2)
        self.assertAlmostEqual(card["a_receber_total"], aba["anunciados"], places=2)

    def test_dois_pagamentos_no_mesmo_dia_com_valores_diferentes_ficam_os_dois(self):
        x = self.dias[395]
        dois = [{"tipo": "rendimento", "data_com": self.dias[394], "data_ex": x, "data_pagamento": self.dias[400], "valor": v} for v in (0.0816, 0.0597)]
        with bh.conectar() as c:
            self.be.gravar_eventos(c, "FIAG11", self.fund(self.antigos) + dois, "fundamentus")
        dividendos.sincronizar_proventos_de_eventos()
        dividendos.sincronizar_proventos_de_eventos()   # de novo: continua com os dois, sem criar um terceiro
        with db.conectar() as c:
            valores = sorted(r[0] for r in c.execute("SELECT valor_por_ativo FROM proventos WHERE ticker = 'FIAG11' AND data_ex = ?",
                                                     (f"{str(x)[:4]}-{str(x)[4:6]}-{str(x)[6:]}",)))
        self.assertEqual(valores, [0.0597, 0.0816])

    def test_imposto_conta_os_mesmos_pagamentos(self):
        lancamentos.registrar_inicial("FIAG11", f"{ANO - 3}-01-10")
        dividendos.sincronizar_proventos_de_eventos()
        do_ano = [p for p in imposto.declaracao(ANO)["proventos"] if p["ticker"] == "FIAG11"]
        na_aba = [x for x in self.na_aba() if x["status"] == "PAGO" and x["data_pagamento"][:4] == str(ANO)]
        self.assertGreater(len(na_aba), 0)
        self.assertEqual(sorted(p["pagamento"] for p in do_ano if p["pagamento"] <= date.today().isoformat()), sorted(x["data_pagamento"] for x in na_aba))

    def test_quando_o_fundamentus_alcanca_a_linha_do_yahoo_sai(self):
        dividendos.sincronizar_proventos_de_eventos()
        with bh.conectar() as c:
            self.be.gravar_eventos(c, "FIAG11", self.fund(self.antigos + self.recentes), "fundamentus")
        dividendos.sincronizar_proventos_de_eventos()
        linhas = self.na_aba()
        self.assertEqual(len(linhas), 6)
        self.assertEqual({r["fonte"] for r in linhas}, {"Fundamentus"})


class TestEstimativaNaMedidaDaEpoca(unittest.TestCase):
    def test_bonificacao_depois_da_data_ex_reduz_a_quantidade_estimada(self):
        memo = {"ITUB4": [("2025-12-26", 1.1), ("2021-04-28", 2.0)]}
        self.assertAlmostEqual(dividendos._fator_qtd_depois("ITUB4", "2025-11-28", memo), 1.1)    # 120 hoje eram 109 antes
        self.assertAlmostEqual(dividendos._fator_qtd_depois("ITUB4", "2026-03-01", memo), 1.0)
        self.assertAlmostEqual(dividendos._fator_qtd_depois("ITUB4", "2020-01-10", memo), 2.2)


class TestRetencaoDoJcp(unittest.TestCase):
    def test_jcp_pago_de_2026_em_diante_retem_17_5_e_antes_15(self):
        self.assertEqual(dividendos.calcular_tributacao_provento("jcp", data_evento="2025-12-30")["aliquota_pct"], 15.0)
        self.assertEqual(dividendos.calcular_tributacao_provento("jcp", data_evento="2026-01-02")["aliquota_pct"], 17.5)


if __name__ == "__main__":
    unittest.main()
