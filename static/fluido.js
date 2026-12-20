/* Tema: cores vêm das variáveis do CSS; gráficos em canvas leem por aqui e redesenham ao trocar. */
window.corTema = function (nome, padrao) {
  try { return getComputedStyle(document.documentElement).getPropertyValue(nome).trim() || padrao; } catch (e) { return padrao; }
};
/* Troca de tema: a tela nova abre num círculo a partir do botão. Enquanto troca, nenhuma transição de cor roda,
   para os botões não piscarem cada um no seu tempo. */
window.alternarTema = function (origem) {
  const raiz = document.documentElement;
  const novo = raiz.dataset.tema === "claro" ? "escuro" : "claro";
  const aplicar = () => {
    raiz.dataset.tema = novo;
    try { localStorage.setItem("carteirada_tema", novo); } catch (e) {}
    window.dispatchEvent(new CustomEvent("carteirada:tema", { detail: novo }));
  };
  const fim = () => raiz.classList.remove("trocando-tema");
  raiz.classList.add("trocando-tema");
  const calmo = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!document.startViewTransition || calmo) { aplicar(); requestAnimationFrame(() => requestAnimationFrame(fim)); return; }
  const b = (origem || document.getElementById("btn-tema"))?.getBoundingClientRect();
  const x = b ? b.left + b.width / 2 : innerWidth - 40, y = b ? b.top + b.height / 2 : 40;
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  const vt = document.startViewTransition(aplicar);
  vt.ready.then(() => raiz.animate({ clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
    { duration: 620, easing: "cubic-bezier(.45,0,.15,1)", pseudoElement: "::view-transition-new(root)" })).catch(() => {});
  vt.finished.finally(fim);
};
document.addEventListener("click", function (ev) { const b = ev.target.closest && ev.target.closest("#btn-tema"); if (b) window.alternarTema(b); });

/* Menu vivo: uma gota âmbar marca a área aberta. Ao trocar de área ela estica, escorre e assenta no novo lugar
   (a gota e o rastro passam por um filtro que funde as duas formas, como líquido). O ícone da vez se redesenha,
   os ícones crescem perto do cursor e um contorno acompanha o mouse. */
(function () {
  const rail = document.querySelector(".rail");
  if (!rail) return;
  const gota = rail.querySelector(".gota"), rastro = rail.querySelector(".gota-rastro"), fant = rail.querySelector(".rail-fantasma");
  if (!gota || !rastro || !fant) return;
  const calmo = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const largo = () => innerWidth >= 768;
  const itens = () => [...rail.querySelectorAll(".nav-item, .rail-util")];
  itens().forEach((el, i) => el.style.setProperty("--i", i));
  rail.querySelectorAll(".nav-item svg *").forEach((f) => f.setAttribute("pathLength", "1"));

  // caixa do ícone de um item, em coordenadas do menu. Usa a posição de layout (offset), que não muda
  // enquanto o item está animando ou ampliado; só desconta a rolagem da lista quando ela rola.
  const areas = rail.querySelector(".rail-areas");
  function caixa(el) {
    // soma a posição de cada caixa-mãe até chegar no menu (o pé do menu é uma caixa própria, por causa do separador)
    let x = 0, y = 0;
    for (let n = el; n && n !== rail; n = n.offsetParent) { x += n.offsetLeft; y += n.offsetTop; }
    if (areas && areas.contains(el) && getComputedStyle(areas).display !== "contents") { x -= areas.scrollLeft; y -= areas.scrollTop; }
    if (el.classList.contains("nav-item") && largo()) return { x: x + (el.offsetWidth - 56) / 2, y: y + 4, w: 56, h: 32 };
    return { x, y, w: el.offsetWidth, h: el.offsetHeight };
  }
  const por = (el, c) => { el.style.width = c.w + "px"; el.style.height = c.h + "px"; el.style.transform = `translate(${c.x}px, ${c.y}px)`; };
  const meio = (c) => ({ x: c.x + c.w / 2 - 11, y: c.y + c.h / 2 - 11, w: 22, h: 22 });

  let onde = null, animG = null, animR = null;
  function mover(anima) {
    const alvo = rail.querySelector(".nav-item.active") || rail.querySelector(".rail-util.active");
    if (!alvo || !alvo.offsetParent) { gota.style.opacity = rastro.style.opacity = "0"; onde = null; return; }
    const b = caixa(alvo), a = onde;
    onde = b;
    por(gota, b); por(rastro, meio(b));
    gota.style.opacity = rastro.style.opacity = "1";
    if (!anima || !a || calmo() || (Math.abs(a.x - b.x) < 1 && Math.abs(a.y - b.y) < 1)) return;
    // A gota não pula: ela estica de onde está até o destino (a ponta de trás fica presa), afina no meio do
    // caminho, depois recolhe a cauda e assenta. Uma gotinha vem atrás e se funde nela na chegada.
    const vertical = Math.abs(b.y - a.y) >= Math.abs(b.x - a.x);
    const t = (c) => `translate(${c.x}px, ${c.y}px)`;
    const u = { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y) };
    u.w = Math.max(a.x + a.w, b.x + b.w) - u.x; u.h = Math.max(a.y + a.h, b.y + b.h) - u.y;
    const centro = { x: u.x + u.w / 2 - b.w / 2, y: u.y + u.h / 2 - b.h / 2 };
    const dist = vertical ? Math.abs(b.y - a.y) : Math.abs(b.x - a.x);
    const fino = Math.max(0.34, 1 - dist / 420);
    const esticada = vertical ? `scale(${fino}, ${u.h / b.h})` : `scale(${u.w / b.w}, ${fino})`;
    const assenta = vertical ? "scale(1.14, .84)" : "scale(.84, 1.14)";
    animG?.cancel(); animR?.cancel();
    animG = gota.animate([
      { transform: `${t(a)} scale(1, 1)`, easing: "cubic-bezier(.5,0,.3,1)" },
      { transform: `${t(centro)} ${esticada}`, offset: 0.42, easing: "cubic-bezier(.6,0,.3,1)" },
      { transform: `${t(b)} ${assenta}`, offset: 0.8, easing: "cubic-bezier(.3,1.4,.5,1)" },
      { transform: `${t(b)} scale(1, 1)` },
    ], { duration: 600 });
    animR = rastro.animate([{ transform: t(meio(a)) }, { transform: t(meio(a)), offset: 0.3, easing: "cubic-bezier(.5,0,.2,1)" }, { transform: t(meio(b)) }],
      { duration: 680 });
    const marca = rail.querySelector(".rail-marca");
    if (marca) { marca.classList.remove("acena"); void marca.offsetWidth; marca.classList.add("acena"); }
  }
  new MutationObserver(() => mover(true)).observe(rail, { subtree: true, attributes: true, attributeFilter: ["class"] });
  addEventListener("resize", () => mover(false));
  rail.addEventListener("scroll", () => mover(false), true);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => mover(false));
  requestAnimationFrame(() => { mover(false); rail.classList.add("pronto"); });

  // contorno que acompanha o mouse e ícones que crescem perto do cursor
  let quadro = 0;
  rail.addEventListener("pointermove", (ev) => {
    if (ev.pointerType === "touch") return;
    const alvo = ev.target.closest && ev.target.closest(".nav-item, .rail-util");
    if (alvo && !alvo.classList.contains("active")) { por(fant, caixa(alvo)); fant.style.opacity = "1"; } else fant.style.opacity = "0";
    if (!largo() || calmo()) return;
    cancelAnimationFrame(quadro);
    quadro = requestAnimationFrame(() => itens().forEach((el) => {
      const r = el.getBoundingClientRect(), d = Math.abs(ev.clientY - (r.top + 20));
      el.style.setProperty("--zoom", (1 + 0.2 * Math.max(0, 1 - d / 96)).toFixed(3));
    }));
  });
  rail.addEventListener("pointerleave", () => { fant.style.opacity = "0"; cancelAnimationFrame(quadro); itens().forEach((el) => el.style.removeProperty("--zoom")); });
  window.RailVivo = { mover };

  /* Menu que se esconde, como o Dock: o botão do pé recolhe o menu para fora da tela e a página ocupa o espaço.
     Encostar o cursor na borda esquerda traz o menu de volta por cima; tirando o cursor, ele sai de novo. */
  const raiz = document.documentElement, borda = document.querySelector(".rail-borda"), btn = document.getElementById("btn-menu-esconder");
  if (!borda || !btn) return;
  let saida = 0;
  const oculto = () => raiz.classList.contains("menu-oculto");
  const rotular = () => { const o = oculto(), txt = o ? "Fixar o menu na tela" : "Esconder o menu"; btn.title = txt; btn.setAttribute("aria-label", txt); btn.setAttribute("aria-pressed", o ? "true" : "false"); };
  function definir(o) {
    raiz.classList.toggle("menu-oculto", o);
    raiz.classList.remove("menu-espia");
    try { localStorage.setItem("carteirada_menu", o ? "oculto" : "fixo"); } catch (e) {}
    rotular();
    setTimeout(() => window.dispatchEvent(new Event("resize")), 440); // gráficos se ajustam à largura nova
  }
  const espiar = () => { if (!oculto()) return; clearTimeout(saida); raiz.classList.add("menu-espia"); };
  const soltar = () => { if (!oculto()) return; clearTimeout(saida); saida = setTimeout(() => raiz.classList.remove("menu-espia"), 380); };
  btn.addEventListener("click", () => definir(!oculto()));
  borda.addEventListener("pointerenter", espiar);
  borda.addEventListener("click", espiar);
  rail.addEventListener("pointerenter", espiar);
  rail.addEventListener("pointerleave", soltar);
  borda.addEventListener("pointerleave", soltar);
  rail.addEventListener("focusin", espiar);
  rail.addEventListener("focusout", soltar);
  rotular();
  window.RailVivo.esconder = definir;
})();

