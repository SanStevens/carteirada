"""O widget do Carteirada fora do navegador: barra de menu do Mac, bandeja do Windows e extensão do Chrome.

O app só chama os instaladores que ficam em widget/ (o mesmo que a pessoa rodaria no terminal) e conta como foi.
Tudo local: nada sai deste computador.
"""
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
WIDGET = RAIZ / "widget"
PORTA_WIDGET = 8766

_estado = {"rodando": False, "acao": None, "ok": None, "linhas": [], "fim": None}
_trava = threading.Lock()


def plataforma() -> str:
    if sys.platform == "darwin":
        return "mac"
    if os.name == "nt":
        return "windows"
    return "outro"


def _instalador() -> list | None:
    p = plataforma()
    if p == "mac" and (WIDGET / "mac" / "instalar.py").exists():
        return [sys.executable, str(WIDGET / "mac" / "instalar.py")]
    if p == "windows" and (WIDGET / "windows" / "instalar.ps1").exists():
        # -Python: o widget usa o mesmo Python que já roda o Carteirada (nada de instalar outro)
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(WIDGET / "windows" / "instalar.ps1"),
                "-Python", sys.executable]
    return None


def _instalado() -> bool:
    p = plataforma()
    if p == "mac":
        return (Path.home() / "Applications" / "Carteirada Widget.app").exists()
    if p == "windows":
        return (Path(os.environ.get("LOCALAPPDATA", "")) / "Carteirada" / "Widget" / "Carteirada Widget.exe").exists()
    return False


def _widget_responde() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORTA_WIDGET}/api/fase", timeout=0.6) as r:
            return r.status == 200
    except Exception:
        return False


def estado() -> dict:
    with _trava:
        tarefa = {k: (list(v) if isinstance(v, list) else v) for k, v in _estado.items()}
    tarefa["linhas"] = tarefa["linhas"][-8:]
    return {
        "plataforma": plataforma(),
        "disponivel": _instalador() is not None,
        "instalado": _instalado(),
        "ligado": _widget_responde(),
        "extensao": (WIDGET / "chrome" / "manifest.json").exists(),
        "pasta_extensao": str(WIDGET / "chrome"),
        "tarefa": tarefa,
    }


def _rodar(acao: str, cmd: list) -> None:
    linhas, ok = [], False
    try:
        extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        env = {k: v for k, v in os.environ.items() if not k.startswith("CARTEIRADA_")}   # o widget usa o Carteirada de sempre
        proc = subprocess.Popen(cmd, cwd=str(RAIZ), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", env=env, **extra)
        for linha in proc.stdout:
            linha = linha.strip()
            if linha:
                linhas.append(linha)
                with _trava:
                    _estado["linhas"] = linhas[-40:]
        ok = proc.wait(timeout=900) == 0
    except Exception as e:   # sem o instalador, sem permissão, tempo esgotado
        linhas.append(f"Não deu certo: {e}")
    with _trava:
        _estado.update({"rodando": False, "ok": ok, "linhas": linhas[-40:], "fim": time.time(), "acao": acao})


def iniciar(acao: str) -> dict:
    """acao: instalar | remover. Roda em segundo plano; a tela acompanha pelo estado()."""
    cmd = _instalador()
    if not cmd:
        return {"ok": False, "erro": "Não achei o instalador do widget para este sistema."}
    if acao == "remover":
        cmd = cmd + (["--remover"] if plataforma() == "mac" else ["-Remover"])
    elif acao != "instalar":
        return {"ok": False, "erro": "Ação desconhecida."}
    with _trava:
        if _estado["rodando"]:
            return {"ok": False, "erro": "Já tem uma instalação em andamento."}
        _estado.update({"rodando": True, "acao": acao, "ok": None, "linhas": [], "fim": None})
    threading.Thread(target=_rodar, args=(acao, cmd), daemon=True).start()
    return {"ok": True}


def abrir_extensao() -> dict:
    """Abre a pasta da extensão (para escolher em "Carregar sem compactação") e a página de extensões do Chrome."""
    pasta = WIDGET / "chrome"
    if not (pasta / "manifest.json").exists():
        return {"ok": False, "erro": "A pasta da extensão não está aqui."}
    try:
        if plataforma() == "mac":
            subprocess.run(["open", str(pasta)], timeout=10)
            subprocess.run(["open", "-a", "Google Chrome", "chrome://extensions"], timeout=10, capture_output=True)
        elif plataforma() == "windows":
            os.startfile(str(pasta))   # noqa: S606 (pasta do próprio app)
            subprocess.run(["cmd", "/c", "start", "", "chrome", "chrome://extensions"], timeout=10, capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            subprocess.run(["xdg-open", str(pasta)], timeout=10)
    except Exception as e:
        return {"ok": False, "erro": f"Não consegui abrir: {e}"}
    return {"ok": True, "pasta": str(pasta)}
