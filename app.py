#!/usr/bin/env python3
"""Carteirada V3.0 — plataforma local open-source de carteira, dividendos, estratégias, técnica, backtesting e crises."""
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE_DIR, "src")
STATIC_DIR = os.path.join(BASE_DIR, "static")
_VERSAO_CACHE = {"chave": None, "versao": ""}


_GUARDADOS: dict = {}
_GUARDADOS_LOCK = threading.Lock()


def _guardado(nome: str, chave, calcular):
    """Resultado pesado guardado enquanto a chave (carteira + dia) não muda."""
    with _GUARDADOS_LOCK:
        g = _GUARDADOS.get(nome)
        if g and g[0] == chave:
            return g[1]
    valor = calcular()
    with _GUARDADOS_LOCK:
        _GUARDADOS[nome] = (chave, valor)
    return valor


def assinatura_dos_historicos(tickers) -> tuple:
    """Muda quando chega histórico de preço (de um papel da carteira, do Ibovespa, do dólar), série do Banco
    Central, foto do patrimônio de um dia novo ou movimentação.

    O gráfico do início e as crises ficam guardados para não refazer a conta a cada pedido. Sem esta assinatura
    na chave, o que era calculado antes de o histórico chegar (instalação nova, ativo recém-cadastrado, fonte que
    demorou) valia o dia inteiro: "cobertura parcial" e ativos "sem histórico" com o histórico já no banco."""
    tks = sorted({str(t).upper() for t in tickers if t} | {"IBOV", "USDBRL"})
    series = []
    with conectar() as conn:
        for i in range(0, len(tks), 400):
            lote = tks[i:i + 400]
            series += [tuple(r) for r in conn.execute(
                f"SELECT ticker, COUNT(*), MAX(data) FROM precos_historicos WHERE ticker IN ({','.join('?' * len(lote))}) GROUP BY ticker",
                lote)]
        macro = tuple(conn.execute("SELECT COUNT(*), MAX(data) FROM macro_historico").fetchone())
        fotos = tuple(conn.execute("SELECT COUNT(*), MAX(data) FROM snapshots_patrimonio").fetchone())
        movs = conn.execute("SELECT COUNT(*) FROM movimentacoes").fetchone()[0]
    return (tuple(sorted(series)), macro, fotos, movs)


def versao_app() -> str:
    """Impressão digital dos arquivos da tela. Muda quando o app é atualizado: a página aberta percebe e se recarrega."""
    import hashlib
    arqs = []
    for raiz, _, nomes in os.walk(STATIC_DIR):
        for n in sorted(nomes):
            if n.endswith((".js", ".css", ".html")):
                c = os.path.join(raiz, n)
                st = os.stat(c)
                arqs.append((c, st.st_mtime_ns, st.st_size))
    chave = tuple(sorted(arqs))
    if chave != _VERSAO_CACHE["chave"]:
        h = hashlib.sha1()
        for c, _, _ in chave:
            with open(c, "rb") as f:
                h.update(f.read())
        _VERSAO_CACHE.update(chave=chave, versao=h.hexdigest()[:12])
    return _VERSAO_CACHE["versao"]
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import rede  # noqa: F401  (conexão que não empaca em endereço morto; vale para o processo inteiro)
from db import init_db, conectar, agora_iso, get_config, set_config, listar_configs_publicas
from coletor import atualizar_tudo, atualizar_cotacoes, buscar_candles
from dados import reconstruir_historico_patrimonio, coletar_historico_ativo_politica, carregar_serie_precos
from lobos import consolidar_carteira, lentes_lobos, calcular_graham
from lobos_v2 import cruzar_lentes_empresa
from cenarios import analisar_agora, simular_choque_economico, perguntar_ia
from fundamentos import listar_fundamentos_carteira, atualizar_fundamentos
from crises import simular_crises_historicas
from semelhanca import analisar_semelhanca_macro
from sensibilidade import estimar_sensibilidade_ativo
from documentos import analisar_documento, listar_documentos
from mercado import listar_mercado_b3
from rotinas import ROTINAS
from noticias_nlp import janela_temporal_noticia
# Modulos V3.0 / V3.1
from estrategias import listar_estrategias, identificar_estrategia_carteira, executar_estrategia
from carteiras import (
    criar_carteira, listar_carteiras, duplicar_carteira, excluir_carteira,
    exportar_carteira, importar_carteira, simular_rebalanceamento, comparar_carteiras,
)
from dividendos import (
    registrar_provento, cancelar_provento, sincronizar_proventos_de_eventos,
    dashboard_dividendos, calendario_proventos, radar_dividendos,
    atualizar_cache_radar_dividendos, detectar_dividend_trap, simular_reinvestimento,
    salvar_filtro_dividendos, listar_filtros_salvos, excluir_filtro_salvo,
    registrar_movimentacao, listar_movimentacoes, excluir_movimentacao, importar_movimentacoes_csv,
)
from tecnica import (
    TIMEFRAMES_INTRADIARIOS, agregar_timeframe, carregar_candles_intradiarios,
    converter_heikin_ashi, calcular_pacote_tecnico,
    importar_csv_ohlcv, salvar_estudo_grafico, listar_estudos_graficos, excluir_estudo_grafico,
)
from padroes import detectar_padroes, executar_radar_tecnico
from backtest import executar_backtest, comparar_estrategias, _carregar_meta_ativo
from trading import (
    calcular_risco_operacao, enviar_ordem_virtual, encerrar_operacao_virtual,
    resumo_conta_virtual, criar_sessao_replay, estado_replay, avancar_replay,
)
from alertas import (
    criar_regra_alerta, listar_regras_alertas, excluir_regra_alerta, avaliar_alertas,
    listar_alertas, marcar_alerta_lido,
)
# Modulos V3.2 (Memoria de Mercado + Radar Inteligente + Raio-X)
from memoria_mercado import (
    sincronizar_memoria_mercado, buscar_ativos_memoria,
    toggle_favorito, listar_favoritos, estatisticas_memoria_mercado,
)
from radar_inteligente import (
    processar_descobertas_radar, consultar_radar_inteligente,
    novidades_desde, comparar_concorrentes, raio_x_ativo_completo,
)
# Modulos V3.3 (Motor Unico de Regras, Notificacoes, Metas)
import vivo
from regras_motor import (
    serie_da_regra, dados_na_data,
    VERSAO_MOTOR_REGRAS, OPERADORES_COMPARACAO, CAMPOS_PERMITIDOS,
    validar_regra_ast, resumir_regra_ptbr, avaliar_regra,
    enriquecer_contexto_candles, simular_regra_historica, calcular_regua_candles,
    salvar_estrategia_visual, listar_estrategias_visuais, excluir_estrategia_visual,
    salvar_desenho_grafico, listar_desenhos_graficos, excluir_desenho_grafico,
)
from notificacoes import (
    salvar_config_canal, obter_config_canais, testar_conexao_smtp,
    enviar_email_teste, simular_envio_whatsapp, sanitizar_mensagem_externa,
    processar_fila_notificacoes, listar_fila_notificacoes,
)
from metas import simular_metas, simular_horas_operacionais
from ativo_historico import historico_ativo, estrategias_do_ativo, precos as precos_ativo
from bolsa_historica import SINCRONIZADOR as BOLSA
from ativo_crises import crises_do_ativo
from ativo_manchete import gerar_manchete
from pregao_ao_vivo import em_pregao as pregao_aberto_agora, resumo_para_fita, MONITOR as PREGAO, carregar_dia_historico, serializar_evento_sse, dias_salvos as pregao_dias_salvos
import queue as _queue
from datetime import date as _date, datetime

PORT = int(os.environ.get("PORT", "8765"))
LEGAIS = {"termos": {"titulo": "Termos de uso", "arquivo": "TERMOS.md"},
          "privacidade": {"titulo": "Política de privacidade", "arquivo": "PRIVACIDADE.md"}}
# Rede local (opcional): CARTEIRADA_REDE=<IP desta máquina na rede> deixa outros aparelhos da mesma rede abrirem o app.
# Sem a variável nada muda: só este computador acessa. O app não tem senha: com a rede aberta, quem estiver nela vê e altera tudo.
REDE_IP = os.environ.get("CARTEIRADA_REDE", "").strip()
HOSTS_ACEITOS = {"localhost", "127.0.0.1"} | ({REDE_IP} if REDE_IP else set())


class Servidor(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # aba fechada ou página recarregada no meio da resposta: não é erro do app, não polui o log
        erro = sys.exc_info()[1]
        if isinstance(erro, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError)):
            return
        super().handle_error(request, client_address)


# Pedágio: o Carteirada é de graça; o pedágio é seguir quem fez e conhecer onde os projetos ficam.
# Para trocar pelos seus dados, mexa só neste bloco. Perfil vazio = sem pedágio. O app não confere o follow: só abre o X.
PEDAGIO = {
    "x": os.environ.get("CARTEIRADA_PEDAGIO_X", "mongarde").strip().lstrip("@"),      # seu usuário no X, sem o @
    "korely": "https://korely.com.br",                                                # o que o autor vende; vazio esconde o botão
    # Cafezinho opcional por Pix; "chave" vazia esconde o cartão. Mudou o copia e cola? Rode: node ferramentas/qr_pix.mjs
    "pix": {"chave": "8501130a-4a48-4ff2-918f-2c0c57333622",
            "copia_e_cola": "00020126580014br.gov.bcb.pix01368501130a-4a48-4ff2-918f-2c0c573336225204000053039865802BR5916MATHEUS MONGARDE6006BRASIL62070503***63042DF7"},
    "vitrines": [
        {"titulo": "mamaevireidev.com.br", "url": "https://mamaevireidev.com.br", "frase": "Ranking público de ferramentas feitas por devs. Fez a sua? Cadastre de graça e seja encontrado.", "botao": "Cadastrar meu projeto"},
        {"titulo": "deidegraca.com.br", "url": "https://deidegraca.com.br", "frase": "Sistemas prontos, com código-fonte aberto. Estão soltos, pode levar.", "botao": "Ver os sistemas"},
    ],
}
PEDAGIO_X = PEDAGIO["x"]


