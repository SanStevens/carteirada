"""Testes da Carteirada V3.2 — Memória de Mercado Incremental, Busca Global, Radar Inteligente, Raio-X e Dividend Trap."""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from db import init_db, conectar, agora_iso
from memoria_mercado import (
    sincronizar_memoria_mercado, buscar_ativos_memoria,
    toggle_favorito, estatisticas_memoria_mercado,
)
from radar_inteligente import (
    processar_descobertas_radar, consultar_radar_inteligente,
    novidades_desde, comparar_concorrentes, raio_x_ativo_completo,
)
from dividendos import detectar_dividend_trap, registrar_provento


def _universo_b3_sintetico():
    return [
        {"name": "PETR4", "description": "Petroleo Brasileiro SA Petrobras", "type": "stock", "subtype": "preferred", "sector": "Energy Minerals", "industry": "Integrated Oil", "close": 38.0, "change": 1.2, "volume": 30000000, "Value.Traded": 1.1e9, "relative_volume_10d_calc": 1.1, "market_cap_basic": 500e9, "price_52_week_high": 42.0, "price_52_week_low": 30.0, "Perf.1M": 2.0, "Perf.Y": -14.0, "Volatility.D": 2.1, "RSI": 52.0, "SMA50": 37.0, "SMA200": 35.0, "price_earnings_ttm": 5.5, "price_book_fq": 1.1, "dividend_yield_recent": 12.0, "return_on_equity": 24.0, "return_on_invested_capital": 18.0, "net_margin": 22.0, "debt_to_equity": 0.9, "earnings_per_share_basic_ttm": 6.9, "earnings_per_share_diluted_yoy_growth_ttm": 18.0, "free_cash_flow_ttm": 90e9, "cnpj": "33.000.167/0001-01"},
        {"name": "PETR4F", "description": "Fracionario Petrobras", "type": "stock", "subtype": "preferred", "sector": "Energy Minerals", "close": 38.0, "volume": 100},
        {"name": "PETR3", "description": "Petroleo Brasileiro SA Petrobras ON", "type": "stock", "subtype": "common", "sector": "Energy Minerals", "industry": "Integrated Oil", "close": 40.0, "change": 1.0, "volume": 10000000, "Value.Traded": 4e8, "market_cap_basic": 520e9, "price_earnings_ttm": 5.8, "price_book_fq": 1.15, "dividend_yield_recent": 11.4, "return_on_equity": 24.0, "return_on_invested_capital": 18.0, "net_margin": 22.0},
        {"name": "PRIO3", "description": "Prio SA", "type": "stock", "subtype": "common", "sector": "Energy Minerals", "industry": "Integrated Oil", "close": 44.0, "change": 2.5, "volume": 8000000, "Value.Traded": 3.5e8, "relative_volume_10d_calc": 2.8, "market_cap_basic": 40e9, "price_52_week_high": 44.5, "Perf.1M": 8.0, "Perf.Y": 15.0, "price_earnings_ttm": 9.0, "price_book_fq": 2.1, "dividend_yield_recent": 1.5, "return_on_equity": 26.0, "return_on_invested_capital": 20.0, "net_margin": 30.0},
        {"name": "BRAV3", "description": "Brava Energia SA", "type": "stock", "subtype": "common", "sector": "Energy Minerals", "industry": "Integrated Oil", "close": 18.0, "change": -3.0, "volume": 5000000, "Value.Traded": 9e7, "market_cap_basic": 8e9, "Perf.Y": -35.0, "price_earnings_ttm": -4.0, "price_book_fq": 0.9, "dividend_yield_recent": 0.0, "return_on_equity": -5.0, "return_on_invested_capital": 2.0, "net_margin": -8.0, "debt_to_equity": 3.1, "earnings_per_share_diluted_yoy_growth_ttm": -40.0, "free_cash_flow_ttm": -2e8},
        {"name": "RECV3", "description": "PetroReconcavo SA", "type": "stock", "subtype": "common", "sector": "Energy Minerals", "industry": "Integrated Oil", "close": 16.0, "change": 0.5, "volume": 3000000, "Value.Traded": 4.8e7, "market_cap_basic": 5e9, "price_earnings_ttm": 7.5, "price_book_fq": 1.2, "dividend_yield_recent": 8.0, "return_on_equity": 16.0, "return_on_invested_capital": 15.0, "net_margin": 19.0},
        {"name": "ITUB4", "description": "Itau Unibanco Holding SA", "type": "stock", "subtype": "preferred", "sector": "Finance", "industry": "Major Banks", "close": 34.0, "change": 0.4, "volume": 20000000, "Value.Traded": 6.8e8, "market_cap_basic": 330e9, "price_earnings_ttm": 8.5, "price_book_fq": 1.7, "dividend_yield_recent": 7.5, "return_on_equity": 21.0, "return_on_invested_capital": 16.0, "net_margin": 18.0, "earnings_per_share_basic_ttm": 4.0},
        {"name": "ITSA4", "description": "Itausa SA", "type": "stock", "subtype": "preferred", "sector": "Finance", "industry": "Major Banks", "close": 10.0, "change": 0.2, "volume": 15000000, "Value.Traded": 1.5e8, "market_cap_basic": 110e9, "price_earnings_ttm": 7.4, "price_book_fq": 1.3, "dividend_yield_recent": 8.2, "return_on_equity": 19.0, "return_on_invested_capital": 16.0, "net_margin": 25.0, "earnings_per_share_basic_ttm": 1.35},
        {"name": "SBSP3", "description": "Companhia de Saneamento Basico do Estado de Sao Paulo Sabesp", "type": "stock", "subtype": "common", "sector": "Utilities", "industry": "Water Utilities", "close": 95.0, "change": 0.8, "volume": 4000000, "Value.Traded": 3.8e8, "market_cap_basic": 65e9, "price_earnings_ttm": 12.0, "price_book_fq": 1.9, "dividend_yield_recent": 4.5, "return_on_equity": 16.0, "return_on_invested_capital": 12.0, "net_margin": 18.0},
        {"name": "HGLG11", "description": "CSHG Logistica Fundo de Investimento Imobiliario", "type": "fund", "subtype": "closedend", "sector": "Miscellaneous", "close": 158.0, "volume": 80000, "Value.Traded": 1.2e7, "dividend_yield_recent": 8.8},
        {"name": "XPML11", "description": "XP Malls Fundo de Investimento Imobiliario Shopping", "type": "fund", "subtype": "closedend", "sector": "Miscellaneous", "close": 105.0, "volume": 120000, "Value.Traded": 1.2e7, "dividend_yield_recent": 10.2},
        {"name": "KNCA11", "description": "Kinea Credito Agro Fiagro Imobiliario", "type": "fund", "subtype": "closedend", "sector": "Miscellaneous", "close": 98.0, "volume": 60000, "Value.Traded": 5.8e6, "dividend_yield_recent": 13.5},
        {"name": "JURO11", "description": "Sparta Infra FI-Infra Debentures Incentivadas", "type": "fund", "subtype": "closedend", "sector": "Miscellaneous", "close": 102.0, "volume": 40000, "Value.Traded": 4.1e6, "dividend_yield_recent": 12.0},
        {"name": "BOVA11", "description": "iShares Ibovespa Fundo de Indice ETF", "type": "fund", "subtype": "etf", "sector": "Miscellaneous", "close": 130.0, "volume": 5000000, "Value.Traded": 6.5e8},
        {"name": "AAPL34", "description": "Apple Inc BDR", "type": "dr", "subtype": "", "sector": "Electronic Technology", "close": 62.0, "volume": 200000, "Value.Traded": 1.2e7},
    ]


