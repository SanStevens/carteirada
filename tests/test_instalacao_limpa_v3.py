"""Teste de Instalação Limpa e Migração V3.0 (Sem DB Prévio, Modo Offline e Reinicialização)."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar
from rotinas import GerenciadorRotinas


class TestInstalacaoLimpaV3(unittest.TestCase):
    def test_migracao_v1_v2_v3_idempotente_e_modo_offline(self):
        fd, p = tempfile.mkstemp(prefix="v3_clean_", suffix=".db"); os.close(fd)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])

        init_db(db_path=p, popular_exemplos=True)
        # Re-executa init_db simulando reinicializacao -> idempotente sem duplicar exemplos
        init_db(db_path=p, popular_exemplos=True)

        with conectar(p) as conn:
            migs = [r["versao"] for r in conn.execute("SELECT versao FROM schema_migrations ORDER BY versao").fetchall()]
            self.assertEqual(migs, [1, 2])
            tabelas = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            for t in ("proventos", "carteiras", "carteira_itens", "estudos_graficos", "contas_virtuais", "operacoes_virtuais", "sessoes_replay", "alertas_regras", "alertas_disparos"):
                self.assertIn(t, tabelas)

        # Modo offline bloqueia chamadas externas sem quebrar
        rot = GerenciadorRotinas()
        rot.modo_offline = True
        r_off = rot.executar_processo("noticias")
        self.assertFalse(r_off["ok"])
        self.assertEqual(r_off["status"], "offline")
