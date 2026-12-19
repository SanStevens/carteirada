import os
import sys
import tempfile
import unittest
import zipfile
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import bolsa_historica as bh  # noqa: E402


def linha(data="20261217", ticker="PETR4", bdi="02", mercado="010", nome="PETROBRAS", especi="PN", fech=4009,
          abe=3990, maxi=4050, mini=3980, med=4010, negocios=1200, qtd=500000, vol=2004500000, fator=1, isin="BRPETRACNPR6"):
    """Monta uma linha no layout oficial COTAHIST (245 posições)."""
    p = lambda v: str(v).rjust(13, "0")
    s = (
        "01" + data + bdi + ticker.ljust(12) + mercado + nome.ljust(12) + especi.ljust(10) + " " * 3 + "R$  "
        + p(abe) + p(maxi) + p(mini) + p(med) + p(fech) + p(0) + p(0)
        + str(negocios).rjust(5, "0") + str(qtd).rjust(18, "0") + str(vol).rjust(18, "0")
        + p(0) + "0" + "99991231" + str(fator).rjust(7, "0") + p(0) + isin.ljust(12) + "000"
    )
    assert len(s) == 245, len(s)
    return s


def zip_cotahist(pasta, nome, linhas):
    caminho = os.path.join(pasta, nome + ".ZIP")
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr(nome + ".TXT", "00COTAHIST.2026BOVESPA 20261217".ljust(245) + "\n" + "\n".join(linhas) + "\n")
    return caminho


