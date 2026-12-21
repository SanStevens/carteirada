// Selo no ícone: a variação do dia da carteira, lida do widget do Carteirada neste computador (127.0.0.1:8766).
const WIDGET = "http://127.0.0.1:8766";
const COR = { alta: "#13995a", queda: "#d6402f", neutro: "#6b7280" };

async function atualizar() {
  try {
    const t = await (await fetch(WIDGET + "/api/titulo", { cache: "no-store" })).json();
    const pct = (t.texto || "").replace(/[▲▼■\s%]/g, "");   // "▲ 0,56%" → "0,56"
    let selo = "";
    if (pct && pct !== "—") {
      const n = parseFloat(pct.replace(",", "."));
      // o selo cabe 4 caracteres: +0,6 / -1,2 / +12
      selo = (t.direcao === "queda" ? "-" : "+") + (Math.abs(n) >= 10 ? Math.round(Math.abs(n)) : Math.abs(n).toFixed(1).replace(".", ","));
    }
    await chrome.action.setBadgeText({ text: t.fase === "ligado" || selo ? selo : "" });
    await chrome.action.setBadgeBackgroundColor({ color: t.ao_vivo ? COR[t.direcao] || COR.neutro : COR.neutro });
    if (chrome.action.setBadgeTextColor) await chrome.action.setBadgeTextColor({ color: "#ffffff" });
    await chrome.action.setTitle({ title: t.fase === "ligado" ? `Carteirada · hoje ${t.texto}` : `Carteirada desligado${selo ? " · último " + t.texto : ""}` });
  } catch (_) {
    await chrome.action.setBadgeText({ text: "" });
    await chrome.action.setTitle({ title: "Carteirada: o widget não está rodando neste computador" });
  }
}

chrome.runtime.onInstalled.addListener(() => { chrome.alarms.create("tique", { periodInMinutes: 0.5 }); atualizar(); });
chrome.runtime.onStartup.addListener(() => { chrome.alarms.create("tique", { periodInMinutes: 0.5 }); atualizar(); });
chrome.alarms.onAlarm.addListener((a) => { if (a.name === "tique") atualizar(); });

// o selo dos sites de ações pede por aqui: a página não fala com o computador, só a extensão
chrome.runtime.onMessage.addListener((msg, _de, responder) => {
  if (msg && msg.tipo === "posicao" && /^[A-Z0-9]{4,12}$/.test(msg.ticker || "")) {
    fetch(`${WIDGET}/api/posicao/${msg.ticker}`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null)).then(responder).catch(() => responder(null));
    return true;
  }
  if (msg && msg.tipo === "abrir" && /^[A-Z0-9]{4,12}$/.test(msg.ticker || "")) {
    fetch(`${WIDGET}/api/abrir`, { method: "POST", headers: { "X-Carteirada": "widget", "Content-Type": "application/json" },
      body: JSON.stringify({ aba: "ativo", ticker: msg.ticker }) }).then(() => responder(true)).catch(() => responder(false));
    return true;
  }
});
