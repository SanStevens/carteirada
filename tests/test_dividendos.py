"""Testes de Dividendos: elegibilidade por movimentações, JCP, cancelamento, retificação, USD, desdobramento/grupamento."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db, conectar, agora_iso
from dividendos import registrar_provento, cancelar_provento, calcular_quantidade_elegivel, dashboard_dividendos


class TestDividendosV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_div_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_elegibilidade_antes_aquisicao_venda_antes_data_com_desdobramento_grupamento(self):
        db = self._tmp_db()
        now = agora_iso()
        with conectar(db) as conn:
            conn.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, criado_em) VALUES ('PETR4', '2025-03-10', 'compra', 100, 35, 3500, ?)", (now,))
            conn.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, criado_em) VALUES ('PETR4', '2025-04-01', 'desdobramento', 2, 0, 0, ?)", (now,))
            conn.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, criado_em) VALUES ('PETR4', '2025-05-01', 'venda', 200, 20, 4000, ?)", (now,))

        # Dividendo ANTERIOR a aquisicao -> qtd elegivel = 0
        q_antes, modo = calcular_quantidade_elegivel("PETR4", "2025-03-01", db_path=db)
        self.assertEqual(q_antes, 0.0)
        self.assertEqual(modo, "REAL_MOVIMENTACOES")
        # Apos desdobramento 2x -> 200 acoes
        q_pos_split, _ = calcular_quantidade_elegivel("PETR4", "2025-04-15", db_path=db)
        self.assertEqual(q_pos_split, 200.0)
        # Apos venda anterior a data-com -> 0
        q_pos_venda, _ = calcular_quantidade_elegivel("PETR4", "2025-05-10", db_path=db)
        self.assertEqual(q_pos_venda, 0.0)

    def test_jcp_bruto_liquido_retificacao_cancelamento_amortizacao_e_usd_sem_cambio(self):
        db = self._tmp_db()
        now = agora_iso()
        with conectar(db) as conn:
            conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('ITUB4', 'Itaú', 'acao_br', 'Bancos', 100, 30, 0, ?)", (now,))
            conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('AAPL', 'Apple', 'exterior', 'Tech', 10, 200, 0, ?)", (now,))
            conn.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, criado_em) VALUES ('ITUB4', '2025-01-01', 'compra', 100, 30, 3000, ?)", (now,))
            conn.execute("INSERT INTO movimentacoes (ticker, data, tipo, quantidade, preco_unitario, valor_total, criado_em) VALUES ('AAPL', '2025-01-01', 'compra', 10, 200, 2000, ?)", (now,))

        # JCP 15% IRRF
        r1 = registrar_provento("ITUB4", "jcp", 1.00, data_com="2025-02-01", data_pagamento="2025-02-15", status="PAGO", db_path=db)
        self.assertAlmostEqual(r1["valor_bruto"], 100.0)
        self.assertAlmostEqual(r1["imposto_retido"], 15.0)
        self.assertAlmostEqual(r1["valor_liquido"], 85.0)

        # Retificacao (mesma chave dedup -> versao_evento = 2)
        r1_ret = registrar_provento("ITUB4", "jcp", 1.20, data_com="2025-02-01", data_pagamento="2025-02-15", status="PAGO", db_path=db)
        self.assertEqual(r1_ret["versao_evento"], 2)
        self.assertAlmostEqual(r1_ret["valor_liquido"], 102.0)

        # Evento cancelado nao entra nos totais
        r_canc = registrar_provento("ITUB4", "dividendo", 5.00, data_com="2025-03-01", data_pagamento="2025-03-10", status="PAGO", db_path=db)
        cancelar_provento(r_canc["id"], db_path=db)

        # Amortizacao NAO conta como renda ordinaria
        registrar_provento("ITUB4", "amortizacao", 2.00, data_com="2025-03-05", data_pagamento="2025-03-15", status="PAGO", db_path=db)

        # Dividendo em dolar SEM cambio historico -> contabilizado em ignorados (nao usa dolar ficticio)
        registrar_provento("AAPL", "dividendo_internacional", 0.50, data_com="2025-02-10", data_pagamento="2025-02-20", moeda="USD", status="PAGO", db_path=db)

        dash = dashboard_dividendos(db_path=db)
        self.assertAlmostEqual(dash["indicadores"]["acumulados"], 102.0, delta=0.1)
        self.assertAlmostEqual(dash["indicadores"]["eventos_nao_ordinarios_separados"], 200.0, delta=0.1)
        self.assertEqual(dash["eventos_usd_sem_cambio_ignorados"], 1)
