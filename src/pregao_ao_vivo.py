"""Pregão ao vivo: negócios da B3 (times & trades) sem conta em corretora.

Fonte: arquivos públicos de "Negócios à vista" da própria B3.
  - Por ativo, no dia (atualizado ao longo do pregão):
      https://drp.b3.com.br/rapinegocios/tickercsv/{TICKER}/{AAAA-MM-DD}
  - Mercado inteiro de um dia (últimos ~20 pregões):
      https://drp.b3.com.br/rapinegocios/tickercsv/{AAAA-MM-DD}?type=2

O arquivo traz cada negócio: preço, quantidade, horário (ms), id do negócio e
códigos das corretoras compradora e vendedora. Não traz o livro de ofertas.

Fluxo: o MonitorPregao consulta a B3 periodicamente (HEAD barato; GET só quando
o arquivo mudou), guarda os negócios novos no SQLite, recalcula os agregados e
publica eventos para quem estiver ouvindo (SSE em /api/pregao/stream).
"""
from __future__ import annotations

import io
import json
import queue
import re
import threading
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

try:
    from zoneinfo import ZoneInfo
    TZ_B3 = ZoneInfo("America/Sao_Paulo")
except Exception:  # pragma: no cover - sem tzdata
    TZ_B3 = None

from db import conectar

URL_ATIVO = "https://drp.b3.com.br/rapinegocios/tickercsv/{ticker}/{data}"
USER_AGENT = "Carteirada/3.4 (open-source; uso pessoal)"
COLUNAS = [
    "DataReferencia", "CodigoInstrumento", "AcaoAtualizacao", "PrecoNegocio",
    "QuantidadeNegociada", "HoraFechamento", "CodigoIdentificadorNegocio",
    "TipoSessaoPregao", "DataNegocio", "CodigoParticipanteComprador",
    "CodigoParticipanteVendedor",
]
URL_COTACAO = "https://cotacao.b3.com.br/mds/api/v1/instrumentQuotation/{ticker}"
URL_MINUTOS = "https://cotacao.b3.com.br/mds/api/v1/DailyFluctuationHistory/{ticker}"
ATRASO_COTACAO_S = 15 * 60   # o site de cotações da B3 mostra preço com 15 min de atraso (medido em 18/12/2026)
INTERVALO_COTACAO_S = 8      # a cotação muda a cada ~10 s
INTERVALO_MINUTOS_S = 60     # a série minuto a minuto ganha um ponto por minuto
INTERVALO_ARQUIVO_S = 60     # o arquivo de negócios sai poucas vezes por dia (medido em 18/12/2026: 06:23, 10:23, 14:24): não adianta perguntar a cada 15 s
INTERVALO_PREGAO_S = 10
INTERVALO_FORA_S = 300
# Depois desse horário, se o arquivo do dia ainda é um retrato parcial, buscamos o fechamento oficial
HORA_FECHAMENTO_OFICIAL = (18, 10)
REVISAR_DIA_PARCIAL_S = 3600
MAX_ATIVOS = 12


# ---------------------------------------------------------------- tempo

def agora_b3() -> datetime:
    return datetime.now(TZ_B3) if TZ_B3 else datetime.now()


def em_pregao(momento: datetime | None = None) -> bool:
    """B3 negociando agora pelo calendário publicado para o dia (feriado, pregão reduzido, horário de verão americano).
    Sem calendário: janela ampla 9:45–18:30 em dias úteis, só como reserva."""
    if momento is None:
        try:
            from preco import estado_mercado
            est = estado_mercado("b3")
            if est != "não confirmado":
                return est in ("aberto", "pré-abertura", "leilão de abertura", "leilão de fechamento", "pós-fechamento", "after-market")
        except Exception:
            pass
    m = momento or agora_b3()
    if m.weekday() >= 5:
        return False
    minutos = m.hour * 60 + m.minute
    return 9 * 60 + 45 <= minutos <= 18 * 60 + 30


def hora_para_ms(hhmmssmmm: str) -> int:
    s = hhmmssmmm.strip().zfill(9)
    return ((int(s[0:2]) * 60 + int(s[2:4])) * 60 + int(s[4:6])) * 1000 + int(s[6:9])


def ms_para_hora(ms: int, com_ms: bool = False) -> str:
    seg, mil = divmod(int(ms), 1000)
    h, resto = divmod(seg, 3600)
    mi, se = divmod(resto, 60)
    base = f"{h:02d}:{mi:02d}:{se:02d}"
    return f"{base}.{mil:03d}" if com_ms else base


# ---------------------------------------------------------------- parse

