"""Impressão digital barata de cada tipo de dado do app, para a tela se atualizar sozinha (sem F5).

A página pergunta a cada 15 s; o que mudou desde a última vez é recarregado só na tela que mostra aquilo.
Nada aqui calcula nada pesado: são MAX/COUNT em tabelas indexadas.
"""
from __future__ import annotations

import hashlib
import sqlite3

from db import conectar


def _h(*partes) -> str:
    return hashlib.sha1("|".join(str(p) for p in partes).encode()).hexdigest()[:10]


def _um(conn: sqlite3.Connection, sql: str):
    try:
        r = conn.execute(sql).fetchone()
        return tuple(r) if r else None
    except sqlite3.OperationalError:
        return None  # tabela ainda não existe numa instalação nova


def _chegadas() -> int:
    try:
        import vivo
        return vivo.chegadas()
    except Exception:
        return 0


def pulso_dados() -> dict:
    out: dict[str, str] = {}
    with conectar() as c:
        # início, carteira, barra macro, notícias: tudo o que vem de /api/estado
        out["estado"] = _h(
            _um(c, "SELECT MAX(atualizado_em) FROM cotacoes"),
            _um(c, "SELECT MAX(atualizado_em) FROM macro"),
            _um(c, "SELECT MAX(id) FROM noticias"),
            _um(c, "SELECT COUNT(*), MAX(id), TOTAL(quantidade), TOTAL(preco_medio) FROM ativos"),
            _um(c, "SELECT COUNT(*), MAX(id) FROM movimentacoes"),
            _um(c, "SELECT COUNT(*), MAX(rowid) FROM proventos"),
            _chegadas(),   # uma rotina trouxe histórico, balanço ou série nova: o gráfico do início refaz
        )
        out["alertas"] = _h(_um(c, "SELECT COUNT(*), MAX(id), TOTAL(lido) FROM alertas_disparos"),
                            _um(c, "SELECT COUNT(*), MAX(id) FROM alertas_regras"))
        out["mercado"] = _h(_um(c, "SELECT MAX(id) FROM rotinas_log WHERE processo IN ('memoria_mercado', 'proventos', 'fundamentos') AND status = 'ok'"))
    try:
        import bolsa_historica as bh
        import bolsa_ajuste as ba
        conn = bh.conectar()
        try:
            out["bolsa"] = _h(ba._versao_memoria(conn))
        finally:
            conn.close()
    except Exception:
        out["bolsa"] = ""
    return out
