"""Inicia a cópia correta do Carteirada e oferece migração local opcional."""
import os
import sqlite3
import sys
import threading
import webbrowser
from pathlib import Path
from contextlib import closing
from urllib.request import build_opener, ProxyHandler

def copiar_banco(origem, destino):
    destino.parent.mkdir(parents=True,exist_ok=True)
    with destino.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(origem.resolve().as_uri()+"?mode=ro",uri=True)) as antigo, closing(sqlite3.connect(destino)) as novo:
            antigo.backup(novo)
            if novo.execute("PRAGMA quick_check").fetchone()[0]!="ok":
                raise RuntimeError("Falha na verificação do banco copiado.")
            novo.execute("SELECT ticker FROM ativos LIMIT 1")
            tabelas={r[0] for r in novo.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "alertas_fila_envio" in tabelas:
                novo.execute("UPDATE alertas_fila_envio SET status='expirado', motivo_falha='Fila da instalação anterior' WHERE status IN ('pendente','enviando')")
            if "alertas_canais_config" in tabelas:
                novo.execute("UPDATE alertas_canais_config SET ativo=0 WHERE canal='smtp'")
            novo.commit()
    except Exception:
        destino.unlink(missing_ok=True)
        raise

def abrir():
    root=Path(__file__).resolve().parent
    os.chdir(root)
    if str(root) not in sys.path:
        sys.path.insert(0,str(root))
    os.environ.setdefault("PORT","8765")
    url="http://127.0.0.1:"+str(int(os.environ["PORT"]))
    opener=build_opener(ProxyHandler({}))
    try:
        with opener.open(url+"/api/instancia",timeout=1) as resposta:
            if resposta.read(256).strip()==b'Carteirada-local-corrigido':
                webbrowser.open(url)
                return
    except OSError:
        pass
    import socket
    with socket.socket() as sock:
        sock.settimeout(1)
        if sock.connect_ex(("127.0.0.1",int(os.environ["PORT"])))==0:
            input("A porta já está em uso. Feche a cópia anterior com Ctrl+C e abra esta novamente. Pressione Enter para sair.")
            return
    novo=Path(os.environ.get("CARTEIRADA_DB_PATH", root/"data"/"carteirada.db"))
    antigo=Path.home()/"Desktop"/"carteirada"/"data"/"carteirada.db"
    if not novo.exists() and antigo.is_file() and "CARTEIRADA_DB_PATH" not in os.environ:
        print("Encontrei sua carteira em",antigo)
        print("A cópia preserva o original. O envio de e-mails fica pausado até salvar o SMTP novamente.")
        resposta=input("Copiar a carteira para cá? [S] sim, [N] começar em branco, Enter para sair: ").strip().lower()
        if resposta in ("s","sim"):
            copiar_banco(antigo,novo)
        elif resposta not in ("n","nao","não"):
            return
    import app
    def navegador():
        import time
        for _ in range(120):
            try:
                with opener.open(url+"/api/instancia",timeout=1) as r:
                    if r.read(256).strip()==b"Carteirada-local-corrigido":
                        webbrowser.open(url)
                        return
            except OSError:
                time.sleep(.25)
    threading.Thread(target=navegador,daemon=True).start()
    app.main()

if __name__=="__main__":
    abrir()
