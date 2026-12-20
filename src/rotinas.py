"""Agendador Local Seguro & Bootstrap Automático de Primeira Execução — Carteirada V2.2.

Executa apenas enquanto o aplicativo estiver aberto (nunca cria daemons/serviços
permanentes no sistema operacional):
- Bootstrap automático em segundo plano na primeira inicialização (mantendo a UI utilizável),
  com progresso real por etapa, contagem de registros, erros e retomada manual.
- Política centralizada de histórico (retroativa 10y -> incremental 1mo).
- Integração efetiva de CVM DFP (últimos 5 exercícios publicados).
- Controle de concorrência, cancelamento seguro, log em SQLite e modo offline.
"""
import threading
import time
from datetime import datetime, timezone, timedelta
from db import conectar, agora_iso

BRT = timezone(timedelta(hours=-3))

FREQUENCIAS_PADRAO_SEG = {
    "cotacoes_cripto": 20,      # 20 s, só cripto (Binance em tempo real, grava só o que mudou)
    "cotacoes_pregao": 60,      # 1 min, só com a bolsa aberta (preço da B3 para a carteira)
    "cambio_macro": 600,        # 10 min
    "cotacoes_b3": 180,         # 3 min: todas as cotações (ações, exterior, cripto) + foto do patrimônio
    "noticias": 900,            # 15 min
    "alertas": 60,
    "fila_envio": 10,
    "memoria_mercado": 3600 * 6,# 6 horas (catalogo B3 completo + snapshots + rankings + descobertas)
    "proventos": 3600 * 12,     # 12 horas
    "fundamentos": 3600 * 6,    # 6 horas (inclui CVM DFP)
    "historicos": 3600 * 12,    # 12 horas (politica incremental)
    "opcoes": 3600,             # 1 hora: cadeia de opções e posição em aberto da B3 (busca só o pregão que falta)
    "tesouro": 3600 * 3,        # 3 horas: preço de resgate do Tesouro Direto (só baixa se o arquivo mudou e se há Tesouro na carteira)
    "balancos_cvm": 3600 * 12,  # 12 horas: DFP + ITR oficiais de todas as listadas (só relê se a CVM mudou o arquivo)
}


