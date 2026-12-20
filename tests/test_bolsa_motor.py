import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import bolsa_ajuste as ba  # noqa: E402
import bolsa_eventos as be  # noqa: E402
import bolsa_historica as bh  # noqa: E402
import bolsa_indicadores as bi  # noqa: E402

PAGINA_ACAO = """<table><tr><th>Data</th><th>Valor</th><th>Tipo</th><th>Data de Pagamento</th><th>Por quantas ações</th></tr>
<tr><td>16/11/2026</td><td>1,0561</td><td>DIVIDENDO</td><td>27/01/2027</td><td>1</td></tr>
<tr><td>14/08/2026</td><td>0,3595</td><td>JRS CAP PR&Oacute;PRIO</td><td>26/11/2026</td><td>1</td></tr>
<tr><td>10/03/1999</td><td>2.500,00</td><td>DIVIDENDO</td><td>-</td><td>1000</td></tr>
</table><table><tr><td>2011</td><td>8,432</td></tr></table>"""

PAGINA_FII = """<table><tr><th>Última Data Com</th><th>Tipo</th><th>Data de Pagamento</th><th>Valor</th></tr>
<tr><td>30/11/2026</td><td>Rendimento</td><td>14/12/2026</td><td>0,10</td></tr>
<tr><td>31/10/2026</td><td>Amortização</td><td>14/11/2026</td><td>0,05</td></tr></table>"""


def ultimos_dias_uteis(n: int) -> list[int]:
    out, d = [], date.today()
    while len(out) < n:
        if d.weekday() < 5:
            out.append(int(d.strftime("%Y%m%d")))
        d -= timedelta(days=1)
    return out[::-1]


def dias_uteis(ini: date, n: int) -> list[int]:
    out, d = [], ini
    while len(out) < n:
        if d.weekday() < 5:
            out.append(int(d.strftime("%Y%m%d")))
        d += timedelta(days=1)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db"),
            "CARTEIRADA_DB_PATH": os.path.join(self.tmp.name, "principal.db"),
        })
        self.env.start()
        self.conn = bh.conectar()

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        self.tmp.cleanup()

    def papel(self, ticker, isin, datas, precos, volume=1e6, bdi="02"):
        rows = [(ticker, d, p, p, p, p, p, 10, volume / p, volume) for d, p in zip(datas, precos)]
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO pregao VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            self.conn.executemany("INSERT OR IGNORE INTO calendario VALUES (?)", [(d,) for d in datas])
            self.conn.execute("INSERT OR REPLACE INTO ticker_isin VALUES (?,?,?,?)", (ticker, isin, datas[0], datas[-1]))
            self.conn.execute("INSERT OR REPLACE INTO ativo_b3 VALUES (?,?,?,?,?,?,?)", (ticker, ticker, "PN", bdi, isin, datas[0], datas[-1]))

    def evento(self, ticker, fonte, **e):
        be.gravar_eventos(self.conn, ticker, [e], fonte)
        be.marcar_cobertura(self.conn, ticker, fonte, "ok", 1)


class TestParsers(unittest.TestCase):
    def test_fundamentus_acao(self):
        evs = be.interpretar_fundamentus(PAGINA_ACAO)
        self.assertEqual(len(evs), 3)  # a tabela-resumo por ano fica de fora
        self.assertEqual((evs[0]["tipo"], evs[0]["data_com"], evs[0]["data_pagamento"], evs[0]["valor"]), ("dividendo", 20261116, 20270127, 1.0561))
        self.assertEqual(evs[1]["tipo"], "jcp")
        self.assertAlmostEqual(evs[2]["valor"], 2.5)  # cotado por lote de mil
        self.assertIsNone(evs[2]["data_pagamento"])

    def test_fundamentus_fii(self):
        evs = be.interpretar_fundamentus(PAGINA_FII, fii=True)
        self.assertEqual([(e["tipo"], e["valor"]) for e in evs], [("rendimento", 0.10), ("amortizacao", 0.05)])

    def test_yahoo_desdobramentos_na_data_ex_certa(self):
        dados = {"chart": {"result": [{"events": {"splits": {
            "a": {"date": 1354708800, "numerator": 3, "denominator": 1, "splitRatio": "3:1"},   # 05/12/2012 12h UTC
            "b": {"date": 1180962000, "numerator": 1, "denominator": 100, "splitRatio": "1:100"},
            "c": {"date": 1241528400, "numerator": 11, "denominator": 10, "splitRatio": "11:10"},
        }}}]}}
        evs = be.interpretar_yahoo_desdobramentos(dados)
        self.assertEqual([(e["data_ex"], e["tipo"]) for e in evs],
                         [(20070604, "grupamento"), (20090505, "bonificacao"), (20121205, "desdobramento")])
        self.assertAlmostEqual(evs[0]["fator"], 0.01)

    def test_tipos(self):
        self.assertEqual(be.tipo_normalizado("JRS CAP PRÓPRIO"), "jcp")
        self.assertEqual(be.tipo_normalizado("Dividendo Mensal"), "dividendo")
        self.assertEqual(be.tipo_normalizado("RESTITUIÇÃO DE CAPITAL"), "amortizacao")


class TestAjuste(unittest.TestCase):
    def test_conta_do_ajuste(self):
        datas = [1, 2, 3, 4]
        fech = [100.0, 100.0, 50.0, 50.0]          # desdobramento 2:1 no dia 3
        c, a, ign = ba._ajustar(datas, fech, [(3, 2.0)], [(4, 5.0)])  # provento de 5 no dia 4 (preço anterior 50)
        self.assertEqual(c, [50.0, 50.0, 50.0, 50.0])
        self.assertAlmostEqual(a[0], 50 * 0.9)
        self.assertAlmostEqual(a[3], 50.0)
        self.assertEqual(ign, [])

    def test_provento_absurdo_e_ignorado(self):
        _, a, ign = ba._ajustar([1, 2], [10.0, 10.0], [], [(2, 9.5)])
        self.assertEqual(ign, [2])
        self.assertEqual(a, [10.0, 10.0])


