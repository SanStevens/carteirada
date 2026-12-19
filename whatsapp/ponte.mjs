// Ponte local do WhatsApp para o Carteirada.
// Conecta o WhatsApp do próprio usuário como "aparelho conectado" (biblioteca Baileys) e conversa com o app só por
// 127.0.0.1, com um segredo que o app gera a cada vez que liga a ponte. Nada sai do computador além do que vai para o WhatsApp.
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import makeWASocket, { DisconnectReason, useMultiFileAuthState, fetchLatestBaileysVersion } from "baileys";
import QRCode from "qrcode";

const PORTA = Number(process.env.CARTEIRADA_WPP_PORTA || 9765);
const SEGREDO = process.env.CARTEIRADA_WPP_TOKEN || "";
const SESSAO = process.env.CARTEIRADA_WPP_SESSAO || path.resolve("sessao");
const APP = process.env.CARTEIRADA_WPP_APP || "http://127.0.0.1:8765";
const MARCA = "*Carteirada*";            // toda mensagem do robô começa assim; mensagem com essa marca nunca vira comando
if (!SEGREDO) { console.error("sem segredo"); process.exit(2); }
fs.mkdirSync(SESSAO, { recursive: true });

let logger;
try { logger = (await import("pino")).default({ level: "silent" }); }
catch { const nada = () => {}; logger = { level: "silent", child() { return this; }, trace: nada, debug: nada, info: nada, warn: nada, error: nada, fatal: nada }; }

const E = { estado: "ligando", qr: null, qrImagem: null, codigo: null, eu: null, motivo: "" };
let sock = null, parar = false, tentativas = 0;
const enviadas = new Set();               // ids das mensagens que a ponte mandou, para não responder a si mesma
const ARQ_CONVERSAS = path.join(SESSAO, "conversas.json");
let conversas = {};
try { conversas = JSON.parse(fs.readFileSync(ARQ_CONVERSAS, "utf8")); } catch {}
let salvarEm = null;
const guardarConversas = () => { clearTimeout(salvarEm); salvarEm = setTimeout(() => fs.writeFile(ARQ_CONVERSAS, JSON.stringify(conversas), () => {}), 1500); };
const anotar = (id, nome, quando) => {
  if (!id || id.endsWith("@broadcast") || id.endsWith("@newsletter") || id === "status@broadcast") return;
  const c = conversas[id] || (conversas[id] = { id, nome: "", quando: 0 });
  if (nome) c.nome = nome;
  if (quando && Number(quando) > c.quando) c.quando = Number(quando);
  guardarConversas();
};
const soNumero = (jid) => String(jid || "").split("@")[0].split(":")[0];

async function ligar() {
  const { state, saveCreds } = await useMultiFileAuthState(path.join(SESSAO, "credenciais"));
  let version;
  try { ({ version } = await fetchLatestBaileysVersion()); } catch {}
  sock = makeWASocket({ auth: state, logger, ...(version ? { version } : {}), syncFullHistory: false, markOnlineOnConnect: false });
  sock.ev.on("creds.update", saveCreds);

  sock.ev.on("connection.update", async (u) => {
    if (u.qr) {
      E.estado = "aguardando_leitura"; E.qr = u.qr;
      try { E.qrImagem = await QRCode.toDataURL(u.qr, { margin: 2, width: 320 }); } catch { E.qrImagem = null; }
    }
    if (u.connection === "open") {
      tentativas = 0;
      Object.assign(E, { estado: "conectado", qr: null, qrImagem: null, codigo: null, motivo: "" });
      E.eu = { id: sock.user?.id || "", lid: sock.user?.lid || "", numero: soNumero(sock.user?.id), nome: sock.user?.name || sock.user?.notify || "" };
      try { for (const g of Object.values(await sock.groupFetchAllParticipating())) anotar(g.id, g.subject, g.creation || 0); } catch {}
    }
    if (u.connection === "close") {
      const codigo = u.lastDisconnect?.error?.output?.statusCode;
      if (codigo === DisconnectReason.loggedOut) {       // o aparelho foi removido no celular: apaga a sessão e espera novo pareamento
        fs.rmSync(path.join(SESSAO, "credenciais"), { recursive: true, force: true });
        Object.assign(E, { estado: "desconectado", eu: null, motivo: "Este computador foi removido dos aparelhos conectados." });
        if (!parar) setTimeout(ligar, 1500);
        return;
      }
      if (codigo === DisconnectReason.connectionReplaced) { Object.assign(E, { estado: "desconectado", motivo: "O WhatsApp foi aberto em outro lugar com a mesma sessão." }); return; }
      if (parar) return;
      E.estado = "reconectando";
      tentativas += 1;
      setTimeout(ligar, codigo === DisconnectReason.restartRequired ? 300 : Math.min(30000, 1500 * tentativas));
    }
  });

  sock.ev.on("messaging-history.set", ({ chats = [], contacts = [] }) => {
    for (const c of contacts) if (c.id) anotar(c.id, c.name || c.notify || "", 0);
    for (const c of chats) anotar(c.id, c.name || "", c.conversationTimestamp || 0);
  });
  sock.ev.on("chats.upsert", (lista) => { for (const c of lista) anotar(c.id, c.name || "", c.conversationTimestamp || 0); });
  sock.ev.on("contacts.upsert", (lista) => { for (const c of lista) if (conversas[c.id] || c.name) anotar(c.id, c.name || c.notify || "", 0); });
  sock.ev.on("groups.update", (lista) => { for (const g of lista) if (g.id && g.subject) anotar(g.id, g.subject, 0); });

  sock.ev.on("messages.upsert", async ({ messages, type }) => {
    if (type !== "notify") return;
    for (const m of messages) {
      const chave = m.key || {};
      const texto = m.message?.conversation ?? m.message?.extendedTextMessage?.text ?? "";
      anotar(chave.remoteJid, chave.remoteJid?.endsWith("@g.us") ? "" : (chave.fromMe ? "" : m.pushName || ""), m.messageTimestamp || Date.now() / 1000);
      const audio = !!m.message?.audioMessage;
      if ((!texto && !audio) || enviadas.has(chave.id) || texto.startsWith(MARCA)) continue;
      try {
        const r = await fetch(APP + "/api/whatsapp/recebida", {
          method: "POST", headers: { "Content-Type": "application/json", "X-Carteirada-Ponte": SEGREDO },
          body: JSON.stringify({ conversa: chave.remoteJid, conversa_alt: chave.remoteJidAlt || "", de_mim: !!chave.fromMe,
            autor: chave.participant || "", nome: m.pushName || "", texto, audio, id: chave.id }),
        });
        const d = await r.json();
        if (d && d.responder) await enviar(chave.remoteJid, d.responder);
      } catch {}
    }
  });
}

