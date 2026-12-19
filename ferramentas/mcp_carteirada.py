#!/usr/bin/env python3
"""Liga um app de IA que só fala MCP "por linha de comando" (stdio) ao Carteirada que está rodando neste computador.

Uso na configuração do app de IA:
    comando: python3 /caminho/para/carteirada/ferramentas/mcp_carteirada.py
    variável de ambiente: CARTEIRADA_CHAVE = a chave gerada em Alertas > Robôs de fora
    (opcional) CARTEIRADA_URL = http://127.0.0.1:8765/mcp
"""
import json
import os
import sys
import urllib.error
import urllib.request

URL = os.environ.get("CARTEIRADA_URL", "http://127.0.0.1:8765/mcp")
CHAVE = os.environ.get("CARTEIRADA_CHAVE", "")

for linha in sys.stdin:
    linha = linha.strip()
    if not linha:
        continue
    try:
        pedido = json.loads(linha)
        req = urllib.request.Request(URL, data=linha.encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {CHAVE}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            corpo = r.read().decode("utf-8").strip()
    except urllib.error.HTTPError as e:
        corpo = json.dumps({"jsonrpc": "2.0", "id": pedido.get("id") if isinstance(pedido, dict) else None,
                            "error": {"code": -32000, "message": f"O Carteirada recusou ({e.code}). Confira a chave em CARTEIRADA_CHAVE."}})
    except Exception as e:  # app fechado, JSON inválido etc.
        corpo = json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": f"Não consegui falar com o Carteirada em {URL}: {e}"}})
    if corpo:
        sys.stdout.write(corpo + "\n")
        sys.stdout.flush()