/* MOVIMENTO DO APP INTEIRO
   1) Seletores (abas do topo, abas do ativo, botões de escolha): o marcador desliza do antigo para o novo, esticando
      no meio do caminho. Vale para qualquer grupo de botões em que um está marcado, sem cada tela precisar pedir.
   2) Troca de tela: os blocos entram em sequência, vindos do lado para onde você foi.
   3) Gaveta da direita: entra deslizando com o conteúdo em sequência e sai deslizando (antes sumia de uma vez). */
(function () {
  const calmo = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const ATIVO = '.active, .on, .ativo, .sel, .selecionado, [aria-current="page"], [aria-selected="true"]';
  const ehOpcao = (el) => el.matches && el.matches('button, [role="tab"]');
  const semCor = (c) => !c || c === "transparent" || /rgba\(\s*0,\s*0,\s*0,\s*0\s*\)/.test(c);
  // endereço do grupo, para reencontrá-lo se a tela o redesenhar no clique
  function endereco(grupo) {
    const passos = []; let n = grupo;
    while (n && n !== document.body && !n.id && n.parentElement) { passos.unshift([...n.parentElement.children].indexOf(n)); n = n.parentElement; }
    return { raiz: n && n.id ? n.id : null, passos };
  }
  function achar(end) { let n = end.raiz ? document.getElementById(end.raiz) : document.body; for (const i of end.passos) n = n && n.children[i]; return n || null; }

  function deslizar(g, de, novo, corInativa) {
    if (g._desliza) g._desliza();
    const cs = getComputedStyle(novo), fundo = cs.backgroundColor, para = novo.getBoundingClientRect();
    if (semCor(fundo) || !para.width) return;
    const vizinho = [...g.children].find((x) => x !== novo && ehOpcao(x) && !x.matches(ATIVO));
    if (vizinho && !semCor(getComputedStyle(vizinho).backgroundColor)) {      // botões soltos, cada um com seu fundo: sem trilho, só um pulso
      novo.animate([{ transform: "scale(.9)" }, { transform: "scale(1.05)", offset: 0.6 }, { transform: "none" }], { duration: 340, easing: "cubic-bezier(.3,.8,.3,1)" });
      return;
    }
    const gr = g.getBoundingClientRect(), gs = getComputedStyle(g);
    const L = Math.min(de.left, para.left), T = Math.min(de.top, para.top), R = Math.max(de.right, para.right), B = Math.max(de.bottom, para.bottom);
    const antes = { position: g.style.position, isolation: g.style.isolation };
    if (gs.position === "static") g.style.position = "relative";
    g.style.isolation = "isolate";
    const gota = document.createElement("i");
    gota.setAttribute("aria-hidden", "true");
    gota.style.cssText = `position:absolute;z-index:-1;pointer-events:none;left:${L - gr.left - g.clientLeft + g.scrollLeft}px;top:${T - gr.top - g.clientTop + g.scrollTop}px;width:${R - L}px;height:${B - T}px;background:${fundo};`;
    g.appendChild(gota);
    novo.style.setProperty("background", "transparent", "important");
    novo.style.setProperty("box-shadow", "none", "important");
    novo.style.color = corInativa;
    const raio = cs.borderRadius || "0px";
    const rec = (r, aperto = 0) => `inset(${r.top - T + aperto}px ${R - r.right}px ${B - r.bottom + aperto}px ${r.left - L}px round ${raio})`;
    const deitado = Math.abs(para.left - de.left) >= Math.abs(para.top - de.top);
    const meio = deitado ? { left: L, right: R, top: (de.top + para.top) / 2, bottom: (de.bottom + para.bottom) / 2 }
      : { top: T, bottom: B, left: (de.left + para.left) / 2, right: (de.right + para.right) / 2 };
    const dist = Math.hypot(para.left - de.left, para.top - de.top), dur = Math.max(340, Math.min(560, 300 + dist * 0.35));
    const anim = gota.animate([
      { clipPath: rec(de), easing: "cubic-bezier(.5,0,.3,1)" },
      { clipPath: rec(meio, Math.min(5, para.height * 0.14)), offset: 0.44, easing: "cubic-bezier(.55,0,.25,1)" },
      { clipPath: rec(para, -1), offset: 0.86, easing: "cubic-bezier(.3,1.5,.5,1)" },
      { clipPath: rec(para) },
    ], { duration: dur });
    const cor = setTimeout(() => { novo.style.color = ""; }, dur * 0.4);
    let acabou = false;
    const fim = () => {
      if (acabou) return; acabou = true; clearTimeout(cor); anim.cancel(); gota.remove();
      novo.style.removeProperty("background"); novo.style.removeProperty("box-shadow"); novo.style.color = "";
      g.style.position = antes.position; g.style.isolation = antes.isolation; g._desliza = null;
    };
    g._desliza = fim;
    anim.finished.then(fim, fim);
  }

  document.addEventListener("click", (ev) => {
    if (calmo()) return;
    const alvo = ev.target.closest && ev.target.closest('button, [role="tab"]');
    if (!alvo || alvo.disabled || alvo.closest(".rail")) return;
    const grupo = alvo.parentElement;
    if (!grupo) return;
    const irmaos = [...grupo.children].filter(ehOpcao);
    if (irmaos.length < 2 || irmaos.length > 14) return;
    const antigo = irmaos.find((x) => x.matches(ATIVO));
    if (!antigo || antigo === alvo) return;
    const de = antigo.getBoundingClientRect(), iDe = irmaos.indexOf(antigo), end = endereco(grupo), corInativa = getComputedStyle(alvo).color;
    let feito = false;
    const tentar = () => {
      if (feito) return;
      const g = grupo.isConnected ? grupo : achar(end);
      if (!g) return;
      const ops = [...g.children].filter(ehOpcao), novo = ops.find((x) => x.matches(ATIVO));
      if (!novo || ops.indexOf(novo) === iDe) return;
      feito = true;
      deslizar(g, de, novo, corInativa);
    };
    requestAnimationFrame(() => { tentar(); setTimeout(tentar, 140); setTimeout(tentar, 420); });
  }, true);

  // troca de tela: de que lado os blocos entram
  let abaAntes = null;
  window.addEventListener("carteirada:aba", (ev) => {
    const tab = ev.detail, raiz = document.documentElement;
    let vx = 0, vy = 1;
    try {
      const a = AREA_DA_ABA[tab], b = abaAntes && AREA_DA_ABA[abaAntes];
      if (a && b && a.id === b.id) { const i = a.abas.findIndex((x) => x[0] === tab), j = a.abas.findIndex((x) => x[0] === abaAntes); if (i !== j && i >= 0 && j >= 0) { vx = i > j ? 1 : -1; vy = 0; } }
    } catch (e) {}
    abaAntes = tab;
    raiz.style.setProperty("--vx", vx); raiz.style.setProperty("--vy", vy);
    const tela = document.getElementById("tab-" + tab);
    if (!tela || calmo()) return;
    tela.classList.remove("entrando"); void tela.offsetWidth; tela.classList.add("entrando");
    clearTimeout(tela._entra); tela._entra = setTimeout(() => tela.classList.remove("entrando"), 760);
  });

  // gaveta: fecha deslizando; só some da tela quando a saída termina (vale também para a tecla Esc)
  const fecharNativo = HTMLDialogElement.prototype.close;
  HTMLDialogElement.prototype.close = function (valor) {
    if (!this.classList.contains("gaveta") || !this.open || this._fechando || calmo()) return fecharNativo.call(this, valor);
    this._fechando = true;
    this.classList.add("fechando");
    let acabou = false;
    const fim = () => { if (acabou) return; acabou = true; this.classList.remove("fechando"); this._fechando = false; fecharNativo.call(this, valor); };
    this.addEventListener("animationend", (e) => { if (e.target === this) fim(); }, { once: false });
    setTimeout(fim, 360);
  };
  document.addEventListener("cancel", (ev) => { const d = ev.target; if (d && d.classList && d.classList.contains("gaveta")) { ev.preventDefault(); d.close(); } }, true);
})();

