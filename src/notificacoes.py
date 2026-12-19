"""Notificações Locais, SMTP Seguro, Fila Persistente e Sanitizador de Privacidade — Carteirada V3.3 (E4 + E5).

Princípios obrigatórios:
- Credenciais/senhas/tokens NUNCA vão em texto puro no SQLite, logs, respostas HTTP, backups ou exportações.
  Armazenamento primário via Keychain do macOS (`security`) com fallback explícito apenas em memória de sessão.
- SMTP suporta TLS direto (465) e STARTTLS (587) com validação de certificado por padrão (`ssl.create_default_context()`).
- "Testar conexão" e "Enviar teste" são ações separadas e honestas.
- Múltiplos destinatários usam BCC para privacidade.
- WhatsApp/mensageria externa usa modo simulado local + compartilhamento manual com sanitizador rigoroso:
  APENAS ticker, regra, valores públicos, fonte e horário BRT — ZERO patrimônio, posições, retorno pessoal, tokens ou links 127.0.0.1.
- Fila persistente em SQLite (`alertas_fila_envio`) com estados:
  `pendente`, `aceito_provedor`, `entregue`, `falha`, `resultado_incerto`, `expirado`.
"""
import json
from contextlib import nullcontext
import os
import re
import smtplib
import socket
import ssl
import subprocess
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from db import conectar, agora_iso

BRT = timezone(timedelta(hours=-3))
KEYCHAIN_SERVICE = "Carteirada-V3.3-Notificacoes"

# Fallback em memória apenas para a sessão atual (nunca persistido em disco)
_SEGREDOS_SESSAO: dict[str, str] = {}

ESTADOS_FILA_VALIDOS = {
    "pendente",
    "aceito_provedor",
    "entregue",
    "falha",
    "resultado_incerto",
    "expirado",
}

# Padrões proibidos em mensagens externas (WhatsApp / compartilhamento público)
_PADROES_PRIVADOS = [
    re.compile(r"https?://(?:127\.0\.0\.1|localhost|0\.0\.0\.0)(?::\d+)?\S*", re.IGNORECASE),
    re.compile(r"(?:patrim[oô]nio|saldo\s+total|minha\s+posi[cç][aã]o|quantidade\s+em\s+carteira|retorno\s+pessoal|meu\s+lucro|minha\s+carteira)[^;\n.|]*", re.IGNORECASE),
    re.compile(r"(?:token|senha|password|api[_-]?key|bearer|secret)\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"),  # CPF
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),  # e-mails pessoais
]


def _keychain_disponivel() -> bool:
    return sys.platform == "darwin" and os.path.exists("/usr/bin/security")


