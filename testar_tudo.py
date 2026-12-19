#!/usr/bin/env python3
"""Suite de testes reais do Carteirada (endpoints, 5 classes, fundamentos, crises, PDFs)."""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8765"


def req(path, method="GET", body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(r, timeout=25) as resp:
        raw = resp.read()
        return resp.status, raw


def main():
    erros = []

    # 1) Paginas estaticas
    for p in ("/", "/style.css", "/app.js"):
        st, raw = req(p)
        assert st == 200 and len(raw) > 500, f"Falha em {p}: {st}"
    print("[OK] Paginas estaticas (/, /style.css, /app.js)")

    # 2) Atualiza tudo (cotacoes, macro, fundamentos, serie, noticias)
    st, raw = req("/api/atualizar", "POST")
    upd = json.loads(raw.decode("utf-8"))
    assert st == 200 and upd.get("ok"), f"Falha /api/atualizar: {upd}"
    print(f"[OK] Atualizacao completa: {upd.get('atualizados')} ativos, {upd.get('fundamentos_atualizados')} fundamentos, {upd.get('macro_atualizados')} macro")

    # 3) Testa adicionar 5 tipos de investimento + verificar preco + limpar
    testes = [
        {"ticker": "BBAS3", "nome": "BB (teste-auto)", "classe": "acao_br", "setor": "Bancos", "quantidade": 10, "preco_medio": 14.5},
        {"ticker": "MXRF11", "nome": "MXRF (teste-auto)", "classe": "fii", "setor": "Papel", "quantidade": 10, "preco_medio": 9.0},
        {"ticker": "AAPL", "nome": "Apple (teste-auto)", "classe": "exterior", "setor": "Tech EUA", "quantidade": 1, "preco_medio": 1800.0},
        {"ticker": "BTC", "nome": "Bitcoin (teste-auto)", "classe": "cripto", "setor": "Cripto", "quantidade": 0.001, "preco_medio": 240000.0},
        {"ticker": "CDB-TESTE", "nome": "CDB (teste-auto)", "classe": "renda_fixa", "setor": "Renda Fixa", "quantidade": 1, "preco_medio": 1000.0, "indexador": "CDI", "taxa_anual": 110},
    ]
    for t in testes:
        st, _ = req("/api/ativos", "POST", t)
        assert st == 200

    req("/api/atualizar", "POST")
    st, raw = req("/api/estado")
    est = json.loads(raw.decode("utf-8"))
    ids = []
    for it in est["carteira"]["itens"]:
        if "(teste-auto)" in it["nome"]:
            ids.append(it["id"])
            if it["classe"] != "renda_fixa" and it["preco_publico"] is None:
                erros.append(f"Sem preco para {it['ticker']} ({it['classe']})")
    for aid in ids:
        req(f"/api/ativos/{aid}", "DELETE")
    assert len(ids) == 5, f"Esperava 5 ativos de teste, achei {len(ids)}"
    print("[OK] CRUD + cotacao real das 5 classes (Acao BR, FII, Exterior EUA, Cripto, Renda Fixa)")

    # 4) Fundamentos reais (Lobos)
    funds = est.get("fundamentos") or []
    assert len(funds) >= 3, f"Poucos fundamentos: {len(funds)}"
    print(f"[OK] Fundamentos dos Lobos automaticos: {[f['ticker'] for f in funds]}")

    # 5) Crises historicas (18) + Botao Agora + V2 endpoints
    st, raw_ag = req("/api/agora")
    ag = json.loads(raw_ag.decode("utf-8"))
    assert len(ag.get("simulacoes") or []) == 5
    st, raw_cr = req("/api/crises")
    cr = json.loads(raw_cr.decode("utf-8"))
    assert len(cr.get("crises") or []) == 18, f"Esperava 18 crises, achei {len(cr.get('crises') or [])}"
    st, raw_ln = req("/api/lentes?ticker=PETR4")
    ln = json.loads(raw_ln.decode("utf-8"))
    assert ln.get("ok") and "graham" in ln.get("metodologias", {}) and "piotroski" in ln.get("metodologias", {})
    st, raw_ch = req("/api/simular-choque", "POST", {"brent_pct": 40, "selic_pp": 2})
    ch = json.loads(raw_ch.decode("utf-8"))
    assert ch.get("ok") and "detalhes" in ch
    st, raw_sm = req("/api/semelhanca")
    sm = json.loads(raw_sm.decode("utf-8"))
    assert sm.get("status") in ("CALCULADO", "INDISPONIVEL")
    st, raw_rt = req("/api/rotinas")
    rt = json.loads(raw_rt.decode("utf-8"))
    assert "processos" in rt
    print("[OK] Simulador 'Agora' + Choque Dinamico + 18 Crises + Cruzamento Lentes + Semelhanca Macro + Rotinas")

    # 6) Scanner de documento / alerta de risco + limpeza
    st, raw_doc = req(
        "/api/documentos",
        "POST",
        {
            "ticker": "VGIA11",
            "titulo": "Teste Automatizado",
            "texto": "O fundo anunciou rendimento por cota de R$ 0,13 e informou inadimplencia de uma parcela do CRA em execucao de garantia.",
        },
    )
    doc = json.loads(raw_doc.decode("utf-8"))
    assert doc.get("ok") and len(doc.get("alertas") or []) >= 2, f"Falha scanner doc: {doc}"
    req(f"/api/documentos/{doc['id']}", "DELETE")
    print(f"[OK] Scanner de PDFs/Comunicados detectou {len(doc['alertas'])} alertas e limpou o teste")

    if erros:
        print("FALHAS:", erros)
        sys.exit(1)
    print("\nTUDO VERDE! Carteirada 100% operacional.")


if __name__ == "__main__":
    main()