class Handler(BaseHTTPRequestHandler):
    def parse_request(self):
        if not super().parse_request():
            return False
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        if host.split(":")[0] not in HOSTS_ACEITOS or (origin and origin != "http://"+host):
            self.send_error(403)
            return False
        return True

    def log_message(self, fmt, *args):
        return

    def _send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    @staticmethod
    def _precos_vivos(r: dict) -> dict:
        """Lista (Radar) com o preço único do app: o mais fresco entre as fontes, com horário e situação.
        Sem esperar a rede: entrega o melhor gravado e a busca dos papéis visíveis roda atrás."""
        try:
            from preco import preco_atual
            for it in (r.get("itens") or [])[:120]:
                pa = preco_atual(str(it.get("ticker") or ""))
                if pa:
                    velho = it.get("preco")
                    # índices que dependem do preço acompanham a cotação nova (LPA e provento por ação não mudam)
                    if velho and pa["preco"] and abs(pa["preco"] / velho - 1) > 1e-9:
                        f = pa["preco"] / velho
                        if it.get("pl") is not None:
                            it["pl"] = round(it["pl"] * f, 2)
                        if it.get("pvp") is not None:
                            it["pvp"] = round(it["pvp"] * f, 2)
                        if it.get("dy_pct") is not None:
                            it["dy_pct"] = round(it["dy_pct"] / f, 2)
                    it.update(preco=pa["preco"], preco_quando=pa["quando"], preco_fonte=pa["fonte"], status_preco=pa["status_preco"])
        except Exception:
            pass
        return r

    def _send_bytes(self, data: bytes, code=200):
        """JSON já pronto (camada viva): sem refazer o texto a cada pedido."""
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path, ctype):
        """Arquivos da tela sempre revalidados: depois de uma atualização, o navegador não pode ficar com o JS velho."""
        if not os.path.isfile(path):
            self.send_error(404)
            return
        # O navegador guarda o arquivo e só pergunta "mudou?": se não mudou, a resposta é um 304 sem corpo.
        st = os.stat(path)
        marca = f'"{int(st.st_mtime_ns):x}-{st.st_size:x}"'
        if self.headers.get("If-None-Match") == marca:
            self.send_response(304)
            self.send_header("ETag", marca)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("ETag", marca)
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _pregao_stream(self, qs):
        """Server-Sent Events: a tela recebe negócios novos sem recarregar."""
        tickers = [t for t in (qs.get("tickers", [""])[0] or "").upper().split(",") if t]
        if tickers:
            PREGAO.assistir(tickers)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        fila = PREGAO.inscrever()
        try:
            self.wfile.write(b"retry: 3000\n\n")
            self.wfile.write(serializar_evento_sse({"tipo": "conectado", "assistindo": sorted(PREGAO.assistindo), "em_pregao": pregao_aberto_agora(),
                                                    "versao_app": versao_app()}))
            self.wfile.flush()
            while True:
                try:
                    ev = fila.get(timeout=15)
                    self.wfile.write(serializar_evento_sse(ev))
                except _queue.Empty:
                    self.wfile.write(b": batimento\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            PREGAO.desinscrever(fila)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    # rotas pesadas: respondem na hora com a última versão e recalculam atrás (src/vivo.py)
    SO_LEITURA = set(['/api/ia/modelos', '/api/ia/testar', '/api/onboarding', '/api/dividendos/reinvestimento', '/api/simular-choque', '/api/backtest', '/api/carteiras/comparar', '/api/comparador', '/api/estrategias/executar', '/api/graham', '/api/ia', '/api/metas/simular', '/api/metas/horas', '/api/regras/avaliar', '/api/regras/simular', '/api/simular-choque', '/api/alertas/avaliar', '/api/notificacoes/smtp/testar-conexao', '/api/notificacoes/smtp/enviar-teste', '/api/notificacoes/whatsapp/simular', '/api/pregao/assistir', '/api/pregao/remover', '/api/replay/avancar', '/api/replay/criar', '/api/carteiras/rebalancear'])
    # Também não apagam o cache: ou só leem, ou gravam em tabela que nenhuma tela guardada usa, ou (lançamento pelo robô)
    # já avisam o cache sozinhas quando mudam a carteira (lancamentos._invalidar). Antes, cada mensagem que chegava no
    # WhatsApp, de qualquer conversa, e cada consulta de um robô faziam a próxima leitura da tela esperar a conta inteira.
    SO_LEITURA |= {"/api/widget/instalar", "/api/widget/remover", "/api/widget/extensao"}
    SO_LEITURA |= {"/api/whatsapp/recebida", "/api/bot/acao", "/mcp", "/api/robo/mensagem",
                   "/api/tecnica/regua", "/api/tecnica/estudos", "/api/desenhos", "/api/workspaces"}

    ROTAS_VIVAS = {
        "/api/agora": (lambda qs: analisar_agora(), 120, "agora"),
        "/api/crises": (lambda qs: simular_crises_historicas(), 3600, "crises"),
        "/api/carteira/avancada": (lambda qs: __import__("carteira_avancada").visao_avancada(), 30, "carteira-avancada"),
        "/api/dividendos/dashboard": (lambda qs: (sincronizar_proventos_de_eventos(), {"ok": True, **dashboard_dividendos()})[1], 300, "dividendos-dashboard"),
        "/api/historico": (lambda qs: (lambda per, cart: reconstruir_historico_patrimonio(cart["itens"], cart["macro"], periodo=per))(
            (qs.get("periodo") or ["3m"])[0], consolidar_carteira()), 60, None),
        "/api/bolsa/renda-carteira": (lambda qs: __import__("renda_carteira").renda_da_carteira(), 60, "renda-carteira"),
    }

    def _rota_viva(self, p, qs, parsed):
        r = self.ROTAS_VIVAS.get(p)
        if not r:
            return None
        fn, prazo, chave = r
        chave = chave or (p + "?" + "&".join(f"{k}={v[0]}" for k, v in sorted(qs.items())))
        return vivo.servir_json(chave, lambda: fn(qs), prazo)

    def _estado_pesado(self):
        cart = consolidar_carteira(salvar_snapshot=True)
        with conectar() as conn:
            # as 30 mais novas de cada seção (Brasil, Política, Mundo, Minha carteira): assim nenhum filtro fica vazio
            noticias = []
            for r in conn.execute(
                """
                SELECT id, titulo, link, fonte, publicado_em, publicado_ts, publicado_iso_brt,
                       categoria, ticker, temas, evento_tipo, direcao, novidade_score, entidades, imagem, resumo
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY categoria ORDER BY publicado_ts DESC, id DESC) AS pos FROM noticias
                ) WHERE pos <= 30
                ORDER BY publicado_ts DESC, id DESC
                """
            ).fetchall():
                d = dict(r)
                d["temas"] = json.loads(d["temas"] or "[]")
                d["entidades"] = json.loads(d["entidades"] or "{}")
                janela, _ = janela_temporal_noticia(int(d.get("publicado_ts") or 0))
                d["janela"] = janela
                noticias.append(d)
        chave_cart = (_date.today().isoformat(),
                      tuple(sorted((i.get("ticker"), i.get("quantidade"), i.get("preco_medio")) for i in cart["itens"])),
                      assinatura_dos_historicos(i.get("ticker") for i in cart["itens"]))
        historicos = _guardado("historicos", chave_cart, lambda: {
            per: reconstruir_historico_patrimonio(cart["itens"], cart["macro"], periodo=per)
            for per in ("1m", "3m", "6m", "1y")
        })
        # as crises dependem da carteira e dos históricos: antes a chave era só o dia, e um ativo novo só entrava amanhã
        crises_hoje = _guardado("crises", chave_cart, simular_crises_historicas)
        return {
            "versao": "3.0", "carteira": cart, "historicos": historicos, "noticias": noticias,
            "lobos": lentes_lobos(), "fundamentos": listar_fundamentos_carteira(), "crises": crises_hoje,
            "semelhanca": analisar_semelhanca_macro(), "documentos": listar_documentos(),
        }

    def do_GET(self):
        parsed = urlparse(self.path)
        p = parsed.path
        qs = parse_qs(parsed.query or "")

        if p == "/api/widget":   # o widget fora do navegador (Mac, Windows, Chrome): instalado? ligado?
            import widget_local
            return self._send_json(widget_local.estado())
        if p == "/api/instancia":
            self.send_response(200)
            self.end_headers()
            return self.wfile.write(b"Carteirada-local-corrigido")
        if p == "/" or p == "/index.html":
            return self._send_file(os.path.join(STATIC_DIR, "index.html"), "text/html; charset=utf-8")
        if p == "/style.css":
            return self._send_file(os.path.join(STATIC_DIR, "style.css"), "text/css; charset=utf-8")
        if p == "/app.js":
            return self._send_file(os.path.join(STATIC_DIR, "app.js"), "application/javascript; charset=utf-8")
        if p == "/terminal_chart.js":
            return self._send_file(os.path.join(STATIC_DIR, "terminal_chart.js"), "application/javascript; charset=utf-8")
        if p == "/fluido.js":
            return self._send_file(os.path.join(STATIC_DIR, "fluido.js"), "application/javascript; charset=utf-8")
        if p == "/panteao.js":
            return self._send_file(os.path.join(STATIC_DIR, "panteao.js"), "application/javascript; charset=utf-8")
        if re.fullmatch(r"/panteao/[a-z0-9_]+\.jpg", p):
            return self._send_file(os.path.join(STATIC_DIR, "panteao", p.rsplit("/", 1)[-1]), "image/jpeg")
        if re.fullmatch(r"/panteao/recorte/[a-z0-9_]+\.webp", p):  # estátua sem o fundo preto
            return self._send_file(os.path.join(STATIC_DIR, "panteao", "recorte", p.rsplit("/", 1)[-1]), "image/webp")
        if p.startswith("/api/logo/"):
            from src import logos
            svg = logos.logo(p.rsplit("/", 1)[-1])
            if not svg:
                self.send_response(404)
                self.send_header("Cache-Control", "max-age=86400")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "max-age=604800")
            self.send_header("Content-Length", str(len(svg)))
            self.end_headers()
            self.wfile.write(svg)
            return
        if p == "/imposto.js":
            return self._send_file(os.path.join(STATIC_DIR, "imposto.js"), "application/javascript; charset=utf-8")
        if p == "/avisos.js":
            return self._send_file(os.path.join(STATIC_DIR, "avisos.js"), "application/javascript; charset=utf-8")
        if p == "/pedagio-pix.svg":
            return self._send_file(os.path.join(STATIC_DIR, "pedagio-pix.svg"), "image/svg+xml")
        if p in ("/conexoes.js", "/boasvindas.js", "/widget.js"):
            return self._send_file(os.path.join(STATIC_DIR, p[1:]), "application/javascript; charset=utf-8")
        if p == "/opcoes.js":
            return self._send_file(os.path.join(STATIC_DIR, "opcoes.js"), "application/javascript; charset=utf-8")
        if p == "/carteira.js":
            return self._send_file(os.path.join(STATIC_DIR, "carteira.js"), "application/javascript; charset=utf-8")
        if p == "/renda.js":
            return self._send_file(os.path.join(STATIC_DIR, "renda.js"), "application/javascript; charset=utf-8")
        if p == "/sincronia.js":
            return self._send_file(os.path.join(STATIC_DIR, "sincronia.js"), "application/javascript; charset=utf-8")
        if p == "/ativo.js":
            return self._send_file(os.path.join(STATIC_DIR, "ativo.js"), "application/javascript; charset=utf-8")
        if p == "/pregao.js":
            return self._send_file(os.path.join(STATIC_DIR, "pregao.js"), "application/javascript; charset=utf-8")

        # ---- Pregão ao vivo (negócios públicos da B3) ----
        if p == "/api/versao":
            from pulso import pulso_dados
            return self._send_json({"ok": True, "versao": versao_app(), "dados": pulso_dados()})
        if p == "/api/pregao/stream":
            return self._pregao_stream(qs)
        if p == "/api/pregao/snapshot":
            ticker = (qs.get("ticker", [""])[0] or "").upper()
            if not ticker.isalnum():
                return self._send_json({"ok": False, "erro": "Informe um ticker válido."}, 400)
            minutos = int((qs.get("minutos", ["1"])[0] or "1"))
            from cripto_ao_vivo import eh_cripto
            if eh_cripto(ticker):
                from cripto_ao_vivo import snapshot as snapshot_cripto
                return self._send_json({"assistindo": sorted(PREGAO.assistindo), **snapshot_cripto(ticker, minutos)})
            dia_txt = qs.get("data", [""])[0]
            if dia_txt:
                try:
                    dia = _date.fromisoformat(dia_txt)
                except ValueError:
                    return self._send_json({"ok": False, "erro": "Data inválida."}, 400)
                if dia != PREGAO.estado(ticker).dia:
                    return self._send_json(carregar_dia_historico(ticker, dia))
            PREGAO.assistir([ticker])
            est = PREGAO.estado(ticker)
            if not est.negocios or est.fechamento_anterior is None or not est.arquivo:
                PREGAO.atualizar_ativo(ticker)  # espera a coleta em andamento, se houver
            return self._send_json({"ok": True, "assistindo": sorted(PREGAO.assistindo), **est.snapshot(minutos=minutos)})
        if p == "/api/pregao/resumos":
            tickers = [t.strip().upper() for t in (qs.get("tickers", [""])[0] or "").split(",") if t.strip().isalnum()][:12]
            PREGAO.assistir(tickers)  # o monitor passa a coletar e a mandar no "pulso"
            out = {}
            from cripto_ao_vivo import eh_cripto, resumo_para_fita as fita_cripto
            for t in tickers:
                try:
                    r = fita_cripto(t) if eh_cripto(t) else resumo_para_fita(t)
                except Exception:
                    r = None
                if r:
                    out[t] = r
            return self._send_json({"ok": True, "resumos": out, "em_pregao": pregao_aberto_agora()})
        if p == "/api/pregao/dias":
            ticker = (qs.get("ticker", [""])[0] or "").upper()
            return self._send_json({"ok": True, "ticker": ticker, "dias": pregao_dias_salvos(ticker) if ticker.isalnum() else []})

        rapida = self._rota_viva(p, qs, parsed)
        if rapida is not None:
            return self._send_bytes(rapida)

        if p == "/api/estado":
            return self._send_bytes(vivo.servir_json("estado", self._estado_pesado, 15, {
                "configs": listar_configs_publicas(),
                "sincronizacao": ROTINAS.status_publico(),
                "bootstrap": ROTINAS.bootstrap_publico(),
                "alertas_nao_lidos": len(listar_alertas(apenas_nao_lidos=True))}))
        if p == "/api/estado-direto":   # sem a camada viva: para conferir o cálculo na hora
            return self._send_json({**self._estado_pesado(), "configs": listar_configs_publicas(),
                                    "sincronizacao": ROTINAS.status_publico(), "bootstrap": ROTINAS.bootstrap_publico(),
                                    "alertas_nao_lidos": len(listar_alertas(apenas_nao_lidos=True))})


        if p == "/api/semelhanca":
            return self._send_json(analisar_semelhanca_macro())
        if p == "/api/lentes":
            tk = (qs.get("ticker") or [""])[0].strip().upper()
            if not tk:
                return self._send_json({"ok": False, "erro": "Informe ?ticker=EXEMPLO"}, 400)
            from lobos_v2 import classe_do_papel
            classe = (qs.get("classe") or [""])[0] or classe_do_papel(tk)
            return self._send_json({"ok": True, "classe": classe, **cruzar_lentes_empresa(tk, classe=classe, setor=(qs.get("setor") or [""])[0])})
        if p == "/api/sensibilidade":
            tk = (qs.get("ticker") or [""])[0].strip().upper()
            if not tk:
                return self._send_json({"ok": False, "erro": "Informe ?ticker=EXEMPLO"}, 400)
            return self._send_json(estimar_sensibilidade_ativo(tk))
        if p == "/api/rotinas":
            return self._send_json(ROTINAS.status_publico())
        if p == "/api/mercado":
            force = "force=1" in (parsed.query or "")
            try:
                return self._send_json(listar_mercado_b3(force=force))
            except Exception as e:
                return self._send_json({"ok": False, "erro": str(e)}, 502)
        if p == "/api/candles":
            return self._send_json(buscar_candles((qs.get("ticker") or ["PETR4"])[0], (qs.get("range") or ["3m"])[0]))

        # --- ROTAS V3.0 (GET) ---
        if p == "/api/estrategias":
            return self._send_json({
                "ok": True,
                "estrategias": listar_estrategias(),
                "identificador": identificar_estrategia_carteira(),
            })
        if p == "/api/carteiras":
            return self._send_json({"ok": True, "carteiras": listar_carteiras()})
        if p == "/api/carteiras/exportar":
            cid = int((qs.get("id") or ["0"])[0])
            fmt = (qs.get("formato") or ["json"])[0]
            return self._send_json(exportar_carteira(cid, formato=fmt))
        if p == "/api/carteira/lancamentos":
            import lancamentos
            return self._send_json(lancamentos.situacao((qs.get("ticker") or [""])[0]))
        if p == "/api/carteira/sem-data":   # papéis digitados sem dizer desde quando: proventos e imposto precisam da data
            import lancamentos
            return self._send_json({"ok": True, "itens": lancamentos.sem_data()})
        if p == "/api/carteira/preco-no-dia":
            import lancamentos
            return self._send_json(lancamentos.preco_no_dia((qs.get("ticker") or [""])[0], (qs.get("data") or [""])[0]))
        if p == "/api/movimentacoes":
            tk = (qs.get("ticker") or [""])[0]
            from dividendos import corretoras_usadas
            return self._send_json({"ok": True, "movimentacoes": listar_movimentacoes(tk), "corretoras": corretoras_usadas()})
        if p == "/api/dividendos/calendario":
            return self._send_json({
                "ok": True,
                **calendario_proventos(
                    visao=(qs.get("visao") or ["mensal"])[0],
                    escopo=(qs.get("escopo") or ["carteira"])[0],
                    tipo_evento=(qs.get("tipo") or [""])[0],
                    janela=(qs.get("janela") or ["todos"])[0],
                    mes=(qs.get("mes") or [""])[0],
                ),
            })
        if p == "/api/dividendos/radar":
            taxa_b = float((qs.get("taxa_bazin") or ["6"])[0]) / 100.0
            filtros = {}
            for k in ("classe", "setor", "dy_min", "dy_max", "payout_min", "payout_max", "roe_min", "roic_min", "pl_max", "pvp_max", "piotroski_min"):
                v = (qs.get(k) or [""])[0].strip()
                if v:
                    filtros[k] = v
            if (qs.get("fcf_positivo") or [""])[0] in ("1", "true", "sim"):
                filtros["fcf_positivo"] = True
            if (qs.get("abaixo_preco_teto") or [""])[0] in ("1", "true", "sim"):
                filtros["abaixo_preco_teto"] = True
            if (qs.get("apenas_validos") or [""])[0] in ("1", "true", "sim"):
                filtros["apenas_validos"] = True
            return self._send_json({"ok": True, **radar_dividendos(ranking=(qs.get("ranking") or ["dy_12m"])[0], filtros=filtros, taxa_bazin=taxa_b)})
        if p == "/api/dividendos/filtros":
            return self._send_json({"ok": True, "filtros": listar_filtros_salvos("dividendos")})
        if p == "/api/dividendos/trap":
            tk = (qs.get("ticker") or ["PETR4"])[0].strip().upper()
            return self._send_json({"ok": True, **detectar_dividend_trap(tk)})
        if p == "/api/tecnica/terminal":
            tk = (qs.get("ticker") or ["PETR4"])[0].strip().upper()
            tf = (qs.get("tf") or ["1D"])[0]
            tipo = (qs.get("tipo") or ["candle"])[0]
            if tf in TIMEFRAMES_INTRADIARIOS:
                cs_raw = carregar_candles_intradiarios(tk, timeframe=tf)
                if not cs_raw:
                    return self._send_json({
                        "ok": False,
                        "status": "INDISPONIVEL",
                        "erro": f"Sem candles intradiários ({tf}) armazenados para {tk}. Importe CSV OHLCV intradiário abaixo.",
                        "candles": [],
                        "estudos": listar_estudos_graficos(tk),
                    })
                ag_candles = cs_raw
            else:
                raw_pts = carregar_serie_precos(tk, dias=500, usar_ajustado=False)
                diarios = [{"t": x["data"], "o": x["abertura"], "h": x["maxima"], "l": x["minima"], "c": x["fechamento"], "v": x["volume"]} for x in raw_pts]
                ag = agregar_timeframe(diarios, tf)
                if not ag.get("ok"):
                    return self._send_json(ag)
                ag_candles = ag["candles"]
            cs = converter_heikin_ashi(ag_candles) if tipo == "heikin_ashi" else ag_candles
            return self._send_json({
                "ok": True,
                "ticker": tk,
                "timeframe": tf,
                "tipo": tipo,
                "candles": cs[-160:],
                "indicadores": calcular_pacote_tecnico(cs[-160:]),
                "padroes": detectar_padroes(cs[-160:]),
                "estudos": listar_estudos_graficos(tk),
            })
        if p == "/api/tecnica/radar":
            return self._send_json({"ok": True, **executar_radar_tecnico()})
        if p == "/api/trading/conta":
            return self._send_json({"ok": True, **resumo_conta_virtual()})
        if p == "/api/replay":
            sid = int((qs.get("id") or ["0"])[0])
            return self._send_json(estado_replay(sid))
        if p == "/api/alertas":
            return self._send_json({
                "ok": True,
                "disparos": listar_alertas(),
                "regras": listar_regras_alertas(),
            })
        # --- ROTAS V3.2 (GET) ---
        if p == "/api/mercado/memoria":
            return self._send_json({"ok": True, **estatisticas_memoria_mercado()})
        if p == "/api/mercado/buscar":
            return self._send_json(buscar_ativos_memoria(
                query=(qs.get("q") or [""])[0],
                classe=(qs.get("classe") or [""])[0],
                setor=(qs.get("setor") or [""])[0],
                escopo=(qs.get("escopo") or ["mercado"])[0],
                limite=int((qs.get("limite") or ["30"])[0]),
            ))
        if p == "/api/mercado/favoritos":
            return self._send_json({"ok": True, "favoritos": listar_favoritos()})
        if p == "/api/radar/inteligente":
            return self._send_json(self._precos_vivos(consultar_radar_inteligente(
                categoria=(qs.get("categoria") or ["descobertas"])[0],
                escopo=(qs.get("escopo") or ["mercado"])[0],
                classe=(qs.get("classe") or [""])[0],
                setor=(qs.get("setor") or [""])[0],
                pagina=int((qs.get("pagina") or ["1"])[0]),
                por_pagina=int((qs.get("por_pagina") or ["80"])[0]),
                registrar_visita=(qs.get("visita") or ["0"])[0] in ("1", "true"),
                status_sinal=(qs.get("status_sinal") or ["ativos"])[0],
                agrupar_emissor=(qs.get("agrupar_emissor") or ["0"])[0] in ("1", "true"),
            )))
        if p == "/api/radar/novidades":
            return self._send_json(novidades_desde(janela=(qs.get("janela") or ["ultima_visita"])[0]))
        if p == "/api/ativo/raio-x":
            tk = (qs.get("ticker") or ["PETR4"])[0].strip().upper()
            rx = raio_x_ativo_completo(tk)
            if rx.get("ok"):
                try:
                    rx["manchete"] = gerar_manchete(rx)
                except Exception as e:  # manchete nunca derruba a página
                    rx["manchete"] = {"ok": False, "erro": str(e)}
            return self._send_json(rx)
        if p == "/api/ativo/crises":
            tk = (qs.get("ticker") or [""])[0].strip().upper()
            if not tk.replace(".", "").isalnum():
                return self._send_json({"ok": False, "erro": "Ticker inválido."}, 400)
            return self._send_json(crises_do_ativo(tk))
        if p == "/api/bolsa/sync":
            return self._send_json(BOLSA.status())
        if p == "/api/bolsa/sucessoes":
            import bolsa_sucessoes
            from bolsa_historica import conectar as conectar_bolsa
            with conectar_bolsa() as conn:
                return self._send_json({"ok": True, "sugestoes": bolsa_sucessoes.listar_sugestoes(conn)})
        if p == "/api/imposto/apuracao":
            from imposto import apurar
            a = (qs.get("ano", [""])[0] or "")
            return self._send_json(apurar(int(a) if a.isdigit() else None))
        if p == "/api/imposto/arquivo":
            # pacote do ano para baixar: planilhas + relatório para imprimir
            from imposto_arquivo import montar_pacote
            a = (qs.get("ano", [""])[0] or "")
            dados, nome = montar_pacote(int(a) if a.isdigit() else _date.today().year - 1)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(dados)
            return
        if p == "/api/imposto/declaracao":
            from imposto import declaracao
            a = (qs.get("ano", [""])[0] or "")
            return self._send_json(declaracao(int(a) if a.isdigit() else _date.today().year - 1))
        if p == "/api/opcoes/ativos":
            from opcoes import ativos_com_opcoes
            return self._send_json(ativos_com_opcoes())
        if p == "/api/opcoes/cadeia":
            from opcoes import cadeia
            q = parse_qs(parsed.query)
            v = (q.get("venc") or [""])[0]
            return self._send_json(cadeia((q.get("ativo") or ["BOVA11"])[0], int(v) if v.isdigit() else None))
        if p == "/api/opcoes/ao-vivo":
            from opcoes import ao_vivo
            q = parse_qs(parsed.query)
            return self._send_json(ao_vivo([t for t in (q.get("tickers") or [""])[0].split(",") if t]))
        if p in ("/api/bolsa/serie", "/api/bolsa/renda", "/api/bolsa/bola-de-neve", "/api/bolsa/ranking-renda", "/api/bolsa/ultimos-proventos"):
            return self._send_json(*_rota_bolsa(p, qs))
        if p == "/api/ativo/historico":
            return self._send_json(historico_ativo((qs.get("ticker") or [""])[0]))
        if p == "/api/precos":
            from preco import precos_agora
            return self._send_json(precos_agora(re.findall(r"[A-Z0-9^]{1,12}", (qs.get("t") or [""])[0].upper())))
        if p == "/api/ativo/precos":
            tk = (qs.get("ticker") or [""])[0].strip().upper()
            if not tk.replace("^", "").isalnum():
                return self._send_json({"ok": False, "erro": "Ticker inválido."}, 400)
            px = precos_ativo(tk)
            return self._send_json({k: px.get(k) for k in ("ok", "erro", "t", "c", "a", "fonte")})
        if p == "/api/ativo/estrategias":
            return self._send_json(estrategias_do_ativo((qs.get("ticker") or [""])[0]))
        if p == "/api/ativo/concorrentes":
            tk = (qs.get("ticker") or ["PETR4"])[0].strip().upper()
            return self._send_json(comparar_concorrentes(tk))
        # --- ROTAS V3.3 (GET) ---
        if p == "/api/regras/catalogo":
            return self._send_json({
                "ok": True,
                "versao": VERSAO_MOTOR_REGRAS,
                "operadores": sorted(OPERADORES_COMPARACAO),
                "campos": CAMPOS_PERMITIDOS,
            })
        if p == "/api/estrategias-visuais":
            return self._send_json({"ok": True, "estrategias": listar_estrategias_visuais()})
        if p == "/api/desenhos":
            tk = (qs.get("ticker") or [""])[0].strip().upper()
            tf = (qs.get("timeframe") or [""])[0].strip()
            ds = [{**d, "pontos": d.get("ancoras") or [], "visivel": not d.get("oculto")} for d in listar_desenhos_graficos(ticker=tk, timeframe=tf)]
            return self._send_json({"ok": True, "desenhos": ds})
        if p == "/api/workspaces":
            with conectar() as conn:
                rows = conn.execute("SELECT * FROM workspaces_graficos ORDER BY atualizado_em DESC, id DESC").fetchall()
            out = [{**dict(r), "paineis": json.loads(r["paineis_json"] or "[]"), "indicadores": json.loads(r["indicadores_json"] or "[]")} for r in rows]
            return self._send_json({"ok": True, "workspaces": out})
        if p == "/api/notificacoes/canais":
            return self._send_json(obter_config_canais())
        if p == "/api/ia/provedores":
            cen = __import__("cenarios")
            return self._send_json({"ok": True, "provedores": [{"id": k, **{c: v for c, v in d.items() if c != "tipo"}} for k, d in cen.PROVEDORES_IA.items()],
                                    "configs": listar_configs_publicas()})
        if p == "/api/legal":
            # Termos de uso e Política de privacidade: o texto é o do arquivo que vem com o programa (uma fonte só)
            doc = LEGAIS.get((qs.get("doc") or [""])[0])
            if not doc:
                return self._send_json({"ok": False, "erro": "Documento não encontrado."}, 404)
            try:
                with open(os.path.join(BASE_DIR, doc["arquivo"]), encoding="utf-8") as f:
                    texto = f.read()
            except OSError:
                return self._send_json({"ok": False, "erro": "O arquivo " + doc["arquivo"] + " não está na pasta do programa."}, 404)
            versao = re.search(r"^Versão de (.+)$", texto, re.M)
            return self._send_json({"ok": True, "titulo": doc["titulo"], "versao": versao.group(1).strip() if versao else "",
                                    "texto": texto, "aceito_em": get_config("termos_aceitos_em", "")})
        if p == "/api/onboarding":
            b = BOLSA.status()
            with conectar() as conn:
                n_ativos = conn.execute("SELECT COUNT(*) FROM ativos").fetchone()[0]
                so_exemplo = not conn.execute("SELECT 1 FROM ativos WHERE COALESCE(exemplo,0) = 0 LIMIT 1").fetchone()
            return self._send_json({"ok": True, "feito": get_config("onboarding_feito", "") == "1", "pedagio": get_config("onboarding_pedagio", "") == "1",
                                    "x": PEDAGIO_X, "vitrines": PEDAGIO["vitrines"] if PEDAGIO_X else [], "korely": PEDAGIO["korely"], "pix": PEDAGIO["pix"], "carteira": {"ativos": n_ativos, "so_exemplo": so_exemplo},
                                    "bolsa": {k: b.get(k) for k in ("fase", "progresso_pct", "usavel", "completo", "anos_prontos", "anos_total", "ativos", "pronto_desde")}})
        if p == "/api/whatsapp/estado":
            return self._send_json(__import__("whatsapp").estado())
        if p == "/api/whatsapp/conversas":
            return self._send_json(__import__("whatsapp").conversas())
        if p == "/api/bots/estado":
            return self._send_json(__import__("bots").estado())
        if p == "/api/robo/historico":
            return self._send_json({"ok": True, "itens": __import__("robo").historico(int((qs.get("limite") or ["30"])[0]))})
        if p == "/api/proventos/imposto":
            return self._send_json({"ok": True, **__import__("robo").resumo_proventos()})
        if p == "/api/notificacoes/fila":
            lim = int((qs.get("limite") or ["50"])[0])
            return self._send_json({"ok": True, "fila": listar_fila_notificacoes(limite=lim)})

        self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path not in self.SO_LEITURA:
            vivo.invalidar()
        parsed = urlparse(self.path)
        p = parsed.path
        body = self._read_json()
        if p == "/api/notificacoes/fila/processar" and ROTINAS.modo_offline:
            return self._send_json({"ok":False,"erro":"O envio está pausado no modo offline."})
        if p.startswith("/api/notificacoes/") and body.get("config") and body.get("canal","smtp")=="smtp":
            cfg=body["config"]
            if not str(cfg.get("host") or "").strip() or not str(cfg.get("usuario") or "").strip():
                return self._send_json({"ok":False,"erro":"Preencha servidor e usuário do e-mail."})
            try:
                if not 1 <= int(cfg.get("porta",587)) <= 65535:
                    raise ValueError
            except (ValueError,TypeError):
                return self._send_json({"ok":False,"erro":"Porta SMTP inválida."})
            if not body.get("segredo"):
                anterior = obter_config_canais()["canais"].get("smtp",{})
                saved=anterior.get("config",{})
                if not anterior.get("tem_segredo") or any(saved.get(k)!=cfg.get(k) for k in ("host","usuario","porta","seguranca")):
                    return self._send_json({"ok":False,"erro":"Informe a senha de aplicativo para esta conta e servidor."})

        if p in ("/api/widget/instalar", "/api/widget/remover"):
            import widget_local
            return self._send_json(widget_local.iniciar(p.rsplit("/", 1)[-1]))
        if p == "/api/widget/extensao":
            import widget_local
            return self._send_json(widget_local.abrir_extensao())

        if p == "/api/pregao/assistir":
            return self._send_json({"ok": True, "assistindo": PREGAO.assistir(list(body.get("tickers") or []))})
        if p == "/api/pregao/remover":
            return self._send_json({"ok": True, "assistindo": PREGAO.parar_de_assistir(body.get("ticker", ""))})

        if p == "/api/atualizar":
            res = atualizar_tudo(incluir_historicos=bool(body.get("historicos", True)))
            consolidar_carteira(salvar_snapshot=True)
            return self._send_json({"ok": True, **res})
        if p == "/api/simular-choque":
            return self._send_json({"ok": True, **simular_choque_economico(body, usar_regressao=True)})
        if p == "/api/bolsa/sucessoes/decidir":
            import bolsa_sucessoes
            from bolsa_historica import conectar as conectar_bolsa
            with conectar_bolsa() as conn:
                r = bolsa_sucessoes.decidir_sugestao(conn, str(body.get("antigo") or ""), str(body.get("novo") or ""),
                                                     bool(body.get("aceitar")))
            if r.get("ok") and r.get("status") == "ok":
                import bolsa_ajuste
                threading.Thread(target=bolsa_ajuste.atualizar_ranking, daemon=True).start()
            return self._send_json(r)
        if p == "/api/bolsa/sync/iniciar":
            BOLSA.iniciar()
            return self._send_json(BOLSA.status())
        if p == "/api/rotinas":
            if "modo_offline" in body:
                ROTINAS.modo_offline = bool(body["modo_offline"])
            if body.get("executar"):
                r = ROTINAS.executar_processo(str(body["executar"]))
                return self._send_json({"ok": True, "resultado": r, "status": ROTINAS.status_publico()})
            return self._send_json({"ok": True, "status": ROTINAS.status_publico()})
        if p == "/api/ativos":
            ticker = (body.get("ticker") or "").strip().upper()
            nome = (body.get("nome") or ticker).strip()
            classe = (body.get("classe") or "acao_br").strip()
            setor = (body.get("setor") or "Geral").strip()
            qtd = float(body.get("quantidade") or 1)
            pm = float(body.get("preco_medio") or 0)
            indexador = (body.get("indexador") or "").strip().upper()
            taxa = float(body.get("taxa_anual") or 0)
            data_apl = (body.get("data_aplicacao") or "").strip()
            data_venc = (body.get("data_vencimento") or "").strip()
            if not ticker:
                return self._send_json({"ok": False, "erro": "Informe o ticker/nome do ativo."}, 400)
            if classe != "renda_fixa":
                import lancamentos
                if lancamentos.ja_na_carteira(ticker):   # o papel já está na carteira: soma na posição, sem segunda linha
                    r = lancamentos.somar_na_posicao(ticker, qtd, pm, (body.get("desde") or "").strip()[:10])
                    return self._send_json(r, 200 if r.get("ok") else 400)
            with conectar() as conn:
                conn.execute(
                    """
                    INSERT INTO ativos (
                        ticker, nome, classe, setor, quantidade, preco_medio, indexador, taxa_anual,
                        exemplo, criado_em, data_aplicacao, data_vencimento
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                    """,
                    (ticker, nome, classe, setor, qtd, pm, indexador, taxa, agora_iso(), data_apl, data_venc),
                )
            aviso_data = ""
            desde = (body.get("desde") or "").strip()[:10]
            if classe != "renda_fixa" and desde:   # a posição já entra no livro com a data: proventos e imposto contam dali em diante
                import lancamentos
                ri = lancamentos.registrar_inicial(ticker, desde)
                aviso_data = ri.get("aviso") or ("" if ri.get("ok") else ri.get("erro") or "")
            if classe != "renda_fixa":
                def _bg():
                    try:
                        atualizar_cotacoes()
                        atualizar_fundamentos()
                        coletar_historico_ativo_politica(ticker, classe=classe)
                    finally:
                        vivo.envelhecer()   # preço, fundamentos e histórico do ativo novo chegaram: as telas refazem a conta
                threading.Thread(target=_bg, daemon=True).start()
            elif "TESOURO" in f"{ticker} {nome}".upper() and os.environ.get("CARTEIRADA_SKIP_AUTO") != "1":
                # Tesouro novo: busca o preço de resgate já (só baixa se a base ainda não tem o dia de hoje)
                threading.Thread(target=lambda: ROTINAS.executar_processo("tesouro"), daemon=True).start()
            return self._send_json({"ok": True, "aviso": aviso_data})
        if p == "/api/ativos/editar":
            # corrige uma posição que já existe: quantidade, preço médio e, na renda fixa, indexador, taxa e datas
            try:
                aid = int(body.get("id"))
                qtd = float(str(body.get("quantidade")).replace(",", "."))
                pm = float(str(body.get("preco_medio")).replace(",", "."))
            except (TypeError, ValueError):
                return self._send_json({"ok": False, "erro": "Quantidade e preço médio precisam ser números."}, 400)
            if qtd <= 0 or pm < 0:
                return self._send_json({"ok": False, "erro": "A quantidade precisa ser maior que zero."}, 400)
            with conectar() as conn:
                atual = conn.execute("SELECT id, classe FROM ativos WHERE id = ?", (aid,)).fetchone()
                if not atual:
                    return self._send_json({"ok": False, "erro": "Essa posição não existe mais."}, 404)
                conn.execute("UPDATE ativos SET quantidade = ?, preco_medio = ? WHERE id = ?", (qtd, pm, aid))
                if atual["classe"] == "renda_fixa":
                    for campo in ("indexador", "data_aplicacao", "data_vencimento"):
                        if campo in body:
                            v = str(body.get(campo) or "").strip()
                            conn.execute(f"UPDATE ativos SET {campo} = ? WHERE id = ?", (v.upper() if campo == "indexador" else v, aid))
                    if str(body.get("taxa_anual") or "").strip() != "":
                        conn.execute("UPDATE ativos SET taxa_anual = ? WHERE id = ?", (float(str(body["taxa_anual"]).replace(",", ".")), aid))
            return self._send_json({"ok": True})
        if p == "/api/carteira/montar-do-extrato":
            from extrato_b3 import montar_carteira_do_livro
            return self._send_json(montar_carteira_do_livro())
        if p == "/api/ativos/limpar-exemplos":
            with conectar() as conn:
                conn.execute("DELETE FROM ativos WHERE exemplo = 1")
            return self._send_json({"ok": True})
        if p == "/api/graham":
            return self._send_json(calcular_graham(float(body.get("lpa") or 0), float(body.get("vpa") or 0), float(body.get("preco") or 0)))
        if p == "/api/config":
            for campo in ("brapi_token", "ai_provider", "ai_api_key", "ai_model", "ai_base_url"):
                if campo in body and body[campo] is not None:
                    val = str(body[campo]).strip()
                    if campo in ("brapi_token", "ai_api_key") and val == "":
                        continue
                    if campo == "ai_api_key":     # a chave da IA vai para o cofre do sistema, não para o banco
                        __import__("cenarios").salvar_chave_ia("" if val == "__LIMPAR__" else val)
                        continue
                    if val == "__LIMPAR__":
                        val = ""
                    set_config(campo, val)
            return self._send_json({"ok": True, "configs": listar_configs_publicas()})
        if p == "/api/ia":
            return self._send_json(perguntar_ia(str(body.get("pergunta") or "")))
        if p == "/api/ia/modelos":
            return self._send_json(__import__("cenarios").listar_modelos_ia(body))
        if p == "/api/ia/testar":
            return self._send_json(__import__("cenarios").testar_ia(body))
        if p == "/api/onboarding":
            for chave in ("feito", "pedagio"):
                if chave in body:
                    set_config("onboarding_" + chave, "1" if body[chave] else "")
            if body.get("termos"):   # a pessoa passou pela tela que mostra os Termos e a Privacidade: fica a data
                set_config("termos_aceitos_em", agora_iso())
            return self._send_json({"ok": True})
        if p == "/api/documentos":
            res = analisar_documento(str(body.get("ticker") or ""), str(body.get("titulo") or ""), str(body.get("url") or ""), str(body.get("texto") or ""))
            return self._send_json(res, 200 if res.get("ok") else 400)

        # --- ROTAS V3.0 / V3.1 (POST) ---
        if p == "/api/estrategias/executar":
            eid = str(body.get("estrategia_id") or "")
            params = body.get("parametros") or {}
            tks = body.get("tickers")
            if isinstance(tks, str):
                tks = [x.strip().upper() for x in tks.split(",") if x.strip()]
            if not tks:
                with conectar() as conn:
                    tks = [r["ticker"].upper() for r in conn.execute("SELECT DISTINCT ticker FROM ativos").fetchall()]
            uni = []
            for tk in (tks or []):
                m = _carregar_meta_ativo(tk)
                pts = carregar_serie_precos(tk, dias=260, usar_ajustado=True)
                if pts:
                    m["preco"] = float(pts[-1]["fechamento"])
                    m["precos"] = [float(x["fechamento"]) for x in pts]
                uni.append(m)
            return self._send_json(executar_estrategia(eid, uni, parametros=params))
        if p == "/api/carteiras":
            return self._send_json(criar_carteira(
                nome=str(body.get("nome") or "Nova Carteira"),
                tipo=str(body.get("tipo") or "simulada"),
                capital_inicial=float(body.get("capital_inicial") or 10000.0),
                estrategia_id=str(body.get("estrategia_id") or ""),
                benchmark=str(body.get("benchmark") or "IBOV"),
                itens=body.get("itens") or [],
            ))
        if p == "/api/carteiras/duplicar":
            return self._send_json(duplicar_carteira(int(body.get("id") or 0), novo_nome=str(body.get("novo_nome") or "")))
        if p == "/api/carteiras/importar":
            return self._send_json(importar_carteira(
                conteudo=str(body.get("conteudo") or ""),
                formato=str(body.get("formato") or "json"),
                nome=str(body.get("nome") or "Carteira Importada"),
            ))
        if p == "/api/carteiras/rebalancear":
            cart = consolidar_carteira()
            itens = body.get("itens") or cart["itens"]
            return self._send_json(simular_rebalanceamento(itens, modo=str(body.get("modo") or "pesos_iguais"), novo_aporte=float(body.get("novo_aporte") or 0)))
        if p == "/api/carteiras/comparar":
            return self._send_json(comparar_carteiras([int(x) for x in (body.get("ids") or [])]))
        if p == "/api/carteira/lancar":
            import lancamentos
            res = lancamentos.lancar(str(body.get("ticker") or ""), str(body.get("tipo") or ""), str(body.get("data") or ""),
                                     body.get("quantidade"), body.get("preco"), desde=str(body.get("desde") or ""),
                                     corretora=str(body.get("corretora") or ""), custos=body.get("custos"))
            return self._send_json(res, 200 if res.get("ok") else 400)
        if p == "/api/carteira/datas":
            import lancamentos
            res = lancamentos.informar_datas(body.get("datas") or {})
            return self._send_json(res, 200 if res.get("ok") else 400)
        if p == "/api/carteira/renda-fixa/movimentar":
            import lancamentos
            try:
                aid = int(body.get("id"))
            except (TypeError, ValueError):
                return self._send_json({"ok": False, "erro": "Aplicação não informada."}, 400)
            res = lancamentos.movimentar_renda_fixa(aid, str(body.get("tipo") or ""), body.get("valor"), str(body.get("data") or ""))
            return self._send_json(res, 200 if res.get("ok") else 400)
        if p == "/api/movimentacoes":
            import lancamentos
            res = lancamentos.registrar(str(body.get("ticker") or ""), str(body.get("data") or ""), str(body.get("tipo") or "compra"),
                                        body.get("quantidade"), body.get("preco_unitario") or 0, observacao=str(body.get("observacao") or ""),
                                        corretora=str(body.get("corretora") or ""), custos=body.get("custos"))
            return self._send_json(res, 200 if res.get("ok") else 400)
        if p == "/api/carteira/ideal":
            from carteira_avancada import definir_ideal
            if isinstance(body.get("classes"), dict):   # carteira ideal por classe: o ideal de cada papel sai sozinho
                from carteira_avancada import definir_ideal_classes
                res = definir_ideal_classes(body["classes"])
                return self._send_json(res, 200 if res.get("ok") else 400)
            tk = str(body.get("ticker") or "").strip()
            if not tk:
                return self._send_json({"ok": False, "erro": "Informe o ticker."}, 400)
            pct = body.get("pct")
            return self._send_json(definir_ideal(tk, float(pct) if pct not in (None, "") else None))
        if p in ("/api/movimentacoes/corretora", "/api/movimentacoes/detalhes"):
            from dividendos import detalhar_lancamento
            try:
                mid = int(body.get("id"))
            except (TypeError, ValueError):
                return self._send_json({"ok": False, "erro": "Lançamento não informado."}, 400)
            res = detalhar_lancamento(mid, corretora=str(body["corretora"]) if "corretora" in body else None,
                                      custos=body["custos"] if "custos" in body else None)
            return self._send_json(res, 200 if res.get("ok") else 400)
        if p == "/api/imposto/custo-bonificacao":
            import imposto
            res = imposto.informar_custo_bonificacao(body.get("itens") or [])
            return self._send_json(res, 200 if res.get("ok") else 400)
        if p == "/api/movimentacoes/b3":
            from extrato_b3 import importar_extrato_b3_base64
            return self._send_json(importar_extrato_b3_base64(str(body.get("arquivo") or "")))
        if p == "/api/movimentacoes/csv":
            return self._send_json(importar_movimentacoes_csv(str(body.get("csv") or "")))
        if p == "/api/dividendos/proventos":
            return self._send_json(registrar_provento(
                ticker=str(body.get("ticker") or ""),
                tipo_evento=str(body.get("tipo_evento") or "dividendo"),
                valor_por_ativo=float(body.get("valor_por_ativo") or 0),
                data_com=body.get("data_com") or None,
                data_ex=body.get("data_ex") or None,
                data_pagamento=body.get("data_pagamento") or None,
                data_anuncio=body.get("data_anuncio") or None,
                moeda=str(body.get("moeda") or "BRL"),
                status=str(body.get("status") or "PAGAMENTO_ANUNCIADO"),
                evidencia_pagamento=str(body.get("evidencia_pagamento") or ""),
                tipo_investidor=str(body.get("tipo_investidor") or "PF"),
                jurisdicao=str(body.get("jurisdicao") or "BR"),
                recorrencia=str(body.get("recorrencia") or "RECORRENTE"),
            ))
        if p == "/api/dividendos/radar/atualizar":
            return self._send_json(atualizar_cache_radar_dividendos(
                lote=int(body.get("lote") or 15),
                classes=body.get("classes") or None,
                forcar=bool(body.get("forcar", False)),
            ))
        if p == "/api/dividendos/reinvestimento":
            return self._send_json({"ok": True, **simular_reinvestimento(body)})
        if p == "/api/dividendos/filtros":
            return self._send_json(salvar_filtro_dividendos(str(body.get("nome") or "Filtro"), body.get("criterios") or {}))
        if p == "/api/tecnica/csv":
            return self._send_json(importar_csv_ohlcv(
                str(body.get("ticker") or ""),
                str(body.get("csv") or ""),
                moeda=str(body.get("moeda") or "BRL"),
                timeframe=str(body.get("timeframe") or "1D"),
                bolsa=str(body.get("bolsa") or "B3"),
                tz_padrao=str(body.get("timezone") or "America/Sao_Paulo"),
            ))
        if p == "/api/tecnica/estudos":
            return self._send_json(salvar_estudo_grafico(str(body.get("ticker") or ""), str(body.get("timeframe") or "1D"), str(body.get("nome") or "Estudo"), str(body.get("tipo") or "linha_horizontal"), body.get("dados") or {}))
        if p == "/api/backtest":
            tks = body.get("tickers") or ["PETR4", "VALE3", "ITUB4", "WEGE3"]
            if isinstance(tks, str):
                tks = [x.strip().upper() for x in tks.split(",") if x.strip()]
            return self._send_json({"ok": True, **executar_backtest(
                tickers=tks,
                regra=str(body.get("regra") or "buy_and_hold"),
                capital_inicial=float(body.get("capital_inicial") or 10000.0),
                aporte_mensal=float(body.get("aporte_mensal") or 0.0),
                retirada_mensal=float(body.get("retirada_mensal") or 0.0),
                rebalanceamento_dias=int(body["rebalanceamento_dias"]) if body.get("rebalanceamento_dias") not in (None, "") else None,
                reinvestir_dividendos=bool(body.get("reinvestir_dividendos", True)),
                custo_pct=float(body.get("custo_pct") if body.get("custo_pct") not in (None, "") else 0.05),
                slippage_pct=float(body.get("slippage_pct") if body.get("slippage_pct") not in (None, "") else 0.05),
                imposto_ganho_pct=float(body.get("imposto_ganho_pct") if body.get("imposto_ganho_pct") not in (None, "") else 15.0),
                d_ini=str(body.get("d_ini") or ""),
                d_fim=str(body.get("d_fim") or ""),
                usar_preco_ajustado=bool(body.get("usar_preco_ajustado", True)),
                parametros_estrategia=body.get("parametros_estrategia") or None,
            )})
        if p == "/api/comparador":
            tks = body.get("tickers") or ["PETR4", "VALE3", "ITUB4", "WEGE3"]
            if isinstance(tks, str):
                tks = [x.strip().upper() for x in tks.split(",") if x.strip()]
            return self._send_json({"ok": True, **comparar_estrategias(tickers=tks, regras=body.get("regras") or None, capital_inicial=float(body.get("capital_inicial") or 10000.0))})
        if p == "/api/trading/ordem":
            return self._send_json(enviar_ordem_virtual(
                ticker=str(body.get("ticker") or ""),
                lado=str(body.get("lado") or "COMPRA"),
                quantidade=float(body.get("quantidade") or 0),
                preco_ordem=float(body.get("preco_ordem") or 0),
                tipo_ordem=str(body.get("tipo_ordem") or "mercado"),
                horizonte=str(body.get("horizonte") or "swing"),
                stop_loss=float(body["stop_loss"]) if body.get("stop_loss") not in (None, "") else None,
                stop_gain=float(body["stop_gain"]) if body.get("stop_gain") not in (None, "") else None,
                estrategia_nota=str(body.get("estrategia_nota") or ""),
            ))
        if p == "/api/trading/encerrar":
            return self._send_json(encerrar_operacao_virtual(int(body.get("id") or 0), float(body.get("preco_saida") or 0)))
        if p == "/api/trading/risco":
            return self._send_json(calcular_risco_operacao(
                capital_total=float(body.get("capital_total") or 100000),
                preco_entrada=float(body.get("preco_entrada") or 0),
                stop_loss=float(body.get("stop_loss") or 0),
                stop_gain=float(body["stop_gain"]) if body.get("stop_gain") not in (None, "") else None,
                risco_max_pct=float(body.get("risco_max_pct") or 1.0),
            ))
        if p == "/api/replay/criar":
            return self._send_json(criar_sessao_replay(
                ticker=str(body.get("ticker") or "PETR4"),
                data_inicio=str(body.get("data_inicio") or "2024-01-01"),
                data_fim=str(body.get("data_fim") or "2024-12-31"),
                timeframe=str(body.get("timeframe") or "1D"),
                capital_inicial=float(body.get("capital_inicial") or 100000),
            ))
        if p == "/api/replay/avancar":
            return self._send_json(avancar_replay(
                int(body.get("id") or 0),
                passos=int(body.get("passos") or 1),
                acao=str(body.get("acao") or ""),
                quantidade=float(body.get("quantidade") or 0),
            ))
        if p == "/api/alertas/regras":
            return self._send_json(criar_regra_alerta(
                tipo=str(body.get("tipo") or ""),
                ticker=str(body.get("ticker") or ""),
                parametros=body.get("parametros") or {},
                intervalo_min=int(body.get("intervalo_min") or 60),
                regra_visual=body.get("regra_visual"),
                canal=str(body.get("canal") or "app"),
                destino=str(body.get("destino") or ""),
                horario_silencioso=str(body.get("horario_silencioso") or ""),
                modo_disparo=str(body.get("modo_disparo") or "transicao"),
            ))
        if p == "/api/alertas/avaliar":
            return self._send_json(avaliar_alertas())
        if p == "/api/alertas/lido":
            return self._send_json(marcar_alerta_lido(int(body.get("id") or 0)))
        # --- ROTAS V3.2 (POST) ---
        if p == "/api/mercado/sincronizar":
            res_m = sincronizar_memoria_mercado()
            res_r = processar_descobertas_radar() if res_m.get("ok") else {}
            return self._send_json({"ok": bool(res_m.get("ok")), "memoria": res_m, "radar": res_r})
        if p == "/api/mercado/favoritos":
            return self._send_json(toggle_favorito(str(body.get("ticker") or ""), str(body.get("nota") or "")))
        # --- ROTAS V3.3 (POST) ---
        if p == "/api/estrategias-visuais":
            return self._send_json(salvar_estrategia_visual(
                nome=str(body.get("nome") or "Estratégia Visual"),
                regra=body.get("regra_ast") or body.get("regra") or {},
                universo=body.get("universo") or {"escopo": body.get("escopo") or "mercado"},
                estrategia_id=int(body["id"]) if body.get("id") else None,
            ))
        if p == "/api/regras/avaliar":
            ast_r = body.get("regra_ast") or body.get("regra") or {}
            ok_ast, err_ast = validar_regra_ast(ast_r)
            if not ok_ast:
                return self._send_json({"ok": False, "erros": [err_ast]}, 400)
            tk = str(body.get("ticker") or "").strip().upper()
            if tk:
                tf = str(body.get("timeframe") or "1D")
                candles = serie_da_regra(tk,tf)
                from functools import lru_cache
                fund = lru_cache(maxsize=512)(lambda t: dados_na_data(tk,t))
                des_map = {int(d["id"]): d for d in listar_desenhos_graficos(ticker=tk,timeframe=tf)}
                if not candles:
                    return self._send_json({"ok": True, "ticker": tk, "aprovado": False, "motivo": "Sem candles suficientes para o ativo.", "resumo": resumir_regra_ptbr(ast_r)})
                ctx = enriquecer_contexto_candles(candles, idx=len(candles) - 1, extras=fund)
                ev = avaliar_regra(ast_r, ctx, desenhos_map=des_map)
                return self._send_json({"ok": True, "ticker": tk, "resumo": resumir_regra_ptbr(ast_r), **ev})
            # Avaliação em lote sobre o universo da memória de mercado (Radar)
            with conectar() as conn:
                rows_u = conn.execute(
                    """
                    SELECT a.ticker, a.nome_comercial, a.classe, a.setor,
                           c.preco AS fechamento, c.variacao_pct, c.volume, NULL AS volume_relativo_20, c.rsi14, c.sma50, c.sma200,
                           f.pl, f.pvp, f.dy_pct, f.roe, f.roic, f.margem_liquida, f.div_pl, f.fcf, f.margem_bazin_pct, f.graham_margem_pct, f.piotroski_pontos AS piotroski
                    FROM mercado_ativos a
                    LEFT JOIN (
                        SELECT c1.* FROM mercado_cotacoes c1
                        INNER JOIN (SELECT ticker, MAX(data_ref) AS md FROM mercado_cotacoes GROUP BY ticker) cm
                        ON c1.ticker = cm.ticker AND c1.data_ref = cm.md
                    ) c ON a.ticker = c.ticker
                    LEFT JOIN (
                        SELECT f1.* FROM mercado_fundamentos_historicos f1
                        INNER JOIN (SELECT ticker, MAX(data_ref) AS md FROM mercado_fundamentos_historicos GROUP BY ticker) fm
                        ON f1.ticker = fm.ticker AND f1.data_ref = fm.md
                    ) f ON a.ticker = f.ticker
                    WHERE c.preco IS NOT NULL
                    """
                ).fetchall()
            aprovados = []
            tf = str(body.get("timeframe") or "1D")
            expr = json.dumps(ast_r)
            exige_serie = tf!="1D" or any(k in expr for k in ("volume_relativo_20","cruza_","permanece_","sma20","ema21","macd","atr14","abertura","maxima","minima"))
            disponiveis = 0
            if exige_serie:
                with conectar() as conn:
                    tabela = "candles_intradiarios" if tf in TIMEFRAMES_INTRADIARIOS else "precos_historicos"
                    cobertos = {row[0] for row in conn.execute("SELECT DISTINCT ticker FROM "+tabela)}
            for r in rows_u:
                d = dict(r)
                if exige_serie:
                    if d["ticker"] not in cobertos:
                        continue
                    cs = serie_da_regra(d["ticker"],tf)
                    if not cs:
                        continue
                    ctx = enriquecer_contexto_candles(cs[-500:],extras=d)
                    ev = avaliar_regra(ast_r,ctx)
                    d.update(ctx["atual"])
                else:
                    ev = avaliar_regra(ast_r, {"atual": d, "anterior": {}, "historico": [d], "instante": ""})
                if ev.get("status") == "INDISPONIVEL":
                    continue
                disponiveis += 1
                if ev.get("aprovado"):
                    aprovados.append({
                        "ticker": d["ticker"],
                        "nome": d.get("nome_comercial") or d["ticker"],
                        "classe": d.get("classe"),
                        "setor": d.get("setor"),
                        "preco": d.get("fechamento"),
                        "dy_pct": d.get("dy_pct"),
                        "pl": d.get("pl"),
                        "roe": d.get("roe"),
                        "roic": d.get("roic"),
                        "fcf": d.get("fcf"),
                    })
            return self._send_json({
                "ok": True,
                "versao_motor": VERSAO_MOTOR_REGRAS,
                "resumo": resumir_regra_ptbr(ast_r),
                "total_avaliados": disponiveis, "sem_dados": len(rows_u)-disponiveis,
                "total_aprovados": len(aprovados),
                "aprovados": aprovados[:200],
            })
        if p == "/api/regras/simular":
            tk = str(body.get("ticker") or "PETR4").strip().upper()
            ast_r = body.get("regra_ast") or body.get("regra") or {}
            from functools import lru_cache
            tf = str(body.get("timeframe") or "1D")
            candles = serie_da_regra(tk, tf)
            if not candles:
                return self._send_json({"ok":False,"erro":f"Sem histórico {tf} para {tk}. Atualize os dados ou importe um CSV do período."})
            anos = max(1,min(10,int(body.get("anos") or 2)))
            limite = {"1D":252,"1S":52,"1M":12}.get(tf, 2500) * anos
            candles = candles[-limite:]
            fund = lru_cache(maxsize=512)(lambda t: dados_na_data(tk,t))
            des_map = {int(d["id"]): d for d in listar_desenhos_graficos(ticker=tk,timeframe=tf)}
            sim = simular_regra_historica(candles, ast_r, desenhos_map=des_map, extras=fund)
            if sim.get("ok"):
                sim["inicio"] = candles[0]["t"]
                sim["fim"] = candles[-1]["t"]
                sim["timeframe"] = tf
                sim["total_sinais"] = sim.get("total_disparos", 0)
                sim["total_candles"] = sim.get("candles_avaliados", 0)
                sim["taxa_ocorrencia_pct"] = round((sim["total_sinais"] / sim["total_candles"]) * 100.0, 2) if sim["total_candles"] else 0.0
                sim["ocorrencias"] = [{"data": x["instante"], "fechamento": x["fechamento"]} for x in (sim.get("disparos") or [])]
            return self._send_json(sim)
        if p == "/api/desenhos":
            ancs = body.get("ancoras") or body.get("pontos") or []
            return self._send_json(salvar_desenho_grafico(
                ticker=str(body.get("ticker") or ""),
                timeframe=str(body.get("timeframe") or "1D"),
                tipo=str(body.get("tipo") or "linha_horizontal"),
                ancoras=ancs,
                nome=str(body.get("nome") or ""),
                estilo=body.get("estilo") or None,
                bloqueado=bool(body.get("bloqueado", False)),
                oculto=not bool(body.get("visivel", True)),
                desenho_id=int(body["id"]) if body.get("id") else None,
            ))
        if p == "/api/tecnica/regua":
            tk = str(body.get("ticker") or "PETR4").strip().upper()
            raw_c = carregar_serie_precos(tk)
            candles = [{"t": c["data"], "o": c["abertura"], "h": c["maxima"], "l": c["minima"], "c": c["fechamento"], "v": c["volume"]} for c in raw_c]
            idx_a = int(body.get("idx_a") or 0)
            idx_b = int(body.get("idx_b") or max(0, len(candles) - 1))
            return self._send_json(calcular_regua_candles(candles, idx_a, idx_b))
        if p == "/api/workspaces":
            nome = (body.get("nome") or "Workspace Padrão").strip()
            cfg = body.get("config") or {}
            layout = str(cfg.get("layout") or body.get("layout") or "1x1")
            paineis = body.get("paineis") or [cfg]
            indicadores = body.get("indicadores") or []
            wid = body.get("id")
            now = agora_iso()
            with conectar() as conn:
                if wid:
                    conn.execute(
                        "UPDATE workspaces_graficos SET nome = ?, layout = ?, paineis_json = ?, indicadores_json = ?, atualizado_em = ? WHERE id = ?",
                        (nome, layout, json.dumps(paineis, ensure_ascii=False), json.dumps(indicadores, ensure_ascii=False), now, int(wid)),
                    )
                    res_id = int(wid)
                else:
                    cur = conn.execute(
                        "INSERT INTO workspaces_graficos (nome, layout, paineis_json, indicadores_json, atualizado_em) VALUES (?, ?, ?, ?, ?)",
                        (nome, layout, json.dumps(paineis, ensure_ascii=False), json.dumps(indicadores, ensure_ascii=False), now),
                    )
                    res_id = cur.lastrowid
            return self._send_json({"ok": True, "id": res_id, "nome": nome})
        # --- robô da carteira, WhatsApp e bots de fora
        if p == "/api/robo/mensagem":
            return self._send_json(__import__("robo").processar(str(body.get("texto") or ""), origem="tela"))
        if p == "/api/whatsapp/recebida":
            return self._send_json(__import__("whatsapp").receber(body, self.headers.get("X-Carteirada-Ponte", "")))
        if p.startswith("/api/whatsapp/"):
            w = __import__("whatsapp")
            rota = {"/api/whatsapp/ligar": lambda: w.iniciar(), "/api/whatsapp/parear": lambda: w.parear(str(body.get("numero") or "")),
                    "/api/whatsapp/destino": lambda: w.definir_destino(str(body.get("id") or ""), str(body.get("nome") or ""), str(body.get("tipo") or "")),
                    "/api/whatsapp/grupo": lambda: w.criar_grupo(str(body.get("nome") or "")), "/api/whatsapp/opcoes": lambda: w.salvar_opcoes(body),
                    "/api/whatsapp/teste": lambda: w.enviar_teste(), "/api/whatsapp/desconectar": lambda: w.desconectar()}.get(p)
            if rota:
                return self._send_json(rota())
        if p in ("/api/bots/chave", "/api/bots/desligar", "/api/bots/opcoes"):
            b = __import__("bots")
            return self._send_json({"/api/bots/chave": b.gerar_chave, "/api/bots/desligar": b.desligar}.get(p, lambda: b.salvar_opcoes(body))())
        if p in ("/api/bot/acao", "/mcp"):
            b = __import__("bots")
            if not b.autorizado(self.headers.get("Authorization", "")):
                return self._send_json({"ok": False, "erro": "Chave do bot ausente ou errada. Gere uma em Alertas, em Robôs de fora."}, 401)
            if p == "/api/bot/acao":
                return self._send_json(b.acao(body))
            resposta = b.mcp(body)
            if resposta is None:      # notificação do MCP: aceita e não responde nada
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            return self._send_json(resposta)
        if p == "/api/notificacoes/canais":
            return self._send_json(salvar_config_canal(
                canal=str(body.get("canal") or ""),
                config=body.get("config") or {},
                habilitado=bool(body.get("habilitado", True)),
                segredo=body.get("segredo") or None,
                usar_keychain=bool(body.get("usar_keychain", True)),
            ))
        if p == "/api/notificacoes/smtp/testar-conexao":
            return self._send_json(testar_conexao_smtp(body.get("config") or {}, senha=body.get("segredo") or None))
        if p == "/api/notificacoes/smtp/enviar-teste":
            return self._send_json(enviar_email_teste(body.get("config") or {}, str(body.get("destino") or ""), senha=body.get("segredo") or None))
        if p == "/api/notificacoes/fila/processar":
            return self._send_json(processar_fila_notificacoes())
        if p == "/api/notificacoes/whatsapp/simular":
            return self._send_json(simular_envio_whatsapp(body, destino=str(body.get("destino") or "Compartilhamento simulado")))
        if p == "/api/metas/simular":
            return self._send_json(simular_metas(
                capital_inicial=float(body.get("capital_inicial") or 0),
                aporte_mensal=float(body.get("aporte_mensal") or 0),
                meta=float(body.get("meta") or 100000),
                taxa_anual_pct=float(body.get("taxa_anual_pct") if body.get("taxa_anual_pct") not in (None, "") else 10.0),
                inflacao_anual_pct=float(body.get("inflacao_anual_pct") if body.get("inflacao_anual_pct") not in (None, "") else 4.5),
                modo_retorno=str(body.get("modo_retorno") or "real"),
                cenarios=body.get("cenarios") or None,
                aporte_extra_simulado=float(body.get("aporte_extra_simulado") if body.get("aporte_extra_simulado") not in (None, "") else 250.0),
                corte_dividendo_pct=float(body.get("corte_dividendo_pct") if body.get("corte_dividendo_pct") not in (None, "") else 30.0),
                dy_carteira_pct=float(body.get("dy_carteira_pct") if body.get("dy_carteira_pct") not in (None, "") else 7.0),
                db_path=os.environ.get("CARTEIRADA_DB_PATH") or os.path.join(BASE_DIR, "data", "carteirada.db"),
                crescimento_aporte_aa_pct=float(body.get("crescimento_aporte_aa_pct") or 0),
                prazo_desejado_anos=float(body.get("prazo_desejado_anos") or 0),
                renda_mensal_desejada=float(body.get("renda_mensal_desejada") or 0) if str(body.get("objetivo") or "valor") == "renda" else 0.0,
            ))
        if p == "/api/metas/horas":
            return self._send_json(simular_horas_operacionais(
                horas_por_semana=float(body.get("horas_por_semana") or 3.0),
                meses_periodo=int(body.get("meses_periodo") or 12),
                capital_inicial=float(body.get("capital_inicial") or 50000.0),
                aporte_mensal=float(body.get("aporte_mensal") or 1000.0),
                retorno_carteira_anual_pct=float(body.get("retorno_carteira_anual_pct") if body.get("retorno_carteira_anual_pct") not in (None, "") else 14.0),
                retorno_benchmark_anual_pct=float(body.get("retorno_benchmark_anual_pct") if body.get("retorno_benchmark_anual_pct") not in (None, "") else 11.0),
                nome_benchmark=str(body.get("nome_benchmark") or "CDI / ETF amplo"),
            ))

        self.send_error(404)

    def do_DELETE(self):
        if urlparse(self.path).path not in self.SO_LEITURA:
            vivo.invalidar()
        parsed = urlparse(self.path)
        p = parsed.path
        if p.startswith("/api/ativos/"):
            aid = p.split("/")[-1]
            if aid.isdigit():
                with conectar() as conn:
                    conn.execute("DELETE FROM ativos WHERE id = ?", (int(aid),))
                return self._send_json({"ok": True})
        if p.startswith("/api/documentos/"):
            did = p.split("/")[-1]
            if did.isdigit():
                with conectar() as conn:
                    conn.execute("DELETE FROM documentos WHERE id = ?", (int(did),))
                return self._send_json({"ok": True})
        if p.startswith("/api/carteiras/"):
            cid = p.split("/")[-1]
            if cid.isdigit():
                return self._send_json(excluir_carteira(int(cid), confirmacao=True))
        if p.startswith("/api/movimentacoes/"):
            mid = p.split("/")[-1]
            if mid.isdigit():
                import lancamentos
                return self._send_json(lancamentos.apagar(int(mid)))
        if p.startswith("/api/dividendos/filtros/"):
            fid = p.split("/")[-1]
            if fid.isdigit():
                return self._send_json(excluir_filtro_salvo(int(fid)))
        if p.startswith("/api/tecnica/estudos/"):
            eid = p.split("/")[-1]
            if eid.isdigit():
                return self._send_json(excluir_estudo_grafico(int(eid)))
        if p.startswith("/api/alertas/regras/"):
            rid = p.split("/")[-1]
            if rid.isdigit():
                return self._send_json(excluir_regra_alerta(int(rid)))
        if p.startswith("/api/estrategias-visuais/"):
            eid = p.split("/")[-1]
            if eid.isdigit():
                return self._send_json(excluir_estrategia_visual(int(eid)))
        if p.startswith("/api/desenhos/"):
            did = p.split("/")[-1]
            if did.isdigit():
                return self._send_json(excluir_desenho_grafico(int(did)))
        if p.startswith("/api/workspaces/"):
            wid = p.split("/")[-1]
            if wid.isdigit():
                with conectar() as conn:
                    cur = conn.execute("DELETE FROM workspaces_graficos WHERE id = ?", (int(wid),))
                return self._send_json({"ok": cur.rowcount > 0, "id": int(wid)})
        self.send_error(404)