class GerenciadorRotinas:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._locks: dict[str, threading.Lock] = {k: threading.Lock() for k in FREQUENCIAS_PADRAO_SEG}
        self._bootstrap_lock = threading.Lock()
        self._estado: dict[str, dict] = {
            k: {
                "processo": k,
                "intervalo_seg": v,
                "status": "aguardando",
                "ultima_ok": "",
                "ultima_erro": "",
                "proxima_em": "",
                "rodando": False,
            }
            for k, v in FREQUENCIAS_PADRAO_SEG.items()
        }
        self._bootstrap: dict = {
            "status": "aguardando",
            "etapa_atual": "",
            "progresso_pct": 0,
            "iniciado_em": "",
            "concluido_em": "",
            "retomavel": True,
            "etapas": [],
            "erros": [],
            "cobertura_resumo": {},
        }
        self._thread: threading.Thread | None = None
        self.modo_offline = False

    def iniciar(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="carteirada-rotinas", daemon=True)
        self._thread.start()
        threading.Thread(target=self._loop_alertas, name="carteirada-alertas", daemon=True).start()
        threading.Thread(target=self._loop_precos, name="carteirada-precos", daemon=True).start()
        threading.Thread(target=self._catalogo_primeira_abertura, name="carteirada-catalogo", daemon=True).start()

    def _catalogo_primeira_abertura(self):
        """Instalação nova: a bolsa inteira (catálogo, preços, descobertas do Radar) entra junto com o bootstrap,
        não depois dele — a tela Mercado não fica vazia esperando o histórico da carteira."""
        time.sleep(5)
        if self.modo_offline:
            return
        try:
            with conectar() as conn:
                vazio = conn.execute("SELECT COUNT(*) FROM mercado_ativos").fetchone()[0] == 0
            if vazio:
                self.executar_processo("memoria_mercado")
        except Exception:
            pass

    # preços têm fila própria: uma rotina longa (catálogo do mercado, históricos) nunca segura a cotação
    PRECOS = ("cotacoes_cripto", "cotacoes_pregao")

    def _loop_precos(self):
        proximos = {k: 0.0 for k in self.PRECOS}
        while not self._stop.is_set():
            if not self.modo_offline:
                for nome in self.PRECOS:
                    if time.monotonic() >= proximos[nome]:
                        self.executar_processo(nome)
                        proximos[nome] = time.monotonic() + self._estado[nome]["intervalo_seg"]
            self._stop.wait(2.0)

    def _loop_alertas(self):
        proximo = 0
        while not self._stop.is_set():
            if not self.modo_offline:
                if time.monotonic() >= proximo:
                    self.executar_processo("alertas")
                    proximo = time.monotonic()+self._estado["alertas"]["intervalo_seg"]
                self.executar_processo("fila_envio")
            self._stop.wait(10)

    def parar(self) -> None:
        self._stop.set()

    def bootstrap_publico(self) -> dict:
        return dict(self._bootstrap)

    def status_publico(self) -> dict:
        return {
            "ativo": bool(self._thread and self._thread.is_alive() and not self._stop.is_set()),
            "modo_offline": self.modo_offline,
            "bootstrap": self.bootstrap_publico(),
            "processos": dict(self._estado),
        }

    def precisa_bootstrap(self) -> bool:
        try:
            with conectar() as conn:
                n_ph = conn.execute("SELECT COUNT(*) FROM precos_historicos").fetchone()[0]
                n_mh = conn.execute("SELECT COUNT(*) FROM macro_historico").fetchone()[0]
                n_dm = conn.execute("SELECT COUNT(*) FROM demonstracoes WHERE tipo_periodo = 'anual'").fetchone()[0]
                # preparação interrompida (computador desligado, Ctrl+C): retoma; as etapas são incrementais
                marca = conn.execute("SELECT valor FROM config WHERE chave = 'bootstrap_estado'").fetchone()
            return n_ph < 500 or n_mh < 500 or n_dm == 0 or (marca is not None and marca[0] == "executando")
        except Exception:
            return True

    @staticmethod
    def _marcar_bootstrap(valor: str) -> None:
        try:
            with conectar() as conn:
                conn.execute("INSERT INTO config (chave, valor) VALUES ('bootstrap_estado', ?) "
                             "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor", (valor,))
        except Exception:
            pass

    def executar_bootstrap(self) -> dict:
        """Executa a rotina completa de preparação de dados em segundo plano com progresso por etapa."""
        if self.modo_offline:
            self._bootstrap["status"] = "offline"
            return self.bootstrap_publico()
        if not self._bootstrap_lock.acquire(blocking=False):
            return self.bootstrap_publico()

        etapas_def = [
            ("banco_identidade", "Inicializar banco, migrações e identificar ativos"),
            ("cotacoes_macro", "Coletar cotações atuais, câmbio e macro BCB"),
            ("historicos_ativos", "Coletar históricos individuais (até 10 anos / incremental)"),
            ("macro_historico", "Coletar séries macroeconômicas históricas (BCB SGS + mercado)"),
            ("demonstracoes_cvm", "Coletar demonstrações financeiras e CVM DFP (últimos 5 exercícios)"),
            ("sensibilidades_crises", "Processar sensibilidades OLS, quantitativo e crises"),
            ("noticias_snapshot", "Atualizar radar contextual de notícias e registrar cobertura"),
        ]
        self._bootstrap = {
            "status": "executando",
            "etapa_atual": etapas_def[0][1],
            "progresso_pct": 0,
            "iniciado_em": agora_iso(),
            "concluido_em": "",
            "retomavel": True,
            "etapas": [
                {"id": eid, "nome": enm, "status": "pendente", "registros": 0, "erro": ""}
                for eid, enm in etapas_def
            ],
            "erros": [],
            "cobertura_resumo": {},
        }

        try:
            from db import init_db
            from coletor import atualizar_cotacoes, atualizar_macro, atualizar_noticias
            from dados import (
                coletar_historico_ativo_politica,
                atualizar_macro_historico_completo,
            )
            from fundamentos import atualizar_fundamentos
            from lobos import consolidar_carteira
            from sensibilidade import estimar_sensibilidade_ativo
            from crises import simular_crises_historicas

            total_et = len(etapas_def)
            self._marcar_bootstrap("executando")

            def _rodar_etapa(idx: int, fn):
                if self._stop.is_set():
                    return
                et = self._bootstrap["etapas"][idx]
                et["status"] = "executando"
                self._bootstrap["etapa_atual"] = et["nome"]
                try:
                    regs = fn()
                    et["status"] = "ok"
                    et["registros"] = int(regs or 0)
                except Exception as e:
                    et["status"] = "erro"
                    et["erro"] = str(e)[:220]
                    self._bootstrap["erros"].append(f"{et['id']}: {et['erro']}")
                self._dado_novo()
                self._bootstrap["progresso_pct"] = int(round(((idx + 1) / total_et) * 100))

            # 1) Banco e identidade
            def _e1():
                init_db()
                c = consolidar_carteira()
                return len(c["itens"])

            # 2) Cotacoes e macro atual
            def _e2():
                c = atualizar_cotacoes()
                m = atualizar_macro()
                return int(c.get("atualizados") or 0) + int(m.get("macro_atualizados") or 0)

            # 3) Historicos individuais (politica centralizada 10y/incremental)
            def _e3():
                with conectar() as conn:
                    ativos = conn.execute("SELECT DISTINCT ticker, classe FROM ativos WHERE classe != 'renda_fixa'").fetchall()
                tot = 0
                for a in ativos:
                    r = coletar_historico_ativo_politica(a["ticker"], classe=a["classe"])
                    tot += int(r.get("pontos") or 0)
                return tot

            # 4) Macro historico completo (BCB SGS + Yahoo 10y)
            def _e4():
                r = atualizar_macro_historico_completo(ano_inicio=2015, range_yahoo="10y")
                return sum(int(v or 0) for v in (r.get("macro_historico_series") or {}).values())

            # 5) Fundamentos + Demonstracoes + CVM DFP dinamico (ultimos 5 anos)
            def _e5():
                r = atualizar_fundamentos()
                with conectar() as conn:
                    return conn.execute("SELECT COUNT(*) FROM demonstracoes").fetchone()[0]

            # 6) Sensibilidades + Quantitativo + Crises
            def _e6():
                with conectar() as conn:
                    ativos = conn.execute("SELECT DISTINCT ticker FROM ativos WHERE classe != 'renda_fixa'").fetchall()
                ok_s = 0
                for a in ativos:
                    res = estimar_sensibilidade_ativo(a["ticker"])
                    if res.get("status") == "CALCULADO":
                        ok_s += 1
                cr = simular_crises_historicas()
                return ok_s + int(cr.get("total_crises") or 0)

            # 7) Noticias + snapshot + resumo de cobertura
            def _e7():
                n = atualizar_noticias()
                consolidar_carteira(salvar_snapshot=True)
                with conectar() as conn:
                    self._bootstrap["cobertura_resumo"] = {
                        "precos_historicos": conn.execute("SELECT COUNT(*) FROM precos_historicos").fetchone()[0],
                        "macro_historico": conn.execute("SELECT COUNT(*) FROM macro_historico").fetchone()[0],
                        "demonstracoes_anuais": conn.execute("SELECT COUNT(*) FROM demonstracoes WHERE tipo_periodo = 'anual'").fetchone()[0],
                        "noticias": conn.execute("SELECT COUNT(*) FROM noticias").fetchone()[0],
                    }
                return int(n.get("noticias_novas") or 0)

            for idx, fn in enumerate((_e1, _e2, _e3, _e4, _e5, _e6, _e7)):
                _rodar_etapa(idx, fn)

            if not self._stop.is_set():
                self._marcar_bootstrap("concluido")
            self._bootstrap["status"] = "concluido_com_avisos" if self._bootstrap["erros"] else "concluido"
            self._bootstrap["concluido_em"] = agora_iso()
            self._bootstrap["etapa_atual"] = "Preparação concluída"
        finally:
            self._bootstrap_lock.release()
        return self.bootstrap_publico()

    def executar_processo(self, nome: str) -> dict:
        if nome == "bootstrap":
            threading.Thread(target=self.executar_bootstrap, daemon=True).start()
            return {"ok": True, "processo": "bootstrap", "status": "iniciado"}
        if self.modo_offline:
            return {"ok": False, "status": "offline", "processo": nome}
        lock = self._locks.setdefault(nome, threading.Lock())
        if not lock.acquire(blocking=False):
            return {"ok": False, "status": "ja_em_execucao", "processo": nome}

        t0 = time.time()
        inicio = agora_iso()
        st = self._estado.setdefault(nome, {"processo": nome, "intervalo_seg": 900})
        st["rodando"] = True
        st["status"] = "executando"
        erro_txt = ""
        detalhe_txt = ""
        try:
            res = self._despachar(nome)
            detalhe_txt = str(res)[:300]
            st["status"] = "ok"
            st["ultima_ok"] = agora_iso()
            ok = True
        except Exception as e:
            erro_txt = str(e)[:300]
            st["status"] = "erro"
            st["ultima_erro"] = erro_txt
            ok = False
        finally:
            dur_ms = int((time.time() - t0) * 1000)
            fim = agora_iso()
            st["rodando"] = False
            prox_dt = datetime.now(BRT) + timedelta(seconds=st.get("intervalo_seg", 900))
            st["proxima_em"] = prox_dt.strftime("%Y-%m-%d %H:%M:%S")
            try:
                with conectar() as conn:
                    conn.execute(
                        """
                        INSERT INTO rotinas_log (processo, status, inicio_em, fim_em, duracao_ms, detalhe, erro)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (nome, "ok" if ok else "erro", inicio, fim, dur_ms, detalhe_txt, erro_txt),
                    )
                    # guarda as 30 últimas de CADA rotina: as que rodam a cada 10 s não apagam mais o erro das de 6 horas
                    conn.execute(
                        "DELETE FROM rotinas_log WHERE processo = ? AND id NOT IN "
                        "(SELECT id FROM rotinas_log WHERE processo = ? ORDER BY id DESC LIMIT 30)", (nome, nome)
                    )
            except Exception:
                pass
            lock.release()
        if ok and nome not in self.SEM_AVISO:
            self._dado_novo()
        return {"ok": ok, "processo": nome, "duracao_ms": dur_ms, "erro": erro_txt}

    # preço, alertas e fila: a tela já percebe sozinha (a cotação gravada muda o pulso e o prazo dela é de 15 s)
    SEM_AVISO = ("cotacoes_cripto", "cotacoes_pregao", "cotacoes_b3", "alertas", "fila_envio")

    @staticmethod
    def _dado_novo() -> None:
        """Uma etapa trouxe dado (histórico, balanço, proventos): as telas guardadas refazem a conta na próxima leitura."""
        try:
            import vivo
            vivo.envelhecer()
        except Exception:
            pass

    def _despachar(self, nome: str) -> dict:
        from coletor import atualizar_cotacoes, atualizar_macro, atualizar_noticias
        from fundamentos import atualizar_fundamentos
        from dados import atualizar_historicos_carteira_e_fatores
        from lobos import consolidar_carteira

        if nome == "cotacoes_pregao":
            from coletor import atualizar_cotacoes_pregao
            return atualizar_cotacoes_pregao()
        if nome == "cotacoes_cripto":
            from coletor import atualizar_cotacoes_cripto
            return atualizar_cotacoes_cripto()
        if nome == "cotacoes_b3":
            res = atualizar_cotacoes()
            consolidar_carteira(salvar_snapshot=True)
            return res
        if nome == "cambio_macro":
            return atualizar_macro()
        if nome == "noticias":
            return atualizar_noticias()
        if nome == "fundamentos":
            return atualizar_fundamentos()
        if nome == "historicos":
            return atualizar_historicos_carteira_e_fatores(range_str="10y")
        if nome == "memoria_mercado":
            from memoria_mercado import sincronizar_memoria_mercado, expandir_historico_mercado_lote
            from radar_inteligente import processar_descobertas_radar
            from alertas import avaliar_alertas
            res_m = sincronizar_memoria_mercado()
            if res_m.get("ok"):
                try:   # instalação nova: com o catálogo na mão, o ETF que entrou como Ação ganha a classe ETFs
                    from classes_carteira import reclassificar_etfs
                    reclassificar_etfs()
                except Exception:
                    pass
            res_h = expandir_historico_mercado_lote(lote=8) if res_m.get("ok") else {}
            res_r = processar_descobertas_radar() if res_m.get("ok") else {}
            res_a = avaliar_alertas() if res_m.get("ok") else {}
            return {
                "ativos_b3": res_m.get("total_ativos", 0),
                "novos_ativos": res_m.get("novos_ativos", 0),
                "historicos_expandidos": res_h.get("coletados", 0),
                "descobertas": res_r.get("total_descobertas", 0),
                "alertas": res_a.get("novos_disparos", 0),
            }
        if nome == "opcoes":
            from opcoes import sincronizar
            return sincronizar()
        if nome == "balancos_cvm":
            from demonstracoes import sincronizar_balancos_mercado
            return sincronizar_balancos_mercado()
        if nome == "tesouro":
            from tesouro import sincronizar as sincronizar_tesouro
            return sincronizar_tesouro()
        if nome == "proventos":
            from dividendos import sincronizar_proventos_de_eventos
            return {"proventos_sincronizados": sincronizar_proventos_de_eventos()}
        if nome == "fila_envio":
            from notificacoes import processar_fila_notificacoes
            return processar_fila_notificacoes()
        if nome == "alertas":
            from alertas import avaliar_alertas
            return avaliar_alertas()
        return {"ignorado": nome}

    def _loop(self) -> None:
        # Primeira inicializacao: dispara bootstrap completo se o banco ainda nao estiver populado
        if self.precisa_bootstrap():
            self.executar_bootstrap()
        else:
            self._bootstrap["status"] = "concluido"
            self._bootstrap["progresso_pct"] = 100
            self._bootstrap["etapa_atual"] = "Base local pronta"

        # Se a memoria de mercado B3 estiver vazia, sincroniza automaticamente em segundo plano
        if not self.modo_offline:
            try:
                with conectar() as conn:
                    cnt_ma = conn.execute("SELECT COUNT(*) FROM mercado_ativos").fetchone()[0]
                if cnt_ma == 0:
                    self.executar_processo("memoria_mercado")
            except Exception:
                pass

        proximos = {k: time.time() + v for k, v in FREQUENCIAS_PADRAO_SEG.items() if k not in ("alertas", "fila_envio", *self.PRECOS)}
        proximos["balancos_cvm"] = time.time() + 180   # 3 min depois de abrir (incremental: sem mudança na CVM, sai na hora)
        # opções: logo depois de abrir (busca só o pregão que falta). Antes a primeira busca era 1 hora depois, e quem
        # abria a tela de Opções numa instalação nova ficava esperando o download de 5 pregões dentro do clique.
        proximos["opcoes"] = time.time() + 20
        proximos["tesouro"] = time.time() + 30   # o patrimônio com Tesouro a mercado logo na abertura
        while not self._stop.is_set():
            agora = time.time()
            for nome, prox in list(proximos.items()):
                if self._stop.is_set():
                    break
                if agora >= prox:
                    self.executar_processo(nome)
                    proximos[nome] = time.time() + self._estado[nome]["intervalo_seg"]
            self._stop.wait(5.0)


ROTINAS = GerenciadorRotinas()
