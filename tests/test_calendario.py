"""Testes do Calendário de Proventos — Carteirada V3.0."""
import os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar, agora_iso
from dividendos import registrar_provento, calendario_proventos


class TestCalendarioV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_cal_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_visoes_filtros_e_alerta_proximo(self):
        db = self._tmp_db()
        with conectar(db) as conn:
            conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('BBAS3', 'BB', 'acao_br', 'Bancos', 100, 15, 0, ?)", (agora_iso(),))
        d3 = (date.today() + timedelta(days=3)).strftime("%Y-%m-%d")
        d5 = (date.today() + timedelta(days=5)).strftime("%Y-%m-%d")
        registrar_provento("BBAS3", "jcp", 0.40, data_com=d3, data_pagamento=d5, status="ANUNCIADO", url_documento="https://ri.bb.com.br/doc", db_path=db)

        for v in ("diaria", "semanal", "mensal", "anual", "lista"):
            cal = calendario_proventos(visao=v, escopo="carteira", db_path=db)
            self.assertEqual(cal["total_eventos"], 1)
            self.assertEqual(len(cal["alertas_proximos_7d"]), 1)
