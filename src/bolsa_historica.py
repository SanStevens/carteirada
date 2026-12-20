"""Memória completa da bolsa brasileira: série histórica oficial da B3 (COTAHIST).

Baixa todos os pregões à vista desde 1986 para um banco local (data/bolsa.db), começando
pelos anos mais recentes para o app já ficar útil em minutos, e depois mantém atualizado
com os arquivos diários da B3. Preços antigos são convertidos das moedas anteriores para R$.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
import time
import urllib.request
import zipfile
from datetime import date, datetime, timedelta

import rede  # noqa: F401  (conexão que não empaca em endereço morto)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL_ANO = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{ano}.ZIP"
URL_DIA = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_D{ddmmaaaa}.ZIP"
PRIMEIRO_ANO = 1986
ANOS_PRIORITARIOS = 3  # baixados primeiro: depois disso o app já é usável
# anos relidos só pelas marcas de data ex, para quem importou os pregões antes desta camada existir: cobre o
# que vem antes do registro de valores (o Fundamentus guarda só os últimos 10 anos de FII). Daqui em diante a
# importação normal já grava as marcas.
ANO_MARCAS_ATE = 2015

# Conversão das moedas anteriores para Real (divisor aplicado ao preço nominal).
# Cr$ -> Cz$ (÷1000, 28/02/1986), Cz$ -> NCz$ (÷1000, 16/01/1989), NCz$ -> Cr$ (1:1, 16/03/1990),
# Cr$ -> CR$ (÷1000, 01/08/1993), CR$ -> R$ (÷2750, 01/07/1994).
_PLANOS = [
    (19860228, 1000 * 1000 * 1000 * 2750.0),
    (19890116, 1000 * 1000 * 2750.0),
    (19900316, 1000 * 2750.0),
    (19930801, 1000 * 2750.0),
    (19940701, 2750.0),
]

# Marcos da bolsa brasileira mostrados enquanto a sincronização passa por cada ano.
MARCOS_BR = {
    1986: "Plano Cruzado: o cruzeiro vira cruzado e os preços são congelados",
    1989: "Cruzado Novo: corta três zeros da moeda",
    1990: "Plano Collor: poupança confiscada, bolsa despenca",
    1993: "Cruzeiro Real: mais três zeros a menos",
    1994: "Plano Real: nasce a moeda que você usa hoje",
    2000: "Nasce o Novo Mercado, o nível máximo de governança da Bovespa",
    2002: "Eleição e medo: dólar encosta em R$ 4",
    2008: "Bovespa e BM&F se fundem; meses depois, a quebra do Lehman Brothers",
    2017: "Nasce a B3; em maio, o Joesley Day aciona o circuit breaker",
    2020: "Covid: seis circuit breakers em março",
}


def caminho_banco() -> str:
    return os.environ.get("CARTEIRADA_BOLSA_DB_PATH") or os.path.join(BASE_DIR, "data", "bolsa.db")


def conectar(caminho: str | None = None) -> sqlite3.Connection:
    p = caminho or caminho_banco()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    conn = sqlite3.connect(p, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS pregao (
            ticker TEXT NOT NULL,
            data INTEGER NOT NULL,
            abertura REAL, maxima REAL, minima REAL, media REAL,
            fechamento REAL NOT NULL,
            negocios INTEGER, quantidade REAL, volume REAL,
            PRIMARY KEY (ticker, data)
        ) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS idx_pregao_data ON pregao(data);
        CREATE TABLE IF NOT EXISTS ativo_b3 (
            ticker TEXT PRIMARY KEY,
            nome TEXT, especificacao TEXT, codbdi TEXT, isin TEXT,
            primeiro_pregao INTEGER, ultimo_pregao INTEGER
        );
        CREATE TABLE IF NOT EXISTS sync_ano (
            ano INTEGER PRIMARY KEY,
            status TEXT NOT NULL,
            linhas INTEGER DEFAULT 0, ativos INTEGER DEFAULT 0,
            pregoes INTEGER DEFAULT 0, volume REAL DEFAULT 0,
            ultimo_pregao INTEGER, erro TEXT DEFAULT '', atualizado_em TEXT
        );
        CREATE TABLE IF NOT EXISTS sync_estado (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            fase TEXT, ano INTEGER, baixado INTEGER, tamanho INTEGER, linhas_ano INTEGER,
            erro TEXT, pid INTEGER, atualizado_em REAL
        );
        -- identidade: cada período em que um ticker representou um papel (ISIN); PET4 e PETR4 = mesmo ISIN
        CREATE TABLE IF NOT EXISTS ticker_isin (
            ticker TEXT NOT NULL, isin TEXT NOT NULL,
            primeiro INTEGER NOT NULL, ultimo INTEGER NOT NULL,
            PRIMARY KEY (ticker, isin)
        );
        CREATE INDEX IF NOT EXISTS idx_ticker_isin ON ticker_isin(isin);
        CREATE TABLE IF NOT EXISTS calendario (data INTEGER PRIMARY KEY);
        -- eventos corporativos de todas as fontes, valores nominais da época
        CREATE TABLE IF NOT EXISTS evento (
            id INTEGER PRIMARY KEY,
            ticker TEXT NOT NULL, isin TEXT,
            tipo TEXT NOT NULL, tipo_original TEXT,
            data_com INTEGER, data_ex INTEGER NOT NULL, data_pagamento INTEGER,
            valor REAL, fator REAL, proporcao TEXT,
            fonte TEXT NOT NULL, chave TEXT NOT NULL UNIQUE, coletado_em TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_evento_ticker ON evento(ticker, data_ex);
        CREATE TABLE IF NOT EXISTS aprovacao_b3 (
            isin TEXT NOT NULL, tipo TEXT NOT NULL, data_com INTEGER NOT NULL, data_pagamento INTEGER,
            aprovado_em INTEGER NOT NULL, valor REAL, coletado_em TEXT,
            PRIMARY KEY (isin, tipo, data_com, aprovado_em)
        );
        CREATE TABLE IF NOT EXISTS cobertura_evento (
            ticker TEXT NOT NULL, fonte TEXT NOT NULL, status TEXT NOT NULL,
            eventos INTEGER DEFAULT 0, erro TEXT DEFAULT '', atualizado_em TEXT,
            PRIMARY KEY (ticker, fonte)
        );
        CREATE TABLE IF NOT EXISTS indicador (
            serie TEXT NOT NULL, data INTEGER NOT NULL, valor REAL NOT NULL,
            PRIMARY KEY (serie, data)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS anomalia (
            ticker TEXT NOT NULL, data INTEGER NOT NULL, variacao REAL, motivo TEXT,
            PRIMARY KEY (ticker, data)
        );
        CREATE TABLE IF NOT EXISTS meta (chave TEXT PRIMARY KEY, valor TEXT);
        -- dias em que a B3 marcou o papel como "ex-provento" (ED, EJ, ER, EDJ...): prova que houve provento
        -- mesmo onde nenhuma fonte guardou o valor (anos 80 e 90)
        CREATE TABLE IF NOT EXISTS marca_ex (ticker TEXT NOT NULL, data INTEGER NOT NULL, marca TEXT, PRIMARY KEY (ticker, data)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS marca_ano (ano INTEGER PRIMARY KEY, linhas INTEGER, atualizado_em TEXT);
        CREATE TABLE IF NOT EXISTS marca_bonus (ticker TEXT NOT NULL, data INTEGER NOT NULL, marca TEXT, PRIMARY KEY (ticker, data)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS marca_bonus_ano (ano INTEGER PRIMARY KEY, linhas INTEGER, atualizado_em TEXT);
        -- empresa que trocou de ticker por fusão/reorganização (ITAU4 -> ITUB4): 1 ação antiga = `fator` novas
        CREATE TABLE IF NOT EXISTS sucessao (
            antigo TEXT NOT NULL, novo TEXT NOT NULL, fator REAL NOT NULL, data INTEGER,
            status TEXT, detalhe TEXT, nota TEXT, PRIMARY KEY (antigo, novo)
        );
        CREATE TABLE IF NOT EXISTS sync_etapa (
            id TEXT PRIMARY KEY, status TEXT, feito INTEGER DEFAULT 0, total INTEGER DEFAULT 0,
            detalhe TEXT DEFAULT '', atualizado_em TEXT
        );
        """
    )
    return conn