class TestBolsaHistorica(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CARTEIRADA_BOLSA_DB_PATH": os.path.join(self.tmp.name, "b.db")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_interpreta_linha_a_vista(self):
        r = bh.interpretar_linha(linha())
        self.assertEqual(r[0], "PETR4")
        self.assertEqual(r[1], 20261217)
        self.assertAlmostEqual(r[6], 40.09)
        self.assertAlmostEqual(r[9], 20045000.0)
        self.assertEqual(r[13], "BRPETRACNPR6")

    def test_ignora_opcoes_e_fracionario(self):
        self.assertIsNone(bh.interpretar_linha(linha(mercado="070")))
        self.assertIsNone(bh.interpretar_linha(linha(mercado="020", ticker="PETR4F")))

    def test_converte_cruzado_para_real_e_fator_de_cotacao(self):
        # 1986, cruzado (Cz$), cotado por lote de mil ações: Cz$ 4,30 / 1000 ações
        r = bh.interpretar_linha(linha(data="19860602", ticker="ACE 2", fech=430, fator=1000))
        self.assertEqual(r[0], "ACE2")
        self.assertAlmostEqual(r[6], 4.30 / 1000 / (1000 * 1000 * 2750.0))
        # pós-Real não converte
        self.assertAlmostEqual(bh.interpretar_linha(linha(data="19940701", fech=100))[6], 1.0)
        # cruzeiro real (jun/1994) divide por 2750
        self.assertAlmostEqual(bh.interpretar_linha(linha(data="19940630", fech=275000))[6], 1.0)

    def test_importa_arquivo_e_metadados(self):
        z = zip_cotahist(self.tmp.name, "COTAHIST_A2026", [
            linha(data="20261216", fech=3900), linha(data="20261217"),
            linha(data="20261217", ticker="TAEE11", nome="TAESA", especi="UNT", fech=3897, isin=""),
            linha(data="20261217", ticker="PETRH400", mercado="070"),
        ])
        with bh.conectar() as conn:
            est = bh.importar_arquivo(z, conn)
            self.assertEqual(est["linhas"], 3)
            self.assertEqual(est["ativos"], 2)
            self.assertEqual(est["pregoes"], 2)
            self.assertEqual(est["ultimo_pregao"], 20261217)
            a = conn.execute("SELECT * FROM ativo_b3 WHERE ticker='PETR4'").fetchone()
            self.assertEqual((a["primeiro_pregao"], a["ultimo_pregao"], a["isin"]), (20261216, 20261217, "BRPETRACNPR6"))
        h = bh.historico("PETR4")
        self.assertEqual([x["fechamento"] for x in h], [39.0, 40.09])
        self.assertEqual(bh.historico("PETR4'; DROP"), [])

    def test_marcas_de_provento_na_especificacao(self):
        self.assertEqual(bh.marca_provento("PN *ED"), "ED")
        self.assertEqual(bh.marca_provento("ON  EJ  N1"), "EJ")
        self.assertEqual(bh.marca_provento("CI  ER"), "ER")
        self.assertEqual(bh.marca_provento("PNB*EBD"), "EBD")
        for sem in ("PN *", "PN *ES", "PN *EB", "ON *INT", "DRE", "PN *REC", "ON      NM", ""):
            self.assertIsNone(bh.marca_provento(sem), sem)
        z = zip_cotahist(self.tmp.name, "COTAHIST_A1995", [
            linha(data="19950327", ticker="PET4", especi="PN *ED", isin="PETRACPN"),
            linha(data="19950328", ticker="PET4", especi="PN *ED", isin="PETRACPN"),
            linha(data="19950410", ticker="PET4", especi="PN *", isin="PETRACPN"),
        ])
        with bh.conectar() as conn:
            est = bh.importar_arquivo(z, conn)
            self.assertEqual(est["marcas"], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM marca_ex WHERE ticker='PET4'").fetchone()[0], 2)
            conn.execute("DELETE FROM marca_ex")
            self.assertEqual(bh.importar_marcas(z, conn), 2)

    def test_reimportar_nao_duplica(self):
        z = zip_cotahist(self.tmp.name, "COTAHIST_D17122026", [linha()])
        with bh.conectar() as conn:
            bh.importar_arquivo(z, conn)
            bh.importar_arquivo(z, conn)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM pregao").fetchone()[0], 1)

    def test_ordem_comeca_pelos_anos_recentes(self):
        s = bh.SincronizadorBolsa()
        hoje = date.today().year
        ordem = s._ordem_anos({hoje - 1})
        self.assertEqual(ordem[:2], [hoje, hoje - 2])
        self.assertEqual(ordem[-1], bh.PRIMEIRO_ANO)
        self.assertNotIn(hoje - 1, ordem)

    def test_sincroniza_ano_e_status_usavel(self):
        hoje = date.today().year
        pasta = self.tmp.name

        def baixar_falso(url, destino, ao_bytes=None, **kw):
            ano = int(url.rsplit("_A", 1)[1][:4])
            if ano == 1990:
                return False  # B3 sem o arquivo
            zp = zip_cotahist(pasta, f"X{ano}", [linha(data=f"{ano}0315", fech=1000)])
            with open(zp, "rb") as a, open(destino, "wb") as b:
                b.write(a.read())
            return True

        s = bh.SincronizadorBolsa()
        with mock.patch.object(bh, "_baixar", side_effect=baixar_falso):
            for ano in range(hoje, hoje - bh.ANOS_PRIORITARIOS, -1):
                s._sincronizar_ano(ano)
            s._sincronizar_ano(1990)
        st = s.status()
        self.assertTrue(st["usavel"])
        self.assertFalse(st["completo"])
        self.assertEqual(st["pronto_desde"], hoje - bh.ANOS_PRIORITARIOS + 1)
        self.assertEqual(st["anos_prontos"], bh.ANOS_PRIORITARIOS)
        self.assertEqual({a["ano"]: a["status"] for a in st["anos"]}[1990], "indisponivel")
        self.assertIn("1994", st["marcos"])
        self.assertEqual(os.listdir(os.path.join(pasta, "cache_b3")), [])  # zip apagado depois de importar

    def test_atualiza_dias_uteis_depois_do_ultimo_pregao(self):
        z = zip_cotahist(self.tmp.name, "A", [linha(data="20261211")])  # sexta
        with bh.conectar() as conn:
            bh.importar_arquivo(z, conn)
            conn.execute("INSERT INTO sync_ano (ano, status, linhas, pregoes) VALUES (2026, 'ok', 1, 1)")
            conn.commit()
        pedidos = []

        def baixar_falso(url, destino, **kw):
            dd = url.rsplit("_D", 1)[1][:8]
            pedidos.append(dd)
            if dd == "15122026":
                return False  # sem pregão
            zp = zip_cotahist(self.tmp.name, "D" + dd, [linha(data=dd[4:] + dd[2:4] + dd[:2])])
            with open(zp, "rb") as a, open(destino, "wb") as b:
                b.write(a.read())
            return True

        s = bh.SincronizadorBolsa()
        with mock.patch.object(bh, "_baixar", side_effect=baixar_falso):
            novos = s.atualizar_dias(hoje=date(2026, 12, 16))
        self.assertEqual(pedidos, ["14122026", "15122026", "16122026"])  # pula sábado e domingo
        self.assertEqual(novos, 2)
        with bh.conectar() as conn:
            self.assertEqual(conn.execute("SELECT pregoes FROM sync_ano WHERE ano=2026").fetchone()[0], 3)


if __name__ == "__main__":
    unittest.main()