def _rota_bolsa(p: str, qs: dict) -> tuple:
    """Leituras da memória da bolsa (séries ajustadas, renda, bola de neve, ranking)."""
    import bolsa_ajuste

    def arg(nome, padrao=""):
        return (qs.get(nome) or [padrao])[0].strip()

    def data_int(txt):
        try:
            return int(datetime.strptime(txt, "%Y-%m-%d").strftime("%Y%m%d")) if txt else None
        except ValueError:
            return -1

    try:
        if p == "/api/bolsa/ranking-renda":
            tipo = arg("tipo", "todos")
            if tipo not in ("todos", "acao", "fii"):
                return {"ok": False, "erro": "Tipo inválido."}, 400
            return bolsa_ajuste.ranking_renda(min_anos=max(0, int(arg("min_anos", "1") or 1)), tipo=tipo,
                                              limite=min(1000, max(1, int(arg("limite", "200") or 200))),
                                              incluir_iliquidos=arg("todos_liquidez", "0") == "1", esperar=False), 200
        tk = arg("ticker").upper()
        if not tk.isalnum():
            return {"ok": False, "erro": "Ticker inválido."}, 400
        if p == "/api/bolsa/serie":
            d = data_int(arg("desde"))
            if d == -1:
                return {"ok": False, "erro": "Data inválida (use AAAA-MM-DD)."}, 400
            return bolsa_ajuste.serie(tk, desde=d), 200
        if p == "/api/bolsa/renda":
            return bolsa_ajuste.renda_por_ano(tk), 200
        if p == "/api/bolsa/ultimos-proventos":
            return bolsa_ajuste.ultimos_proventos(tk), 200
        d = data_int(arg("desde"))
        if not d or d == -1:
            return {"ok": False, "erro": "Informe a data inicial (AAAA-MM-DD)."}, 400
        valor = float(arg("valor", "10000") or 10000)
        aporte = float(arg("aporte", "0") or 0)
        if not (0 < valor <= 1e12) or not (0 <= aporte <= 1e10):
            return {"ok": False, "erro": "Valores fora do limite."}, 400
        return bolsa_ajuste.bola_de_neve(tk, d, valor_inicial=valor, aporte_mensal=aporte,
                                         reinvestir=arg("reinvestir", "1") != "0"), 200
    except ValueError:
        return {"ok": False, "erro": "Parâmetro numérico inválido."}, 400