def _divisor_moeda(data_int: int) -> float:
    for limite, div in _PLANOS:
        if data_int < limite:
            return div
    return 1.0


def _preco(campo: str, divisor: float) -> float:
    return int(campo) / 100.0 / divisor


def interpretar_linha(linha: str) -> tuple | None:
    """Converte uma linha do layout COTAHIST num registro de pregão à vista (ou None)."""
    if linha[:2] != "01" or linha[24:27] != "010":
        return None
    d = int(linha[2:10])
    fator = int(linha[210:217] or 1) or 1
    div = _divisor_moeda(d) * fator
    tk = linha[12:24].strip().replace(" ", "")
    if not tk:
        return None
    fech = _preco(linha[108:121], div)
    return (
        tk, d,
        _preco(linha[56:69], div), _preco(linha[69:82], div), _preco(linha[82:95], div),
        _preco(linha[95:108], div), fech,
        int(linha[147:152]), float(int(linha[152:170])),
        int(linha[170:188]) / 100.0 / _divisor_moeda(d),
        # metadados do ativo
        linha[27:39].strip(), linha[39:49].strip(), linha[10:12], linha[230:242].strip(),
    )


def marca_provento(especificacao: str) -> str | None:
    """Marca de provento em dinheiro na especificação do papel ("PN *ED", "ON  EJ  N1", "CI  ER"), ou None.

    Depois da classe (3 primeiros caracteres) a B3 põe E + letras: D = dividendo, J = juros sobre capital,
    R = rendimento, B = bonificação, S = subscrição. Só D, J e R são dinheiro."""
    for tok in (especificacao or "")[3:].replace("*", " ").split():
        if tok[0] == "E" and 2 <= len(tok) <= 4 and tok.isalpha() and any(ch in tok[1:] for ch in "DJR"):
            return tok
    return None


def marca_bonificacao(especificacao: str) -> str | None:
    """Marca de ex-bonificação na especificação ("PN  EB", "ON  EBD"): ações novas de graça, preço cai na proporção."""
    for tok in (especificacao or "")[3:].replace("*", " ").split():
        if tok[0] == "E" and 2 <= len(tok) <= 4 and tok.isalpha() and "B" in tok[1:]:
            return tok
    return None


def importar_marcas(caminho_zip: str, conn: sqlite3.Connection) -> int:
    """Lê só as marcas (provento e bonificação) de um ZIP COTAHIST, para anos importados antes destas camadas."""
    marcas, bonus = [], []
    with zipfile.ZipFile(caminho_zip) as z:
        with z.open(z.namelist()[0]) as f:
            for raw in f:
                linha = raw.decode("latin-1")
                if linha[:2] != "01" or linha[24:27] != "010":
                    continue
                esp = linha[39:49].strip()
                m, b = marca_provento(esp), marca_bonificacao(esp)
                if m or b:
                    tk, d = linha[12:24].strip().replace(" ", ""), int(linha[2:10])
                    if m:
                        marcas.append((tk, d, m))
                    if b:
                        bonus.append((tk, d, b))
    with conn:
        conn.executemany("INSERT OR REPLACE INTO marca_ex (ticker, data, marca) VALUES (?,?,?)", marcas)
        conn.executemany("INSERT OR REPLACE INTO marca_bonus (ticker, data, marca) VALUES (?,?,?)", bonus)
    return len(marcas)