async function enviar(jid, texto) {
  if (E.estado !== "conectado") throw new Error("O WhatsApp não está conectado.");
  const corpo = texto.startsWith(MARCA) ? texto : MARCA + "\n" + texto;
  const r = await sock.sendMessage(jid, { text: corpo });
  if (r?.key?.id) { enviadas.add(r.key.id); if (enviadas.size > 500) enviadas.delete(enviadas.values().next().value); }
  return r?.key?.id || "";
}

const lerCorpo = (req) => new Promise((ok) => { let b = ""; req.on("data", (c) => { b += c; if (b.length > 1e5) req.destroy(); }); req.on("end", () => { try { ok(JSON.parse(b || "{}")); } catch { ok({}); } }); });

http.createServer(async (req, res) => {
  const responder = (obj, codigo = 200) => { res.writeHead(codigo, { "Content-Type": "application/json; charset=utf-8" }); res.end(JSON.stringify(obj)); };
  if (req.headers["x-carteirada-ponte"] !== SEGREDO) return responder({ ok: false, erro: "não autorizado" }, 403);
  const rota = (req.url || "").split("?")[0];
  try {
    if (rota === "/estado") return responder({ ok: true, estado: E.estado, qr_imagem: E.qrImagem, codigo: E.codigo, eu: E.eu, motivo: E.motivo });
    if (rota === "/conversas") {
      const lista = Object.values(conversas).filter((c) => c.nome || c.id.endsWith("@g.us"))
        .map((c) => ({ id: c.id, nome: c.nome || soNumero(c.id), grupo: c.id.endsWith("@g.us"), quando: c.quando }))
        .sort((a, b) => b.quando - a.quando || a.nome.localeCompare(b.nome)).slice(0, 400);
      return responder({ ok: true, eu: E.eu, conversas: lista });
    }
    const corpo = req.method === "POST" ? await lerCorpo(req) : {};
    if (rota === "/parear") {
      const numero = String(corpo.numero || "").replace(/\D/g, "");
      if (numero.length < 10) return responder({ ok: false, erro: "Informe o número com DDI e DDD, só dígitos. Ex.: 5511999998888" });
      if (sock?.authState?.creds?.registered) return responder({ ok: false, erro: "Este WhatsApp já está conectado." });
      E.codigo = await sock.requestPairingCode(numero);
      return responder({ ok: true, codigo: E.codigo });
    }
    if (rota === "/enviar") return responder({ ok: true, id: await enviar(String(corpo.conversa || ""), String(corpo.texto || "")) });
    if (rota === "/grupo") {
      const g = await sock.groupCreate(String(corpo.nome || "Carteirada").slice(0, 60), []);
      const id = g.id || g.gid;
      anotar(id, g.subject || corpo.nome, Date.now() / 1000);
      return responder({ ok: true, id, nome: g.subject || corpo.nome });
    }
    if (rota === "/sair") {
      parar = true;
      try { await sock.logout(); } catch {}
      fs.rmSync(path.join(SESSAO, "credenciais"), { recursive: true, force: true });
      fs.rmSync(ARQ_CONVERSAS, { force: true });
      responder({ ok: true });
      return setTimeout(() => process.exit(0), 300);
    }
    return responder({ ok: false, erro: "rota desconhecida" }, 404);
  } catch (e) {
    return responder({ ok: false, erro: String(e?.message || e) });
  }
}).listen(PORTA, "127.0.0.1", () => { ligar().catch((e) => { E.estado = "erro"; E.motivo = String(e?.message || e); }); });

process.on("SIGTERM", () => { parar = true; process.exit(0); });
setInterval(() => { if (process.ppid === 1) process.exit(0); }, 5000);   // o app que ligou a ponte fechou: a ponte não fica solta
process.on("SIGINT", () => { parar = true; process.exit(0); });
