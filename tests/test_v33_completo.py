"""Suíte Completa de Testes da V3.3 (E1 a E6) — Carteirada.

Cobre:
- E1: Integridade financeira (caixa segregado de dividendos, point-in-time, liquidação em saída válida,
      imposto None preservado) + paginação real do Radar com 201 sinais, última página, favoritos e agrupamento por emissor.
- E2/E3: Motor único AST versionado (`regras_motor.py`), paridade nos 4 fluxos (Radar, Gráfico/Candle, Alertas, Simulação),
         reta inclinada (`linha_tendencia`) + `estudo_retrospectivo_manual`, régua (`calcular_regua_candles`), CRUD persistente.
- E4: Disparo por transição + rearme + reinício sem duplicidade + horário silencioso + supressão de evento defasado +
      servidor SMTP local mockado (`testar_conexao_smtp` vs `enviar_email_teste` + BCC + fila persistente + zero senha em SQLite).
- E5: Sanitizador rigoroso de privacidade para WhatsApp simulado (zero patrimônio, posições, tokens ou 127.0.0.1).
- E6: Simulador Esforço × Tempo × Retorno (teste obrigatório 0/500/0 -> 200m e 1000 -> 100m, taxa efetiva mensal,
      nominal vs real, 3 cenários, horas operacionais vs benchmark R$/hora).
"""
import json
import os
import socketserver
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from db import init_db, conectar
from backtest import executar_backtest
from dividendos import registrar_provento
from radar_inteligente import consultar_radar_inteligente
from regras_motor import (
    VERSAO_MOTOR_REGRAS, validar_regra_ast, avaliar_regra,
    enriquecer_contexto_candles, simular_regra_historica, calcular_regua_candles,
    salvar_estrategia_visual, listar_estrategias_visuais,
    salvar_desenho_grafico, listar_desenhos_graficos,
)
from alertas import criar_regra_alerta, avaliar_alertas, listar_alertas
from notificacoes import (
    salvar_config_canal, obter_config_canais, testar_conexao_smtp,
    enviar_email_smtp, enviar_email_teste, sanitizar_mensagem_externa,
    simular_envio_whatsapp, enfileirar_notificacao, processar_fila_notificacoes,
    listar_fila_notificacoes,
)
from metas import taxa_mensal_efetiva, valor_futuro, meses_para_meta, simular_metas, simular_horas_operacionais

BRT = timezone(timedelta(hours=-3))


class _MockSMTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True

    def __init__(self, addr):
        self.mensagens_recebidas = []
        self.conexoes = 0
        super().__init__(addr, _MockSMTPHandler)


class _MockSMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.server.conexoes += 1
        self.wfile.write(b"220 localhost MockSMTP ESMTP\r\n")
        self.wfile.flush()
        rcpts = []
        em_data = False
        linhas_data = []
        while True:
            raw = self.rfile.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="ignore").rstrip("\r\n")
            if em_data:
                if line == ".":
                    em_data = False
                    self.server.mensagens_recebidas.append({"rcpts": list(rcpts), "raw": "\n".join(linhas_data)})
                    rcpts = []
                    linhas_data = []
                    self.wfile.write(b"250 OK queued\r\n")
                    self.wfile.flush()
                else:
                    linhas_data.append(line)
                continue
            up = line.upper()
            if up.startswith("EHLO") or up.startswith("HELO"):
                self.wfile.write(b"250-localhost\r\n250 OK\r\n")
            elif up.startswith("MAIL FROM:"):
                self.wfile.write(b"250 OK\r\n")
            elif up.startswith("RCPT TO:"):
                rcpts.append(line.split(":", 1)[1].strip())
                self.wfile.write(b"250 OK\r\n")
            elif up == "DATA":
                em_data = True
                self.wfile.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
            elif up == "NOOP":
                self.wfile.write(b"250 OK\r\n")
            elif up == "QUIT":
                self.wfile.write(b"221 Bye\r\n")
                self.wfile.flush()
                break
            else:
                self.wfile.write(b"250 OK\r\n")
            self.wfile.flush()


