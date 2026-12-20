"""Robô da carteira: entende a frase, anota pela regra do livro, pergunta quando falta dado e confere provento."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))


class RoboTestCase(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.anterior = os.environ.get("CARTEIRADA_DB_PATH")
        os.environ["CARTEIRADA_DB_PATH"] = os.path.join(self.pasta, "t.db")
        import db
        db.init_db()
        import robo
        self.robo = robo
        self.ontem = (date.today() - timedelta(days=1)).isoformat()
        with db.conectar() as c:
            c.execute("DELETE FROM ativos")
            c.execute("DELETE FROM movimentacoes")
            c.execute("DELETE FROM proventos")
            for tk, cl, q, pm in (("PETR4", "acao_br", 100, 36.5), ("VGIA11", "fii", 300, 8.2)):
                c.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES (?,?,?,?,?,?,0,?)",
                          (tk, tk, cl, "", q, pm, "2026-01-05 10:00:00"))
        # preço de agora sem depender da memória da bolsa
        self._preco, self._mem = robo.preco_de, robo._na_memoria
        robo.preco_de = lambda tk, db_path=None: {"VGIA11": 7.67, "PETR4": 40.69}.get(tk)
        robo._na_memoria = lambda tk, db_path=None: ({"ticker": tk, "nome": tk, "preco": 40.0, "variacao_pct": 1.0} if tk in ("PETR4", "VGIA11", "VALE3") else None)
        import lobos_v2
        self._lentes = lobos_v2.cruzar_lentes_empresa     # sem rede no teste: uma lente calculada de exemplo
        lobos_v2.cruzar_lentes_empresa = lambda tk, db_path=None: {"metodologias": {"graham": {"metodologia": "Benjamin Graham", "status": "CALCULADO", "pl": 3.7, "margem_seguranca_pct": 58.4}}}

    def tearDown(self):
        self.robo.preco_de, self.robo._na_memoria = self._preco, self._mem
        __import__("lobos_v2").cruzar_lentes_empresa = self._lentes
        if self.anterior is None:
            os.environ.pop("CARTEIRADA_DB_PATH", None)
        else:
            os.environ["CARTEIRADA_DB_PATH"] = self.anterior
        shutil.rmtree(self.pasta, ignore_errors=True)

    def _qtd(self, tk):
        import db
        with db.conectar() as c:
            r = c.execute("SELECT quantidade FROM ativos WHERE ticker = ?", (tk,)).fetchone()
        return float(r["quantidade"]) if r else 0.0

    def fala(self, texto, origem="t"):
        return self.robo.processar(texto, origem=origem)

    def test_frase_completa_anota_na_hora_e_desfaz(self):
        r = self.fala("comprei 10 PETR4 a 40,50")
        self.assertEqual(r["lancou"], 1)
        self.assertEqual(self._qtd("PETR4"), 110)
        self.assertIn("R$ 40,50", r["resposta"])
        self.assertIn("Desfeito", self.fala("desfazer")["resposta"])
        self.assertEqual(self._qtd("PETR4"), 100)

    def test_sem_preco_ou_por_apelido_pergunta_antes(self):
        r = self.fala("comprei 10 ações do Vigia")
        self.assertEqual(r["lancou"], 0)
        self.assertEqual(self._qtd("VGIA11"), 300)
        self.assertIn("VGIA11", r["resposta"])
        self.assertIn("SIM", r["resposta"])
        self.assertEqual(self.fala("sim")["lancou"], 1)
        self.assertEqual(self._qtd("VGIA11"), 310)

    def test_responder_com_preco_troca_o_preco_sugerido(self):
        self.fala("acabei de vender 15 ações vigia")
        r = self.fala("7,65")
        self.assertEqual(r["lancou"], 1)
        self.assertIn("R$ 7,65", r["resposta"])
        self.assertEqual(self._qtd("VGIA11"), 285)

    def test_nao_cancela_e_pendencia_e_por_conversa(self):
        self.fala("comprei 10 vigia", origem="a")
        self.assertIn("nada esperando", self.fala("sim", origem="b")["resposta"].lower())
        self.assertIn("Cancelado", self.fala("não", origem="a")["resposta"])
        self.assertEqual(self._qtd("VGIA11"), 300)

    def test_venda_maior_que_a_posicao_e_recusada(self):
        r = self.fala("vendi 500 PETR4 a 30")
        self.assertEqual(r["lancou"], 0)
        self.assertIn("Não anotei", r["resposta"])
        self.assertEqual(self._qtd("PETR4"), 100)

    def test_ativo_desconhecido_nao_entra(self):
        r = self.fala("comprei 5 XPTO99 a 10")
        self.assertEqual(r["lancou"], 0)
        self.assertEqual(self._qtd("XPTO99"), 0)

    def test_numeros_e_datas_a_brasileira(self):
        ops = self.robo.interpretar("comprei 1.000 PETR4 por R$ 1.250,50 ontem")
        self.assertEqual((ops[0]["quantidade"], ops[0]["preco"], ops[0]["data"]), (1000.0, 1250.5, self.ontem))
        ops = self.robo.interpretar("comprei vinte petr4 a 40")
        self.assertEqual(ops[0]["quantidade"], 20.0)
        ops = self.robo.interpretar("comprei 10 petr4 a 40 e vendi 20 vgia11 a 7,70")
        self.assertEqual([o["acao"] for o in ops], ["compra", "venda"])

    def test_confere_provento_com_e_sem_imposto(self):
        import db
        with db.conectar() as c:
            aid = c.execute("SELECT id FROM ativos WHERE ticker = 'PETR4'").fetchone()["id"]
            c.execute("""INSERT INTO proventos (ativo_id, emissor_id, data_coleta, ticker, tipo_evento, data_com, data_pagamento, valor_por_ativo, moeda,
                         valor_bruto, valor_liquido, imposto_retido, quantidade_elegivel, status, aliquota_ir_pct, chave_dedup)
                         VALUES (?, 'PETR', ?, 'PETR4','jcp',?,?,0.5,'BRL',50.0,42.5,7.5,100,'PAGO',15,'k1')""", (aid, self.ontem, self.ontem, self.ontem))
        # a linha foi gravada com 15% (regra antiga); o robô usa a regra da data do pagamento, como a aba Proventos
        liquido, retido = ("41,25", "8,75") if self.ontem >= "2026-01-01" else ("42,50", "7,50")
        bate = self.fala(f"recebi {liquido} de PETR4")["resposta"]
        self.assertTrue(bate.startswith("Bate."))
        self.assertIn("R$ 50,00 sem imposto", bate)
        self.assertIn(f"R$ {retido}", bate)
        self.assertIn("sem imposto", self.fala("recebi 50 de petr4")["resposta"].split(".")[0])
        self.assertTrue(self.fala("recebi 30 de PETR4")["resposta"].startswith("Não bate"))

    def test_analise_sem_ia_mostra_os_numeros_e_nunca_recomenda(self):
        r = self.fala("o que você acha de PETR4?")["resposta"]
        self.assertIn("PETR4", r)
        self.assertIn("ligue uma IA", r)
        self.assertIn("Benjamin Graham", r)
        self.assertEqual(self._qtd("PETR4"), 100)

    def test_analise_com_ia_leva_a_regra_de_nao_recomendar(self):
        import cenarios
        visto = {}
        original = cenarios.chamar_ia
        cenarios.chamar_ia = lambda prompt, **k: (visto.update(p=prompt), {"ok": True, "resposta": "Lucro alto e dívida controlada."})[1]
        try:
            r = self.fala("analisa PETR4")["resposta"]
        finally:
            cenarios.chamar_ia = original
        self.assertIn("não recomende comprar", visto["p"])
        self.assertIn("não recomendação", r)

    def test_ia_que_interpreta_sempre_pede_sim(self):
        import cenarios
        original = cenarios.chamar_ia
        cenarios.chamar_ia = lambda prompt, **k: {"ok": True, "resposta": '[{"acao":"compra","ticker":"PETR4","quantidade":7,"preco":41,"data":null}]'}
        try:
            r = self.fala("botei mais sete papeis da petro na conta a quarenta e um")
        finally:
            cenarios.chamar_ia = original
        self.assertEqual(r["lancou"], 0)
        self.assertIn("IA", r["resposta"])
        self.assertEqual(self._qtd("PETR4"), 100)

    def test_bot_precisa_de_chave_e_respeita_so_consulta(self):
        import bots
        self.assertFalse(bots.autorizado("Bearer qualquer"))
        chave = bots.gerar_chave()["chave"]
        self.assertTrue(bots.autorizado(f"Bearer {chave}"))
        self.assertFalse(bots.autorizado("Bearer " + chave[:-1] + "x"))
        self.assertTrue(bots.acao({"acao": "compra", "ticker": "PETR4", "quantidade": 5, "preco": 40})["ok"])
        self.assertEqual(self._qtd("PETR4"), 105)
        self.assertFalse(bots.acao({"acao": "compra", "ticker": "petrobras", "quantidade": 5, "preco": 40})["ok"])
        bots.salvar_opcoes({"pode_lancar": False})
        self.assertFalse(bots.acao({"acao": "venda", "ticker": "PETR4", "quantidade": 5, "preco": 40})["ok"])
        self.assertEqual(self._qtd("PETR4"), 105)
        self.assertTrue(bots.acao({"acao": "posicao", "ticker": "PETR4"})["ok"])

    def test_mcp_lista_e_chama_ferramenta(self):
        import bots
        ini = bots.mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
        self.assertEqual(ini["result"]["protocolVersion"], "2025-03-26")
        self.assertIsNone(bots.mcp({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        nomes = [f["name"] for f in bots.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
        self.assertIn("registrar_compra", nomes)
        r = bots.mcp({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "registrar_compra", "arguments": {"ticker": "PETR4", "quantidade": 2, "preco": 40}}})
        self.assertFalse(r["result"]["isError"])
        self.assertEqual(self._qtd("PETR4"), 102)

    def test_whatsapp_so_aceita_a_conversa_escolhida_e_o_dono(self):
        import whatsapp
        whatsapp._segredo = "s3"
        whatsapp.definir_destino("12036304@g.us", "Carteira", "grupo")
        msg = {"conversa": "12036304@g.us", "de_mim": True, "texto": "comprei 10 PETR4 a 40"}
        self.assertEqual(whatsapp.receber(msg, "errado")["ok"], False)
        self.assertNotIn("responder", whatsapp.receber({**msg, "conversa": "999@g.us"}, "s3"))
        self.assertNotIn("responder", whatsapp.receber({**msg, "de_mim": False}, "s3"))
        self.assertEqual(self._qtd("PETR4"), 100)
        self.assertIn("Anotado", whatsapp.receber(msg, "s3")["responder"])
        self.assertIn("áudio", whatsapp.receber({**msg, "texto": "", "audio": True}, "s3")["responder"])
        self.assertEqual(self._qtd("PETR4"), 110)
        whatsapp._segredo = ""


if __name__ == "__main__":
    unittest.main()