/* Título da área no painel de letras: ao trocar de área as letras giram e param uma a uma, da esquerda para a direita */
window.tituloPainel = function (el, texto) {
  if (!el) return;
  texto = String(texto ?? "");
  if (el.dataset.alvo === texto) return;
  const primeira = el.dataset.alvo == null;
  el.dataset.alvo = texto;
  clearInterval(el._giro);
  if (primeira || !texto || (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches)) { el.textContent = texto; return; }
  const letras = "ABCDEFGHIJKLMNOPQRSTUVWXYZ", inicio = performance.now();
  el.setAttribute("aria-label", texto);
  el._giro = setInterval(() => {
    const t = performance.now() - inicio;
    let pronto = true;
    el.textContent = [...texto].map((ch, i) => {
      if (ch === " " || t > 110 + i * 38) return ch;
      pronto = false;
      return letras[(Math.random() * letras.length) | 0];
    }).join("");
    if (pronto) { clearInterval(el._giro); el.textContent = texto; }
  }, 42);
};

/* Números: toLocaleString monta um formatador novo a cada chamada, e isso é lento
   (2.000 linhas do Mercado × 8 números = 0,3 s parado). Aqui cada formato é montado uma vez
   e reaproveitado em todas as telas; o texto que sai é exatamente o mesmo. */
(function () {
  const nativo = Number.prototype.toLocaleString, prontos = new Map();
  Number.prototype.toLocaleString = function (local, opcoes) {
    try {
      const chave = (local || "") + "|" + (opcoes ? JSON.stringify(opcoes) : "");
      let f = prontos.get(chave);
      if (!f) { f = new Intl.NumberFormat(local, opcoes); prontos.set(chave, f); }
      return f.format(this.valueOf());
    } catch (e) { return nativo.call(this, local, opcoes); }
  };
})();

/* Logos dos ativos: todo ticker da B3 escrito sozinho num destaque (tabela, lista, busca, página do ativo)
   ganha o logo ao lado, sem cada tela precisar saber disso. Sem logo, ficam as letras do ticker. */