class TestMemoriaERadarV32(unittest.TestCase):
    def _tmp_db(self) -> str:
        fd, p = tempfile.mkstemp(prefix="v32_mem_", suffix=".db")
        os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_01_memoria_mercado_incremental_sem_sobrescrever_e_novos_ativos(self):
        db = self._tmp_db()
        u1 = _universo_b3_sintetico()
        r1 = sincronizar_memoria_mercado(data_ref="2026-01-10", registros_override=u1, db_path=db)
        self.assertTrue(r1["ok"])
        # PETR4F (fracionario) deve ser descartado -> 14 ativos unicos
        self.assertEqual(r1["total_ativos"], 14)
        self.assertEqual(r1["por_classe"]["acao_br"], 8)
        self.assertEqual(r1["por_classe"]["fii"], 2)
        self.assertEqual(r1["por_classe"]["fiagro"], 1)
        self.assertEqual(r1["por_classe"]["fi_infra"], 1)
        self.assertEqual(r1["por_classe"]["etf"], 1)
        self.assertEqual(r1["por_classe"]["bdr"], 1)

        # Dia 2: altera cotacao/PL de PETR4 e adiciona novo IPO (NOVO3)
        u2 = [dict(x) for x in u1]
        u2[0]["close"] = 41.0
        u2[0]["price_earnings_ttm"] = 7.5
        u2.append({"name": "NOVO3", "description": "Nova Empresa IPO SA", "type": "stock", "subtype": "common", "sector": "Technology Services", "close": 25.0, "volume": 500000, "Value.Traded": 1.2e7})
        r2 = sincronizar_memoria_mercado(data_ref="2026-01-11", registros_override=u2, db_path=db)
        self.assertEqual(r2["novos_ativos"], 1)
        self.assertGreaterEqual(r2["alteracoes_detectadas"], 2)

        # Garante que o historico do dia 1 NAO foi sobrescrito!
        with conectar(db) as conn:
            cots = conn.execute("SELECT data_ref, preco FROM mercado_cotacoes WHERE ticker = 'PETR4' ORDER BY data_ref ASC").fetchall()
        self.assertEqual(len(cots), 2)
        self.assertAlmostEqual(cots[0]["preco"], 38.0)
        self.assertAlmostEqual(cots[1]["preco"], 41.0)

        est = estatisticas_memoria_mercado(db_path=db)
        self.assertEqual(est["snapshots_salvos"], 2)

    def test_02_busca_global_inteligente_acentos_apelidos_setor_cnpj_e_typos(self):
        db = self._tmp_db()
        sincronizar_memoria_mercado(data_ref="2026-01-10", registros_override=_universo_b3_sintetico(), db_path=db)

        for query, esperados in (
            ("Petrobras", {"PETR4", "PETR3"}),
            ("Itaú", {"ITUB4", "ITSA4"}),
            ("Banco", {"ITUB4", "ITSA4"}),
            ("Logística", {"HGLG11"}),
            ("Shopping", {"XPML11"}),
            ("Saneamento", {"SBSP3"}),
            ("Petrobas", {"PETR4", "PETR3"}),  # tolerancia a erro de digitacao
            ("33.000.167/0001-01", {"PETR4"}),  # CNPJ
        ):
            res = buscar_ativos_memoria(query=query, db_path=db)
            tks = {x["ticker"] for x in res["itens"]}
            self.assertTrue(esperados.issubset(tks), f"Busca '{query}' retornou {tks}, esperado conter {esperados}")
            self.assertLess(res["tempo_ms"], 100.0)

        # Favoritos
        toggle_favorito("PETR4", db_path=db)
        favs = buscar_ativos_memoria(escopo="favoritos", db_path=db)
        self.assertEqual([x["ticker"] for x in favs["itens"]], ["PETR4"])

    def test_03_radar_inteligente_5_categorias_e_contexto_deterministico(self):
        db = self._tmp_db()
        sincronizar_memoria_mercado(data_ref="2026-01-10", registros_override=_universo_b3_sintetico(), db_path=db)
        res = processar_descobertas_radar(db_path=db)
        self.assertTrue(res["ok"])
        for cat in ("assimetrias", "dividendos", "lobos", "atipicos", "deterioracao"):
            self.assertGreaterEqual(res["contagens"][cat], 1, f"Categoria {cat} sem descobertas")
            card = res["descobertas"][cat][0]
            ctx = card["contexto"]
            for campo in ("o_que_aconteceu", "quando", "quanto_mudou", "por_que_identificado", "comparacao_historico", "comparacao_setor", "riscos_contraditorios", "qualidade_dados", "fonte"):
                self.assertTrue(ctx.get(campo), f"Campo contextual {campo} ausente em {cat}")

        cons = consultar_radar_inteligente(categoria="descobertas", escopo="fora_carteira", registrar_visita=True, db_path=db)
        self.assertGreater(cons["total"], 0)

    def test_04_concorrentes_compativeis_e_raio_x_fora_da_carteira(self):
        db = self._tmp_db()
        sincronizar_memoria_mercado(data_ref="2026-01-10", registros_override=_universo_b3_sintetico(), db_path=db)
        comp = comparar_concorrentes("PETR4", db_path=db)
        self.assertTrue(comp["ok"])
        tks_conc = {c["ticker"] for c in comp["concorrentes"]}
        self.assertTrue({"PRIO3", "BRAV3", "RECV3"}.issubset(tks_conc))
        self.assertNotIn("ITUB4", tks_conc)
        self.assertNotIn("HGLG11", tks_conc)
        self.assertGreaterEqual(comp["tamanho_amostra"], 4)
        self.assertIsNotNone(comp["comparativo_setorial"]["pl"]["mediana_setor"])

        # Raio-X funciona para ativo que NAO esta na carteira do usuario!
        rx = raio_x_ativo_completo("PRIO3", db_path=db)
        self.assertTrue(rx["ok"])
        self.assertFalse(rx["na_carteira"])
        self.assertEqual(rx["ticker"], "PRIO3")
        self.assertTrue(rx["comparacao_setorial_e_concorrentes"]["ok"])

    def test_05_dividend_trap_calcula_campos_historicos_reais(self):
        db = self._tmp_db()
        now = agora_iso()
        hoje = date.today()
        with conectar(db) as conn:
            # Queda de cotacao de 40% em 12 meses
            for i in range(40):
                dt = (hoje - timedelta(days=350 - i * 8)).strftime("%Y-%m-%d")
                px = 50.0 * (1.0 - 0.40 * (i / 39.0))
                conn.execute(
                    "INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES ('TRAP3', ?, ?, ?, ?, ?, ?, 100000, 'BRL', NULL, 'Test', 'OBSERVADO', ?)",
                    (dt, px, px, px, px, px, now),
                )
            # 2 demonstracoes anuais com queda de margem operacional e lucro > 1.35x EBIT
            conn.execute("INSERT INTO demonstracoes (ticker, periodo, tipo_periodo, receita, ebit, lucro_liquido, fco, ativo_total, dividendos_pagos, fonte, atualizado_em) VALUES ('TRAP3', '2024', 'anual', 1000, 200, 150, 160, 2000, -100, 'CVM', ?)", (now,))
            conn.execute("INSERT INTO demonstracoes (ticker, periodo, tipo_periodo, receita, ebit, lucro_liquido, fco, ativo_total, dividendos_pagos, fonte, atualizado_em) VALUES ('TRAP3', '2025', 'anual', 1000, 100, 180, 50, 1700, -120, 'CVM', ?)", (now,))
            conn.execute("INSERT INTO demonstracoes (ticker, periodo, tipo_periodo, receita, ebit, lucro_liquido, fco, ativo_total, dividendos_pagos, fonte, atualizado_em) VALUES ('TRAP3', 'TTM', 'ttm', 1000, 100, 180, 50, 1700, -120, 'CVM', ?)", (now,))
            # 3 anos consecutivos de reducao de dividendos
            for ano, val in (("2023", 3.0), ("2024", 2.0), ("2025", 1.0)):
                conn.execute(
                    "INSERT INTO eventos_corporativos (ticker, data, tipo, valor, moeda, fonte, atualizado_em) VALUES ('TRAP3', ?, 'dividendo', ?, 'BRL', 'Test', ?)",
                    (f"{ano}-06-15", val, now),
                )
            # Serie historica de DY
            for dt_r, dy_v in (("2025-01-10", 6.0), ("2025-07-10", 8.0), ("2026-01-10", 14.0)):
                conn.execute(
                    "INSERT INTO mercado_dividendos_historicos (ticker, data_ref, dy_12m, dpa_12m, fonte, coletado_em) VALUES ('TRAP3', ?, ?, 1.0, 'Test', ?)",
                    (dt_r, dy_v, now),
                )
        registrar_provento("TRAP3", "distribuicao_extraordinaria", 2.0, data_com="2025-05-01", recorrencia="EXTRAORDINARIO", db_path=db)

        trap = detectar_dividend_trap("TRAP3", db_path=db)
        indisp_txt = " ".join(trap.get("criterios_indisponiveis") or [])
        self.assertNotIn("Variação de cotação 12m", indisp_txt)
        self.assertGreaterEqual(len(trap["evidencias_risco"]), 2)


if __name__ == "__main__":
    unittest.main()
