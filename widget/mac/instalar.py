"""Instala o widget do Carteirada na barra de menu do Mac.

    python3 widget/mac/instalar.py            # cria ~/Applications/Carteirada Widget.app e abre no login
    python3 widget/mac/instalar.py --remover  # tira tudo

Monta o app aqui mesmo, com o osacompile que vem no macOS: app criado no próprio Mac não é "baixado da
internet", então o Gatekeeper não bloqueia e não precisa de conta paga de desenvolvedor.
"""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
WIDGET = AQUI.parent
NOME = "Carteirada Widget"
ID = "br.carteirada.widget"
APP = Path.home() / "Applications" / f"{NOME}.app"
AGENTE = Path.home() / "Library" / "LaunchAgents" / f"{ID}.plist"


def fechar():
    subprocess.run(["osascript", "-e", f'tell application id "{ID}" to quit'], capture_output=True, timeout=10)
    subprocess.run(["pkill", "-f", f"{APP}/Contents/MacOS/"], capture_output=True)
    # o controle também: ao atualizar, o app novo sobe o controle novo; ao tirar, não sobra processo (o Carteirada segue)
    # -a: o instalador pode estar rodando dentro do Carteirada que este controle abriu (o pkill do Mac pula os "pais")
    subprocess.run(["pkill", "-a", "-f", str(WIDGET / "controle.py")], capture_output=True)


def remover():
    fechar()
    if AGENTE.exists():
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(AGENTE)], capture_output=True)
        AGENTE.unlink()
    shutil.rmtree(APP, ignore_errors=True)
    print("Widget removido.")


def instalar(dev: bool):
    config = {"python": sys.executable, "controle": str(WIDGET / "controle.py")}
    if dev:   # teste: leva a porta e o banco de agora para o controle
        config["env"] = {k: v for k, v in os.environ.items() if k.startswith("CARTEIRADA_")}
        config["teste"] = os.environ.get("CARTEIRADA_WIDGET_TESTE") == "1"   # cresce e volta sozinho, para conferir
    fonte = f"var CARTEIRADA_CONFIG = {json.dumps(config, ensure_ascii=False)};\n" + (AQUI / "barra.js").read_text(encoding="utf-8")
    fechar()
    shutil.rmtree(APP, ignore_errors=True)
    APP.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        js = Path(tmp) / "barra.js"
        js.write_text(fonte, encoding="utf-8")
        subprocess.run(["osacompile", "-l", "JavaScript", "-s", "-o", str(APP), str(js)], check=True)
    info = APP / "Contents" / "Info.plist"
    with info.open("rb") as f:
        p = plistlib.load(f)
    p.update({"CFBundleName": NOME, "CFBundleDisplayName": NOME, "CFBundleIdentifier": ID,
              "LSUIElement": True,   # sem ícone no Dock: vive na barra de menu
              "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True}})
    with info.open("wb") as f:
        plistlib.dump(p, f)
    # o ícone do Carteirada (aparece nos avisos e nos Ajustes do Mac) no lugar do ícone de script
    shutil.copyfile(AQUI / "icone.icns", APP / "Contents" / "Resources" / "applet.icns")
    # assinatura local (grátis): o macOS exige alguma assinatura depois de mexer no Info.plist
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(APP)], capture_output=True)

    AGENTE.parent.mkdir(parents=True, exist_ok=True)
    with AGENTE.open("wb") as f:
        # o próprio app (não o "open"), ligado ao bundle: o aviso do macOS e os Itens de Início mostram "Carteirada Widget"
        plistlib.dump({"Label": ID, "ProgramArguments": [str(APP / "Contents" / "MacOS" / "applet")],
                       "AssociatedBundleIdentifiers": [ID], "RunAtLoad": True, "ProcessType": "Interactive"}, f)
    subprocess.run(["open", "-g", str(APP)], check=True)
    print(f"Pronto: {APP}")
    print("O símbolo do Carteirada está na barra de menu e abre sozinho quando você entra no Mac.")


if __name__ == "__main__":
    if sys.platform != "darwin":
        sys.exit("Este instalador é do Mac. No Windows, use widget/windows.")
    remover() if "--remover" in sys.argv else instalar("--dev" in sys.argv)