def importar_arquivo(caminho_zip: str, conn: sqlite3.Connection, ao_progresso=None) -> dict:
    """Lê um ZIP COTAHIST (anual ou diário) e grava os pregões à vista. Retorna estatísticas."""
    regs, meta, pares, marcas, bonus = [], {}, {}, [], []
    linhas = 0
    with zipfile.ZipFile(caminho_zip) as z:
        nome = z.namelist()[0]
        with z.open(nome) as f:
            for raw in f:
                r = interpretar_linha(raw.decode("latin-1"))
                if r is None:
                    continue
                regs.append(r[:10])
                tk, d = r[0], r[1]
                mp = marca_provento(r[11])
                if mp:
                    marcas.append((tk, d, mp))
                mb = marca_bonificacao(r[11])
                if mb:
                    bonus.append((tk, d, mb))
                m = meta.get(tk)
                if m is None:
                    meta[tk] = [r[10], r[11], r[12], r[13], d, d]
                else:
                    if d < m[4]:
                        m[4] = d
                    if d >= m[5]:
                        m[5] = d
                        m[0], m[1], m[2] = r[10], r[11], r[12]
                        if r[13]:
                            m[3] = r[13]
                if r[13]:
                    par = pares.get((tk, r[13]))
                    if par is None:
                        pares[(tk, r[13])] = [d, d]
                    else:
                        par[0], par[1] = min(par[0], d), max(par[1], d)
                linhas += 1
                if ao_progresso and linhas % 50000 == 0:
                    ao_progresso(linhas)
    with conn:
        conn.executemany("INSERT OR REPLACE INTO pregao VALUES (?,?,?,?,?,?,?,?,?,?)", regs)
        conn.executemany(
            """INSERT INTO ativo_b3 (ticker, nome, especificacao, codbdi, isin, primeiro_pregao, ultimo_pregao)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT(ticker) DO UPDATE SET
                 nome = CASE WHEN excluded.ultimo_pregao >= ativo_b3.ultimo_pregao THEN excluded.nome ELSE ativo_b3.nome END,
                 especificacao = CASE WHEN excluded.ultimo_pregao >= ativo_b3.ultimo_pregao THEN excluded.especificacao ELSE ativo_b3.especificacao END,
                 codbdi = CASE WHEN excluded.ultimo_pregao >= ativo_b3.ultimo_pregao THEN excluded.codbdi ELSE ativo_b3.codbdi END,
                 isin = CASE WHEN excluded.ultimo_pregao >= ativo_b3.ultimo_pregao AND excluded.isin != '' THEN excluded.isin ELSE COALESCE(NULLIF(ativo_b3.isin, ''), excluded.isin) END,
                 primeiro_pregao = MIN(ativo_b3.primeiro_pregao, excluded.primeiro_pregao),
                 ultimo_pregao = MAX(ativo_b3.ultimo_pregao, excluded.ultimo_pregao)""",
            [(tk, *m) for tk, m in meta.items()],
        )
        conn.executemany(
            """INSERT INTO ticker_isin (ticker, isin, primeiro, ultimo) VALUES (?,?,?,?)
               ON CONFLICT(ticker, isin) DO UPDATE SET primeiro = MIN(primeiro, excluded.primeiro), ultimo = MAX(ultimo, excluded.ultimo)""",
            [(tk, isin, a, b) for (tk, isin), (a, b) in pares.items()],
        )
        conn.executemany("INSERT OR IGNORE INTO calendario (data) VALUES (?)", [(d,) for d in {r[1] for r in regs}])
        conn.executemany("INSERT OR REPLACE INTO marca_ex (ticker, data, marca) VALUES (?,?,?)", marcas)
        conn.executemany("INSERT OR REPLACE INTO marca_bonus (ticker, data, marca) VALUES (?,?,?)", bonus)
    datas = {r[1] for r in regs}
    return {
        "linhas": linhas,
        "ativos": len(meta),
        "pregoes": len(datas),
        "volume": sum(r[9] for r in regs),
        "ultimo_pregao": max(datas) if datas else None,
        "marcas": len(marcas),
    }


def _baixar(url: str, destino: str, ao_bytes=None, timeout: int = 30, tentativas: int = 3) -> bool:
    """Baixa um arquivo em blocos. Retorna False se a B3 não tem o arquivo (404)."""
    ultimo = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Carteirada)"})
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(destino, "wb") as out:
                total = int(resp.headers.get("Content-Length") or 0)
                feito = 0
                while True:
                    bloco = resp.read(256 * 1024)
                    if not bloco:
                        break
                    out.write(bloco)
                    feito += len(bloco)
                    if ao_bytes:
                        ao_bytes(feito, total)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            ultimo = e
        except Exception as e:  # rede instável: tenta de novo
            ultimo = e
        time.sleep(1.5 * (i + 1))
    raise ultimo  # type: ignore[misc]


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


VERSAO_ESQUEMA = 2
FASES_ATIVAS = ("baixando", "processando", "atualizando", "indicadores", "sucessoes", "eventos", "verificando", "reprocessando", "marcas", "bonus")
ETAPAS = [
    ("precos", "Pregões da B3 desde 1986"),
    ("indicadores", "Inflação e CDI desde 1980"),
    ("sucessoes", "Empresas que trocaram de ticker (ITAU4 → ITUB4)"),
    ("proventos", "Proventos de ações e FIIs"),
    ("desdobramentos", "Desdobramentos e proventos de reserva (Yahoo)"),
    ("aprovacoes", "Data de aprovação dos dividendos da carteira (B3)"),
    ("verificacao", "Conferência preço × evento"),
    ("identidade", "Tickers antigos ligados (PET4 → PETR4)"),
    ("marcas", "Datas ex desde 1986 (anos seguidos pagando)"),
    ("bonus", "Bonificações antigas marcadas pela B3 (saltos de preço)"),
]

ESTADO_VAZIO = {"fase": "parado", "ano": None, "baixado": 0, "tamanho": 0, "linhas_ano": 0, "erro": ""}


def _ler_estado(conn: sqlite3.Connection) -> dict:
    r = conn.execute("SELECT * FROM sync_estado WHERE id = 1").fetchone()
    if not r:
        return dict(ESTADO_VAZIO, pid=None, atualizado_em=0)
    return dict(r)


def _pid_vivo(pid) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


