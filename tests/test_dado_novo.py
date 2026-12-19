"""Dado que chega depois (histórico de preço, balanço, série do Banco Central) tem que aparecer na tela sem
reiniciar o app: o que fica guardado percebe a chegada, a camada viva refaz a conta e o pulso avisa a página."""
import os
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

raiz = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(raiz), str(raiz / "src")]

import app  # noqa: E402
import db  # noqa: E402
import pulso  # noqa: E402
import rotinas  # noqa: E402
import vivo  # noqa: E402


class ComBanco(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.p = str(Path(pasta.name) / "t.db")
        env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": self.p,
                                           "CARTEIRADA_BOLSA_DB_PATH": str(Path(pasta.name) / "bolsa.db")})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(db_path=self.p, popular_exemplos=False)
        vivo.PASTA = tempfile.mkdtemp()
        vivo._itens.clear()
        vivo._calculando.clear()
        app._GUARDADOS.clear()
        # nenhum teste daqui sai para a internet
        rede_fora = mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede no teste"))
        rede_fora.start()
        self.addCleanup(rede_fora.stop)

    def historico(self, ticker, dias=40, preco=10.0):
        with db.conectar(self.p) as c:
            for i in range(dias):
                dia = str(date.today() - timedelta(days=dias - i))
                c.execute("INSERT OR REPLACE INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, "
                          "fechamento_ajustado, volume, moeda, atualizado_em) VALUES (?,?,?,?,?,?,?,1000,'BRL',?)",
                          (ticker, dia, preco, preco, preco, preco + i * 0.1, preco + i * 0.1, dia))


class TestAssinaturaDosHistoricos(ComBanco):
    def test_muda_quando_chega_historico_de_um_papel_da_carteira(self):
        antes = app.assinatura_dos_historicos(["PETR4"])
        self.historico("PETR4")
        self.assertNotEqual(antes, app.assinatura_dos_historicos(["PETR4"]))

    def test_muda_com_o_indice_e_o_dolar_que_o_grafico_usa(self):
        antes = app.assinatura_dos_historicos(["PETR4"])
        self.historico("IBOV")
        meio = app.assinatura_dos_historicos(["PETR4"])
        self.historico("USDBRL")
        self.assertEqual(len({antes, meio, app.assinatura_dos_historicos(["PETR4"])}), 3)

    def test_nao_muda_com_papel_de_fora_da_carteira(self):
        antes = app.assinatura_dos_historicos(["PETR4"])
        self.historico("XPTO3")
        self.assertEqual(antes, app.assinatura_dos_historicos(["PETR4"]))

    def test_grafico_do_inicio_sai_do_sem_historico_quando_o_historico_chega(self):
        """O defeito visto na instalação limpa de 19/12/2026: histórico no banco há 10 min e a tela ainda dizia
        "sem histórico", porque a conta guardada de manhã valia o dia inteiro."""
        with db.conectar(self.p) as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) "
                      "VALUES ('PETR4', 'Petrobras', 'acao_br', 'Petróleo', 100, 30, 0, '2026-01-01')")
            c.execute("INSERT INTO cotacoes (ticker, preco_publico, variacao_pct, moeda, fonte_publica, horario_publico, atualizado_em) "
                      "VALUES ('PETR4', 40, 0, 'BRL', 'teste', '', '2026-12-19 10:00:00')")
        h = app.Handler.__new__(app.Handler)
        antes = h._estado_pesado()["historicos"]["3m"]
        self.assertIn("PETR4", antes.get("ativos_sem_historico") or ["PETR4"])
        self.historico("PETR4", dias=80)
        depois = h._estado_pesado()["historicos"]["3m"]
        self.assertEqual(depois["ativos_sem_historico"], [])
        self.assertGreater(len(depois["simulacao_retrospectiva"]), 10)


