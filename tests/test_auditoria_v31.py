"""Auditoria Independente Carteirada V3.1 — Testes Reprodutíveis P0.1 a P0.7.

Cobre integralmente:
- P0.1: Backtesting com TWR, XIRR, separação de fluxos externos (aportes/retiradas),
        teste obrigatório de preço constante 100 com capital 10000 + aportes 5000 -> retorno 0%,
        e eliminação de IPCA 4,5% / Selic 10% fixos quando há dados históricos.
- P0.2: Registro executável das 24 estratégias com universos sintéticos diferenciadores,
        erro explícito para estratégia desconhecida, INDISPONIVEL sem dados e zero fallback Buy and Hold.
- P0.3: Armazenamento dedicado `candles_intradiarios`, 60 candles 1m -> 60 registros,
        reimportação sem duplicar, sem sobrescrever diários, agregação 60x1m -> 12x5m e replay 1m exclusivo.
- P0.4: Dividendos com datas independentes (None quando ausente), sem declarar pago sem evidência,
        sem elegibilidade na data-ex, 7 estados separados e tributação por vigência/investidor/jurisdição.
- P0.5: Radar completo de dividendos desacoplado da carteira pessoal sobre o universo B3
        (ações, FIIs, Fiagros, outros) com cache progressivo e contadores de cobertura.
- P0.7: Todos os 14 gatilhos de alertas com testes positivos e negativos independentes.
"""
import math
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from db import init_db, conectar, agora_iso, hoje_iso
from backtest import executar_backtest, calcular_xirr
from estrategias import REGISTRO_ESTRATEGIAS, executar_estrategia
from tecnica import importar_csv_ohlcv, carregar_candles_intradiarios, agregar_candles_intradiarios
from trading import criar_sessao_replay, avancar_replay
from dividendos import (
    registrar_provento, cancelar_provento, calcular_quantidade_elegivel,
    calcular_tributacao_provento, sincronizar_proventos_de_eventos,
    dashboard_dividendos, radar_dividendos, atualizar_cache_radar_dividendos,
    registrar_movimentacao,
)
from alertas import TIPOS_ALERTAS_14, criar_regra_alerta, avaliar_alertas, listar_alertas