def parse_negocios(texto: str) -> list[dict]:
    """Converte o TXT da B3 em negócios. Remove os cancelados (AcaoAtualizacao != 0
    marca correções; um id cancelado é retirado da lista)."""
    linhas = texto.splitlines()
    if not linhas:
        return []
    cab = [c.strip() for c in linhas[0].split(";")]
    idx = {nome: cab.index(nome) for nome in COLUNAS if nome in cab}
    faltando = [c for c in ("PrecoNegocio", "QuantidadeNegociada", "HoraFechamento", "CodigoIdentificadorNegocio") if c not in idx]
    if faltando:
        raise ValueError("Formato inesperado do arquivo da B3; colunas ausentes: " + ", ".join(faltando))
    validos: dict[str, dict] = {}
    cancelados: set[str] = set()
    for linha in linhas[1:]:
        if not linha.strip():
            continue
        p = linha.split(";")
        if len(p) < len(cab):
            continue
        nid = p[idx["CodigoIdentificadorNegocio"]].strip()
        acao = p[idx["AcaoAtualizacao"]].strip() if "AcaoAtualizacao" in idx else "0"
        if acao not in ("0", ""):
            cancelados.add(nid)
            continue
        validos[nid] = {
            "id": int(nid) if nid.isdigit() else nid,
            "ms": hora_para_ms(p[idx["HoraFechamento"]]),
            "preco": float(p[idx["PrecoNegocio"]].replace(",", ".")),
            "qtd": int(p[idx["QuantidadeNegociada"]]),
            "comprador": p[idx["CodigoParticipanteComprador"]].strip() if "CodigoParticipanteComprador" in idx else "",
            "vendedor": p[idx["CodigoParticipanteVendedor"]].strip() if "CodigoParticipanteVendedor" in idx else "",
            "sessao": p[idx["TipoSessaoPregao"]].strip() if "TipoSessaoPregao" in idx else "1",
        }
    for nid in cancelados:
        validos.pop(nid, None)
    return sorted(validos.values(), key=lambda n: (n["ms"], n["id"] if isinstance(n["id"], int) else 0))


def ler_zip_negocios(conteudo: bytes) -> tuple[list[dict], str]:
    with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
        nomes = [n for n in z.namelist() if n.lower().endswith(".txt")]
        if not nomes:
            raise ValueError("ZIP da B3 sem arquivo .txt")
        nome = nomes[0]
        texto = z.read(nome).decode("latin1")
    return parse_negocios(texto), nome


# ---------------------------------------------------------------- download

