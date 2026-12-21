"""Controle do widget do Carteirada.

Programa leve que fica ligado desde o login: liga e desliga o Carteirada, junta num resumo só o que o widget
mostra (lendo as rotas que o app já tem) e guarda o último retrato para o widget não ficar vazio com o app
desligado. Só Python padrão, nada para instalar. Escuta só em 127.0.0.1.

    python3 widget/controle.py            # porta 8766, app na 8765
    CARTEIRADA_PORT_APP=8775 python3 widget/controle.py
"""
import json
import os
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
PORT_APP = int(os.environ.get("CARTEIRADA_PORT_APP") or os.environ.get("PORT") or 8765)
PORT_WIDGET = int(os.environ.get("CARTEIRADA_PORT_WIDGET") or 8766)
APP = f"http://127.0.0.1:{PORT_APP}"
ASSINATURA = b"Carteirada-local-corrigido"
CACHE = Path(os.environ.get("CARTEIRADA_WIDGET_CACHE") or RAIZ / "data" / "widget_ultimo.json")
LOG_APP = RAIZ / "data" / "server.log"
CONFIG = Path(os.environ.get("CARTEIRADA_WIDGET_CONFIG") or RAIZ / "data" / "widget_config.json")
# o que a pessoa liga e desliga no próprio widget (vale para barra de menu, área de trabalho e Chrome)
PADRAO = {"tema": "claro", "barra": True, "mesa": "desligado", "mesa_x": None, "mesa_y": None, "valores": "ocultos", "passar": "abre",
          "aviso_caiu": "sim", "aviso_datacom": "sim", "aviso_darf": "sim", "aviso_fechamento": "sim", "selo_sites": "sim",
          "barra_mostra": "dia"}
SIM_NAO = {"sim", "nao"}
OPCOES = {"tema": {"claro", "escuro", "sistema"}, "mesa": {"desligado", "p", "m", "g"}, "valores": {"ocultos", "visiveis"}, "passar": {"abre", "clique"},
          "aviso_caiu": SIM_NAO, "aviso_datacom": SIM_NAO, "aviso_darf": SIM_NAO, "aviso_fechamento": SIM_NAO, "selo_sites": SIM_NAO,
          "barra_mostra": {"dia", "renda"}}
AVISOS = Path(os.environ.get("CARTEIRADA_WIDGET_AVISOS") or CONFIG.with_name("widget_avisos.json"))
# a extensão do Carteirada para o Chrome tem ID fixo (chave no manifest): só ela lê daqui, nenhuma outra extensão
EXTENSOES = {"chrome-extension://egoclfkoaeplhofdhjflgnejemkodcia"} | {o.strip() for o in os.environ.get("CARTEIRADA_EXTENSOES", "").split(",") if o.strip()}
# fechamento do pregão: a partir desta hora (a B3 encerra o pregão regular perto das 18h)
HORA_FECHAMENTO = float(os.environ.get("CARTEIRADA_HORA_FECHAMENTO") or 18)
HOSTS = {f"127.0.0.1:{PORT_WIDGET}", f"localhost:{PORT_WIDGET}"}

_rede = build_opener(ProxyHandler({}))   # localhost nunca passa por proxy do sistema
_trava = threading.Lock()
_estado = {"processo": None, "fase": "desligado", "desde": 0.0, "erro": ""}
_resumo = {"dados": None, "em": 0.0}
_renovando = threading.Lock()


