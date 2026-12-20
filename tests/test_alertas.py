"""Testes da Central de Alertas Locais (Deduplicação, Cooldown, Leitura e 14 Gatilhos) — V3.0."""
import os, sys, tempfile, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar, agora_iso
from dividendos import registrar_provento
from alertas import criar_regra_alerta, avaliar_alertas, listar_alertas, marcar_alerta_lido


class TestAlertasV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_al_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_alerta_dispara_deduplica_e_marca_lido(self):
        db = self._tmp_db()
        with conectar(db) as conn:
            conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('PETR4', 'Petrobras', 'acao_br', 'Petróleo', 100, 35, 0, ?)", (agora_iso(),))
        d2 = (date.today() + timedelta(days=2)).strftime("%Y-%m-%d")
        registrar_provento("PETR4", "dividendo", 1.50, data_com=d2, data_pagamento=d2, status="ANUNCIADO", db_path=db)

        reg = criar_regra_alerta("rompimento", "PETR4", intervalo_min=60, db_path=db)
        self.assertTrue(reg["ok"])

        av1 = avaliar_alertas(db_path=db)
        self.assertGreaterEqual(av1["novos_disparos"], 1)
        # Segunda avaliacao imediata deduplica (0 novos)
        av2 = avaliar_alertas(db_path=db)
        self.assertEqual(av2["novos_disparos"], 0)

        # no dia seguinte, o mesmo provento anunciado e a mesma data-com não avisam de novo (antes avisavam todo dia)
        from unittest import mock
        amanha = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
        with mock.patch("alertas.hoje_iso", return_value=amanha):
            self.assertEqual(avaliar_alertas(db_path=db)["novos_disparos"], 0)

        lista = listar_alertas(apenas_nao_lidos=True, db_path=db)
        self.assertEqual(len(lista), 1)
        marcar_alerta_lido(lista[0]["id"], db_path=db)
        self.assertEqual(len(listar_alertas(apenas_nao_lidos=True, db_path=db)), 0)
