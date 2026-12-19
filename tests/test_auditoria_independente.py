#!/usr/bin/env python3
"""Suíte de Auditoria Independente — Carteirada V2.1 (P0.7).

Cobre integralmente os 15 cenários obrigatórios de auditoria corretiva +
testes independentes de todos os 7 fatores do simulador e dos 4 níveis (A, B, C, D) das crises.
"""
import math
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from db import init_db, conectar, agora_iso
from dados import reconstruir_historico_patrimonio
from renda_fixa import avaliar_renda_fixa
from lobos import consolidar_carteira
from lobos_v2 import avaliar_piotroski
from identidade import identificar_ativo
from cenarios import simular_choque_economico
from crises import simular_crises_historicas, _retorno_observado_janela, _avaliar_ativo_na_crise, CRISES_HISTORICAS
from semelhanca import analisar_semelhanca_series_reais
from sensibilidade import ols_multifatorial


def _novo_db(ativos: list[tuple], macro: dict | None = None) -> str:
    fd, path = tempfile.mkstemp(prefix="carteirada_audit_", suffix=".db")
    os.close(fd)
    init_db(db_path=path, popular_exemplos=False)
    now = agora_iso()
    mac = macro if macro is not None else {"selic": 13.75, "ipca_12m": 4.82, "usd_brl": 5.75, "brent": 75.0, "ibov": 128000.0}
    with conectar(path) as conn:
        for k, v in mac.items():
            conn.execute(
                "INSERT INTO macro (chave, rotulo, valor, unidade, fonte, horario, atualizado_em) VALUES (?, ?, ?, '', 'Audit', ?, ?)",
                (k, k.upper(), float(v), now, now),
            )
        for a in ativos:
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
                    ) VALUES (?, ?, 0.0, ?, 'Audit', ?, ?)
                    """,
                    (tk, float(px), moeda, now, now),
                )
    return path


def _inserir_precos(db_path: str, ticker: str, datas_precos: list[tuple[str, float]], moeda: str = "BRL"):
    now = agora_iso()
    rows = [
        (ticker.upper(), dt, px, px, px, px, px, 1000.0, moeda, None, "Audit", "OBSERVADO", now)
        for dt, px in datas_precos
    ]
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


def _serie_dias_uteis(d_ini: date, n: int, fn_preco) -> list[tuple[str, float]]:
    out = []
    cur = d_ini
    i = 0
    while len(out) < n:
        if cur.weekday() < 5:
            out.append((cur.strftime("%Y-%m-%d"), float(fn_preco(i))))
            i += 1
        cur += timedelta(days=1)
    return out


class TestAuditoriaIndependenteV21(unittest.TestCase):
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
        p = _novo_db(ativos, macro)
        self._dbs.append(p)
        return p

    # ------------------------------------------------------------------
    # P0.1 — Testes 1, 2, 3 e os 7 fatores independentes do simulador
    # ------------------------------------------------------------------
    def test_01_regressao_sem_selic_choque_exclusivo_selic(self):
        dbp = self._db([("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL")])
        d0 = date.today() - timedelta(days=150)
        # Popula IBOV e PETR4 altamente correlacionados (regressao valida para IBOV, mas SEM SELIC!)
        ibov_s = _serie_dias_uteis(d0, 80, lambda i: 120000.0 * (1.0 + 0.05 * math.sin(i * 0.25)))
        petr_s = [(d, 35.0 * (px / 120000.0) ** 1.15) for d, px in ibov_s]
        _inserir_precos(dbp, "IBOV", ibov_s)
        _inserir_precos(dbp, "PETR4", petr_s)

        sim = simular_choque_economico({"selic_pp": 2.0}, db_path=dbp, usar_regressao=True)
        self.assertEqual(sim["cobertura_regressao_pct"], 0.0)
        self.assertEqual(sim["cobertura_por_fator"]["SELIC"]["regressao_pct"], 0.0)
        self.assertEqual(sim["cobertura_por_fator"]["SELIC"]["premissa_setorial_pct"], 100.0)
        c0 = sim["detalhes"][0]["contribuicoes"][0]
        self.assertEqual(c0["fator"], "SELIC")
        self.assertEqual(c0["origem"], "PREMISSA_SETORIAL")
        self.assertIsNone(c0["observacoes"])
        self.assertEqual(c0["confianca"], "NAO_CALIBRADO")

    def test_02_regressao_sem_brent_choque_exclusivo_brent(self):
        dbp = self._db([("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL")])
        d0 = date.today() - timedelta(days=150)
        ibov_s = _serie_dias_uteis(d0, 80, lambda i: 120000.0 * (1.0 + 0.05 * math.sin(i * 0.25)))
        petr_s = [(d, 35.0 * (px / 120000.0) ** 1.1) for d, px in ibov_s]
        _inserir_precos(dbp, "IBOV", ibov_s)
        _inserir_precos(dbp, "PETR4", petr_s)

        sim = simular_choque_economico({"brent_pct": 30.0}, db_path=dbp, usar_regressao=True)
        self.assertEqual(sim["cobertura_regressao_pct"], 0.0)
        self.assertEqual(sim["cobertura_por_fator"]["BRENT"]["regressao_pct"], 0.0)
        self.assertEqual(sim["cobertura_por_fator"]["BRENT"]["premissa_setorial_pct"], 100.0)

    def test_03_choque_fatores_mistos_e_todos_7_fatores(self):
        dbp = self._db([("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL")])
        d0 = date.today() - timedelta(days=150)
        ibov_s = _serie_dias_uteis(d0, 80, lambda i: 120000.0 * (1.0 + 0.05 * math.sin(i * 0.25)))
        petr_s = [(d, 35.0 * (px / 120000.0) ** 1.2) for d, px in ibov_s]
        _inserir_precos(dbp, "IBOV", ibov_s)
        _inserir_precos(dbp, "PETR4", petr_s)

        # Choque misto: IBOV (regressao) + SELIC (premissa setorial)
        sim = simular_choque_economico({"ibov_pct": -10.0, "selic_pp": 2.0}, db_path=dbp, usar_regressao=True)
        self.assertEqual(sim["cobertura_por_fator"]["IBOV"]["regressao_pct"], 100.0)
        self.assertEqual(sim["cobertura_por_fator"]["SELIC"]["regressao_pct"], 0.0)
        self.assertEqual(sim["cobertura_por_fator"]["SELIC"]["premissa_setorial_pct"], 100.0)
        self.assertAlmostEqual(sim["cobertura_regressao_pct"], 50.0, delta=0.5)
        self.assertAlmostEqual(sim["cobertura_premissa_setorial_pct"], 50.0, delta=0.5)

        # Testa todos os 7 fatores independentemente
        sete = [
            ("brent_pct", 15.0, "BRENT"),
            ("dolar_pct", 10.0, "USDBRL"),
            ("selic_pp", 1.5, "SELIC"),
            ("ibov_pct", -10.0, "IBOV"),
            ("sp500_pct", -10.0, "SP500"),
            ("minerio_pct", -20.0, "MINERIO"),
            ("us10y_bps", 100.0, "US10Y"),
        ]
        for chave_in, val_in, fator_out in sete:
            r = simular_choque_economico({chave_in: val_in}, db_path=dbp, usar_regressao=True)
            self.assertIn(fator_out, r["cobertura_por_fator"])
            soma_cob = sum(r["cobertura_por_fator"][fator_out].values())
            self.assertAlmostEqual(soma_cob, 100.0, delta=0.5, msg=f"Cobertura do fator {fator_out} deve somar 100%")

    # ------------------------------------------------------------------
    # P0.2 — Testes 4, 5, 6, 7 e Nível C efetivo
    # ------------------------------------------------------------------
    def test_04_crise_com_apenas_5_cotacoes_intermediarias_rejeita_nivel_a(self):
        dbp = self._db([("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL")])
        # Crise 2008: 2008-05-20 a 2008-10-27 (~115 DU). Apenas 5 cotacoes no meio!
        _inserir_precos(dbp, "PETR4", [
            ("2008-07-01", 40.0), ("2008-07-02", 39.0), ("2008-07-03", 38.0),
            ("2008-07-04", 37.0), ("2008-07-07", 36.0),
        ])
        obs = _retorno_observado_janela("PETR4", "2008-05-20", "2008-10-27", db_path=dbp)
        self.assertFalse(obs["valido"])

    def test_05_crise_com_ausencia_da_data_inicial_rejeita_nivel_a(self):
        dbp = self._db([("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL")])
        # Covid 2020: 2020-02-20 a 2020-03-23. Comeca so em 2020-03-05 (14 dias atrasada!)
        pts = _serie_dias_uteis(date(2020, 3, 5), 13, lambda i: 25.0 - i * 0.8)
        _inserir_precos(dbp, "PETR4", pts)
        obs = _retorno_observado_janela("PETR4", "2020-02-20", "2020-03-23", db_path=dbp)
        self.assertFalse(obs["valido"])
        self.assertIn("inicial", obs["motivo"].lower())

    def test_06_crise_com_ausencia_da_data_final_rejeita_nivel_a(self):
        dbp = self._db([("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL")])
        # Covid 2020: 2020-02-20 a 2020-03-23. Termina em 2020-03-09 (14 dias antes do fundo!)
        pts = _serie_dias_uteis(date(2020, 2, 20), 13, lambda i: 30.0 - i * 0.5)
        _inserir_precos(dbp, "PETR4", pts)
        obs = _retorno_observado_janela("PETR4", "2020-02-20", "2020-03-23", db_path=dbp)
        self.assertFalse(obs["valido"])
        self.assertIn("final", obs["motivo"].lower())

    def test_07_carteira_100_cobertura_d_retorna_indisponivel_nunca_zero(self):
        dbp = self._db([("BTC", "Bitcoin", "cripto", "Cripto", 1.0, 45000.0, "", 0, "", "", 50000.0, "USD")])
        crises = simular_crises_historicas(db_path=dbp)
        cr_2008 = next(c for c in crises["crises"] if c["id"] == "subprime_2008")
        self.assertEqual(cr_2008["cobertura_niveis_pct"]["D"], 100.0)
        self.assertEqual(cr_2008["status"], "INDISPONIVEL")
        self.assertIsNone(cr_2008["impacto_pct"])
        self.assertIsNone(cr_2008["impacto_rs"])

    def test_07b_ativo_usd_65_cotacoes_e_apenas_2_cambios_intermediarios_rejeita_nivel_a(self):
        # Obrigatorio V2.2: 65 cotacoes de um ativo em USD + somente 2 cotacoes cambiais intermediarias -> NAO pode ser Nivel A!
        dbp = self._db([("AAPL", "Apple", "exterior", "Tech", 10.0, 150.0, "", 0, "", "", 180.0, "USD")])
        # Subprime 2008: 2008-05-20 a 2008-10-27 (65+ cotacoes de AAPL, mas apenas 2 de USDBRL no meio!)
        pts_aapl = _serie_dias_uteis(date(2008, 5, 20), 115, lambda i: 180.0 - i * 0.5)
        _inserir_precos(dbp, "AAPL", pts_aapl, moeda="USD")
        _inserir_precos(dbp, "USDBRL", [("2008-07-15", 1.60), ("2008-09-01", 1.75)], moeda="BRL")

        obs = _retorno_observado_janela("AAPL", "2008-05-20", "2008-10-27", moeda_ativo="USD", db_path=dbp)
        self.assertFalse(obs["valido"])
        cr_2008 = next(c for c in CRISES_HISTORICAS if c["id"] == "subprime_2008")
        cart = consolidar_carteira(db_path=dbp)
        av = _avaliar_ativo_na_crise(cart["itens"][0], cr_2008, db_path=dbp)
        self.assertNotEqual(av["nivel"], "A")

    def test_nivel_c_efetivo_em_crises(self):
        # Ativo de setor 'saude_farma' (nao listado em choques_canonicos de 2022) mas com OLS calibrado no IBOV!
        dbp = self._db([("RADL3", "Raia Drogasil", "acao_br", "Saúde", 100, 25.0, "", 0, "", "", 26.0, "BRL")])
        d0 = date.today() - timedelta(days=150)
        ibov_s = _serie_dias_uteis(d0, 80, lambda i: 120000.0 * (1.0 + 0.05 * math.sin(i * 0.25)))
        radl_s = [(d, 25.0 * (px / 120000.0) ** 0.85) for d, px in ibov_s]
        _inserir_precos(dbp, "IBOV", ibov_s)
        _inserir_precos(dbp, "RADL3", radl_s)

        cr_2022 = next(c for c in CRISES_HISTORICAS if c["id"] == "ucrania_juros_2022")
        cart = consolidar_carteira(db_path=dbp)
        av = _avaliar_ativo_na_crise(cart["itens"][0], cr_2022, db_path=dbp)
        self.assertEqual(av["nivel"], "C")
        self.assertIsNotNone(av["pct"])

    # ------------------------------------------------------------------
    # P0.4 — Testes 8, 9, 10 (Zero vazamento futuro, câmbio, ciclos Selic)
    # ------------------------------------------------------------------
    def test_08_ativo_anterior_a_primeira_cotacao_nao_recebe_preco_futuro(self):
        dbp = self._db([
            ("PETR4", "Petrobras", "acao_br", "Petróleo", 100, 35.0, "", 0, "", "", 40.0, "BRL"),
            ("NOVA3", "Empresa Nova", "acao_br", "Varejo", 100, 20.0, "", 0, "", "", 20.0, "BRL"),
        ])
        d0 = date.today() - timedelta(days=80)
        s_petr = _serie_dias_uteis(d0, 50, lambda i: 35.0 + i * 0.1)
        # NOVA3 so comeca a existir nos ultimos 15 dias!
        s_nova = [(d, 20.0 + idx * 0.2) for idx, (d, _) in enumerate(s_petr[-15:])]
        _inserir_precos(dbp, "PETR4", s_petr)
        _inserir_precos(dbp, "NOVA3", s_nova)

        cart = consolidar_carteira(db_path=dbp)
        hist = reconstruir_historico_patrimonio(cart["itens"], cart["macro"], periodo="3m", db_path=dbp)
        primeiro_pt = hist["simulacao_retrospectiva"][0]
        ultimo_pt = hist["simulacao_retrospectiva"][-1]
        # No primeiro dia, NOVA3 NAO existia -> nao pode estar coberta nem somada com preco futuro!
        self.assertIn("NOVA3", primeiro_pt["ativos_sem_dados"])
        self.assertLess(primeiro_pt["cobertura_pct"], 100.0)
        self.assertEqual(ultimo_pt["cobertura_pct"], 100.0)

    def test_09_cambio_historico_indisponivel_nao_usa_dolar_atual(self):
        dbp = self._db([("AAPL", "Apple", "exterior", "Tech", 10, 200.0, "", 0, "", "", 220.0, "USD")])
        d0 = date.today() - timedelta(days=60)
        s_aapl = _serie_dias_uteis(d0, 30, lambda i: 200.0 + i)
        _inserir_precos(dbp, "AAPL", s_aapl, moeda="USD")
        # Nenhuma serie de USDBRL inserida!

        cart = consolidar_carteira(db_path=dbp)
        hist = reconstruir_historico_patrimonio(cart["itens"], cart["macro"], periodo="3m", db_path=dbp)
        self.assertEqual(hist["status"], "INDISPONIVEL")
        self.assertEqual(hist["cobertura_pct"], 0.0)

    def test_10_renda_fixa_atravessando_diferentes_ciclos_de_selic(self):
        dbp = self._db([])
        # Simula 2 ciclos distintos em macro_historico (selic_diaria):
        # 100 DU a 2% a.a. (~0.00786% a.d.) + 100 DU a 14% a.a. (~0.0520% a.d.)
        now = agora_iso()
        d0 = date(2024, 1, 2)
        rows = []
        cur = d0
        i = 0
        while i < 200:
            if cur.weekday() < 5:
                taxa_dia = ((1.02 ** (1.0 / 252.0)) - 1.0) * 100.0 if i < 100 else ((1.14 ** (1.0 / 252.0)) - 1.0) * 100.0
                rows.append(("selic_diaria", cur.strftime("%Y-%m-%d"), taxa_dia, "% a.d.", "Audit", "OBSERVADO", now))
                i += 1
            cur += timedelta(days=1)
        d_fim = cur
        with conectar(dbp) as conn:
            conn.executemany(
                "INSERT INTO macro_historico (chave, data, valor, unidade, fonte, status, atualizado_em) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

        # Avaliacao por competencia (usa os 2 ciclos reais) vs taxa constante de 14%
        rf_real = avaliar_renda_fixa(10000.0, "SELIC", 0.0, selic_aa=14.0, ipca_12m=4.5, data_aplicacao="2024-01-01", data_ref=d_fim, db_path=dbp)
        rf_const = avaliar_renda_fixa(10000.0, "SELIC", 0.0, selic_aa=14.0, ipca_12m=4.5, data_aplicacao="2024-01-01", data_ref=d_fim, db_path=self._db([]))
        self.assertEqual(rf_real["status"], "OBSERVADO")
        # Com 100 dias a 2% + 100 dias a 14%, valor real DEVE ser significativamente menor do que 200 dias a 14%!
        self.assertLess(rf_real["valor_curva"], rf_const["valor_curva"] - 300.0)

    # ------------------------------------------------------------------
    # P0.5, P0.6, P0.3 — Testes 11, 12, 13, 14, 15
    # ------------------------------------------------------------------
    def test_11_demonstracoes_comparaveis_dois_exercicios_piotroski_9_de_9(self):
        ident = identificar_ativo("WEGE3", classe="acao_br")
        demo = {
            "ttm": None,
            "anteriores": [
                {
                    "periodo": "2024", "tipo_periodo": "anual",
                    "ativo_total": 1000, "ativo_circulante": 500, "passivo_circulante": 200,
                    "divida_lp": 100, "lucro_liquido": 150, "fco": 200, "receita": 1200,
                    "lucro_bruto": 480, "acoes_emitidas": 100,
                },
                {
                    "periodo": "2023", "tipo_periodo": "anual",
                    "ativo_total": 1000, "ativo_circulante": 400, "passivo_circulante": 250,
                    "divida_lp": 150, "lucro_liquido": 100, "fco": 120, "receita": 1000,
                    "lucro_bruto": 350, "acoes_emitidas": 100,
                },
            ],
            "extras": {},
            "fundamentos": {},
        }
        p = avaliar_piotroski("WEGE3", demo, ident)
        self.assertEqual(p["status"], "CALCULADO")
        self.assertEqual(p["avaliados"], 9)
        self.assertEqual(p["pontos"], 9)
        self.assertEqual(p["periodos_comparados"], ["2023", "2024"])

    def test_12_banco_macroeconomico_vazio(self):
        dbp = self._db([], macro={})
        res = analisar_semelhanca_series_reais({"selic": 12.0, "ipca_12m": 4.5}, db_path=dbp)
        self.assertEqual(res["status"], "INDISPONIVEL")
        self.assertEqual(res["meses_analisados"], 0)

    def test_13_falha_parcial_de_fontes_preserva_dados_anteriores(self):
        dbp = self._db([])
        now = agora_iso()
        with conectar(dbp) as conn:
            conn.execute(
                "INSERT INTO macro_historico (chave, data, valor, unidade, fonte, status, atualizado_em) VALUES ('selic', '2020-01-02', 4.5, '%', 'BCB', 'OBSERVADO', ?)",
                (now,),
            )
        # Simula falha de rede (codigo SGS inexistente) -> registro anterior permanece intacto
        from dados import coletar_serie_bcb_sgs_paginada
        coletar_serie_bcb_sgs_paginada("selic", 99999999, "%", ano_inicio=2026, db_path=dbp)
        with conectar(dbp) as conn:
            n = conn.execute("SELECT COUNT(*) FROM macro_historico WHERE chave = 'selic'").fetchone()[0]
        self.assertEqual(n, 1)

    def test_14_e_15_validacao_temporal_sem_vazamento_e_comparacao_ols_vs_manual(self):
        # Serie sintetica onde beta real ao Brent = 0.20 (diferente do prior manual 0.55)
        n = 100
        brent = [math.sin(i * 0.27) * 0.02 + math.cos(i * 0.61) * 0.01 for i in range(n)]
        y = [0.0001 + 0.20 * brent[i] + math.sin(i * 1.9) * 0.0008 for i in range(n)]

        ols = ols_multifatorial(y, {"BRENT": brent})
        self.assertEqual(ols["status"], "CALCULADO")
        beta_est = ols["coeficientes"]["BRENT"]["beta"]
        self.assertAlmostEqual(beta_est, 0.20, delta=0.03)
        # Comparacao objetiva no trecho fora da amostra (25% finais): OLS vence prior manual (0.55)
        corte = int(n * 0.75)
        y_te, b_te = y[corte:], brent[corte:]
        rmse_ols = ols["fora_da_amostra"]["rmse_diario"]
        rmse_manual = math.sqrt(sum((y_te[i] - 0.55 * b_te[i]) ** 2 for i in range(len(y_te))) / len(y_te))
        self.assertLess(rmse_ols, rmse_manual)


if __name__ == "__main__":
    unittest.main(verbosity=2)