# ------------------------------------------------------------------ app: ligado, ligar, desligar
def _get(rota: str, timeout: float = 25):
    with _rede.open(APP + rota, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def app_responde() -> bool:
    try:
        with _rede.open(APP + "/api/instancia", timeout=1.5) as r:
            return r.read(256).strip() == ASSINATURA
    except OSError:
        return False


def fase() -> str:
    """ligado, ligando, desligando ou desligado: o que o botão do widget mostra."""
    with _trava:
        f, desde, p = _estado["fase"], _estado["desde"], _estado["processo"]
    if f == "desligando":
        if not app_responde():
            with _trava:
                _estado["fase"] = "desligado"
            return "desligado"
        return f
    if app_responde():
        with _trava:
            _estado["fase"] = "ligado"
        return "ligado"
    if f == "ligando" and time.time() - desde < 180 and (p is None or p.poll() is None):
        return "ligando"
    if f == "ligando" and p is not None and p.poll() is not None:
        with _trava:
            _estado["erro"] = "O Carteirada fechou ao abrir. Veja data/server.log."
    with _trava:
        _estado["fase"] = "desligado"
    return "desligado"


def ligar() -> dict:
    if app_responde():
        return {"ok": True, "fase": "ligado"}
    with _trava:
        if _estado["fase"] == "ligando" and _estado["processo"] and _estado["processo"].poll() is None:
            return {"ok": True, "fase": "ligando"}
        LOG_APP.parent.mkdir(parents=True, exist_ok=True)
        log = open(LOG_APP, "ab")
        extra = {}
        if os.name == "nt":   # sem janela preta, e fora do grupo do controle (fechar o controle não derruba o app)
            extra["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            extra["start_new_session"] = True
        env = dict(os.environ, PORT=str(PORT_APP), PYTHONUNBUFFERED="1")
        _estado["processo"] = subprocess.Popen([sys.executable, str(RAIZ / "app.py")], cwd=str(RAIZ), env=env,
                                               stdin=subprocess.DEVNULL, stdout=log, stderr=log, **extra)
        log.close()
        _estado.update(fase="ligando", desde=time.time(), erro="")
    return {"ok": True, "fase": "ligando"}


def _pid_na_porta() -> int | None:
    """PID de quem escuta na porta do app (o app pode ter sido aberto pelo atalho, fora do widget)."""
    try:
        if os.name == "nt":
            saida = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=5,
                                   creationflags=subprocess.CREATE_NO_WINDOW).stdout
            for linha in saida.splitlines():
                partes = linha.split()
                if len(partes) >= 5 and partes[1].endswith(f":{PORT_APP}") and partes[3].upper() in ("LISTENING", "ESCUTANDO"):
                    return int(partes[4])
        else:
            saida = subprocess.run(["lsof", "-nP", f"-iTCP:{PORT_APP}", "-sTCP:LISTEN", "-t"],
                                   capture_output=True, text=True, timeout=5).stdout.split()
            return int(saida[0]) if saida else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return None


def desligar() -> dict:
    if not app_responde():
        with _trava:
            _estado["fase"] = "desligado"
        return {"ok": True, "fase": "desligado"}
    with _trava:
        p = _estado["processo"]
        _estado.update(fase="desligando", desde=time.time())
    pid = p.pid if p is not None and p.poll() is None else _pid_na_porta()
    if not pid:
        with _trava:
            _estado["fase"] = "ligado"
        return {"ok": False, "fase": "ligado", "erro": "Não achei o Carteirada para desligar."}

    def _parar():
        try:
            if os.name == "nt":
                # árvore inteira (/T): leva junto a ponte do WhatsApp, que é um processo filho
                subprocess.run(["taskkill", "/PID", str(pid), "/T"], capture_output=True, timeout=10,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.kill(pid, signal.SIGTERM)   # o app trata o SIGTERM: desliga o WhatsApp e sai
            for _ in range(40):
                if not app_responde():
                    break
                time.sleep(.25)
            else:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    os.kill(pid, signal.SIGKILL)
        except (OSError, subprocess.SubprocessError):
            pass
        if p is not None:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        with _trava:
            _estado.update(fase="desligado", processo=None)
    threading.Thread(target=_parar, daemon=True).start()
    return {"ok": True, "fase": "desligando"}


def ler_config() -> dict:
    try:
        salvo = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    return {**PADRAO, **{k: v for k, v in salvo.items() if k in PADRAO}}


def salvar_config(novo: dict) -> dict:
    c = ler_config()
    for k, v in (novo or {}).items():
        if k not in PADRAO:
            continue
        if k in OPCOES and v not in OPCOES[k]:
            continue
        if k == "barra":
            v = bool(v)
        if k in ("mesa_x", "mesa_y"):
            v = None if v is None else int(float(v))
        c[k] = v
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(CONFIG)
    return c


# ------------------------------------------------------------------ resumo do widget
def _data(txt: str) -> date | None:
    try:
        return date.fromisoformat(str(txt)[:10])
    except ValueError:
        return None


def _variacao_do_dia(itens: list) -> dict:
    """Quanto a carteira andou hoje: cada papel pela variação do dia; renda fixa fica de fora (não tem pregão)."""
    delta = base = 0.0
    contados = 0
    for it in itens:
        v, atual = it.get("variacao_pct"), float(it.get("valor_atual") or 0)
        if it.get("classe") == "renda_fixa" or v is None or atual <= 0:
            continue
        ontem = atual / (1 + float(v) / 100)
        delta += atual - ontem
        base += ontem
        contados += 1
    return {"rs": round(delta, 2), "pct": round(delta / base * 100, 2) if base else None, "papeis": contados}


def _destaques(itens: list) -> dict:
    com = [i for i in itens if i.get("variacao_pct") is not None and i.get("classe") != "renda_fixa"]
    com.sort(key=lambda i: i["variacao_pct"])
    f = lambda i: {"ticker": i["ticker"], "pct": i["variacao_pct"]}
    return {"maior_alta": f(com[-1]) if com and com[-1]["variacao_pct"] > 0 else None,
            "maior_queda": f(com[0]) if com and com[0]["variacao_pct"] < 0 else None}


def _fechamento(itens: list, dia: dict):
    """Depois do pregão: quanto a carteira fez no dia e quem puxou para cima e para baixo, em reais."""
    agora = datetime.now()
    if agora.weekday() >= 5 or agora.hour + agora.minute / 60 < HORA_FECHAMENTO or dia.get("pct") is None:
        return None
    hoje = agora.strftime("%d/%m/%Y")
    if not any(str(i.get("horario_publico") or "").startswith(hoje) for i in itens):
        return None   # feriado ou cotação velha: não houve pregão hoje
    contrib = []
    for i in itens:
        v, atual = i.get("variacao_pct"), float(i.get("valor_atual") or 0)
        if i.get("classe") == "renda_fixa" or v is None or atual <= 0:
            continue
        contrib.append({"ticker": i["ticker"], "rs": round(atual - atual / (1 + float(v) / 100), 2), "pct": v})
    contrib.sort(key=lambda c: c["rs"])
    return {"data": agora.date().isoformat(), "rs": dia.get("rs"), "pct": dia.get("pct"),
            "sobe": contrib[-1] if contrib and contrib[-1]["rs"] > 0 else None,
            "desce": contrib[0] if contrib and contrib[0]["rs"] < 0 else None,
            "papeis": [c for c in reversed(contrib)]}


# ------------------------------------------------------------------ avisos do sistema (Mac e Windows)
def _brl(v) -> str:
    return "R$ " + f"{float(v or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _lista_curta(papeis: list, n: int = 3) -> str:
    """'MXRF11, HGLG11 e KNRI11' ou, com muitos (carteira de FII paga quase tudo no mesmo dia), 'MXRF11, HGLG11 e mais 8'."""
    papeis = list(papeis)
    if len(papeis) <= n:
        return ", ".join(papeis[:-1]) + (" e " if len(papeis) > 1 else "") + (papeis[-1] if papeis else "")
    return ", ".join(papeis[:n - 1]) + f" e mais {len(papeis) - (n - 1)}"


def avisos_novos() -> list:
    """Os avisos que ainda não saíram. Cada um sai uma vez só (guardado em widget_avisos.json).
    Com 'Valores em reais: escondidos', o aviso não mostra valor: aparece na tela de quem estiver perto."""
    r, cfg = resumo(esperar=False), ler_config()
    if not r.get("carteira"):
        return []
    mostra = cfg.get("valores") == "visiveis"
    v = lambda x: (" " + _brl(x)) if mostra else ""
    hoje = date.today()
    lista = []
    rd = r.get("renda") or {}
    if cfg["aviso_caiu"] == "sim" and rd.get("caiu_hoje"):
        papeis = _lista_curta(rd.get("caiu_hoje_papeis") or [])
        lista.append({"id": f"caiu:{hoje}", "titulo": "Caiu na conta" + (": " + _brl(rd["caiu_hoje"]) if mostra else ""),
                      "texto": f"Provento de {papeis} pago hoje."})
    if cfg["aviso_datacom"] == "sim":
        amanha = [dc for dc in r.get("data_com") or [] if dc.get("dias") == 1]
        if len(amanha) == 1:
            dc = amanha[0]
            pa = dc.get("por_acao")
            lista.append({"id": f"datacom:{dc['ticker']}:{dc['data_com']}", "titulo": f"Amanhã é a data com de {dc['ticker']}",
                          "texto": "Quem tiver o papel até amanhã recebe" + (f" R$ {pa:.4f}".replace(".", ",").rstrip("0") + " por cota" if pa and mostra else " o provento") + "."})
        elif amanha:   # fim de mês com FII: um aviso só, não um por papel
            tks = sorted({dc["ticker"] for dc in amanha})
            lista.append({"id": f"datacom:varios:{amanha[0]['data_com']}", "titulo": f"Amanhã é a data com de {len(tks)} papéis",
                          "texto": f"{_lista_curta(tks)}. Quem tiver até amanhã recebe o provento."})
    d = r.get("darf")
    if cfg["aviso_darf"] == "sim" and d and 0 <= (d.get("dias") or 99) <= 3:
        quando = "hoje" if d["dias"] == 0 else "amanhã" if d["dias"] == 1 else f"em {d['dias']} dias"
        lista.append({"id": f"darf:{d['vencimento']}", "titulo": f"DARF vence {quando}", "texto": f"Imposto de {d.get('mes')}{v(d.get('valor'))}. Código 6015."})
    f = r.get("fechamento")
    if cfg["aviso_fechamento"] == "sim" and f:
        sinal = "+" if (f.get("pct") or 0) >= 0 else "−"
        pct = f"{sinal}{abs(f['pct']):.2f}%".replace(".", ",")
        quem = f["sobe"] if (f.get("pct") or 0) >= 0 else f["desce"]
        lista.append({"id": f"fechamento:{f['data']}", "titulo": f"Fechamento: carteira {pct} hoje" + (f" ({sinal}{_brl(abs(f['rs']))[3:]})" if mostra else ""),
                      "texto": (f"{quem['ticker']} puxou o dia." if quem else "Dia de lado.")})
    try:
        feitos = json.loads(AVISOS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        feitos = {}
    novos = [a for a in lista if a["id"] not in feitos]
    if novos:
        limite = (hoje - timedelta(days=40)).isoformat()
        feitos = {k: d for k, d in feitos.items() if d >= limite}
        feitos.update({a["id"]: hoje.isoformat() for a in novos})
        try:
            AVISOS.parent.mkdir(parents=True, exist_ok=True)
            AVISOS.write_text(json.dumps(feitos), encoding="utf-8")
        except OSError:
            pass
    return novos


def posicao(ticker: str) -> dict:
    """O que o selo da extensão mostra num site de ações: a posição da pessoa nesse papel."""
    r, cfg = resumo(esperar=False), ler_config()
    tk = "".join(c for c in ticker.upper() if c.isalnum())[:12]
    p = (r.get("posicoes") or {}).get(tk)
    return {"ok": True, "ticker": tk, "tem": bool(p), "posicao": p, "valores": cfg.get("valores"),
            "ligado": cfg.get("selo_sites") == "sim", "ao_vivo": r.get("ao_vivo", False)}


# alertas que o widget já mostra na própria seção (Caindo na conta, Data com): não aparecem duas vezes
REPETIDOS_NO_WIDGET = {"pagamento_proximo", "data_com_proxima", "data_com"}


def montar_resumo() -> dict:
    hoje = date.today()
    rotas = {"estado": "/api/estado", "renda": "/api/bolsa/renda-carteira", "calendario": "/api/dividendos/calendario",
             "alertas": "/api/alertas", "imposto": "/api/imposto/apuracao", "bolsa": "/api/bolsa/sync",
             "historico": "/api/historico?periodo=3m"}
    with ThreadPoolExecutor(len(rotas)) as ex:
        futuros = {k: ex.submit(_get, r, 30) for k, r in rotas.items()}
        res, falhas = {}, []
        for k, fu in futuros.items():
            try:
                res[k] = fu.result()
            except Exception:
                falhas.append(k)
    out = {"gerado_em": datetime.now().isoformat(timespec="seconds"), "falhas": falhas}

    est = res.get("estado") or {}
    cart = est.get("carteira") or {}
    itens = cart.get("itens") or []
    r = cart.get("resumo") or {}
    if est:
        horarios = sorted({i.get("horario_publico") for i in itens if i.get("horario_publico")})
        out["carteira"] = {"total": r.get("total_atual"), "investido": r.get("total_investido"),
                           "lucro_rs": r.get("lucro_rs"), "lucro_pct": r.get("lucro_pct"),
                           "papeis": r.get("qtd_ativos"), "dia": _variacao_do_dia(itens), **_destaques(itens),
                           "cotacao_de": horarios[-1] if horarios else ""}
        macro = cart.get("macro") or {}
        out["mercado"] = {k: {"valor": (macro.get(k) or {}).get("valor"), "pct": (macro.get(k) or {}).get("variacao_pct")}
                          for k in ("ibov", "usd_brl", "selic", "ipca_12m")}
        # as maiores posições, para as logos empilhadas
        maiores = sorted((i for i in itens if i.get("classe") != "renda_fixa"), key=lambda i: -(i.get("valor_atual") or 0))
        out["carteira"]["maiores"] = [i["ticker"] for i in maiores[:4]]
        out["carteira"]["papeis"] = len(maiores)   # quantos papéis ao todo (as logos mostram 4 e "+N")
        # cada posição, para o selo da extensão nos sites de ações (só o que o selo mostra)
        out["posicoes"] = {str(i["ticker"]).upper(): {
            "ticker": i["ticker"], "nome": i.get("companhia") or i.get("nome"), "classe": i.get("classe_rotulo"),
            "quantidade": i.get("quantidade"), "preco_medio": i.get("preco_medio"), "preco": i.get("preco_referencia"),
            "valor_atual": i.get("valor_atual"), "lucro_rs": i.get("lucro_rs"), "lucro_pct": i.get("lucro_pct"),
            "peso_pct": i.get("peso_pct"), "dia_pct": i.get("variacao_pct")} for i in itens if i.get("ticker")}
        out["fechamento"] = _fechamento(itens, out["carteira"]["dia"])
        sinc = (est.get("bootstrap") or {})
        out["alertas_nao_lidos"] = est.get("alertas_nao_lidos") or 0
        out["preparando"] = None if sinc.get("status") in ("concluido", "", None) else {
            "etapa": sinc.get("etapa_atual"), "pct": sinc.get("progresso_pct")}

    # forma da curva dos últimos 3 meses. A reconstrução cobre só os papéis com histórico: o widget usa a série
    # para desenhar a curva e só mostra a variação em % quando ela cobre (quase) a carteira toda
    h = res.get("historico") or {}
    serie = [(p.get("data"), p.get("valor")) for p in (h.get("simulacao_retrospectiva") or []) if p.get("valor")]
    if len(serie) >= 5:
        cob = min((p.get("cobertura_pct") or 0) for p in h["simulacao_retrospectiva"])
        out["curva"] = {"pontos": [round(v, 2) for _, v in serie], "de": serie[0][0], "ate": serie[-1][0],
                        "cobertura": cob, "pct": round((serie[-1][1] / serie[0][1] - 1) * 100, 2) if cob >= 95 else None}

    b = res.get("bolsa") or {}
    if b and not b.get("completo"):
        out["memoria_bolsa"] = {"pct": b.get("progresso_pct"), "anos": b.get("anos_prontos"), "total": b.get("anos_total")}

    rd = res.get("renda") or {}
    if rd.get("ok"):
        proximos = [{"ticker": p["ticker"], "tipo": p.get("tipo"), "pagamento": p.get("pagamento"), "valor": p.get("valor"),
                     "estimado": bool(p.get("pagamento_estimado")) or not p.get("confirmado", True)}
                    for p in (rd.get("proximos") or []) if (_data(p.get("pagamento")) or hoje) >= hoje]
        proximos.sort(key=lambda p: p["pagamento"] or "9999")
        out["renda"] = {"mensal": rd.get("renda_mensal_atual") or rd.get("renda_mensal"), "doze_meses": rd.get("renda_12m"),
                        "dy": rd.get("dy_carteira"),
                        "a_receber": rd.get("a_receber_total"), "yoc": rd.get("yield_on_cost"),
                        "proximos": proximos[:80], "caiu_hoje": 0.0,
                        "meses": [{"mes": m.get("mes"), "valor": m.get("valor")} for m in (rd.get("meses") or [])][-12:]}
        for it in rd.get("itens") or []:   # renda de cada papel, para o selo
            pos = (out.get("posicoes") or {}).get(str(it.get("ticker")).upper())
            if pos is not None:
                pos.update(yoc=it.get("yield_on_cost"), renda_12m=it.get("renda_12m"), renda_mensal=it.get("renda_mensal_atual"),
                           anos_seguidos=it.get("anos_seguidos"))
        for pr in proximos:
            pos = (out.get("posicoes") or {}).get(str(pr["ticker"]).upper())
            if pos is not None and "proximo" not in pos:
                pos["proximo"] = pr

    # data com chegando: papéis da carteira com data com de hoje até daqui a 15 dias (comprar até lá garante o provento)
    cal = res.get("calendario") or {}
    vistos, data_com = set(), []
    for g in cal.get("grupos") or []:
        for ev in g.get("eventos") or []:
            dc = _data(ev.get("data_com"))
            if not dc or not (hoje <= dc <= hoje + timedelta(days=15)):
                continue
            chave = (ev.get("ticker"), ev.get("data_com"), ev.get("tipo_evento"))
            if chave in vistos:
                continue
            vistos.add(chave)
            data_com.append({"ticker": ev.get("ticker"), "data_com": ev.get("data_com"), "tipo": ev.get("tipo_evento"),
                             "por_acao": ev.get("valor_por_ativo"), "pagamento": ev.get("data_pagamento"),
                             "dias": (dc - hoje).days})
            # o que cai na conta hoje (o calendário guarda o pago do dia; a renda só lista o que ainda vem)
    hoje_iso, caiu = hoje.isoformat(), {}
    for g in cal.get("grupos") or []:
        for ev in g.get("eventos") or []:
            if str(ev.get("data_pagamento"))[:10] == hoje_iso and float(ev.get("quantidade_elegivel") or 0) > 0:
                caiu[ev.get("chave_dedup") or id(ev)] = (ev.get("ticker"), float(ev.get("valor_liquido") or 0))
    if "renda" in out:
        out["renda"]["caiu_hoje"] = round(sum(v for _, v in caiu.values()), 2)
        out["renda"]["caiu_hoje_papeis"] = sorted({t for t, _ in caiu.values()})
    data_com.sort(key=lambda e: e["data_com"])
    out["data_com"] = data_com[:5]

    al = res.get("alertas") or {}
    out["alertas"] = [{"titulo": d.get("titulo"), "mensagem": d.get("mensagem"), "ticker": d.get("ticker"),
                       "severidade": d.get("severidade"), "em": d.get("criado_em")}
                      for d in (al.get("disparos") or [])
                      if not d.get("lido") and d.get("tipo") not in REPETIDOS_NO_WIDGET][:3]

    # DARF que ainda vai vencer (o vencido pode já ter sido pago: o app não sabe, e o widget não insiste)
    imp = res.get("imposto") or {}
    darfs = []
    for m in imp.get("meses") or []:
        d = m.get("darf")
        if d and (_data(d.get("vencimento")) or hoje) >= hoje:
            darfs.append({"mes": m.get("mes"), "valor": d.get("valor"), "vencimento": d.get("vencimento"),
                          "dias": ((_data(d.get("vencimento")) or hoje) - hoje).days})
    out["darf"] = darfs[0] if darfs else None
    return out


def _guardar(dados: dict):
    with _trava:
        _resumo.update(dados=dados, em=time.time())
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        tmp.replace(CACHE)
    except OSError:
        pass


def renovar() -> bool:
    """Monta o resumo de novo (só com o app ligado). Uma renovação por vez."""
    if not _renovando.acquire(blocking=False):
        return False
    try:
        if fase() != "ligado":
            return False
        dados = montar_resumo()
        if "carteira" not in dados:
            return False
        # carteira vazia logo depois de uma cheia costuma ser o app ainda aquecendo (ou um cache velho):
        # só vale se vier vazia duas vezes seguidas
        with _trava:
            antes = (_resumo["dados"] or {}).get("carteira") or {}
        if not dados["carteira"].get("papeis") and antes.get("papeis"):
            _resumo["vazias"] = _resumo.get("vazias", 0) + 1
            if _resumo["vazias"] < 2:
                return False
        _resumo["vazias"] = 0
        _guardar(dados)
        return True
    finally:
        _renovando.release()


def _vigia():
    """Em segundo plano: com o app ligado, o resumo se renova a cada 30 s. Abrir o painel nunca espera a conta."""
    while True:
        try:
            renovar()
        except Exception:
            pass
        time.sleep(30)


def resumo(esperar: bool = True) -> dict:
    """O último resumo (renovado pelo vigia). Com o app desligado, o último retrato guardado em disco."""
    f = fase()
    with _trava:
        dados, idade = _resumo["dados"], time.time() - _resumo["em"]
    if f == "ligado" and (dados is None or idade > 45):
        if esperar and dados is None:   # sem nada para mostrar: espera a conta; com retrato, mostra e renova atrás
            renovar()
        else:
            threading.Thread(target=renovar, daemon=True).start()
        with _trava:
            dados, idade = _resumo["dados"], time.time() - _resumo["em"]
    if dados is None:
        try:
            dados = json.loads(CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dados = {}
    with _trava:
        erro = _estado["erro"]
    return {"ok": True, "fase": f, "ao_vivo": f == "ligado" and idade < 120, "erro": erro, **dados}


def titulo() -> dict:
    """Texto curto para a barra de menu e a bandeja."""
    r = resumo(esperar=False)   # a barra de menu pergunta toda hora: responde já com o que tem
    dia = ((r.get("carteira") or {}).get("dia") or {})
    pct = dia.get("pct")
    sinal = "▲" if (pct or 0) > 0 else "▼" if (pct or 0) < 0 else "■"
    marca = bool(r.get("alertas") or r.get("data_com") or r.get("darf") or (r.get("renda") or {}).get("caiu_hoje"))
    texto = f"{sinal} {abs(pct):.2f}%".replace(".", ",") if pct is not None else "—"
    out = {"fase": r["fase"], "texto": texto, "barra": texto, "modo": "dia",
           "direcao": "alta" if (pct or 0) > 0 else "queda" if (pct or 0) < 0 else "neutro",
           "ao_vivo": r.get("ao_vivo", False), "tem_novidade": marca}
    # a barra pode mostrar a renda do mês no lugar do dia: quem vive de dividendo olha o que entra, não o sobe e desce.
    # Só com os valores à mostra: com eles escondidos, o dia (que não é dinheiro) continua na barra.
    cfg = ler_config()
    if cfg.get("barra_mostra") == "renda" and cfg.get("valores") == "visiveis" and r.get("renda"):
        mes = time.strftime("%Y-%m")
        valor = next((m.get("valor") or 0 for m in (r["renda"].get("meses") or []) if m.get("mes") == mes), 0)
        out.update({"barra": "R$ " + f"{valor:,.0f}".replace(",", ".") + " no mês", "modo": "renda"})
    return out


# ------------------------------------------------------------------ servidor do widget
ABAS = {"overview", "carteira", "lancamentos", "dividendos", "radar-div", "imposto", "alertas", "metas", "pregao", "mercado", "ativo"}


CORES_LOGO = ["#3f73e0", "#13995a", "#d6402f", "#a855f7", "#f59e0b", "#0f766e", "#be185d", "#475569"]


def _logo_letras(tk: str) -> bytes:
    """Logo de reserva: as 4 letras do papel, numa cor que é sempre a mesma para o mesmo papel."""
    letras = "".join(c for c in tk if c.isalpha())[:4] or tk[:4] or "?"
    cor = CORES_LOGO[sum(map(ord, letras)) % len(CORES_LOGO)]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="{cor}"/>'
            f'<text x="32" y="38" text-anchor="middle" font-family="-apple-system,Segoe UI,sans-serif" font-size="{17 if len(letras) > 3 else 20}" '
            f'font-weight="700" fill="#fff">{letras}</text></svg>').encode()


class Handler(BaseHTTPRequestHandler):
    def parse_request(self):
        if not super().parse_request():
            return False
        # só o próprio widget: outro site no navegador não chega aqui (Host trocado ou Origin de fora)
        host, origin = self.headers.get("Host", "").lower(), self.headers.get("Origin")
        caminho = self.path.split("?")[0]
        extensao = origin in EXTENSOES and (
            (self.command == "GET" and (caminho in ("/api/titulo", "/api/fase") or caminho.startswith("/api/posicao/")))
            or (self.command == "POST" and caminho == "/api/abrir"))
        if host not in HOSTS or (origin and origin != "http://" + host and not extensao):
            self.send_error(403)
            return False
        return True

    def log_message(self, *a):
        return

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _arquivo(self, p: str):
        nome = p.rsplit("/", 1)[-1]
        if not nome or nome.startswith(".") or "\\" in nome:
            return self.send_error(404)
        pasta = {"fontes": AQUI / "fontes", "icones": RAIZ / "static" / "marca" / "icones"}.get(p.split("/")[1])
        alvo = (RAIZ / "static" / "marca" / "simbolo.svg") if p == "/marca.svg" else (pasta / nome if pasta else None)
        if not alvo or not alvo.is_file():
            return self.send_error(404)
        tipo = {".woff2": "font/woff2", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}.get(alvo.suffix, "application/octet-stream")
        b = alvo.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "max-age=86400")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/painel"):
            b = (AQUI / "painel.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p.startswith("/fontes/") or p.startswith("/icones/") or p == "/marca.svg":
            return self._arquivo(p)
        if p == "/api/resumo":
            return self._json(resumo())
        if p == "/api/titulo":
            return self._json(titulo())
        if p == "/api/config":
            return self._json(ler_config())
        if p.startswith("/logo/"):   # logo da empresa, pedida ao app (o widget não fala direto com ele)
            tk = "".join(c for c in p.rsplit("/", 1)[-1].upper() if c.isalnum())[:12]
            try:
                with _rede.open(f"{APP}/api/logo/{tk}", timeout=5) as r:
                    b = r.read()
            except OSError:
                b = _logo_letras(tk)
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
            self.send_header("Cache-Control", "max-age=604800")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if p == "/api/fase":
            return self._json({"fase": fase()})
        if p.startswith("/api/posicao/"):
            return self._json(posicao(p.rsplit("/", 1)[-1]))
        self.send_error(404)

    def do_POST(self):
        p = self.path.split("?")[0]
        if self.headers.get("X-Carteirada") != "widget":   # força o preflight: um formulário de outro site não passa
            return self.send_error(403)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except ValueError:
            body = {}
        if p == "/api/config":
            return self._json(salvar_config(body))
        if p == "/api/ligar":
            return self._json(ligar())
        if p == "/api/avisos":   # quem mostra os avisos (o app do Mac, a bandeja do Windows) pega e eles saem da fila
            return self._json({"avisos": avisos_novos()})
        if p == "/api/desligar":
            return self._json(desligar())
        if p == "/api/abrir":
            aba = str(body.get("aba") or "overview")
            ticker = "".join(c for c in str(body.get("ticker") or "").upper() if c.isalnum())[:12]
            if aba not in ABAS:
                aba = "overview"
            destino = APP + "/#/" + aba + ("/" + ticker if aba == "ativo" and ticker else "")

            def _abrir():
                if not app_responde():
                    ligar()
                    for _ in range(240):
                        if app_responde():
                            break
                        time.sleep(.5)
                webbrowser.open(destino)
            threading.Thread(target=_abrir, daemon=True).start()
            return self._json({"ok": True})
        self.send_error(404)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT_WIDGET), Handler)
    srv.daemon_threads = True
    if "--ligar" in sys.argv:
        ligar()
    try:   # o último retrato entra como ponto de partida (velho): serve de comparação e de tela até a primeira conta
        _resumo["dados"] = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    threading.Thread(target=_vigia, daemon=True, name="vigia").start()
    print(f"Widget do Carteirada em http://127.0.0.1:{PORT_WIDGET} (app em {APP})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
