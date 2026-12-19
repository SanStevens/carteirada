"""Testes do Replay Histórico Progressivo (Ocultação Estrita de Candles Futuros) — V3.0."""
import os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar, agora_iso
from trading import criar_sessao_replay, avancar_replay


class TestReplayV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_rep_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_replay_oculta_futuro_e_avanca_progressivamente(self):
        db = self._tmp_db()
        d0 = date(2025, 1, 2)
        now = agora_iso()
        rows = [
            ("PETR4", (d0 + timedelta(days=i)).strftime("%Y-%m-%d"), 30 + i, 31 + i, 29 + i, 30 + i, 30 + i, 1000, "BRL", None, "Test", "OBSERVADO", now)
            for i in range(15)
        ]
        with conectar(db) as conn:
            conn.executemany(
                "INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
        s0 = criar_sessao_replay("PETR4", "2025-01-02", "2025-01-20", db_path=db)
        self.assertTrue(s0["ok"])
        self.assertEqual(len(s0["candles_visiveis"]), 1)  # Apenas o 1o candle visivel!

        s1 = avancar_replay(s0["id"], passos=3, acao="COMPRA", quantidade=100, db_path=db)
        self.assertEqual(len(s1["candles_visiveis"]), 4)
        self.assertEqual(s1["estado"]["posicao_qtd"], 100.0)
        self.assertGreater(s1["patrimonio_simulado"], 100000.0)
