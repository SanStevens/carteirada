/* Panteão: a biblioteca de estratégias como galeria. Cada carta faz uma pergunta e leva direto à conta.
   Arte: estátuas alegóricas (sem rosto de pessoa real); o nome do investidor aparece como crédito do método. */
(function () {
  const CARTAS = [
 {
  "id": "value_graham",
  "grupo": "Valor",
  "titulo": "Benjamin Graham",
  "pergunta": "Qual é a margem entre o preço e o valor estimado?",
  "acao": "Calcular margem",
  "extra": false
 },
 {
  "id": "quality_buffett",
  "grupo": "Qualidade",
  "titulo": "Warren Buffett",
  "pergunta": "Se as vendas pararem de crescer, ainda sobra caixa?",
  "acao": "Analisar caixa",
  "extra": false
 },
 {
  "id": "growth_lynch",
  "grupo": "Crescimento",
  "titulo": "Peter Lynch",
  "pergunta": "O crescimento do lucro justifica o preço?",
  "acao": "Comparar crescimento",
  "extra": false
 },
 {
  "id": "dividend_bazin",
  "grupo": "Preço-teto",
  "titulo": "Décio Bazin",
  "pergunta": "Qual preço corresponde a uma renda anual de 6%?",
  "acao": "Calcular preço-teto",
  "extra": false
 },
 {
  "id": "acumulacao_barsi",
  "grupo": "Dividendos",
  "titulo": "Luiz Barsi",
  "pergunta": "Quanto da renda se repete ano após ano?",
  "acao": "Ver proventos",
  "extra": false
 },
 {
  "id": "magic_formula",
  "grupo": "Fórmula mágica",
  "titulo": "Joel Greenblatt",
  "pergunta": "Quais empresas combinam retorno alto e preço baixo?",
  "acao": "Cruzar rankings",
  "extra": false
 },
 {
  "id": "all_weather",
  "grupo": "All Weather",
  "titulo": "Ray Dalio",
  "pergunta": "Se a inflação disparar, que parte da carteira resiste?",
  "acao": "Simular cenário",
  "extra": false
 },
 {
  "id": "permanent_portfolio",
  "grupo": "Carteira permanente",
  "titulo": "Harry Browne",
  "pergunta": "Quanto cada classe se afastou dos 25% iniciais?",
  "acao": "Conferir pesos",
  "extra": false
 },
 {
  "id": "barbell_taleb",
  "grupo": "Estratégia barbell",
  "titulo": "Nassim Taleb",
  "pergunta": "Quanto está em risco se a aposta der errado?",
  "acao": "Medir exposição",
  "extra": false
 },
 {
  "id": "buy_and_hold",
  "grupo": "Longo prazo",
  "titulo": "Buy and Hold",
  "pergunta": "O que mudou no negócio desde o primeiro aporte?",
  "acao": "Revisar fundamentos",
  "extra": false
 },
 {
  "id": "momentum",
  "grupo": "Força relativa",
  "titulo": "Jegadeesh e Titman",
  "pergunta": "Quem lidera a alta quando excluímos o último mês?",
  "acao": "Medir força relativa",
  "extra": false
 },
 {
  "id": "contrarian",
  "grupo": "Contrarian",
  "titulo": "Dreman e Burry",
  "pergunta": "O mercado exagerou ou o negócio perdeu força?",
  "acao": "Investigar a queda",
  "extra": false
 },
 {
  "id": "small_caps",
  "grupo": "Small caps",
  "titulo": "Fama e French",
  "pergunta": "Quanto a carteira depende das empresas menores?",
  "acao": "Ver exposição",
  "extra": false
 },
 {
  "id": "deep_value",
  "grupo": "Valor de liquidação",
  "titulo": "Graham e Schloss",
  "pergunta": "O ativo circulante cobre as dívidas e o valor de mercado?",
  "acao": "Calcular NCAV",
  "extra": false
 },
 {
  "id": "dividend_growth",
  "grupo": "Renda crescente",
  "titulo": "Dividend Growth",
  "pergunta": "Os dividendos por ação cresceram acima da inflação?",
  "acao": "Medir ganho real",
  "extra": false
 },
 {
  "id": "risk_parity",
  "grupo": "Paridade de risco",
  "titulo": "Risk Parity",
  "pergunta": "Qual posição mais pesa no risco da carteira?",
  "acao": "Ver contribuições",
  "extra": false
 },
 {
  "id": "min_variance",
  "grupo": "Variância mínima",
  "titulo": "Harry Markowitz",
  "pergunta": "Quais ativos oscilam menos quando combinados?",
  "acao": "Comparar carteiras",
  "extra": false
 },
 {
  "id": "equal_weight",
  "grupo": "Pesos iguais",
  "titulo": "DeMiguel, Garlappi e Uppal",
  "pergunta": "E se cada posição recebesse a mesma fatia do capital?",
  "acao": "Simular pesos iguais",
  "extra": false
 },
 {
  "id": "factor_investing",
  "grupo": "Fatores de retorno",
  "titulo": "Fama, French e Carhart",
  "pergunta": "Tamanho, valor ou tendência. O que explica o retorno?",
  "acao": "Explorar fatores",
  "extra": false
 },
 {
  "id": "dca",
  "grupo": "Aportes periódicos",
  "titulo": "Benjamin Graham",
  "pergunta": "Quantas ações o mesmo aporte compraria a cada mês?",
  "acao": "Simular aportes",
  "extra": false
 },
 {
  "id": "carteira_60_40",
  "grupo": "Alocação clássica",
  "titulo": "Carteira 60/40",
  "pergunta": "Como ações e renda fixa se comportaram juntas na crise?",
  "acao": "Simular crise",
  "extra": false
 },
 {
  "id": "dogs_of_the_dow",
  "grupo": "Dogs of the Dow",
  "titulo": "Michael O’Higgins",
  "pergunta": "O rendimento subiu por causa do dividendo ou da queda do preço?",
  "acao": "Revisar rendimentos",
  "extra": false
 },
 {
  "id": "can_slim",
  "grupo": "CAN SLIM",
  "titulo": "William O’Neil",
  "pergunta": "O lucro acelera junto com o preço e o volume?",
  "acao": "Cruzar indicadores",
  "extra": false
 },
 {
  "id": "coffee_can",
  "grupo": "Coffee Can",
  "titulo": "Robert Kirby",
  "pergunta": "O que teria acontecido se você mantivesse as posições por dez anos?",
  "acao": "Simular dez anos",
  "extra": false
 },
 {
  "id": "extra_munger",
  "grupo": "Modelos mentais",
  "titulo": "Charlie Munger",
  "pergunta": "O que precisaria dar errado para invalidar sua tese?",
  "acao": "Revisar riscos",
  "extra": true
 },
 {
  "id": "extra_burry",
  "grupo": "Análise contrária",
  "titulo": "Michael Burry",
  "pergunta": "Qual risco pode estar escondido no balanço?",
  "acao": "Examinar dívidas",
  "extra": true
 },
 {
  "id": "extra_dreman",
  "grupo": "Expectativas",
  "titulo": "David Dreman",
  "pergunta": "O pessimismo já aparece nos múltiplos da empresa?",
  "acao": "Comparar múltiplos",
  "extra": true
 }
];
  // as três extras não têm cálculo próprio: levam à aba do ativo que responde a pergunta
  const EXTRAS = { extra_munger: "crises", extra_burry: "resultados", extra_dreman: "indicadores" };
  const e = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  let FILTRO = "todas";
  const FAMILIAS = [["todas", "Todas"], ["valor", "Valor e qualidade"], ["renda", "Dividendos"], ["alocacao", "Alocação e risco"], ["tendencia", "Tendência e fatores"], ["extra", "Extras"]];
  const FAM = {
    value_graham: "valor", quality_buffett: "valor", growth_lynch: "valor", magic_formula: "valor", deep_value: "valor", contrarian: "valor", coffee_can: "valor", buy_and_hold: "valor",
    dividend_bazin: "renda", acumulacao_barsi: "renda", dividend_growth: "renda", dogs_of_the_dow: "renda",
    all_weather: "alocacao", permanent_portfolio: "alocacao", barbell_taleb: "alocacao", risk_parity: "alocacao", min_variance: "alocacao", equal_weight: "alocacao", carteira_60_40: "alocacao", dca: "alocacao",
    momentum: "tendencia", small_caps: "tendencia", factor_investing: "tendencia", can_slim: "tendencia",
  };
  let EST = {};

  /* Cada método é uma peça de galeria: a estátua fica num nicho em arco e a placa embaixo diz o método,
     de quem é e a pergunta que ele faz. "Como funciona" abre a ficha na lateral, sem esticar a carta. */
  const dados = (c) => {
    const est = EST[c.id] || {};
    const fam = c.extra ? "extra" : FAM[c.id] || "valor";
    return { est, fam, autor: est.autor && est.autor !== c.titulo ? est.autor : c.titulo, nome: est.nome || c.grupo,
      familia: (FAMILIAS.find(([k]) => k === fam) || [])[1] || "" };
  };
  /* A estátua vem recortada (sem o fundo preto da foto) e fica dentro de um arco no tom do card; por baixo, um segundo
     arco deslocado faz a sombra. Se o recorte não carregar, cai na foto original com o arco escuro. */
  const estatua = (id, lazy) => `<span class="pt-arco"><img src="/panteao/recorte/${e(id)}.webp" alt=""${lazy ? ' loading="lazy"' : ""} decoding="async"
    onerror="this.onerror=null;this.src='/panteao/${e(id)}.jpg';this.closest('.pt-nicho').classList.add('sem-recorte')"></span>`;
  function carta(c) {
    const d = dados(c);
    return `<article class="pt-carta" data-fam="${d.fam}">
      <figure class="pt-nicho">${estatua(c.id, true)}</figure>
      <div class="pt-texto">
        <small class="pt-grupo">${e(d.familia)}</small>
        <h4>${e(d.nome)}</h4>
        <span class="pt-autor">método de ${e(d.autor)}</span>
        <p class="pt-pergunta">${e(c.pergunta)}</p>
        <div class="pt-acoes"><button type="button" class="pill-btn sm" data-pt="${e(c.id)}">${e(c.acao)}</button><button type="button" class="link-btn" data-pt-como="${e(c.id)}">Como funciona</button></div>
      </div>
    </article>`;
  }
  function comoFunciona(id) {
    const c = CARTAS.find((x) => x.id === id);
    if (!c || !window.abrirGaveta) return;
    const d = dados(c), est = d.est;
    window.abrirGaveta({
      titulo: d.nome, ajuda: `Método de ${d.autor} · ${d.familia}`, enviar: c.acao,
      campos: `<figure class="pt-nicho pt-nicho-grande">${estatua(c.id)}</figure>
        <div class="pt-ficha">
          <h5>A pergunta que o método faz</h5><p class="pt-ficha-pergunta">${e(c.pergunta)}</p>
          ${est.filosofia ? `<h5>A ideia</h5><p>${e(est.filosofia)}</p>` : ""}
          ${est.formula ? `<h5>A conta</h5><p class="pt-ficha-conta">${e(est.formula)}</p>` : ""}
          ${est.horizonte || est.rebalanceamento ? `<dl class="pt-ficha-dados"><div><dt>Prazo</dt><dd>${e(est.horizonte || "—")}</dd></div><div><dt>Quando rever a carteira</dt><dd>${e(est.rebalanceamento || "—")}</dd></div></dl>` : ""}
          ${EXTRAS[id] ? `<p class="muted">Este não tem conta própria: a resposta está na página de cada ativo.</p>` : ""}
        </div>`,
      aoEnviar: () => { agir(id); },
    });
  }

  function render(grid, ests) {
    EST = {};
    (ests || []).forEach((x) => { EST[x.id] = x; });
    grid.classList.remove("lobos-grid");
    grid.classList.add("pt-raiz");
    grid.innerHTML = `<div class="pt-filtros">${FAMILIAS.map(([k, t]) => `<button class="opc-chip ${k === FILTRO ? "on" : ""}" data-pt-fam="${k}">${t}</button>`).join("")}</div>
      <div class="pt-grade">${CARTAS.map(carta).join("")}</div>
      <div class="paginador pt-pag"></div>`;
    aplicarFiltro(grid);
  }

  // 3 linhas por vez: 3 × 3 na tela larga, 2 × 3 na média, 4 em coluna única no celular
  let PAG = 0;
  function aplicarFiltro(grid) {
    if (!grid) return;
    const grade = grid.querySelector(".pt-grade");
    const cols = grade ? getComputedStyle(grade).gridTemplateColumns.split(" ").filter(Boolean).length : 3;
    const POR = cols <= 1 ? 4 : cols * 3;
    const cartas = [...grid.querySelectorAll(".pt-carta")];
    const vis = cartas.filter((el) => FILTRO === "todas" || el.dataset.fam === FILTRO);
    const total = Math.max(1, Math.ceil(vis.length / POR));
    if (PAG >= total) PAG = total - 1;
    cartas.forEach((el) => { const i = vis.indexOf(el); el.hidden = i < 0 || i < PAG * POR || i >= (PAG + 1) * POR; });
    grid.querySelectorAll("[data-pt-fam]").forEach((b) => b.classList.toggle("on", b.dataset.ptFam === FILTRO));
    const pg = grid.querySelector(".pt-pag");
    if (pg) {
      pg.hidden = total <= 1;
      pg.innerHTML = `<button class="pill-btn" data-pt-pg="-1" ${PAG === 0 ? "disabled" : ""}>‹ Anterior</button>
        <span>${PAG + 1} de ${total} · ${vis.length} métodos</span>
        <button class="pill-btn" data-pt-pg="1" ${PAG >= total - 1 ? "disabled" : ""}>Próxima ›</button>`;
    }
  }

  function agir(id) {
    if (EXTRAS[id]) {
      let tk = "PETR4";
      try { tk = (typeof _ativoContexto !== "undefined" && _ativoContexto) || tk; } catch (err) {}
      if (window.AtivoPagina) window.AtivoPagina.abrir(tk, EXTRAS[id]);
      return;
    }
    const sel = document.getElementById("sel-est-exec");
    const form = document.getElementById("form-estrategia-exec");
    if (!sel || !form) return;
    sel.value = id;
    const out = document.getElementById("est-exec-result");
    const card = document.getElementById("est-resultado");
    if (out) out.innerHTML = '<p class="muted">Aplicando o método nos seus ativos…</p>';
    if (card) { card.classList.remove("hidden"); card.scrollIntoView({ behavior: "smooth", block: "start" }); }
    form.requestSubmit();
  }

  document.addEventListener("click", (ev) => {
    const f = ev.target.closest("[data-pt-fam]");
    if (f) { FILTRO = f.dataset.ptFam; PAG = 0; aplicarFiltro(f.closest(".pt-raiz")); return; }
    const pgb = ev.target.closest("[data-pt-pg]");
    if (pgb) { PAG += Number(pgb.dataset.ptPg); const raiz = pgb.closest(".pt-raiz"); aplicarFiltro(raiz); raiz.scrollIntoView({ behavior: "smooth", block: "start" }); return; }
    const como = ev.target.closest("[data-pt-como]");
    if (como) { comoFunciona(como.dataset.ptComo); return; }
    const a = ev.target.closest("[data-pt]");
    if (a) agir(a.dataset.pt);
  });

  let tRed = 0;
  window.addEventListener("resize", () => { clearTimeout(tRed); tRed = setTimeout(() => aplicarFiltro(document.querySelector(".pt-raiz")), 200); });

  window.Panteao = { render, cartas: CARTAS };
})();
