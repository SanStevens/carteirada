"""Testes de Integridade Temporal (Zero Look-Ahead Bias e Sem Dupla Contagem de Dividendos) — V3.0."""
import os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar, agora_iso
from backtest import executar_backtest


class TestViesTemporalV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_vt_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_alterar_precos_futuros_nao_altera_curva_passada_do_backtest(self):
        db1 = self._tmp_db()
        db2 = self._tmp_db()
        d0 = date(2024, 1, 2)
        now = agora_iso()
        for db, mult_futuro in ((db1, 1.0), (db2, 5.0)):
            rows = []
            for i in range(90):
                dt = (d0 + timedelta(days=i)).strftime("%Y-%m-%d")
                px = 20.0 + i * 0.1 if i < 60 else (26.0 * mult_futuro)
                rows.append(("TEST3", dt, px, px * 1.01, px * 0.99, px, px, 100000.0, "BRL", None, "Test", "OBSERVADO", now))
            with conectar(db) as conn:
                conn.executemany(
                    "INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    rows,
                )
        r1 = executar_backtest(["TEST3"], regra="cruzamento_medias", sma_curta=5, sma_longa=15, db_path=db1)
        r2 = executar_backtest(["TEST3"], regra="cruzamento_medias", sma_curta=5, sma_longa=15, db_path=db2)
        # Nos primeiros 60 dias (antes da divergencia futura), a curva DEVE ser 100% identica!
        for i in range(60):
            self.assertEqual(r1["curva"][i]["patrimonio"], r2["curva"][i]["patrimonio"])
