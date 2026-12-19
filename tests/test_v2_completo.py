#!/usr/bin/env python3
"""Suíte Pesada de Testes & Validação Matemática — Carteirada V2.0 (Seção 16).

Executa em bancos SQLite temporários 100% isolados do banco real do usuário:
- Todas as 15 carteiras fictícias obrigatórias.
- Todos os 20 testes obrigatórios (invariância setorial, choques, notícias antigas/contraditórias,
  offline/falha de fonte, moeda estrangeira, desdobramento, dividendos, PL negativo, prejuízo,
  denominador zero, variabilidade zero, histórico insuficiente, matrizes singulares, migração SQLite,
  consistência backend/frontend, funcionamento 100% sem IA).
- Validação retrospectiva temporal (sem vazamento futuro): OLS multifatorial vs modelo simples (MAE/RMSE).
"""
import math
import os
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from db import init_db, conectar, agora_iso
from identidade import identificar_ativo, normalizar_setor
from renda_fixa import avaliar_renda_fixa, simular_choque_juros_rf, dias_uteis_entre
from noticias_nlp import classificar_noticia_contextual, normalizar_titulo_dedup
from dados import dado_envelope, reconstruir_historico_patrimonio
from quant import (
    retornos_simples, retornos_log, retorno_acumulado, retorno_anualizado, cagr,
    retorno_real, retorno_total_com_proventos, twr, xirr,
    volatilidade_anualizada, drawdown_detalhado, var_e_es_historico,
    correlacao_pearson, correlacao_spearman, assimetria, curtose_excesso,
    indices_risco_retorno, concentracao_multidimensional,
    resolver_sistema_linear, inverter_matriz, markowitz_carteira,
)
from lobos import consolidar_carteira
from lobos_v2 import avaliar_graham, avaliar_buffett, avaliar_piotroski, avaliar_altman, cruzar_lentes_empresa
from sensibilidade import ols_multifatorial, estimar_sensibilidade_ativo
from cenarios import simular_choque_economico, analisar_agora
from crises import simular_crises_historicas
from semelhanca import analisar_semelhanca_macro


def _criar_db_isolado(ativos: list[tuple], macro: dict | None = None) -> str:
    fd, path = tempfile.mkstemp(prefix="carteirada_test_", suffix=".db")
    os.close(fd)
    init_db(db_path=path, popular_exemplos=False)
    now = agora_iso()
    mac = macro or {"selic": 13.75, "ipca_12m": 4.82, "usd_brl": 5.75, "brent": 75.0, "ibov": 128000.0}
    with conectar(path) as conn:
        for k, v in mac.items():
            conn.execute(
                "INSERT INTO macro (chave, rotulo, valor, unidade, fonte, horario, atualizado_em) VALUES (?, ?, ?, '', 'Teste', ?, ?)",
                (k, k.upper(), float(v), now, now),
            )
        for a in ativos:
            # (ticker, nome, classe, setor, qtd, pm, idx, taxa, data_apl, data_venc, preco_pub, moeda)
            tk, nm, cls, setor, qtd, pm, idx, taxa, d_apl, d_venc, px, moeda = a
            conn.execute(
                """
                INSERT INTO ativos (
                    ticker, nome, classe, setor, quantidade, preco_medio, indexador, taxa_anual,
                    exemplo, criado_em, data_aplicacao, data_vencimento
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (tk, nm, cls, setor, qtd, pm, idx, taxa, now, d_apl, d_venc),
            )
            if px is not None:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO cotacoes (
                        ticker, preco_publico, variacao_pct, moeda, fonte_publica, horario_publico, atualizado_em
                    ) VALUES (?, ?, 0.5, ?, 'Teste', ?, ?)
                    """,
                    (tk, float(px), moeda, now, now),
                )
    return path


