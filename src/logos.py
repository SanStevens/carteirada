"""Logos dos ativos da B3.

Fonte: ícones públicos do brapi (um SVG por ticker). Cada logo é baixado uma vez e
guardado em data/logos; depois disso sai do disco, sem rede. Ticker sem logo fica
anotado por 7 dias para não repetir a pergunta a cada tela.

SVG pode carregar script: só passa arquivo que seja SVG puro (sem script, eventos,
links externos ou HTML embutido). O resto é descartado e a tela mostra as letras do ticker.
"""
from __future__ import annotations

import os
import re
import threading
import time
import urllib.request

PASTA = os.environ.get("CARTEIRADA_LOGOS_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "logos")
FONTE = "https://icons.brapi.dev/icons/{}.svg"
TICKER = re.compile(r"^[A-Z0-9]{4}\d{1,2}[A-Z]?$")
SEM_LOGO_DIAS = 7
MAX_BYTES = 200_000
_PROIBIDO = re.compile(r"<\s*script|<\s*foreignObject|<\s*iframe|<\s*object|<\s*embed|\son[a-z]+\s*=|javascript:|data:text/html|(?:xlink:)?href\s*=\s*[\"']\s*(?:https?:|//)|@import|<!ENTITY", re.I)
_trava = threading.Lock()
_em_curso: dict[str, threading.Event] = {}


def svg_seguro(dados: bytes) -> bool:
    if not dados or len(dados) > MAX_BYTES:
        return False
    try:
        txt = dados.decode("utf-8")
    except UnicodeDecodeError:
        return False
    inicio = txt.lstrip()[:200].lower()
    if not (inicio.startswith("<svg") or (inicio.startswith("<?xml") and "<svg" in txt[:400].lower())):
        return False
    return not _PROIBIDO.search(txt)


def _caminhos(tk: str) -> tuple[str, str]:
    return os.path.join(PASTA, tk + ".svg"), os.path.join(PASTA, tk + ".sem")


def _baixar(tk: str) -> bytes | None:
    req = urllib.request.Request(FONTE.format(tk), headers={"User-Agent": "Carteirada/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            if r.status != 200:
                return None
            return r.read(MAX_BYTES + 1)
    except Exception:
        return None


def _candidatos(tk: str) -> list[str]:
    """PETR4 sem logo? tenta as outras classes do mesmo emissor (PETR3, PETR11...)."""
    raiz = tk[:4]
    outros = [raiz + s for s in ("3", "4", "11", "5", "6") if raiz + s != tk]
    return [tk] + outros


def logo(ticker: str, baixar=None) -> bytes | None:
    """SVG do logo do ticker, ou None se não houver (ou não for seguro)."""
    tk = (ticker or "").upper().strip()
    if not TICKER.match(tk):
        return None
    baixar = baixar or _baixar
    svg, sem = _caminhos(tk)
    if os.path.isfile(svg):
        with open(svg, "rb") as f:
            return f.read()
    if os.path.isfile(sem) and time.time() - os.path.getmtime(sem) < SEM_LOGO_DIAS * 86400:
        return None
    # uma busca por ticker de cada vez: a tela pede o mesmo logo em vários lugares ao mesmo tempo
    with _trava:
        ev = _em_curso.get(tk)
        dono = ev is None
        if dono:
            ev = _em_curso[tk] = threading.Event()
    if not dono:
        ev.wait(15)
        return logo(tk, baixar) if os.path.isfile(svg) else None
    try:
        os.makedirs(PASTA, exist_ok=True)
        for cand in _candidatos(tk):
            dados = baixar(cand)
            if dados and svg_seguro(dados):
                tmp = svg + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(dados)
                os.replace(tmp, svg)
                return dados
        with open(sem, "w") as f:
            f.write(str(int(time.time())))
        return None
    finally:
        with _trava:
            _em_curso.pop(tk, None)
        ev.set()
