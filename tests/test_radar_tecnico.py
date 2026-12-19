"""Testes do Radar Técnico (19 Scanners) — Carteirada V3.0."""
import os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar, agora_iso
from padroes import executar_radar_tecnico


class TestRadarTecnicoV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_rtec_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_radar_detecta_rompimento_e_volume_anormal(self):
        db = self._tmp_db()
        d0 = date(2025, 1, 2)
        rows = []
        now = agora_iso()
        for i in range(40):
            dt = (d0 + timedelta(days=i)).strftime("%Y-%m-%d")
            px = 20.0 if i < 39 else 23.0  # rompimento + alta > 3%
            vol = 1000.0 if i < 39 else 5000.0  # volume anormal > 1.8x
            rows.append(("TEST3", dt, px - 0.1, px + 0.1, px - 0.2, px, px, vol, "BRL", None, "Test", "OBSERVADO", now))
        with conectar(db) as conn:
            conn.executemany(
                "INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
        rad = executar_radar_tecnico(db_path=db)
        self.assertEqual(rad["ativos_analisados"], 1)
        sinais = set(rad["itens"][0]["sinais"])
        self.assertIn("rompimento_resistencia", sinais)
        self.assertIn("volume_anormal", sinais)
        self.assertIn("maior_alta", sinais)