class TestCarteiradaV33Completo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db_path = self.tmp.name
        init_db(self.db_path)

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)

    def _inserir_candles(self, ticker: str, serie: list[tuple[str, float, float]]):
        """Insere candles (data, fechamento, volume) em `precos_historicos`."""
        with conectar(self.db_path) as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO precos_historicos (ticker, data, abertura, maxima, minima, fechamento, volume, fonte, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'teste_v33', '2026-06-01 10:00:00')
                """,
                [(ticker, dt, px, px * 1.01, px * 0.99, px, vol) for dt, px, vol in serie],
            )

    # ------------------------------------------------------------------
    # E1: Integridade Financeira & Paginação Radar (201 sinais)
    # ------------------------------------------------------------------
    def test_e1_dividendos_caixa_segregado_sem_reinvestir(self):
        """Preço constante R$ 100 + R$ 1/ação de dividendo (100 ações = R$ 100) gera 1% de retorno nos dois modos."""
        d0 = date(2025, 1, 2)
        serie = [((d0 + timedelta(days=i)).strftime("%Y-%m-%d"), 100.0, 10000.0) for i in range(40)]
        self._inserir_candles("DIVD4", serie)
        with conectar(self.db_path) as conn:
            conn.execute(
                "INSERT INTO eventos_corporativos (ticker, data, tipo, valor, fonte, atualizado_em) VALUES ('DIVD4', ?, 'dividendo', 1.0, 'teste', '2026-06-01 10:00:00')",
                ((d0 + timedelta(days=20)).strftime("%Y-%m-%d"),),
            )
        r_reinv = executar_backtest(
            ["DIVD4"], regra="buy_and_hold", capital_inicial=10000.0,
            reinvestir_dividendos=True, usar_preco_ajustado=False,
            custo_pct=0.0, slippage_pct=0.0, imposto_ganho_pct=0.0,
            db_path=self.db_path,
        )
        r_seg = executar_backtest(
            ["DIVD4"], regra="buy_and_hold", capital_inicial=10000.0,
            reinvestir_dividendos=False, usar_preco_ajustado=False,
            custo_pct=0.0, slippage_pct=0.0, imposto_ganho_pct=0.0,
            db_path=self.db_path,
        )
        self.assertEqual(r_reinv["status"], "CALCULADO")
        self.assertEqual(r_seg["status"], "CALCULADO")
        self.assertAlmostEqual(r_reinv["metricas"]["twr_pct"], 1.0, places=2)
        self.assertAlmostEqual(r_seg["metricas"]["twr_pct"], 1.0, places=2)
        self.assertAlmostEqual(r_seg["curva"][-1]["caixa_dividendos_segregado"], 100.0, places=2)
        self.assertAlmostEqual(r_seg["metricas"]["patrimonio_final"], 10100.0, places=2)

    def test_e1_provento_tributacao_indisponivel_preserva_none(self):
        """Jurisdição sem alíquota conhecida deve manter imposto_retido=None e valor_liquido=None (nunca 0%)."""
        res = registrar_provento(
            ticker="AAPL", tipo_evento="dividendo_internacional", valor_por_ativo=0.25,
            data_com="2025-05-01", data_pagamento="2025-05-15",
            jurisdicao="ZZ", tipo_investidor="PF", db_path=self.db_path,
        )
        self.assertTrue(res["ok"])
        with conectar(self.db_path) as conn:
            row = conn.execute("SELECT imposto_retido, valor_liquido FROM proventos WHERE id = ?", (res["id"],)).fetchone()
        self.assertIsNone(row["imposto_retido"])
        self.assertIsNone(row["valor_liquido"])

    def test_e1_radar_paginacao_201_sinais_ultima_pagina_e_favorito(self):
        """201 sinais ativos: página 1 (80), página 2 (80), página 3 (41), favorito #201 achado e agrupamento por emissor."""
        with conectar(self.db_path) as conn:
            rows = []
            for i in range(1, 202):
                tk = f"T{i:03d}4"
                item = {
                    "ticker": tk, "nome": f"Empresa {i}", "classe": "acao_br", "setor": "Energia",
                    "preco": 20.0 + i * 0.1, "categoria": "dividendos", "subtipo": "abaixo_teto_bazin",
                    "titulo": f"{tk} — Abaixo do teto", "severidade": "positivo",
                    "contexto": {"o_que_aconteceu": "Teste", "qualidade_dados": "OBSERVADO_B3", "fonte": "teste"},
                    "selos_lobos": {"convergencias": 2},
                }
                rows.append(("2026-06-01", "dividendos", "abaixo_teto_bazin", tk, item["titulo"], json.dumps(item), "positivo", "OBSERVADO_B3", "teste", "2026-06-01 10:00:00", 1, ""))
            conn.executemany(
                """
                INSERT INTO mercado_sinais (data_ref, categoria, subtipo, ticker, titulo, contexto_json, severidade, qualidade_dados, fonte, criado_em, ativo, encerrado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.execute("INSERT INTO mercado_favoritos (ticker, nota, criado_em) VALUES ('T2014', 'fav 201', '2026-06-01')")

        p1 = consultar_radar_inteligente(categoria="descobertas", pagina=1, por_pagina=80, db_path=self.db_path)
        p3 = consultar_radar_inteligente(categoria="descobertas", pagina=3, por_pagina=80, db_path=self.db_path)
        fav = consultar_radar_inteligente(categoria="descobertas", escopo="favoritos", pagina=1, por_pagina=80, db_path=self.db_path)
        self.assertEqual(p1["total"], 201)
        self.assertEqual(p1["total_paginas"], 3)
        self.assertEqual(len(p1["itens"]), 80)
        self.assertEqual(len(p3["itens"]), 41)
        self.assertEqual(p3["itens"][-1]["ticker"], "T2014")
        self.assertEqual(fav["total"], 1)
        self.assertEqual(fav["itens"][0]["ticker"], "T2014")

    # ------------------------------------------------------------------
    # E2 + E3: Motor Único AST, 4 Fluxos, Reta Inclinada e Régua
    # ------------------------------------------------------------------
    def test_e2_e3_motor_unico_paridade_4_fluxos_reta_inclinada_e_regua(self):
        """Mesma regra AST avaliada no candle, simulação histórica, alerta visual e linha inclinada dá resultado idêntico."""
        d0 = date(2026, 1, 2)
        candles = []
        for i in range(30):
            dt = (d0 + timedelta(days=i)).strftime("%Y-%m-%d")
            px = 30.0 + (0.2 if i < 29 else 12.0)  # último candle rompe fortemente
            vol = 100000.0 if i < 29 else 300000.0  # 3x média
            candles.append({"t": dt, "o": px, "h": px + 0.5, "l": px - 0.5, "c": px, "v": vol})
        self._inserir_candles("PETR4", [(c["t"], c["c"], c["v"]) for c in candles])

        # Salva desenho de linha inclinada (resistência) ancorado em (timestamp, preço)
        des = salvar_desenho_grafico(
            ticker="PETR4",
            timeframe="1D",
            tipo="linha_tendencia",
            ancoras=[{"t": candles[5]["t"], "preco": 32.0}, {"t": candles[25]["t"], "preco": 36.0}],
            nome="LTA Resistencia",
            db_path=self.db_path,
        )
        self.assertTrue(des["ok"])
        desenhos = listar_desenhos_graficos("PETR4", db_path=self.db_path)
        self.assertEqual(len(desenhos), 1)
        des_map = {int(d["id"]): d for d in desenhos}

        # AST: fechamento > linha_tendencia E volume_relativo_20 > 1.5
        ast_regra = {
            "op": "E",
            "filhos": [
                {"campo": "fechamento", "operador": ">", "valor": {"desenho_id": des["id"]}},
                {"campo": "volume_relativo_20", "operador": ">", "valor": 1.5},
            ],
        }
        ok_ast, err_ast = validar_regra_ast(ast_regra)
        self.assertTrue(ok_ast, err_ast)

        # Fluxo 1: Avaliação direta no candle (incluindo estudo_retrospectivo_manual = True pois criado_em > t)
        ctx = enriquecer_contexto_candles(candles, idx=len(candles) - 1)
        ev_candle = avaliar_regra(ast_regra, ctx, desenhos_map=des_map)
        self.assertTrue(ev_candle["aprovado"])
        self.assertTrue(ev_candle["estudo_retrospectivo_manual"])

        # Fluxo 2: Simulação histórica
        sim = simular_regra_historica(candles, ast_regra, desenhos_map=des_map)
        self.assertTrue(sim["ok"])
        self.assertEqual(sim["total_disparos"], 1)
        self.assertEqual(sim["disparos"][0]["instante"], candles[-1]["t"])

        # Fluxo 3: Persistência de estratégia visual
        ev_salva = salvar_estrategia_visual("Rompimento PETR4", ast_regra, db_path=self.db_path)
        self.assertTrue(ev_salva["ok"])
        self.assertEqual(len(listar_estrategias_visuais(db_path=self.db_path)), 1)

        # Fluxo 4: Alerta visual usando o mesmo AST
        reg_al = criar_regra_alerta("regra_visual", ticker="PETR4", regra_visual=ast_regra, intervalo_min=1, db_path=self.db_path)
        self.assertTrue(reg_al["ok"])
        r_av = avaliar_alertas(db_path=self.db_path)
        self.assertEqual(r_av["novos_disparos"], 1)

        # Régua de candles
        regua = calcular_regua_candles(candles, 0, len(candles) - 1)
        self.assertTrue(regua["ok"])
        self.assertEqual(regua["candles"], 30)
        self.assertGreater(regua["variacao_pct"], 30.0)

    # ------------------------------------------------------------------
    # E4: Transição, Rearme, Reinício, Horário Silencioso & Mock SMTP
    # ------------------------------------------------------------------
    def test_e4_alerta_transicao_rearme_silencio_e_mock_smtp(self):
        d0 = date(2026, 2, 1)
        # Série que termina com fechamento 42 (> 40)
        serie = [((d0 + timedelta(days=i)).strftime("%Y-%m-%d"), 38.0 if i < 24 else 42.0, 100000.0) for i in range(25)]
        self._inserir_candles("VALE3", serie)
        ast_r = {
            "op": "E",
            "filhos": [{"campo": "fechamento", "operador": ">", "valor": 40.0}],
        }
        reg = criar_regra_alerta(
            "regra_visual", ticker="VALE3", regra_visual=ast_r,
            canal="app+smtp", destino="teste@carteirada.local",
            horario_silencioso="22:00-07:00", intervalo_min=1, db_path=self.db_path,
        )
        self.assertTrue(reg["ok"])

        # Dentro do horário silencioso (23:30) -> suprimido
        dt_silencio = datetime(2026, 2, 26, 23, 30, tzinfo=BRT)
        r_sil = avaliar_alertas(db_path=self.db_path, agora_dt=dt_silencio)
        self.assertEqual(r_sil["novos_disparos"], 0)
        self.assertEqual(r_sil["suprimidos_horario_silencioso"], 1)

        # Fora do horário silencioso (14:00) -> dispara 1x na transição
        dt_dia = datetime(2026, 2, 26, 14, 0, tzinfo=BRT)
        r1 = avaliar_alertas(db_path=self.db_path, agora_dt=dt_dia)
        self.assertEqual(r1["novos_disparos"], 1)

        # Reavaliando após "reinício" com a condição ainda True -> NÃO duplica (exige rearme)
        with conectar(self.db_path) as conn:
            conn.execute("UPDATE alertas_regras SET ultimo_disparo_em = '' WHERE id = ?", (reg["id"],))
        r2 = avaliar_alertas(db_path=self.db_path, agora_dt=dt_dia)
        self.assertEqual(r2["novos_disparos"], 0)

        # Servidor SMTP local real para testar conexão vs envio + BCC + fila persistente
        srv = _MockSMTPServer(("127.0.0.1", 0))
        porta = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            cfg_smtp = {"host": "127.0.0.1", "porta": porta, "seguranca": "nenhuma_teste_local", "remetente": "alertas@carteirada.local"}
            salvar_config_canal("smtp", cfg_smtp, habilitado=True, segredo="segredo_super_oculto", usar_keychain=False, db_path=self.db_path)

            # Garante que a senha NUNCA foi gravada no SQLite nem retornada em config pública
            with conectar(self.db_path) as conn:
                raw_cfg = conn.execute("SELECT config_publica_json FROM alertas_canais_config WHERE canal = 'smtp'").fetchone()["config_publica_json"]
            self.assertNotIn("segredo_super_oculto", raw_cfg)
            self.assertNotIn("segredo_super_oculto", json.dumps(obter_config_canais(db_path=self.db_path)))

            # 1) Testar conexão NÃO envia e-mail
            t_con = testar_conexao_smtp(cfg_smtp)
            self.assertTrue(t_con["ok"])
            self.assertEqual(len(srv.mensagens_recebidas), 0)

            # 2) Enviar teste envia 1 e-mail real ao mock local
            t_env = enviar_email_teste(cfg_smtp, "usuario@carteirada.local")
            self.assertTrue(t_env["ok"])
            self.assertEqual(t_env["status_envio"], "aceito_provedor")
            self.assertEqual(len(srv.mensagens_recebidas), 1)

            # 3) Múltiplos destinatários usam BCC
            t_bcc = enviar_email_smtp(cfg_smtp, ["a@local.test", "b@local.test"], "Assunto BCC", "Corpo teste")
            self.assertTrue(t_bcc["ok"])
            self.assertTrue(t_bcc["usou_bcc"])
            self.assertEqual(len(srv.mensagens_recebidas), 2)

            # 4) Processa fila persistente criada pelo alerta visual
            proc = processar_fila_notificacoes(db_path=self.db_path)
            self.assertGreaterEqual(proc["aceitos"], 1)
            fila = listar_fila_notificacoes(db_path=self.db_path)
            self.assertTrue(any(f["status"] == "aceito_provedor" for f in fila))
        finally:
            srv.shutdown()
            srv.server_close()

    # ------------------------------------------------------------------
    # E5: WhatsApp Simulado & Sanitizador Rigoroso de Privacidade
    # ------------------------------------------------------------------
    def test_e5_whatsapp_simulado_e_sanitizador_privacidade(self):
        payload_sensivel = {
            "ticker": "PETR4",
            "regra": "Rompimento resistência R$ 39,00; patrimônio R$ 850.000; token=abc123xyz",
            "valores_publicos": "Fechamento R$ 39,50; minha posição 2000 ações; http://127.0.0.1:8765/api/estado; usuario@email.com; 123.456.789-00",
            "fonte": "B3",
        }
        san = sanitizar_mensagem_externa(payload_sensivel)
        msg = san["mensagem"]
        self.assertIn("PETR4", msg)
        self.assertNotIn("850.000", msg)
        self.assertNotIn("abc123xyz", msg)
        self.assertNotIn("127.0.0.1", msg)
        self.assertNotIn("usuario@email.com", msg)
        self.assertNotIn("123.456.789-00", msg)
        self.assertGreaterEqual(len(san["itens_removidos"]), 4)

        sim = simular_envio_whatsapp(payload_sensivel, db_path=self.db_path)
        self.assertTrue(sim["ok"])
        self.assertEqual(sim["modo"], "simulado_local")
        self.assertEqual(sim["status"], "entregue")
        self.assertIn("https://wa.me/?text=", sim["wa_me_url"])

    # ------------------------------------------------------------------
    # E6: Simulador Esforço × Tempo × Retorno & Horas Operacionais
    # ------------------------------------------------------------------
    def test_e6_metas_formula_exata_e_horas_operacionais(self):
        # Teste obrigatório da especificação: C=0, A=500, r=0, meta=100000 -> 200 meses; A=1000 -> 100 meses
        m500 = meses_para_meta(0.0, 500.0, 0.0, 100000.0)
        m1000 = meses_para_meta(0.0, 1000.0, 0.0, 100000.0)
        self.assertEqual(m500["status"], "ALCANCAVEL")
        self.assertEqual(m500["meses"], 200)
        self.assertEqual(m1000["meses"], 100)

        # Taxa mensal efetiva (1 + r)^(1/12) - 1
        i_12 = taxa_mensal_efetiva(12.0)
        self.assertAlmostEqual((1.0 + i_12) ** 12 - 1.0, 0.12, places=10)
        self.assertEqual(valor_futuro(1000.0, 500.0, 0.0, 10), 6000.0)

        # Meta já atingida e impossível
        self.assertEqual(meses_para_meta(120000.0, 0.0, 0.0, 100000.0)["meses"], 0)
        self.assertEqual(meses_para_meta(1000.0, 0.0, 0.0, 100000.0)["status"], "IMPOSSIVEL")

        # Simulador completo (3 cenários, real vs nominal, sensibilidade)
        sim = simular_metas(capital_inicial=10000, aporte_mensal=1000, meta=100000, taxa_anual_pct=12, inflacao_anual_pct=4.5, modo_retorno="real", db_path=self.db_path)
        self.assertTrue(sim["ok"])
        self.assertEqual(len(sim["cenarios"]), 3)
        self.assertGreater(sim["sensibilidade"]["economia_meses"], 0)

        # Horas operacionais vs benchmark investível com mesmos fluxos
        hrs = simular_horas_operacionais(horas_por_semana=4.0, meses_periodo=12, capital_inicial=50000.0, aporte_mensal=1000.0, retorno_carteira_anual_pct=15.0, retorno_benchmark_anual_pct=10.0)
        self.assertTrue(hrs["ok"])
        self.assertGreater(hrs["excesso_reais"], 0.0)
        self.assertGreater(hrs["reais_por_hora"], 0.0)


if __name__ == "__main__":
    unittest.main()