class SincronizadorBolsa:
    """Baixa a história completa da B3 e mantém os pregões novos.

    O trabalho pesado roda num processo separado (python bolsa_historica.py), para não disputar
    a CPU com o servidor; o progresso é trocado pela tabela sync_estado.
    """

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._parar = threading.Event()
        self._proc = None
        self._vigia: threading.Thread | None = None
        self._ultima_escrita = 0.0
        self._ppid = os.getppid()
        self.estado = dict(ESTADO_VAZIO)

    def _est(self, forcar: bool = False, **kw) -> None:
        """Atualiza o estado e grava no banco (no máximo 3x por segundo, salvo mudança de fase)."""
        mudou_fase = "fase" in kw and kw["fase"] != self.estado.get("fase")
        self.estado.update(kw)
        agora = time.time()
        if not (forcar or mudou_fase or agora - self._ultima_escrita > 0.33):
            return
        self._ultima_escrita = agora
        e = self.estado
        try:
            with conectar() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO sync_estado VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (e["fase"], e["ano"], e["baixado"], e["tamanho"], e["linhas_ano"], e["erro"], os.getpid(), agora),
                )
                conn.commit()
        except sqlite3.Error:
            pass

    # ------------------------------------------------------------------ estado
    def status(self) -> dict:
        try:
            with conectar() as conn:
                anos = [dict(r) for r in conn.execute("SELECT ano, status, linhas, ativos, pregoes, volume, ultimo_pregao FROM sync_ano ORDER BY ano")]
                tot = conn.execute("SELECT COALESCE(SUM(linhas),0) l, COALESCE(SUM(pregoes),0) p FROM sync_ano WHERE status IN ('ok','reprocessar')").fetchone()
                n_ativos = conn.execute("SELECT COUNT(*) FROM ativo_b3").fetchone()[0]
                ult = conn.execute("SELECT MAX(data) FROM pregao").fetchone()[0]
                e = _ler_estado(conn)
        except Exception as ex:
            return {"ok": False, "erro": str(ex)[:200]}
        try:
            with conectar() as conn:
                et = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM sync_etapa")}
        except sqlite3.Error:
            et = {}
        if e["fase"] in FASES_ATIVAS and not _pid_vivo(e.get("pid")):
            e["fase"] = "parado"  # o processo morreu no meio: retoma na próxima abertura
        ano_atual = date.today().year
        todos = list(range(PRIMEIRO_ANO, ano_atual + 1))
        prontos = {a["ano"] for a in anos if a["status"] in ("ok", "reprocessar")}
        resolvidos = prontos | {a["ano"] for a in anos if a["status"] == "indisponivel"}
        # "já dá pra usar" quando os anos prioritários estão no banco
        usavel = all(a in resolvidos for a in range(ano_atual - ANOS_PRIORITARIOS + 1, ano_atual + 1)) and bool(prontos)
        desde = None
        for a in range(ano_atual, PRIMEIRO_ANO - 1, -1):
            if a in resolvidos:
                desde = a if a in prontos else desde
            else:
                break
        pct_ano = (e["baixado"] / e["tamanho"]) if e["tamanho"] else 0.0
        extra = pct_ano * 0.8 if e["fase"] == "baixando" else 0.9 if e["fase"] == "processando" else 0
        fracao = (len(resolvidos & set(todos)) + extra) / len(todos)
        return {
            "ok": True,
            "fase": e["fase"],
            "ano_em_andamento": e["ano"] if e["fase"] in ("baixando", "processando", "atualizando", "reprocessando") else None,
            "pct_ano": round(pct_ano * 100, 1),
            "progresso_pct": round(min(fracao, 1.0) * 100, 1),
            "anos_prontos": len(prontos & set(todos)),
            "anos_total": len(todos),
            "completo": resolvidos.issuperset(todos),
            "usavel": usavel,
            "pronto_desde": desde,
            "pregoes_registrados": int(tot["l"]),
            "dias_de_pregao": int(tot["p"]),
            "ativos": int(n_ativos),
            "ultimo_pregao": ult,
            "anos": anos,
            "marcos": {str(k): v for k, v in MARCOS_BR.items()},
            "erro": e.get("erro") or "",
            "etapas": [
                {"id": i, "nome": nome, "status": (et.get(i) or {}).get("status") or "pendente",
                 "feito": (et.get(i) or {}).get("feito") or 0, "total": (et.get(i) or {}).get("total") or 0,
                 "detalhe": (et.get(i) or {}).get("detalhe") or ""}
                for i, nome in ETAPAS
            ],
            "trabalhando": e["fase"] in FASES_ATIVAS,
        }

    # ------------------------------------------------------------------ execução (lado do servidor)
    def iniciar(self) -> bool:
        """Dispara o processo de sincronização (se não houver um rodando) e um vigia que repete a cada 3 h."""
        if self._vigia is None or not self._vigia.is_alive():
            self._parar.clear()
            self._vigia = threading.Thread(target=self._vigiar, name="carteirada-bolsa", daemon=True)
            self._vigia.start()
        return self._disparar()

    def _disparar(self) -> bool:
        with self._trava:
            if self._proc is not None and self._proc.poll() is None:
                return False
            try:
                with conectar() as conn:
                    e = _ler_estado(conn)
                if e.get("pid") and e["pid"] != os.getpid() and _pid_vivo(e["pid"]) and time.time() - (e.get("atualizado_em") or 0) < 120:
                    return False  # outro processo já está sincronizando
            except sqlite3.Error:
                pass
            import subprocess
            import sys
            self._proc = subprocess.Popen(
                [sys.executable, os.path.abspath(__file__), "--sincronizar"],
                stdout=self._abrir_log(), stderr=subprocess.STDOUT, env=dict(os.environ),
            )
            return True

    @staticmethod
    def _abrir_log():
        """Tudo que o processo da sincronização imprime (inclusive o erro que o derrubou) fica em data/bolsa_sync.log."""
        import subprocess
        try:
            caminho = os.path.join(os.path.dirname(caminho_banco()), "bolsa_sync.log")
            if os.path.exists(caminho) and os.path.getsize(caminho) > 512 * 1024:
                os.replace(caminho, caminho + ".antigo")
            log = open(caminho, "a", encoding="utf-8")
            log.write(f"\n=== sincronização iniciada em {_agora()} ===\n")
            log.flush()
            return log
        except OSError:
            return subprocess.DEVNULL

    def _pendencia(self) -> str:
        """O que ficou por fazer na última sincronização (vazio = nada). Fonte fora do ar não espera a próxima abertura."""
        try:
            with conectar() as conn:
                e = _ler_estado(conn)
                if e["fase"] in FASES_ATIVAS:
                    return "parou no meio" if not _pid_vivo(e.get("pid")) else ""
                etapas = [r[0] for r in conn.execute("SELECT id FROM sync_etapa WHERE status = 'erro'")]
                anos = [r[0] for r in conn.execute("SELECT ano FROM sync_ano WHERE status = 'erro'")]
                ativos = conn.execute("SELECT COUNT(*) FROM cobertura_evento WHERE status = 'erro'").fetchone()[0]
                faltam = [a for a in range(PRIMEIRO_ANO, date.today().year + 1)
                          if not conn.execute("SELECT 1 FROM sync_ano WHERE ano = ?", (a,)).fetchone()]
        except sqlite3.Error:
            return ""
        partes = []
        if etapas:
            partes.append("etapas com erro: " + ", ".join(etapas))
        if anos or faltam:
            partes.append(f"{len(set(anos) | set(faltam))} ano(s) sem pregões")
        if ativos:
            partes.append(f"{ativos} ativo(s) sem proventos")
        if e["fase"] == "com_erro" and not partes:
            partes.append(e.get("erro") or "terminou com erro")
        return " · ".join(partes)

    # depois de uma sincronização com pendência, tenta de novo em 2, 5, 15 e 30 minutos; sem pendência, a cada 3 horas
    ESPERAS_NOVA_TENTATIVA_S = (120, 300, 900, 1800)
    CICLO_NORMAL_S = 3 * 3600
    PASSO_VIGIA_S = 30

    def _vigiar(self) -> None:
        tentativa, terminou_em, pendencia = 0, None, ""
        while not self._parar.wait(self.PASSO_VIGIA_S):
            if self._proc is not None and self._proc.poll() is None:
                terminou_em = None             # ainda trabalhando
                continue
            if terminou_em is None:            # acabou agora: vê uma vez o que ficou por fazer
                terminou_em = time.time()
                pendencia = self._pendencia()
                if not pendencia:
                    tentativa = 0
                self._avisar_fim()
            parado_ha = time.time() - terminou_em
            if pendencia and tentativa < len(self.ESPERAS_NOVA_TENTATIVA_S):
                if parado_ha >= self.ESPERAS_NOVA_TENTATIVA_S[tentativa] and self._disparar():
                    tentativa += 1             # falha que não passa: quatro tentativas rápidas e volta ao ciclo normal
                    terminou_em = None         # a próxima espera conta a partir do fim desta tentativa
            elif parado_ha >= self.CICLO_NORMAL_S:
                if self._disparar():
                    terminou_em = None

    ao_terminar = None   # quem abriu o app põe aqui o que fazer quando a sincronização acaba

    def _avisar_fim(self) -> None:
        if self._proc is None or self.ao_terminar is None:
            return                     # nada rodou nesta abertura (ou ninguém pediu aviso)
        try:
            self.ao_terminar()
        except Exception:
            pass

    def parar(self) -> None:
        self._parar.set()
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()

    def _deve_parar(self) -> bool:
        return self._parar.is_set() or os.getppid() != self._ppid  # servidor fechou: para junto

    def _ordem_anos(self, prontos: set[int]) -> list[int]:
        hoje = date.today().year
        recentes = list(range(hoje, hoje - ANOS_PRIORITARIOS, -1))
        antigos = list(range(hoje - ANOS_PRIORITARIOS, PRIMEIRO_ANO - 1, -1))
        return [a for a in recentes + antigos if a not in prontos]

    def _etapa(self, id_: str, forcar: bool = False, **kw) -> None:
        agora = time.time()
        chave = "_etapa_" + id_
        if not forcar and agora - getattr(self, chave, 0.0) < 0.5 and kw.get("status") in (None, "executando"):
            return
        setattr(self, chave, agora)
        try:
            with conectar() as conn:
                atual = conn.execute("SELECT * FROM sync_etapa WHERE id = ?", (id_,)).fetchone()
                d = dict(atual) if atual else {"id": id_, "status": "pendente", "feito": 0, "total": 0, "detalhe": ""}
                d.update(kw)
                conn.execute("INSERT OR REPLACE INTO sync_etapa VALUES (?,?,?,?,?,?)",
                             (id_, d["status"], d["feito"], d["total"], d["detalhe"], _agora()))
                conn.commit()
        except sqlite3.Error:
            pass

    def _migrar(self) -> None:
        """Bancos sincronizados antes da camada de identidade: preenche o que dá na hora e agenda o resto."""
        with conectar() as conn:
            r = conn.execute("SELECT valor FROM meta WHERE chave = 'versao_esquema'").fetchone()
            versao = int(r[0]) if r else 1
            if versao >= VERSAO_ESQUEMA:
                return
            tem_pregao = conn.execute("SELECT 1 FROM pregao LIMIT 1").fetchone()
            sem_ident = not conn.execute("SELECT 1 FROM ticker_isin LIMIT 1").fetchone()
            with conn:
                if tem_pregao:
                    conn.execute("INSERT OR IGNORE INTO calendario (data) SELECT DISTINCT data FROM pregao")
                if tem_pregao and sem_ident:
                    # aproximação imediata (último ISIN de cada ticker); a releitura dos arquivos refina depois
                    conn.execute("""INSERT OR IGNORE INTO ticker_isin (ticker, isin, primeiro, ultimo)
                                    SELECT ticker, isin, primeiro_pregao, ultimo_pregao FROM ativo_b3 WHERE isin != ''""")
                    conn.execute("UPDATE sync_ano SET status = 'reprocessar' WHERE status = 'ok'")
                conn.execute("INSERT OR REPLACE INTO meta (chave, valor) VALUES ('versao_esquema', ?)", (str(VERSAO_ESQUEMA),))

    def _rodar(self) -> None:
        if not self._trava.acquire(blocking=False):
            return
        try:
            # sobras de uma sincronização interrompida (só os arquivos temporários criados aqui)
            pasta = os.path.join(os.path.dirname(caminho_banco()), "cache_b3")
            if os.path.isdir(pasta):
                for nome in os.listdir(pasta):
                    if (nome.startswith("cotahist_") or nome.startswith("dia_")) and nome.endswith(".zip"):
                        try:
                            os.remove(os.path.join(pasta, nome))
                        except OSError:
                            pass
            self._migrar()
            # 1) preços: anos que faltam, do mais novo ao mais antigo, e depois os pregões diários
            with conectar() as conn:
                feitos = {r[0] for r in conn.execute("SELECT ano FROM sync_ano WHERE status IN ('ok','indisponivel','reprocessar')")}
            faltam = self._ordem_anos(feitos)
            total_anos = date.today().year - PRIMEIRO_ANO + 1
            self._etapa("precos", forcar=True, status="executando", feito=total_anos - len(faltam), total=total_anos)
            for ano in faltam:
                if self._deve_parar():
                    return
                self._sincronizar_ano(ano)
                self._etapa("precos", feito=total_anos - len(faltam) + faltam.index(ano) + 1, detalhe=str(ano))
            if self._deve_parar():
                return
            self.atualizar_dias()
            self._etapa("precos", forcar=True, status="ok", feito=total_anos, detalhe="")
            # 2) inflação e CDI
            self._rodar_indicadores()
            # 2b) sucessões (precisa dos pregões; vem antes da coleta para buscar os proventos dos tickers antigos)
            self._rodar_sucessoes()
            # 3) proventos e desdobramentos da bolsa inteira, em paralelo (fontes diferentes)
            self._rodar_eventos()
            # 4) conferência preço × evento
            self._rodar_verificacao()
            # 5) releitura dos anos antigos para ligar tickers que mudaram de nome
            self._rodar_identidade()
            # 6) marcas de data ex dos anos antigos (prova de provento onde nenhuma fonte guardou o valor)
            self._rodar_marcas()
            # 7) saltos sem evento: relê o ano na B3 atrás da marca de bonificação e confere de novo
            self._rodar_bonus()
            try:
                import bolsa_ajuste
                bolsa_ajuste.atualizar_ranking()
            except Exception as e:  # o ranking é derivado: se falhar, a tela recalcula sozinha
                print("ranking:", e, flush=True)
            self._est(forcar=True, fase="em_dia" if not self.estado["erro"] else "com_erro", ano=None, baixado=0, tamanho=0)
        finally:
            self._trava.release()

    def _rodar_sucessoes(self) -> None:
        import bolsa_sucessoes
        self._est(fase="sucessoes")
        self._etapa("sucessoes", forcar=True, status="executando")
        try:
            with conectar() as conn:
                r = bolsa_sucessoes.verificar_sucessoes(conn)
            try:
                with conectar() as conn:
                    novas = bolsa_sucessoes.sugerir_sucessoes(conn)
                    pendentes = len(bolsa_sucessoes.listar_sugestoes(conn))
            except Exception as e:  # sugestão é extra: não derruba a etapa
                novas, pendentes = [], 0
                print("sugestões de sucessão:", e, flush=True)
            ok = sum(1 for x in r if x["status"] == "ok")
            recusadas = [x["antigo"] + "→" + x["novo"] for x in r if x["status"] == "recusada"]
            det = [f"recusadas pelo preço: {', '.join(recusadas)}"] if recusadas else []
            if pendentes:
                det.append(f"{pendentes} trocas de ticker achadas para você confirmar")
            self._etapa("sucessoes", forcar=True, status="ok", feito=ok, total=len(r), detalhe=" · ".join(det)[:160])
        except Exception as e:
            self._etapa("sucessoes", forcar=True, status="erro", detalhe=str(e)[:160])

    def _rodar_marcas(self) -> None:
        """Relê só as marcas de provento dos anos importados antes desta camada (até ANO_MARCAS_ATE)."""
        with conectar() as conn:
            feitos = {r[0] for r in conn.execute("SELECT ano FROM marca_ano")}
            com_preco = {r[0] for r in conn.execute("SELECT ano FROM sync_ano WHERE status IN ('ok','reprocessar')")}
        anos = [a for a in range(ANO_MARCAS_ATE, PRIMEIRO_ANO - 1, -1) if a in com_preco and a not in feitos]
        total = len([a for a in range(PRIMEIRO_ANO, ANO_MARCAS_ATE + 1) if a in com_preco])
        if not anos:
            self._etapa("marcas", forcar=True, status="ok", feito=total, total=total, detalhe="")
            return
        self._est(fase="marcas")
        self._etapa("marcas", forcar=True, status="executando", feito=total - len(anos), total=total)
        pasta = os.path.join(os.path.dirname(caminho_banco()), "cache_b3")
        os.makedirs(pasta, exist_ok=True)
        for i, ano in enumerate(anos):
            if self._deve_parar():
                return
            fd, tmp = tempfile.mkstemp(prefix=f"cotahist_{ano}_", suffix=".zip", dir=pasta)
            os.close(fd)
            try:
                if _baixar(URL_ANO.format(ano=ano), tmp, ao_bytes=lambda *a: None):
                    with conectar() as conn:
                        n = importar_marcas(tmp, conn)
                        conn.execute("INSERT OR REPLACE INTO marca_ano VALUES (?,?,?)", (ano, n, _agora()))
                        conn.commit()
            except Exception as e:
                self._etapa("marcas", forcar=True, detalhe=f"{ano}: {str(e)[:120]}")
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            self._etapa("marcas", feito=total - len(anos) + i + 1, total=total, detalhe=str(ano))
        self._etapa("marcas", forcar=True, status="ok", feito=total, total=total, detalhe="")

    def _rodar_bonus(self) -> None:
        """Para cada ano com salto de preço sem evento, relê as marcas de bonificação da B3 e refaz a conferência
        dos papéis afetados. Bonificação antiga (hiperinflação) quase nunca ficou registrada nas fontes."""
        import bolsa_ajuste
        with conectar() as conn:
            feitos = {r[0] for r in conn.execute("SELECT ano FROM marca_bonus_ano")}
            com_preco = {r[0] for r in conn.execute("SELECT ano FROM sync_ano WHERE status IN ('ok','reprocessar')")}
            suspeitos = conn.execute(
                "SELECT ticker, data FROM anomalia WHERE variacao < 1 AND motivo LIKE '%sem evento registrado%' "
                "   OR motivo LIKE 'Possível desdobramento%'").fetchall()
        por_ano: dict[int, set] = {}
        for tk, d in suspeitos:
            por_ano.setdefault(d // 10000, set()).add(tk)
        anos = sorted(a for a in por_ano if a in com_preco and a not in feitos)
        afetados = sorted({tk for a in por_ano for tk in por_ano[a]})
        self._etapa("bonus", forcar=True, status="executando", feito=0, total=len(anos))
        pasta = os.path.join(os.path.dirname(caminho_banco()), "cache_b3")
        os.makedirs(pasta, exist_ok=True)
        for i, ano in enumerate(anos):
            if self._deve_parar():
                return
            self._est(fase="bonus")
            fd, tmp = tempfile.mkstemp(prefix=f"cotahist_{ano}_", suffix=".zip", dir=pasta)
            os.close(fd)
            try:
                if _baixar(URL_ANO.format(ano=ano), tmp, ao_bytes=lambda *a: None):
                    with conectar() as conn:
                        importar_marcas(tmp, conn)
                        n = conn.execute("SELECT COUNT(*) FROM marca_bonus WHERE data BETWEEN ? AND ?",
                                         (ano * 10000, ano * 10000 + 1231)).fetchone()[0]
                        conn.execute("INSERT OR REPLACE INTO marca_bonus_ano VALUES (?,?,?)", (ano, n, _agora()))
                        conn.commit()
            except Exception as e:
                self._etapa("bonus", forcar=True, detalhe=f"{ano}: {str(e)[:120]}")
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            self._etapa("bonus", feito=i + 1, total=len(anos), detalhe=str(ano))
        deduzidos = 0
        if anos:
            with conectar() as conn:
                for tk in afetados:
                    deduzidos += sum(1 for a in bolsa_ajuste.verificar(conn, tk) if "bonificação" in a["motivo"].lower()
                                     and "deduzid" in a["motivo"])
        self._etapa("bonus", forcar=True, status="ok", feito=len(anos), total=len(anos),
                    detalhe=f"{deduzidos} bonificações antigas deduzidas" if deduzidos else "")

    def _rodar_indicadores(self) -> None:
        import bolsa_indicadores
        self._est(fase="indicadores")
        self._etapa("indicadores", forcar=True, status="executando")
        try:
            with conectar() as conn:
                r = bolsa_indicadores.atualizar(conn)
            self._etapa("indicadores", forcar=True, status="ok", feito=sum(r.values()), total=sum(r.values()),
                        detalhe=", ".join(f"{k}: {v}" for k, v in r.items()))
        except Exception as e:
            self._etapa("indicadores", forcar=True, status="erro", detalhe=str(e)[:160])

    OPERARIOS_POR_FONTE = 3

    def _rodar_eventos(self) -> None:
        import bolsa_eventos as be
        self._est(fase="eventos")

        def trabalhar(fonte: str, etapa: str, coletar, pausa: float):
            """Vários pedidos ao mesmo tempo por fonte, cada um com a sua pausa (medido em 19/12/2026: 3 de cada vez,
            nenhuma recusa, 3x mais rápido). A fila continua na ordem: carteira primeiro. Se a fonte pedir calma
            (HTTP 429 ou 403), só um operário continua, no ritmo antigo, e o que falhou volta na próxima tentativa."""
            conn = conectar()
            try:
                fila = be.fila_de_aprovacoes(conn) if fonte == "b3_aprovacao" else be.fila_de_coleta(conn, fonte)
                total = len(fila)
                self._etapa(etapa, forcar=True, status="executando" if total else "ok", feito=0, total=total)
                trava, calma = threading.Lock(), threading.Event()
                andamento = {"proximo": 0, "feitos": 0}

                def operario(numero: int):
                    c = conectar()
                    try:
                        while not self._deve_parar() and not (calma.is_set() and numero > 0):
                            with trava:
                                i = andamento["proximo"]
                                if i >= total:
                                    return
                                andamento["proximo"] = i + 1
                            tk, fii = fila[i]
                            coletar(c, tk, fii)
                            falha = c.execute("SELECT erro FROM cobertura_evento WHERE ticker = ? AND fonte = ? AND status = 'erro'",
                                              (tk, fonte)).fetchone()
                            if falha and any(cod in (falha[0] or "") for cod in ("429", "403")):
                                calma.set()
                            with trava:
                                andamento["feitos"] += 1
                                feitos = andamento["feitos"]
                            self._etapa(etapa, feito=feitos, total=total, detalhe=tk)
                            time.sleep(pausa)
                    finally:
                        c.close()

                operarios = [threading.Thread(target=operario, args=(n,), name=f"eventos-{fonte}-{n}")
                             for n in range(min(self.OPERARIOS_POR_FONTE, max(1, total)))]
                for o in operarios:
                    o.start()
                for o in operarios:
                    o.join()
                if self._deve_parar():
                    return
                erros = conn.execute("SELECT COUNT(*) FROM cobertura_evento WHERE fonte = ? AND status = 'erro'", (fonte,)).fetchone()[0]
                self._etapa(etapa, forcar=True, status="ok", feito=total, total=total,
                            detalhe=f"{erros} ativo(s) com falha, tento de novo depois" if erros else "")
            except Exception as e:
                self._etapa(etapa, forcar=True, status="erro", detalhe=str(e)[:160])
            finally:
                conn.close()

        t1 = threading.Thread(target=trabalhar, args=("fundamentus", "proventos", lambda c, tk, fii: be.coletar_fundamentus(c, tk, fii), be.PAUSA_FUNDAMENTUS_S))
        t2 = threading.Thread(target=trabalhar, args=("yahoo", "desdobramentos", lambda c, tk, fii: be.coletar_yahoo(c, tk, fii), be.PAUSA_YAHOO_S))
        t3 = threading.Thread(target=trabalhar, args=("b3_aprovacao", "aprovacoes", lambda c, tk, fii: be.coletar_aprovacoes_b3(c, tk), be.PAUSA_B3_S))
        t1.start(); t2.start(); t3.start()
        t1.join(); t2.join(); t3.join()

    def _rodar_verificacao(self) -> None:
        if self._deve_parar():
            return
        import bolsa_ajuste
        self._est(fase="verificando")
        conn = conectar()
        try:
            tks = [r[0] for r in conn.execute(
                "SELECT DISTINCT ticker FROM cobertura_evento WHERE status = 'ok' AND eventos > 0")]
            self._etapa("verificacao", forcar=True, status="executando", feito=0, total=len(tks))
            achados = 0
            for i, tk in enumerate(tks):
                if self._deve_parar():
                    return
                achados += len(bolsa_ajuste.verificar(conn, tk))
                self._etapa("verificacao", feito=i + 1, total=len(tks), detalhe=tk)
            self._etapa("verificacao", forcar=True, status="ok", feito=len(tks), total=len(tks),
                        detalhe=f"{achados} ponto(s) para conferir")
        except Exception as e:
            self._etapa("verificacao", forcar=True, status="erro", detalhe=str(e)[:160])
        finally:
            conn.close()

    def _rodar_identidade(self) -> None:
        with conectar() as conn:
            anos = [r[0] for r in conn.execute("SELECT ano FROM sync_ano WHERE status = 'reprocessar' ORDER BY ano DESC")]
        if not anos:
            self._etapa("identidade", forcar=True, status="ok", detalhe="")
            return
        self._etapa("identidade", forcar=True, status="executando", feito=0, total=len(anos))
        for i, ano in enumerate(anos):
            if self._deve_parar():
                return
            self._sincronizar_ano(ano, fase="reprocessando")
            self._etapa("identidade", feito=i + 1, total=len(anos), detalhe=str(ano))
        self._etapa("identidade", forcar=True, status="ok", feito=len(anos), total=len(anos), detalhe="")

    def _sincronizar_ano(self, ano: int, fase: str = "baixando") -> None:
        self._est(fase=fase, ano=ano, baixado=0, tamanho=0, linhas_ano=0)
        pasta = os.path.join(os.path.dirname(caminho_banco()), "cache_b3")
        os.makedirs(pasta, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f"cotahist_{ano}_", suffix=".zip", dir=pasta)
        os.close(fd)
        try:
            def _bytes(feito, total):
                self._est(baixado=feito, tamanho=total)

            existe = _baixar(URL_ANO.format(ano=ano), tmp, ao_bytes=_bytes)
            with conectar() as conn:
                if not existe:
                    conn.execute("INSERT OR REPLACE INTO sync_ano (ano, status, erro, atualizado_em) VALUES (?, 'indisponivel', 'B3 não publica este ano', ?)", (ano, _agora()))
                    conn.commit()
                    return
                self._est(fase="processando" if fase == "baixando" else fase)
                est = importar_arquivo(tmp, conn, ao_progresso=lambda n: self._est(linhas_ano=n))
                conn.execute(
                    "INSERT OR REPLACE INTO sync_ano (ano, status, linhas, ativos, pregoes, volume, ultimo_pregao, erro, atualizado_em) VALUES (?, 'ok', ?, ?, ?, ?, ?, '', ?)",
                    (ano, est["linhas"], est["ativos"], est["pregoes"], est["volume"], est["ultimo_pregao"], _agora()),
                )
                conn.execute("INSERT OR REPLACE INTO marca_ano VALUES (?,?,?)", (ano, est.get("marcas", 0), _agora()))
                conn.execute("INSERT OR REPLACE INTO marca_bonus_ano VALUES (?,?,?)", (ano, 0, _agora()))
                conn.commit()
        except Exception as e:
            self._est(forcar=True, erro=f"{ano}: {str(e)[:160]}")
            with conectar() as conn:
                conn.execute("INSERT OR REPLACE INTO sync_ano (ano, status, erro, atualizado_em) VALUES (?, 'erro', ?, ?)", (ano, str(e)[:200], _agora()))
                conn.commit()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def atualizar_dias(self, hoje: date | None = None) -> int:
        """Baixa os arquivos diários da B3 de cada dia útil depois do último pregão no banco."""
        hoje = hoje or date.today()
        with conectar() as conn:
            ult = conn.execute("SELECT MAX(data) FROM pregao").fetchone()[0]
        if not ult:
            return 0
        d = datetime.strptime(str(ult), "%Y%m%d").date() + timedelta(days=1)
        novos = 0
        pasta = os.path.join(os.path.dirname(caminho_banco()), "cache_b3")
        os.makedirs(pasta, exist_ok=True)
        while d <= hoje and not self._deve_parar():
            if d.weekday() < 5:
                self._est(fase="atualizando", ano=d.year)
                tmp = os.path.join(pasta, f"dia_{d:%Y%m%d}.zip")
                try:
                    if _baixar(URL_DIA.format(ddmmaaaa=f"{d:%d%m%Y}"), tmp, timeout=20, tentativas=2):
                        with conectar() as conn:
                            est = importar_arquivo(tmp, conn)
                            conn.execute(
                                """UPDATE sync_ano SET linhas = linhas + ?, pregoes = pregoes + ?, volume = volume + ?,
                                   ultimo_pregao = MAX(COALESCE(ultimo_pregao,0), ?), atualizado_em = ? WHERE ano = ?""",
                                (est["linhas"], est["pregoes"], est["volume"], est["ultimo_pregao"] or 0, _agora(), d.year),
                            )
                            conn.commit()
                        novos += 1
                except Exception as e:
                    self._est(forcar=True, erro=f"{d:%d/%m/%Y}: {str(e)[:120]}")
                finally:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
            d += timedelta(days=1)
        return novos


SINCRONIZADOR = SincronizadorBolsa()


def historico(ticker: str, desde: int | None = None) -> list[dict]:
    """Pregões de um ativo (preços nominais em R$, sem ajuste de proventos)."""
    tk = (ticker or "").upper().strip()
    if not tk.isalnum():
        return []
    with conectar() as conn:
        rows = conn.execute(
            "SELECT data, abertura, maxima, minima, fechamento, volume FROM pregao WHERE ticker = ? AND data >= ? ORDER BY data",
            (tk, int(desde or 0)),
        ).fetchall()
    return [dict(r) for r in rows]


if __name__ == "__main__":
    import sys
    if "--sincronizar" in sys.argv:
        SincronizadorBolsa()._rodar()