class TestMotor(Base):
    def test_linha_em_cadeia_e_ticker_reaproveitado(self):
        antigos = dias_uteis(date(1995, 1, 2), 300)
        meio = dias_uteis(date(1996, 3, 1), 200)
        novos = dias_uteis(date(1998, 3, 16), 100)
        self.papel("PET4", "PETRACPN", antigos, [1.0] * 300)
        self.papel("PET4", "BRPETRACNPR6", [x for x in meio if x > antigos[-1]], [1.0] * len([x for x in meio if x > antigos[-1]]))
        self.papel("PETR4", "BRPETRACNPR6", novos, [2.0] * 100)
        # outra empresa reaproveitou o ticker PET4 muitos anos depois, com outro código
        self.papel("PET4", "BROUTRAACNOR1", dias_uteis(date(2015, 1, 5), 20), [9.0] * 20)
        linha = ba.linha_do_ativo(self.conn, "PETR4")
        self.assertEqual([(x["ticker"], x["isin"]) for x in linha],
                         [("PET4", "PETRACPN"), ("PET4", "BRPETRACNPR6"), ("PETR4", "BRPETRACNPR6")])
        s = ba.serie("PETR4", conn=self.conn)
        self.assertEqual(s["datas"][0], antigos[0])
        self.assertNotIn(9.0, s["nominal"])

    def test_data_ex_vem_do_calendario(self):
        self.papel("TAEE11", "BRTAEECDAM10", [20261113, 20261117, 20261118], [38.0, 37.0, 37.5])
        self.evento("TAEE11", "fundamentus", tipo="dividendo", data_com=20261113, valor=1.0)
        ex = self.conn.execute("SELECT data_ex FROM evento").fetchone()[0]
        self.assertEqual(ex, 20261117)  # 14/11 e 16/11 não tiveram pregão

    def test_renda_sequencia_base_de_hoje_e_a_receber(self):
        anos = list(range(date.today().year - 6, date.today().year + 1))
        datas = []
        for a in anos:
            datas += dias_uteis(date(a, 1, 2), 240)
        hoje = int(date.today().strftime("%Y%m%d"))
        datas = [d for d in datas if d <= hoje]
        precos = [20.0 if d < int(f"{anos[3]}0601") else 10.0 for d in datas]  # desdobramento 2:1
        self.papel("ITSA4", "BRITSAACNPR7", datas, precos)
        evs = [{"tipo": "dividendo", "data_com": int(f"{a}0415"), "valor": 2.0 if a <= anos[3] else 1.0} for a in anos[:-1]]  # abril, antes do desdobramento de junho
        evs.append({"tipo": "jcp", "data_com": int((date.today() + timedelta(days=40)).strftime("%Y%m%d")), "valor": 0.5})
        be.gravar_eventos(self.conn, "ITSA4", evs, "fundamentus")
        be.marcar_cobertura(self.conn, "ITSA4", "fundamentus", "ok", len(evs))
        split_dia = next(d for d in datas if d >= int(f"{anos[3]}0601"))
        self.evento("ITSA4", "yahoo", tipo="desdobramento", data_ex=split_dia, fator=2.0)
        r = ba.renda_por_ano("ITSA4", conn=self.conn)
        self.assertEqual(r["sequencia"], 6)
        self.assertEqual(r["desde"], anos[0])
        # 2,00 antes do desdobramento = 1,00 na base de hoje: renda estável, sem corte
        self.assertTrue(all(abs(x["valor"] - 1.0) < 1e-9 for x in r["anos"] if not x["parcial"]))
        self.assertEqual(r["cortes_10a"], 0)
        self.assertEqual(r["anos"][0]["dy"], 10.0)
        self.assertEqual(len(r["a_receber"]), 1)
        self.assertEqual(r["provisionados"], [])
        # declarado com data ex passada e pagamento daqui a 2 anos (parcelado): conta no ano e fica provisionado
        futuro = int((date.today() + timedelta(days=700)).strftime("%Y%m%d"))
        be.gravar_eventos(self.conn, "ITSA4", evs + [{"tipo": "dividendo", "data_com": int(f"{anos[-2]}1219"), "data_pagamento": futuro, "valor": 0.3}], "fundamentus")
        r = ba.renda_por_ano("ITSA4", conn=self.conn)
        self.assertEqual([(p["pagamento"], p["valor"]) for p in r["provisionados"]], [(futuro, 0.3)])

    def test_bola_de_neve_reinvestindo(self):
        datas = dias_uteis(date(2020, 1, 2), 30)
        self.papel("BBAS3", "BRBBASACNOR3", datas, [10.0] * 30)
        self.evento("BBAS3", "fundamentus", tipo="dividendo", data_ex=datas[10], data_pagamento=datas[12], valor=1.0)
        self.evento("BBAS3", "yahoo", tipo="desdobramento", data_ex=datas[20], fator=2.0)
        b = ba.bola_de_neve("BBAS3", datas[0], valor_inicial=1000, conn=self.conn)
        self.assertEqual(b["quantidade_inicial"], 100)
        self.assertAlmostEqual(b["recebido_total"], 100.0)
        self.assertAlmostEqual(b["quantidade_final"], 220.0)  # 100 + 10 reinvestidas, depois 2:1
        s = ba.bola_de_neve("BBAS3", datas[0], valor_inicial=1000, reinvestir=False, conn=self.conn)
        self.assertAlmostEqual(s["quantidade_final"], 200.0)
        self.assertAlmostEqual(s["patrimonio"], 200 * 10 + 100)

    def test_bola_de_neve_camadas_marcos_e_jcp_liquido(self):
        datas = dias_uteis(date(2020, 1, 2), 30)
        self.papel("BBAS3", "BRBBASACNOR3", datas, [10.0] * 30)
        self.evento("BBAS3", "fundamentus", tipo="dividendo", data_ex=datas[10], data_pagamento=datas[12], valor=1.0)
        self.evento("BBAS3", "yahoo", tipo="desdobramento", data_ex=datas[20], fator=2.0)
        b = ba.bola_de_neve("BBAS3", datas[0], valor_inicial=1000, conn=self.conn)
        # as 10 ações compradas com o provento viram 20 no desdobramento; as 100 do bolso viram 200
        self.assertAlmostEqual(b["acoes_seu_dinheiro"], 200.0)
        self.assertAlmostEqual(b["acoes_dos_proventos"], 20.0)
        self.assertEqual(b["comparacao"]["gastando_os_proventos"]["quantidade_final"], 200.0)
        self.assertEqual(b["comparacao"]["reinvestindo"]["quantidade_final"], 220.0)
        # o ano do desdobramento e o anterior aparecem na mesma base (a de hoje)
        self.assertAlmostEqual(b["anos"][0]["acoes_seu_dinheiro"] + b["anos"][0]["acoes_dos_proventos"], 220.0)

        # JCP entra líquido (15% retido) e só ações inteiras: 85 reais compram 8 ações, sobram 5 de troco
        datas2 = dias_uteis(date(2021, 1, 4), 30)
        self.papel("ITSA4", "BRITSAACNPR7", datas2, [10.0] * 30)
        self.evento("ITSA4", "fundamentus", tipo="jcp", data_ex=datas2[5], data_pagamento=datas2[6], valor=1.0)
        j = ba.bola_de_neve("ITSA4", datas2[0], valor_inicial=1000, conn=self.conn)
        self.assertAlmostEqual(j["recebido_total"], 85.0)
        self.assertEqual(j["quantidade_final"], 108.0)
        self.assertAlmostEqual(j["caixa"], 5.0)

        # provento maior que o investido: marco "devolveu" no dia do pagamento
        datas3 = dias_uteis(date(2022, 1, 3), 30)
        self.papel("TAEE11", "BRTAEECDAM10", datas3, [10.0] * 30)
        self.evento("TAEE11", "fundamentus", tipo="dividendo", data_ex=datas3[3], data_pagamento=datas3[4], valor=11.0)
        t = ba.bola_de_neve("TAEE11", datas3[0], valor_inicial=1000, reinvestir=False, conn=self.conn)
        self.assertEqual([m["tipo"] for m in t["marcos"]], ["devolveu"])
        self.assertEqual(t["marcos"][0]["data"], datas3[4])

    def test_bola_de_neve_soma_os_50_mil_do_mes_de_pagamento(self):
        # dois dividendos de R$ 30 mil com datas ex diferentes pagos no mesmo mês de 2026: o mês passa de R$ 50 mil e a
        # empresa retém 10% sobre os R$ 60 mil (R$ 6 mil), e não zero porque cada data ex sozinha fica abaixo
        datas = dias_uteis(date(2026, 1, 5), 30)
        self.papel("BBAS3", "BRBBASACNOR3", datas, [10.0] * 30)
        be.gravar_eventos(self.conn, "BBAS3", [
            {"tipo": "dividendo", "data_com": datas[2], "data_ex": datas[3], "data_pagamento": datas[15], "valor": 0.3},
            {"tipo": "dividendo", "data_com": datas[4], "data_ex": datas[5], "data_pagamento": datas[16], "valor": 0.3}], "fundamentus")
        be.marcar_cobertura(self.conn, "BBAS3", "fundamentus", "ok", 2)
        r = ba.bola_de_neve("BBAS3", datas[0], valor_inicial=1_000_000, reinvestir=False, conn=self.conn)
        self.assertAlmostEqual(r["recebido_total"], 54_000.0, places=2)

    def test_renda_da_carteira(self):
        import sqlite3
        from renda_carteira import renda_da_carteira
        hoje = date.today()
        datas = ultimos_dias_uteis(400)
        self.papel("BBSE3", "BRBBSEACNOR5", datas, [20.0] * 400)
        meio = datas[200]
        futuro = int((hoje + timedelta(days=20)).strftime("%Y%m%d"))
        evs = [
            {"tipo": "dividendo", "data_com": meio, "data_ex": meio, "data_pagamento": datas[210], "valor": 1.0},
            {"tipo": "jcp", "data_com": datas[-5], "data_ex": datas[-4], "data_pagamento": futuro, "valor": 0.5},
        ]
        be.gravar_eventos(self.conn, "BBSE3", evs, "fundamentus")
        be.marcar_cobertura(self.conn, "BBSE3", "fundamentus", "ok", 2)
        p = sqlite3.connect(os.environ["CARTEIRADA_DB_PATH"])
        p.execute("CREATE TABLE ativos (ticker TEXT, nome TEXT, classe TEXT, quantidade REAL, preco_medio REAL)")
        p.executemany("INSERT INTO ativos VALUES (?,?,?,?,?)", [
            ("BBSE3", "BB Seguridade", "acao", 100, 16.0), ("SEMX3", "Sem dados", "acao", 10, 5.0), ("LFT", "Tesouro", "renda_fixa", 1, 100)])
        p.commit(); p.close()
        r = renda_da_carteira(hoje)
        # 12 meses: 100 de dividendo + 41,25 de JCP líquido (data ex já passou; pago de 2026 em diante retém 17,5%)
        self.assertAlmostEqual(r["renda_12m"], 141.25)
        self.assertAlmostEqual(r["yield_on_cost"], round(141.25 / 1600 * 100, 2))
        self.assertEqual(r["sem_dados"], ["SEMX3"])
        self.assertEqual(len(r["proximos"]), 1)
        self.assertAlmostEqual(r["proximos"][0]["valor"], 41.25)
        self.assertAlmostEqual(r["a_receber_total"], 41.25)
        self.assertEqual(len(r["meses"]), 12)
        self.assertAlmostEqual(sum(m["valor"] for m in r["meses"]), 100.0)

    def test_retencao_do_jcp_segue_a_data_do_pagamento(self):
        self.assertEqual(ba.ir_jcp(20251230), 0.15)
        self.assertEqual(ba.ir_jcp("2025-12-30"), 0.15)
        self.assertEqual(ba.ir_jcp(20260102), 0.175)
        self.assertEqual(ba.ir_jcp("2026-01-02"), 0.175)
        self.assertEqual(ba.ir_jcp(None), 0.15)

    def test_sucessao_liga_ticker_antigo_e_vira_desdobramento(self):
        import bolsa_sucessoes as bs
        antes = dias_uteis(date(2012, 1, 2), 40)
        depois = dias_uteis(date(2012, 3, 1), 40)
        self.papel("AMBV4", "BRAMBVACNPR1", antes, [85.0] * 40)
        self.papel("ABEV3", "BRABEVACNOR1", depois, [17.0] * 40)
        # o Fundamentus guarda no ticker novo um provento de antes da troca (base da ação antiga)
        be.gravar_eventos(self.conn, "ABEV3", [{"tipo": "dividendo", "data_com": antes[9], "data_ex": antes[10], "valor": 5.0}], "fundamentus")
        be.marcar_cobertura(self.conn, "ABEV3", "fundamentus", "ok", 1)
        # o Yahoo registrou a mesma troca como 5:1 um dia depois: não pode contar duas vezes
        self.evento("ABEV3", "yahoo", tipo="desdobramento", data_ex=depois[1], fator=5.0)
        r = bs.verificar_sucessoes(self.conn, [("AMBV4", "ABEV3", 5.0, "teste"), ("XPTO3", "ABEV3", 1.0, "segundo antecessor")])
        self.assertEqual([x["status"] for x in r], ["ok"])  # um antecessor por ticker novo
        linha = ba.linha_do_ativo(self.conn, "ABEV3")
        self.assertEqual([sg["ticker"] for sg in linha], ["AMBV4", "ABEV3"])
        s = ba.serie("ABEV3", conn=self.conn)
        self.assertEqual(len(s["datas"]), 80)
        desd = [e for e in s["eventos"] if e["tipo"] == "desdobramento"]
        self.assertEqual([(e["data_ex"], e["fator"], e["fonte"]) for e in desd], [(depois[0], 5.0, "sucessao")])
        self.assertAlmostEqual(s["ajustado_desdobramento"][0], 17.0)  # 85 / 5
        b = ba.bola_de_neve("ABEV3", antes[0], valor_inicial=8500, reinvestir=False, conn=self.conn)
        self.assertEqual(b["quantidade_final"], 500.0)        # 100 AMBV4 viraram 500 ABEV3
        self.assertAlmostEqual(b["recebido_total"], 500.0)    # 100 ações × R$ 5 antes da troca
        r = ba.renda_por_ano("ABEV3", conn=self.conn)
        self.assertAlmostEqual(r["anos"][0]["valor"], 1.0)    # R$ 5 por AMBV4 = R$ 1 por ABEV3 de hoje

    def test_sucessao_recusada_quando_o_preco_nao_bate(self):
        import bolsa_sucessoes as bs
        self.papel("VELH3", "X1", dias_uteis(date(2015, 1, 5), 20), [10.0] * 20)
        self.papel("NOVA3", "X2", dias_uteis(date(2015, 2, 2), 20), [30.0] * 20)
        r = bs.verificar_sucessoes(self.conn, [("VELH3", "NOVA3", 1.0, "")])
        self.assertEqual(r[0]["status"], "recusada")
        self.assertIn("proporção", r[0]["detalhe"])
        self.assertEqual([sg["ticker"] for sg in ba.linha_do_ativo(self.conn, "NOVA3")], ["NOVA3"])
        # e encostar não basta: períodos com buraco grande também são recusados
        self.papel("LONG3", "X3", dias_uteis(date(2014, 1, 6), 20), [30.0] * 20)
        self.assertEqual(bs.verificar_sucessoes(self.conn, [("LONG3", "NOVA3", 1.0, "")])[0]["status"], "recusada")

    def test_yahoo_dividendos_voltam_ao_valor_da_epoca_e_so_cobrem_buracos(self):
        dados = {"chart": {"result": [{"events": {
            "splits": {"1": {"date": 1262340000 + 86400 * 400, "numerator": 2, "denominator": 1, "splitRatio": "2:1"}},
            "dividends": {"a": {"date": 1262340000, "amount": 0.5}, "b": {"date": 1262340000 + 86400 * 500, "amount": 0.3}},
        }}]}}
        evs = be.interpretar_yahoo_dividendos(dados)
        self.assertEqual([e["valor"] for e in evs], [1.0, 0.3])  # o de antes do 2:1 volta a valer 1,00
        self.assertEqual(be.interpretar_yahoo_dividendos(dados, fii=True)[0]["tipo"], "rendimento")
        datas = dias_uteis(date(2010, 1, 4), 600)
        self.papel("KNCA11", "BRKNCACTF001", datas, [100.0] * 600, bdi="12")
        be.gravar_eventos(self.conn, "KNCA11", [{"tipo": "rendimento", "data_ex": datas[100], "valor": 1.0},
                                                {"tipo": "rendimento", "data_ex": datas[400], "valor": 1.1}], "yahoo_div")
        be.marcar_cobertura(self.conn, "KNCA11", "yahoo_div", "ok", 2)
        s = ba.serie("KNCA11", conn=self.conn)
        self.assertEqual(len([e for e in s["eventos"] if e["tipo"] == "rendimento"]), 2)  # sem Fundamentus: o Yahoo cobre tudo
        self.assertTrue(ba.tem_proventos(s["cobertura"]))
        # com Fundamentus a partir do pregão 300, o Yahoo só fica com o que vem antes
        be.gravar_eventos(self.conn, "KNCA11", [{"tipo": "rendimento", "data_com": datas[299], "data_ex": datas[300], "valor": 1.05},
                                                {"tipo": "rendimento", "data_com": datas[399], "data_ex": datas[400], "valor": 1.1}], "fundamentus")
        be.marcar_cobertura(self.conn, "KNCA11", "fundamentus", "ok", 2)
        s = ba.serie("KNCA11", conn=self.conn)
        rend = [(e["data_ex"], e["fonte"]) for e in s["eventos"] if e["tipo"] == "rendimento"]
        self.assertEqual(rend, [(datas[100], "yahoo_div"), (datas[300], "fundamentus"), (datas[400], "fundamentus")])
        # Fundamentus parado (Fiagro): o Yahoo cobre o que veio depois do último registro dele
        be.gravar_eventos(self.conn, "KNCA11", [{"tipo": "rendimento", "data_ex": datas[100], "valor": 1.0},
                                                {"tipo": "rendimento", "data_ex": datas[401], "valor": 1.1},
                                                {"tipo": "rendimento", "data_ex": datas[500], "valor": 1.2}], "yahoo_div")
        s = ba.serie("KNCA11", conn=self.conn)
        rend = [(e["data_ex"], e["fonte"]) for e in s["eventos"] if e["tipo"] == "rendimento"]
        self.assertEqual(rend, [(datas[100], "yahoo_div"), (datas[300], "fundamentus"), (datas[400], "fundamentus"), (datas[500], "yahoo_div")])

    def test_marcas_da_b3_estendem_os_anos_seguidos(self):
        hoje = date.today()
        datas = dias_uteis(date(hoje.year - 6, 1, 2), 260 * 6)
        self.papel("CMIG4", "BRCMIGACNPR3", datas, [10.0] * len(datas))
        a0 = hoje.year - 6
        evs = [{"tipo": "dividendo", "data_com": int(f"{a}0610"), "valor": 1.0} for a in range(a0 + 3, hoje.year)]
        be.gravar_eventos(self.conn, "CMIG4", evs, "fundamentus")
        be.marcar_cobertura(self.conn, "CMIG4", "fundamentus", "ok", len(evs))
        sem = ba.renda_por_ano("CMIG4", conn=self.conn)
        self.assertEqual(sem["sequencia"], 3)
        # a B3 marcou ex-dividendo nos três anos antes do Fundamentus: dois proventos em a0, um em a0+1 e a0+2
        marcas = [(f"{a0}0401", 4), (f"{a0}0901", 3), (f"{a0 + 1}0401", 5), (f"{a0 + 2}0402", 2)]
        with self.conn:
            for ini, n in marcas:
                d0 = datetime.strptime(ini, "%Y%m%d").date()
                for k in range(n):
                    self.conn.execute("INSERT OR REPLACE INTO marca_ex VALUES (?,?,?)",
                                      ("CMIG4", int((d0 + timedelta(days=k)).strftime("%Y%m%d")), "ED"))
            self.conn.execute("INSERT INTO marca_ano VALUES (?,?,?)", (a0, 9, ""))
        com = ba.renda_por_ano("CMIG4", conn=self.conn)
        self.assertEqual(com["sequencia"], 6)
        self.assertEqual(com["desde"], a0)
        self.assertEqual(com["valores_desde"], a0 + 3)
        self.assertEqual([(x["ano"], x["pagamentos"]) for x in com["anos"] if x.get("marcado")], [(a0, 2), (a0 + 1, 1), (a0 + 2, 1)])
        self.assertIsNone(com["anos"][0]["dy"])
        self.assertEqual(com["cortes_10a"], 0)
        self.assertEqual(com["anos_crescendo_10a"], 0)

    def test_emenda_ruim_e_salto_absurdo_cortam_o_historico(self):
        # código antigo ligado pela cadeia, mas com preço 300x diferente na emenda: fica de fora
        velho = dias_uteis(date(1995, 1, 2), 30)
        novo = dias_uteis(date(1995, 2, 20), 30)
        with self.conn:
            self.conn.executemany("INSERT INTO pregao VALUES (?,?,?,?,?,?,?,?,?,?)",
                                  [("BRD3", d, 3000.0, 3000.0, 3000.0, 3000.0, 3000.0, 1, 10, 3e4) for d in velho])
            self.conn.executemany("INSERT OR IGNORE INTO calendario VALUES (?)", [(d,) for d in velho])
            self.conn.execute("INSERT INTO ticker_isin VALUES ('BRD3', 'BRDTACNOR', ?, ?)", (velho[0], velho[-1]))
        self.papel("BRDT3", "BRBRDTACNOR1", novo, [10.0] * 30)
        self.conn.execute("INSERT INTO ticker_isin VALUES ('BRDT3', 'BRDTACNOR', ?, ?)", (novo[0], novo[0]))
        self.conn.commit()
        self.assertEqual([sg["ticker"] for sg in ba.linha_do_ativo(self.conn, "BRDT3")], ["BRDT3", "BRDT3"])
        # salto de 70x dentro do mesmo ticker, sem evento: a série útil começa depois dele
        datas = dias_uteis(date(1993, 6, 1), 40)
        self.papel("PETR4", "BRPETRACNPR6", datas, [7.0] * 20 + [0.1] * 20)
        s = ba.serie("PETR4", conn=self.conn)
        self.assertEqual(s["datas"][0], datas[20])
        self.assertEqual(s["inicio_confiavel"], datas[20])
        self.assertEqual(len(ba.serie("PETR4", conn=self.conn, inteira=True)["datas"]), 40)

    def test_desdobramento_herdado_que_o_preco_nao_confirma_fica_de_fora(self):
        import bolsa_sucessoes as bs
        antes = dias_uteis(date(2000, 9, 1), 60)
        depois = dias_uteis(date(2000, 12, 1), 30)
        self.papel("AMBV4", "BRAMBVACNPR1", antes, [100.0] * 60)
        self.papel("ABEV3", "BRABEVACNOR1", depois, [100.0] * 30)
        self.evento("ABEV3", "yahoo", tipo="grupamento", data_ex=antes[30], fator=0.2)  # o preço não mexeu
        bs.verificar_sucessoes(self.conn, [("AMBV4", "ABEV3", 1.0, "")])
        s = ba.serie("ABEV3", conn=self.conn)
        self.assertEqual([e for e in s["eventos"] if e["tipo"] == "grupamento"], [])
        self.assertAlmostEqual(s["ajustado_desdobramento"][0], 100.0)
        self.assertIn("ignorado", s["descartados"][0]["motivo"])
        achados = ba.verificar(self.conn, "ABEV3")
        self.assertTrue(any("ignorado" in a["motivo"] for a in achados))

    def test_ranking_separa_pouco_negociados_e_marca_dy_fora_do_comum(self):
        datas = ultimos_dias_uteis(500)
        self.papel("TAEE11", "X", datas, [30.0] * 500)
        self.papel("HDEL11", "Y", datas[-5:], [3.3] * 5, volume=10.0, bdi="12")  # 5 dos últimos 60 pregões
        for tk, v in (("TAEE11", 3.0), ("HDEL11", 15.0)):
            be.gravar_eventos(self.conn, tk, [{"tipo": "dividendo", "data_ex": datas[k], "valor": v} for k in (10, 260, 450)], "fundamentus")
            be.marcar_cobertura(self.conn, tk, "fundamentus", "ok", 3)
        ba.atualizar_ranking(self.conn)
        r = ba.ranking_renda(min_anos=0)
        self.assertEqual([x["ticker"] for x in r["itens"]], ["TAEE11"])
        self.assertEqual(r["pouco_negociados"], 1)
        todos = {x["ticker"]: x for x in ba.ranking_renda(min_anos=0, incluir_iliquidos=True)["itens"]}
        self.assertFalse(todos["HDEL11"]["liquido"])
        self.assertTrue(todos["HDEL11"]["suspeito"])      # R$ 15 por ano numa cota de R$ 3,30
        self.assertTrue(todos["TAEE11"]["liquido"])
        self.assertFalse(todos["TAEE11"]["suspeito"])

    def test_amortizacao_e_dinheiro_mas_nao_e_renda(self):
        hoje = date.today()
        datas = ultimos_dias_uteis(600)
        self.papel("FMOF11", "BRFMOFCTF000", datas, [100.0] * 600, bdi="12")
        be.gravar_eventos(self.conn, "FMOF11", [
            {"tipo": "rendimento", "data_ex": datas[-100], "data_pagamento": datas[-95], "valor": 1.0},
            {"tipo": "amortizacao", "data_ex": datas[-50], "data_pagamento": datas[-45], "valor": 50.0}], "fundamentus")
        be.marcar_cobertura(self.conn, "FMOF11", "fundamentus", "ok", 2)
        r = ba.renda_por_ano("FMOF11", conn=self.conn)
        self.assertAlmostEqual(r["dpa_12m"], 1.0)
        self.assertAlmostEqual(r["dy_12m"], 1.0)
        self.assertAlmostEqual(sum(a.get("amortizacao", 0) for a in r["anos"]), 50.0)
        b = ba.bola_de_neve("FMOF11", datas[0], valor_inicial=10000, reinvestir=False, conn=self.conn)
        self.assertAlmostEqual(b["recebido_total"], 5100.0)   # o dinheiro da amortização caiu na conta
        self.assertAlmostEqual(b["renda_12m"], 100.0)         # mas renda é só o rendimento

    def test_quantidade_pelo_livro_na_data_com(self):
        from renda_carteira import quantidade_na_data
        movs = [(20240105, "compra", 100), (20240610, "compra", 50), (20250110, "venda", 30)]
        splits = [(20240801, 2.0)]
        self.assertEqual(quantidade_na_data(movs, 20240104, splits), 0)
        self.assertEqual(quantidade_na_data(movs, 20240609, splits), 100)
        self.assertEqual(quantidade_na_data(movs, 20240731, splits), 150)
        self.assertEqual(quantidade_na_data(movs, 20240801, splits), 300)   # 2:1 no dia ex
        self.assertEqual(quantidade_na_data(movs, 20250110, splits), 270)
        # livro que já registra o desdobramento manda (não aplica o da memória de novo)
        movs2 = movs[:2] + [(20240801, "desdobramento", 2.0)]
        self.assertEqual(quantidade_na_data(movs2, 20240901, splits), 300)

    def test_renda_da_carteira_com_livro(self):
        import sqlite3
        from renda_carteira import renda_da_carteira
        hoje = date.today()
        datas = ultimos_dias_uteis(300)
        self.papel("BBSE3", "BRBBSEACNOR5", datas, [20.0] * 300)
        ev1, ev2 = datas[100], datas[200]
        be.gravar_eventos(self.conn, "BBSE3", [
            {"tipo": "dividendo", "data_com": ev1, "data_ex": datas[101], "data_pagamento": datas[110], "valor": 1.0},
            {"tipo": "dividendo", "data_com": ev2, "data_ex": datas[201], "data_pagamento": datas[210], "valor": 1.0}], "fundamentus")
        be.marcar_cobertura(self.conn, "BBSE3", "fundamentus", "ok", 2)
        p = sqlite3.connect(os.environ["CARTEIRADA_DB_PATH"])
        p.execute("CREATE TABLE ativos (ticker TEXT, nome TEXT, classe TEXT, quantidade REAL, preco_medio REAL)")
        p.execute("CREATE TABLE movimentacoes (id INTEGER PRIMARY KEY, ticker TEXT, data TEXT, tipo TEXT, quantidade REAL)")
        p.execute("INSERT INTO ativos VALUES ('BBSE3', 'BB Seguridade', 'acao', 300, 18.0)")
        iso = lambda n: f"{str(n)[:4]}-{str(n)[4:6]}-{str(n)[6:]}"  # noqa: E731
        # 100 antes do primeiro provento; mais 200 comprados na data ex do segundo (sem direito a ele)
        p.executemany("INSERT INTO movimentacoes (ticker, data, tipo, quantidade) VALUES (?,?,?,?)",
                      [("BBSE3", iso(datas[50]), "compra", 100), ("BBSE3", iso(datas[201]), "compra", 200)])
        p.commit(); p.close()
        r = renda_da_carteira(hoje)
        self.assertAlmostEqual(r["renda_12m"], 200.0)   # 100 + 100, e não 300 + 300
        self.assertEqual(r["base_quantidade"], "livro")
        # a carteira de hoje: 300 ações × R$ 2 pagos por ação em 12 meses. Quem comprou 200 depois não rende 3,7% sobre o
        # custo: rende o que a empresa paga (600 ÷ 5.400 = 11,11%), e a meta de renda conta R$ 50 por mês
        self.assertAlmostEqual(r["renda_anual_atual"], 600.0)
        self.assertAlmostEqual(r["renda_mensal_atual"], 50.0)
        self.assertAlmostEqual(r["yield_on_cost"], 11.11)
        self.assertAlmostEqual(r["dy_carteira"], 10.0)        # 600 ÷ (300 × R$ 20)

    def test_verificacao_infere_desdobramento_e_nao_inventa_em_queda(self):
        datas = dias_uteis(date(2001, 1, 2), 60)
        precos = [30.0] * 30 + [10.05] * 30            # 3:1 (preço cai a um terço, volume em ações triplica)
        self.papel("VALE5", "BRVALEACNPA3", datas, precos, volume=3e6)
        ba._MEDIANAS.clear()
        achados = ba.verificar(self.conn, "VALE5")
        self.assertEqual(len(achados), 1)
        self.assertIn("deduzido", achados[0]["motivo"])
        inf = self.conn.execute("SELECT tipo, data_ex, fator FROM evento WHERE fonte='inferido'").fetchone()
        self.assertEqual((inf[0], inf[1], inf[2]), ("desdobramento", datas[30], 3.0))
        self.assertAlmostEqual(ba.serie("VALE5", conn=self.conn)["ajustado_desdobramento"][0], 10.0)
        # rodar de novo não duplica nem perde o evento inferido
        ba.verificar(self.conn, "VALE5")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM evento WHERE fonte='inferido'").fetchone()[0], 1)

        # queda de 52% com volume em ações quase igual: aviso, sem inventar desdobramento
        datas2 = dias_uteis(date(2008, 9, 1), 40)
        rows = [("OGXP3", d, p, p, p, p, p, 10, 1e5, 1e5 * p) for d, p in zip(datas2, [10.0] * 20 + [4.8] * 20)]
        with self.conn:
            self.conn.executemany("INSERT OR REPLACE INTO pregao VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            self.conn.execute("INSERT INTO ticker_isin VALUES ('OGXP3','BROGXPACNOR3',?,?)", (datas2[0], datas2[-1]))
        achados = ba.verificar(self.conn, "OGXP3")
        self.assertEqual(len(achados), 1)
        self.assertNotIn("deduzido", achados[0]["motivo"])
        self.assertIsNone(self.conn.execute("SELECT 1 FROM evento WHERE ticker='OGXP3'").fetchone())

    def test_verifica_dividendo_na_mesma_data_do_desdobramento(self):
        datas = dias_uteis(date(2010, 3, 1), 30)
        self.papel("ABCD3", "BRABCDACNOR1", datas, [20.0] * 15 + [10.0] * 15)
        self.evento("ABCD3", "yahoo", tipo="desdobramento", data_ex=datas[15], fator=2.0)
        self.evento("ABCD3", "fundamentus", tipo="dividendo", data_ex=datas[15], valor=0.2)
        self.assertEqual(ba.verificar(self.conn, "ABCD3"), [])

    def test_nao_deduz_desdobramento_em_dia_de_queda_geral(self):
        datas = dias_uteis(date(2026, 9, 1), 50)
        for k in range(25):  # 25 ações caindo ~45% no mesmo dia
            self.papel(f"QUED{k}", f"BRQ{k:03d}", datas, [10.0] * 30 + [5.5] * 20)
        # uma cai exatamente pela metade, com o volume em ações dobrando: parece desdobramento, mas o dia foi de pânico
        self.papel("JSLG3", "BRJSLGACNOR1", datas, [20.0] * 30 + [10.0] * 20, volume=2e6)
        ba._MEDIANAS.clear()
        achados = ba.verificar(self.conn, "JSLG3")
        self.assertEqual(len(achados), 1)
        self.assertIn("bolsa inteira", achados[0]["motivo"])
        self.assertIsNone(self.conn.execute("SELECT 1 FROM evento WHERE fonte='inferido'").fetchone())

    def test_fila_carteira_primeiro_e_pula_coletado(self):
        hoje_d = date.today()
        datas = dias_uteis(hoje_d - timedelta(days=60), 40)
        self.papel("PETR4", "X1", datas, [40.0] * 40, volume=5e9)
        self.papel("TAEE11", "X2", datas, [38.0] * 40, volume=1e8)
        self.papel("MXRF11", "X3", datas, [10.0] * 40, volume=5e8, bdi="12")
        self.papel("VELHA3", "X4", dias_uteis(hoje_d - timedelta(days=400), 20), [1.0] * 20)
        principal = sqlite3.connect(os.environ["CARTEIRADA_DB_PATH"])
        principal.execute("CREATE TABLE ativos (ticker TEXT, classe TEXT)")
        principal.execute("INSERT INTO ativos VALUES ('taee11', 'acao_br')")
        principal.commit()
        principal.close()
        fila = be.fila_de_coleta(self.conn, "fundamentus")
        self.assertEqual(fila, [("TAEE11", False), ("PETR4", False), ("MXRF11", True)])
        be.marcar_cobertura(self.conn, "PETR4", "fundamentus", "ok", 3)
        self.assertNotIn(("PETR4", False), be.fila_de_coleta(self.conn, "fundamentus"))

    def test_pagina_usa_memoria_so_com_cobertura(self):
        datas = ultimos_dias_uteis(50)
        self.papel("WEGE3", "BRWEGEACNOR0", datas, [47.0] * 50)
        self.assertIsNone(ba.precos_para_pagina("WEGE3"))
        self.evento("WEGE3", "fundamentus", tipo="jcp", data_ex=datas[25], valor=0.5)
        p = ba.precos_para_pagina("WEGE3")
        self.assertEqual(len(p["t"]), 50)
        self.assertEqual(p["proventos"], [(ba._d(datas[25]), 0.5)])
        self.assertLess(p["a"][0], p["c"][0])

    def test_indicadores_fator(self):
        with self.conn:
            self.conn.executemany("INSERT INTO indicador VALUES ('ipca', ?, ?)", [(20240101, 1.0), (20240201, 1.0), (20240301, 2.0)])
            self.conn.executemany("INSERT INTO indicador VALUES ('cdi', ?, ?)", [(20240102, 0.05), (20240103, 0.05)])
        self.assertAlmostEqual(bi.fator(self.conn, "ipca", 20240115, 20240320), 1.01 * 1.02)
        self.assertAlmostEqual(bi.fator(self.conn, "cdi", 20240101, 20240103), 1.0005 ** 2)
        self.assertIsNone(bi.fator(self.conn, "cdi", 20250101, 20250102))

    def test_ranking(self):
        datas = dias_uteis(date(date.today().year - 3, 1, 2), 600)
        self.papel("TAEE11", "X", datas, [30.0] * 600)
        evs = [{"tipo": "dividendo", "data_com": int(f"{a}0415"), "valor": 3.0} for a in range(date.today().year - 3, date.today().year)]
        be.gravar_eventos(self.conn, "TAEE11", evs, "fundamentus")
        be.marcar_cobertura(self.conn, "TAEE11", "fundamentus", "ok", 3)
        ba._RANK_CACHE.update(chave=None, dados=None)
        r = ba.ranking_renda()
        self.assertEqual(r["itens"][0]["ticker"], "TAEE11")
        self.assertEqual(r["itens"][0]["anos_seguidos"], 3)
        self.assertEqual(r["itens"][0]["dy_medio_5a"], 10.0)
        # o retrato fica guardado no banco: outro processo abre a tela sem recalcular nada
        ba._RANK_CACHE.update(chave=None, dados=None)
        with mock.patch.object(ba, "_calcular_ranking", side_effect=AssertionError("não devia recalcular")):
            r2 = ba.ranking_renda(tipo="acao")
        self.assertEqual(r2["itens"][0]["ticker"], "TAEE11")
        self.assertFalse(r2["atualizando"])



if __name__ == "__main__":
    unittest.main()


class TestCamadasAntigasEExtrato(Base):
    def test_bonificacao_marcada_pela_b3_e_deduzida_pelo_preco(self):
        datas = dias_uteis(date(1993, 1, 4), 300)
        precos = [10.0] * 150 + [10.0 / 70.2] * 150   # proporção que nenhuma fonte guardou
        self.papel("PET4", "PETRACPN", datas, precos)
        achados = ba.verificar(self.conn, "PET4")
        self.assertIn("sem evento registrado", " ".join(a["motivo"] for a in achados))
        with self.conn:
            self.conn.execute("INSERT INTO marca_bonus VALUES (?,?,?)", ("PET4", datas[150], "EB"))
        achados = ba.verificar(self.conn, "PET4")
        self.assertTrue(any("Bonificação de ~70:1 deduzida" in a["motivo"] for a in achados), achados)
        ev = self.conn.execute("SELECT tipo, fator, proporcao FROM evento WHERE ticker='PET4' AND fonte='inferido'").fetchone()
        self.assertEqual((ev[0], ev[1], ev[2]), ("bonificacao", 70.0, "~70:1"))
        s = ba.serie("PET4", conn=self.conn)
        self.assertEqual(s["datas"][0], datas[0])          # o histórico não é mais cortado no salto
        self.assertAlmostEqual(s["ajustado_desdobramento"][0], 10.0 / 70, places=6)

    def test_preco_que_zera_nao_vira_bonificacao_mesmo_com_marca(self):
        datas = dias_uteis(date(1991, 1, 2), 60)
        self.papel("CMI4", "CMIGACPN", datas, [5.0] * 30 + [1e-9] * 30)
        with self.conn:
            self.conn.execute("INSERT INTO marca_bonus VALUES (?,?,?)", ("CMI4", datas[30], "EB"))
        achados = ba.verificar(self.conn, "CMI4")
        self.assertFalse(any("Bonificação" in a["motivo"] for a in achados), achados)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM evento WHERE ticker='CMI4' AND fonte='inferido'").fetchone())

    def test_marca_de_bonificacao_no_cotahist(self):
        self.assertEqual(bh.marca_bonificacao("PN  EB"), "EB")
        self.assertEqual(bh.marca_bonificacao("ON  EBD"), "EBD")
        self.assertIsNone(bh.marca_bonificacao("PN  EDJ"))
        self.assertIsNone(bh.marca_bonificacao("PN"))

    def test_detector_sugere_troca_de_ticker_e_so_liga_com_confirmacao(self):
        import bolsa_sucessoes as bs
        datas = dias_uteis(date(2020, 1, 6), 300)
        self.papel("OLDX3", "BROLDXACNOR1", datas[:100], [20.0] * 100, volume=2e6)
        self.papel("NEWX3", "BRNEWXACNOR1", datas[101:], [20.1] * 199, volume=2.2e6)
        self.papel("ZZZZ4", "BRZZZZACNPR1", datas[101:], [6.7] * 199, volume=2e6)   # estreou no mesmo dia: 3x, outra classe
        sug = bs.sugerir_sucessoes(self.conn)
        self.assertEqual([(x["antigo"], x["novo"], x["fator"]) for x in sug], [("OLDX3", "NEWX3", 1.0)])
        self.assertEqual([sg["ticker"] for sg in ba.linha_do_ativo(self.conn, "NEWX3")], ["NEWX3"])  # sugestão não muda cálculo
        r = bs.decidir_sugestao(self.conn, "OLDX3", "NEWX3", aceitar=True)
        self.assertTrue(r["ok"], r)
        self.assertEqual([sg["ticker"] for sg in ba.linha_do_ativo(self.conn, "NEWX3")], ["OLDX3", "NEWX3"])
        self.assertEqual(bs.sugerir_sucessoes(self.conn), [])      # não sugere de novo

    def test_sugestao_descartada_nao_volta(self):
        import bolsa_sucessoes as bs
        datas = dias_uteis(date(2020, 1, 6), 300)
        self.papel("OLDX3", "BROLDXACNOR1", datas[:100], [20.0] * 100, volume=2e6)
        self.papel("NEWX3", "BRNEWXACNOR1", datas[101:], [20.1] * 199, volume=2.2e6)
        bs.sugerir_sucessoes(self.conn)
        self.assertEqual(bs.decidir_sugestao(self.conn, "OLDX3", "NEWX3", aceitar=False)["status"], "descartada")
        self.assertEqual(bs.sugerir_sucessoes(self.conn), [])
        self.assertEqual(bs.listar_sugestoes(self.conn), [])
        self.assertEqual([sg["ticker"] for sg in ba.linha_do_ativo(self.conn, "NEWX3")], ["NEWX3"])

    def test_pagamento_do_yahoo_estimado_pelo_prazo_do_papel(self):
        datas = dias_uteis(date(2024, 1, 2), 500)
        self.papel("VGIA11", "BRVGIACTF001", datas, [10.0] * 500, bdi="12")
        for k in (20, 41, 62):
            dex = datas[k]
            pag = int((ba._dt(dex) + timedelta(days=6)).strftime("%Y%m%d"))
            self.evento("VGIA11", "fundamentus", tipo="rendimento", data_ex=dex, data_pagamento=pag, valor=0.12)
        self.evento("VGIA11", "yahoo_div", tipo="rendimento", data_ex=datas[300], valor=0.13)
        e = [x for x in ba.serie("VGIA11", conn=self.conn)["eventos"] if x["fonte"] == "yahoo_div"][0]
        self.assertTrue(e["pagamento_estimado"])
        esperado = ba._dt(datas[300]) + timedelta(days=6)
        while esperado.weekday() >= 5:
            esperado += timedelta(days=1)
        self.assertEqual(e["data_pagamento"], int(esperado.strftime("%Y%m%d")))
        fund = [x for x in ba.serie("VGIA11", conn=self.conn)["eventos"] if x["fonte"] == "fundamentus"]
        self.assertFalse(any(x.get("pagamento_estimado") for x in fund))   # data real nunca é trocada


def _xlsx(linhas: list[list]) -> bytes:
    """Planilha mínima (células inlineStr e números), como as que a B3 exporta."""
    import io as _io
    import zipfile as _zip
    from xml.sax.saxutils import escape
    rows = []
    for i, ln in enumerate(linhas, 1):
        cs = []
        for j, v in enumerate(ln):
            ref = f"{chr(65 + j)}{i}"
            if isinstance(v, (int, float)):
                cs.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                cs.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>')
        rows.append(f'<row r="{i}">{"".join(cs)}</row>')
    sheet = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData>{"".join(rows)}</sheetData></worksheet>')
    buf = _io.BytesIO()
    with _zip.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


class TestExtratoB3(Base):
    def setUp(self):
        super().setUp()
        from db import init_db
        init_db(popular_exemplos=False)

    def test_negociacao_e_movimentacao_viram_livro_sem_duplicar(self):
        import extrato_b3 as ex
        import renda_carteira as rc
        neg = _xlsx([
            ["Data do Negócio", "Tipo de Movimentação", "Mercado", "Prazo/Vencimento", "Instituição", "Código de Negociação", "Quantidade", "Preço", "Valor"],
            ["10/03/2025", "Compra", "Mercado à Vista", "-", "CORRETORA X", "PETR4", 100, 30.0, 3000.0],
            ["11/03/2025", "Compra", "Mercado Fracionário", "-", "CORRETORA X", "PETR4F", 7, 31.0, 217.0],
            ["20/03/2025", "Venda", "Mercado à Vista", "-", "CORRETORA X", "PETR4", 20, 33.0, 660.0],
            ["21/03/2025", "Compra", "Tesouro", "-", "CORRETORA X", "TESOURO SELIC 2029", 1, 15000.0, 15000.0],
        ])
        r = ex.importar_extrato_b3(neg)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["formato"], r["importadas"], r["repetidas"]), ("negociacao", 3, 0))
        self.assertEqual(sum(x["linhas"] for x in r["ignoradas"]), 1)
        mov = ("Entrada/Saída;Data;Movimentação;Produto;Instituição;Quantidade;Preço unitário;Valor da Operação\n"
               "Credito;12/03/2025;Transferência - Liquidação;PETR4 - PETROLEO BRASILEIRO S.A. PETROBRAS;CORRETORA X;100;30,00;3.000,00\n"
               "Credito;15/04/2025;Desdobro;PETR4 - PETROLEO BRASILEIRO S.A. PETROBRAS;CORRETORA X;87;-;-\n"
               "Credito;22/04/2025;Bonificação em Ativos;PETR4 - PETROLEO BRASILEIRO S.A. PETROBRAS;CORRETORA X;17;-;-\n"
               "Credito;25/04/2025;Dividendo;PETR4 - PETROLEO BRASILEIRO S.A. PETROBRAS;CORRETORA X;191;0,50;95,50\n").encode("utf-8")
        r2 = ex.importar_extrato_b3(mov)
        self.assertTrue(r2["ok"], r2)
        # a liquidação de 12/03 é a compra de 10/03 (D+2) que já veio da Negociação
        self.assertEqual((r2["formato"], r2["importadas"], r2["repetidas"]), ("movimentacao", 2, 1))
        self.assertEqual(r2["problemas"], [])
        from db import conectar
        with conectar() as c:
            livro = rc._livro(c)
            desd = c.execute("SELECT quantidade, observacao FROM movimentacoes WHERE tipo='desdobramento'").fetchone()
        self.assertAlmostEqual(desd[0], 2.0)   # 87 → 174: 1 virou 2
        movs = livro["PETR4"]
        self.assertAlmostEqual(rc.quantidade_na_data(movs, 20250314, []), 107)
        self.assertAlmostEqual(rc.quantidade_na_data(movs, 20250430, [(20250415, 2.0)]), 191)  # split da memória não conta 2x
        self.assertEqual(r2["divergencias"], [{"ticker": "PETR4", "extrato": 191.0, "carteira": None}])
        # importar de novo não muda nada
        self.assertEqual(ex.importar_extrato_b3(neg)["importadas"], 0)
        self.assertEqual(ex.importar_extrato_b3(mov)["importadas"], 0)

    def test_arquivo_que_nao_e_extrato(self):
        import extrato_b3 as ex
        r = ex.importar_extrato_b3(b"a,b,c\n1,2,3\n")
        self.assertFalse(r["ok"])
        self.assertIn("colunas", r["erro"])
