"""WhatsApp do usuário no Carteirada.

O app liga uma ponte local (whatsapp/ponte.mjs, Node + biblioteca Baileys) que conecta o WhatsApp do próprio usuário como
aparelho conectado. O usuário escolhe UMA conversa (o próprio número, uma pessoa ou um grupo) e é só nela que:
- os avisos chegam;
- as mensagens viram comando para o robô (src/robo.py), e por padrão só as mensagens do próprio dono.

A ponte só escuta em 127.0.0.1 e exige um segredo que nasce a cada vez que ela é ligada.
"""
import atexit
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

from db import get_config, set_config, get_db_path

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTA = os.path.join(RAIZ, "whatsapp")
COMANDO_INSTALAR = "npm install --prefix whatsapp"

_proc: subprocess.Popen | None = None
_segredo = ""
_trava = threading.Lock()


def _porta() -> int:
    return int(os.environ.get("PORT", "8765")) + 1000


def _sessao() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(get_db_path())), "whatsapp")


def instalado() -> bool:
    return os.path.isfile(os.path.join(PASTA, "node_modules", "baileys", "package.json"))


def tem_sessao() -> bool:
    return os.path.isfile(os.path.join(_sessao(), "credenciais", "creds.json"))


def _ligada() -> bool:
    return _proc is not None and _proc.poll() is None


def _chamar(caminho: str, corpo: dict | None = None, timeout: float = 8.0) -> dict:
    if not _ligada():
        return {"ok": False, "erro": "O WhatsApp está desligado."}
    req = urllib.request.Request(f"http://127.0.0.1:{_porta()}{caminho}", method="POST" if corpo is not None else "GET",
                                 data=json.dumps(corpo).encode("utf-8") if corpo is not None else None,
                                 headers={"Content-Type": "application/json", "X-Carteirada-Ponte": _segredo})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "erro": f"A ponte do WhatsApp não respondeu ({e})."}


def iniciar() -> dict:
    """Liga a ponte. Depois disso a tela pede o estado e mostra o QR ou o código de pareamento."""
    global _proc, _segredo
    if not instalado():
        return {"ok": False, "falta_instalar": True, "comando": COMANDO_INSTALAR,
                "erro": "Falta instalar a biblioteca do WhatsApp neste computador."}
    node = shutil.which("node")
    if not node:
        return {"ok": False, "erro": "O Node.js não está instalado neste computador."}
    with _trava:
        if _ligada():
            return {"ok": True, "ja_estava": True}
        os.makedirs(_sessao(), exist_ok=True)
        _segredo = secrets.token_urlsafe(32)
        env = {**os.environ, "CARTEIRADA_WPP_PORTA": str(_porta()), "CARTEIRADA_WPP_TOKEN": _segredo,
               "CARTEIRADA_WPP_SESSAO": _sessao(), "CARTEIRADA_WPP_APP": f"http://127.0.0.1:{os.environ.get('PORT', '8765')}"}
        log = open(os.path.join(_sessao(), "ponte.log"), "ab")
        _proc = subprocess.Popen([node, os.path.join(PASTA, "ponte.mjs")], cwd=PASTA, env=env, stdout=log, stderr=log)
    for _ in range(40):          # espera a ponte abrir a porta (até 4 s)
        time.sleep(0.1)
        if not _ligada():
            return {"ok": False, "erro": "A ponte do WhatsApp fechou ao ligar. Veja data/whatsapp/ponte.log."}
        if _chamar("/estado", timeout=1.0).get("ok"):
            break
    return {"ok": True}


def parar() -> None:
    global _proc
    if _ligada():
        _proc.terminate()
        try:
            _proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            _proc.kill()
    _proc = None


atexit.register(parar)


def iniciar_se_ja_conectou() -> None:
    """Na subida do app: se o WhatsApp já foi pareado antes, religa sozinho."""
    if instalado() and tem_sessao():
        threading.Thread(target=iniciar, daemon=True).start()


def destino() -> dict:
    return {"id": get_config("wpp_destino_id", ""), "nome": get_config("wpp_destino_nome", ""), "tipo": get_config("wpp_destino_tipo", "")}


def opcoes() -> dict:
    return {"comandos": get_config("wpp_comandos", "1") == "1", "outras_pessoas": get_config("wpp_outras_pessoas", "0") == "1",
            "esconder_valores": get_config("wpp_esconder_valores", "0") == "1"}


