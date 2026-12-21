// Selo do Carteirada nas páginas de ações (Investidor10, Status Invest, Google Finance):
// a sua posição no papel da página, lida do Carteirada do seu computador. A página não vê nada: o selo fica
// numa sombra fechada (shadow DOM) e quem fala com o computador é a extensão.
(() => {
  if (window.__seloCarteirada) return;
  window.__seloCarteirada = true;

  // o papel sai do endereço da página (o conteúdo muda de site para site; o endereço quase nunca)
  function tickerDaPagina() {
    for (const parte of location.pathname.split("/")) {
      const t = decodeURIComponent(parte).split(":")[0].toUpperCase();
      if (/^[A-Z]{4}\d{1,2}$/.test(t)) return t;
    }
    return null;
  }

  const nf = (v, c = 2) => Number(v || 0).toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c });
  const brl = (v) => "R$ " + nf(v);
  const pct = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v)) + "%";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const TIPO = { dividendo: "Dividendo", jcp: "JCP", rendimento: "Rendimento", amortizacao: "Amortização" };
  const dm = (iso) => (iso ? iso.slice(8, 10) + "/" + iso.slice(5, 7) : "");
  const MARCA = `<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M2 5L11 10L16 6L21 10L30 5L26 21L16 30L6 21ZM7 11L9 19L14 23L12 15ZM25 11L20 15L18 23L23 19Z" fill="currentColor" fill-rule="evenodd"/></svg>`;

  // fontes do Carteirada: @font-face não vale dentro da sombra, entra no documento com nome próprio
  function fontes() {
    if (document.getElementById("carteirada-fontes")) return;
    const u = (f) => chrome.runtime.getURL("fontes/" + f);
    const st = document.createElement("style");
    st.id = "carteirada-fontes";
    st.textContent = `@font-face{font-family:"Carteirada Display";font-weight:700;src:url(${u("PassionOne-700-latin.woff2")}) format("woff2")}
      @font-face{font-family:"Carteirada Texto";font-weight:400;src:url(${u("SourceSans3-400-latin.woff2")}) format("woff2")}
      @font-face{font-family:"Carteirada Texto";font-weight:600;src:url(${u("SourceSans3-600-latin.woff2")}) format("woff2")}
      @font-face{font-family:"Carteirada Texto";font-weight:700;src:url(${u("SourceSans3-700-latin.woff2")}) format("woff2")}`;
    document.head.appendChild(st);
  }

  const CSS = `
    :host { all: initial; position: fixed; right: 20px; bottom: 20px; z-index: 2147483646; }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    .selo { width: 296px; padding: 7px; border-radius: 24px; font: 400 13px/1.3 "Carteirada Texto", -apple-system, "Segoe UI", sans-serif; color: #17212b;
      background: rgba(238, 240, 243, .86); box-shadow: inset 0 0 0 1.5px rgba(255,255,255,.95), 0 24px 48px -16px rgba(20, 40, 60, .45);
      backdrop-filter: blur(20px) saturate(1.4); -webkit-backdrop-filter: blur(20px) saturate(1.4);
      animation: entra 320ms cubic-bezier(0.23, 1, 0.32, 1) both; transform-origin: bottom right; -webkit-font-smoothing: antialiased; }
    @keyframes entra { from { opacity: 0; transform: translateY(12px) scale(.97); } }
    .heroi { position: relative; overflow: hidden; border-radius: 18px; padding: 12px 14px 14px; color: #fff; cursor: pointer;
      background: radial-gradient(90% 80% at 28% 0%, #9fd0ff 0%, rgba(159,208,255,0) 62%), linear-gradient(165deg, #5ea2f7 0%, #4a86ee 55%, #3f73e0 100%);
      box-shadow: inset 0 1px 0 rgba(255,255,255,.35); }
    .topo { display: flex; align-items: center; justify-content: space-between; font: 600 12.5px "Carteirada Texto", sans-serif; }
    .marca { display: inline-flex; align-items: center; gap: 6px; }
    .marca i { width: 20px; height: 20px; border-radius: 50%; background: #fff; color: #3f73e0; display: grid; place-items: center; }
    .marca svg { width: 12px; height: 12px; }
    button { all: unset; cursor: pointer; }
    .fechar { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; background: rgba(255,255,255,.16); box-shadow: inset 0 0 0 1px rgba(255,255,255,.5); font-size: 13px; line-height: 1; }
    .valor { margin-top: 10px; font: 700 30px/1 "Carteirada Display", "Arial Black", sans-serif; letter-spacing: .2px; }
    .valor .moeda { font-size: .55em; opacity: .75; margin-right: 3px; }
    .sub { margin-top: 4px; font-size: 12.5px; opacity: .9; }
    .esc { display: none; } .oculto .esc { display: inline; } .oculto .real { display: none; }
    .oculto .heroi:hover .esc, .oculto .grade:hover .esc, .oculto .prox:hover .esc, .oculto .conta:hover .esc { display: none; }
    .oculto .heroi:hover .real, .oculto .grade:hover .real, .oculto .prox:hover .real, .oculto .conta:hover .real { display: inline; }
    .grade { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 7px; }
    .grade div { padding: 8px 10px; border-radius: 14px; background: rgba(255,255,255,.6); box-shadow: inset 0 0 0 1px rgba(255,255,255,.95); }
    .grade small, .prox small { display: block; font-size: 11px; color: #55636f; }
    .grade b { font: 700 14px "Carteirada Texto", sans-serif; }
    .alta { color: #13995a; } .queda { color: #d6402f; }
    .prox { display: flex; align-items: center; justify-content: space-between; margin-top: 7px; padding: 8px 10px; border-radius: 14px; background: rgba(255,255,255,.6); box-shadow: inset 0 0 0 1px rgba(255,255,255,.95); }
    .prox b { font: 700 13px "Carteirada Texto", sans-serif; }
    .abrir { display: flex; width: 100%; align-items: center; justify-content: center; gap: 6px; margin-top: 7px; height: 38px; border-radius: 99px; color: #fff; font: 600 13.5px "Carteirada Texto", sans-serif;
      background: linear-gradient(180deg, #2b2b2e, #0d0d0f); box-shadow: 0 8px 16px -8px rgba(0,0,0,.6), inset 0 1px 0 rgba(255,255,255,.18); transition: transform 120ms cubic-bezier(0.23, 1, 0.32, 1); }
    .abrir:active, .pilula:active { transform: scale(.97); }
    .pilula { display: inline-flex; align-items: center; gap: 7px; padding: 8px 13px 8px 8px; border-radius: 99px; color: #fff; font: 700 13px "Carteirada Texto", sans-serif;
      background: linear-gradient(165deg, #5ea2f7, #3f73e0); box-shadow: 0 12px 24px -10px rgba(40, 90, 200, .7), inset 0 1px 0 rgba(255,255,255,.35);
      animation: entra 280ms cubic-bezier(0.23, 1, 0.32, 1) both; transition: transform 120ms cubic-bezier(0.23, 1, 0.32, 1); }
    .pilula i { width: 22px; height: 22px; border-radius: 50%; background: #fff; color: #3f73e0; display: grid; place-items: center; }
    .pilula svg { width: 13px; height: 13px; }
    .simular { display: flex; align-items: center; justify-content: center; gap: 6px; width: 100%; margin-top: 7px; height: 34px; border-radius: 99px; font: 600 12.5px "Carteirada Texto", sans-serif; color: #17212b;
      background: rgba(255,255,255,.6); box-shadow: inset 0 0 0 1px rgba(255,255,255,.95); }
    .conta { margin-top: 7px; padding: 10px; border-radius: 14px; background: rgba(255,255,255,.6); box-shadow: inset 0 0 0 1px rgba(255,255,255,.95); animation: abre 240ms cubic-bezier(0.23, 1, 0.32, 1) both; }
    @keyframes abre { from { opacity: 0; transform: translateY(-4px); } }
    .conta-topo { display: flex; align-items: center; gap: 6px; font-size: 12.5px; color: #55636f; flex-wrap: wrap; }
    .conta input { all: unset; box-sizing: border-box; width: 64px; height: 28px; padding: 0 8px; border-radius: 9px; background: #fff; box-shadow: inset 0 0 0 1px #d5dbe1; font: 700 13px "Carteirada Texto", sans-serif; color: #17212b; text-align: center; }
    .conta input:focus { box-shadow: inset 0 0 0 1.5px #4a86ee; }
    .conta input::-webkit-inner-spin-button, .conta input::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
    .selo { max-height: calc(100vh - 40px); overflow-y: auto; scrollbar-width: none; }
    .atalhos { display: flex; gap: 4px; margin-top: 8px; }
    .atalhos button { flex: 1; height: 24px; border-radius: 99px; text-align: center; font: 600 11.5px "Carteirada Texto", sans-serif; color: #3f73e0; background: rgba(74,134,238,.1); }
    .atalhos button[aria-pressed="true"] { color: #fff; background: #4a86ee; }
    .conta-linhas { display: grid; gap: 6px; margin-top: 9px; }
    .conta-linhas div { display: flex; justify-content: space-between; align-items: baseline; font-size: 12.5px; color: #55636f; }
    .conta-linhas b { font: 700 13px "Carteirada Texto", sans-serif; color: #17212b; }
    .conta-linhas .seta { color: #8a96a2; margin: 0 4px; font-weight: 400; }
    .conta-pe { margin-top: 8px; font-size: 11px; color: #7b8792; }
    @media (prefers-reduced-motion: reduce) { .selo, .pilula { animation: aparece 200ms ease both; } @keyframes aparece { from { opacity: 0; } } }
  `;

  let host = null, raiz = null, dados = null, aberto = true, simulando = false, qtd = 100;
  function montar() {
    if (host) return;
    fontes();
    host = document.createElement("carteirada-selo");
    raiz = host.attachShadow({ mode: "closed" });
    document.documentElement.appendChild(host);
  }
  function grana(v, txt) { return `<span class="real">${txt ?? brl(v)}</span><span class="esc">R$ ••••</span>`; }

  function pintar() {
    const p = dados.posicao, oculto = dados.valores !== "visiveis";
    if (!aberto) {
      raiz.innerHTML = `<style>${CSS}</style><button class="pilula" title="Sua posição em ${esc(p.ticker)}"><i>${MARCA}</i>${esc(p.ticker)} <span class="${p.lucro_pct >= 0 ? "" : ""}">${pct(p.lucro_pct)}</span></button>`;
      raiz.querySelector(".pilula").onclick = () => { aberto = true; pintar(); };
      return;
    }
    const q = Number(p.quantidade || 0);
    const pr = p.proximo;
    raiz.innerHTML = `<style>${CSS}</style><div class="selo ${oculto ? "oculto" : ""}">
      <div class="heroi" title="Abrir ${esc(p.ticker)} no Carteirada">
        <div class="topo"><span class="marca"><i>${MARCA}</i>Na sua carteira</span><button class="fechar" title="Recolher">✕</button></div>
        <div class="valor"><span class="real"><span class="moeda">R$</span>${nf(p.valor_atual)}</span><span class="esc"><span class="moeda">R$</span>•••••</span></div>
        <div class="sub">${nf(q, q % 1 ? 2 : 0)} ${q === 1 ? "cota" : "cotas"} · preço médio ${grana(p.preco_medio)}</div>
      </div>
      <div class="grade">
        <div><small>Lucro</small><b class="${p.lucro_pct >= 0 ? "alta" : "queda"}">${pct(p.lucro_pct)}</b></div>
        <div><small>Rende ao ano</small><b>${p.yoc != null ? nf(p.yoc) + "%" : "—"}</b></div>
        <div><small>Da carteira</small><b>${p.peso_pct != null ? nf(p.peso_pct, 1) + "%" : "—"}</b></div>
      </div>
      ${pr ? `<div class="prox"><span><small>Próximo provento</small><b>${TIPO[pr.tipo] || "Provento"} · ${dm(pr.pagamento)}${pr.estimado ? " · estimado" : ""}</b></span><b>${grana(pr.valor)}</b></div>` : ""}
      ${contaHtml(p)}
      <button class="abrir">Abrir no Carteirada <span aria-hidden="true">↗</span></button>
    </div>`;
    raiz.querySelector(".fechar").onclick = (e) => { e.stopPropagation(); aberto = false; pintar(); };
    const abrir = () => chrome.runtime.sendMessage({ tipo: "abrir", ticker: p.ticker });
    raiz.querySelector(".abrir").onclick = abrir;
    raiz.querySelector(".heroi").onclick = abrir;
    const sim = raiz.querySelector(".simular");
    if (sim) sim.onclick = () => { simulando = !simulando; pintar(); if (simulando) raiz.querySelector(".conta input")?.select(); };
    const campo = raiz.querySelector(".conta input");
    if (campo) {
      campo.oninput = () => { qtd = Math.max(0, Math.min(1e7, Math.round(Number(campo.value) || 0))); atualizarConta(p); };
      // as teclas ficam no selo: atalhos de teclado do site não disparam enquanto a pessoa digita
      ["keydown", "keyup", "keypress"].forEach((t) => campo.addEventListener(t, (e) => e.stopPropagation()));
    }
    raiz.querySelectorAll(".atalhos button").forEach((b) => b.onclick = () => { qtd = Number(b.dataset.q); campo.value = qtd; atualizarConta(p); });
  }

  // "e se eu comprar mais aqui?": o preço médio novo e quanto a renda sobe, com a cotação de agora.
  // A renda por cota vem dos últimos 12 meses do papel: é o passado, não promessa do que vai pagar.
  function contaHtml(p) {
    const pode = Number(p.preco) > 0 && Number(p.quantidade) > 0;
    if (!pode) return "";
    if (!simulando) return `<button class="simular">E se eu comprar mais aqui?</button>`;
    return `<div class="conta">
      <div class="conta-topo">Comprar <input type="number" min="0" step="1" value="${qtd}" aria-label="Quantas cotas"> a ${brl(p.preco)} (agora)</div>
      <div class="atalhos">${[10, 50, 100, 500].map((q) => `<button data-q="${q}" aria-pressed="${q === qtd}">${q}</button>`).join("")}</div>
      <div class="conta-linhas" id="linhas">${linhasConta(p)}</div>
      <div class="conta-pe">Renda pelo que ${esc(p.ticker)} pagou nos últimos 12 meses. Não é recomendação.</div>
    </div>`;
  }
  function linhasConta(p) {
    const q0 = Number(p.quantidade), pm0 = Number(p.preco_medio), px = Number(p.preco);
    const pm1 = (q0 * pm0 + qtd * px) / (q0 + qtd);
    const porCota = Number(p.renda_mensal ?? (p.renda_12m || 0) / 12) / q0;
    const custo = qtd * px;
    return `<div><span>Custa</span><b>${brl(custo)}</b></div>
      <div><span>Preço médio</span><b>${grana(pm0)}<span class="seta">→</span>${grana(pm1)}</b></div>
      <div><span>Renda por mês</span><b>${porCota > 0 ? `+${brl(qtd * porCota)}` : "—"}</b></div>`;
  }
  function atualizarConta(p) {
    const l = raiz.querySelector("#linhas");
    if (l) l.innerHTML = linhasConta(p);
    raiz.querySelectorAll(".atalhos button").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.q) === qtd)));
  }

  function tirar() { if (host) { host.remove(); host = null; raiz = null; } }

  let atual = null;
  function conferir() {
    const t = tickerDaPagina();
    if (t === atual) return;
    atual = t;
    if (!t) return tirar();
    chrome.runtime.sendMessage({ tipo: "posicao", ticker: t }, (r) => {
      if (chrome.runtime.lastError || !r || !r.ok || !r.tem || !r.ligado || atual !== t) return tirar();
      dados = r;
      montar();
      pintar();
    });
  }
  conferir();
  // sites que trocam de página sem recarregar (o Google Finance): confere o endereço de tempos em tempos
  setInterval(conferir, 1500);
})();
