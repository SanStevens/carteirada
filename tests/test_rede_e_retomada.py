"""Fontes que demoram ou falham: endereço morto na frente da fila, Banco Central respondendo vazio e
sincronização que precisa tentar de novo sem esperar a próxima abertura."""
import io
import os
import socket
import sys
import tempfile
import time
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import bolsa_historica as bh  # noqa: E402
import bolsa_indicadores as bi  # noqa: E402
import rede  # noqa: E402

V6_A = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::1", 443, 0, 0))
V6_B = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::2", 443, 0, 0))
V4_A = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 443))
V4_B = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.2", 443))


class SoqueteFalso:
    """Soquete de mentira: os endereços em `mortos` nunca atendem."""
    mortos: set = set()
    tentativas: list = []

    def __init__(self, *a):
        self.prazo = None

    def settimeout(self, t):
        self.prazo = t

    def bind(self, a):
        pass

    def connect(self, destino):
        SoqueteFalso.tentativas.append((destino[0], self.prazo))
        if destino[0] in SoqueteFalso.mortos:
            raise TimeoutError("timed out")

    def close(self):
        pass


class TestRede(unittest.TestCase):
    def setUp(self):
        rede._ruins.clear()
        SoqueteFalso.tentativas = []
        SoqueteFalso.mortos = {"2001:db8::1", "2001:db8::2"}
        self.p1 = mock.patch.object(rede.socket, "socket", SoqueteFalso)
        self.p2 = mock.patch.object(rede.socket, "getaddrinfo", return_value=[V6_A, V6_B, V4_A, V4_B])
        self.p1.start()
        self.p2.start()
        self.addCleanup(self.p1.stop)
        self.addCleanup(self.p2.stop)
        self.addCleanup(rede._ruins.clear)

    def test_endereco_morto_gasta_poucos_segundos_e_nao_o_tempo_inteiro(self):
        s = rede.conectar(("site", 443), 30)
        self.assertEqual(s.prazo, 30)                                   # depois de conectado vale o tempo do pedido
        self.assertEqual([t[0] for t in SoqueteFalso.tentativas], ["2001:db8::1", "192.0.2.1"])   # alternou a família
        self.assertEqual(SoqueteFalso.tentativas[0][1], rede.LIMITE_CONEXAO_S)

    def test_no_pedido_seguinte_os_mortos_ja_estao_no_fim(self):
        rede.conectar(("site", 443), 30)
        SoqueteFalso.tentativas = []
        rede.conectar(("site", 443), 30)
        self.assertEqual([t[0] for t in SoqueteFalso.tentativas], ["192.0.2.1"])   # nem tenta mais o IPv6 morto

    def test_ultimo_endereco_recebe_o_tempo_inteiro(self):
        SoqueteFalso.mortos = {"2001:db8::1", "2001:db8::2", "192.0.2.1"}
        rede.conectar(("site", 443), 30)
        self.assertEqual(SoqueteFalso.tentativas[-1], ("192.0.2.2", 30))          # rede lenta de verdade ainda conecta

    def test_tudo_morto_devolve_o_erro(self):
        SoqueteFalso.mortos = {"2001:db8::1", "2001:db8::2", "192.0.2.1", "192.0.2.2"}
        with self.assertRaises(OSError):
            rede.conectar(("site", 443), 5)
        self.assertEqual(len(SoqueteFalso.tentativas), 4)

    def test_quem_voltou_a_atender_sai_do_castigo(self):
        rede.conectar(("site", 443), 30)
        SoqueteFalso.mortos = {"192.0.2.1", "192.0.2.2"}                           # agora quem caiu foi o IPv4
        rede.conectar(("site", 443), 30)
        self.assertNotIn(("2001:db8::1", 443), rede._ruins)

    def test_urlopen_do_app_usa_esta_conexao(self):
        import urllib.request
        self.assertTrue(rede.instalar())
        self.assertTrue(any(isinstance(h, rede._ManipuladorHTTPS) for h in urllib.request._opener.handlers))


