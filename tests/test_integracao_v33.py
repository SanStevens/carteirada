"""Testes de aceitação independentes. Copie para tests/ e execute
python3 tests/test_integracao_v33.py na raiz da V3.3. Usam SQLite temporário
e HTTP em loopback. Nenhuma credencial ou entrega real é necessária.
"""
import os,sys,tempfile,threading,unittest,json,http.client
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
root = Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/'src')]
import app, db, metas, alertas, notificacoes, backtest, tecnica, rotinas
from regras_motor import enriquecer_contexto_candles

def regra(campo,op,valor):
    return {'op':'E','filhos':[dict(campo=campo,operador=op,valor=valor)]}

class Integracao(unittest.TestCase):
    def setUp(self):
        pasta=tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.p=str(Path(pasta.name)/'temp.db')
        env=patch.dict(os.environ,{'CARTEIRADA_DB_PATH':self.p})
        env.start()
        self.addCleanup(env.stop)
        db.init_db(db_path=self.p,popular_exemplos=False)
        with db.conectar(self.p) as c:
            for i in range(30):
                dia=str(date(2023,1,2)+timedelta(days=i))
                c.execute("INSERT INTO precos_historicos(ticker,data,abertura,maxima,minima,fechamento,volume,atualizado_em) VALUES ('TEST3',?,100,100,100,100,1000,?)",(dia,dia))

    def post(self,rota,body):
        with app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as s:
            t=threading.Thread(target=s.handle_request,daemon=True)
            t.start()
            h=http.client.HTTPConnection('127.0.0.1',s.server_port,timeout=5)
            try:
                h.request('POST','/api/'+rota,json.dumps(body),{'Content-Type':'application/json'})
                r=h.getresponse()
                dados=json.loads(r.read())
                self.assertEqual(r.status,200,dados)
                return dados
            finally:
                h.close()
                t.join(1)

    def test_alerta_fundamentalista_smtp(self):
        with db.conectar(self.p) as c:
            c.execute("INSERT INTO fundamentos(ticker,pl,atualizado_em) VALUES ('TEST3',5,'2026-01-01')")
        alertas.criar_regra_alerta('fundamento',ticker='TEST3',parametros={'pl_max':10},
            canal='app+smtp',destino='teste@example.invalid',db_path=self.p)
        self.assertEqual(alertas.avaliar_alertas(db_path=self.p)['novos_disparos'],1)
        self.assertEqual(len(notificacoes.listar_fila_notificacoes(db_path=self.p)),1)

    def test_ciclo_de_entrega_sem_clique(self):
        # Se for criado um worker separado, executar o ciclo dele aqui também.
        alertas.criar_regra_alerta('regra_visual',ticker='TEST3',regra_visual=regra('fechamento','>',90),
            canal='app+smtp',destino='teste@example.invalid',db_path=self.p)
        notificacoes.salvar_config_canal('smtp',{'host':'127.0.0.1','porta':1,'remetente':'teste@example.invalid'},
            habilitado=True,usar_keychain=False,db_path=self.p)
        with patch.object(notificacoes,'enviar_email_smtp',return_value={'ok':True,'status_envio':'aceito_provedor'}) as envio:
            ag=rotinas.GerenciadorRotinas()
            ag._despachar('alertas')
            for nome in rotinas.FREQUENCIAS_PADRAO_SEG:
                if any(k in nome for k in ('notific','fila','envio')):
                    ag._despachar(nome)
            fila=notificacoes.listar_fila_notificacoes(db_path=self.p)
            self.assertEqual(len(fila),1)
            self.assertEqual(envio.call_count,1, 'Fila após ciclo: '+fila[0]['status'])

    def test_regra_historica_sem_fundamento_futuro(self):
        b={'ticker':'TEST3','regra_ast':regra('pl','<',10)}
        antes=self.post('regras/simular',b)
        with db.conectar(self.p) as c:
            c.execute("INSERT INTO fundamentos(ticker,pl,atualizado_em) VALUES ('TEST3',5,'2026-01-01')")
        depois=self.post('regras/simular',b)
        self.assertEqual(depois['total_sinais'],antes['total_sinais'])

    def test_dfp_sem_data_publicacao(self):
        with db.conectar(self.p) as c:
            c.execute("INSERT INTO demonstracoes(ticker,periodo,tipo_periodo,data_referencia,receita,lucro_liquido,atualizado_em) VALUES ('TEST3','2023','anual','2023-12-31',100,20,'2024-04-15')")
        m=backtest._carregar_fundamentos_point_in_time('TEST3','2024-01-01',db_path=self.p)
        self.assertIsNone(m.get('lucro_liquido'))

    def test_timeframe_da_regra(self):
        csv='timestamp,abertura,maxima,minima,fechamento,volume\n'+''.join(
            f'2023-01-31 10:{i:02}:00,120,120,120,120,1000\n' for i in range(30))
        r=tecnica.importar_csv_ohlcv('TEST3',csv,timeframe='1m',db_path=self.p)
        self.assertTrue(r['ok'])
        b={'ticker':'TEST3','regra_ast':regra('fechamento','>',110)}
        self.assertFalse(self.post('regras/avaliar',dict(b,timeframe='1D'))['aprovado'])
        self.assertTrue(self.post('regras/avaliar',dict(b,timeframe='1m'))['aprovado'])

    def test_volume_sem_20_anteriores(self):
        candles=[dict(t=str(i),o=10,h=10,l=10,c=10,v=100 if i<5 else 300) for i in range(6)]
        self.assertIsNone(enriquecer_contexto_candles(candles)['atual']['volume_relativo_20'])

    def test_meta_taxa_negativa(self):
        r=metas.meses_para_meta(0,1000,-12,10000)
        self.assertEqual(r['meses'],11)

    def test_horas_ausentes_nao_significam_empate(self):
        r=metas.simular_horas_operacionais(0,retorno_carteira_anual_pct=14,retorno_benchmark_anual_pct=11)
        self.assertGreater(r['excesso_reais'],0)
        self.assertNotIn('empatado',r['interpretacao'].lower())

if __name__=='__main__':
    unittest.main(verbosity=2)