def main():
    init_db()
    srv = Servidor(("0.0.0.0" if REDE_IP else "127.0.0.1", PORT), Handler)
    if os.environ.get("CARTEIRADA_SKIP_AUTO") != "1":
        ROTINAS.iniciar()

        def _esquentar_carteira():
            # calcula as lentes dos Lobos da carteira em segundo plano: a primeira abertura da aba já sai rápida
            __import__("time").sleep(15)
            try:
                from carteira_avancada import visao_avancada
                visao_avancada()
            except Exception:
                pass
        threading.Thread(target=_esquentar_carteira, daemon=True, name="esquentar-carteira").start()

        def _aquecer_vivo():
            # o que a primeira tela pede já sai pronto: estado, carteira, agora, proventos
            h = Handler.__new__(Handler)
            vivo.aquecer([("estado", h._estado_pesado, 15)] +
                         [(c, (lambda f=f: f({})), pr) for (f, pr, c) in Handler.ROTAS_VIVAS.values() if c])
        threading.Thread(target=_aquecer_vivo, daemon=True, name="aquecer-vivo").start()
        if not ROTINAS.modo_offline:
            def _bolsa_terminou():
                # pregão novo no arquivo oficial: completa o último dia que o Yahoo ainda não entregou e faz as
                # telas guardadas (renda da carteira, pagadoras, página do ativo) refazerem a conta atrás
                try:
                    from dados import completar_carteira_com_pregao_oficial
                    completar_carteira_com_pregao_oficial()
                finally:
                    vivo.envelhecer()
            BOLSA.ao_terminar = _bolsa_terminou
            BOLSA.iniciar()
            __import__("whatsapp").iniciar_se_ja_conectou()   # WhatsApp já pareado volta sozinho
    def _ao_encerrar(*_):   # encerrado por fora (sem Ctrl+C): desliga a ponte do WhatsApp antes de sair
        try:
            __import__("whatsapp").parar()
        finally:
            os._exit(0)
    __import__("signal").signal(__import__("signal").SIGTERM, _ao_encerrar)
    print(f"Carteirada V3.3 rodando em http://127.0.0.1:{PORT}")
    if REDE_IP:
        print(f"Aberto para a rede local em http://{REDE_IP}:{PORT} (sem senha: feche quando terminar)")
    print("Pressione Ctrl+C para encerrar.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando Carteirada.")
        ROTINAS.parar()
        BOLSA.parar()
        PREGAO.parar()
        srv.server_close()


if __name__ == "__main__":
    main()
