"""Rentabilidade pelo livro x CDI: os dois têm de cobrir o mesmo trecho de tempo em cada mês."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import carteira_avancada as ca  # noqa: E402


class TestCdiNoMesmoTrecho(unittest.TestCase):
    def test_cdi_do_mes_comeca_no_pregao_anterior(self):
        datas = [20250130, 20250131, 20250203, 20250204]
        serie = {"ok": True, "datas": datas, "nominal": [10.0] * 4, "ajustado_total": [10.0, 10.1, 10.2, 10.3],
                 "ajustado_desdobramento": [10.0] * 4}
        movs = [{"ticker": "PETR4", "data": "2025-01-30", "tipo": "compra", "quantidade": 100, "preco_unitario": 10.0, "valor_total": 1000.0}]
        with mock.patch("bolsa_ajuste.serie", return_value=serie):
            livro = ca.historico_pelo_livro(movs)
        fev = livro["por_mes"]["2025-02"]
        # o retorno de 03/02 vai do fechamento de 31/01 ao de 03/02: o CDI do mês começa em 31/01
        self.assertEqual((fev["de"], fev["cdi_de"], fev["ate"], fev["dias"]), (20250203, 20250131, 20250204, 2))
        chamadas = []
        with mock.patch.object(ca, "_cdi_entre", side_effect=lambda a, b: chamadas.append((a, b)) or 0.0):
            ca._meses_do_livro(livro, [], movs)
        self.assertIn(("2025-01-31", "2025-02-04"), chamadas)


    def test_jcp_reinvestido_pelo_liquido(self):
        # JCP de R$ 1 numa ação de R$ 10, data ex em 03/02/2025 (15% de IR): preço cai para 9, ajustado bruto sobe 0%.
        # Bruto, o dia rende 9/10 ÷ (1 − 1/10) − 1 = 0%; líquido, 9/10 ÷ (1 − 0,85/10) − 1 = −1,64%
        datas = [20250131, 20250203]
        serie = {"ok": True, "datas": datas, "nominal": [10.0, 9.0], "ajustado_total": [9.0, 9.0], "ajustado_desdobramento": [10.0, 9.0],
                 "eventos": [{"tipo": "jcp", "data_ex": 20250203, "data_com": 20250131, "data_pagamento": 20250301, "valor": 1.0}]}
        movs = [{"ticker": "ITUB4", "data": "2025-01-30", "tipo": "compra", "quantidade": 100, "preco_unitario": 10.0, "valor_total": 1000.0}]
        with mock.patch("bolsa_ajuste.serie", return_value=serie):
            livro = ca.historico_pelo_livro(movs)
        self.assertAlmostEqual(livro["por_mes"]["2025-02"]["fator"], 0.9 / (1 - 0.085), places=6)


if __name__ == "__main__":
    unittest.main()
