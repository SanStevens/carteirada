"""Copie para tests/ e rode python3 tests/test_radar_v32_regressao.py na raiz do Carteirada.
Casos sintéticos de aceitação. Nenhuma chamada de rede ou uso do banco pessoal.
Os testes falham na V3.2 enquanto persistirem os problemas reproduzidos.
"""
import sys, tempfile, unittest
from pathlib import Path
from datetime import date, timedelta
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from db import init_db, conectar
from memoria_mercado import sincronizar_memoria_mercado, toggle_favorito
from radar_inteligente import processar_descobertas_radar, consultar_radar_inteligente, comparar_concorrentes, novidades_desde
from dividendos import registrar_provento, detectar_dividend_trap

def ativo(ticker, dy, **kwargs):
    return dict(name=ticker, description=ticker, type='stock', subtype='common',
                sector='Energy Minerals', industry='Integrated Oil', close=100,
                volume=100000, dividend_yield_recent=dy, **kwargs)

class Radar(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.db = str(Path(pasta.name)/'teste.db')
        init_db(db_path=self.db, popular_exemplos=False)

    def rodar(self, ativos):
        sincronizar_memoria_mercado(registros_override=ativos, db_path=self.db)
        return processar_descobertas_radar(db_path=self.db)

    def test_favorito_fora_dos_60(self):
        ativos = [ativo('AB'+chr(65+i//26)+chr(65+i%26)+'3', 10+i/100) for i in range(99)]
        ativos.append(ativo('ZZZZ3', 8))
        toggle_favorito('ZZZZ3', db_path=self.db)
        r = self.rodar(ativos)
        self.assertEqual(r['contagens']['dividendos'], 100)
        mercado = consultar_radar_inteligente('dividendos', db_path=self.db)
        favoritos = consultar_radar_inteligente('dividendos', 'favoritos', db_path=self.db)
        print('Gerados, consultáveis e favoritos:', 100, mercado['total'], favoritos['total'])
        self.assertEqual([x['ticker'] for x in favoritos['itens']], ['ZZZZ3'])

    def test_sinal_expirado(self):
        self.assertEqual(self.rodar([ativo('TEST3',10)])['total_descobertas'],1)
        self.assertEqual(self.rodar([ativo('TEST3',2)])['total_descobertas'],0)
        self.assertEqual(consultar_radar_inteligente('dividendos', db_path=self.db)['total'],0)

    def test_mesmo_emissor(self):
        self.rodar([ativo(t,8) for t in ['PETR3','PETR4','PRIO3']])
        r = comparar_concorrentes('PETR4',db_path=self.db)
        pares = [x['ticker'] for x in r['concorrentes']]
        self.assertIn('PRIO3',pares)
        self.assertNotIn('PETR3',pares)

    def test_extraordinario_antigo(self):
        self.rodar([ativo('TEST3',12)])
        for dias,valor,tipo in [(800,1,'distribuicao_extraordinaria'),(45,12,'dividendo')]:
            dt = (date.today()-timedelta(days=dias)).isoformat()
            registrar_provento('TEST3',tipo,valor,data_ex=dt,data_pagamento=dt,status='PAGO',db_path=self.db)
        r = detectar_dividend_trap('TEST3',db_path=self.db)
        self.assertEqual(r['dy_recorrente_estimado'],12)

    def test_extraordinario_proporcional(self):
        self.rodar([ativo('TEST3',12)])
        for dias,valor,tipo in [(80,10,'distribuicao_extraordinaria'),(45,2,'dividendo')]:
            dt = (date.today()-timedelta(days=dias)).isoformat()
            registrar_provento('TEST3',tipo,valor,data_ex=dt,data_pagamento=dt,status='PAGO',db_path=self.db)
        r = detectar_dividend_trap('TEST3',db_path=self.db)
        self.assertEqual(r['dy_recorrente_estimado'],2)

    def test_alta_abaixo_da_mediana(self):
        r = self.rodar([ativo(t,0,**{'Perf.Y':p}) for t,p in [('TEST3',5),('ABCD3',40),('EFGH3',45)]])
        for s in r['descobertas']['atipicos']:
            if s['ticker']=='TEST3':
                self.assertNotIn('Caiu',s['contexto']['o_que_aconteceu'])

    def test_ultima_visita_sem_mudanca(self):
        self.rodar([ativo('TEST3',10)])
        for _ in range(2):
            consultar_radar_inteligente(registrar_visita=True,db_path=self.db)
        self.assertEqual(novidades_desde(db_path=self.db)['resumo']['novos_sinais'],0)

if __name__ == '__main__':
    unittest.main(verbosity=2)