class TestAuditoriaV31(unittest.TestCase):
    def _tmp_db(self) -> str:
        fd, p = tempfile.mkstemp(prefix="v31_aud_", suffix=".db")
        os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    # ------------------------------------------------------------------
    # P0.1 — Rentabilidade do backtesting (TWR, XIRR, fluxos, macro real)
    # ------------------------------------------------------------------
    def test_p01_teste_obrigatorio_aportes_preco_constante_e_taxas_historicas(self):
        db = self._tmp_db()
        now = agora_iso()
        # 6 meses de pregões com preço estritamente constante = 100.0
        d0 = date(2025, 1, 2)
        rows = []
        datas_validas = []
        for i in range(155):
            dt = d0 + timedelta(days=i)
            if dt.weekday() >= 5:
                continue
            ds = dt.strftime("%Y-%m-%d")
            datas_validas.append(ds)
            rows.append(("FLAT3", ds, 100.0, 100.0, 100.0, 100.0, 100.0, 100000.0, "BRL", None, "Test", "OBSERVADO", now))
        with conectar(db) as conn:
            conn.executemany(
                "INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
            # Insere Selic diária real (~13% a.a. != 10% fixo) e IPCA mensal real (0.6%/mês != 4.5% fixo)
            for ds in datas_validas:
                conn.execute(
                    "INSERT INTO macro_historico (chave, data, valor, unidade, fonte, status, atualizado_em) VALUES ('selic_diaria', ?, 0.0486, '%', 'BCB', 'OBSERVADO', ?)",
                    (ds, now),
                )
            for m in ("2025-01-01", "2025-02-01", "2025-03-01", "2025-04-01", "2025-05-01", "2025-06-01"):
                conn.execute(
                    "INSERT INTO macro_historico (chave, data, valor, unidade, fonte, status, atualizado_em) VALUES ('ipca_mensal', ?, 0.60, '%', 'BCB', 'OBSERVADO', ?)",
                    (m, now),
                )

        # 5 aportes mensais de 1000 = 5000 totais (fev, mar, abr, mai, jun)
        res = executar_backtest(
            tickers=["FLAT3"],
            regra="buy_and_hold",
            capital_inicial=10000.0,
            aporte_mensal=1000.0,
            custo_pct=0.0,
            slippage_pct=0.0,
            imposto_ganho_pct=0.0,
            db_path=db,
        )
        self.assertEqual(res["status"], "CALCULADO")
        m = res["metricas"]
        self.assertAlmostEqual(m["capital_inicial"], 10000.0, places=2)
        self.assertAlmostEqual(m["aportes"], 5000.0, places=2)
        self.assertAlmostEqual(m["retiradas"], 0.0, places=2)
        self.assertAlmostEqual(m["capital_liquido_investido"], 15000.0, places=2)
        self.assertAlmostEqual(m["patrimonio_final"], 15000.0, places=2)
        self.assertAlmostEqual(m["ganho_financeiro"], 0.0, places=2)
        self.assertAlmostEqual(m["dividendos"], 0.0, places=2)
        self.assertAlmostEqual(m["custos"], 0.0, places=2)
        self.assertAlmostEqual(m["twr_pct"], 0.0, places=4)
        self.assertAlmostEqual(m["xirr_pct"], 0.0, places=4)
        self.assertAlmostEqual(m["retorno_anualizado_pct"], 0.0, places=4)
        self.assertAlmostEqual(m["max_drawdown_pct"], 0.0, places=4)
        self.assertAlmostEqual(m["volatilidade_pct"], 0.0, places=4)

        # Verifica uso efetivo de Selic e IPCA históricos (não 10% nem 4,5% fixos!)
        self.assertEqual(res["protecoes_integridade"]["rf_fonte"], "OBSERVADO_SELIC_DIARIA")
        self.assertEqual(res["protecoes_integridade"]["inflacao_fonte"], "OBSERVADO_IPCA_HISTORICO")
        self.assertGreater(m["rf_anual_pct"], 12.0)
        self.assertAlmostEqual(m["inflacao_periodo_pct"], ((1.006 ** 6) - 1.0) * 100.0, places=2)
        self.assertLess(m["retorno_real_pct"], 0.0)

    # ------------------------------------------------------------------
    # P0.2 — Registro executável das 24 estratégias + universos sintéticos
    # ------------------------------------------------------------------
    def test_p02_24_estrategias_executaveis_e_proibicao_fallback(self):
        self.assertEqual(len(REGISTRO_ESTRATEGIAS), 24)

        # 1) Estratégia desconhecida -> ERRO explícito (zero fallback para Buy and Hold)
        err = executar_estrategia("estrategia_fantasma_xyz", [{"ticker": "A", "preco": 10.0}])
        self.assertEqual(err["status"], "ERRO")
        self.assertEqual(err["codigo"], "ESTRATEGIA_DESCONHECIDA")

        db = self._tmp_db()
        err_bt = executar_backtest(["PETR4"], regra="estrategia_fantasma_xyz", db_path=db)
        self.assertEqual(err_bt["status"], "ERRO")
        self.assertEqual(err_bt["codigo"], "ESTRATEGIA_DESCONHECIDA")

        # 2) Estratégia sem dados suficientes -> INDISPONIVEL (zero fallback)
        indisp = executar_estrategia("value_graham", [{"ticker": "SEM3", "preco": 20.0}])
        self.assertEqual(indisp["status"], "INDISPONIVEL")
        self.assertIn("SEM3", indisp["dados_faltantes"])

        # 3) Universo sintético projetado para diferenciar todas as 24 metodologias
        px_alta = [10.0 * (1.006 ** i) for i in range(260)]
        px_baixa = [50.0 * (0.998 ** i) for i in range(260)]
        px_estavel = [20.0 + 0.02 * math.sin(i * 0.3) for i in range(260)]
        px_volatil = [20.0 * (1.0 + 0.08 * math.sin(i * 0.7)) for i in range(260)]

        universo = [
            {
                "ticker": "VAL3", "classe": "acao_br", "setor_id": "industria", "preco": 10.0,
                "pl": 6.0, "pvp": 0.65, "lpa": 1.67, "vpa": 15.38, "liquidez_corrente": 2.4,
                "roic": 22.0, "roe": 21.0, "margem_liquida": 18.0, "div_pl": 0.4, "ebit_ev": 18.0,
                "crescimento_lpa": 28.0, "crescimento_receita": 16.0, "dy_pct": 8.5, "payout": 55.0,
                "cagr_dividendos": 12.0, "altman_z": 3.5, "market_cap": 3e9, "liquidez_diaria": 5e6,
                "ncav_por_acao": 14.0, "fco": 500e6, "precos": px_alta, "dist_max_52s_pct": 2.0, "volume_relativo": 1.8,
            },
            {
                "ticker": "BANC4", "classe": "acao_br", "setor_id": "bancos", "preco": 30.0,
                "pl": 8.0, "pvp": 1.1, "lpa": 3.75, "vpa": 27.27, "liquidez_corrente": 1.8,
                "roic": 18.0, "roe": 20.0, "margem_liquida": 22.0, "div_pl": 0.8, "ebit_ev": 14.0,
                "crescimento_lpa": 12.0, "crescimento_receita": 11.0, "dy_pct": 9.2, "payout": 60.0,
                "cagr_dividendos": 10.0, "altman_z": 2.8, "market_cap": 200e9, "liquidez_diaria": 400e6,
                "ncav_por_acao": 10.0, "fco": 2e9, "precos": px_estavel, "dist_max_52s_pct": 18.0, "volume_relativo": 1.0,
            },
            {
                "ticker": "CARO3", "classe": "acao_br", "setor_id": "varejo", "preco": 50.0,
                "pl": 45.0, "pvp": 6.0, "lpa": 1.11, "vpa": 8.33, "liquidez_corrente": 0.9,
                "roic": 5.0, "roe": 6.0, "margem_liquida": 2.0, "div_pl": 3.5, "ebit_ev": 3.0,
                "crescimento_lpa": 4.0, "crescimento_receita": 2.0, "dy_pct": 1.0, "payout": 120.0,
                "cagr_dividendos": -2.0, "altman_z": 1.2, "market_cap": 50e9, "liquidez_diaria": 80e6,
                "ncav_por_acao": 2.0, "fco": -50e6, "precos": px_baixa, "dist_max_52s_pct": 45.0, "volume_relativo": 0.7,
            },
            {
                "ticker": "IPCA35", "classe": "renda_fixa", "rf_tipo": "ipca", "setor_id": "renda_fixa",
                "preco": 100.0, "precos": px_estavel,
            },
            {
                "ticker": "SELIC29", "classe": "renda_fixa", "rf_tipo": "pos", "setor_id": "renda_fixa",
                "preco": 100.0, "precos": px_estavel,
            },
            {
                "ticker": "GOLD11", "classe": "exterior", "setor_id": "commodities",
                "preco": 20.0, "precos": px_volatil,
            },
        ]

        resultados = {}
        for eid in REGISTRO_ESTRATEGIAS:
            r = executar_estrategia(eid, universo)
            self.assertEqual(r["status"], "EXECUTADA", f"Estratégia {eid} falhou: {r}")
            soma = sum(r["alocacao"].values())
            self.assertAlmostEqual(soma, 1.0, places=3, msg=f"Soma de pesos != 1 em {eid}")
            resultados[eid] = r

        # Diferenciações comportamentais reais entre metodologias
        self.assertIn("VAL3", resultados["value_graham"]["selecionados"])
        self.assertNotIn("CARO3", resultados["value_graham"]["selecionados"])
        self.assertNotIn("BANC4", resultados["magic_formula"]["selecionados"])  # Magic Formula exclui bancos
        self.assertIn("BANC4", resultados["acumulacao_barsi"]["selecionados"])  # Barsi seleciona BESST
        self.assertNotIn("CARO3", resultados["acumulacao_barsi"]["selecionados"])
        self.assertIn("VAL3", resultados["small_caps"]["selecionados"])
        self.assertNotIn("BANC4", resultados["small_caps"]["selecionados"])
        self.assertAlmostEqual(resultados["all_weather"]["alocacao"]["IPCA35"], 0.40, places=2)
        self.assertAlmostEqual(resultados["permanent_portfolio"]["alocacao"]["GOLD11"], 0.25, places=2)
        self.assertAlmostEqual(resultados["barbell_taleb"]["alocacao"]["IPCA35"] + resultados["barbell_taleb"]["alocacao"]["SELIC29"], 0.80, places=2)
        self.assertAlmostEqual(resultados["carteira_60_40"]["alocacao"]["IPCA35"] + resultados["carteira_60_40"]["alocacao"]["SELIC29"], 0.40, places=2)
        self.assertGreater(resultados["risk_parity"]["alocacao"]["IPCA35"], resultados["risk_parity"]["alocacao"]["GOLD11"])
        self.assertFalse(resultados["coffee_can"]["rebalanceamento"]["permitir_vendas"])
        self.assertEqual(resultados["coffee_can"]["frequencia_dias"], 0)
        self.assertIn("VAL3", resultados["momentum"]["selecionados"])
        self.assertNotIn("CARO3", resultados["momentum"]["selecionados"])

    # ------------------------------------------------------------------
    # P0.3 — Candles intradiários, deduplicação, agregação 1m->5m e replay 1m
    # ------------------------------------------------------------------
    def test_p03_intradiario_60_candles_sem_duplicar_sem_sobrescrever_agregacao_e_replay(self):
        db = self._tmp_db()
        now = agora_iso()
        # Preço diário pré-existente que NÃO pode ser sobrescrito
        with conectar(db) as conn:
            conn.execute(
                "INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES ('PETR4', '2025-03-10', 37.5, 38.5, 37.0, 38.0, 38.0, 5000000, 'BRL', NULL, 'Diario', 'OBSERVADO', ?)",
                (now,),
            )

        # Gera 60 candles completos de 1 minuto (10:00 a 10:59 America/Sao_Paulo)
        linhas = ["timestamp,abertura,maxima,minima,fechamento,volume"]
        t0 = datetime(2025, 3, 10, 10, 0, 0)
        for i in range(60):
            ts = (t0 + timedelta(minutes=i)).strftime("%Y-%m-%d %H:%M:%S")
            px = 38.0 + i * 0.01
            linhas.append(f"{ts},{px:.2f},{px + 0.05:.2f},{px - 0.05:.2f},{px + 0.02:.2f},1000")
        csv_txt = "\n".join(linhas)

        r1 = importar_csv_ohlcv("PETR4", csv_txt, timeframe="1m", bolsa="B3", tz_padrao="America/Sao_Paulo", db_path=db)
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["tabela"], "candles_intradiarios")
        self.assertEqual(r1["importados"], 60)
        self.assertEqual(r1["total_armazenado"], 60)

        # Reimportação NÃO duplica registros
        r2 = importar_csv_ohlcv("PETR4", csv_txt, timeframe="1m", bolsa="B3", tz_padrao="America/Sao_Paulo", db_path=db)
        self.assertEqual(r2["total_armazenado"], 60)

        # Preço diário preservado intacto
        with conectar(db) as conn:
            row_d = conn.execute("SELECT fechamento, fonte FROM precos_historicos WHERE ticker='PETR4' AND data='2025-03-10'").fetchone()
        self.assertAlmostEqual(row_d["fechamento"], 38.0, places=4)
        self.assertEqual(row_d["fonte"], "Diario")

        # 60 candles completos de 1m -> exatamente 12 candles de 5m
        c1m = carregar_candles_intradiarios("PETR4", timeframe="1m", db_path=db)
        self.assertEqual(len(c1m), 60)
        self.assertEqual(c1m[0]["timestamp_original"], "2025-03-10 10:00:00")
        agg5 = agregar_candles_intradiarios(c1m, timeframe_destino="5m")
        self.assertTrue(agg5["ok"])
        self.assertEqual(len(agg5["candles"]), 12)
        self.assertAlmostEqual(agg5["candles"][0]["v"], 5000.0, places=2)

        # Replay 1m utiliza EXCLUSIVAMENTE candles_intradiarios
        rep = criar_sessao_replay("PETR4", "2025-03-10", "2025-03-10", timeframe="1m", db_path=db)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["fonte_serie"], "candles_intradiarios")
        self.assertEqual(rep["total_candles_sessao"], 60)
        self.assertEqual(len(rep["candles_visiveis"]), 1)
        rep2 = avancar_replay(rep["id"], passos=4, db_path=db)
        self.assertEqual(len(rep2["candles_visiveis"]), 5)

        # Ativo só com diário rejeita replay 1m
        rep_fail = criar_sessao_replay("SEM_INTRA3", "2025-03-10", "2025-03-10", timeframe="1m", db_path=db)
        self.assertFalse(rep_fail["ok"])

    # ------------------------------------------------------------------
    # P0.4 — Dividendos: datas independentes, data-ex, estados e tributação
    # ------------------------------------------------------------------
    def test_p04_dividendos_datas_elegibilidade_estados_e_tributacao(self):
        db = self._tmp_db()
        # 1) Datas independentes (nunca copiar data_ex para data_com ou data_pagamento)
        p_ex = registrar_provento("PETR4", "dividendo", 1.50, data_ex="2025-04-10", status="PAGAMENTO_CONFIRMADO", db_path=db)
        self.assertIsNone(p_ex["data_com"])
        self.assertEqual(p_ex["data_ex"], "2025-04-10")
        self.assertIsNone(p_ex["data_pagamento"])
        # Sem data_pagamento nem evidência -> NÃO pode ser PAGAMENTO_CONFIRMADO!
        self.assertEqual(p_ex["status_pagamento"], "PAGAMENTO_ANUNCIADO")
        self.assertEqual(p_ex["status_direito"], "HISTORICO_INSUFICIENTE")

        # 2) Compra na própria data-ex NÃO dá direito!
        registrar_movimentacao("PETR4", "2025-04-10", "compra", 100, 38.0, db_path=db)
        q_ex, modo_ex = calcular_quantidade_elegivel("PETR4", data_com=None, data_ex="2025-04-10", db_path=db)
        self.assertEqual(q_ex, 0.0)
        self.assertEqual(modo_ex, "DIREITO_ESTIMADO")

        # Compra no dia anterior à data-ex dá direito estimado
        registrar_movimentacao("PETR4", "2025-04-09", "compra", 50, 37.0, db_path=db)
        q_prev, _ = calcular_quantidade_elegivel("PETR4", data_com=None, data_ex="2025-04-10", db_path=db)
        self.assertEqual(q_prev, 50.0)

        # Com data_com conhecida e pagamento com evidência -> DIREITO_CONFIRMADO + PAGAMENTO_CONFIRMADO
        p_conf = registrar_provento(
            "PETR4", "jcp", 1.00, data_com="2025-04-09", data_ex="2025-04-10",
            data_pagamento="2025-04-25", status="PAGAMENTO_CONFIRMADO",
            evidencia_pagamento="Extrato B3 2025-04-25", db_path=db,
        )
        self.assertEqual(p_conf["status_direito"], "DIREITO_CONFIRMADO")
        self.assertEqual(p_conf["status_pagamento"], "PAGAMENTO_CONFIRMADO")

        # Retificação e cancelamento
        p_ret = registrar_provento(
            "PETR4", "jcp", 1.10, data_com="2025-04-09", data_ex="2025-04-10",
            data_pagamento="2025-04-25", status="PAGAMENTO_CONFIRMADO",
            evidencia_pagamento="Retificação RI", db_path=db,
        )
        self.assertEqual(p_ret["acao"], "EVENTO_RETIFICADO")
        self.assertTrue(p_ret["retificado"])
        c_res = cancelar_provento(p_ret["id"], db_path=db)
        self.assertEqual(c_res["status_evento"], "EVENTO_CANCELADO")

        # 3) Tributação por vigência, tipo de investidor e jurisdição
        self.assertEqual(calcular_tributacao_provento("rendimento_fii", tipo_investidor="PF", jurisdicao="BR")["aliquota_pct"], 0.0)
        self.assertEqual(calcular_tributacao_provento("rendimento_fii", tipo_investidor="PJ", jurisdicao="BR")["aliquota_pct"], 20.0)
        self.assertEqual(calcular_tributacao_provento("dividendo", data_evento="2025-06-01", tipo_investidor="NAO_RESIDENTE", jurisdicao="US")["aliquota_pct"], 0.0)
        self.assertEqual(calcular_tributacao_provento("dividendo", data_evento="2026-06-01", tipo_investidor="NAO_RESIDENTE", jurisdicao="US")["aliquota_pct"], 10.0)
        self.assertEqual(calcular_tributacao_provento("dividendo_internacional", moeda="USD", jurisdicao="BR", pais_emissor="US")["aliquota_pct"], 30.0)
        self.assertEqual(calcular_tributacao_provento("dividendo_internacional", moeda="USD", jurisdicao="UK", pais_emissor="US")["aliquota_pct"], 15.0)
        self.assertEqual(calcular_tributacao_provento("dividendo_internacional", moeda="USD", jurisdicao="BR", pais_emissor="IE")["aliquota_pct"], 0.0)

    # ------------------------------------------------------------------
    # P0.5 — Radar completo de dividendos desacoplado da carteira (B3)
    # ------------------------------------------------------------------
    def test_p05_radar_dividendos_desacoplado_universo_b3(self):
        db = self._tmp_db()
        # Carteira pessoal está 100% vazia, mas o Radar DEVE exibir o universo B3!
        rad = radar_dividendos(db_path=db)
        self.assertTrue(rad["desacoplado_da_carteira"])
        cov = rad["cobertura_universo"]
        self.assertGreaterEqual(cov["total_universo"], 60)
        self.assertGreater(cov["por_classe"]["acao_br"], 20)
        self.assertGreater(cov["por_classe"]["fii"], 10)
        self.assertGreater(cov["por_classe"]["fiagro"], 5)
        self.assertGreater(cov["por_classe"]["outros"], 3)

        # Coleta progressiva em cache local (sem rede externa no teste)
        upd = atualizar_cache_radar_dividendos(lote=10, buscar_externo=False, db_path=db)
        self.assertEqual(upd["processados_lote"], 10)
        rad2 = radar_dividendos(db_path=db)
        self.assertEqual(rad2["cobertura_universo"]["processados"], 10)

    # ------------------------------------------------------------------
    # P0.7 — Todos os 14 gatilhos de alertas (positivos e negativos)
    # ------------------------------------------------------------------
    def test_p07_todos_14_gatilhos_alertas_positivos_e_negativos(self):
        self.assertEqual(len(TIPOS_ALERTAS_14), 14)

        # 1) Caso NEGATIVO: banco vazio -> nenhum dos 14 gatilhos deve disparar
        db_neg = self._tmp_db()
        for tp in sorted(TIPOS_ALERTAS_14):
            r = criar_regra_alerta(tp, ticker="TEST3", parametros={"pl_max": 10, "margem_min_pct": 10}, intervalo_min=1, db_path=db_neg)
            self.assertTrue(r["ok"])
        av_neg = avaliar_alertas(db_path=db_neg)
        self.assertEqual(av_neg["novos_disparos"], 0)
        self.assertEqual(av_neg["gatilhos_suportados"], 14)

        # 2) Caso POSITIVO: condições reais satisfeitas para TODOS os 14 gatilhos
        db_pos = self._tmp_db()
        now = agora_iso()
        hoje = date.today()
        d3 = (hoje + timedelta(days=3)).strftime("%Y-%m-%d")
        d5 = (hoje + timedelta(days=5)).strftime("%Y-%m-%d")

        with conectar(db_pos) as conn:
            conn.execute("INSERT INTO ativos (ticker, nome, classe, setor, quantidade, preco_medio, exemplo, criado_em) VALUES ('ALV3', 'Alvo SA', 'acao_br', 'Energia Elétrica', 100, 20, 0, ?)", (now,))
            conn.execute("INSERT INTO fundamentos (ticker, preco, pl, pvp, roe, roic, graham_margem_pct, atualizado_em) VALUES ('ALV3', 20.0, 7.5, 0.9, 22.0, 18.0, 35.0, ?)", (now,))
            conn.execute("INSERT INTO demonstracoes (ticker, periodo, tipo_periodo, lucro_liquido, dividendos_pagos, fonte, atualizado_em) VALUES ('ALV3', '2024', 'anual', 1000, -400, 'CVM', ?)", (now,))
            conn.execute("INSERT INTO demonstracoes (ticker, periodo, tipo_periodo, lucro_liquido, dividendos_pagos, fonte, atualizado_em) VALUES ('ALV3', '2025', 'anual', 1000, -800, 'CVM', ?)", (now,))
            conn.execute("INSERT INTO noticias (categoria, ticker, titulo, titulo_norm, link, fonte, publicado_em, coletado_em, publicado_ts, direcao) VALUES ('ativo', 'ALV3', 'ALV3 anuncia forte lucro', 'alv3 anuncia forte lucro', 'https://ex.com/1', 'RI', ?, ?, 1750000000, 'positivo')", (hoje_iso(), now))
            # Série técnica para cruzamento_tecnico, volatilidade, volume e rompimento
            base_d = hoje - timedelta(days=40)
            for i in range(25):
                dt = (base_d + timedelta(days=i)).strftime("%Y-%m-%d")
                if i < 20:
                    px = 20.0 - i * 0.15 + (0.8 if i % 2 == 0 else -0.8)
                    vol = 10000.0
                elif i < 24:
                    px = 16.5
                    vol = 12000.0
                else:
                    # Último candle: rompe máxima de 20d, cruza SMA5 > SMA20, volume 5x e alta volatilidade
                    px = 28.0
                    vol = 80000.0
                conn.execute(
                    "INSERT INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado, volume, moeda, taxa_cambial, fonte, status, atualizado_em) VALUES ('ALV3', ?, ?, ?, ?, ?, ?, ?, 'BRL', NULL, 'Test', 'OBSERVADO', ?)",
                    (dt, px * 0.98, px * 1.01, px * 0.97, px, px, vol, now),
                )
            # Eventos de dividendos para Preço-Teto Bazin (DY > 6%)
            conn.execute(
                "INSERT INTO eventos_corporativos (ticker, data, tipo, valor, moeda, fonte, atualizado_em) VALUES ('ALV3', ?, 'dividendo', 3.0, 'BRL', 'Test', ?)",
                ((hoje - timedelta(days=60)).strftime("%Y-%m-%d"), now),
            )

        # Proventos para dividendo_anunciado, data_com_proxima, pagamento_proximo, aumento_dividendo (ALV3) e reducao_dividendo (RED3)
        registrar_provento("ALV3", "dividendo", 1.00, data_com=(hoje - timedelta(days=30)).strftime("%Y-%m-%d"), data_pagamento=(hoje - timedelta(days=20)).strftime("%Y-%m-%d"), status="PAGAMENTO_CONFIRMADO", db_path=db_pos)
        registrar_provento("ALV3", "dividendo", 1.50, data_com=d3, data_pagamento=d5, status="PAGAMENTO_ANUNCIADO", db_path=db_pos)
        registrar_provento("RED3", "dividendo", 2.00, data_com=(hoje - timedelta(days=30)).strftime("%Y-%m-%d"), data_pagamento=(hoje - timedelta(days=20)).strftime("%Y-%m-%d"), status="PAGAMENTO_CONFIRMADO", db_path=db_pos)
        registrar_provento("RED3", "dividendo", 1.00, data_com=(hoje - timedelta(days=5)).strftime("%Y-%m-%d"), data_pagamento=(hoje - timedelta(days=2)).strftime("%Y-%m-%d"), status="PAGAMENTO_CONFIRMADO", db_path=db_pos)

        for tp in sorted(TIPOS_ALERTAS_14):
            tk = "RED3" if tp == "reducao_dividendo" else "ALV3"
            params = {"pl_max": 10.0, "vol_min_pct": 20.0, "mult_media": 2.0, "variacao_min_pp": 10.0}
            criar_regra_alerta(tp, ticker=tk, parametros=params, intervalo_min=1, db_path=db_pos)

        av_pos = avaliar_alertas(db_path=db_pos)
        disparos = listar_alertas(db_path=db_pos)
        tipos_disparados = {d["tipo"] for d in disparos}
        self.assertEqual(tipos_disparados, TIPOS_ALERTAS_14, f"Faltaram gatilhos: {TIPOS_ALERTAS_14 - tipos_disparados}")
        self.assertGreaterEqual(av_pos["novos_disparos"], 14)


if __name__ == "__main__":
    unittest.main()
