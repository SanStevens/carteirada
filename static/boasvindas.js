/* Primeiros passos: aparece uma vez, na primeira abertura. Travado até o fim (sem fechar no X nem no Esc);
   depois dá para rever em Conexões, também sem atalho de saída: quem abre passa por todos os passos.
   Ordem: abertura → o que ele faz (cenas vivas) → pedágio (só o seguir) → como começar → a bolsa (a tela da sincronia). */
(function () {
  const CHAVE = "carteirada_primeiros_passos";
  const e = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pega = async (u) => { try { return await (await fetch(u, { cache: "no-store" })).json(); } catch (_) { return {}; } };
  const manda = async (u, corpo) => { try { return await (await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) })).json(); } catch (_) { return {}; } };
  const reduzir = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const dorme = (ms) => new Promise((r) => setTimeout(r, reduzir ? 0 : ms));
  const inteiro = (n) => Number(n || 0).toLocaleString("pt-BR");
  const MARCA = (n = 40) => `<svg viewBox="0 0 32 32" width="${n}" height="${n}" aria-hidden="true"><path d="M2 5L11 10L16 6L21 10L30 5L26 21L16 30L6 21ZM7 11L9 19L14 23L12 15ZM25 11L20 15L18 23L23 19Z" fill="currentColor" fill-rule="evenodd"/></svg>`;
  const XLOGO = (n) => `<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24h-6.657l-5.214-6.817-5.966 6.817H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231 5.45-6.231Zm-1.161 17.52h1.833L7.084 4.126H5.117L17.083 19.77Z"/></svg>`;
  const CERTO = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.500 4.500L19 7.500"/></svg>';
  const SETA = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8"/></svg>';
  const ICONE = {
    extrato: '<path d="M7 3h7l5 5v13H7ZM14 3v5h5M10 13h6M10 17h6"/>',
    mao: '<path d="M4 20l1-4L16 5l3 3L8 19ZM14 7l3 3"/>',
    olhar: '<path d="M2 12s3.600-6.500 10-6.500S22 12 22 12s-3.600 6.500-10 6.500S2 12 2 12Z"/><circle cx="12" cy="12" r="2.800"/>',
  };
  const icone = (id) => `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONE[id]}</svg>`;
  /* A catraca: três braços que giram um terço de volta quando o pedágio é pago; a luz passa de vermelha a verde. */
  const CATRACA = `<svg viewBox="0 0 168 172" width="168" height="172" aria-hidden="true">
      <rect x="6" y="158" width="156" height="6" rx="3" class="cat-chao"/>
      <rect x="20" y="36" width="64" height="124" rx="14" class="cat-corpo"/>
      <circle cx="38" cy="56" r="7" class="cat-luz"/>
      <g class="cat-bracos"><path d="M84 98H142M84 98L55 47.800M84 98L55 148.200"/></g>
      <circle cx="84" cy="98" r="13" class="cat-eixo"/>
    </svg>`;
  const COMECOS = [
    ["extrato", "Trazer meu extrato da B3", "O arquivo de movimentação da Área do Investidor. A carteira, os proventos e o imposto saem dele."],
    ["mao", "Lançar na mão", "Você digita o que tem, um ativo por vez. Dá para trazer o extrato depois."],
    ["olhar", "Só olhar por enquanto", "Entra com uma carteira de exemplo para conhecer as telas."],
  ];
  /* As cenas do passo "o que ele faz": [id, título, uma linha, tempo em cena]. */
  const TOUR = [
    ["zap", "Anota pelo WhatsApp", "Mande a compra por mensagem e a carteira se atualiza sozinha.", 12500],
    ["aviso", "Avisa do dividendo antes", "Data-com, valor por ação e quanto cai na conta, já sem o imposto.", 7500],
    ["bolsa", "A bolsa inteira aqui dentro", "Todos os pregões desde 1986 no seu computador: abre rápido e funciona sem internet.", 7500],
    ["metodos", "As contas dos grandes", "Barsi, Graham e Bazin: o método de cada um aplicado na bolsa inteira.", 7500],
    ["ia", "IA que analisa com você", "Ligue a que você já usa. Ela analisa junto; quem decide é você.", 7500],
  ];
  const SO_CODIGOS = ["PETR4", "VALE3", "ITUB4", "BBDC4", "WEGE3", "BBAS3", "ABEV3", "ITSA4", "B3SA3", "TAEE11", "EGIE3", "HGLG11", "MXRF11", "BOVA11", "SUZB3", "RADL3", "PRIO3", "CMIG4", "VIVT3", "KLBN11", "SANB11", "CPLE6", "BBSE3", "KNRI11"];
  const PD_INTRO = "Sem plano pago e sem anúncio. Em troca eu só peço um follow: é de graça para você e ajuda o próximo projeto a nascer.";
  let S = null, FIXO = null, ficha = 0;

  /* ------------------------------------------------------------ pedágio (tela fixa, na catraca do menu) */
  function grade(P, pago) {
    const pix = P.pix || {}, vit = P.vitrines || [];
    const cafe = pix.chave ? `<div class="pd-cafe">
        ${pix.copia_e_cola ? `<span class="pd-qr"><img src="/pedagio-pix.svg" width="132" height="132" alt="QR Code do Pix para apoiar o projeto"></span>` : ""}
        <div class="pd-cafe-texto">
          <p class="pd-cafe-tag">Opcional · sem compromisso</p>
          <h2>Te ajudou? Me paga um café.</h2>
          <p>Tudo aqui continua de graça. Se o Carteirada te poupou tempo e você quiser dar uma força, manda um Pix de qualquer valor.</p>
          <div class="pd-cafe-acoes">${pix.copia_e_cola ? `<button type="button" class="pd-btn-pix" data-pd="copiar-br">Copiar Pix copia e cola</button>` : ""}<button type="button" class="pd-btn-chave" data-pd="copiar-chave">Copiar chave</button></div>
          <p class="pd-chave">chave aleatória: ${e(pix.chave)}</p>
        </div></div>` : "";
    return `<div class="pd-grade${cafe ? "" : " sem-cafe"}">${cafe}
      <div class="pd-lado">
        <div class="bv-cartao">
          <div class="bv-cartao-topo"><span class="bv-x">${XLOGO(20)}</span><div><h2>É no X que eu solto os projetos</h2><p>Cada sistema novo sai lá primeiro. Abre numa nova aba; o app não confere o follow, fica na sua mão.</p></div></div>
          <a class="bv-seguir" data-pd="seguir" href="https://x.com/intent/follow?screen_name=${encodeURIComponent(P.x)}" target="_blank" rel="noopener">${XLOGO(16)}<span>${pago ? "Abrir o X de novo" : "Seguir @" + e(P.x)}</span></a>
          <p class="bv-pago" ${pago ? "" : "hidden"}>${CERTO}Valeu! Pedágio pago.</p>
        </div>
        ${vit.map((v) => `<div class="bv-cartao pd-vitrine"><div><h2>${e(v.titulo)}</h2>${v.frase ? `<p>${e(v.frase)}</p>` : ""}</div>
          <a class="pill-btn" href="${e(v.url)}" target="_blank" rel="noopener">${e(v.botao || "Abrir")}${SETA}</a></div>`).join("")}
      </div></div>`;
  }

  async function copiar(texto, botao) {
    let ok = false;
    try { await navigator.clipboard.writeText(texto); ok = true; } catch (_) {
      const t = document.createElement("textarea");      // fora de localhost o navegador bloqueia a área de transferência
      t.value = texto; t.style.cssText = "position:fixed;opacity:0";
      document.body.appendChild(t); t.select();
      try { ok = document.execCommand("copy"); } catch (_e) {}
      t.remove();
    }
    const antes = botao.dataset.rotulo || (botao.dataset.rotulo = botao.textContent);
    botao.textContent = ok ? "Copiado!" : "Não deu para copiar";
    setTimeout(() => { botao.textContent = antes; }, 2000);
  }

  async function pintarFixo() {
    const box = document.getElementById("pd-tela");
    if (!box) return;
    FIXO = await pega("/api/onboarding");
    if (!FIXO.x) { box.innerHTML = `<div class="card"><p class="muted">O pedágio não está configurado. Preencha o bloco PEDAGIO no começo do app.py.</p></div>`; return; }
    box.innerHTML = `<div class="card pd-heroi"><span class="bv-catraca pequena${FIXO.pedagio ? " paga" : ""}">${CATRACA}</span>
        <h2 class="pd-titulo">O Carteirada é de graça. <span>O pedágio é seguir quem fez.</span></h2>
        <p class="bv-texto">${PD_INTRO}</p>
        ${FIXO.korely ? `<a class="pill-btn pd-korely" href="${e(FIXO.korely)}" target="_blank" rel="noopener">Ver o que eu vendo na Korely${SETA}</a>` : ""}</div>
      ${grade(FIXO, !!FIXO.pedagio)}`;
  }
  window.addEventListener("carteirada:aba", (ev) => { if (ev.detail === "pedagio") pintarFixo(); });
  document.addEventListener("click", async (ev) => {
    const a = ev.target.closest("[data-pd]");
    if (!a || !FIXO) return;
    const q = a.dataset.pd;
    if (q === "copiar-br") return copiar((FIXO.pix || {}).copia_e_cola || "", a);
    if (q === "copiar-chave") return copiar((FIXO.pix || {}).chave || "", a);
    if (q === "seguir") {                                 // abrir o X já conta como pedágio pago
      await manda("/api/onboarding", { pedagio: true });
      FIXO.pedagio = true;
      a.querySelector("span").textContent = "Abrir o X de novo";
      const ok = a.parentElement.querySelector(".bv-pago");
      if (ok) ok.hidden = false;
      document.querySelector("#pd-tela .bv-catraca")?.classList.add("paga");
    }
  });

  // Enquanto não se sabe se os primeiros passos já foram feitos, o letreiro do download da bolsa espera.
  if (!localStorage.getItem(CHAVE)) document.body.classList.add("bv-aberto");

  /* ------------------------------------------------------------ o fundo: cotações passando, como num terminal */
  function linhasDoFundo() {
    const vistos = new Set(), reais = [];
    document.querySelectorAll("#fita .fita-item").forEach((b) => {
      const t = b.querySelector("b")?.textContent.trim();
      if (!t || vistos.has(t)) return;
      vistos.add(t);
      reais.push({ t, px: b.querySelector(".fita-px")?.textContent.trim() || "", v: b.querySelector(".fita-var")?.textContent.trim() || "", c: b.classList.contains("pos") ? "pos" : b.classList.contains("neg") ? "neg" : "" });
    });
    const resto = SO_CODIGOS.filter((t) => !vistos.has(t)).map((t) => ({ t }));
    const todos = [];                                      // intercala cotação de verdade com código sem número: nada inventado
    for (let i = 0; i < Math.max(reais.length, resto.length); i++) { if (reais[i]) todos.push(reais[i]); if (resto[i]) todos.push(resto[i]); }
    return { todos, reais: reais.length };
  }
  function pintarFundo() {
    const f = document.querySelector("#bv .bv-fundo");
    if (!f) return;
    const { todos, reais } = linhasDoFundo();
    if (f.dataset.reais === String(reais)) return;
    f.dataset.reais = String(reais);
    const item = (x) => `<span class="${x.c || ""}"><b>${e(x.t)}</b>${x.px ? `<i>${e(x.px)}</i><em>${e(x.v)}</em>` : ""}</span>`;
    f.innerHTML = Array.from({ length: 9 }, (_, n) => {
      const giro = todos.slice((n * 5) % todos.length).concat(todos.slice(0, (n * 5) % todos.length));
      const meio = giro.map(item).join("");
      return `<div class="bv-fita${n % 2 ? " volta" : ""}" style="--t:${70 + ((n * 17) % 50)}s"><div>${meio}${meio}</div></div>`;
    }).join("");
  }

  /* ------------------------------------------------------------ as cenas do passo "o que ele faz" */
  function hojeBr() { return new Date().toLocaleDateString("pt-BR"); }
  function molduraDaCena(id) {
    if (id === "zap") return `<div class="bv-zap"><div class="bv-zap-topo"><span class="bv-zap-foto">${MARCA(20)}</span><div><b>Carteirada</b><small>o robô da sua carteira, no seu WhatsApp</small></div></div><div class="bv-zap-corpo" id="bv-zap" aria-live="polite"></div></div>`;
    if (id === "aviso") return `<div class="bv-avisos" id="bv-avisos" aria-live="polite"></div><p class="bv-cena-pe">Chega no WhatsApp, no e-mail e no próprio app.</p>`;
    if (id === "bolsa") return `<div class="bv-anos"><b class="bv-ano" id="bv-ano">1986</b><div class="bv-anos-barras" id="bv-anos-barras"></div><p class="bv-cena-pe" id="bv-anos-pe"></p></div>`;
    if (id === "metodos") return `<div class="bv-metodos">
        <div><b>Barsi</b><span>Renda que cresce</span><code>empresa que paga todo ano, reinvestindo o que recebe</code></div>
        <div><b>Graham</b><span>Preço justo</span><code>√ (22,5 × lucro por ação × patrimônio por ação)</code></div>
        <div><b>Bazin</b><span>Preço-teto</span><code>dividendo por ação ÷ 6%</code></div>
      </div><p class="bv-cena-pe">O nome é crédito ao método. A conta roda com os números públicos da empresa.</p>`;
    return `<div class="bv-ias" id="bv-ias"></div><p class="bv-ia-regra">Ela analisa junto. <b>Não recomenda compra nem venda.</b></p><p class="bv-cena-pe">Os seus robôs também entram, por API ou MCP.</p>`;
  }
  async function tocar(id) {
    const t = ++ficha, vivo = () => t === ficha && !!document.getElementById("bv-cena");
    if (id === "zap") {
      const corpo = document.getElementById("bv-zap");
      const falas = [
        ["eu", "comprei 100 PETR4 a 38,50"],
        ["robo", `Anotado. Compra de 100 PETR4 a R$ 38,50 em ${hojeBr()} (total R$ 3.850,00). Agora você tem 300 PETR4 a preço médio R$ 36,90.\nPara apagar, responda DESFAZER.`],
        ["eu", "cotação ITUB4"],
        ["robo", "ITUB4 (Itau Unibanco Holding SA Pfd): R$ 38,39, +0,21% no dia."],
      ];
      await dorme(500);
      for (const [quem, texto] of falas) {
        if (!vivo()) return;
        if (quem === "robo") {
          corpo.insertAdjacentHTML("beforeend", `<div class="bv-balao robo digitando"><i></i><i></i><i></i></div>`);
          await dorme(1300);
          if (!vivo()) return;
          corpo.lastElementChild.remove();
        }
        corpo.insertAdjacentHTML("beforeend", `<div class="bv-balao ${quem}">${e(texto).replace(/\n/g, "<br>")}</div>`);
        corpo.scrollTop = corpo.scrollHeight;
        await dorme(quem === "eu" ? 900 : 2200);
      }
    } else if (id === "aviso") {
      const caixa = document.getElementById("bv-avisos");
      const avisos = [
        ["Provento anunciado: PETR4 (JCP)", "JCP de R$ 0,4716 por ação. Você tem 100 hoje: R$ 47,16 sem imposto, R$ 40,09 na conta. Data-com 21/08/2026, pagamento 21/12/2026."],
        ["Data-Com próxima em PETR4 (21/08/2026)", ""],
        ["Pagamento próximo em PETR4 (21/12/2026)", ""],
      ];
      await dorme(400);
      for (const [titulo, texto] of avisos) {
        if (!vivo()) return;
        caixa.insertAdjacentHTML("beforeend", `<div class="bv-aviso"><span class="bv-zap-foto">${MARCA(16)}</span><div><b>${e(titulo)}</b>${texto ? `<p>${e(texto)}</p>` : ""}</div></div>`);
        await dorme(1500);
      }
    } else if (id === "bolsa") {
      const s = S.sync || {}, anos = (s.anos || []).filter((a) => a.status === "ok" || a.status === "reprocessar");
      const hoje = new Date().getFullYear(), porAno = Object.fromEntries(anos.map((a) => [a.ano, a.ativos || 0])), max = Math.max(1, ...Object.values(porAno));
      const caixa = document.getElementById("bv-anos-barras"), pe = document.getElementById("bv-anos-pe"), visor = document.getElementById("bv-ano");
      caixa.innerHTML = Array.from({ length: hoje - 1986 + 1 }, (_, n) => `<i style="--h:${porAno[1986 + n] ? Math.max(6, Math.round((porAno[1986 + n] / max) * 100)) : 6}%" class="${porAno[1986 + n] ? "tem" : ""}"></i>`).join("");
      pe.textContent = anos.length ? `${inteiro(s.pregoes_registrados)} registros de pregão · ${inteiro(s.ativos)} ativos já negociados` : "O download começa sozinho assim que você entrar: os anos mais recentes chegam primeiro.";
      const barras = [...caixa.children];
      await dorme(300);
      for (let n = 0; n < barras.length; n++) {
        if (!vivo()) return;
        barras[n].classList.add("subiu");
        visor.textContent = 1986 + n;
        await dorme(70);
      }
    } else if (id === "ia") {
      const caixa = document.getElementById("bv-ias");
      const nomes = (S.ias && S.ias.length ? S.ias : ["Ollama", "LM Studio", "ChatGPT (OpenAI)", "Claude (Anthropic)", "Gemini (Google)", "Grok (xAI)", "DeepSeek", "Groq", "OpenRouter"]).filter((n) => n !== "Outro");
      await dorme(300);
      for (const n of nomes) {
        if (!vivo()) return;
        caixa.insertAdjacentHTML("beforeend", `<span>${e(n)}</span>`);
        await dorme(240);
      }
    }
  }
  function cena(id) {
    S.cena = id;
    const dados = TOUR.find((x) => x[0] === id);
    document.querySelectorAll("#bv [data-bv-cena]").forEach((b) => {
      const sim = b.dataset.bvCena === id;
      b.classList.toggle("active", sim);
      b.setAttribute("aria-selected", sim ? "true" : "false");
      const p = b.querySelector(".bv-tour-prog");
      p.classList.remove("corre"); void p.offsetWidth;
      if (sim) p.classList.add("corre");
    });
    const palco = document.getElementById("bv-cena");
    palco.className = "bv-tour-palco cena-" + id;
    palco.innerHTML = molduraDaCena(id);
    palco.style.setProperty("--t", dados[3] + "ms");
    tocar(id);
  }

  /* ------------------------------------------------------------ os passos */
  function passos() {
    if (S.soPedagio) return ["pedagio"];
    return ["abertura", "tour", ...(S.x && !S.pedagioPago ? ["pedagio"] : []), "comeco", "bolsa"];
  }

  function tela(p) {
    if (p === "abertura") {
      const b = S.bolsa || {};
      const fatos = [[b.anos_total || 41, "anos de pregões da B3"], b.ativos ? [b.ativos, "ativos já negociados"] : [10, "IAs que dá para ligar"]];
      return `
      <span class="bv-marca">${MARCA()}</span>
      <h1 id="bv-titulo" class="bv-abre">${"Sua carteira e a bolsa inteira, no seu computador".split(" ").map((w, n) => `<span style="--n:${n}">${w}</span>`).join(" ")}</h1>
      <p class="bv-texto">De graça, de código aberto, e os seus dados ficam neste computador.</p>
      <div class="bv-fatos">${fatos.map(([n, t]) => `<div><b data-conta="${n}">${inteiro(n)}</b><span>${t}</span></div>`).join("")}<div><b>R$ 0</b><span>sem plano, sem anúncio</span></div></div>
      <div class="bv-acoes"><button type="button" class="pill-btn pill-orange bv-grande" data-bv="avancar">Começar</button></div>
      <p class="bv-legal">Ao começar você concorda com os <button type="button" data-bv="legal" data-doc="termos">Termos de uso</button> e a <span><button type="button" data-bv="legal" data-doc="privacidade">Política de privacidade</button>.</span><br>Ferramenta de análise: não é recomendação de investimento.</p>`;
    }
    if (p === "tour") return `
      <h1 id="bv-titulo">O que ele faz por você</h1>
      <div class="bv-tour">
        <div class="bv-tour-lista" role="tablist" aria-label="O que o Carteirada faz">${TOUR.map(([id, t, d, ms]) => `
          <button type="button" role="tab" aria-selected="false" data-bv-cena="${id}"><b>${t}</b><span>${d}</span><i class="bv-tour-prog" style="--t:${ms}ms"></i></button>`).join("")}</div>
        <div class="bv-tour-palco" id="bv-cena" role="tabpanel"></div>
      </div>
      <div class="bv-pe"><div class="bv-acoes"><button type="button" class="pill-btn pill-orange bv-grande" data-bv="avancar">Continuar</button></div>
        <p class="bv-nota">As mensagens são exemplos, no formato que o app responde de verdade.</p></div>`;
    if (p === "pedagio") return `
      <span class="bv-catraca${S.abriuX ? " paga" : ""}">${CATRACA}</span>
      <h1 id="bv-titulo" class="pd-titulo">O Carteirada é de graça. <span>O pedágio é seguir quem fez.</span></h1>
      <p class="bv-texto">Sem plano pago e sem anúncio. É no X que eu solto cada projeto novo: um follow paga a passagem.</p>
      <a class="bv-seguir bv-seguir-solto" data-bv="seguir" href="https://x.com/intent/follow?screen_name=${encodeURIComponent(S.x)}" target="_blank" rel="noopener">${XLOGO(16)}<span>${S.abriuX ? "Abrir o X de novo" : "Seguir @" + e(S.x)}</span></a>
      <p class="bv-pago" ${S.abriuX ? "" : "hidden"}>${CERTO}Valeu! Pedágio pago.</p>
      <div class="bv-acoes"><button type="button" class="pill-btn pill-orange bv-grande" data-bv="segui" ${S.abriuX ? "" : "disabled"}>Já segui, continuar</button></div>
      <p class="bv-nota" ${S.abriuX ? "hidden" : ""}>Abre o X numa nova aba. O app não confere o follow: fica na sua mão.</p>`;
    if (p === "comeco") return `
      <h1 id="bv-titulo">Como você quer começar?</h1>
      <div class="bv-escolhas" role="radiogroup" aria-labelledby="bv-titulo">${COMECOS.map(([id, t, d]) => `
        <button type="button" role="radio" aria-checked="${S.comeco === id}" class="${S.comeco === id ? "active" : ""}" data-bv-comeco="${id}"><span class="bv-escolha-ic">${icone(id)}</span><span class="bv-escolha-tx"><b>${t}</b><span>${d}</span></span></button>`).join("")}</div>
      <div class="bv-acoes"><button type="button" class="pill-btn pill-orange bv-grande" data-bv="avancar" ${S.comeco ? "" : "disabled"}>Continuar</button></div>`;
    return "";                                    // "bolsa": quem ocupa a tela é a sincronia (sincronia.js), em modo entrada
  }

  function contarFatos(palco) {
    if (reduzir) return;
    palco.querySelectorAll("[data-conta]").forEach((el) => {
      const v = Number(el.dataset.conta), t0 = performance.now() + 500;
      el.textContent = "0";
      const anda = (t) => {
        const f = Math.max(0, Math.min(1, (t - t0) / 1400)), suave = 1 - Math.pow(1 - f, 3);
        el.textContent = inteiro(Math.round(v * suave));
        if (f < 1 && el.isConnected) requestAnimationFrame(anda);
      };
      requestAnimationFrame(anda);
    });
  }

  function pintar(direcao) {
    const ov = document.getElementById("bv"), lista = passos(), p = lista[S.i];
    ficha++;                                      // qualquer cena em andamento para aqui
    ov.querySelector(".bv-passos").innerHTML = lista.map((_, n) => `<i class="${n < S.i ? "feito" : n === S.i ? "agora" : ""}"></i>`).join("");
    ov.querySelector(".bv-voltar").hidden = S.i === 0;
    ov.dataset.passo = p;
    ov.classList.toggle("bv-so-um", lista.length === 1);
    const palco = ov.querySelector(".bv-tela");
    palco.classList.remove("entra", "volta");
    palco.classList.toggle("larga", p === "tour");
    const naBolsa = p === "bolsa" && !!window.SincroniaBolsa;
    document.body.classList.toggle("bv-sinc", naBolsa);
    if (naBolsa) {
      palco.innerHTML = "";
      window.SincroniaBolsa.entrada({ rotulo: "Entrar no Carteirada", aoEntrar: entrar });
      return;
    }
    window.SincroniaBolsa?.sairEntrada({ esconder: true });
    palco.innerHTML = p === "bolsa" ? `<h1 id="bv-titulo">Tudo pronto</h1><div class="bv-acoes"><button type="button" class="pill-btn pill-orange bv-grande" data-bv="entrar">${"Entrar no Carteirada"}</button></div>` : tela(p);
    if (direcao !== "fica") { void palco.offsetWidth; palco.classList.add(direcao === "volta" ? "volta" : "entra"); }   // reinicia a animação de entrada
    if (p === "abertura" && direcao !== "fica") contarFatos(palco);
    if (p === "tour") cena(S.cena || TOUR[0][0]);
    if (direcao !== "fica") (palco.querySelector(".pill-orange:not([disabled])") || palco.querySelector(".bv-seguir") || palco.querySelector("button, a"))?.focus({ preventScroll: true });
    ov.scrollTop = 0;
  }

  function montar() {
    document.getElementById("bv")?.remove();
    const ov = document.createElement("div");
    ov.id = "bv";
    ov.className = "bv";
    ov.setAttribute("role", "dialog");
    ov.setAttribute("aria-modal", "true");
    ov.setAttribute("aria-labelledby", "bv-titulo");
    ov.innerHTML = `<div class="bv-fundo" aria-hidden="true"></div>
      <div class="bv-topo"><span class="bv-lado"><button type="button" class="link-btn bv-voltar" data-bv="voltar" hidden>Voltar</button></span><div class="bv-passos" aria-hidden="true"></div>
        <span class="bv-lado bv-lado-fim"></span></div>
      <div class="bv-palco"><div class="bv-tela"></div></div>`;
    document.body.appendChild(ov);
    document.body.classList.add("bv-aberto");
    const casca = document.getElementById("app-shell");
    if (casca) casca.inert = true;
    ov.addEventListener("click", aoClicar);
    ov.addEventListener("animationend", (ev) => {           // a barrinha da cena chegou ao fim: passa para a próxima
      if (!ev.target.classList.contains("bv-tour-prog") || !ev.target.classList.contains("corre")) return;
      const n = TOUR.findIndex((x) => x[0] === S.cena);
      cena(TOUR[(n + 1) % TOUR.length][0]);
    });
    ov.addEventListener("keydown", (ev) => {
      if (ev.key !== "Tab") return;               // o foco não escapa para a tela de trás
      const f = [...ov.querySelectorAll("button:not([disabled]):not([hidden]), a[href]")].filter((x) => x.offsetParent);
      if (!f.length) return;
      const a = document.activeElement, pri = f[0], ult = f[f.length - 1];
      if (ev.shiftKey && a === pri) { ev.preventDefault(); ult.focus(); }
      else if (!ev.shiftKey && a === ult) { ev.preventDefault(); pri.focus(); }
    });
    pintarFundo();
    [1500, 4000, 9000].forEach((ms) => setTimeout(pintarFundo, ms));   // a fita de cima pode chegar depois: troca os códigos por cotações de verdade
    pintar();
  }

  function fechar() {
    ficha++;
    window.SincroniaBolsa?.sairEntrada({ esconder: true });
    const ov = document.getElementById("bv");
    const casca = document.getElementById("app-shell");
    if (casca) casca.inert = false;
    document.body.classList.remove("bv-aberto", "bv-sinc");
    if (!ov) return;
    ov.classList.add("sai");
    setTimeout(() => ov.remove(), 320);
  }

  async function entrar() {
    if (!S.rever) { await manda("/api/onboarding", { feito: true }); localStorage.setItem(CHAVE, "1"); }
    fechar();
    if (S.rever) return;
    if (S.comeco === "extrato") { window.irParaAba?.("lancamentos"); setTimeout(() => document.getElementById("mov-b3-arquivo")?.closest("label, .card, form")?.scrollIntoView({ block: "center", behavior: "smooth" }), 400); }
    else if (S.comeco === "mao") document.getElementById("btn-quick-add")?.click();
  }

  async function aoClicar(ev) {
    const c = ev.target.closest("[data-bv-comeco]"), k = ev.target.closest("[data-bv-cena]"), a = ev.target.closest("[data-bv]");
    if (c) { S.comeco = c.dataset.bvComeco; pintar("fica"); document.querySelector(`#bv [data-bv-comeco="${S.comeco}"]`)?.focus({ preventScroll: true }); return; }
    if (k) return cena(k.dataset.bvCena);
    if (!a) return;
    const q = a.dataset.bv;
    if (q === "seguir") {                         // o link abre o X em outra aba; aqui a catraca gira e libera o botão seguinte
      S.abriuX = true;
      const b = document.querySelector('#bv [data-bv="segui"]'), n = document.querySelector("#bv .bv-nota"), ok = document.querySelector("#bv .bv-pago");
      if (b) b.disabled = false;
      if (n) n.hidden = true;
      if (ok) ok.hidden = false;
      document.querySelector("#bv .bv-catraca")?.classList.add("paga");
      a.querySelector("span").textContent = "Abrir o X de novo";
      return;
    }
    if (q === "voltar") { S.i = Math.max(0, S.i - 1); return pintar("volta"); }
    if (q === "segui") {
      const i = S.i;
      if (!S.rever) await manda("/api/onboarding", { pedagio: true });
      if (S.soPedagio) return fechar();
      S.pedagioPago = true;                       // o passo some da lista: o seguinte passa a ocupar este lugar
      S.i = i;
      return pintar();
    }
    if (q === "legal") return window.abrirLegal?.(a.dataset.doc);
    if (q === "avancar") {
      if (passos()[S.i] === "abertura" && !S.rever) manda("/api/onboarding", { termos: true });   // fica a data em que passou pelos termos
      S.i = Math.min(passos().length - 1, S.i + 1); return pintar();
    }
    if (q === "entrar") return entrar();
  }

  async function abrir(op = {}) {
    const d = op.dados || await pega("/api/onboarding");
    S = { i: 0, rever: !!op.rever, x: op.x !== undefined ? op.x : (d.x || ""), pedagioPago: op.rever ? false : !!d.pedagio, abriuX: false, comeco: "", cena: "", bolsa: d.bolsa || {}, soPedagio: !!op.soPedagio, sync: null, ias: null };
    pega("/api/bolsa/sync").then((s) => { if (S) S.sync = s; });                                   // as barras de cada ano, para a cena da bolsa
    pega("/api/ia/provedores").then((r) => { if (S) S.ias = (r.provedores || []).map((x) => x.nome); });
    montar();
  }

  async function iniciar() {
    // Quem diz se já foi feito é o servidor, não o navegador: a marca local só evita piscar o letreiro da bolsa.
    const d = await pega("/api/onboarding");
    if (d.ok && !d.feito) return abrir({ dados: d });
    if (d.ok && d.x && !d.pedagio) return abrir({ dados: d, soPedagio: true });   // já usava o app antes de existir o pedágio
    if (d.feito) localStorage.setItem(CHAVE, "1");
    document.body.classList.remove("bv-aberto");
  }

  window.BoasVindas = { abrir, pintarFixo };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
  else iniciar();
})();
