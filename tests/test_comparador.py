"""Testes do Comparador de Estratégias e 9 Benchmarks — Carteirada V3.0."""
import math, os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar, agora_iso
from backtest import comparar_estrategias


class TestComparadorV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_cmp_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_comparador_executa_multiplas_estrategias_e_benchmarks(self):
        db = self._tmp_db()
        d0 = date(2024, 1, 2)
        now = agora_iso()
        rows_p, rows_m = [], []
        for i in range(80):
            dt = (d0 + timedelta(days=i)).strftime("%Y-%m-%d")
            px = 20.0 + i * 0.15 + math.sin(i * 0.3)
            rows_p.append(("PETR4", dt, px, px + 0.5, px - 0.5, px, px, 100000, "BRL", None, "T", "OBSERVADO", now))
            rows_p.append(("IBOV", dt, 120000 + i * 100, 120500 + i * 100, 119500 + i * 100, 120000 + i * 100, 120000 + i * 100, 100000, "BRL", None, "T", "OBSERVADO", now))
            rows_m.append(("cdi_diario", dt, 0.04, "% a.d.", "BCB", "OBSERVADO", now))
        with conectar(db) as conn:
            conn.executemany("INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows_p)
            conn.executemany("INSERT INTO macro_historico (chave, data, valor, unidade, fonte, status, atualizado_em) VALUES (?,?,?,?,?,?,?)", rows_m)

        comp = comparar_estrategias(["PETR4"], db_path=db)
        self.assertEqual(comp["status"], "CALCULADO")
        self.assertEqual(len(comp["estrategias"]), 3)
        self.assertEqual(comp["benchmarks"]["IBOV"]["status"], "OBSERVADO")
        self.assertEqual(comp["benchmarks"]["CDI"]["status"], "OBSERVADO")
        self.assertEqual(comp["benchmarks"]["BITCOIN"]["status"], "INDISPONIVEL")
