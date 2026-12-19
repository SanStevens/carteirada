"""Rede: conexão que não empaca em endereço morto. Vale para todos os pedidos de internet do app.

Um site costuma ter vários endereços (IPv6 e IPv4). O Python tenta um de cada vez e espera o tempo inteiro do
pedido em cada um: com dois endereços fora do ar na frente da fila, cada pedido perde 20 s antes de funcionar.
Medido em 19/12/2026: o Yahoo de vez em quando entrega dois IPv6 que não respondem, e o histórico de 6 ativos,
que leva 4 s, levou 2 min 18 s.

Aqui cada endereço tem poucos segundos para atender, IPv6 e IPv4 se alternam, e quem falhou vai para o fim da
fila por alguns minutos. O último endereço da fila sempre recebe o tempo inteiro: numa rede lenta de verdade o
pedido continua funcionando como antes.

Basta importar este módulo: a troca vale para todo `urllib.request.urlopen` do processo.
"""
from __future__ import annotations

import http.client
import socket
import threading
import time
import urllib.request

LIMITE_CONEXAO_S = 3.0   # tempo que um endereço tem para atender quando ainda há outro para tentar
CASTIGO_S = 600          # um endereço que falhou fica no fim da fila por este tempo

_ruins: dict[tuple, float] = {}
_trava = threading.Lock()
_instalado = False


def _ordenar(infos: list) -> list:
    """Endereços bons primeiro, alternando as famílias (IPv6, IPv4, IPv6…); os que falharam há pouco ficam no fim."""
    agora = time.monotonic()
    with _trava:
        ruins = {k for k, ate in _ruins.items() if ate > agora}

    def alternar(lista: list) -> list:
        filas: dict = {}
        for info in lista:
            filas.setdefault(info[0], []).append(info)
        out = []
        while any(filas.values()):
            for fila in filas.values():
                if fila:
                    out.append(fila.pop(0))
        return out

    return (alternar([i for i in infos if i[4][:2] not in ruins]) +
            alternar([i for i in infos if i[4][:2] in ruins]))


def conectar(endereco, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, **_):
    """Mesmo contrato de socket.create_connection, sem perder o tempo inteiro num endereço que não responde."""
    host, porta = endereco
    sem_prazo = timeout is socket._GLOBAL_DEFAULT_TIMEOUT
    infos = _ordenar(socket.getaddrinfo(host, porta, 0, socket.SOCK_STREAM))
    erro: Exception | None = None
    for n, (familia, tipo, proto, _nome, destino) in enumerate(infos):
        ultimo = n == len(infos) - 1
        if ultimo:
            prazo = socket.getdefaulttimeout() if sem_prazo else timeout
        else:
            prazo = LIMITE_CONEXAO_S if (sem_prazo or timeout is None) else min(float(timeout), LIMITE_CONEXAO_S)
        sock = None
        try:
            sock = socket.socket(familia, tipo, proto)
            sock.settimeout(prazo)
            if source_address:
                sock.bind(source_address)
            sock.connect(destino)
            sock.settimeout(socket.getdefaulttimeout() if sem_prazo else timeout)
            with _trava:
                _ruins.pop(destino[:2], None)
            return sock
        except OSError as e:
            erro = e
            with _trava:
                # os irmãos da mesma família (o outro IPv6 do mesmo site) quase sempre caem juntos: vão para o fim
                # também, sem deixar de ser tentados
                ate = time.monotonic() + CASTIGO_S
                for outra in infos[n:]:
                    if outra[0] == familia:
                        _ruins[outra[4][:2]] = ate
            if sock is not None:
                sock.close()
    if erro is not None:
        raise erro
    raise OSError(f"Nenhum endereço encontrado para {host}")


class _HTTP(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = conectar


class _HTTPS(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = conectar


class _ManipuladorHTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTP, req)


class _ManipuladorHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        extras = {"context": self._context}
        if getattr(self, "_check_hostname", None) is not None:   # Python até 3.11
            extras["check_hostname"] = self._check_hostname
        return self.do_open(_HTTPS, req, **extras)


def instalar() -> bool:
    """Troca a conexão padrão do urllib uma vez por processo. Se esta versão do Python não deixar, fica a padrão."""
    global _instalado
    if _instalado:
        return True
    try:
        urllib.request.install_opener(urllib.request.build_opener(_ManipuladorHTTP, _ManipuladorHTTPS))
        _instalado = True
    except Exception:
        return False
    return True


instalar()
