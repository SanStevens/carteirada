"""Lobos ligados na fonte certa: CVM (balanço, ações, units, escala) + B3 (preço e proventos) + informe de FII."""
import io
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))


def _zip(arquivos: dict) -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nome, linhas in arquivos.items():
            z.writestr(nome, "\n".join(";".join(l) for l in linhas).encode("latin1"))
    buf.seek(0)
    return zipfile.ZipFile(buf)


class TestLobosNaFonteCerta(unittest.TestCase):
    def test_unit_conta_acoes_da_composicao(self):
        from demonstracoes import _acoes_na_unit
        self.assertEqual(_acoes_na_unit("1 ON / 2 PN"), 3)
        self.assertEqual(_acoes_na_unit("1 KLBN3 + 4 KLBN4"), 5)
        self.assertEqual(_acoes_na_unit("1 ação ordinária e 4 ações preferenciais"), 5)
        self.assertEqual(_acoes_na_unit("1 ON e 2PNs"), 3)
        self.assertEqual(_acoes_na_unit("1 PN + 3 Recibos de Subscrição"), 1)  # recibo não é ação

    def test_lpa_da_dre_ignora_escala_mil_e_acoes_em_milhares_sao_corrigidas(self):
        import sqlite3
        from demonstracoes import _lpa_oficial, _escala_acoes, _parse_composicao
        cab = ["CNPJ_CIA", "DT_REFER", "VERSAO", "DENOM_CIA", "CD_CONTA", "DS_CONTA", "VL_CONTA", "ESCALA_MOEDA", "ORDEM_EXERC", "DT_FIM_EXERC", "CD_CVM"]
        zf = _zip({
            "dfp_cia_aberta_DRE_con_2025.csv": [cab, ["07.859.971/0001-30", "2025-12-31", "1", "TAESA", "3.99.01.01", "ON", "1.52866", "MIL", "ÚLTIMO", "2025-12-31", "20257"]],
            "dfp_cia_aberta_composicao_capital_2025.csv": [["CNPJ_CIA", "DT_REFER", "VERSAO", "DENOM_CIA", "QT_ACAO_TOTAL_CAP_INTEGR", "QT_ACAO_TOTAL_TESOURO"],
                                                            ["07.859.971/0001-30", "2025-12-31", "1", "TAESA", "1033497", "0"]],
        })
        lpa = _lpa_oficial(zf, 2025, {"07859971000130"})
        self.assertAlmostEqual(lpa["07859971000130"], 1.52866)            # em reais, não ×1000
        qtd = _parse_composicao(zf, 2025)["07859971000130"]
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE demonstracoes (ticker, periodo, tipo_periodo, lucro_liquido)")
        conn.execute("INSERT INTO demonstracoes VALUES ('TAEE11', '2025', 'anual', 1579900000)")
        self.assertEqual(_escala_acoes(conn, ["TAEE11"], "2025", qtd, lpa["07859971000130"]), 1033497000)
        self.assertEqual(_escala_acoes(conn, ["TAEE11"], "2025", 1033497000, 1.52866), 1033497000)  # já certa: não mexe

    def test_numeros_saem_do_balanco_quando_a_fonte_de_mercado_nao_manda(self):
        from demonstracoes import _derivar_da_cvm
        anuais = [
            {"tipo_periodo": "anual", "periodo": "2025", "receita": 4e9, "lucro_bruto": 3e9, "ebit": 2.4e9, "lucro_liquido": 1.58e9,
             "ativo_total": 22e9, "ativo_circulante": 3e9, "passivo_circulante": 2e9, "patrimonio_liquido": 7.6e9,
             "divida_total": 11e9, "caixa": 1e9, "acoes_emitidas": 1.0335e9, "fco": 1.5e9, "capex": -0.5e9},
            {"tipo_periodo": "anual", "periodo": "2024", "lucro_liquido": 1.70e9, "acoes_emitidas": 1.0335e9},
        ]
        with mock.patch("demonstracoes.acoes_por_papel", return_value=3):
            t, e = _derivar_da_cvm("TAEE11", {"periodo": "TTM", "moeda": "BRL", "acoes_emitidas": 1033497.0}, anuais, {"close": None}, 38.5)
        self.assertEqual(t["acoes_emitidas"], 1.0335e9)
        self.assertAlmostEqual(e["lpa"], 1.58e9 / 1.0335e9 * 3, places=6)  # por unit = 3 ações
        self.assertAlmostEqual(e["pl"], 38.5 / e["lpa"], places=6)
        self.assertAlmostEqual(e["market_cap"], 38.5 * 1.0335e9 / 3, places=0)
        self.assertIn("lpa", e["derivados_cvm"])
        self.assertIn("ativo_total", t["derivados"])
        # nunca sobrescreve o que a fonte mandou
        _, e2 = _derivar_da_cvm("X", {"periodo": "TTM", "moeda": "BRL"}, anuais, {"close": 10.0, "lpa": 99.0}, None)
        self.assertEqual(e2["lpa"], 99.0)

    def test_bazin_usa_media_de_5_anos_e_avisa_dividendo_extra(self):
        from lobos_v2 import avaliar_bazin
        b3 = {"preco": 20.0, "dpa_12m": 3.0, "dpa_medio_5a": 1.5, "anos_media": [2021, 2022, 2023, 2024, 2025], "fonte": "x"}
        r = avaliar_bazin("X", {}, b3)
        self.assertEqual(r["preco_teto"], 25.0)          # 1,5 / 6%
        self.assertEqual(r["preco_teto_12m"], 50.0)
        self.assertTrue(r["dividendo_extra_12m"])
        sem = avaliar_bazin("X", {"extras": {}}, None)
        self.assertEqual(sem["status"], "INDISPONIVEL")

    def test_lente_de_fundo_pvp_e_sinais(self):
        from lobos_v2 import avaliar_fundo
        r = avaliar_fundo("VGIA11", {"preco": 7.66, "dy_12m": 20.6, "dpa_12m": 1.58, "dpa_medio_5a": None},
                          {"ok": True, "vp_cota": 9.64, "variacao_vp_12m_pct": -6.0, "fonte": "CVM", "tipo": "Fiagro"})
        self.assertAlmostEqual(r["p_vp"], 0.795, places=3)
        self.assertEqual(r["faixa_p_vp"], "abaixo do patrimônio (desconto)")
        self.assertEqual(len(r["sinais"]), 2)            # cota encolhendo + desconto grande
        sem = avaliar_fundo("KNCA11", {"preco": 95.0, "dy_12m": 14.0}, {"ok": False, "motivo": "sem ISIN"})
        self.assertIsNone(sem["p_vp"])
        self.assertEqual(sem["motivo"], "sem ISIN")


class TestPrecoUnico(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CARTEIRADA_DB_PATH": os.path.join(self.tmp.name, "p.db"),
                                                "CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db")})
        self.env.start()
        from db import init_db
        init_db(popular_exemplos=False)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_vence_o_preco_mais_fresco_pelo_horario_do_dado(self):
        import preco
        from db import conectar
        with conectar() as c:
            c.execute("INSERT INTO cotacoes (ticker, preco_publico, variacao_pct, fonte_publica, atualizado_em) VALUES ('ABCD3', 10.0, 1.0, 'TradingView (atraso ~15 min)', '2026-12-18 12:30:00')")
        b3 = {"data": "2026-12-18", "hora_dado": "12:20:00", "ultimo": 10.5, "variacao_pct": 2.0}
        with mock.patch("preco._b3_agora", return_value=b3):
            r = preco.preco_atual("ABCD3")
        self.assertEqual(r["preco"], 10.5)               # carteira consultada 12:30 = dado das 12:15; B3 é das 12:20
        with mock.patch("preco._b3_agora", return_value=None):
            self.assertEqual(preco.preco_atual("ABCD3")["preco"], 10.0)


if __name__ == "__main__":
    unittest.main()
