"""Inflação (IPCA, desde 1980) e CDI (desde 1986) do Banco Central, guardados no banco da bolsa.

Servem para comparar qualquer investimento com a renda fixa e para mostrar valores em reais de hoje,
o que é obrigatório para olhar a bolsa antes do Plano Real.
"""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import date, datetime

URL_SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json&dataInicial={ini}&dataFinal={fim}"
SERIES = {
    "ipca": (433, 1980),  # % ao mês
    "cdi": (12, 1986),    # % ao dia
    "selic_mensal": (4390, 2000),   # % no mês (Selic acumulada no mês): juros de mora do DARF pago atrasado
}
PAUSAS_NOVA_TENTATIVA_S = (2, 5, 10, 0)   # quatro pedidos no máximo, com espera crescente entre eles


def _baixar(codigo: int, ini: date, fim: date) -> list[tuple[int, float]]:
    url = URL_SGS.format(codigo=codigo, ini=ini.strftime("%d/%m/%Y"), fim=fim.strftime("%d/%m/%Y"))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Carteirada)", "Accept": "application/json"})
    # o Banco Central de vez em quando devolve uma página vazia ou de erro no lugar dos dados (visto em 19/12/2026,
    # com o mesmo pedido funcionando segundos depois): espera um pouco e pede de novo antes de desistir
    dados, ultimo = None, None
    for espera in PAUSAS_NOVA_TENTATIVA_S:
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                dados = json.loads(r.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:        # janela sem nenhum valor publicado (mês que ainda não saiu)
                return []
            ultimo = e
        except (OSError, ValueError) as e:
            ultimo = e
        time.sleep(espera)
    if dados is None:
        raise RuntimeError(f"Banco Central não respondeu a série {codigo} ({ini:%m/%Y} a {fim:%m/%Y}): {str(ultimo)[:80]}")
    if not isinstance(dados, list):
        return []
    out = []
    for x in dados:
        try:
            d = datetime.strptime(x["data"], "%d/%m/%Y")
            out.append((int(d.strftime("%Y%m%d")), float(str(x["valor"]).replace(",", "."))))
        except (KeyError, ValueError):
            continue
    return out


def atualizar(conn: sqlite3.Connection, hoje: date | None = None) -> dict:
    """Baixa o que falta de cada série, em janelas de 10 anos (limite da API do BCB para séries diárias)."""
    hoje = hoje or date.today()
    resumo, falhas = {}, []
    for nome, (codigo, ano_ini) in SERIES.items():
        ult = conn.execute("SELECT MAX(data) FROM indicador WHERE serie = ?", (nome,)).fetchone()[0]
        inicio = datetime.strptime(str(ult), "%Y%m%d").date() if ult else date(ano_ini, 1, 1)
        n = 0
        ano = inicio.year
        try:
            while ano <= hoje.year:
                ini = max(inicio, date(ano, 1, 1))
                fim = min(hoje, date(ano + 9, 12, 31))
                regs = _baixar(codigo, ini, fim)
                with conn:
                    conn.executemany("INSERT OR REPLACE INTO indicador (serie, data, valor) VALUES (?,?,?)", [(nome, d, v) for d, v in regs])
                n += len(regs)
                ano += 10
        except Exception as e:   # o que já chegou fica gravado; a outra série segue e esta retoma de onde parou
            falhas.append(f"{nome}: {str(e)[:120]}")
        resumo[nome] = n
    if falhas:
        raise RuntimeError(" · ".join(falhas))
    return resumo


def selic_dos_meses(conn: sqlite3.Connection, meses: list[str]) -> tuple[float, bool]:
    """Soma das Selic mensais (% no mês) dos meses 'AAAA-MM' pedidos. Mês ainda sem taxa publicada usa a última
    conhecida, e a segunda resposta diz que houve estimativa."""
    if not meses:
        return 0.0, False
    linhas = dict(conn.execute("SELECT data / 100, valor FROM indicador WHERE serie = 'selic_mensal'").fetchall())
    if not linhas:
        return 0.0, True
    ultimo = linhas[max(linhas)]
    soma, estimado = 0.0, False
    for m in meses:
        chave = int(m[:4]) * 100 + int(m[5:7])
        if chave in linhas:
            soma += linhas[chave]
        else:
            soma += ultimo
            estimado = True
    return soma, estimado


def fator(conn: sqlite3.Connection, serie: str, de: int, ate: int) -> float | None:
    """Quanto R$ 1 vira entre duas datas (AAAAMMDD) pela série. IPCA conta meses cheios depois de `de`."""
    if serie == "ipca":
        # o IPCA de um mês vale do dia 1º; corrige do mês seguinte a `de` até o mês de `ate`
        ini = (de // 100) * 100 + 99
        fim = (ate // 100) * 100 + 1
        rows = conn.execute("SELECT valor FROM indicador WHERE serie='ipca' AND data > ? AND data <= ?", (ini, fim)).fetchall()
    else:
        rows = conn.execute("SELECT valor FROM indicador WHERE serie = ? AND data > ? AND data <= ?", (serie, de, ate)).fetchall()
    if not rows:
        # janela ainda sem índice publicado (aporte deste mês, IPCA do mês que não saiu): não corrige nada
        ult = conn.execute("SELECT MAX(data) FROM indicador WHERE serie = ?", (serie,)).fetchone()[0]
        if de >= ate:
            return 1.0
        if ult:
            atraso = (datetime.strptime(str(de), "%Y%m%d") - datetime.strptime(str(ult), "%Y%m%d")).days
            if serie == "ipca" and de // 100 >= ult // 100 and atraso <= 70:
                return 1.0
            if serie != "ipca" and de >= ult and atraso <= 10:
                return 1.0
        return None
    f = 1.0
    for (v,) in rows:
        f *= 1 + v / 100.0
    return f