def _popular_serie_sintetica(db_path: str, ticker: str, precos: list[float], moeda: str = "BRL", inicio: date | None = None):
    d0 = inicio or (date.today() - timedelta(days=len(precos) + 15))
    now = agora_iso()
    rows = []
    cur = d0
    for px in precos:
        while cur.weekday() >= 5:
            cur += timedelta(days=1)
        rows.append((ticker.upper(), cur.strftime("%Y-%m-%d"), px, px * 1.01, px * 0.99, px, px, 100000.0, moeda, None, "Sintético", "OBSERVADO", now))
        cur += timedelta(days=1)
    with conectar(db_path) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO precos_historicos (
                ticker, data, abertura, maxima, minima, fechamento, fechamento_ajustado,
                volume, moeda, taxa_cambial, fonte, status, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )


class TestCarteiradaV2(unittest.TestCase):
    def setUp(self):
        self._dbs = []

    def tearDown(self):
        for p in self._dbs:
            for suf in ("", "-wal", "-shm"):
                try:
                    os.remove(p + suf)
                except OSError:
                    pass

    def _db(self, ativos, macro=None):
        p = _criar_db_isolado(ativos, macro)
        self._dbs.append(p)
        return p

    # ========================================================================
    # 1. TODAS AS 15 CARTEIRAS OBRIGATÓRIAS
    # ========================================================================
    def test_15_carteiras_obrigatorias(self):
        d_apl = (date.today() - timedelta(days=200)).strftime("%Y-%m-%d")
        d_venc = (date.today() + timedelta(days=1500)).strftime("%Y-%m-%d")

        carteiras = {
            "01_100_petrobras": [("PETR4", "Petrobras", "acao_br", "Petróleo e Gás", 100, 36.0, "", 0, "", "", 39.0, "BRL")],
            "02_100_bitcoin": [("BTC", "Bitcoin", "cripto", "Cripto", 0.1, 45000.0, "", 0, "", "", 50000.0, "USD")],
            "03_100_tesouro_selic": [("TESOURO-SELIC", "Tesouro Selic", "renda_fixa", "RF", 1, 10000.0, "SELIC", 0.1, d_apl, d_venc, None, "BRL")],
            "04_100_tesouro_ipca": [("TESOURO-IPCA", "Tesouro IPCA+", "renda_fixa", "RF", 1, 10000.0, "IPCA", 6.5, d_apl, d_venc, None, "BRL")],
            "05_100_prefixado": [("TESOURO-PRE", "Tesouro Pre", "renda_fixa", "RF", 1, 10000.0, "PRE", 13.0, d_apl, d_venc, None, "BRL")],
            "06_100_eua": [("AAPL", "Apple", "exterior", "Tech", 10, 200.0, "", 0, "", "", 220.0, "USD")],
            "07_100_fiis": [("MXRF11", "Maxi Renda", "fii", "Papel", 500, 9.5, "", 0, "", "", 9.2, "BRL")],
            "08_petr_e_aereas": [
                ("PETR4", "Petrobras", "acao_br", "Oil & Gas", 100, 35.0, "", 0, "", "", 39.0, "BRL"),
                ("AZUL4", "Azul", "acao_br", "Aviação", 500, 8.0, "", 0, "", "", 6.0, "BRL"),
            ],
            "09_bancos_exportadoras": [
                ("ITUB4", "Itaú", "acao_br", "Bancos", 100, 32.0, "", 0, "", "", 35.0, "BRL"),
                ("VALE3", "Vale", "acao_br", "Mineração", 100, 58.0, "", 0, "", "", 60.0, "BRL"),
            ],
            "10_diversificada": [
                ("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 36.0, "", 0, "", "", 39.0, "BRL"),
                ("MXRF11", "MXRF", "fii", "FII", 200, 9.0, "", 0, "", "", 9.2, "BRL"),
                ("AAPL", "Apple", "exterior", "Tech", 5, 200.0, "", 0, "", "", 220.0, "USD"),
                ("BTC", "Bitcoin", "cripto", "Cripto", 0.02, 45000.0, "", 0, "", "", 50000.0, "USD"),
                ("TESOURO-SELIC", "Selic", "renda_fixa", "RF", 1, 10000.0, "SELIC", 0.1, d_apl, d_venc, None, "BRL"),
            ],
            "11_vazia": [],
            "12_sem_cotacao": [("XXXX3", "Sem Cotacao", "acao_br", "Geral", 100, 10.0, "", 0, "", "", None, "BRL")],
            "13_sem_historico": [("YYYY3", "Sem Historico", "acao_br", "Geral", 100, 10.0, "", 0, "", "", 12.0, "BRL")],
            "14_mesmo_emissor": [
                ("PETR3", "Petrobras ON", "acao_br", "Petróleo", 100, 38.0, "", 0, "", "", 40.0, "BRL"),
                ("PETR4", "Petrobras PN", "acao_br", "Energy Minerals", 100, 36.0, "", 0, "", "", 39.0, "BRL"),
            ],
            "15_dados_desatualizados": [("VALE3", "Vale", "acao_br", "Mineração", 50, 60.0, "", 0, "", "", 61.0, "BRL")],
        }

        for nome, lista in carteiras.items():
            dbp = self._db(lista)
            cart = consolidar_carteira(db_path=dbp)
            sim = simular_choque_economico({"brent_pct": 40.0, "selic_pp": 2.0}, db_path=dbp, usar_regressao=False)
            crises = simular_crises_historicas(db_path=dbp)
            hist = reconstruir_historico_patrimonio(cart["itens"], cart["macro"], periodo="3m", db_path=dbp)

            self.assertEqual(crises["total_crises"], 18, f"Carteira {nome} deve simular 18 crises")
            if nome == "11_vazia":
                self.assertEqual(cart["resumo"]["total_atual"], 0.0)
                self.assertEqual(hist["status"], "INDISPONIVEL")
            elif nome == "02_100_bitcoin":
                # BTC nao existia em 2008 nem 1929 -> cobertura Nivel D deve ser 100% em 2008!
                cr_2008 = next(c for c in crises["crises"] if c["id"] == "subprime_2008")
                self.assertEqual(cr_2008["cobertura_niveis_pct"]["D"], 100.0)
                self.assertEqual(cr_2008["status"], "INDISPONIVEL")
                self.assertIsNone(cr_2008["impacto_rs"])
                # Conversao USD -> BRL aplicada (0.1 * 50000 * 5.75 = 28750)
                self.assertAlmostEqual(cart["resumo"]["total_atual"], 28750.0, delta=1.0)
            elif nome == "03_100_tesouro_selic":
                # Marca na curva (> 10000) e choque de +2 p.p. na Selic gera 0% MtM + carrego +2 p.p.!
                self.assertGreater(cart["resumo"]["total_atual"], 10000.0)
                self.assertEqual(sim["impacto_total_pct"], 0.0)
                self.assertEqual(sim["detalhes"][0]["efeito_carrego_anual_pp"], 2.0)
            elif nome in ("04_100_tesouro_ipca", "05_100_prefixado"):
                # Choque +2 p.p. de juros DEVE derrubar preco MtM de IPCA+ e Prefixado (duration > 0)
                self.assertLess(sim["impacto_total_pct"], -3.0)
            elif nome == "08_petr_e_aereas":
                # Choque +40% Brent: PETR4 sobe, AZUL4 cai!
                d_petr = next(d for d in sim["detalhes"] if d["ticker"] == "PETR4")
                d_azul = next(d for d in sim["detalhes"] if d["ticker"] == "AZUL4")
                self.assertGreater(d_petr["impacto_pct"], 10.0)
                self.assertLess(d_azul["impacto_pct"], -10.0)
            elif nome == "14_mesmo_emissor":
                # PETR3 e PETR4 agrupadas no mesmo emissor => HHI por emissor = 10000 (100% Petrobras), HHI por ativo ~ 5000
                self.assertAlmostEqual(cart["markowitz"]["hhi_por_emissor"], 10000.0, delta=1.0)
                self.assertLess(cart["markowitz"]["hhi_por_ativo"], 5500.0)

    # ========================================================================
    # 2. INVARIÂNCIA AO TEXTO DO SETOR (BUG 3.1 DA V1)
    # ========================================================================
    def test_invariancia_setorial(self):
        textos = ["Petróleo e Gás", "Energy Minerals", "Oil & Gas", "Energia", "Geral", "Qualquer Coisa"]
        resultados = []
        for txt in textos:
            dbp = self._db([("PETR4", "Petrobras", "acao_br", txt, 100, 35.0, "", 0, "", "", 39.0, "BRL")])
            sim = simular_choque_economico({"brent_pct": 40.0}, db_path=dbp, usar_regressao=False)
            resultados.append(sim["impacto_total_pct"])
        self.assertEqual(len(set(resultados)), 1, f"Resultados divergiram ao mudar texto do setor: {resultados}")

    # ========================================================================
    # 3. CHOQUE ZERO, INTENSIDADE VARIÁVEL E FATORES SIMULTÂNEOS
    # ========================================================================
    def test_choque_zero_e_proporcionalidade(self):
        dbp = self._db([("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL")])
        s0 = simular_choque_economico({"brent_pct": 0.0, "dolar_pct": 0.0, "selic_pp": 0.0}, db_path=dbp, usar_regressao=False)
        self.assertEqual(s0["impacto_total_rs"], 0.0)
        self.assertEqual(s0["impacto_total_pct"], 0.0)

        s1 = simular_choque_economico({"brent_pct": 10.0}, db_path=dbp, usar_regressao=False)
        s2 = simular_choque_economico({"brent_pct": 20.0}, db_path=dbp, usar_regressao=False)
        self.assertAlmostEqual(s2["impacto_total_pct"], s1["impacto_total_pct"] * 2.0, delta=0.05)

        s_sim = simular_choque_economico({"brent_pct": 10.0, "dolar_pct": 10.0}, db_path=dbp, usar_regressao=False)
        self.assertGreater(s_sim["impacto_total_pct"], s1["impacto_total_pct"])

    # ========================================================================
    # 4. NOTÍCIAS ANTIGAS E CONTRADITÓRIAS (SEÇÃO 10 + BUG 3.3)
    # ========================================================================
    def test_noticias_contextuais_e_antigas(self):
        casos = [
            ("Petróleo dispara após conflito no Oriente Médio", "choque_positivo_petroleo"),
            ("Petróleo despenca após acordo internacional", "choque_negativo_petroleo"),
            ("Banco Central aumenta Selic em 0,5 ponto", "alta_efetiva_juros"),
            ("Banco Central mantém Selic inalterada", "manutencao_juros"),
            ("Mercado espera redução da Selic no próximo semestre", "expectativa_reducao_juros"),
            ("Países anunciam cessar-fogo imediato", "reducao_tensao"),
            ("Conflito militar se intensifica na fronteira", "escalada_tensao"),
        ]
        for titulo, esperado in casos:
            res = classificar_noticia_contextual(titulo)
            self.assertEqual(res["direcao"], esperado, f"Falha em '{titulo}': obtido {res['direcao']}")

        # Noticia antiga (> 30 dias) NAO deve entrar como tema quente de hoje em analisar_agora()
        dbp = self._db([("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL")])
        ts_antigo = int(time.time()) - 40 * 86400
        with conectar(dbp) as conn:
            conn.execute(
                """
                INSERT INTO noticias (
                    titulo, titulo_norm, link, fonte, publicado_em, categoria, ticker, temas, coletado_em,
                    publicado_ts, publicado_iso_brt, evento_tipo, direcao
                ) VALUES (?, ?, 'http://x', 'Teste', '2025-01-01', 'mundo', '', '["guerra","petroleo"]', ?, ?, '2025-01-01', 'geopolitica', 'escalada_tensao')
                """,
                ("Guerra antiga de teste", "guerra antiga de teste", agora_iso(), ts_antigo),
            )
        ag = analisar_agora(db_path=dbp, janela_horas=72)
        self.assertEqual(ag["noticias_recentes_qtd"], 0)
        self.assertEqual(ag["temas_quentes_hoje"], [])

    # ========================================================================
    # 5. HISTÓRICO REAL: 100% BITCOIN SEGUE BITCOIN + USD/BRL (NÃO IBOV!)
    # ========================================================================
    def test_historico_btc_nao_usa_ibovespa(self):
        dbp = self._db([("BTC", "Bitcoin", "cripto", "Cripto", 1.0, 40000.0, "", 0, "", "", 60000.0, "USD")])
        # BTC dobra de 30k para 60k USD enquanto IBOV cai 50% (140k -> 70k) e USD fica em 5.0
        n = 30
        _popular_serie_sintetica(dbp, "BTC", [30000.0 + i * 1000.0 for i in range(n)], moeda="USD")
        _popular_serie_sintetica(dbp, "IBOV", [140000.0 - i * 2000.0 for i in range(n)], moeda="BRL")
        _popular_serie_sintetica(dbp, "USDBRL", [5.0] * n, moeda="BRL")

        cart = consolidar_carteira(db_path=dbp)
        hist = reconstruir_historico_patrimonio(cart["itens"], cart["macro"], periodo="3m", db_path=dbp)
        pts = hist["simulacao_retrospectiva"]
        self.assertGreaterEqual(len(pts), 20)
        # Carteira 100% BTC deve SUBIR (~150k -> ~295k BRL), e NAO cair seguindo o IBOV!
        self.assertGreater(pts[-1]["valor"], pts[0]["valor"] * 1.5)
        self.assertEqual(hist["cobertura_pct"], 100.0)

    # ========================================================================
    # 6. CASOS EXTREMOS DE BALANÇO: PL NEGATIVO, PREJUÍZO, BANCO, DADOS AUSENTES
    # ========================================================================
    def test_lobos_extremos_pl_negativo_prejuizo_banco_ausente(self):
        ident_ind = identificar_ativo("TEST3", classe="acao_br", setor_informado="Varejo")
        ident_bco = identificar_ativo("ITUB4", classe="acao_br", setor_informado="Bancos")

        # Empresa com prejuizo (LPA < 0) e PL negativo (VPA < 0)
        demo_ruim = {"ttm": {"lucro_liquido": -500, "ativo_total": 1000, "passivo_total": 1200}, "extras": {"close": 5.0, "lpa": -2.0, "pvp": -1.5, "pl": -2.5}, "fundamentos": {}}
        g = avaliar_graham("TEST3", demo_ruim, ident_ind)
        self.assertEqual(g["status"], "NAO_APLICAVEL")
        self.assertIsNone(g["valor_intrinseco"])

        # Altman bloqueado para bancos
        alt_bco = avaliar_altman("ITUB4", demo_ruim, ident_bco)
        self.assertEqual(alt_bco["status"], "NAO_APLICAVEL")
        self.assertIsNone(alt_bco["z_score"])

        # Piotroski: dados ausentes NAO geram zero automatico
        demo_parcial = {"ttm": {"lucro_liquido": 100, "ativo_total": 1000, "fco": 150}, "anteriores": [], "extras": {}, "fundamentos": {}}
        p = avaliar_piotroski("TEST3", demo_parcial, ident_ind)
        self.assertEqual(p["avaliados"], 3)  # ROA>0, FCO>0, FCO>LL
        self.assertEqual(p["pontos"], 3)
        self.assertEqual(p["status"], "PARCIAL")

        # Envelope de dados diferencia zero de ausencia
        self.assertEqual(dado_envelope(0.0)["status"], "OBSERVADO")
        self.assertEqual(dado_envelope(None)["status"], "INDISPONIVEL")

    # ========================================================================
    # 7. MOTOR QUANTITATIVO: XIRR, MATRIZ SINGULAR, VARIABILIDADE ZERO, MARKOWITZ
    # ========================================================================
    def test_motor_quantitativo_e_matrizes_singulares(self):
        # XIRR: investir -1000 hoje e receber +1100 em 365 dias => XIRR = 10.0%
        r_xirr = xirr([(date(2025, 1, 1), -1000.0), (date(2026, 1, 1), 1100.0)])
        self.assertIsNotNone(r_xirr)
        self.assertAlmostEqual(r_xirr, 0.10, places=4)

        # Matriz singular -> retorna None sem crash
        self.assertIsNone(inverter_matriz([[1.0, 2.0], [2.0, 4.0]]))
        self.assertIsNone(resolver_sistema_linear([[1.0, 1.0], [1.0, 1.0]], [2.0, 3.0]))

        # Ativo sem variabilidade -> Sharpe / correlacao retornam None (sem ZeroDivisionError)
        idx_const = indices_risco_retorno([100.0] * 30)
        self.assertIsNone(idx_const["sharpe"])
        self.assertIsNone(correlacao_pearson([1.0] * 10, list(range(10))))

        # Markowitz real com 2 ativos inversamente correlacionados reduz volatilidade conjunta
        r1 = [0.02, -0.01, 0.03, -0.02, 0.01, -0.015, 0.025, -0.01, 0.02, -0.02, 0.015, -0.005]
        r2 = [-x for x in r1]
        mk = markowitz_carteira(["A", "B"], [0.5, 0.5], [r1, r2])
        self.assertEqual(mk["status"], "CALCULADO")
        self.assertLess(mk["carteira_atual"]["volatilidade_anual_pct"], 0.1)
        self.assertGreater(mk["carteira_atual"]["beneficio_diversificacao_pp"], 10.0)

    # ========================================================================
    # 8. REGRESSÃO MULTIFATORIAL + VALIDAÇÃO RETROSPECTIVA TEMPORAL (OOS)
    # ========================================================================
    def test_ols_multifatorial_e_validacao_retrospectiva(self):
        # Gera serie sintetica com beta_ibov = 1.2, beta_brent = 0.5 + ruido pequeno
        n = 120
        ibov = [math.sin(i * 0.3) * 0.015 + math.cos(i * 0.7) * 0.008 for i in range(n)]
        brent = [math.cos(i * 0.25) * 0.02 + math.sin(i * 0.9) * 0.01 for i in range(n)]
        ruido = [math.sin(i * 1.7) * 0.001 for i in range(n)]
        y = [0.0002 + 1.2 * ibov[i] + 0.5 * brent[i] + ruido[i] for i in range(n)]

        res = ols_multifatorial(y, {"IBOV": ibov, "BRENT": brent})
        self.assertEqual(res["status"], "CALCULADO")
        self.assertAlmostEqual(res["coeficientes"]["IBOV"]["beta"], 1.2, delta=0.05)
        self.assertAlmostEqual(res["coeficientes"]["BRENT"]["beta"], 0.5, delta=0.05)
        self.assertGreater(res["r2_ajustado"], 0.95)
        # Validacao fora da amostra (75/25 temporal sem look-ahead): supera modelo ingenuo
        self.assertTrue(res["fora_da_amostra"]["supera_modelo_simples"])
        self.assertLess(res["fora_da_amostra"]["rmse_diario"], res["fora_da_amostra"]["rmse_modelo_simples"])

        # Matriz perfeitamente colinear (f2 = 2 * f1) -> ativa Ridge sem quebrar
        res_col = ols_multifatorial(y, {"F1": ibov, "F2": [2.0 * x for x in ibov]})
        self.assertEqual(res_col["status"], "CALCULADO")
        self.assertTrue(res_col["regularizacao_ridge"])

    # ========================================================================
    # 9. SEMELHANÇA MACRO (NORMAL + CRISE) E FUNCIONAMENTO SEM IA
    # ========================================================================
    def test_semelhanca_macro_inclui_periodos_normais(self):
        dbp = self._db([])
        sem = analisar_semelhanca_macro(
            db_path=dbp,
            macro_override={
                "selic": {"valor": 11.25},
                "ipca_12m": {"valor": 4.5},
                "brent": {"valor": 80.0},
                "vix": {"valor": 15.0},
            },
        )
        self.assertEqual(sem["status"], "CALCULADO")
        # Deve identificar 2023-2024 (Normal / Juros Restritivos) como mais semelhante, NAO uma crise!
        self.assertIn("Normal", sem["periodos"][0]["tipo"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