class TestCamadaVivaComDadoNovo(ComBanco):
    def test_envelhecer_entrega_o_guardado_na_hora_e_refaz_atras(self):
        n = []

        def conta():
            n.append(1)
            return {"v": len(n)}

        self.assertEqual(vivo.servir("x", conta, 3600)["v"], 1)
        self.assertEqual(vivo.servir("x", conta, 3600)["v"], 1)          # dentro do prazo: não refaz
        self.assertFalse(vivo.servir("x", conta, 3600)["_vivo"]["atualizando"])
        vivo.envelhecer()
        r = vivo.servir("x", conta, 3600)
        self.assertEqual(r["v"], 1)                                        # não espera: entrega o que tem
        self.assertTrue(r["_vivo"]["atualizando"])                         # e avisa que está refazendo
        for _ in range(100):
            if vivo.servir("x", conta, 3600)["v"] == 2:
                break
            time.sleep(0.02)
        self.assertEqual(vivo.servir("x", conta, 3600)["v"], 2)
        self.assertFalse(vivo.servir("x", conta, 3600)["_vivo"]["atualizando"])

    def test_conta_demorada_nao_e_refeita_em_laco(self):
        vivo.servir("lenta", lambda: {"v": 1}, 3600)
        vivo._itens["lenta"]["dur"] = 100.0                               # levou 100 s: a folga é de 300 s
        vivo.envelhecer()
        self.assertFalse(vivo.servir("lenta", lambda: {"v": 2}, 3600)["_vivo"]["atualizando"])

    def test_dado_que_chega_no_meio_da_conta_faz_refazer_em_seguida(self):
        def conta():
            vivo.envelhecer()          # o histórico chegou enquanto a conta rodava
            return {"v": 1}
        vivo.servir("meio", conta, 3600)
        self.assertTrue(vivo._itens["meio"].get("velho"))
        self.assertFalse(vivo._itens["meio"].get("sujo"))           # mas ninguém fica esperando

    def test_balanco_que_chega_por_rotina_nao_trava_a_leitura(self):
        import demonstracoes
        vivo.servir("tela", lambda: {"v": 1}, 3600)
        with mock.patch.object(demonstracoes, "coletar_cvm_itr", return_value={"salvos": 5}):
            demonstracoes._itr_seguro(self.p, [])
        self.assertFalse(vivo._itens["tela"].get("sujo"))
        self.assertTrue(vivo._itens["tela"].get("velho"))

    def test_pulso_da_tela_muda_quando_uma_rotina_traz_dado(self):
        antes = pulso.pulso_dados()["estado"]
        self.assertEqual(antes, pulso.pulso_dados()["estado"])
        rotinas.GerenciadorRotinas._dado_novo()
        self.assertNotEqual(antes, pulso.pulso_dados()["estado"])


class TestRegistroDasRotinas(ComBanco):
    def test_rotina_de_segundos_nao_apaga_o_registro_das_de_horas(self):
        g = rotinas.GerenciadorRotinas()
        with db.conectar(self.p) as c:
            c.execute("INSERT INTO rotinas_log (processo, status, inicio_em, fim_em, duracao_ms, detalhe, erro) "
                      "VALUES ('memoria_mercado', 'erro', '', '', 1, '', 'fonte fora do ar')")
        for _ in range(120):
            g.executar_processo("rotina_de_teste")                        # nome desconhecido: só registra
        with db.conectar(self.p) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM rotinas_log WHERE processo = 'memoria_mercado'").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM rotinas_log WHERE processo = 'rotina_de_teste'").fetchone()[0], 30)