(function () {
  const TK = /^(?=[A-Z0-9]{0,3}[A-Z])[A-Z0-9]{4}\d{1,2}$/;   // raiz pode ter número: B3SA3, B5P211, M1TA34
  const ALVOS = "td strong, td b, .ca-tk, .at-ticker, .hr-ativo > b, .hr-linha > b, .gs-item strong, .alert-item strong, .b3-lista b, .opc-chip";
  window.logoHtml = function (tk, grande) {
    return `<span class="tk-logo${grande ? " g" : ""}" aria-hidden="true"><img src="/api/logo/${tk}" alt="" loading="lazy" decoding="async"><i>${tk.slice(0, 2)}</i></span>`;
  };
  function decorar(raiz) {
    if (!raiz || !raiz.querySelectorAll || !raiz.isConnected) return;
    const lista = raiz.matches && raiz.matches(ALVOS) ? [raiz] : [];
    raiz.querySelectorAll(ALVOS).forEach((el) => lista.push(el));
    for (const el of lista) {
      if (el.dataset.logo) continue;
      const t = (el.textContent || "").trim();
      if (!TK.test(t)) continue;
      el.dataset.logo = "1";
      const pai = el.closest("td, .hr-ativo, .hr-linha, li, .gs-item");
      if (el.classList.contains("opc-chip")) el.insertAdjacentHTML("afterbegin", window.logoHtml(t));
      else el.insertAdjacentHTML("beforebegin", window.logoHtml(t, el.classList.contains("at-ticker")));
      if (pai) pai.classList.add("tem-logo");
    }
  }
  document.addEventListener("error", (ev) => {
    const img = ev.target;
    if (img && img.tagName === "IMG" && img.parentNode && img.parentNode.classList && img.parentNode.classList.contains("tk-logo")) img.parentNode.classList.add("sem");
  }, true);
  let fila = [], marcado = false;
  const obs = new MutationObserver((muts) => {
    for (const m of muts) for (const n of m.addedNodes) if (n.nodeType === 1) fila.push(n);
    if (!marcado) { marcado = true; requestAnimationFrame(() => { const f = fila; fila = []; marcado = false; f.forEach(decorar); }); }
  });
  const iniciar = () => { decorar(document.body); obs.observe(document.body, { childList: true, subtree: true }); };
  if (document.body) iniciar(); else document.addEventListener("DOMContentLoaded", iniciar);
})();

/* Camada de fluidez: avisos (toast), barra de progresso das buscas e fita de cotações.
   Carregado antes do app.js. Não altera nenhuma função existente. */
