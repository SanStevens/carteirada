"""Testes do Simulador de Operações Virtuais, Stops no Mesmo Candle, Liquidez e CSV OHLCV — V3.0."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from db import init_db
from trading import (
    calcular_risco_operacao, enviar_ordem_virtual, avaliar_stops_no_candle,
    encerrar_operacao_virtual, resumo_conta_virtual,
)
from tecnica import importar_csv_ohlcv


class TestTradingV3(unittest.TestCase):
    def _tmp_db(self):
        fd, p = tempfile.mkstemp(prefix="v3_trd_", suffix=".db"); os.close(fd)
        init_db(db_path=p, popular_exemplos=False)
        self.addCleanup(lambda: [os.remove(p + s) for s in ("", "-wal", "-shm") if os.path.exists(p + s)])
        return p

    def test_calculadora_risco_ordens_liquidez_zero_e_stops_mesmo_candle(self):
        db = self._tmp_db()
        calc = calcular_risco_operacao(100000, 20.0, 19.0, 23.0, risco_max_pct=1.0)
        self.assertTrue(calc["ok"])
        self.assertEqual(calc["tamanho_posicao_qtd"], 1000)
        self.assertEqual(calc["relacao_risco_retorno"], 3.0)

        # Liquidez zero rejeita ordem
        rej = enviar_ordem_virtual("PETR4", "COMPRA", 100, 38.0, volume_disponivel_candle=0.0, db_path=db)
        self.assertFalse(rej["ok"])
        self.assertEqual(rej["status"], "REJEITADA_SEM_LIQUIDEZ")

        # Ordem valida + encerramento
        ok = enviar_ordem_virtual("PETR4", "COMPRA", 100, 38.0, stop_loss=36.0, stop_gain=42.0, db_path=db)
        self.assertTrue(ok["ok"])
        enc = encerrar_operacao_virtual(ok["id"], 41.0, db_path=db)
        self.assertTrue(enc["ok"])
        self.assertGreater(enc["resultado_realizado"], 200.0)
        self.assertTrue(resumo_conta_virtual(db_path=db)["simulacao_apenas"])

        # Stops atingidos no mesmo candle -> regra conservadora escolhe STOP_LOSS
        st = avaliar_stops_no_candle({"lado": "COMPRA", "stop_loss": 36.0, "stop_gain": 42.0}, {"h": 43.0, "l": 35.0, "c": 40.0})
        self.assertTrue(st["acionado"])
        self.assertEqual(st["motivo"], "STOP_LOSS_MESMO_CANDLE_CONSERVADOR")

        # Importacao CSV OHLCV
        csv_txt = "data,abertura,maxima,minima,fechamento,volume\n2025-01-02,10,11,9.5,10.5,5000\n"
        imp = importar_csv_ohlcv("CSV3", csv_txt, db_path=db)
        self.assertTrue(imp["ok"])
        self.assertEqual(imp["importados"], 1)