def _req(url: str, metodo: str = "GET", timeout: int = 30):
    r = urllib.request.Request(url, method=metodo, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(r, timeout=timeout)


def consultar_versao(ticker: str, dia: date) -> str | None:
    """HEAD: devolve o Last-Modified/nome do arquivo, ou None se não existe (404)."""
    url = URL_ATIVO.format(ticker=ticker.upper(), data=dia.isoformat())
    try:
        with _req(url, "HEAD", timeout=15) as resp:
            return (resp.headers.get("Last-Modified") or "") + "|" + (resp.headers.get("Content-Disposition") or "")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


# ---------------------------------------------------------------- cotação contínua (site de cotações da B3)
#
# O arquivo de negócios (um a um, com corretoras) sai em lotes poucas vezes por dia (medido em 18/12/2026: 06:23, 10:23, 14:24). O site de cotações da B3 tem o
# preço andando a cada ~10 s e a série minuto a minuto do dia, os dois com 15 min de atraso fixo. O painel usa
# os dois: preço, máxima, mínima e gráfico pela cotação; negócios, corretoras e agressão pelo arquivo.

def _json(url: str, timeout: int = 10) -> dict:
    with _req(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def interpretar_cotacao(d: dict) -> dict | None:
    try:
        tr = (d.get("Trad") or [None])[0]
        q = tr["scty"]["SctyQtn"]
        quando = datetime.strptime(d["Msg"]["dtTm"], "%Y-%m-%d %H:%M:%S")
    except (TypeError, KeyError, IndexError, ValueError):
        return None
    if q.get("curPrc") in (None, 0):
        return None
    dado = quando - timedelta(seconds=ATRASO_COTACAO_S)
    return {
        "data": quando.date().isoformat(), "ultimo": float(q["curPrc"]),
        "abertura": q.get("opngPric"), "maxima": q.get("maxPric"), "minima": q.get("minPric"), "media": q.get("avrgPric"),
        "variacao_pct": round(float(q["prcFlcn"]), 2) if q.get("prcFlcn") is not None else None,
        "negocios": tr.get("ttlQty"), "hora_dado": dado.strftime("%H:%M:%S"),
        "ms_dado": ((dado.hour * 60 + dado.minute) * 60 + dado.second) * 1000, "consultado": quando.strftime("%H:%M:%S"),
    }


def interpretar_minutos(d: dict) -> list[dict]:
    try:
        pts = d["TradgFlr"]["scty"]["lstQtn"]
        dia = d["TradgFlr"]["date"]
    except (TypeError, KeyError):
        return []
    out = []
    for p in pts:
        try:
            h, m, _ = (int(x) for x in p["dtTm"].split(":"))
            out.append({"data": dia, "ms": (h * 60 + m) * 60_000, "c": float(p["closPric"])})
        except (KeyError, ValueError, TypeError):
            continue
    return out


def consultar_cotacao(ticker: str) -> dict | None:
    return interpretar_cotacao(_json(URL_COTACAO.format(ticker=ticker.upper())))


def consultar_minutos(ticker: str) -> list[dict]:
    return interpretar_minutos(_json(URL_MINUTOS.format(ticker=ticker.upper())))


def estender_com_minutos(candles: list[dict], pontos: list[dict], minutos: int = 1, ultimo_ms: int | None = None) -> list[dict]:
    """Depois do último negócio do arquivo, o gráfico segue com a série por minuto da cotação. Ela só traz o
    fechamento de cada minuto: a vela nova vai de fechamento a fechamento e sai marcada "so_fechamento"."""
    passo = 60_000 * max(1, int(minutos))
    if ultimo_ms is not None:
        corte = (ultimo_ms // 60_000) * 60_000
    else:
        corte = candles[-1]["t"] + passo - 60_000 if candles else -1
    out = [dict(c) for c in candles]
    ant = out[-1]["c"] if out else None
    for p in pontos:
        if p["ms"] <= corte:
            continue  # minuto já coberto pelos negócios do arquivo
        b = (p["ms"] // passo) * passo
        if out and out[-1]["t"] == b:
            v = out[-1]  # mesma vela (5/15 min): continua com o fechamento novo
            v["h"], v["l"], v["c"] = max(v["h"], p["c"]), min(v["l"], p["c"]), p["c"]
            v["com_cotacao"] = True
        else:
            o = ant if ant is not None else p["c"]
            out.append({"t": b, "hora": ms_para_hora(b)[:5], "o": o, "h": max(o, p["c"]), "l": min(o, p["c"]), "c": p["c"],
                        "v": 0, "fin": 0.0, "n": 0, "saldo": 0, "so_fechamento": True})
        ant = p["c"]
    return out


def retrato_do_arquivo(versao: str | None) -> str | None:
    """A B3 publica o dia corrente em retratos: 17-12-2026_NEGOCIOSAVISTA_PETR4_1745.zip = negócios até 17:45.
    O arquivo final (completo, com leilão de fechamento) sai sem o sufixo de horário, no dia seguinte."""
    m = re.search(r"_(\d{2})(\d{2})\.zip", versao or "")
    return f"{m.group(1)}:{m.group(2)}" if m else None


def baixar_negocios(ticker: str, dia: date) -> dict | None:
    url = URL_ATIVO.format(ticker=ticker.upper(), data=dia.isoformat())
    try:
        with _req(url, "GET", timeout=60) as resp:
            conteudo = resp.read()
            versao = (resp.headers.get("Last-Modified") or "") + "|" + (resp.headers.get("Content-Disposition") or "")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    negocios, nome = ler_zip_negocios(conteudo)
    return {"negocios": negocios, "arquivo": nome, "versao": versao}


# ---------------------------------------------------------------- banco

def garantir_tabelas() -> None:
    with conectar() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS negocios_b3 (
                ticker TEXT NOT NULL,
                data TEXT NOT NULL,
                negocio_id INTEGER NOT NULL,
                ms INTEGER NOT NULL,
                preco REAL NOT NULL,
                qtd INTEGER NOT NULL,
                comprador TEXT,
                vendedor TEXT,
                PRIMARY KEY (ticker, data, negocio_id)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_negocios_b3_tempo ON negocios_b3(ticker, data, ms)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS negocios_b3_arquivos (
                ticker TEXT NOT NULL,
                data TEXT NOT NULL,
                versao TEXT,
                retrato TEXT,
                completo INTEGER NOT NULL DEFAULT 0,
                atualizado_em REAL,
                PRIMARY KEY (ticker, data)
            )
            """
        )


def registrar_arquivo(ticker: str, dia: date, versao: str | None) -> None:
    retrato = retrato_do_arquivo(versao)
    with conectar() as conn:
        conn.execute(
            """INSERT INTO negocios_b3_arquivos (ticker, data, versao, retrato, completo, atualizado_em) VALUES (?,?,?,?,?,?)
               ON CONFLICT(ticker, data) DO UPDATE SET versao=excluded.versao, retrato=excluded.retrato,
                 completo=excluded.completo, atualizado_em=excluded.atualizado_em""",
            (ticker, dia.isoformat(), versao, retrato, 0 if retrato else 1, time.time()),
        )


def arquivo_registrado(ticker: str, dia: date) -> dict | None:
    with conectar() as conn:
        r = conn.execute("SELECT versao, retrato, completo FROM negocios_b3_arquivos WHERE ticker=? AND data=?",
                         (ticker, dia.isoformat())).fetchone()
    return dict(r) if r else None


_revisados: dict[tuple[str, str], float] = {}


def completar_dia_passado(ticker: str, dia: date) -> bool:
    """Pregão passado guardado só em parte (retrato das 17:45, por exemplo)? Baixa o arquivo final.
    Devolve True se acrescentou negócios. Consulta a B3 no máximo uma vez por hora por ativo/dia."""
    if dia >= agora_b3().date():
        return False
    reg = arquivo_registrado(ticker, dia)
    if reg and reg["completo"]:
        return False
    chave = (ticker, dia.isoformat())
    if time.time() - _revisados.get(chave, 0) < REVISAR_DIA_PARCIAL_S:
        return False
    _revisados[chave] = time.time()
    try:
        versao = consultar_versao(ticker, dia)
        if versao is None or retrato_do_arquivo(versao):
            return False  # final ainda não saiu
        pacote = baixar_negocios(ticker, dia)
    except Exception:
        return False
    if not pacote:
        return False
    novos = salvar_negocios(ticker, dia, pacote["negocios"])
    registrar_arquivo(ticker, dia, pacote["versao"])
    return novos > 0


_fechamentos_oficiais: dict[tuple[str, str], dict] = {}


def fechamento_oficial(ticker: str, dia: date) -> dict | None:
    """Fechamento oficial (inclui o leilão) quando o arquivo da B3 do dia ainda é parcial.
    Fonte: Yahoo Finance — depois do fechamento o atraso de 15 min dele já não importa."""
    chave = (ticker, dia.isoformat())
    if chave in _fechamentos_oficiais:
        return _fechamentos_oficiais[chave]
    try:
        from dados import http_get_json
        url = f"https://query2.finance.yahoo.com/v8/finance/chart/{ticker.upper()}.SA?range=1d&interval=1d"
        meta = http_get_json(url, timeout=8, tentativas=1)["chart"]["result"][0]["meta"]
        quando = datetime.fromtimestamp(int(meta["regularMarketTime"]), TZ_B3) if TZ_B3 else datetime.fromtimestamp(int(meta["regularMarketTime"]))
        if quando.date() != dia or not meta.get("regularMarketPrice"):
            return None
        out = {"preco": float(meta["regularMarketPrice"]), "hora": quando.strftime("%H:%M"),
               "volume": meta.get("regularMarketVolume"), "fonte": "Yahoo Finance"}
    except Exception:
        return None
    _fechamentos_oficiais[chave] = out
    return out


def salvar_negocios(ticker: str, dia: date, negocios: list[dict]) -> int:
    if not negocios:
        return 0
    with conectar() as conn:
        antes = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO negocios_b3 (ticker, data, negocio_id, ms, preco, qtd, comprador, vendedor) VALUES (?,?,?,?,?,?,?,?)",
            [(ticker, dia.isoformat(), n["id"], n["ms"], n["preco"], n["qtd"], n["comprador"], n["vendedor"]) for n in negocios if isinstance(n["id"], int)],
        )
        return conn.total_changes - antes


def carregar_negocios(ticker: str, dia: date) -> list[dict]:
    with conectar() as conn:
        rows = conn.execute(
            "SELECT negocio_id AS id, ms, preco, qtd, comprador, vendedor FROM negocios_b3 WHERE ticker=? AND data=? ORDER BY ms, negocio_id",
            (ticker, dia.isoformat()),
        ).fetchall()
    return [dict(r) for r in rows]


def dias_salvos(ticker: str) -> list[str]:
    with conectar() as conn:
        return [r[0] for r in conn.execute(
            "SELECT DISTINCT data FROM negocios_b3 WHERE ticker=? ORDER BY data DESC", (ticker,)
        ).fetchall()]


# ---------------------------------------------------------------- agregados

def classificar_agressao(negocios: list[dict]) -> None:
    """Regra do tick: subiu = agressão compradora, caiu = vendedora, igual = repete.
    É uma estimativa (o arquivo público não informa o lado agressor)."""
    lado, ultimo = 0, None
    for n in negocios:
        if ultimo is not None:
            if n["preco"] > ultimo:
                lado = 1
            elif n["preco"] < ultimo:
                lado = -1
        n["lado"] = lado
        ultimo = n["preco"]


def candles_por_minuto(negocios: list[dict], minutos: int = 1) -> list[dict]:
    passo = 60_000 * max(1, int(minutos))
    out: list[dict] = []
    atual = None
    for n in negocios:
        bucket = (n["ms"] // passo) * passo
        if atual is None or atual["t"] != bucket:
            atual = {"t": bucket, "hora": ms_para_hora(bucket)[:5], "o": n["preco"], "h": n["preco"],
                     "l": n["preco"], "c": n["preco"], "v": 0, "fin": 0.0, "n": 0, "saldo": 0}
            out.append(atual)
        atual["h"] = max(atual["h"], n["preco"])
        atual["l"] = min(atual["l"], n["preco"])
        atual["c"] = n["preco"]
        atual["v"] += n["qtd"]
        atual["fin"] += n["preco"] * n["qtd"]
        atual["n"] += 1
        atual["saldo"] += n["qtd"] * n.get("lado", 0)
    for c in out:
        c["fin"] = round(c["fin"], 2)
    return out


def ranking_corretoras(negocios: list[dict], limite: int = 10) -> dict:
    acc: dict[str, dict] = {}
    for n in negocios:
        for cod, sinal in ((n.get("comprador"), 1), (n.get("vendedor"), -1)):
            if not cod:
                continue
            a = acc.setdefault(cod, {"codigo": cod, "compra": 0, "venda": 0, "fin_compra": 0.0, "fin_venda": 0.0})
            if sinal > 0:
                a["compra"] += n["qtd"]
                a["fin_compra"] += n["qtd"] * n["preco"]
            else:
                a["venda"] += n["qtd"]
                a["fin_venda"] += n["qtd"] * n["preco"]
    lista = []
    for a in acc.values():
        a["saldo"] = a["compra"] - a["venda"]
        a["preco_medio_compra"] = round(a["fin_compra"] / a["compra"], 4) if a["compra"] else None
        a["preco_medio_venda"] = round(a["fin_venda"] / a["venda"], 4) if a["venda"] else None
        a["fin_compra"] = round(a["fin_compra"], 2)
        a["fin_venda"] = round(a["fin_venda"], 2)
        lista.append(a)
    compradores = sorted([a for a in lista if a["saldo"] > 0], key=lambda a: -a["saldo"])[:limite]
    vendedores = sorted([a for a in lista if a["saldo"] < 0], key=lambda a: a["saldo"])[:limite]
    return {"compradores": compradores, "vendedores": vendedores, "total_corretoras": len(lista)}


def perfil_volume(negocios: list[dict], max_niveis: int = 40) -> list[dict]:
    niveis: dict[float, dict] = {}
    for n in negocios:
        nv = niveis.setdefault(n["preco"], {"preco": n["preco"], "v": 0, "compra": 0, "venda": 0})
        nv["v"] += n["qtd"]
        if n.get("lado", 0) > 0:
            nv["compra"] += n["qtd"]
        elif n.get("lado", 0) < 0:
            nv["venda"] += n["qtd"]
    lista = sorted(niveis.values(), key=lambda x: -x["preco"])
    if len(lista) > max_niveis:
        # agrupa em faixas iguais para caber na tela
        hi, lo = lista[0]["preco"], lista[-1]["preco"]
        passo = (hi - lo) / max_niveis or 0.01
        faixas: dict[int, dict] = {}
        for nv in lista:
            k = min(int((hi - nv["preco"]) / passo), max_niveis - 1)
            f = faixas.setdefault(k, {"preco": round(hi - k * passo, 2), "v": 0, "compra": 0, "venda": 0})
            f["v"] += nv["v"]; f["compra"] += nv["compra"]; f["venda"] += nv["venda"]
        lista = [faixas[k] for k in sorted(faixas)]
    return lista


def resumo_dia(negocios: list[dict], fechamento_anterior: float | None) -> dict:
    if not negocios:
        return {"negocios": 0}
    precos = [n["preco"] for n in negocios]
    vol = sum(n["qtd"] for n in negocios)
    fin = sum(n["qtd"] * n["preco"] for n in negocios)
    ultimo = negocios[-1]
    agressao_c = sum(n["qtd"] for n in negocios if n.get("lado", 0) > 0)
    agressao_v = sum(n["qtd"] for n in negocios if n.get("lado", 0) < 0)
    out = {
        "negocios": len(negocios),
        "abertura": negocios[0]["preco"],
        "maxima": max(precos),
        "minima": min(precos),
        "ultimo": ultimo["preco"],
        "hora_ultimo": ms_para_hora(ultimo["ms"]),
        "ms_ultimo": ultimo["ms"],
        "volume": vol,
        "financeiro": round(fin, 2),
        "vwap": round(fin / vol, 4) if vol else None,
        "agressao_compra": agressao_c,
        "agressao_venda": agressao_v,
        "fechamento_anterior": fechamento_anterior,
    }
    if fechamento_anterior:
        out["variacao_pct"] = round((ultimo["preco"] / fechamento_anterior - 1) * 100, 2)
    return out


# ---------------------------------------------------------------- estado por ativo

@dataclass
class EstadoAtivo:
    ticker: str
    dia: date
    negocios: list[dict] = field(default_factory=list)
    ids: set = field(default_factory=set)
    versao: str | None = None
    arquivo: str = ""
    fechamento_anterior: float | None = None
    atualizado_em: float = 0.0
    ultima_checagem: float = 0.0
    cotacao: dict | None = None
    cotacao_em: float = 0.0
    minutos: list = field(default_factory=list)
    minutos_em: float = 0.0
    arquivo_checado_em: float = 0.0
    erro: str = ""
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def incorporar(self, novos_todos: list[dict]) -> list[dict]:
        novos = [n for n in novos_todos if n["id"] not in self.ids]
        if not novos:
            return []
        self.negocios.extend(novos)
        self.negocios.sort(key=lambda n: (n["ms"], n["id"] if isinstance(n["id"], int) else 0))
        self.ids.update(n["id"] for n in novos)
        classificar_agressao(self.negocios)
        return novos

    def cotacao_mais_nova(self) -> dict | None:
        """A cotação contínua, quando ela é de hoje e mais recente que o último negócio do arquivo."""
        c = self.cotacao
        if not c or c.get("data") != self.dia.isoformat():
            return None
        if self.negocios and c["ms_dado"] <= self.negocios[-1]["ms"]:
            return None
        return c

    def atraso_estimado_s(self) -> int | None:
        """Diferença entre o relógio agora e o dado mais novo que temos (só faz sentido no dia corrente)."""
        if self.dia != agora_b3().date():
            return None
        c = self.cotacao_mais_nova()
        if not self.negocios and not c:
            return None
        m = agora_b3()
        agora_ms = ((m.hour * 60 + m.minute) * 60 + m.second) * 1000
        ref = c["ms_dado"] if c else self.negocios[-1]["ms"]
        return max(0, (agora_ms - ref) // 1000)

    def oficial(self) -> dict | None:
        """Só quando o dia já fechou e o arquivo da B3 ainda é um retrato parcial."""
        if not self.negocios or not retrato_do_arquivo(self.versao) or self.dia != agora_b3().date():
            return None
        m = agora_b3()
        if (m.hour, m.minute) < HORA_FECHAMENTO_OFICIAL:
            return None
        return fechamento_oficial(self.ticker, self.dia)

    def resumo(self) -> dict:
        r = resumo_dia(self.negocios, self.fechamento_anterior)
        c = self.cotacao_mais_nova()
        if c and not self.oficial():
            if r.get("negocios"):
                r["ultimo_arquivo"], r["hora_arquivo"] = r["ultimo"], r["hora_ultimo"]
            r["ultimo"] = c["ultimo"]
            r["hora_ultimo"] = c["hora_dado"]
            r["maxima"] = max(x for x in (r.get("maxima"), c.get("maxima"), c["ultimo"]) if x is not None)
            r["minima"] = min(x for x in (r.get("minima"), c.get("minima"), c["ultimo"]) if x is not None)
            if r.get("abertura") is None:
                r["abertura"] = c.get("abertura")
            r["negocios_dia"] = c.get("negocios")
            r["fonte_ultimo"] = "cotacao"
            fa = self.fechamento_anterior
            r["variacao_pct"] = round((c["ultimo"] / fa - 1) * 100, 2) if fa else c.get("variacao_pct")
            r.setdefault("negocios", 0)
        of = self.oficial()
        if of and r.get("negocios"):
            r["ultimo_arquivo"] = r["ultimo"]
            r["ultimo"] = of["preco"]
            r["fechamento_oficial"] = of
            if self.fechamento_anterior:
                r["variacao_pct"] = round((of["preco"] / self.fechamento_anterior - 1) * 100, 2)
        return r

    def candles(self, minutos: int = 1) -> list[dict]:
        base = candles_por_minuto(self.negocios, minutos)
        pts = [p for p in self.minutos if p.get("data") == self.dia.isoformat()]
        if not pts or self.oficial():
            return base
        return estender_com_minutos(base, pts, minutos, self.negocios[-1]["ms"] if self.negocios else None)

    def snapshot(self, ultimos: int = 300, minutos: int = 1) -> dict:
        return {
            "retrato": retrato_do_arquivo(self.versao),
            "ticker": self.ticker,
            "data": self.dia.isoformat(),
            "fonte": "B3 · Negócios à vista (arquivo público)" + (" + cotação do site da B3 (15 min de atraso)" if self.cotacao_mais_nova() else ""),
            "cotacao": self.cotacao_mais_nova(),
            "arquivo": self.arquivo,
            "atualizado_em": self.atualizado_em,
            "atraso_s": self.atraso_estimado_s(),
            "em_pregao": em_pregao(),
            "erro": self.erro,
            "resumo": self.resumo(),
            "candles": self.candles(minutos),
            "negocios": [_negocio_publico(n) for n in self.negocios[-ultimos:]][::-1],
            "corretoras": ranking_corretoras(self.negocios),
            "perfil": perfil_volume(self.negocios),
        }


def _negocio_publico(n: dict) -> dict:
    return {"id": n["id"], "hora": ms_para_hora(n["ms"], com_ms=True), "ms": n["ms"], "preco": n["preco"],
            "qtd": n["qtd"], "comprador": n.get("comprador", ""), "vendedor": n.get("vendedor", ""), "lado": n.get("lado", 0)}


def ultimo_pregao_antes(ticker: str, dia: date, max_dias: int = 10) -> tuple[date, float] | None:
    """Fechamento anterior = último negócio do pregão anterior (mesma fonte da B3)."""
    d = dia
    for _ in range(max_dias):
        d -= timedelta(days=1)
        if d.weekday() >= 5:
            continue
        salvos = carregar_negocios(ticker, d)
        if salvos:
            if completar_dia_passado(ticker, d):
                salvos = carregar_negocios(ticker, d)
            return d, salvos[-1]["preco"]
        try:
            pacote = baixar_negocios(ticker, d)
        except Exception:
            return None
        if pacote and pacote["negocios"]:
            salvar_negocios(ticker, d, pacote["negocios"])
            registrar_arquivo(ticker, d, pacote["versao"])
            return d, pacote["negocios"][-1]["preco"]
    return None


# ---------------------------------------------------------------- monitor

class MonitorPregao:
    """Consulta a B3 em segundo plano e publica eventos para os ouvintes (SSE)."""

    def __init__(self):
        self.estados: dict[str, EstadoAtivo] = {}
        self.assistindo: set[str] = set()
        self._ouvintes: list[queue.Queue] = []
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._parar = threading.Event()
        self._acordar = threading.Event()

    # --- ouvintes
    def inscrever(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        with self._lock:
            self._ouvintes.append(q)
        return q

    def desinscrever(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._ouvintes:
                self._ouvintes.remove(q)

    def publicar(self, evento: dict) -> None:
        with self._lock:
            for q in list(self._ouvintes):
                try:
                    q.put_nowait(evento)
                except queue.Full:
                    try:
                        q.get_nowait()
                        q.put_nowait(evento)
                    except Exception:
                        pass

    # --- ativos
    def assistir(self, tickers: list[str]) -> list[str]:
        with self._lock:
            for t in tickers:
                t = (t or "").strip().upper()
                if t and t.isalnum() and len(t) <= 12:
                    from cripto_ao_vivo import eh_cripto
                    if eh_cripto(t):
                        continue  # cripto vem da Binance em tempo real (cripto_ao_vivo), não do arquivo da B3
                    self.assistindo.add(t)
            while len(self.assistindo) > MAX_ATIVOS:
                self.assistindo.pop()
            lista = sorted(self.assistindo)
        self.iniciar()
        self._acordar.set()
        return lista

    def parar_de_assistir(self, ticker: str) -> list[str]:
        with self._lock:
            self.assistindo.discard((ticker or "").upper())
            return sorted(self.assistindo)

    def estado(self, ticker: str, dia: date | None = None) -> EstadoAtivo:
        ticker = ticker.upper()
        dia = dia or agora_b3().date()
        with self._lock:
            est = self.estados.get(ticker)
            if est is None or est.dia != dia:
                est = EstadoAtivo(ticker=ticker, dia=dia)
                salvos = carregar_negocios(ticker, dia)
                if salvos:
                    est.incorporar(salvos)
                    reg = arquivo_registrado(ticker, dia)
                    if reg:
                        est.versao = reg["versao"]
                self.estados[ticker] = est
            return est

    def atualizar_ativo(self, ticker: str, dia: date | None = None, forcar: bool = False, no_ritmo: bool = False) -> dict:
        """Uma rodada de coleta para um ativo. Devolve {'novos': n} e publica evento se houver novidade."""
        est = self.estado(ticker, dia)
        with est.lock:
            self._cotacao_travado(est, forcar)
            # no laço de fundo, o arquivo (que sai poucas vezes por dia) é consultado no máximo a cada 60 s
            if no_ritmo and not forcar and est.negocios and time.time() - est.arquivo_checado_em < INTERVALO_ARQUIVO_S:
                return {"novos": 0}
            est.arquivo_checado_em = time.time()
            return self._atualizar_travado(est, forcar)

    def _voltou(self, est: EstadoAtivo) -> None:
        """A B3 respondeu de novo depois de uma falha: a tela tira o aviso vermelho na hora (sem esperar o próximo arquivo)."""
        if est.erro.startswith("Falha"):
            est.erro = ""
            self.publicar({"tipo": "ok", "ticker": est.ticker})

    def _cotacao_travado(self, est: EstadoAtivo, forcar: bool = False) -> None:
        """Preço contínuo e série por minuto (só no dia corrente). Falha aqui não atrapalha o arquivo."""
        if est.dia != agora_b3().date():
            return
        agora = time.time()
        mudou = False
        try:
            if forcar or agora - est.cotacao_em >= INTERVALO_COTACAO_S:
                est.cotacao_em = agora
                c = consultar_cotacao(est.ticker)
                if c and c.get("data") == est.dia.isoformat():
                    antes = est.cotacao
                    est.cotacao = c
                    mudou = not antes or (antes["ultimo"], antes.get("negocios")) != (c["ultimo"], c.get("negocios"))
            if forcar or agora - est.minutos_em >= INTERVALO_MINUTOS_S:
                est.minutos_em = agora
                pts = consultar_minutos(est.ticker)
                if pts and (len(pts) != len(est.minutos) or pts[-1] != est.minutos[-1]):
                    est.minutos = pts
                    mudou = True
        except Exception:
            return  # o site de cotações fora do ar não pode derrubar o painel: o arquivo segue valendo
        self._voltou(est)
        if mudou and est.cotacao_mais_nova():
            if est.fechamento_anterior is None:
                ant = ultimo_pregao_antes(est.ticker, est.dia)
                if ant:
                    est.fechamento_anterior = ant[1]
            self.publicar({"tipo": "cotacao", "ticker": est.ticker, "resumo": est.resumo(),
                           "candles_recentes": est.candles()[-3:], "atraso_s": est.atraso_estimado_s()})

    def _atualizar_travado(self, est: EstadoAtivo, forcar: bool) -> dict:
        est.ultima_checagem = time.time()
        try:
            if est.fechamento_anterior is None:
                ant = ultimo_pregao_antes(est.ticker, est.dia)
                if ant:
                    est.fechamento_anterior = ant[1]
            versao = consultar_versao(est.ticker, est.dia)
            self._voltou(est)
            if versao is None:
                est.erro = "A B3 ainda não publicou negócios deste ativo hoje."
                return {"novos": 0}
            if versao == est.versao and not forcar:
                return {"novos": 0}
            pacote = baixar_negocios(est.ticker, est.dia)
            if not pacote:
                return {"novos": 0}
            novos = est.incorporar(pacote["negocios"])
            est.versao = pacote["versao"]
            est.arquivo = pacote["arquivo"]
            registrar_arquivo(est.ticker, est.dia, est.versao)
            est.atualizado_em = time.time()
            est.erro = ""
            if novos:
                salvar_negocios(est.ticker, est.dia, novos)
                self.publicar({
                    "tipo": "negocios",
                    "ticker": est.ticker,
                    "novos": [_negocio_publico(n) for n in novos[-150:]][::-1],
                    "qtd_novos": len(novos),
                    "resumo": est.resumo(),
                    "retrato": retrato_do_arquivo(est.versao),
                    "candles_recentes": candles_por_minuto(est.negocios)[-3:],
                    "atraso_s": est.atraso_estimado_s(),
                    "arquivo": est.arquivo,
                })
            return {"novos": len(novos)}
        except Exception as e:  # rede fora, B3 mudou formato etc.
            est.erro = f"Falha ao consultar a B3: {e}"
            self.publicar({"tipo": "erro", "ticker": est.ticker, "erro": est.erro})
            return {"novos": 0, "erro": est.erro}

    # --- loop
    def iniciar(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        garantir_tabelas()
        self._parar.clear()
        self._thread = threading.Thread(target=self._loop, name="carteirada-pregao", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        self._acordar.set()

    def _loop(self) -> None:
        while not self._parar.is_set():
            with self._lock:
                alvos = sorted(self.assistindo)
            for t in alvos:
                if self._parar.is_set():
                    break
                self.atualizar_ativo(t, no_ritmo=True)
            resumos = {}
            for t in alvos:
                est = self.estados.get(t)
                if est and (est.negocios or est.cotacao_mais_nova()):
                    r = est.resumo()
                    resumos[t] = {"ultimo": r["ultimo"], "variacao_pct": r.get("variacao_pct")}
            self.publicar({"tipo": "pulso", "em_pregao": em_pregao(), "hora": agora_b3().strftime("%H:%M:%S"),
                           "assistindo": alvos, "resumos": resumos})
            espera = INTERVALO_PREGAO_S if em_pregao() else INTERVALO_FORA_S
            self._acordar.wait(espera)
            self._acordar.clear()


MONITOR = MonitorPregao()


import time as _time
_FITA_FECHADA: dict[str, tuple[float, dict]] = {}


def resumo_para_fita(ticker: str) -> dict | None:
    """Último preço e variação para a fita de cotações. Usa o pregão de hoje se já houver
    negócios; senão, o último pregão guardado (antes da abertura, por exemplo)."""
    est = MONITOR.estado(ticker)
    if est.negocios or est.cotacao_mais_nova():
        r = est.resumo()
        return {"ultimo": r["ultimo"], "variacao_pct": r.get("variacao_pct"), "data": est.dia.isoformat(), "hoje": True}
    # Bolsa fechada: o último pregão não muda a cada pedido. Guarda por 30 minutos em vez de reler o dia inteiro
    # (quando o pregão abre, o caminho de cima passa a responder com os negócios de hoje).
    guardado = _FITA_FECHADA.get(ticker.upper())
    if guardado and _time.time() - guardado[0] < 1800:
        return guardado[1]
    hoje = agora_b3().date().isoformat()
    # Só o último negócio do último pregão guardado e o fechamento anterior: duas leituras pelo índice,
    # em vez de carregar todos os negócios do dia para olhar o último.
    with conectar() as conn:
        u = conn.execute("SELECT data, preco FROM negocios_b3 WHERE ticker=? AND data<? ORDER BY data DESC, ms DESC, negocio_id DESC LIMIT 1",
                         (ticker.upper(), hoje)).fetchone()
        if not u:
            return None
        r = conn.execute("SELECT preco FROM negocios_b3 WHERE ticker=? AND data<? ORDER BY data DESC, ms DESC LIMIT 1",
                         (ticker.upper(), u[0])).fetchone()
    ultimo, ant = u[1], (r[0] if r else None)
    res = {"ultimo": ultimo, "variacao_pct": round((ultimo / ant - 1) * 100, 2) if ant else None,
           "data": u[0], "hoje": False}
    _FITA_FECHADA[ticker.upper()] = (_time.time(), res)
    return res


def carregar_dia_historico(ticker: str, dia: date) -> dict:
    """Para replay/estudo: baixa (ou lê do banco) um pregão passado inteiro."""
    ticker = ticker.upper()
    garantir_tabelas()
    negocios = carregar_negocios(ticker, dia)
    if negocios and completar_dia_passado(ticker, dia):
        negocios = carregar_negocios(ticker, dia)
    if not negocios:
        pacote = baixar_negocios(ticker, dia)
        if not pacote:
            return {"ok": False, "erro": "A B3 não tem esse pregão disponível (ela guarda ~20 pregões)."}
        salvar_negocios(ticker, dia, pacote["negocios"])
        registrar_arquivo(ticker, dia, pacote["versao"])
        negocios = pacote["negocios"]
    est = EstadoAtivo(ticker=ticker, dia=dia)
    reg = arquivo_registrado(ticker, dia)
    est.versao = reg["versao"] if reg else None
    est.incorporar([dict(n) for n in negocios])
    ant = ultimo_pregao_antes(ticker, dia)
    est.fechamento_anterior = ant[1] if ant else None
    return {"ok": True, **est.snapshot(ultimos=500)}


def serializar_evento_sse(evento: dict) -> bytes:
    return ("event: " + evento.get("tipo", "msg") + "\n" + "data: " + json.dumps(evento, ensure_ascii=False) + "\n\n").encode("utf-8")
