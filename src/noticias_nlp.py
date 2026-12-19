"""Inteligência contextual de notícias econômicas — Carteirada V2.0.

Supera a classificação por palavras-chave simples da V1:
- Parsing rigoroso de datas (RFC 2822 / ISO 8601) com fuso horário BRT (-03:00).
- Separação entre acontecimentos recentes (24h/72h/7d) e notícias antigas.
- Identificação de entidades (empresas, tickers, países, commodities, indicadores).
- Classificação de direção do evento com tratamento de negação e distinção entre
  fato efetivo, manutenção, expectativa e redução/escalada de tensão.
- Deduplicação e detecção de republicações preservando a fonte original.
"""
import email.utils
import re
import time
import unicodedata
from datetime import datetime, timezone, timedelta

BRT = timezone(timedelta(hours=-3))


def _norm(txt: str) -> str:
    nfkd = unicodedata.normalize("NFKD", txt or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def parse_data_noticia(pub_str: str, fallback_ts: int | None = None) -> tuple[int, str, str]:
    """Converte data de notícia (RFC 2822 ou ISO) para (epoch_utc, iso_brt, status_data)."""
    s = (pub_str or "").strip()
    dt = None
    if s:
        try:
            dt = email.utils.parsedate_to_datetime(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = None
        if dt is None:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
                try:
                    dt = datetime.strptime(s[:25], fmt)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=BRT)
                    break
                except ValueError:
                    continue
    if dt is not None:
        ts = int(dt.timestamp())
        iso_brt = dt.astimezone(BRT).strftime("%Y-%m-%d %H:%M:%S")
        return ts, iso_brt, "OBSERVADO"
    if fallback_ts is not None:
        dt_fb = datetime.fromtimestamp(fallback_ts, tz=BRT)
        return fallback_ts, dt_fb.strftime("%Y-%m-%d %H:%M:%S"), "DESCONHECIDA"
    return 0, "", "INDISPONIVEL"


def janela_temporal_noticia(publicado_ts: int, agora_ts: int | None = None) -> tuple[str, float]:
    """Classifica a idade da notícia e retorna (janela, novidade_score 0..1)."""
    if not publicado_ts or publicado_ts <= 0:
        return "sem_data", 0.2
    now = agora_ts if agora_ts is not None else int(time.time())
    idade_h = (now - publicado_ts) / 3600.0
    if idade_h < -2:
        # Data futura inconsistente
        return "inconsistente", 0.1
    if idade_h <= 24:
        return "24h", 1.0
    if idade_h <= 72:
        return "72h", 0.75
    if idade_h <= 168:
        return "7d", 0.45
    if idade_h <= 720:
        return "30d", 0.15
    return "antiga", 0.0


ENTIDADES_MAPA = {
    "empresas": {
        "petrobras": "PETR4",
        "vale": "VALE3",
        "itau": "ITUB4",
        "bradesco": "BBDC4",
        "banco do brasil": "BBAS3",
        "santander": "SANB11",
        "btg": "BPAC11",
        "weg": "WEGE3",
        "embraer": "EMBR3",
        "azul": "AZUL4",
        "gol": "GOLL4",
        "ambev": "ABEV3",
        "jbs": "JBSS3",
        "suzano": "SUZB3",
        "klabin": "KLBN11",
        "eletrobras": "ELET3",
        "sabesp": "SBSP3",
        "apple": "AAPL",
        "nvidia": "NVDA",
        "microsoft": "MSFT",
        "tesla": "TSLA",
    },
    "paises": [
        "brasil", "eua", "estados unidos", "china", "russia", "ucrania",
        "israel", "ira", "argentina", "europa", "alemanha", "japao", "oriente medio",
    ],
    "commodities": [
        "petroleo", "brent", "wti", "minerio de ferro", "ouro", "soja", "milho", "cafe", "celulose", "gas natural",
    ],
    "indicadores": [
        "selic", "ipca", "igp-m", "pib", "dolar", "ptax", "cpi", "payroll", "juros", "inflacao", "desemprego", "arcabouco",
    ],
}

# Regras de eventos com direcao explicita e distincao entre fato efetivo, manutencao e expectativa
_RE_EXPECTATIVA = re.compile(r"\b(espera|preve|projeta|aposta|estima|pode|deve|sinaliza|mercado ve|analistas veem|expectativa)\b")
_RE_NEGACAO = re.compile(r"\b(nao|sem|descarta|nega|afasta|recua de|cancela|desmente)\b")


def classificar_noticia_contextual(
    titulo: str,
    fonte: str = "",
    publicado_em: str = "",
    tickers_carteira: list[str] | None = None,
    agora_ts: int | None = None,
) -> dict:
    """Analisa uma manchete economicamente (sem IA) com entidade, evento, direção e janela."""
    n = _norm(titulo)
    pub_ts, pub_brt, status_data = parse_data_noticia(publicado_em)
    janela, novidade = janela_temporal_noticia(pub_ts, agora_ts=agora_ts)

    # 1) Entidades
    entidades = {"empresas": [], "tickers": [], "paises": [], "commodities": [], "indicadores": []}
    for emp, tk in ENTIDADES_MAPA["empresas"].items():
        if re.search(rf"\b{re.escape(emp)}\b", n):
            entidades["empresas"].append(emp.title())
            if tk not in entidades["tickers"]:
                entidades["tickers"].append(tk)
    # Tickers explicitos na manchete (ex: PETR4, MXRF11)
    for m in re.findall(r"\b([A-Z]{4}\d{1,2})\b", titulo or ""):
        if m not in entidades["tickers"]:
            entidades["tickers"].append(m)
    for p in ENTIDADES_MAPA["paises"]:
        if re.search(rf"\b{re.escape(p)}\b", n):
            entidades["paises"].append(p.title())
    for c in ENTIDADES_MAPA["commodities"]:
        if re.search(rf"\b{re.escape(c)}\b", n):
            entidades["commodities"].append(c)
    for ind in ENTIDADES_MAPA["indicadores"]:
        if re.search(rf"\b{re.escape(ind)}\b", n):
            entidades["indicadores"].append(ind)

    eh_expectativa = bool(_RE_EXPECTATIVA.search(n))
    tem_negacao = bool(_RE_NEGACAO.search(n))

    evento_tipo = "geral"
    direcao = "neutro"
    temas = []

    # 2) Petroleo
    if re.search(r"\b(petroleo|brent|wti|barril|opep|opec)\b", n):
        temas.append("petroleo")
        evento_tipo = "petroleo"
        if re.search(r"\b(dispara|sobe|salta|avanca|alta|disparada|explode|acelera|rally)\b", n) and not tem_negacao:
            direcao = "choque_positivo_petroleo"
        elif re.search(r"\b(despenca|cai|recua|tomba|queda|desaba|afunda|derrete)\b", n) and not tem_negacao:
            direcao = "choque_negativo_petroleo"
        else:
            direcao = "estavel_petroleo"

    # 3) Geopolitica / Guerra / Conflito
    if re.search(r"\b(guerra|conflito|missil|ataque|bombardeio|invasao|cessar-fogo|cessar fogo|tregua|acordo de paz|tensao geopolitica|militar)\b", n):
        temas.append("guerra")
        if evento_tipo == "geral":
            evento_tipo = "geopolitica"
        if re.search(r"\b(cessar-fogo|cessar fogo|tregua|acordo de paz|distensao|negociacao de paz|recuo militar|fim do conflito)\b", n) and not tem_negacao:
            if evento_tipo == "geopolitica":
                direcao = "reducao_tensao"
        elif re.search(r"\b(intensifica|escala|escalada|ataque|bombardeio|invade|invasao|retalia|missil|agrava|explode)\b", n) and not tem_negacao:
            if evento_tipo == "geopolitica":
                direcao = "escalada_tensao"
        elif evento_tipo == "geopolitica":
            direcao = "monitoramento_geopolitico"

    # 4) Juros / Banco Central / Copom / Fed
    if re.search(r"\b(selic|copom|juros|fed\b|banco central|taxa basica|di futuro)\b", n):
        temas.append("juros")
        if evento_tipo == "geral":
            evento_tipo = "juros"
            if re.search(r"\b(mantem|manutencao|estavel|inalterada|segura|conserva)\b", n) and not tem_negacao:
                direcao = "expectativa_manutencao_juros" if eh_expectativa else "manutencao_juros"
            elif re.search(r"\b(aumenta|eleva|sobe|alta|aperto|endurece|acelera)\b", n) and not tem_negacao:
                direcao = "expectativa_alta_juros" if eh_expectativa else "alta_efetiva_juros"
            elif re.search(r"\b(corta|reduz|reducao|corte|queda|baixa|afrouxa|alivia)\b", n) and not tem_negacao:
                direcao = "expectativa_reducao_juros" if eh_expectativa else "reducao_efetiva_juros"
            else:
                direcao = "neutro_juros"

    # 5) Dolar / Cambio
    if re.search(r"\b(dolar|cambio|ptax|moeda americana)\b", n):
        temas.append("dolar")
        if evento_tipo == "geral":
            evento_tipo = "cambio"
            if re.search(r"\b(dispara|sobe|avanca|alta|valoriza|recorde)\b", n) and not tem_negacao:
                direcao = "alta_dolar"
            elif re.search(r"\b(cai|recua|despenca|queda|baixa|cede)\b", n) and not tem_negacao:
                direcao = "queda_dolar"

    # 6) Inflacao
    if re.search(r"\b(inflacao|ipca|igp-m|cpi|precos)\b", n):
        temas.append("inflacao")
        if evento_tipo == "geral":
            evento_tipo = "inflacao"
            if re.search(r"\b(sobe|acelera|acima|pressiona|alta)\b", n) and not tem_negacao:
                direcao = "alta_inflacao"
            elif re.search(r"\b(desacelera|cai|abaixo|alivia|deflacao)\b", n) and not tem_negacao:
                direcao = "alivio_inflacao"

    # 7) Outros temas complementares
    if re.search(r"\b(china|pequim|minerio|ferro|commodit)\b", n):
        temas.append("china")
    if re.search(r"\b(fiscal|arcabouco|divida publica|orcamento|imposto|tribut|deficit)\b", n):
        temas.append("fiscal")
    if re.search(r"\b(dividendo|jcp|provento|rendimento|distribuicao)\b", n):
        temas.append("dividendos")
    if re.search(r"\b(inadimpl|calote|recuperacao judicial|cra\b|cri\b|debenture|default)\b", n):
        temas.append("credito")
        if evento_tipo == "geral":
            evento_tipo = "credito"
            direcao = "estresse_credito"

    # 8) Relacao com ativos da carteira
    ativos_rel = []
    if tickers_carteira:
        tset = {t.upper() for t in tickers_carteira}
        for tk in entidades["tickers"]:
            if tk in tset:
                ativos_rel.append(tk)

    return {
        "evento_tipo": evento_tipo,
        "direcao": direcao,
        "eh_expectativa": eh_expectativa,
        "tem_negacao": tem_negacao,
        "temas": sorted(set(temas)),
        "entidades": entidades,
        "ativos_relacionados": ativos_rel,
        "publicado_ts": pub_ts,
        "publicado_iso_brt": pub_brt,
        "status_data": status_data,
        "janela": janela,
        "novidade_score": novidade,
        "eh_atual": janela in ("24h", "72h"),
        "fonte_original": fonte or "Desconhecida",
    }


def normalizar_titulo_dedup(titulo: str) -> str:
    """Normaliza título removendo sufixo de veículo para detectar duplicatas e republicações."""
    t = re.sub(r"\s*[-–|]\s*[^-–|]{2,45}$", "", titulo or "")
    t = _norm(t)
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return t[:120]


def extrair_fonte_original(titulo: str, fonte_rss: str) -> str:
    """Identifica o veículo original a partir do sufixo do título do Google News ou tag <source>."""
    if fonte_rss and fonte_rss.lower() != "google news rss":
        return fonte_rss.strip()
    m = re.search(r"\s+-\s+([^-]{2,45})$", titulo or "")
    if m:
        return m.group(1).strip()
    return fonte_rss or "Fonte não informada"



# --- Seção da notícia (Brasil, Política, Mundo, Minha carteira) ---------------------------------
# A seção sai do conteúdo do título, não da busca que trouxe a notícia: jornal brasileiro falando
# de Selic é Brasil, não "mundo". A editoria do feed de origem entra como dica quando o título não decide.
_RE_POLITICA = re.compile(
    r"\b(lula|bolsonaro|congresso|c[aâ]mara dos deputados|senado|senador|deputad|stf|supremo|planalto|"
    r"minist[eé]rio|ministr[oa]|governo federal|governador|prefeit|elei[cç]|candidat|partido|pec\b|"
    r"medida provis[oó]ria|emenda|or[cç]amento|arcabou[cç]o|reforma tribut|reforma administrativa|"
    r"haddad|fazenda|tcu|cpi\b|veto|san[cç][aã]o presidencial|decreto)", re.I)
_RE_MUNDO = re.compile(
    r"\b(eua|estados unidos|trump|biden|fed\b|federal reserve|wall street|nasdaq|s&p|dow jones|china|"
    r"pequim|xi jinping|europa|uni[aã]o europeia|bce\b|zona do euro|alemanha|fran[cç]a|reino unido|"
    r"jap[aã]o|r[uú]ssia|ucr[aâ]nia|israel|ir[aã]\b|oriente m[eé]dio|otan|opep|argentina|milei|m[eé]xico|"
    r"[ií]ndia|venezuela|guerra|tarifa[cç]o|global|mundial|internaciona)", re.I)
_RE_DESCARTE = re.compile(
    r"\b(mega-?sena|lotof[aá]cil|quina\b|loteria|lotomania|timemania|dupla sena|hor[oó]scopo|"
    r"bbb\b|reality|novela|futebol|campeonato|brasileir[aã]o|libertadores)", re.I)

SECOES = ("brasil", "politica", "mundo", "ativo")


def noticia_fora_do_assunto(titulo: str) -> bool:
    """Loteria, esporte e entretenimento vêm no feed de economia dos portais e não ajudam o investidor."""
    return bool(_RE_DESCARTE.search(titulo or ""))


def secao_noticia(titulo: str, dica: str = "", ticker: str = "") -> str:
    """Devolve brasil | politica | mundo | ativo.

    ativo: a notícia fala de um papel da carteira. O resto sai do título; se o título não decide,
    vale a editoria do feed (dica). Sem nada, é Brasil: as fontes são brasileiras.
    """
    if ticker:
        return "ativo"
    t = titulo or ""
    pol, mun = bool(_RE_POLITICA.search(t)), bool(_RE_MUNDO.search(t))
    if pol and not mun:
        return "politica"
    if mun and not pol:
        return "mundo"
    if pol and mun:
        return dica if dica in ("politica", "mundo") else "mundo"
    return dica if dica in ("brasil", "politica", "mundo") else "brasil"
