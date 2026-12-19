"""Porta para o bot do próprio usuário (ChatGPT, Grok, Claude, um script): API simples e MCP.

Fica fechada até o usuário gerar uma chave na tela de Alertas. A chave aparece uma vez; o banco guarda só o resumo
(hash) dela. Com a chave, o bot consulta a carteira e, se o usuário deixar, lança compra e venda pela mesma regra da tela.
"Compra" e "venda" aqui são anotações na carteira: o Carteirada não envia ordem para corretora.
"""
import hashlib
import json
import secrets

from db import get_config, set_config
import robo

VERSOES_MCP = ("2025-06-18", "2025-03-26", "2024-11-05")


def estado() -> dict:
    return {"ok": True, "ligado": bool(get_config("bot_chave_hash", "")), "criada_em": get_config("bot_chave_criada_em", ""),
            "pode_lancar": get_config("bot_pode_lancar", "1") == "1", "final": get_config("bot_chave_final", "")}


def gerar_chave() -> dict:
    from db import agora_iso
    chave = "cart_" + secrets.token_urlsafe(32)
    set_config("bot_chave_hash", hashlib.sha256(chave.encode()).hexdigest())
    set_config("bot_chave_final", chave[-4:])
    set_config("bot_chave_criada_em", agora_iso())
    return {**estado(), "chave": chave}


def desligar() -> dict:
    for c in ("bot_chave_hash", "bot_chave_final", "bot_chave_criada_em"):
        set_config(c, "")
    return estado()


def salvar_opcoes(body: dict) -> dict:
    if "pode_lancar" in body:
        set_config("bot_pode_lancar", "1" if body["pode_lancar"] else "0")
    return estado()


def autorizado(cabecalho_authorization: str) -> bool:
    guardado = get_config("bot_chave_hash", "")
    chave = (cabecalho_authorization or "").removeprefix("Bearer ").strip()
    return bool(guardado and chave) and secrets.compare_digest(hashlib.sha256(chave.encode()).hexdigest(), guardado)


ESCREVEM = {"compra", "venda", "desfazer", "mensagem"}


def acao(body: dict) -> dict:
    a = str(body.get("acao") or "").lower()
    if a in ESCREVEM and get_config("bot_pode_lancar", "1") != "1":
        return {"ok": False, "erro": "Este Carteirada está em modo só consulta para bots. O dono pode liberar lançamentos na tela de Alertas."}
    return robo.executar(body, origem="bot")


_TK = {"ticker": {"type": "string", "description": "Código do ativo na B3, ex.: PETR4"}}
_OPER = {"type": "object", "required": ["ticker", "quantidade", "preco"], "properties": {
    **_TK, "quantidade": {"type": "number"}, "preco": {"type": "number", "description": "Preço por unidade, em reais"},
    "data": {"type": "string", "description": "AAAA-MM-DD; sem isso, hoje"}}}
FERRAMENTAS = [
    {"name": "carteira_resumo", "description": "Resumo da carteira do usuário: total, aplicado, resultado e maiores posições.", "inputSchema": {"type": "object", "properties": {}}, "_acao": "carteira"},
    {"name": "posicao", "description": "Quantidade, preço médio e resultado de um ativo da carteira.", "inputSchema": {"type": "object", "required": ["ticker"], "properties": _TK}, "_acao": "posicao"},
    {"name": "cotacao", "description": "Cotação e variação do dia de um ativo da B3.", "inputSchema": {"type": "object", "required": ["ticker"], "properties": _TK}, "_acao": "cotacao"},
    {"name": "proventos", "description": "Proventos do ano e a receber, com e sem imposto de renda.", "inputSchema": {"type": "object", "properties": {}}, "_acao": "proventos"},
    {"name": "conferir_provento", "description": "Confere se o valor que caiu na conta bate com o provento esperado (com e sem imposto de renda).",
     "inputSchema": {"type": "object", "required": ["ticker"], "properties": {**_TK, "valor": {"type": "number", "description": "Valor recebido, em reais"}}}, "_acao": "conferir_provento"},
    {"name": "analisar", "description": "Números que o Carteirada calculou sobre um ativo (ou a carteira, sem ticker) para analisar junto com o usuário. É análise, nunca recomendação de compra ou venda.",
     "inputSchema": {"type": "object", "properties": {**_TK, "pergunta": {"type": "string"}}}, "_acao": "analisar"},
    {"name": "registrar_compra", "description": "Anota uma compra na carteira do usuário. Não envia ordem para corretora.", "inputSchema": _OPER, "_acao": "compra"},
    {"name": "registrar_venda", "description": "Anota uma venda na carteira do usuário. Não envia ordem para corretora.", "inputSchema": _OPER, "_acao": "venda"},
    {"name": "desfazer_ultimo_lancamento", "description": "Apaga o último lançamento feito por bot.", "inputSchema": {"type": "object", "properties": {}}, "_acao": "desfazer"},
    {"name": "mensagem", "description": "Manda uma frase em português para o robô do Carteirada, como no WhatsApp (ex.: 'comprei 10 PETR4 a 40,50').",
     "inputSchema": {"type": "object", "required": ["texto"], "properties": {"texto": {"type": "string"}}}, "_acao": "mensagem"},
]


def mcp(msg) -> dict | list | None:
    """Servidor MCP mínimo (JSON-RPC por HTTP): initialize, tools/list, tools/call e ping. Notificação não tem resposta."""
    if isinstance(msg, list):
        saida = [r for r in (mcp(m) for m in msg) if r is not None]
        return saida or None
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Pedido inválido"}}
    mid, metodo, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None
    ok = lambda resultado: {"jsonrpc": "2.0", "id": mid, "result": resultado}
    if metodo == "initialize":
        pedida = str(params.get("protocolVersion") or "")
        return ok({"protocolVersion": pedida if pedida in VERSOES_MCP else VERSOES_MCP[0], "capabilities": {"tools": {}},
                   "serverInfo": {"name": "carteirada", "version": "1.0.0"},
                   "instructions": "Carteira de investimentos local do usuário. Analise junto com ele; não recomende compra ou venda. Registrar compra ou venda é anotação na carteira, não ordem em corretora."})
    if metodo == "ping":
        return ok({})
    if metodo == "tools/list":
        return ok({"tools": [{k: v for k, v in f.items() if not k.startswith("_")} for f in FERRAMENTAS]})
    if metodo == "tools/call":
        f = next((x for x in FERRAMENTAS if x["name"] == params.get("name")), None)
        if not f:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"Ferramenta desconhecida: {params.get('name')}"}}
        r = acao({**(params.get("arguments") or {}), "acao": f["_acao"]})
        texto = r.get("resposta") or r.get("erro") or ""
        if r.get("dados"):
            texto += "\n\nDados:\n" + json.dumps(r["dados"], ensure_ascii=False, default=str)
        return ok({"content": [{"type": "text", "text": texto}], "isError": not r.get("ok")})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Método não suportado: {metodo}"}}
