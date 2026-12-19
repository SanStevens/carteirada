"""Pregão ao vivo: parser dos negócios públicos da B3, agregados e monitor (sem rede)."""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from db import set_db_path  # noqa: E402
import pregao_ao_vivo as P  # noqa: E402

CAB = ("DataReferencia;CodigoInstrumento;AcaoAtualizacao;PrecoNegocio;QuantidadeNegociada;HoraFechamento;"
       "CodigoIdentificadorNegocio;TipoSessaoPregao;DataNegocio;CodigoParticipanteComprador;CodigoParticipanteVendedor")


def linha(preco, qtd, hora, nid, comp="120", vend="238", acao="0"):
    return f"2026-12-17;PETR4;{acao};{preco};{qtd};{hora};{nid};1;2026-12-17;{comp};{vend}"


def texto(*linhas):
    return "\n".join([CAB, *linhas]) + "\n"


def zipar(txt, nome="17-12-2026_NEGOCIOSAVISTA_PETR4_1000.txt"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(nome, txt.encode("latin1"))
    return buf.getvalue()


class TestParser(unittest.TestCase):
    def test_hora_ms_e_volta(self):
        self.assertEqual(P.hora_para_ms("100818811"), ((10 * 60 + 8) * 60 + 18) * 1000 + 811)
        self.assertEqual(P.ms_para_hora(P.hora_para_ms("174542034"), com_ms=True), "17:45:42.034")
        self.assertEqual(P.hora_para_ms("90005990"), (9 * 3600 + 5) * 1000 + 990)  # sem zero à esquerda

    def test_virgula_decimal_ordem_e_cancelamento(self):
        neg = P.parse_negocios(texto(
            linha("39,520", 100, "100001000", 20),
            linha("39,510", 300, "100000500", 10),
            linha("39,600", 999, "100002000", 30),
            linha("39,600", 999, "100002000", 30, acao="2"),  # cancelamento do id 30
        ))
        self.assertEqual([n["id"] for n in neg], [10, 20])
        self.assertAlmostEqual(neg[0]["preco"], 39.51)
        self.assertEqual(neg[0]["comprador"], "120")

    def test_formato_inesperado_falha_claro(self):
        with self.assertRaises(ValueError):
            P.parse_negocios("Coluna;Errada\n1;2\n")

    def test_zip(self):
        neg, nome = P.ler_zip_negocios(zipar(texto(linha("10,00", 100, "100000000", 10))))
        self.assertEqual(len(neg), 1)
        self.assertTrue(nome.endswith(".txt"))


class TestAgregados(unittest.TestCase):
    def setUp(self):
        self.neg = P.parse_negocios(texto(
            linha("10,00", 100, "100000000", 10, "1", "2"),
            linha("10,10", 200, "100010000", 20, "1", "3"),   # sobe -> compra
            linha("10,10", 100, "100020000", 30, "4", "2"),   # igual -> repete compra
            linha("10,05", 400, "100100000", 40, "4", "1"),   # cai -> venda (minuto 10:01)
        ))
        P.classificar_agressao(self.neg)

    def test_agressao_regra_do_tick(self):
        self.assertEqual([n["lado"] for n in self.neg], [0, 1, 1, -1])

    def test_candles_1m(self):
        c = P.candles_por_minuto(self.neg)
        self.assertEqual(len(c), 2)
        self.assertEqual((c[0]["o"], c[0]["h"], c[0]["l"], c[0]["c"], c[0]["v"]), (10.0, 10.1, 10.0, 10.1, 400))
        self.assertEqual(c[0]["hora"], "10:00")
        self.assertEqual(c[1]["saldo"], -400)

    def test_resumo_vwap_variacao(self):
        r = P.resumo_dia(self.neg, 10.0)
        fin = 10 * 100 + 10.1 * 200 + 10.1 * 100 + 10.05 * 400
        self.assertAlmostEqual(r["vwap"], round(fin / 800, 4))
        self.assertEqual(r["variacao_pct"], 0.5)
        self.assertEqual((r["agressao_compra"], r["agressao_venda"]), (300, 400))

    def test_ranking_corretoras(self):
        rk = P.ranking_corretoras(self.neg)
        compradores = {a["codigo"]: a["saldo"] for a in rk["compradores"]}
        vendedores = {a["codigo"]: a["saldo"] for a in rk["vendedores"]}
        self.assertEqual(compradores, {"4": 500})  # corretora 1 comprou 300 e vendeu 400
        self.assertEqual(vendedores, {"2": -200, "3": -200, "1": -100})

    def test_perfil_volume(self):
        p = P.perfil_volume(self.neg)
        self.assertEqual([x["preco"] for x in p], [10.1, 10.05, 10.0])
        self.assertEqual(p[0]["compra"], 300)


class TestMonitor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        os.environ["CARTEIRADA_DB_PATH"] = self.tmp.name
        set_db_path(self.tmp.name)
        P.garantir_tabelas()
        self.orig = (P.consultar_versao, P.baixar_negocios, P.ultimo_pregao_antes)
        self.versao = "v1"
        self.linhas = [linha("10,00", 100, "100000000", 10)]
        P.consultar_versao = lambda t, d: self.versao
        P.baixar_negocios = lambda t, d: {"negocios": P.parse_negocios(texto(*self.linhas)), "arquivo": "x.txt", "versao": self.versao}
        P.ultimo_pregao_antes = lambda t, d: (date(2026, 12, 16), 9.5)

    def tearDown(self):
        P.consultar_versao, P.baixar_negocios, P.ultimo_pregao_antes = self.orig
        os.environ.pop("CARTEIRADA_DB_PATH", None)
        os.unlink(self.tmp.name)

    def test_publica_so_novos_e_ignora_arquivo_igual(self):
        m = P.MonitorPregao()
        fila = m.inscrever()
        dia = date(2026, 12, 17)
        self.assertEqual(m.atualizar_ativo("PETR4", dia)["novos"], 1)
        ev = fila.get_nowait()
        self.assertEqual(ev["tipo"], "negocios")
        self.assertEqual(ev["resumo"]["fechamento_anterior"], 9.5)
        # mesma versão: nem baixa de novo
        self.assertEqual(m.atualizar_ativo("PETR4", dia)["novos"], 0)
        self.assertTrue(fila.empty())
        # nova versão com 1 negócio a mais: publica só ele
        self.versao = "v2"
        self.linhas.append(linha("10,20", 50, "100005000", 20))
        self.assertEqual(m.atualizar_ativo("PETR4", dia)["novos"], 1)
        ev = fila.get_nowait()
        self.assertEqual([n["id"] for n in ev["novos"]], [20])
        self.assertEqual(ev["novos"][0]["lado"], 1)
        # persistido no banco para replay
        self.assertEqual(len(P.carregar_negocios("PETR4", dia)), 2)
        # um monitor novo (servidor reiniciado) recupera do banco sem duplicar
        m2 = P.MonitorPregao()
        self.assertEqual(len(m2.estado("PETR4", dia).negocios), 2)

    def test_falha_de_rede_vira_evento_de_erro(self):
        def quebra(t, d):
            raise OSError("sem rede")
        P.consultar_versao = quebra
        m = P.MonitorPregao()
        fila = m.inscrever()
        r = m.atualizar_ativo("PETR4", date(2026, 12, 17))
        self.assertIn("sem rede", r["erro"])
        self.assertEqual(fila.get_nowait()["tipo"], "erro")

    def test_sse_formato(self):
        b = P.serializar_evento_sse({"tipo": "pulso", "x": "ç"})
        self.assertTrue(b.startswith(b"event: pulso\ndata: "))
        self.assertTrue(b.endswith(b"\n\n"))
        self.assertEqual(json.loads(b.decode().split("data: ", 1)[1])["x"], "ç")


if __name__ == "__main__":
    unittest.main()


class TestArquivoParcial(unittest.TestCase):
    """O arquivo do dia corrente é um retrato (…_1745.zip); o final completo sai no dia seguinte."""

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        os.environ["CARTEIRADA_DB_PATH"] = self.tmp.name
        set_db_path(self.tmp.name)
        P.garantir_tabelas()
        P._revisados.clear()
        P._fechamentos_oficiais.clear()
        self.orig = (P.consultar_versao, P.baixar_negocios, P.agora_b3, P.fechamento_oficial)

    def tearDown(self):
        P.consultar_versao, P.baixar_negocios, P.agora_b3, P.fechamento_oficial = self.orig
        os.environ.pop("CARTEIRADA_DB_PATH", None)
        os.unlink(self.tmp.name)

    def test_retrato_pelo_nome(self):
        self.assertEqual(P.retrato_do_arquivo("Thu|attachment; filename=17-12-2026_NEGOCIOSAVISTA_PETR4_1745.zip"), "17:45")
        self.assertIsNone(P.retrato_do_arquivo("Wed|attachment; filename=16-12-2026_NEGOCIOSAVISTA_PETR4.zip"))
        self.assertIsNone(P.retrato_do_arquivo(None))

    def test_dia_passado_parcial_e_completado_e_corrige_fechamento_anterior(self):
        from datetime import datetime
        ontem = date(2026, 12, 17)
        parcial = P.parse_negocios(texto(linha("40,14", 100, "174542034", 1)))
        P.salvar_negocios("PETR4", ontem, parcial)
        P.registrar_arquivo("PETR4", ontem, "x|filename=17-12-2026_NEGOCIOSAVISTA_PETR4_1745.zip")
        P.agora_b3 = lambda: datetime(2026, 12, 18, 10, 0)
        P.consultar_versao = lambda t, d: "y|filename=17-12-2026_NEGOCIOSAVISTA_PETR4.zip"
        final = texto(linha("40,14", 100, "174542034", 1), linha("40,09", 9000, "180000000", 2))
        P.baixar_negocios = lambda t, d: {"negocios": P.parse_negocios(final), "arquivo": "f.txt",
                                          "versao": "y|filename=17-12-2026_NEGOCIOSAVISTA_PETR4.zip"}
        self.assertEqual(P.ultimo_pregao_antes("PETR4", date(2026, 12, 18)), (ontem, 40.09))
        self.assertTrue(P.arquivo_registrado("PETR4", ontem)["completo"])

    def test_final_ainda_nao_saiu_nao_baixa(self):
        from datetime import datetime
        ontem = date(2026, 12, 17)
        P.salvar_negocios("PETR4", ontem, P.parse_negocios(texto(linha("40,14", 100, "174542034", 1))))
        P.registrar_arquivo("PETR4", ontem, "x|_1745.zip")
        P.agora_b3 = lambda: datetime(2026, 12, 18, 9, 0)
        P.consultar_versao = lambda t, d: "x|filename=17-12-2026_NEGOCIOSAVISTA_PETR4_1745.zip"
        P.baixar_negocios = lambda t, d: self.fail("não deveria baixar")
        self.assertFalse(P.completar_dia_passado("PETR4", ontem))
        self.assertFalse(P.completar_dia_passado("PETR4", ontem))  # 2ª vez nem consulta (limite por hora)

    def test_fechamento_oficial_substitui_ultimo_depois_do_pregao(self):
        from datetime import datetime
        dia = date(2026, 12, 17)
        est = P.EstadoAtivo(ticker="PETR4", dia=dia, fechamento_anterior=38.91,
                            versao="x|filename=17-12-2026_NEGOCIOSAVISTA_PETR4_1745.zip")
        est.incorporar(P.parse_negocios(texto(linha("40,14", 100, "174542034", 1))))
        P.fechamento_oficial = lambda t, d: {"preco": 40.09, "hora": "18:08", "volume": 53023400, "fonte": "Yahoo Finance"}
        P.agora_b3 = lambda: datetime(2026, 12, 17, 17, 50)
        self.assertEqual(est.resumo()["ultimo"], 40.14)  # ainda em pregão: não mexe
        P.agora_b3 = lambda: datetime(2026, 12, 17, 20, 0)
        r = est.resumo()
        self.assertEqual((r["ultimo"], r["ultimo_arquivo"]), (40.09, 40.14))
        self.assertAlmostEqual(r["variacao_pct"], 3.03)
        est.versao = "x|filename=17-12-2026_NEGOCIOSAVISTA_PETR4.zip"  # arquivo completo: usa a B3
        self.assertNotIn("fechamento_oficial", est.resumo())


class TestFita(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        os.environ["CARTEIRADA_DB_PATH"] = self.tmp.name
        set_db_path(self.tmp.name)
        P.garantir_tabelas()
        self.orig = (P.agora_b3, P.MONITOR)
        P.MONITOR = P.MonitorPregao()

    def tearDown(self):
        P.agora_b3, P.MONITOR = self.orig
        os.environ.pop("CARTEIRADA_DB_PATH", None)
        os.unlink(self.tmp.name)

    def test_antes_da_abertura_usa_ultimo_pregao_guardado(self):
        from datetime import datetime
        P.salvar_negocios("PETR4", date(2026, 12, 16), P.parse_negocios(texto(linha("38,91", 100, "175500000", 1))))
        P.salvar_negocios("PETR4", date(2026, 12, 17), P.parse_negocios(texto(linha("40,09", 100, "180000000", 2))))
        P.agora_b3 = lambda: datetime(2026, 12, 18, 9, 0)
        r = P.resumo_para_fita("PETR4")
        self.assertEqual((r["ultimo"], r["variacao_pct"], r["data"], r["hoje"]), (40.09, 3.03, "2026-12-17", False))
        self.assertIsNone(P.resumo_para_fita("XPTO3"))


COTACAO = {"BizSts": {"cd": "OK"}, "Msg": {"dtTm": "2026-12-18 11:12:59"},
           "Trad": [{"scty": {"SctyQtn": {"opngPric": 39.99, "minPric": 39.91, "maxPric": 40.23, "avrgPric": 40.03,
                                          "curPrc": 40.07, "prcFlcn": -0.0498878}, "mkt": {"nm": "Vista"}, "symb": "PETR4"},
                     "ttlQty": 4721}]}
MINUTOS = {"BizSts": {"cd": "OK"}, "TradgFlr": {"date": "2026-12-18", "scty": {"lstQtn": [
    {"closPric": 40.09, "dtTm": "10:23:00"}, {"closPric": 40.15, "dtTm": "10:24:00"},
    {"closPric": 40.22, "dtTm": "10:25:00"}, {"closPric": 40.06, "dtTm": "10:57:00"}]}}}


class TestCotacaoContinua(unittest.TestCase):
    def test_interpreta_cotacao_com_15_min_de_atraso(self):
        c = P.interpretar_cotacao(COTACAO)
        self.assertEqual((c["ultimo"], c["negocios"], c["data"]), (40.07, 4721, "2026-12-18"))
        self.assertEqual(c["hora_dado"], "10:57:59")   # consultado 11:12:59 − 15 min
        self.assertIsNone(P.interpretar_cotacao({"Msg": {"dtTm": "2026-12-18 09:00:00"}, "Trad": []}))
        sem_preco = json.loads(json.dumps(COTACAO)); sem_preco["Trad"][0]["scty"]["SctyQtn"]["curPrc"] = None
        self.assertIsNone(P.interpretar_cotacao(sem_preco))  # antes da abertura

    def test_minutos_estendem_o_grafico_depois_do_arquivo(self):
        pts = P.interpretar_minutos(MINUTOS)
        self.assertEqual(len(pts), 4)
        negocios = [{"id": 1, "ms": P.hora_para_ms("102310000"), "preco": 40.0, "qtd": 100},
                    {"id": 2, "ms": P.hora_para_ms("102340000"), "preco": 40.03, "qtd": 100}]
        base = P.candles_por_minuto(negocios)
        ext = P.estender_com_minutos(base, pts, 1, negocios[-1]["ms"])
        self.assertEqual([c["hora"] for c in ext], ["10:23", "10:24", "10:25", "10:57"])  # 10:23 é do arquivo
        self.assertFalse(ext[0].get("so_fechamento"))
        self.assertTrue(all(c["so_fechamento"] for c in ext[1:]))
        self.assertEqual((ext[1]["o"], ext[1]["c"]), (40.03, 40.15))   # de fechamento a fechamento
        # em 5 min, o minuto 10:24 continua a vela 10:20 dos negócios em vez de criar outra
        ext5 = P.estender_com_minutos(P.candles_por_minuto(negocios, 5), pts, 5, negocios[-1]["ms"])
        self.assertEqual([c["hora"] for c in ext5], ["10:20", "10:25", "10:55"])
        self.assertEqual(ext5[0]["c"], 40.15)
        self.assertEqual(len(base), 1)  # a lista original não foi mexida

    def test_resumo_usa_a_cotacao_quando_ela_e_mais_nova_que_o_arquivo(self):
        est = P.EstadoAtivo(ticker="PETR4", dia=date(2026, 12, 18), fechamento_anterior=40.09)
        est.incorporar([{"id": 1, "ms": P.hora_para_ms("102340000"), "preco": 40.03, "qtd": 100}])
        est.cotacao = P.interpretar_cotacao(COTACAO)
        r = est.resumo()
        self.assertEqual((r["ultimo"], r["fonte_ultimo"], r["ultimo_arquivo"], r["negocios_dia"]), (40.07, "cotacao", 40.03, 4721))
        self.assertEqual((r["maxima"], r["minima"]), (40.23, 39.91))
        self.assertEqual(r["variacao_pct"], round((40.07 / 40.09 - 1) * 100, 2))
        # arquivo novo, mais recente que a cotação: o arquivo volta a mandar
        est.incorporar([{"id": 2, "ms": P.hora_para_ms("110000000"), "preco": 40.10, "qtd": 100}])
        r = est.resumo()
        self.assertEqual((r["ultimo"], r.get("fonte_ultimo")), (40.10, None))
        # cotação de outro dia nunca entra
        est2 = P.EstadoAtivo(ticker="PETR4", dia=date(2026, 12, 19))
        est2.cotacao = P.interpretar_cotacao(COTACAO)
        self.assertIsNone(est2.cotacao_mais_nova())


class TestRecuperacao(unittest.TestCase):
    def test_aviso_de_falha_sai_quando_a_b3_volta(self):
        m = P.MonitorPregao()
        fila = m.inscrever()
        est = P.EstadoAtivo(ticker="PETR4", dia=date(2026, 12, 17))
        est.erro = "Falha ao consultar a B3: nodename nor servname provided"
        m._voltou(est)
        self.assertEqual(est.erro, "")
        self.assertEqual(fila.get_nowait(), {"tipo": "ok", "ticker": "PETR4"})
        m._voltou(est)              # sem falha antes: não publica nada
        self.assertTrue(fila.empty())