def estado() -> dict:
    base = {"ok": True, "instalado": instalado(), "comando_instalar": COMANDO_INSTALAR, "ligada": _ligada(), "tem_sessao": tem_sessao(),
            "estado": "desligado", "destino": destino(), "opcoes": opcoes()}
    if _ligada():
        r = _chamar("/estado", timeout=3.0)
        if r.get("ok"):
            base.update({k: r.get(k) for k in ("estado", "qr_imagem", "codigo", "eu", "motivo")})
        else:
            base.update(estado="erro", motivo=r.get("erro"))
    return base


def parear(numero: str) -> dict:
    return _chamar("/parear", {"numero": re.sub(r"\D", "", numero or "")}, timeout=20.0)


def conversas() -> dict:
    r = _chamar("/conversas")
    if r.get("ok") and r.get("eu"):
        r["eu"]["conversa"] = f"{r['eu'].get('numero')}@s.whatsapp.net"   # "mensagem para mim mesmo"
    return r


def definir_destino(conversa_id: str, nome: str = "", tipo: str = "") -> dict:
    cid = (conversa_id or "").strip()
    if not re.fullmatch(r"[\w.:\-]+@(s\.whatsapp\.net|g\.us|lid)", cid):
        return {"ok": False, "erro": "Escolha uma conversa da lista."}
    set_config("wpp_destino_id", cid)
    set_config("wpp_destino_nome", (nome or "").strip()[:80])
    set_config("wpp_destino_tipo", tipo if tipo in ("eu", "pessoa", "grupo") else ("grupo" if cid.endswith("@g.us") else "pessoa"))
    return {"ok": True, "destino": destino()}


def criar_grupo(nome: str) -> dict:
    r = _chamar("/grupo", {"nome": (nome or "Carteirada").strip()[:60]}, timeout=20.0)
    if r.get("ok") and r.get("id"):
        return definir_destino(r["id"], r.get("nome") or nome, "grupo")
    return r


def salvar_opcoes(body: dict) -> dict:
    for chave, campo in (("comandos", "wpp_comandos"), ("outras_pessoas", "wpp_outras_pessoas"), ("esconder_valores", "wpp_esconder_valores")):
        if chave in body:
            set_config(campo, "1" if body[chave] else "0")
    return {"ok": True, "opcoes": opcoes()}


def enviar(texto: str) -> dict:
    """Manda um texto para a conversa escolhida."""
    d = destino()
    if not d["id"]:
        return {"ok": False, "erro": "Escolha em qual conversa do WhatsApp os avisos chegam."}
    return _chamar("/enviar", {"conversa": d["id"], "texto": texto}, timeout=20.0)


def enviar_teste() -> dict:
    return enviar("Teste de aviso. Se você está lendo isto, o Carteirada está ligado nesta conversa.\nMande *ajuda* para ver o que eu faço.")


def desconectar() -> dict:
    r = _chamar("/sair", {}, timeout=15.0)
    time.sleep(0.5)
    parar()
    for chave in ("wpp_destino_id", "wpp_destino_nome", "wpp_destino_tipo"):
        set_config(chave, "")
    return {"ok": True, "detalhe": r.get("erro") or ""}


def _mesmo_numero(a: str, b: str) -> bool:
    limpa = lambda j: (j or "").split("@")[0].split(":")[0]
    return bool(limpa(a)) and limpa(a) == limpa(b)


def receber(body: dict, segredo: str) -> dict:
    """Mensagem que chegou no WhatsApp. Só vira comando se veio da conversa escolhida e de quem pode mandar."""
    if not _segredo or not secrets.compare_digest(segredo or "", _segredo):
        return {"ok": False, "erro": "não autorizado"}
    d, op = destino(), opcoes()
    if not d["id"] or not op["comandos"]:
        return {"ok": True}
    conversa, alt = str(body.get("conversa") or ""), str(body.get("conversa_alt") or "")
    if conversa != d["id"] and alt != d["id"] and not (d["tipo"] == "eu" and (_mesmo_numero(conversa, d["id"]) or _mesmo_numero(alt, d["id"]))):
        return {"ok": True}
    if not body.get("de_mim") and not op["outras_pessoas"]:
        return {"ok": True}      # outra pessoa falando no grupo: não é comando
    if body.get("audio") and not str(body.get("texto") or "").strip():
        return {"ok": True, "responder": "Ainda não entendo áudio. Escreva em texto, por exemplo: comprei 10 PETR4 a 40,50."}
    import robo
    r = robo.processar(str(body.get("texto") or ""), origem="whatsapp", remetente=str(body.get("nome") or ""))
    return {"ok": True, "responder": r.get("resposta") or ""}