class TestUltimoDiaPeloArquivoDaB3(ComBanco):
    """Yahoo atrasado um dia: o arquivo oficial da B3, que já está no computador, completa o fim do histórico."""

    def setUp(self):
        super().setUp()
        import bolsa_historica as bh
        import dados
        self.dados, self.bolsa = dados, os.environ["CARTEIRADA_BOLSA_DB_PATH"]
        self.b = bh.conectar(self.bolsa)
        self.addCleanup(self.b.close)

    def yahoo(self, ticker, dias):
        with db.conectar(self.p) as c:
            for dia, preco in dias:
                c.execute("INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, "
                          "volume, moeda, fonte, status, atualizado_em) VALUES (?,?,?,?,?,?,?,1000,'BRL','Yahoo','OBSERVADO','x')",
                          (ticker, dia, preco, preco, preco, preco, preco))

    def pregao(self, ticker, dias):
        with self.b:
            for dia, preco in dias:
                self.b.execute("INSERT INTO pregao (ticker, data, abertura, maxima, minima, media, fechamento, negocios, quantidade, volume) "
                               "VALUES (?,?,?,?,?,?,?,10,500,5000)", (ticker, dia, preco, preco, preco, preco, preco))

    def ultimo(self, ticker):
        with db.conectar(self.p) as c:
            return tuple(c.execute("SELECT data, fechamento, fonte FROM precos_historicos WHERE ticker = ? ORDER BY data DESC LIMIT 1", (ticker,)).fetchone())

    def test_completa_o_dia_que_faltou_e_nao_mexe_no_resto(self):
        self.yahoo("IVVB11", [("2026-12-16", 455.0), ("2026-12-17", 460.0)])
        self.pregao("IVVB11", [(20261216, 455.0), (20261217, 460.0), (20261218, 468.7)])
        self.assertEqual(self.dados.completar_com_pregao_oficial("IVVB11", "exterior", db_path=self.p), 1)
        self.assertEqual(self.ultimo("IVVB11"), ("2026-12-18", 468.7, "B3 (arquivo oficial de pregões)"))
        self.assertEqual(self.dados.completar_com_pregao_oficial("IVVB11", "exterior", db_path=self.p), 0)   # nada a repetir

    def test_nao_emenda_se_os_precos_nao_batem_no_dia_em_comum(self):
        self.yahoo("XPTO3", [("2026-12-17", 10.0)])
        self.pregao("XPTO3", [(20261217, 40.0), (20261218, 41.0)])       # base de preço diferente (ou outro papel)
        self.assertEqual(self.dados.completar_com_pregao_oficial("XPTO3", "acao_br", db_path=self.p), 0)
        self.assertEqual(self.ultimo("XPTO3")[0], "2026-12-17")

    def test_nao_emenda_por_cima_de_desdobramento(self):
        self.yahoo("XPTO3", [("2026-12-17", 40.0)])
        self.pregao("XPTO3", [(20261217, 40.0), (20261218, 10.0)])
        with self.b:
            self.b.execute("INSERT INTO evento (ticker, tipo, data_ex, fator, fonte, chave) VALUES ('XPTO3', 'desdobramento', 20261218, 4, 'teste', 'k1')")
        self.assertEqual(self.dados.completar_com_pregao_oficial("XPTO3", "acao_br", db_path=self.p), 0)

    def test_so_ativo_da_b3_e_so_quando_o_arquivo_existe(self):
        self.yahoo("AAPL", [("2026-12-17", 200.0)])
        self.pregao("AAPL", [(20261217, 200.0), (20261218, 201.0)])
        self.assertEqual(self.dados.completar_com_pregao_oficial("AAPL", "exterior", db_path=self.p), 0)
        self.yahoo("PETR4", [("2026-12-17", 40.0)])
        self.assertEqual(self.dados.completar_com_pregao_oficial("PETR4", "acao_br", db_path=self.p, bolsa_path="/nao/existe.db"), 0)

    def test_linha_do_yahoo_substitui_a_da_b3_quando_chega(self):
        self.yahoo("IVVB11", [("2026-12-17", 460.0)])
        self.pregao("IVVB11", [(20261217, 460.0), (20261218, 468.7)])
        self.dados.completar_com_pregao_oficial("IVVB11", "exterior", db_path=self.p)
        resposta = {"chart": {"result": [{"meta": {"currency": "BRL"}, "timestamp": [1797595200],     # 2026-12-18 12:00 UTC
                                          "indicators": {"quote": [{"open": [468.0], "high": [470.0], "low": [467.0], "close": [468.9], "volume": [9]}],
                                                         "adjclose": [{"adjclose": [468.9]}]}}]}}
        with mock.patch.object(self.dados, "http_get_json", return_value=resposta):
            self.dados.coletar_historico_yahoo("IVVB11", classe="exterior", range_str="1mo", db_path=self.p)
        self.assertEqual(self.ultimo("IVVB11")[1:], (468.9, "Yahoo Finance (IVVB11.SA)"))