class _Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class TestBancoCentral(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = bh.conectar(os.path.join(self.tmp.name, "b.db"))
        self.addCleanup(self.conn.close)
        p = mock.patch.object(bi, "PAUSAS_NOVA_TENTATIVA_S", (0, 0, 0, 0))
        p.start()
        self.addCleanup(p.stop)

    def test_resposta_vazia_tenta_de_novo(self):
        respostas = [b"", b"<html>erro</html>", b'[{"data":"01/11/2026","valor":"0.40"}]']
        with mock.patch.object(bi.urllib.request, "urlopen", side_effect=lambda *a, **k: _Resposta(respostas.pop(0))):
            self.assertEqual(bi._baixar(433, date(2026, 11, 1), date(2026, 12, 19)), [(20261101, 0.40)])
        self.assertEqual(respostas, [])

    def test_uma_serie_fora_do_ar_nao_perde_a_outra(self):
        def urlopen(req, timeout=30):
            if "sgs.12/" in req.full_url:
                return _Resposta(b"")                                   # CDI fora do ar
            return _Resposta(b'[{"data":"01/11/2026","valor":"0.40"}]')
        with mock.patch.object(bi.urllib.request, "urlopen", side_effect=urlopen):
            with self.assertRaises(RuntimeError) as erro:
                bi.atualizar(self.conn, hoje=date(2026, 12, 19))
        self.assertIn("cdi", str(erro.exception))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM indicador WHERE serie = 'ipca'").fetchone()[0], 1)


class TestRetomadaDaSincronizacao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db")})
        env.start()
        self.addCleanup(env.stop)
        with bh.conectar() as conn:
            for ano in range(bh.PRIMEIRO_ANO, date.today().year + 1):
                conn.execute("INSERT INTO sync_ano (ano, status) VALUES (?, 'ok')", (ano,))
            conn.execute("INSERT INTO sync_estado VALUES (1, 'em_dia', NULL, 0, 0, 0, '', 1, 0)")
            conn.commit()

    def test_tudo_em_dia_nao_tem_pendencia(self):
        self.assertEqual(bh.SincronizadorBolsa()._pendencia(), "")

    def test_etapa_com_erro_ano_com_erro_e_ativo_com_erro_viram_pendencia(self):
        with bh.conectar() as conn:
            conn.execute("INSERT INTO sync_etapa (id, status) VALUES ('indicadores', 'erro')")
            conn.execute("UPDATE sync_ano SET status = 'erro' WHERE ano = 1999")
            conn.execute("INSERT INTO cobertura_evento (ticker, fonte, status) VALUES ('PETR4', 'yahoo', 'erro')")
            conn.commit()
        p = bh.SincronizadorBolsa()._pendencia()
        self.assertIn("indicadores", p)
        self.assertIn("1 ano(s)", p)
        self.assertIn("1 ativo(s)", p)

    def test_processo_que_morreu_no_meio_e_pendencia(self):
        with bh.conectar() as conn:
            conn.execute("UPDATE sync_estado SET fase = 'eventos', pid = 999999999")
            conn.commit()
        self.assertEqual(bh.SincronizadorBolsa()._pendencia(), "parou no meio")

    def test_vigia_tenta_de_novo_em_minutos_e_nao_em_horas(self):
        with bh.conectar() as conn:
            conn.execute("INSERT INTO sync_etapa (id, status) VALUES ('indicadores', 'erro')")
            conn.commit()
        s = bh.SincronizadorBolsa()
        s.PASSO_VIGIA_S = 0.01
        s.ESPERAS_NOVA_TENTATIVA_S = (0.05, 0.05)
        disparos = []
        with mock.patch.object(s, "_disparar", side_effect=lambda: disparos.append(time.time()) or True):
            import threading
            t = threading.Thread(target=s._vigiar, daemon=True)
            t.start()
            time.sleep(0.6)
            s._parar.set()
            t.join(2)
        # duas tentativas rápidas (as duas esperas configuradas) e para: não fica disparando em laço
        self.assertEqual(len(disparos), 2)

    def test_sem_pendencia_o_vigia_espera_o_ciclo_normal(self):
        s = bh.SincronizadorBolsa()
        s.PASSO_VIGIA_S = 0.01
        s.ESPERAS_NOVA_TENTATIVA_S = (0.05,)
        with mock.patch.object(s, "_disparar", return_value=True) as disparar:
            import threading
            t = threading.Thread(target=s._vigiar, daemon=True)
            t.start()
            time.sleep(0.3)
            s._parar.set()
            t.join(2)
        disparar.assert_not_called()


class TestColetaDeEventosEmParalelo(unittest.TestCase):
    """Três pedidos por vez em cada fonte; se a fonte pedir calma, volta para um por vez sem perder ninguém."""

    def setUp(self):
        import threading
        import bolsa_eventos as be
        self.be, self.threading = be, threading
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db")})
        env.start()
        self.addCleanup(env.stop)
        self.fila = [(f"TST{n}", False) for n in range(1, 13)]
        self.vistos, self.trava = [], threading.Lock()
        for alvo, valor in ((be, {"fila_de_coleta": lambda conn, fonte, hoje=None: list(self.fila),
                                  "PAUSA_FUNDAMENTUS_S": 0.0, "PAUSA_YAHOO_S": 0.0}),):
            for nome, v in valor.items():
                m = mock.patch.object(alvo, nome, v)
                m.start()
                self.addCleanup(m.stop)

    def coletor(self, fonte, recusar_em=None):
        def coletar(conn, tk, fii=False):
            time.sleep(0.02)
            with self.trava:
                self.vistos.append((fonte, tk, self.threading.current_thread().name))
            if tk == recusar_em:
                self.be.marcar_cobertura(conn, tk, fonte, "erro", 0, "HTTPError: HTTP Error 429: Too Many Requests")
            else:
                self.be.marcar_cobertura(conn, tk, fonte, "ok", 1)
            return 1
        return coletar

    def rodar(self, recusar_em=None):
        with mock.patch.object(self.be, "coletar_fundamentus", self.coletor("fundamentus", recusar_em)), \
             mock.patch.object(self.be, "coletar_yahoo", self.coletor("yahoo")):
            bh.SincronizadorBolsa()._rodar_eventos()

    def test_todos_coletados_uma_vez_por_mais_de_um_operario(self):
        self.rodar()
        for fonte in ("fundamentus", "yahoo"):
            tks = [tk for f, tk, _ in self.vistos if f == fonte]
            self.assertEqual(sorted(tks), sorted(tk for tk, _ in self.fila))        # ninguém repetido, ninguém esquecido
            self.assertGreater(len({nome for f, _, nome in self.vistos if f == fonte}), 1)
        with bh.conectar() as conn:
            etapas = {r["id"]: (r["status"], r["feito"], r["total"]) for r in conn.execute("SELECT * FROM sync_etapa")}
        self.assertEqual(etapas["proventos"], ("ok", 12, 12))
        self.assertEqual(etapas["desdobramentos"], ("ok", 12, 12))

    def test_fonte_pediu_calma_so_um_operario_continua_e_a_fila_termina(self):
        self.rodar(recusar_em="TST3")
        fund = [(tk, nome) for f, tk, nome in self.vistos if f == "fundamentus"]
        self.assertEqual(sorted(tk for tk, _ in fund), sorted(tk for tk, _ in self.fila))
        depois = [nome for tk, nome in fund[fund.index(next(x for x in fund if x[0] == "TST3")) + 5:]]
        self.assertEqual(set(depois), {"eventos-fundamentus-0"})                    # os outros dois pararam
        with bh.conectar() as conn:
            detalhe = conn.execute("SELECT detalhe FROM sync_etapa WHERE id = 'proventos'").fetchone()[0]
        self.assertIn("1 ativo(s) com falha", detalhe)


if __name__ == "__main__":
    unittest.main()
