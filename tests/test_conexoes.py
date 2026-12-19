"""Conexão com IAs (vários provedores, lista de modelos, chave no cofre) e o texto dos avisos de provento."""
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


class ConexoesTestCase(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.anterior = os.environ.get("CARTEIRADA_DB_PATH")
        os.environ["CARTEIRADA_DB_PATH"] = os.path.join(self.pasta, "t.db")
        import db
        db.init_db()
        self.db = db
        import cenarios
        import notificacoes
        self.cen, self.nt = cenarios, notificacoes
        # o cofre de verdade (Keychain) nunca é tocado pelos testes
        self.cofre = {}
        self._orig = (notificacoes.salvar_segredo_canal, notificacoes.obter_segredo_canal, notificacoes.remover_segredo_canal, cenarios._http_json)
        notificacoes.salvar_segredo_canal = lambda canal, seg, usar_keychain=True: (self.cofre.__setitem__(canal, seg), {"ok": True, "armazenamento": "keychain"})[1]
        notificacoes.obter_segredo_canal = lambda canal: (self.cofre.get(canal), "keychain" if canal in self.cofre else "nenhum")
        notificacoes.remover_segredo_canal = lambda canal: (self.cofre.pop(canal, None), {"ok": True})[1]
        self.pedidos = []

    def tearDown(self):
        self.nt.salvar_segredo_canal, self.nt.obter_segredo_canal, self.nt.remover_segredo_canal, self.cen._http_json = self._orig
        if self.anterior is None:
            os.environ.pop("CARTEIRADA_DB_PATH", None)
        else:
            os.environ["CARTEIRADA_DB_PATH"] = self.anterior
        shutil.rmtree(self.pasta, ignore_errors=True)

    def _falso(self, resposta):
        def http(url, headers, corpo=None, timeout=45):
            self.pedidos.append((url, headers, corpo))
            if isinstance(resposta, Exception):
                raise resposta
            return resposta(url) if callable(resposta) else resposta
        self.cen._http_json = http

    def test_chave_vai_para_o_cofre_e_nao_para_o_banco(self):
        self.assertEqual(self.cen.salvar_chave_ia("sk-teste-123"), "cofre")
        self.assertEqual(self.db.get_config("ai_api_key", ""), "")
        self.assertEqual(self.cen.chave_ia(), "sk-teste-123")
        pub = self.db.listar_configs_publicas()
        self.assertTrue(pub["ai_key_configurada"])
        self.assertNotIn("sk-teste-123", str(pub))
        self.cen.salvar_chave_ia("")
        self.assertEqual(self.cen.chave_ia(), "")
        self.assertFalse(self.db.listar_configs_publicas()["ai_key_configurada"])

    def test_chave_antiga_no_banco_continua_valendo(self):
        self.db.set_config("ai_api_key", "antiga")
        self.assertEqual(self.cen.chave_ia(), "antiga")
        self.assertTrue(self.db.listar_configs_publicas()["ai_key_configurada"])

    def test_sem_ia_ligada_nao_consulta_o_cofre_nem_a_rede(self):
        self.nt.obter_segredo_canal = lambda canal: self.fail("não devia consultar o cofre com a IA desligada")
        self._falso(AssertionError("não devia ir à rede"))
        self.assertFalse(self.cen.chamar_ia("oi")["ok"])

    def test_cada_provedor_fala_no_seu_formato(self):
        casos = {
            "grok": ("https://api.x.ai/v1/chat/completions", "Authorization", {"choices": [{"message": {"content": "ok"}}]}),
            "anthropic": ("https://api.anthropic.com/v1/messages", "x-api-key", {"content": [{"type": "text", "text": "ok"}]}),
            "gemini": ("https://generativelanguage.googleapis.com/v1beta/models/m1:generateContent", "x-goog-api-key", {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}),
            "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "Authorization", {"choices": [{"message": {"content": "ok"}}]}),
        }
        for prov, (url, cab, resp) in casos.items():
            self.pedidos.clear()
            self._falso(resp)
            r = self.cen.chamar_ia("oi", config={"provider": prov, "api_key": "k", "model": "m1"})
            self.assertTrue(r["ok"], (prov, r))
            self.assertEqual(r["resposta"], "ok")
            self.assertEqual(self.pedidos[0][0], url)
            self.assertIn(cab, self.pedidos[0][1])
            self.assertNotIn("k", self.pedidos[0][0], "a chave vai no cabeçalho, nunca no endereço")

    def test_lista_de_modelos_tira_o_que_nao_conversa(self):
        self._falso({"data": [{"id": "gpt-x"}, {"id": "text-embedding-3"}, {"id": "whisper-1"}, {"id": "gpt-y"}]})
        r = self.cen.listar_modelos_ia({"provider": "openai", "api_key": "k"})
        self.assertEqual(r["modelos"], ["gpt-x", "gpt-y"])
        self._falso({"models": [{"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent"]}, {"name": "models/emb", "supportedGenerationMethods": ["embedContent"]}]})
        self.assertEqual(self.cen.listar_modelos_ia({"provider": "gemini", "api_key": "k"})["modelos"], ["gemini-a"])

    def test_erros_viram_frase_que_da_para_entender(self):
        self._falso(urllib.error.HTTPError("u", 401, "x", {}, None))
        self.assertIn("recusou a chave", self.cen.chamar_ia("oi", config={"provider": "openai", "api_key": "k", "model": "m"})["erro"])
        self._falso(urllib.error.URLError("recusado"))
        erro = self.cen.listar_modelos_ia({"provider": "ollama"})["erro"]
        self.assertIn("Ollama", erro)
        self.assertIn("aberto neste computador", erro)
        self.assertIn("Escolha o modelo", self.cen.chamar_ia("oi", config={"provider": "openai", "api_key": "k", "model": ""})["erro"])

    def test_trocar_de_provedor_nao_leva_o_endereco_nem_a_chave_do_antigo(self):
        self.db.set_config("ai_provider", "ollama")
        self.db.set_config("ai_base_url", "http://localhost:11434/v1")
        self.cen.salvar_chave_ia("chave-do-antigo")
        self._falso({"data": []})
        self.cen.listar_modelos_ia({"provider": "deepseek", "api_key": ""})
        url, cab, _ = self.pedidos[0]
        self.assertEqual(url, "https://api.deepseek.com/v1/models")
        self.assertNotIn("Authorization", cab)

    def test_aviso_de_provento_diz_o_valor_e_quanto_cai_na_conta(self):
        import alertas
        amanha = (date.today() + timedelta(days=1)).isoformat()
        with self.db.conectar() as c:
            c.execute("DELETE FROM ativos")
            c.execute("INSERT INTO ativos (ticker, nome, classe, quantidade, preco_medio, criado_em) VALUES ('PETR4','Petrobras','acao_br',100,30,?)", (amanha,))
            aid = c.execute("SELECT id FROM ativos WHERE ticker = 'PETR4'").fetchone()["id"]
            c.execute("""INSERT INTO proventos (ativo_id, emissor_id, data_coleta, ticker, tipo_evento, data_com, data_pagamento, valor_por_ativo, moeda,
                         quantidade_elegivel, status, aliquota_ir_pct, chave_dedup)
                         VALUES (?, 'PETR', ?, 'PETR4','jcp','2026-08-21','2026-12-21',0.4716,'BRL',NULL,'ANUNCIADO',15,'k9')""", (aid, amanha))
            pid = c.execute("SELECT id FROM proventos WHERE chave_dedup = 'k9'").fetchone()["id"]
        txt = alertas._frase_provento(pid)
        self.assertIn("JCP de R$ 0,4716 por ação", txt)
        self.assertIn("Você tem 100 hoje: R$ 47,16 sem imposto, R$ 40,09 na conta", txt)
        self.assertIn("Data-com 21/08/2026, pagamento 21/12/2026", txt)


if __name__ == "__main__":
    unittest.main()