(function () {
  const reduzido = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));

  // ------------------------------------------------------------ toast
  let pilha = null;
  function toast(msg, tipo = "info", ms = 4200) {
    if (!pilha) {
      pilha = document.createElement("div");
      pilha.className = "toasts";
      pilha.setAttribute("role", "status");
      pilha.setAttribute("aria-live", "polite");
      document.body.appendChild(pilha);
    }
    const t = document.createElement("div");
    t.className = "toast toast-" + tipo;
    t.innerHTML = `<span>${esc(msg)}</span><button aria-label="Fechar aviso">×</button>`;
    const fechar = () => { t.classList.add("saindo"); setTimeout(() => t.remove(), reduzido ? 0 : 180); };
    t.querySelector("button").onclick = fechar;
    pilha.appendChild(t);
    if (pilha.children.length > 4) pilha.firstChild.remove();
    setTimeout(fechar, ms);
    return t;
  }
  window.toast = toast;
  // alert() do navegador trava a tela inteira; vira um aviso discreto
  window.alert = (msg) => toast(String(msg ?? ""), /erro|falha|não foi/i.test(String(msg)) ? "erro" : "info");

  // ------------------------------------------------------------ barra de progresso
  const barra = document.createElement("div");
  barra.className = "progresso";
  document.addEventListener("DOMContentLoaded", () => document.body.appendChild(barra));
  let pendentes = 0, timer = null;
  const SILENCIOSAS = /\/api\/(pregao\/(snapshot|resumos)|alertas\/nao-lidos|estado\/leve|novidades)/;
  const fetchOriginal = window.fetch.bind(window);
  window.fetch = function (url, opts) {
    const u = typeof url === "string" ? url : (url && url.url) || "";
    const mostrar = !SILENCIOSAS.test(u);
    if (mostrar) {
      pendentes++;
      if (!timer && !barra.classList.contains("ativa")) timer = setTimeout(() => { timer = null; if (pendentes) barra.classList.add("ativa"); }, 220);
    }
    const fim = () => {
      if (!mostrar) return;
      pendentes = Math.max(0, pendentes - 1);
      if (!pendentes) {
        clearTimeout(timer); timer = null;
        if (barra.classList.contains("ativa")) { barra.classList.add("fim"); setTimeout(() => barra.classList.remove("ativa", "fim"), 260); }
      }
    };
    return fetchOriginal(url, opts).then((r) => { fim(); return r; }, (e) => { fim(); throw e; });
  };

  // ------------------------------------------------------------ fita de cotações
  const PADRAO = ["PETR4", "VALE3", "ITUB4", "BBDC4"];
  const F = { dados: {}, ordem: [], es: null };

  function tickersDaFita() {
    const lista = JSON.parse(localStorage.getItem("pg_assistindo") || "null") || PADRAO;
    const est = typeof ESTADO !== "undefined" ? ESTADO : null; // "let" global do app.js
    const carteira = ((est && est.carteira && est.carteira.itens) || [])
      .filter((x) => ["acao_br", "fii"].includes(x.classe) || /^(?=[A-Z0-9]{0,3}[A-Z])[A-Z0-9]{4}\d{1,2}$/.test(x.ticker || ""))
      .map((x) => String(x.ticker).toUpperCase());
    return [...new Set([...lista, ...carteira])].slice(0, 12);
  }

  const br = (v) => Number(v).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  function itemHtml(t) {
    const d = F.dados[t];
    if (!d) return "";
    const v = d.variacao_pct;
    const cls = v > 0 ? "pos" : v < 0 ? "neg" : "";
    const seta = v > 0 ? "▲" : v < 0 ? "▼" : "■";
    return `<button class="fita-item ${cls}" data-fita="${esc(t)}" title="Abrir ${esc(t)}${d.hoje === false ? " · último pregão " + d.data.split("-").reverse().join("/") : ""}">
      <b>${esc(t)}</b><span class="fita-px">${br(d.ultimo)}</span><span class="fita-var">${seta} ${v != null ? (v > 0 ? "+" : "") + br(v) + "%" : "—"}</span></button>`;
  }

  function renderFita() {
    const el = document.getElementById("fita");
    if (!el) return;
    const itens = F.ordem.filter((t) => F.dados[t]);
    if (!itens.length) { el.classList.add("vazia"); return; }
    el.classList.remove("vazia");
    const html = itens.map(itemHtml).join("");
    const trilho = el.querySelector(".fita-trilho");
    // duas cópias para o loop contínuo; a velocidade acompanha o tamanho
    trilho.innerHTML = `<div class="fita-grupo">${html}</div><div class="fita-grupo" aria-hidden="true">${html}</div>`;
    trilho.style.setProperty("--fita-dur", Math.max(25, itens.length * 6) + "s");
  }

  function atualizarItem(t, novo) {
    const antes = F.dados[t];
    F.dados[t] = { ...(antes || {}), ...novo };
    if (!antes || !F.ordem.includes(t)) { if (!F.ordem.includes(t)) F.ordem.push(t); renderFita(); return; }
    if (antes.ultimo === novo.ultimo && antes.variacao_pct === novo.variacao_pct) return;
    const html = itemHtml(t);
    document.querySelectorAll(`#fita [data-fita="${t}"]`).forEach((b) => {
      const tmp = document.createElement("div"); tmp.innerHTML = html.trim();
      const nb = tmp.firstChild;
      if (!reduzido && antes.ultimo != null) nb.classList.add(novo.ultimo > antes.ultimo ? "pisca-alta" : novo.ultimo < antes.ultimo ? "pisca-baixa" : "pisca");
      b.replaceWith(nb);
    });
  }

  async function iniciarFita() {
    const el = document.getElementById("fita");
    if (!el) return;
    F.ordem = tickersDaFita();
    try {
      const d = await (await fetch("/api/pregao/resumos?tickers=" + encodeURIComponent(F.ordem.join(",")))).json();
      Object.entries(d.resumos || {}).forEach(([t, r]) => (F.dados[t] = r));
      renderFita();
    } catch (_) { /* servidor fora: a fita só não aparece */ }
    if (F.es) F.es.close();
    F.es = new EventSource("/api/pregao/stream");
    F.es.addEventListener("pulso", (e) => {
      const d = JSON.parse(e.data);
      Object.entries(d.resumos || {}).forEach(([t, r]) => atualizarItem(t, { ...r, hoje: true }));
    });
    F.es.addEventListener("negocios", (e) => {
      const d = JSON.parse(e.data);
      if (d.resumo && d.resumo.ultimo != null) atualizarItem(d.ticker, { ultimo: d.resumo.ultimo, variacao_pct: d.resumo.variacao_pct, hoje: true });
    });
  }

  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-fita]");
    if (b && window.AtivoPagina) window.AtivoPagina.abrir(b.dataset.fita);
  });
  // a carteira chega depois do primeiro carregamento: refaz a lista uma vez
  let refeito = false;
  setInterval(() => {
    if (!refeito && typeof ESTADO !== "undefined" && ESTADO) {
      refeito = true;
      const nova = tickersDaFita();
      if (nova.join() !== F.ordem.join()) iniciarFita();
    }
  }, 1500);
  window.addEventListener("storage", (e) => { if (e.key === "pg_assistindo") iniciarFita(); });
  window.Fita = { reiniciar: iniciarFita };
  document.addEventListener("DOMContentLoaded", iniciarFita);

  // ------------------------------------------------------------ número contando até o valor
  // Na primeira vez sobe do zero; depois anda do valor anterior até o novo.
  const ultimoValor = new WeakMap();
  function contarAte(el, valor, formatar, ms = 750) {
    if (!el) return;
    const v = Number(valor) || 0;
    const de = ultimoValor.has(el) ? ultimoValor.get(el) : 0;
    ultimoValor.set(el, v);
    if (reduzido || de === v || document.hidden) { el.textContent = formatar(v); return; }
    cancelAnimationFrame(el._contaRaf);
    const t0 = performance.now();
    const passo = (t) => {
      const f = Math.min(1, (t - t0) / ms);
      const e = 1 - Math.pow(1 - f, 3); // desacelera no fim
      el.textContent = formatar(de + (v - de) * e);
      if (f < 1) el._contaRaf = requestAnimationFrame(passo);
    };
    el._contaRaf = requestAnimationFrame(passo);
  }
  window.contarAte = contarAte;

  // ------------------------------------------------------------ atalhos de teclado
  const ATALHOS = [
    ["/", "Buscar ativo"], ["1 a 6", "Ir para Início, Carteira, Mercado, Trader, Estratégias, Alertas"],
    ["[  ]", "Aba anterior / próxima (na página da empresa)"], ["Esc", "Voltar da página da empresa / fechar"],
    ["?", "Mostrar esta lista"],
  ];
  const AREAS_TECLA = ["inicio", "carteira", "mercado", "trader", "estrategias", "alertas"];
  let painel = null;
  function mostrarAtalhos() {
    if (painel) { painel.remove(); painel = null; return; }
    painel = document.createElement("div");
    painel.className = "atalhos";
    painel.setAttribute("role", "dialog");
    painel.setAttribute("aria-label", "Atalhos de teclado");
    painel.innerHTML = `<div class="atalhos-caixa"><div class="atalhos-tit">Atalhos de teclado</div>
      ${ATALHOS.map(([k, d]) => `<div class="atalhos-linha"><kbd>${esc(k)}</kbd><span>${esc(d)}</span></div>`).join("")}
      <div class="atalhos-rod">⌘K também abre a busca</div></div>`;
    painel.onclick = (e) => { if (e.target === painel) mostrarAtalhos(); };
    document.body.appendChild(painel);
  }
  document.addEventListener("keydown", (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const el = document.activeElement;
    const digitando = el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
    if (e.key === "Escape") {
      if (painel) { mostrarAtalhos(); return; }
      if (digitando) { el.blur(); return; }
      const v = document.getElementById("at-voltar");
      if (v && document.getElementById("tab-ativo").classList.contains("active")) v.click();
      return;
    }
    if (digitando) return;
    if (e.key === "/") {
      e.preventDefault();
      const b = document.getElementById("global-search");
      if (b) b.focus();
    } else if (e.key === "?") {
      mostrarAtalhos();
    } else if (/^[1-6]$/.test(e.key) && typeof irParaArea === "function") {
      irParaArea(AREAS_TECLA[+e.key - 1]);
    } else if ((e.key === "[" || e.key === "]") && window.AtivoPagina && document.getElementById("tab-ativo").classList.contains("active")) {
      window.AtivoPagina.proxAba(e.key === "]" ? 1 : -1);
    }
  });
})();

/* ---------------------------------------------------------------------------
   Três peças de interface usadas em todas as telas:
   1. FICHA: todo formulário fica fechado atrás de um botão; clicou, abre a ficha no
      lugar (título, campos alinhados, ação à direita). Nada de formulário aberto.
   2. ESCOLHA: todo <select> vira botões de escolha (poucas opções) ou uma lista
      própria do Carteirada (muitas opções). O <select> continua no formulário,
      escondido, então o envio e o resto do código não mudam.
   3. PAGINAÇÃO: <div data-paginar="N"> mostra N linhas por vez do que for desenhado nele.
   --------------------------------------------------------------------------- */
