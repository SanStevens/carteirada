import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import preco  # noqa: E402

AGORA = datetime(2026, 12, 18, 15, 0)
# tabela oficial da B3 (dezembro): pregão 10:00–17:55, call de fechamento 17:55–18:00
SESSAO_ABERTA = {"ini_pre": datetime(2026, 12, 18, 9, 45), "ini": datetime(2026, 12, 18, 10, 0),
                 "fim": datetime(2026, 12, 18, 18, 0), "fim_pos": datetime(2026, 12, 18, 18, 30),
                 "ultimo_negocio": datetime(2026, 12, 18, 14, 45)}


class TestSituacaoDoPreco(unittest.TestCase):
    def test_atraso_da_fonte_com_mercado_aberto(self):
        with mock.patch("preco.sessao", return_value=SESSAO_ABERTA):
            est, sit, vivo = preco._situacao("b3", AGORA - timedelta(minutes=15), 15, AGORA)
        self.assertEqual((est, sit, vivo), ("aberto", "atrasado 15 min pela fonte", True))

    def test_cache_de_dois_dias_nunca_sai_como_ao_vivo(self):
        with mock.patch("preco.sessao", return_value=SESSAO_ABERTA):
            _, sit, vivo = preco._situacao("exterior", AGORA - timedelta(days=2), 0, AGORA)
            _, sit_c, vivo_c = preco._situacao("cripto", AGORA - timedelta(days=2), 0, AGORA)
        self.assertEqual((sit, vivo), ("desatualizado", False))
        self.assertEqual((sit_c, vivo_c), ("desatualizado", False))

    def test_mercado_fechado_mostra_fechamento_do_ultimo_pregao(self):
        noite = datetime(2026, 12, 18, 20, 0)
        s = dict(SESSAO_ABERTA, ultimo_negocio=datetime(2026, 12, 18, 18, 5))
        with mock.patch("preco.sessao", return_value=s):
            est, sit, vivo = preco._situacao("b3", datetime(2026, 12, 18, 18, 5), 15, noite)
            _, sit_velho, _ = preco._situacao("b3", datetime(2026, 12, 16, 18, 5), 15, noite)
        self.assertEqual((est, sit, vivo), ("fechado", "fechamento do último pregão", False))
        self.assertEqual(sit_velho, "desatualizado")

    def test_leilao_de_fechamento_relativo_ao_fim_publicado(self):
        with mock.patch("preco.sessao", return_value=SESSAO_ABERTA):
            self.assertEqual(preco.estado_mercado("b3", datetime(2026, 12, 18, 17, 48)), "aberto")
            self.assertEqual(preco.estado_mercado("b3", datetime(2026, 12, 18, 17, 57)), "leilão de fechamento")
            self.assertEqual(preco.estado_mercado("b3", datetime(2026, 12, 18, 18, 10)), "pós-fechamento")
            self.assertEqual(preco.estado_mercado("b3", datetime(2026, 12, 18, 9, 50)), "leilão de abertura")
            self.assertEqual(preco.estado_mercado("exterior", datetime(2026, 12, 18, 16, 57)), "aberto")
            reduzido = dict(SESSAO_ABERTA, fim=datetime(2026, 12, 18, 13, 0))   # pregão reduzido: o leilão acompanha
            self.assertEqual(preco.estado_mercado("b3", datetime(2026, 12, 18, 12, 57)), "aberto")
        with mock.patch("preco.sessao", return_value=reduzido):
            self.assertEqual(preco.estado_mercado("b3", datetime(2026, 12, 18, 12, 57)), "leilão de fechamento")

    def test_logo_apos_o_fechamento_o_feed_atrasado_nao_e_fechamento(self):
        s = dict(SESSAO_ABERTA, ultimo_negocio=datetime(2026, 12, 18, 17, 50))
        with mock.patch("preco.sessao", return_value=s):
            _, sit, vivo = preco._situacao("b3", datetime(2026, 12, 18, 17, 50), 15, datetime(2026, 12, 18, 18, 6))
            _, sit2, _ = preco._situacao("b3", datetime(2026, 12, 18, 18, 5), 15, datetime(2026, 12, 18, 18, 40))
        self.assertTrue(sit.startswith("atrasado 15 min") and "encerrado às 18:00" in sit and vivo)
        self.assertEqual(sit2, "fechamento do último pregão")

    def test_sem_calendario_nao_inventa_estado(self):
        with mock.patch("preco.sessao", return_value=None):
            est, _, _ = preco._situacao("b3", AGORA - timedelta(minutes=15), 15, AGORA)
        self.assertEqual(est, "não confirmado")

    def test_calendario_oficial_da_b3_sem_fonte_externa(self):
        from datetime import date
        # horário de Brasília convertido para o relógio da máquina (o teste vale em qualquer fuso)
        brt = lambda y, m, d, hh, mm: datetime(y, m, d, hh, mm, tzinfo=preco._BRT).astimezone().replace(tzinfo=None)
        with mock.patch("preco._regime_observado", return_value=None):
            dez = preco.sessao_b3(date(2026, 12, 18))
            self.assertEqual((dez["ini"], dez["fim"]), (brt(2026, 12, 18, 10, 0), brt(2026, 12, 18, 18, 0)))
            self.assertEqual(preco.sessao_b3(date(2026, 12, 19))["dia"], date(2026, 12, 18))   # sábado: último pregão
            self.assertEqual(preco.sessao_b3(date(2026, 12, 24))["dia"], date(2026, 12, 23))   # véspera de Natal: sem pregão
            self.assertEqual(preco.sessao_b3(date(2027, 2, 10))["ini"], brt(2027, 2, 10, 13, 0))  # quarta de cinzas
            out = preco.sessao_b3(date(2026, 10, 15))   # horário de verão americano: uma hora antes
            self.assertEqual((out["fim"], out["adiantado_verao_eua"]), (brt(2026, 10, 15, 17, 0), True))
        # os negócios gravados contradizem a premissa no mesmo regime: vale o observado
        with mock.patch("preco._regime_observado", return_value=(date(2026, 10, 14), False)):
            self.assertEqual(preco.sessao_b3(date(2026, 10, 15))["fim"], brt(2026, 10, 15, 18, 0))

    def test_tipo_do_ativo(self):
        with mock.patch("cripto_ao_vivo.eh_cripto", side_effect=lambda t: t in {"BTC", "ETH", "SOL"}):
            self.assertEqual([preco.tipo_ativo(t) for t in ("PETR4", "HGLG11", "IBOV", "BTC", "AAPL", "VALE3F")],
                             ["b3", "b3", "b3", "cripto", "exterior", "b3"])


if __name__ == "__main__":
    unittest.main()