class TestTermosEPrivacidade(ComBanco):
    def pedir(self, metodo, rota, corpo=None):
        import http.client
        import json
        import threading
        with app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler) as srv:
            t = threading.Thread(target=srv.handle_request, daemon=True)
            t.start()
            h = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
            try:
                h.request(metodo, rota, json.dumps(corpo) if corpo is not None else None, {"Content-Type": "application/json"})
                r = h.getresponse()
                return r.status, json.loads(r.read())
            finally:
                h.close()
                t.join(1)

    def test_os_dois_textos_abrem_com_titulo_e_versao(self):
        for doc, titulo, trecho in (("termos", "Termos de uso", "Não é recomendação de investimento"),
                                    ("privacidade", "Política de privacidade", "O que sai do seu computador")):
            cod, d = self.pedir("GET", "/api/legal?doc=" + doc)
            self.assertEqual((cod, d["ok"], d["titulo"]), (200, True, titulo))
            self.assertRegex(d["versao"], r"^\d{2}/\d{2}/\d{4}$")
            self.assertIn(trecho, d["texto"])

    def test_mensagem_do_whatsapp_e_consulta_de_robo_nao_apagam_o_cache_das_telas(self):
        vivo.servir("tela", lambda: {"v": 1}, 3600)
        self.assertEqual(self.pedir("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[0], 401)   # sem chave
        self.pedir("POST", "/api/whatsapp/recebida", {"conversa": "x@s.whatsapp.net", "texto": "oi"})
        self.pedir("POST", "/api/tecnica/regua", {"ticker": "PETR4"})
        self.assertFalse(vivo._itens["tela"].get("sujo"))
        self.pedir("POST", "/api/config", {})                                                                   # ação de verdade: apaga
        self.assertTrue(vivo._itens["tela"].get("sujo"))

    def test_documento_que_nao_existe_responde_404(self):
        cod, d = self.pedir("GET", "/api/legal?doc=../app.py")
        self.assertEqual((cod, d["ok"]), (404, False))

    def test_passar_pela_primeira_tela_guarda_a_data(self):
        self.assertEqual(self.pedir("GET", "/api/legal?doc=termos")[1]["aceito_em"], "")
        self.pedir("POST", "/api/onboarding", {"termos": True})
        self.assertTrue(self.pedir("GET", "/api/legal?doc=termos")[1]["aceito_em"])


class TestCarteiraDeExemplo(unittest.TestCase):
    """Os 8 ativos de exemplo entram uma vez, no banco novo. Em 19/12/2026 reiniciar o app devolveu os exemplos a
    uma carteira que estava vazia de propósito (só com o extrato da B3)."""

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.p = str(Path(pasta.name) / "t.db")

    def ativos(self):
        with db.conectar(self.p) as c:
            return c.execute("SELECT COUNT(*) FROM ativos").fetchone()[0]

    def test_banco_novo_recebe_os_exemplos(self):
        db.init_db(db_path=self.p)
        self.assertEqual(self.ativos(), 8)

    def test_quem_comecou_do_zero_nao_recebe_de_volta_ao_reabrir(self):
        db.init_db(db_path=self.p)
        with db.conectar(self.p) as c:
            c.execute("DELETE FROM ativos WHERE exemplo = 1")
        db.init_db(db_path=self.p)
        self.assertEqual(self.ativos(), 0)

    def lancar(self, c):
        colunas = {r[1]: r[2] for r in c.execute("PRAGMA table_info(movimentacoes)") if r[3] and r[1] != "id"}
        valores = {k: (0 if "INT" in t.upper() or "REAL" in t.upper() else "x") for k, t in colunas.items()}
        valores.update(ticker="PETR4", data="2026-01-05", tipo="compra", quantidade=10, preco_unitario=30.0)
        c.execute(f"INSERT INTO movimentacoes ({', '.join(valores)}) VALUES ({', '.join('?' * len(valores))})", list(valores.values()))

    def tem_extrato(self):
        import lobos
        return lobos.consolidar_carteira(self.p)["resumo"]["tem_extrato"]

    def test_carteira_vazia_com_extrato_oferece_montar_pelo_extrato(self):
        """Em 19/12/2026, sem a carteira de exemplo, o botão "Usar meu extrato da B3" sumia junto com o aviso do exemplo."""
        db.init_db(db_path=self.p, popular_exemplos=False)
        self.assertFalse(self.tem_extrato())                     # vazia e sem extrato: nada a oferecer
        with db.conectar(self.p) as c:
            self.lancar(c)
        self.assertTrue(self.tem_extrato())                      # vazia com extrato: oferece
        with db.conectar(self.p) as c:
            c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('PETR4', 'Petrobras', 'acao', 'x', 10, 30, 0, 'x')")
        self.assertFalse(self.tem_extrato())                     # já tem carteira de verdade: não oferece trocar

    def test_banco_antigo_vazio_com_extrato_nao_recebe_exemplo(self):
        db.init_db(db_path=self.p, popular_exemplos=False)      # banco de antes da marca
        with db.conectar(self.p) as c:
            c.execute("DELETE FROM config WHERE chave = 'exemplos_semeados'")
            colunas = [r[1] for r in c.execute("PRAGMA table_info(movimentacoes)") if r[1] != "id"]
            obrig = {r[1]: r[2] for r in c.execute("PRAGMA table_info(movimentacoes)") if r[3] and r[1] != "id"}
            valores = {k: (0 if "INT" in t.upper() or "REAL" in t.upper() else "x") for k, t in obrig.items()}
            c.execute(f"INSERT INTO movimentacoes ({','.join(valores)}) VALUES ({','.join('?' * len(valores))})", list(valores.values()))
        db.init_db(db_path=self.p)
        self.assertEqual(self.ativos(), 0)


if __name__ == "__main__":
    unittest.main()
