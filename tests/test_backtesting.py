"""Testes do Motor de Backtesting Orientado a Eventos (24 Métricas + Custos + Walk-Forward) — V3.0."""
import math, os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar, agora_iso
from backtest import executar_backtest


class TestBacktestingV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_bt_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_backtest_completo_custos_e_dados_insuficientes(self):
        db = self._tmp_db()
        # Dados insuficientes -> INDISPONIVEL
        self.assertEqual(executar_backtest(["NADA3"], db_path=db)["status"], "INDISPONIVEL")

        d0 = date(2024, 1, 2)
        now = agora_iso()
        rows = []
        for i in range(120):
            dt = (d0 + timedelta(days=i)).strftime("%Y-%m-%d")
            px = 20.0 * (1.0 + i * 0.004 + 0.05 * math.sin(i * 0.2))
            rows.append(("PETR4", dt, px, px * 1.01, px * 0.99, px, px, 100000.0, "BRL", None, "Test", "OBSERVADO", now))
        with conectar(db) as conn:
            conn.executemany(
                "INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
        r_baixo = executar_backtest(["PETR4"], regra="buy_and_hold", custo_pct=0.05, db_path=db)
        r_alto = executar_backtest(["PETR4"], regra="buy_and_hold", custo_pct=2.0, db_path=db)
        self.assertEqual(r_baixo["status"], "CALCULADO")
        self.assertGreater(r_baixo["metricas"]["patrimonio_final"], r_alto["metricas"]["patrimonio_final"])
        self.assertIn("vies_sobrevivencia", r_baixo["protecoes_integridade"])
        self.assertIsNotNone(r_baixo["walk_forward"]["out_of_sample_30_pct"])