def salvar_segredo_canal(canal: str, segredo: str, usar_keychain: bool = True) -> dict:
    """Armazena segredo no Keychain do macOS ou apenas em memória de sessão (nunca no SQLite)."""
    chave = (canal or "").strip().lower()
    if not chave:
        return {"ok": False, "erro": "Canal inválido para armazenar segredo."}
    if not segredo:
        return {"ok": False, "erro": "Segredo vazio."}

    if usar_keychain and _keychain_disponivel():
        try:
            proc = subprocess.run(
                [
                    "/usr/bin/security",
                    "add-generic-password",
                    "-U",
                    "-a", chave,
                    "-s", KEYCHAIN_SERVICE,
                    "-w", segredo,
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0:
                _SEGREDOS_SESSAO.pop(chave, None)
                return {"ok": True, "armazenamento": "keychain"}
        except Exception:
            pass

    _SEGREDOS_SESSAO[chave] = segredo
    return {"ok": True, "armazenamento": "sessao"}


def obter_segredo_canal(canal: str) -> tuple[str | None, str]:
    """Recupera segredo do Keychain ou da memória de sessão. Retorna `(segredo, origem)`."""
    chave = (canal or "").strip().lower()
    if chave in _SEGREDOS_SESSAO:
        return _SEGREDOS_SESSAO[chave], "sessao"
    if _keychain_disponivel():
        try:
            proc = subprocess.run(
                [
                    "/usr/bin/security",
                    "find-generic-password",
                    "-a", chave,
                    "-s", KEYCHAIN_SERVICE,
                    "-w",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip(), "keychain"
        except Exception:
            pass
    return None, "nenhum"


def remover_segredo_canal(canal: str) -> dict:
    chave = (canal or "").strip().lower()
    _SEGREDOS_SESSAO.pop(chave, None)
    if _keychain_disponivel():
        try:
            subprocess.run(
                ["/usr/bin/security", "delete-generic-password", "-a", chave, "-s", KEYCHAIN_SERVICE],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except Exception:
            pass
    return {"ok": True}


def _sanitizar_config_sem_segredos(cfg: dict) -> dict:
    """Garante que nenhum campo sensível seja gravado no SQLite ou devolvido em HTTP."""
    proibidos = {"senha", "password", "token", "api_key", "secret", "pass", "smtp_password"}
    limpo = {}
    for k, v in (cfg or {}).items():
        if str(k).strip().lower() in proibidos:
            continue
        limpo[k] = v
    return limpo


def salvar_config_canal(
    canal: str,
    config: dict,
    habilitado: bool = True,
    segredo: str | None = None,
    usar_keychain: bool = True,
    db_path: str | None = None,
) -> dict:
    """Salva configuração não-sensível do canal no SQLite e segredo no Keychain/sessão."""
    ch = (canal or "").strip().lower()
    if ch not in ("smtp", "whatsapp_simulado", "app"):
        return {"ok": False, "erro": f"Canal não suportado: {ch}"}

    armazenamento = "nenhum"
    if segredo:
        res_seg = salvar_segredo_canal(ch, segredo, usar_keychain=usar_keychain)
        armazenamento = res_seg.get("armazenamento", "sessao")
    else:
        _, armazenamento = obter_segredo_canal(ch)

    cfg_limpo = _sanitizar_config_sem_segredos(config)
    now = agora_iso()
    modo_val = "REAL_SMTP" if ch == "smtp" else "SIMULADO"
    nome_ch = (config.get("nome") or ch.upper()).strip()
    with conectar(db_path) as conn:
        row_ex = conn.execute("SELECT id FROM alertas_canais_config WHERE canal = ? LIMIT 1", (ch,)).fetchone()
        if row_ex:
            conn.execute(
                """
                UPDATE alertas_canais_config SET
                    nome = ?, ativo = ?, config_publica_json = ?, modo_validacao = ?, atualizado_em = ?
                WHERE id = ?
                """,
                (nome_ch, 1 if habilitado else 0, json.dumps(cfg_limpo, ensure_ascii=False), modo_val, now, row_ex["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO alertas_canais_config (canal, nome, ativo, config_publica_json, modo_validacao, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ch, nome_ch, 1 if habilitado else 0, json.dumps(cfg_limpo, ensure_ascii=False), modo_val, now),
            )
    return {
        "ok": True,
        "canal": ch,
        "habilitado": bool(habilitado),
        "config": cfg_limpo,
        "tem_segredo": armazenamento != "nenhum",
        "armazenamento_segredo": armazenamento,
    }


def obter_config_canais(db_path: str | None = None) -> dict:
    """Retorna configuração pública dos canais sem jamais expor senhas ou tokens."""
    with conectar(db_path) as conn:
        rows = conn.execute("SELECT canal, ativo, config_publica_json, atualizado_em FROM alertas_canais_config").fetchall()
    canais = {}
    for r in rows:
        ch = r["canal"]
        cfg = _sanitizar_config_sem_segredos(json.loads(r["config_publica_json"] or "{}"))
        _, origem = obter_segredo_canal(ch)
        canais[ch] = {
            "canal": ch,
            "habilitado": bool(r["ativo"]),
            "config": cfg,
            "tem_segredo": origem != "nenhum",
            "armazenamento_segredo": origem,
            "atualizado_em": r["atualizado_em"],
        }
    return {"ok": True, "canais": canais}


def _criar_conexao_smtp(
    host: str,
    porta: int,
    seguranca: str = "starttls",
    timeout: int = 10,
    validar_certificado: bool = True,
) -> smtplib.SMTP:
    """Abre conexão SMTP com TLS/STARTTLS e validação de certificado por padrão."""
    seg = (seguranca or "starttls").strip().lower()
    if seg not in ("tls", "starttls", "nenhuma_teste_local"):
        raise ValueError(f"Modo de segurança SMTP inválido: {seg}")

    eh_local = host.strip().lower() in ("127.0.0.1", "localhost", "::1")
    if seg == "nenhuma_teste_local" and not eh_local:
        raise ValueError("Modo sem criptografia só é permitido para servidor de teste local (127.0.0.1/localhost).")

    ctx = ssl.create_default_context()
    if not validar_certificado and eh_local:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

    if seg == "tls":
        srv = smtplib.SMTP_SSL(host, int(porta), timeout=timeout, context=ctx)
        srv.ehlo()
        return srv

    srv = smtplib.SMTP(host, int(porta), timeout=timeout)
    srv.ehlo()
    if seg == "starttls":
        srv.starttls(context=ctx)
        srv.ehlo()
    return srv


def testar_conexao_smtp(
    config: dict,
    senha: str | None = None,
    timeout: int = 10,
) -> dict:
    """Testa conexão, TLS/STARTTLS e autenticação SMTP SEM enviar nenhum e-mail."""
    host = (config.get("host") or "").strip()
    porta = int(config.get("porta") or 587)
    usuario = (config.get("usuario") or "").strip()
    seguranca = (config.get("seguranca") or "starttls").strip().lower()
    validar_cert = bool(config.get("validar_certificado", True))
    if not host:
        return {"ok": False, "acao": "testar_conexao", "erro": "Informe o servidor SMTP (host)."}

    pwd = senha
    if not pwd and usuario:
        pwd, _ = obter_segredo_canal("smtp")

    try:
        with _criar_conexao_smtp(host, porta, seguranca=seguranca, timeout=timeout, validar_certificado=validar_cert) as srv:
            if usuario and pwd:
                srv.login(usuario, pwd)
            srv.noop()
        return {
            "ok": True,
            "acao": "testar_conexao",
            "mensagem": f"Conexão SMTP verificada com sucesso em {host}:{porta} ({seguranca.upper()}). Nenhum e-mail foi enviado.",
            "tls_ativo": seguranca in ("tls", "starttls"),
        }
    except smtplib.SMTPAuthenticationError:
        return {"ok": False, "acao": "testar_conexao", "erro": "Falha de autenticação SMTP (usuário ou senha de aplicativo inválidos)."}
    except ssl.SSLError as exc:
        return {"ok": False, "acao": "testar_conexao", "erro": f"Falha na validação TLS/certificado: {exc}"}
    except (socket.timeout, TimeoutError):
        return {"ok": False, "acao": "testar_conexao", "erro": f"Tempo esgotado ao conectar em {host}:{porta}."}
    except Exception as exc:
        return {"ok": False, "acao": "testar_conexao", "erro": f"Erro de conexão SMTP: {exc}"}


def enviar_email_smtp(
    config: dict,
    destinatarios: list[str] | str,
    assunto: str,
    corpo_texto: str,
    corpo_html: str | None = None,
    senha: str | None = None,
    timeout: int = 15,
) -> dict:
    """Envia e-mail via SMTP com BCC para privacidade em múltiplos destinatários."""
    host = (config.get("host") or "").strip()
    porta = int(config.get("porta") or 587)
    usuario = (config.get("usuario") or "").strip()
    remetente = (config.get("remetente") or usuario or "alertas@carteirada.local").strip()
    seguranca = (config.get("seguranca") or "starttls").strip().lower()
    validar_cert = bool(config.get("validar_certificado", True))

    if isinstance(destinatarios, str):
        lista_dest = [d.strip() for d in re.split(r"[,;\s]+", destinatarios) if d.strip()]
    else:
        lista_dest = [str(d).strip() for d in (destinatarios or []) if str(d).strip()]

    if not host or not lista_dest:
        return {"ok": False, "status_envio": "falha", "erro": "Host SMTP e ao menos um destinatário são obrigatórios."}

    pwd = senha
    if not pwd and usuario:
        pwd, _ = obter_segredo_canal("smtp")

    msg = EmailMessage()
    msg["From"] = remetente
    msg["Subject"] = assunto
    if len(lista_dest) == 1:
        msg["To"] = lista_dest[0]
    else:
        # Privacidade: múltiplos destinatários vão em BCC (não expostos entre si)
        msg["To"] = remetente
        msg["Bcc"] = ", ".join(lista_dest)

    msg.set_content(corpo_texto)
    if corpo_html:
        msg.add_alternative(corpo_html, subtype="html")

    try:
        with _criar_conexao_smtp(host, porta, seguranca=seguranca, timeout=timeout, validar_certificado=validar_cert) as srv:
            if usuario and pwd:
                srv.login(usuario, pwd)
            recusados = srv.send_message(msg, from_addr=remetente, to_addrs=lista_dest)
        if recusados:
            return {
                "ok": False,
                "status_envio": "resultado_incerto",
                "erro": f"Servidor recusou {len(recusados)} destinatário(s).",
                "recusados": list(recusados.keys()),
            }
        return {
            "ok": True,
            "status_envio": "aceito_provedor",
            "destinatarios_qtd": len(lista_dest),
            "usou_bcc": len(lista_dest) > 1,
            "mensagem": f"Mensagem aceita pelo servidor SMTP ({host}:{porta}) para {len(lista_dest)} destinatário(s).",
        }
    except (socket.timeout, TimeoutError, smtplib.SMTPServerDisconnected):
        return {
            "ok": False,
            "status_envio": "resultado_incerto",
            "erro": "Tempo esgotado durante o envio; entrega incerta no servidor SMTP.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "status_envio": "falha",
            "erro": f"Falha no envio SMTP: {exc}",
        }


def enviar_email_teste(config: dict, destino: str, senha: str | None = None) -> dict:
    """Envia um e-mail de teste claramente rotulado (ação separada de testar conexão)."""
    agora_brt = datetime.now(BRT).strftime("%d/%m/%Y %H:%M:%S BRT")
    assunto = "[Carteirada] Teste de alerta por e-mail"
    texto = (
        f"Teste de envio configurado no Carteirada local.\n"
        f"Horário: {agora_brt}\n"
        f"Este e-mail confirma que seu servidor SMTP aceitou a mensagem de teste."
    )
    html = (
        f"<div style='font-family:sans-serif;background:#111;color:#f5f5f5;padding:18px;border-radius:10px'>"
        f"<h3 style='color:#f59e0b;margin:0 0 8px'>Carteirada — Teste de E-mail</h3>"
        f"<p>Seu servidor SMTP aceitou esta mensagem de teste em <strong>{agora_brt}</strong>.</p>"
        f"<p style='color:#9ca3af;font-size:12px'>Aviso: mensagem de teste sem recomendação de compra ou venda.</p>"
        f"</div>"
    )
    res = enviar_email_smtp(config, destino, assunto, texto, corpo_html=html, senha=senha)
    res["acao"] = "enviar_teste"
    return res


def sanitizar_mensagem_externa(payload: dict) -> dict:
    """Sanitizador rigoroso de privacidade para WhatsApp/compartilhamento externo (E5).

    Permite APENAS: ticker, regra, valores públicos, fonte e horário BRT.
    Remove/bloqueia: patrimônio, quantidades, posições, retorno pessoal, tokens, senhas, CPF, e-mails e links 127.0.0.1/localhost.
    """
    ticker = re.sub(r"[^A-Z0-9.\-]", "", str(payload.get("ticker") or "").upper())[:12] or "ATIVO"
    regra = str(payload.get("regra") or payload.get("titulo") or "Alerta de mercado").strip()
    valores_pub = str(payload.get("valores_publicos") or payload.get("mensagem") or "").strip()
    fonte = str(payload.get("fonte") or "Dados públicos de mercado").strip()
    horario_brt = str(payload.get("horario_brt") or datetime.now(BRT).strftime("%d/%m/%Y %H:%M BRT")).strip()

    itens_removidos: list[str] = []

    def _limpar(txt: str) -> str:
        t = txt
        for idx, pat in enumerate(_PADROES_PRIVADOS):
            if pat.search(t):
                itens_removidos.append(f"padrao_privado_{idx + 1}")
                t = pat.sub("[removido por privacidade]", t)
        return re.sub(r"\s{2,}", " ", t).strip()

    regra_limpa = _limpar(regra)
    valores_limpos = _limpar(valores_pub)
    fonte_limpa = _limpar(fonte)

    linhas = [
        f"[Carteirada] {ticker}",
        f"Regra: {regra_limpa}",
    ]
    if valores_limpos:
        linhas.append(f"Dados públicos: {valores_limpos}")
    linhas.append(f"Fonte: {fonte_limpa} | {horario_brt}")
    linhas.append("Aviso: alerta informativo de mercado, sem recomendação.")
    texto_final = "\n".join(linhas)

    return {
        "ok": True,
        "ticker": ticker,
        "mensagem": texto_final,
        "itens_removidos": sorted(set(itens_removidos)),
        "privacidade_ok": True,
        "wa_me_url": f"https://wa.me/?text={urllib.parse.quote(texto_final)}",
    }


def enfileirar_notificacao(
    canal: str,
    destino: str,
    assunto: str,
    corpo_texto: str,
    chave_dedup: str,
    disparo_id: int | None = None,
    corpo_html: str = "",
    db_path: str | None = None,
    conn=None,
) -> dict:
    """Enfileira notificação de forma persistente e idempotente (evita duplicatas em reinício)."""
    ch = (canal or "app").strip().lower()
    now = agora_iso()
    modo = "SIMULADO" if ch == "whatsapp_simulado" else "WHATSAPP" if ch == "whatsapp" else "SMTP"
    with (conectar(db_path) if conn is None else nullcontext(conn)) as conn:
        existente = conn.execute(
            "SELECT id, status FROM alertas_fila_envio WHERE evento_chave = ? AND canal = ? AND destino = ? LIMIT 1",
            (chave_dedup, ch, destino),
        ).fetchone()
        if existente:
            return {"ok": True, "duplicado": True, "id": existente["id"], "status": existente["status"]}
        cur = conn.execute(
            """
            INSERT INTO alertas_fila_envio (
                evento_chave, regra_id, canal, destino, assunto, corpo_texto, corpo_html,
                status, tentativas, motivo_falha, modo_envio, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pendente', 0, '', ?, ?, ?)
            """,
            (chave_dedup, disparo_id, ch, destino, assunto, corpo_texto, corpo_html, modo, now, now),
        )
        return {"ok": True, "duplicado": False, "id": cur.lastrowid, "status": "pendente"}


def simular_envio_whatsapp(
    payload: dict,
    destino: str = "Compartilhamento simulado",
    db_path: str | None = None,
) -> dict:
    """Executa transporte simulado local do WhatsApp com sanitizador rigoroso e registro na fila persistente."""
    san = sanitizar_mensagem_externa(payload)
    chave = payload.get("chave_dedup") or f"wpp_sim|{san['ticker']}|{agora_iso()}"
    enq = enfileirar_notificacao(
        canal="whatsapp_simulado",
        destino=destino or "Compartilhamento simulado",
        assunto=f"Alerta {san['ticker']}",
        corpo_texto=san["mensagem"],
        chave_dedup=chave,
        disparo_id=payload.get("disparo_id"),
        db_path=db_path,
    )
    if enq.get("id") and not enq.get("duplicado"):
        with conectar(db_path) as conn:
            conn.execute(
                "UPDATE alertas_fila_envio SET status = 'entregue', tentativas = 1, atualizado_em = ? WHERE id = ?",
                (agora_iso(), enq["id"]),
            )
    return {
        "ok": True,
        "modo": "simulado_local",
        "aviso": "Transporte simulado local — nenhum envio externo real ao WhatsApp foi feito. Use o texto sanitizado ou o link manual se quiser compartilhar.",
        "fila_id": enq.get("id"),
        "status": "entregue",
        "duplicado": bool(enq.get("duplicado")),
        **san,
    }


def processar_fila_notificacoes(
    max_itens: int = 20,
    expirar_apos_horas: int = 24,
    db_path: str | None = None,
) -> dict:
    """Processa notificações pendentes na fila SQLite com controle de tentativas e expiração."""
    now_dt = datetime.now(BRT)
    now_s = agora_iso()
    with conectar(db_path) as conn:
        conn.execute("""UPDATE alertas_fila_envio SET status='resultado_incerto',
                     motivo_falha='Envio interrompido. Confira a caixa antes de reenviar.'
                     WHERE status='enviando' AND atualizado_em < ?""",
                     ((now_dt-timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S"),))
        if not conn.execute("SELECT 1 FROM alertas_fila_envio WHERE status='pendente' LIMIT 1").fetchone():
            return {"ok":True,"processados":0,"aceitos":0,"falhas":0,"expirados":0}
    canais = obter_config_canais(db_path=db_path).get("canais") or {}
    cfg_smtp = (canais.get("smtp") or {}).get("config") or {}
    smtp_ativo = bool((canais.get("smtp") or {}).get("habilitado"))

    if cfg_smtp.get("usuario") and not (canais.get("smtp") or {}).get("tem_segredo"):
        smtp_ativo = False
    processados = 0
    aceitos = 0
    falhas = 0
    expirados = 0

    with conectar(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM alertas_fila_envio WHERE status = 'pendente' ORDER BY id ASC LIMIT ?",
            (max(1, int(max_itens)),),
        ).fetchall()

    for r in rows:
        item = dict(r)
        # Só um consumidor pode assumir o evento, inclusive diante de um clique manual.
        with conectar(db_path) as conn:
            claim = conn.execute("UPDATE alertas_fila_envio SET status='enviando', atualizado_em=? WHERE id=? AND status='pendente'", (agora_iso(),item["id"]))
            if not claim.rowcount:
                continue
        # Verifica expiração de evento antigo
        try:
            dt_cri = datetime.strptime(item["criado_em"][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=BRT)
            if (now_dt - dt_cri) > timedelta(hours=expirar_apos_horas):
                with conectar(db_path) as conn:
                    conn.execute(
                        "UPDATE alertas_fila_envio SET status = 'expirado', motivo_falha = 'Evento expirado antes do envio', atualizado_em = ? WHERE id = ?",
                        (now_s, item["id"]),
                    )
                expirados += 1
                continue
        except ValueError:
            pass

        ch = item["canal"]
        if ch == "whatsapp_simulado":
            with conectar(db_path) as conn:
                conn.execute(
                    "UPDATE alertas_fila_envio SET status = 'entregue', tentativas = tentativas + 1, atualizado_em = ? WHERE id = ?",
                    (now_s, item["id"]),
                )
            aceitos += 1
            processados += 1
            continue

        if ch == "whatsapp":
            # WhatsApp de verdade: vai para a conversa que o usuário escolheu, pela ponte local
            try:
                import whatsapp
                res = whatsapp.enviar(item["corpo_texto"])
            except Exception as e:
                res = {"ok": False, "erro": f"Não consegui falar com a ponte do WhatsApp ({e})."}
            erro = "" if res.get("ok") else (res.get("erro") or "WhatsApp desconectado")
            if erro and ("desligado" in erro or "não está conectado" in erro or "não respondeu" in erro):
                # WhatsApp fora do ar: o aviso espera na fila e sai quando reconectar (ou vence em 24 h)
                with conectar(db_path) as conn:
                    conn.execute("UPDATE alertas_fila_envio SET status = 'pendente', motivo_falha = ?, atualizado_em = ? WHERE id = ?",
                                 ("Esperando o WhatsApp reconectar", now_s, item["id"]))
                continue
            with conectar(db_path) as conn:
                conn.execute(
                    "UPDATE alertas_fila_envio SET status = ?, tentativas = tentativas + 1, motivo_falha = ?, atualizado_em = ? WHERE id = ?",
                    ("entregue" if res.get("ok") else "falha", erro, now_s, item["id"]),
                )
            aceitos += 1 if res.get("ok") else 0
            falhas += 0 if res.get("ok") else 1
            processados += 1
            continue

        if ch in ("smtp", "email"):
            if not smtp_ativo or not cfg_smtp.get("host"):
                with conectar(db_path) as conn:
                    conn.execute(
                        "UPDATE alertas_fila_envio SET status = 'falha', tentativas = tentativas + 1, motivo_falha = 'Confira servidor SMTP e senha de aplicativo na aba Alertas', atualizado_em = ? WHERE id = ?",
                        (now_s, item["id"]),
                    )
                falhas += 1
                processados += 1
                continue
            try:
                res = enviar_email_smtp(cfg_smtp, item["destino"], item["assunto"], item["corpo_texto"],
                                        corpo_html=item.get("corpo_html") or None)
            except Exception:
                res = {"status_envio":"resultado_incerto","erro":"Não foi possível confirmar o envio."}
            st = res.get("status_envio") or ("aceito_provedor" if res.get("ok") else "falha")
            with conectar(db_path) as conn:
                conn.execute(
                    "UPDATE alertas_fila_envio SET status = ?, tentativas = tentativas + 1, motivo_falha = ?, atualizado_em = ? WHERE id = ?",
                    (st, res.get("erro") or "", now_s, item["id"]),
                )
            if st in ("aceito_provedor", "entregue"):
                aceitos += 1
            else:
                falhas += 1
            processados += 1

    return {
        "ok": True,
        "processados": processados,
        "aceitos": aceitos,
        "falhas": falhas,
        "expirados": expirados,
    }


def listar_fila_notificacoes(limite: int = 50, db_path: str | None = None) -> list[dict]:
    with conectar(db_path) as conn:
        rows = conn.execute(
            "SELECT id, regra_id AS disparo_id, canal, destino, assunto, corpo_texto, status, tentativas, motivo_falha AS ultimo_erro, modo_envio, criado_em, atualizado_em FROM alertas_fila_envio ORDER BY id DESC LIMIT ?",
            (max(1, min(200, int(limite or 50))),),
        ).fetchall()
    return [dict(r) for r in rows]