(function () {
  const FORA_DA_FICHA = "#pg-add, .search-box, .ia-row, .config-form, #form-radar-filtros, .sem-ficha";

  /* Cabeçalho do card: título à esquerda, ações à direita. O botão que abre um formulário mora aqui,
     dentro do card, nunca solto embaixo. Card que começa por <h3> ganha o cabeçalho sozinho. */
  function acoesDoCard(card) {
    if (!card) return null;
    let cab = card.querySelector(":scope > .card-head-row");
    if (!cab) {
      const h = card.querySelector(":scope > h3");
      if (!h) return null;
      cab = document.createElement("div");
      cab.className = "card-head-row";
      const grupo = document.createElement("div");
      const sub = h.nextElementSibling && h.nextElementSibling.matches(".muted") ? h.nextElementSibling : null;
      card.insertBefore(cab, h);
      grupo.appendChild(h);
      if (sub) { sub.removeAttribute("style"); grupo.appendChild(sub); }
      cab.appendChild(grupo);
    }
    let ac = cab.querySelector(":scope > .card-acoes");
    if (!ac) {
      ac = document.createElement("div");
      ac.className = "card-acoes";
      [...cab.children].slice(1).forEach((x) => ac.appendChild(x)); // o que já estava à direita entra no mesmo grupo
      cab.appendChild(ac);
    }
    return ac;
  }
  window.acoesDoCard = acoesDoCard;

  /* FICHA: o formulário abre numa gaveta à direita (dialog: Esc fecha, clicar fora fecha).
     O formulário continua no mesmo lugar do documento, então o envio e o resto do código não mudam. */
  function ficha(form) {
    if (form.dataset.ficha || form.matches(FORA_DA_FICHA) || form.closest(FORA_DA_FICHA)) return;
    const enviar = form.querySelector('button[type="submit"], button:not([type])');
    const titulo = form.dataset.recolher || (enviar && enviar.textContent.trim()) || "Preencher";
    form.dataset.ficha = "1";
    const caixa = document.createElement("dialog");
    caixa.className = "ficha gaveta";
    caixa.innerHTML = '<div class="gaveta-corpo"><div class="ficha-cab"><strong></strong><button type="button" class="ficha-x" aria-label="Fechar">×</button></div></div>';
    const corpo = caixa.firstElementChild;
    caixa.querySelector("strong").textContent = titulo;
    if (form.dataset.ajuda) { const p = document.createElement("p"); p.className = "gaveta-ajuda"; p.textContent = form.dataset.ajuda; corpo.appendChild(p); }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pill-btn pill-dark ficha-btn";
    if (form.id) btn.dataset.fichaDe = form.id;
    btn.textContent = titulo;
    btn.setAttribute("aria-haspopup", "dialog");
    const destino = form.dataset.botaoEm ? document.querySelector(form.dataset.botaoEm) : (form.dataset.botao === "aqui" ? null : acoesDoCard(form.closest(".card")));
    if (destino) destino.appendChild(btn); else form.parentNode.insertBefore(btn, form);
    form.parentNode.insertBefore(caixa, form);
    corpo.appendChild(form);
    // botões de ação vão para o rodapé da gaveta
    const acoes = [...form.children].filter((x) => x.tagName === "BUTTON");
    form.querySelectorAll(":scope > .form-actions").forEach((fa) => { acoes.push(...fa.children); fa.remove(); });
    if (acoes.length) {
      const rod = document.createElement("div");
      rod.className = "ficha-rodape";
      acoes.forEach((b) => rod.appendChild(b));
      form.appendChild(rod);
    }
    const abrir = () => {
      if (caixa.open) return;
      caixa.showModal();
      const c = form.querySelector("input:not([type=hidden]):not([type=checkbox]):not([type=file]), textarea");
      if (c) c.focus({ preventScroll: true });
      form.dispatchEvent(new CustomEvent("ficha:abriu"));
    };
    const fechar = () => { if (caixa.open) caixa.close(); };
    btn.addEventListener("click", abrir);
    caixa.querySelector(".ficha-x").addEventListener("click", fechar);
    // clicar fora (no fundo escurecido) fecha; arrastar seleção de texto para fora não fecha
    let apertouFora = false;
    caixa.addEventListener("mousedown", (e) => { apertouFora = e.target === caixa; });
    caixa.addEventListener("click", (e) => { if (e.target === caixa && apertouFora) fechar(); });
    caixa.addEventListener("close", () => btn.focus({ preventScroll: true }));
    // enviou: a gaveta sai da frente para o resultado aparecer na tela
    form.addEventListener("submit", () => setTimeout(fechar, 0));
    form._abrirFicha = abrir; form._fecharFicha = fechar;
  }

  /* GAVETA AVULSA: a mesma gaveta, para formulário montado na hora (editar uma posição, definir a carteira ideal).
     campos: HTML dos campos. aoEnviar(valores, dialog) devolve false para manter aberta (erro de validação). */
  // Termos de uso e Política de privacidade: abre o texto do arquivo que vem com o programa, na gaveta da direita
  window.abrirLegal = async function (doc) {
    let d;
    try { d = await (await fetch("/api/legal?doc=" + encodeURIComponent(doc))).json(); } catch (e) { d = { ok: false }; }
    const e = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const frase = (t) => e(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    let html = "", lista = false;
    const fechaLista = () => { if (lista) { html += "</ul>"; lista = false; } };
    for (const linha of String(d.texto || "").split("\n")) {
      const l = linha.trim();
      if (!l || l.startsWith("# ") || l.startsWith("Versão de ")) { fechaLista(); continue; }
      if (l.startsWith("## ")) { fechaLista(); html += `<h4>${frase(l.slice(3))}</h4>`; continue; }
      if (l.startsWith("- ")) { if (!lista) { html += "<ul>"; lista = true; } html += `<li>${frase(l.slice(2))}</li>`; continue; }
      fechaLista(); html += `<p>${frase(l)}</p>`;
    }
    fechaLista();
    return window.abrirGaveta({
      titulo: d.ok ? d.titulo : "Não consegui abrir o texto",
      ajuda: d.ok ? (d.versao ? "Versão de " + d.versao + "." : "") : (d.erro || "Tente de novo."),
      campos: `<div class="legal-texto">${html}</div>`, enviar: "Entendi", aoEnviar: () => true,
    });
  };

  window.abrirGaveta = function ({ titulo, ajuda = "", campos = "", enviar = "Salvar", extra = "", aoEnviar, aoAbrir }) {
    const d = document.createElement("dialog");
    d.className = "ficha gaveta";
    d.innerHTML = `<div class="gaveta-corpo"><div class="ficha-cab"><strong></strong><button type="button" class="ficha-x" aria-label="Fechar">×</button></div>
      <p class="gaveta-ajuda"></p><form class="sem-ficha" novalidate>${campos}<p class="gaveta-erro" role="alert" hidden></p>
      <div class="ficha-rodape">${extra}<button type="submit" class="pill-btn pill-orange">${enviar}</button></div></form></div>`;
    d.querySelector("strong").textContent = titulo;
    const aj = d.querySelector(".gaveta-ajuda");
    if (ajuda) aj.textContent = ajuda; else aj.remove();
    const form = d.querySelector("form"), erro = d.querySelector(".gaveta-erro");
    (document.querySelector(".main-wrap") || document.body).appendChild(d);
    d.erro = (msg) => { erro.textContent = msg || ""; erro.hidden = !msg; };
    d.querySelector(".ficha-x").addEventListener("click", () => d.close());
    let fora = false;
    d.addEventListener("mousedown", (e) => { fora = e.target === d; });
    d.addEventListener("click", (e) => { if (e.target === d && fora) d.close(); });
    d.addEventListener("close", () => d.remove());
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      d.erro("");
      const b = form.querySelector('button[type="submit"]');
      b.disabled = true;
      try { if ((await aoEnviar(Object.fromEntries(new FormData(form).entries()), d)) !== false) d.close(); }
      catch (err) { d.erro("Não deu para salvar agora. Tente de novo."); }
      finally { b.disabled = false; }
    });
    d.showModal();
    if (aoAbrir) aoAbrir(d, form);
    const c = form.querySelector("input:not([type=hidden]):not([type=checkbox]), textarea");
    if (c) c.focus({ preventScroll: true });
    return d;
  };

  /* ESCOLHA */
  let listaAberta = null;
  function fecharLista() { if (listaAberta) { listaAberta.classList.remove("aberta"); listaAberta.querySelector(".esc-botao")?.setAttribute("aria-expanded", "false"); listaAberta = null; } }
  document.addEventListener("click", (e) => { if (listaAberta && !listaAberta.contains(e.target)) fecharLista(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") fecharLista(); });

  function escolha(sel) {
    if (sel.dataset.esc || sel.multiple || sel.closest(".sem-escolha")) return;
    sel.dataset.esc = "1";
    const ui = document.createElement("div");
    sel.classList.add("esc-nativo");
    sel.after(ui);
    const nativo = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
    Object.defineProperty(sel, "value", {
      get() { return nativo.get.call(this); },
      set(v) { nativo.set.call(this, v); marcar(); },
      configurable: true,
    });
    const escolher = (v) => {
      if (nativo.get.call(sel) === v) { marcar(); return; }
      nativo.set.call(sel, v); marcar();
      sel.dispatchEvent(new Event("input", { bubbles: true }));
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    };
    function marcar() {
      const v = nativo.get.call(sel);
      ui.querySelectorAll("[data-v]").forEach((b) => { const on = b.dataset.v === v; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
      const rot = ui.querySelector(".esc-atual");
      if (rot) rot.textContent = sel.options[sel.selectedIndex] ? sel.options[sel.selectedIndex].textContent : "Escolher";
    }
    function montar() {
      const ops = [...sel.options];
      const curto = sel.dataset.escolha !== "lista" && ops.length <= 6 && ops.reduce((n, o) => n + o.textContent.length, 0) <= 70;
      const nome = sel.getAttribute("aria-label") || sel.title || "";
      const itens = ops.map((o) => `<button type="button" data-v="${o.value.replace(/"/g, "&quot;")}">${o.textContent.replace(/[<>&]/g, "")}</button>`).join("");
      ui.className = curto ? "esc esc-chips" : "esc esc-lista";
      ui.innerHTML = curto ? itens
        : `<button type="button" class="esc-botao" aria-haspopup="listbox" aria-expanded="false"${nome ? ` aria-label="${nome}"` : ""}><span class="esc-atual"></span><i aria-hidden="true">▾</i></button><div class="esc-painel" role="listbox">${itens}</div>`;
      ui.hidden = sel.hidden || sel.classList.contains("hidden");
      marcar();
    }
    ui.addEventListener("click", (e) => {
      const b = e.target.closest("[data-v]");
      if (b) { escolher(b.dataset.v); fecharLista(); return; }
      if (e.target.closest(".esc-botao")) {
        const abrir = listaAberta !== ui;
        fecharLista();
        if (abrir) { ui.classList.add("aberta"); ui.querySelector(".esc-botao").setAttribute("aria-expanded", "true"); listaAberta = ui; ui.querySelector(".on")?.scrollIntoView({ block: "nearest" }); }
      }
    });
    new MutationObserver(montar).observe(sel, { childList: true, attributes: true, attributeFilter: ["class", "hidden", "disabled"] });
    sel.form && sel.form.addEventListener("reset", () => setTimeout(marcar, 0));
    montar();
  }

  /* PAGINAÇÃO
     Só as linhas da página atual ficam no documento; as outras ficam guardadas na memória.
     (Antes ficavam escondidas com display:none: as 2.000 linhas do Mercado pesavam em toda
     mudança de tela, mesmo com outra aba aberta.) */
  function paginar(box) {
    const por = Number(box.dataset.paginar) || 20;
    let pagina = 0, todas = [], ultimo = -1, obs = null;
    const conteiner = () => box.querySelector("tbody") || box.querySelector("ul,ol,.pag-lista") || box;
    const noDoc = () => { const c = conteiner(); return c.tagName === "TBODY" ? [...c.children].filter((x) => x.tagName === "TR") : [...c.children]; };
    const fatia = () => todas.slice(pagina * por, (pagina + 1) * por);
    const igual = (a, b) => a.length === b.length && a.every((n, i) => n === b[i]);
    function aplicar() {
      const total = Math.max(1, Math.ceil(todas.length / por));
      pagina = Math.min(Math.max(pagina, 0), total - 1);
      const f = fatia();
      if (!igual(noDoc(), f)) conteiner().replaceChildren(...f);
      let pg = box.nextElementSibling && box.nextElementSibling.classList.contains("paginador") ? box.nextElementSibling : null;
      if (todas.length <= por) { if (pg) pg.remove(); }
      else {
        if (!pg) {
          pg = document.createElement("div");
          pg.className = "paginador";
          box.after(pg);
          pg.addEventListener("click", (e) => { const b = e.target.closest("[data-pg]"); if (!b) return; pagina += Number(b.dataset.pg); aplicar(); });
        }
        pg.innerHTML = `<button class="pill-btn pill-dark" data-pg="-1" ${pagina === 0 ? "disabled" : ""}>‹ Anterior</button>
          <span>${pagina + 1} de ${total} · ${todas.length} itens</span>
          <button class="pill-btn pill-dark" data-pg="1" ${pagina >= total - 1 ? "disabled" : ""}>Próxima ›</button>`;
      }
      if (obs) obs.takeRecords(); // as trocas acima são minhas, não uma lista nova
    }
    // a tela desenhou alguma coisa dentro da caixa: lista nova, linha a mais ou só um número que mudou
    function ler() {
      const at = noDoc(), f = fatia();
      if (igual(at, f)) return; // mudou só o conteúdo de uma linha
      const minhas = new Set(f);
      if (f.length && at.some((n) => minhas.has(n))) {
        todas = [...todas.slice(0, pagina * por), ...at, ...todas.slice((pagina + 1) * por)]; // linha entrou ou saiu da página atual
      } else {
        todas = at;
        if (todas.length !== ultimo) pagina = 0; // lista nova volta à página 1; redesenho ao vivo mantém a página
      }
      ultimo = todas.length;
      aplicar();
    }
    obs = new MutationObserver(ler);
    obs.observe(box, { childList: true, subtree: true });
    ler();
  }

  function ligar(raiz) {
    const r = raiz || document;
    r.querySelectorAll(".main-wrap form, form[data-recolher]").forEach(ficha);
    r.querySelectorAll(".main-wrap select").forEach(escolha);
    r.querySelectorAll("[data-paginar]").forEach((b) => { if (!b.dataset.paginando) { b.dataset.paginando = "1"; paginar(b); } });
  }
  window.ligarRecolherPaginar = ligar;
  function iniciar() {
    ligar();
    // telas desenhadas depois (imposto, opções, carteira...) ganham as mesmas peças
    const alvo = document.querySelector(".main-wrap");
    let t = null;
    if (alvo) new MutationObserver(() => { clearTimeout(t); t = setTimeout(() => ligar(alvo), 150); }).observe(alvo, { childList: true, subtree: true });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
  else iniciar();
})();

/* ---------------------------------------------------------------------------
   Peças de leitura usadas em todas as telas (window.UI):
   - dinheiro(v): "R$ 1.234" forte e ",56" apagado: o olho lê primeiro o que importa
   - faixa(itens): vários indicadores numa peça só, separados por divisória
   - regua(fatias): barra dividida em fatias proporcionais, com escala embaixo
   - traco(valores): minigráfico de linha
   --------------------------------------------------------------------------- */
(function () {
  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const brl = (v) => Number(v || 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  const dinheiro = (v) => {
    if (v == null || Number.isNaN(Number(v))) return "—";
    const [a, b] = brl(v).split(",");
    return `${a}<i class="cent">,${b}</i>`;
  };
  function traco(vals, cls = "") {
    const v = (vals || []).map(Number).filter((x) => Number.isFinite(x));
    if (v.length < 2) return "";
    const lo = Math.min(...v), hi = Math.max(...v), W = 96, H = 28;
    const pts = v.map((y, i) => `${((i * W) / (v.length - 1)).toFixed(1)},${(H - 3 - ((y - lo) * (H - 6)) / (hi - lo || 1)).toFixed(1)}`).join(" ");
    return `<svg class="traco ${cls}" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  }
  /* minibarras: uma barra por valor; a última (o mais recente) fica em destaque */
  function barras(vals, cls = "") {
    const v = (vals || []).map(Number).filter((x) => Number.isFinite(x));
    if (!v.length) return "";
    const hi = Math.max(...v, 0.0001);
    return `<span class="minibarras ${cls}" aria-hidden="true">${v.map((y, i) => `<i${i === v.length - 1 ? ' class="on"' : ""} style="height:${Math.max(4, (Math.max(y, 0) / hi) * 100)}%"></i>`).join("")}</span>`;
  }
  /* medidor: quanto um valor é de uma referência (ex.: rendimento da carteira × Selic) */
  function medidor(valor, ref, cls = "") {
    if (valor == null || !ref) return "";
    return `<span class="medidor ${cls}" aria-hidden="true"><i style="width:${Math.max(2, Math.min(100, (valor / ref) * 100))}%"></i></span>`;
  }
  /* itens: [{rot, val (html), sub, cls, traco: [...], mini: html}]
     Quatro linhas iguais em todas as células (rótulo, número, minigráfico, legenda): os números ficam na mesma linha
     mesmo quando um rótulo quebra em duas. */
  function faixa(itens, cls = "") {
    const temMini = itens.some((k) => k.traco || k.mini);
    return `<div class="faixa ${cls}${temMini ? " com-mini" : ""}" style="--n:${itens.length}">${itens.map((k) => `<div class="faixa-cel">
      <span class="faixa-rot">${esc(k.rot)}</span>
      <strong class="num ${k.cls || ""}">${k.val}</strong>
      ${temMini ? `<span class="faixa-mini">${k.mini || (k.traco ? traco(k.traco, k.cls || "") : "")}</span>` : ""}
      <small>${k.sub || ""}</small></div>`).join("")}</div>`;
  }
  /* fatias: [{id, rot, valor, tom}] · opts: {ativo, titulo, fmt} */
  function regua(fatias, opts = {}) {
    const fs = (fatias || []).filter((f) => Number(f.valor) > 0);
    const total = fs.reduce((t, f) => t + Number(f.valor), 0);
    if (!fs.length || !total) return "";
    const fmt = opts.fmt || ((f, pct) => "");
    return `<div class="regua" role="group"${opts.titulo ? ` aria-label="${esc(opts.titulo)}"` : ""}>${fs.map((f) => {
      const pct = (Number(f.valor) / total) * 100;
      const tag = opts.clicavel ? "button" : "div";
      return `<${tag} class="regua-fatia${opts.ativo === f.id ? " on" : ""}${f.tom ? " tom-" + f.tom : ""}" style="flex-grow:${Math.max(pct, 0.01).toFixed(2)}"${f.id != null ? ` data-regua="${esc(f.id)}"` : ""}${opts.clicavel ? ' type="button"' : ""}>
        <b class="num">${pct >= 10 ? pct.toFixed(0) : pct.toFixed(1).replace(".", ",")}%</b><span>${esc(f.rot)}</span>${fmt(f, pct) ? `<small class="num">${fmt(f, pct)}</small>` : ""}</${tag}>`;
    }).join("")}</div>`;
  }
  window.UI = { dinheiro, faixa, regua, traco, barras, medidor, esc };

  // números de destaque já desenhados como texto: apaga os centavos
  const RE = /^([-+−]?\s?R\$\s?[\d.]+),(\d{2})$/;
  function apagarCentavos(raiz) {
    (raiz || document).querySelectorAll("strong.num, .hero-value, .ca-card strong, .faixa strong, .big-num").forEach((el) => {
      if (el.childElementCount) return;
      const m = RE.exec(el.textContent.trim());
      if (!m || parseFloat(getComputedStyle(el).fontSize) < 20) return;
      el.innerHTML = `${m[1]}<i class="cent">,${m[2]}</i>`;
    });
  }
  window.UI.apagarCentavos = apagarCentavos;
  let t = null;
  const iniciar = () => {
    apagarCentavos();
    const alvo = document.querySelector(".main-wrap");
    if (alvo) new MutationObserver(() => { clearTimeout(t); t = setTimeout(() => apagarCentavos(alvo), 200); }).observe(alvo, { childList: true, subtree: true, characterData: true });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
  else iniciar();
})();
