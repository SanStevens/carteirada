let ESTADO = null;
let MERCADO = null;
let PERIODO = "3m";
let FILTRO_MERCADO = "todos";
let BUSCA_MERCADO = "";
let FILTRO_NOTICIA = "todas";
let BUSCA = "";

const fmtBRL = (v) =>
  (v ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const fmtCompact = (v) => {
  const n = Number(v || 0);
  if (Math.abs(n) >= 1000) return "R$" + (n / 1000).toFixed(1).replace(".", ",") + "k";
  return "R$" + n.toFixed(0);
};
const fmtNum = (v, d = 2) =>
  (v ?? 0).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d });
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));

/* Navegação em 6 áreas; cada área tem abas internas (nenhuma tela foi removida). */
const AREAS = [
  { id: "inicio", nome: "Início", abas: [["overview", "Resumo"], ["agora", "Impacto agora"], ["noticias", "Notícias"]] },
  { id: "carteira", nome: "Carteira", abas: [["carteira", "Posições"], ["lancamentos", "Compras e vendas"], ["dividendos", "Proventos"], ["imposto", "Imposto"], ["metas", "Metas"]] },
  { id: "oportunidades", nome: "Oportunidades", abas: [["descobertas", "Descobertas do dia"], ["radar-div", "Radar de dividendos"]] },
  { id: "mercado", nome: "Mercado", abas: [["mercado", "Explorar B3"], ["pagadoras", "Pagadoras da bolsa"], ["lobos", "Lente dos lobos"], ["crises", "Crises e PDFs"]] },
  { id: "trader", nome: "Trader", abas: [["pregao", "Pregão ao vivo"], ["terminal", "Gráfico"], ["opcoes", "Opções"], ["simulacao", "Backtest e replay"]] },
  { id: "estrategias", nome: "Estratégias", abas: [["estrategias", "Métodos"], ["regra", "Criar regra"], ["carteiras-teste", "Carteiras de teste"]] },
  { id: "alertas", nome: "Alertas", abas: [["alertas", "Alertas"]] },
  { id: "pedagio", nome: "Pedágio", abas: [["pedagio", "Pedágio"]] },
  { id: "ajustes", nome: "Ajustes", abas: [["config", "Conexões"], ["widget", "Widget"]] },
];
const AREA_DA_ABA = Object.fromEntries(AREAS.flatMap((a) => a.abas.map(([t]) => [t, a])));
// A página do ativo pertence à área Mercado, mas tem cabeçalho e abas próprios (ativo.js)
AREA_DA_ABA.ativo = AREAS.find((a) => a.id === "mercado");
let ABA_ATUAL = null;
const ULTIMA_ABA = JSON.parse(localStorage.getItem("ultima_aba_area") || "{}");
const GANCHOS_ABA = {};
function ganchoAba(tab, fn) { (GANCHOS_ABA[tab] = GANCHOS_ABA[tab] || []).push(fn); }
function irParaArea(areaId) {
  const area = AREAS.find((a) => a.id === areaId);
  if (area) irParaAba(ULTIMA_ABA[areaId] || area.abas[0][0]);
}
function renderSubnav(tab) {
  const tit = document.getElementById("top-titulo"), abas = document.getElementById("top-abas"), el = document.getElementById("subnav");
  if (tab === "ativo") { if (abas) { abas.innerHTML = ""; abas.dataset.area = ""; } if (tit) window.tituloPainel(tit, "Mercado"); return; } // ativo.js desenha o próprio cabeçalho logo abaixo
  const area = AREA_DA_ABA[tab];
  if (!area) return;
  if (tit) window.tituloPainel(tit, area.nome);
  // Na mesma área as abas não são redesenhadas: só troca qual está marcada, para o marcador poder deslizar de uma para a outra.
  if (abas && abas.dataset.area === area.id && abas.children.length) {
    abas.querySelectorAll(".subnav-aba").forEach((b) => { const on = b.dataset.subtab === tab; b.classList.toggle("active", on); if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  } else if (abas) {
    abas.dataset.area = area.id;
    abas.innerHTML = area.abas.length > 1
      ? area.abas.map(([t, nome]) => `<button class="subnav-aba ${t === tab ? "active" : ""}" data-subtab="${t}"${t === tab ? ' aria-current="page"' : ""}>${nome}</button>`).join("")
      : "";
  }
  if (el) el.innerHTML = "";
  document.title = `${area.nome} · Carteirada`;
}
function irParaAba(tab) {
  const area = AREA_DA_ABA[tab];
  if (ABA_ATUAL && ABA_ATUAL !== tab && ABA_ATUAL !== "ativo") window._abaAnterior = ABA_ATUAL;
  ABA_ATUAL = tab;
  if (area && tab !== "ativo") { ULTIMA_ABA[area.id] = tab; localStorage.setItem("ultima_aba_area", JSON.stringify(ULTIMA_ABA)); }
  document.querySelectorAll(".nav-item[data-area]").forEach((x) => x.classList.toggle("active", area && x.dataset.area === area.id));
  document.getElementById("btn-config")?.classList.toggle("active", !!area && area.id === "ajustes");
  document.querySelectorAll(".view").forEach((x) => x.classList.toggle("active", x.id === "tab-" + tab));
  renderSubnav(tab);
  window.scrollTo(0, 0);
  (GANCHOS_ABA[tab] || []).forEach((fn) => { try { fn(); } catch (e) { console.error(e); } });
  window.dispatchEvent(new CustomEvent("carteirada:aba", { detail: tab }));
  if (tab === "estrategias" || tab === "regra" || tab === "carteiras-teste") carregarEstrategias();
  if (tab === "dividendos") carregarDividendos();
  if (tab === "terminal") carregarTerminal();
  if (tab === "simulacao") carregarContaVirtual();
  if (tab === "alertas") carregarAlertas();
  if (tab === "pregao" && window.Pregao) { window.Pregao.abrir(window._pregaoPedido); window._pregaoPedido = null; }
}

async function carregarEstado() {
  const r = await fetch("/api/estado");
  ESTADO = await r.json();
  { const n = Number(ESTADO.alertas_nao_lidos || 0), el = document.getElementById("rail-alertas-n"); if (el) { el.hidden = !n; el.textContent = n > 99 ? "99+" : String(n); el.title = n + (n === 1 ? " alerta novo" : " alertas novos"); } }
  renderBootstrap();
  renderMacro();
  renderOverview();
  renderCarteira();
  renderLobos();
  renderNoticias();
  renderCrisesEDocs();
  renderConfigs();
  // O servidor entrega na hora o retrato guardado e avisa quando está refazendo a conta atrás: busca a versão nova
  // logo em seguida (sem isso o número novo só aparecia na próxima mudança de cotação, minutos depois).
  clearTimeout(_vivoTimer);
  if (ESTADO._vivo && ESTADO._vivo.atualizando && _vivoTentativas < 6) {
    _vivoTentativas++;
    _vivoTimer = setTimeout(() => window.CarteiradaVersao?.pedir("estado"), 2500 * _vivoTentativas);
  } else if (!(ESTADO._vivo && ESTADO._vivo.atualizando)) _vivoTentativas = 0;
}

let _vivoTimer = null, _vivoTentativas = 0;
let _bootTimer = null;
function renderBootstrap() {
  const b = ESTADO.bootstrap || (ESTADO.sincronizacao && ESTADO.sincronizacao.bootstrap) || null;
  const box = document.getElementById("aviso-bootstrap");
  const txt = document.getElementById("bootstrap-txt");
  const btn = document.getElementById("btn-bootstrap-retomar");
  if (!b || !box) return;
  if (b.status === "executando") {
    box.classList.remove("hidden");
    btn.classList.add("hidden");
    const regs = (b.etapas || []).reduce((s, e) => s + (e.registros || 0), 0);
    txt.innerHTML = `<strong>Preparação automática (${b.progresso_pct || 0}%):</strong> ${esc(b.etapa_atual || "Coletando dados...")} · ${regs} registros coletados`;
    if (!_bootTimer) {
      _bootTimer = setTimeout(() => { _bootTimer = null; carregarEstado(); }, 4000);
    }
  } else if (b.status === "concluido_com_avisos") {
    box.classList.remove("hidden");
    btn.classList.remove("hidden");
    txt.innerHTML = `<strong>Preparação concluída com avisos:</strong> ${esc((b.erros || []).slice(0, 2).join(" | "))}`;
  } else {
    box.classList.add("hidden");
    if (_bootTimer) { clearTimeout(_bootTimer); _bootTimer = null; }
  }
}

function renderMacro() {
  const bar = document.getElementById("macro-strip");
  const m = ESTADO.carteira.macro || {};
  const chaves = ["selic", "usd_brl", "ibov", "brent"];
  const pills = chaves
    .filter((k) => m[k])
    .map((k) => {
      const it = m[k];
      const v =
        it.unidade === "R$"
          ? `R$ ${fmtNum(it.valor, 2)}`
          : it.unidade === "US$"
          ? `US$ ${fmtNum(it.valor, 1)}`
          : it.unidade === "pts"
          ? fmtNum(it.valor, 0)
          : `${fmtNum(it.valor, 2)}%`;
      return `<div class="m-pill num" title="${esc(it.fonte)} • ${esc(it.horario)}">
        <span>${esc(it.rotulo.split(" ")[0])}</span><strong>${v}</strong>
      </div>`;
    });
  bar.innerHTML = pills.join("") || '<span class="muted">Sincronizando...</span>';
}

function renderOverview() {
  const { resumo, markowitz, itens } = ESTADO.carteira;
  // o mesmo cartão serve a dois casos: carteira de exemplo, e carteira vazia com o extrato da B3 já importado
  const avisoEx = document.getElementById("aviso-exemplos"), soExtrato = !resumo.tem_exemplos && !itens.length && !!resumo.tem_extrato;
  avisoEx.classList.toggle("hidden", !resumo.tem_exemplos && !soExtrato);
  avisoEx.querySelector("strong").textContent = soExtrato ? "Seu extrato da B3 já está aqui." : "Esta é uma carteira de exemplo.";
  avisoEx.querySelector("span").textContent = soExtrato ? "Monte a carteira a partir das compras e vendas dele, com um clique." : "Ela existe para você testar o Carteirada na hora. Troque pela sua quando quiser.";
  document.getElementById("btn-montar-extrato")?.classList.toggle("hidden", !resumo.tem_extrato);
  document.getElementById("btn-limpar-exemplos")?.classList.toggle("hidden", soExtrato);

  window.contarAte(document.getElementById("hero-total"), resumo.total_atual, fmtBRL);
  document.getElementById("hero-investido").textContent = fmtBRL(resumo.total_investido);

  const deltaEl = document.getElementById("hero-delta");
  const pos = resumo.lucro_pct >= 0;
  deltaEl.textContent = `${pos ? "↑ +" : "↓ "}${fmtNum(resumo.lucro_pct)}%`;
  deltaEl.className = "mint-badge num" + (pos ? "" : " red-badge");

  renderAreaChart();
  renderBarsChart(itens);
  renderStackedCards(markowitz);
  renderHotChipsHome();
  renderRecentNews();
  // Proventos desenhou antes de a carteira chegar (primeira abertura): refaz com os ativos e a Selic
  if (typeof DIV_SEM_CARTEIRA !== "undefined" && DIV_SEM_CARTEIRA && ESTADO?.carteira?.itens?.length) { DIV_SEM_CARTEIRA = false; carregarDividendos(); }
}

function renderAreaChart() {
  const svg = document.getElementById("area-chart-svg");
  const tip = document.getElementById("area-tooltip");
  const leg = document.getElementById("hero-hist-legend");
  const totalAtual = ESTADO.carteira.resumo.total_atual || 0;
  const hist = (ESTADO.historicos || {})[PERIODO] || null;
  const serie = ((hist && hist.simulacao_retrospectiva) || []).filter((pt) => pt.valor != null);

  // cobertura menor que 100%: a linha soma só os ativos que já têm histórico, então fica abaixo do patrimônio.
  // A legenda diz isso com todas as letras (antes só "54,8% cobertura", e parecia que o gráfico estava errado).
  const faltam = (hist && hist.ativos_sem_historico) || [];
  const inteira = !!hist && hist.status !== "INDISPONIVEL" && Number(hist.cobertura_pct) >= 99.95 && !faltam.length;
  if (leg && hist) {
    const texto = hist.status === "INDISPONIVEL" ? "Histórico indisponível"
      : inteira ? "Simulação retrospectiva real (100% cobertura)"
      : `Linha com ${fmtNum(hist.cobertura_pct, 1)}% da carteira` + (faltam.length ? `: falta o histórico de ${faltam.slice(0, 4).join(", ")}${faltam.length > 4 ? ` e mais ${faltam.length - 4}` : ""}, chegando` : "");
    leg.innerHTML = `<i class="dot dot-amber"></i> ${esc(texto)}`;
    leg.title = hist.aviso || "";
  }

  let pontos = [];
  if (serie.length >= 2) {
    pontos = serie.map((pt) => ({ label: pt.label, short: pt.short, valor: pt.valor }));
    // A linha termina no patrimônio de agora, o mesmo número do topo. Antes terminava no último fechamento que
    // cada ativo tinha: bastava um histórico atrasado um dia (ou o pregão aberto) para o gráfico dizer um valor
    // e o topo dizer outro. Só com cobertura inteira: com a linha parcial, emendar o total daria um salto falso.
    if (inteira && totalAtual > 0) {
      const d = new Date(), hoje = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      const agora = { label: "Hoje, agora", short: "hoje", valor: totalAtual, agora: true };
      if (serie[serie.length - 1].data === hoje) pontos[pontos.length - 1] = agora; else pontos.push(agora);
    }
  } else {
    pontos = [
      { label: "Investido", short: "Investido", valor: ESTADO.carteira.resumo.total_investido || totalAtual },
      { label: "Hoje", short: "Hoje", valor: totalAtual },
    ];
  }

  const W = 720, H = 225, padL = 12, padR = 56, padT = 26, padB = 28;
  const vals = pontos.map((p) => p.valor);
  const minV = Math.min(...vals) * 0.985;
  const maxV = Math.max(...vals) * 1.015;
  const span = maxV - minV || 1;

  const coords = pontos.map((p, i) => ({
    ...p,
    x: padL + (i / Math.max(1, pontos.length - 1)) * (W - padL - padR),
    y: padT + (1 - (p.valor - minV) / span) * (H - padT - padB),
  }));

  const lineD = coords.map((c, i) => `${i === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const areaD = `${lineD} L${coords[coords.length - 1].x.toFixed(1)},${H - padB} L${coords[0].x.toFixed(1)},${H - padB} Z`;

  let gridHtml = "";
  for (let g = 0; g <= 3; g++) {
    const gy = padT + (g / 3) * (H - padT - padB);
    const gv = maxV - (g / 3) * span;
    gridHtml += `<line x1="${padL}" y1="${gy}" x2="${W - padR}" y2="${gy}" stroke="rgba(255,255,255,0.05)" stroke-dasharray="3 4"/>`;
    if (maxV > minV || g === 3) gridHtml += `<text x="${W - padR + 8}" y="${gy + 4}" style="fill:var(--muted)" font-size="10.5" font-family="ui-monospace,Menlo,monospace">${fmtCompact(maxV > minV ? gv : maxV)}</text>`;
  }

  const stepX = Math.max(1, Math.floor(coords.length / 5));
  let xLabels = "";
  coords.forEach((c, i) => {
    const ultimo = i === coords.length - 1;
    // a última data sempre aparece; a anterior some se ficar colada nela
    if (ultimo || (i % stepX === 0 && coords.length - 1 - i >= stepX * 0.6)) {
      xLabels += `<text x="${c.x}" y="${H - 6}" style="fill:var(--muted)" font-size="10.5" font-family="ui-monospace,Menlo,monospace" text-anchor="${ultimo ? "end" : i === 0 ? "start" : "middle"}">${esc(c.short)}</text>`;
    }
  });

  const focus = coords[coords.length - 1];
  svg.innerHTML = `
    <defs>
      <linearGradient id="amberArea" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" style="stop-color:var(--amber)" stop-opacity="0.16"/>
        <stop offset="75%" style="stop-color:var(--amber)" stop-opacity="0.03"/>
        <stop offset="100%" style="stop-color:var(--bg)" stop-opacity="0"/>
      </linearGradient>
    </defs>
    ${gridHtml}
    <path d="${areaD}" fill="url(#amberArea)"/>
    <path d="${lineD}" fill="none" style="stroke:var(--amber)" stroke-width="1.6" stroke-linejoin="round"/>
    ${focus.agora ? `<circle cx="${focus.x}" cy="${focus.y}" r="3" style="fill:var(--up)"/>` : ""}
    <circle id="chart-dot-glow" cx="${focus.x}" cy="${focus.y}" r="0" fill="none"/>
    <circle id="chart-dot" cx="${focus.x}" cy="${focus.y}" r="3.5" style="fill:var(--bg);stroke:var(--amber)" stroke-width="1.6"/>
    ${xLabels}
  `;

  function showPoint(c) {
    const dot = svg.querySelector("#chart-dot");
    const glow = svg.querySelector("#chart-dot-glow");
    if (dot && glow) {
      dot.setAttribute("cx", c.x); dot.setAttribute("cy", c.y);
      glow.setAttribute("cx", c.x); glow.setAttribute("cy", c.y);
    }
    tip.classList.remove("hidden");
    tip.innerHTML = `<span style="color:#666">${esc(c.label)} ↗</span><strong>${fmtBRL(c.valor)}</strong>`;
    tip.style.left = Math.min(82, Math.max(18, (c.x / W) * 100)) + "%";
  }
  showPoint(focus);

  svg.onmousemove = (e) => {
    const rect = svg.getBoundingClientRect();
    const mx = ((e.clientX - rect.left) / rect.width) * W;
    let best = coords[0], bestD = Infinity;
    for (const c of coords) {
      const d = Math.abs(c.x - mx);
      if (d < bestD) { bestD = d; best = c; }
    }
    showPoint(best);
  };
}

function renderBarsChart(itens) {
  const top = [...itens].sort((a, b) => b.valor_atual - a.valor_atual).slice(0, 6);
  // O valor é a soma das barras que aparecem (as 6 maiores). Antes o rótulo ao lado dizia o total de ativos da
  // carteira ("8 ativos"), e o número parecia um segundo patrimônio que não batia com o do topo.
  const somaTop = top.reduce((s, x) => s + x.valor_atual, 0), tudo = itens.reduce((s, x) => s + (x.valor_atual || 0), 0);
  document.getElementById("bars-total").textContent = fmtBRL(somaTop);
  document.getElementById("bars-count").textContent = itens.length > top.length
    ? `${top.length} maiores de ${itens.length} ativos · ${fmtNum(tudo ? (somaTop / tudo) * 100 : 0, 1)}% do patrimônio`
    : `${itens.length} ${itens.length === 1 ? "ativo" : "ativos"}`;

  const maxV = Math.max(...top.map((x) => x.valor_atual), 1);
  // nome da barra: 7 letras. Se duas ficarem iguais (TESOURO-IPCA e TESOURO-SELIC viravam "TESOURO" e "TESOURO"),
  // vale o pedaço que diferencia (IPCA, SELIC)
  const curtos = top.map((x) => String(x.ticker).slice(0, 7));
  const rotulos = top.map((x, i) => (curtos.indexOf(curtos[i]) !== curtos.lastIndexOf(curtos[i]) ? String(x.ticker).split(/[-_ ]/).pop().slice(0, 7) : curtos[i]));
  document.getElementById("bars-stage").innerHTML = top
    .map((it, idx) => {
      const pct = Math.max(14, Math.round((it.valor_atual / maxV) * 100));
      return `<div class="vbar-col ${idx === 0 ? "leader" : ""}" title="${esc(it.nome)} — ${fmtBRL(it.valor_atual)}">
        <span class="vbar-val num">${fmtCompact(it.valor_atual)}</span>
        <div class="vbar-track" style="height:${pct}%"></div>
        <span class="vbar-lbl">${esc(rotulos[idx])}</span>
      </div>`;
    })
    .join("") || '<p class="muted bars-vazio">Sua carteira ainda não tem ativos. Use “Novo ativo” para começar.</p>';
}

function renderStackedCards(markowitz) {
  const byClass = Object.fromEntries((markowitz.classes || []).map((c) => [c.classe, c.valor]));
  // camadas pelo risco que cada papel carrega: ETF de S&P soma no exterior, ETF de IMA-B na renda fixa
  const ex = markowitz.exposicao;
  if (ex) { byClass.renda_fixa = ex.renda_fixa; byClass.exterior = ex.exterior; }
  const rv = ex ? ex.renda_variavel : (byClass.acao_br || 0) + (byClass.fii || 0) + (byClass.cripto || 0);
  document.getElementById("stack-rf").textContent = fmtBRL(byClass.renda_fixa || 0);
  document.getElementById("stack-ext").textContent = fmtBRL(byClass.exterior || 0);
  document.getElementById("stack-rv").textContent = fmtBRL(rv);
  // cada camada diz quanto do patrimônio ela é: as três somam o número do topo, e agora isso aparece na tela
  // (antes o valor grande da renda variável parecia um total concorrente)
  const tudo = rv + (byClass.renda_fixa || 0) + (byClass.exterior || 0);
  const fatia = (v) => (tudo > 0 ? ` · ${fmtNum((v / tudo) * 100, 1)}%` : "");
  const rotulo = (id, txt) => { const el = document.getElementById(id)?.previousElementSibling; if (el) el.textContent = txt; };
  rotulo("stack-ext", "EXTERIOR / DÓLAR" + fatia(byClass.exterior || 0));
  rotulo("stack-rf", "RENDA FIXA" + fatia(byClass.renda_fixa || 0));
  const lf = document.querySelector(".layer-front .lf-label");
  if (lf) lf.textContent = (byClass.cripto ? "Bolsa, FIIs e cripto" : "Alocado em Bolsa e FIIs") + (tudo > 0 ? ` · ${fmtNum((rv / tudo) * 100, 1)}% do patrimônio` : "");
  document.getElementById("stack-hhi-badge").textContent = nivelConcentracao(markowitz.hhi);
  document.getElementById("stack-hhi-badge").title = `Índice de concentração (HHI): ${markowitz.hhi}`;
}

function renderHotChipsHome() {
  const cont = {};
  for (const n of ESTADO.noticias || []) {
    for (const t of n.temas || []) cont[t] = (cont[t] || 0) + 1;
  }
  const top = Object.entries(cont).sort((a, b) => b[1] - a[1]).slice(0, 4);
  document.getElementById("hot-chips-home").innerHTML = top
    .map(([t, c]) => `<span class="hot-chip">#${esc(t)} · ${c}</span>`)
    .join("");
}

/* ---------- notícias: peças comuns ---------- */
const SECAO_NOME = { brasil: "Brasil", politica: "Política", mundo: "Mundo", ativo: "Minha carteira" };
function haQuanto(ts) {
  if (!ts) return "";
  const min = Math.max(0, Math.round((Date.now() / 1000 - ts) / 60));
  if (min < 60) return min <= 1 ? "agora" : `há ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `há ${h} h`;
  const d = Math.round(h / 24);
  return d === 1 ? "ontem" : `há ${d} dias`;
}
// o que a notícia tem para mostrar: a foto da matéria; sem foto, o logo do papel de que ela fala
function visualNoticia(n) {
  if (n.imagem) return `<img src="${esc(n.imagem)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">`;
  if (n.ticker) return `<span class="nt-logo"><img src="/api/logo/${esc(n.ticker)}" alt="" loading="lazy" decoding="async"><b>${esc(n.ticker)}</b></span>`;
  return "";
}
document.addEventListener("error", (ev) => {   // foto que o portal tirou do ar: o card fica só com o texto
  const img = ev.target;
  if (!img || img.tagName !== "IMG") return;
  const foto = img.closest(".nt-foto, .recent-foto");
  if (!foto) return;
  if (img.parentNode.classList.contains("nt-logo")) img.remove();
  else foto.closest(".nt-card, .recent-item")?.classList.add("sem-foto");
}, true);

function renderRecentNews() {
  // primeiro as que têm o que mostrar (foto ou logo), sempre das mais novas
  const todas = ESTADO.noticias || [];
  // ordem: toca em tema de mercado ou num papel seu, e tem o que mostrar; depois o resto
  const peso = (n) => ((n.temas || []).length || n.ticker ? 2 : 0) + (n.imagem || n.ticker ? 1 : 0);
  const lista = todas.map((n, i) => [n, i]).sort((a, b) => peso(b[0]) - peso(a[0]) || a[1] - b[1]).map((x) => x[0]).slice(0, 10);
  document.getElementById("recent-news-list").innerHTML =
    lista
      .map(
        (n) => `<a class="recent-item" href="${esc(n.link)}" target="_blank" rel="noopener">
          <div class="recent-foto">${visualNoticia(n) || `<i>${esc((n.fonte || "?").slice(0, 2))}</i>`}</div>
          <div>
            <div class="recent-title">${esc(n.titulo.replace(/\s+-\s+[^-]{2,40}$/, ""))}</div>
            <div class="recent-meta">
              <span>${esc(n.fonte)}</span>
              <span>${haQuanto(n.publicado_ts)}</span>
            </div>
          </div>
        </a>`
      )
      .join("") || '<p class="muted">Sem notícias ainda.</p>';
  ajustarRecentes();
}

// o Radar recente mostra quantas notícias couberem na altura que sobra na coluna: nunca corta uma pela metade
function ajustarRecentes() {
  const lista = document.getElementById("recent-news-list");
  if (!lista || !lista.clientHeight) return;
  const limite = lista.getBoundingClientRect().bottom + 1;
  [...lista.children].forEach((el) => { el.style.visibility = ""; el.style.visibility = el.getBoundingClientRect().bottom > limite ? "hidden" : ""; });
}
if (window.ResizeObserver) new ResizeObserver(() => ajustarRecentes()).observe(document.getElementById("recent-news-list"));

function renderGauge(classes, total) {
  const cores = ["#ffb000", "#2bd47d", "#5aa9e6", "#b58cf0", "#e8e3d3"];
  const svg = document.getElementById("gauge-svg");
  // dentro da aba Carteira a rosca acompanha o cartão "Patrimônio" ao lado (mesmo retrato); fora dela, o do estado
  const doCartao = document.querySelector("#ca-aloc-slot #gauge-total") ? window.CarteiraAvancada?.patrimonio?.() : null;
  document.getElementById("gauge-total").textContent = fmtBRL(doCartao != null ? doCartao : total);

  const cx = 130, cy = 132, r = 104;
  let ang = Math.PI;
  let paths = `<path d="M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="14" stroke-linecap="round"/>`;
  const legend = [];
  (classes || []).forEach((c, idx) => {
    const sweep = Math.max(0.01, c.peso_pct / 100) * Math.PI;
    const a1 = ang, a2 = ang - sweep;
    const x1 = cx + r * Math.cos(a1), y1 = cy - r * Math.sin(a1);
    const x2 = cx + r * Math.cos(a2), y2 = cy - r * Math.sin(a2);
    const cor = cores[idx % cores.length];
    paths += `<path d="M ${x1.toFixed(1)} ${y1.toFixed(1)} A ${r} ${r} 0 0 1 ${x2.toFixed(1)} ${y2.toFixed(1)}" fill="none" stroke="${cor}" stroke-width="14" stroke-linecap="round"/>`;
    ang = a2;
    legend.push(`<div class="gl-row"><span class="gl-left"><i class="gl-dot" style="background:${cor}"></i>${esc(c.rotulo)}</span><strong class="num">${fmtNum(c.peso_pct, 1)}%</strong></div>`);
  });
  svg.innerHTML = paths;
  document.getElementById("gauge-legend").innerHTML = legend.join("");
}

const ROTULO_CLASSE = { acao_br: "Ação", fii: "FII", fiagro: "Fiagro", fi_infra: "FI-Infra", etf: "ETF", bdr: "BDR", acao_eua: "Ação EUA", cripto: "Cripto", renda_fixa: "Renda fixa", unit: "Unit", indice: "Índice", fundo: "Fundo" };
function rotuloClasse(c) { return ROTULO_CLASSE[c] || String(c || "").replace(/_/g, " "); }

function nivelConcentracao(hhi) {
  const h = Number(hhi);
  if (!ESTADO?.carteira?.itens?.length) return "";          // carteira vazia não é "bem espalhada": não há o que medir
  if (!Number.isFinite(h)) return "concentração —";
  return h >= 2500 ? "concentração alta" : h >= 1500 ? "concentração média" : "bem espalhada";
}

function renderCarteira() {
  const { resumo, markowitz, itens } = ESTADO.carteira;
  document.getElementById("cart-qtd-pill").textContent = `${resumo.qtd_ativos} ativos`;
  document.getElementById("hhi-pill").textContent = nivelConcentracao(markowitz.hhi);
  document.getElementById("hhi-pill").title = `Índice de concentração (HHI): ${markowitz.hhi}`;
  renderGauge(markowitz.classes, resumo.total_atual);

  const alertasHtml = markowitz.alertas.length
    ? markowitz.alertas.map((a) => `<div class="alert-item">${esc(a)}</div>`).join("")
    : '<p class="pos" style="font-size:13px">Sem alertas críticos de concentração.</p>';
  const mv = markowitz.media_variancia || {};
  const temMv = mv.status === "CALCULADO";
  const nEf = markowitz.n_efetivo_emissores;
  const celulas = [
    { rot: "Maior posição", val: `${fmtNum(markowitz.maior_peso_pct, 1)}%`, sub: esc(markowitz.maior_ativo || "—"), cls: markowitz.maior_peso_pct >= 25 ? "ambar" : "" },
    { rot: "Vale por quantos ativos", val: nEf != null ? fmtNum(nEf, 1) : "—", sub: "se todos tivessem o mesmo peso. Quanto maior, mais espalhado está o seu dinheiro" },
  ];
  if (temMv) {
    celulas.push({ rot: "Quanto a bolsa da carteira balança", val: `${fmtNum(mv.carteira_atual.volatilidade_anual_pct, 1)}%`, sub: "variação típica em um ano (volatilidade)" });
    celulas.push({ rot: "Ganho por diversificar", val: `−${fmtNum(mv.carteira_atual.beneficio_diversificacao_pp, 1)} p.p.`, cls: "pos", sub: "de risco a menos do que teria com os papéis separados" });
  }
  document.getElementById("markowitz-box").innerHTML = `
    <p class="risco-frase">${esc(String(markowitz.diagnostico || "").replace(/\s*\(HHI[^)]*\)/, ""))}${nEf != null ? `: na prática, a sua carteira se comporta como se tivesse <strong>${fmtNum(nEf, 1)} ativos</strong> de peso igual.` : "."}</p>
    ${UI.faixa(celulas)}
    ${alertasHtml}
    <details class="risco-conta"><summary>Como essa conta é feita</summary>
      <div class="muted">
        <p>Índice de concentração (HHI) por emissor <strong>${markowitz.hhi_por_emissor ?? markowitz.hhi}</strong> e por setor <strong>${markowitz.hhi_por_setor ?? "—"}</strong>. Abaixo de 1.500 é espalhado; acima de 2.500 é concentrado.</p>
        ${temMv ? `<p>Risco pela média-variância de Markowitz: <code>${esc(mv.como_calculamos?.formula || "")}</code>, com ${mv.n_observacoes} pregões em comum de ${mv.n_ativos} ativos de renda variável. Menor risco possível com estes mesmos papéis: ${fmtNum(mv.minima_variancia_teorica.volatilidade_anual_pct, 1)}% ao ano.</p>
        <p>Quem mais pesa no risco: ${(mv.contribuicao_risco || []).slice(0, 5).map((c) => `${esc(c.ticker)} ${fmtNum(c.contribuicao_risco_pct, 1)}%`).join(" · ")}.</p>
        <p>Limite da conta: ${esc(mv.como_calculamos?.limitacoes || "")}</p>` : `<p>Risco por média-variância: ${esc(mv.motivo || "indisponível")}.</p>`}
      </div></details>`;

  const q = BUSCA.toLowerCase();
  const filtrados = q
    ? itens.filter((i) => (i.ticker + " " + i.nome + " " + i.setor + " " + i.classe_rotulo).toLowerCase().includes(q))
    : itens;

  document.getElementById("tbody-ativos").innerHTML =
    filtrados
      .map((it) => {
        const precoPub =
          it.classe === "renda_fixa"
            ? `${it.indexador || "PRE"} ${it.taxa_estimada_aa ? `(~${fmtNum(it.taxa_estimada_aa)}% a.a.)` : ""}${it.renda_fixa_detalhe?.duration_modificada != null ? `<div class="muted">Dur: ${fmtNum(it.renda_fixa_detalhe.duration_modificada, 2)}a · ${esc(it.renda_fixa_detalhe.status)}</div>` : ""}${(() => {
                const t = it.renda_fixa_detalhe?.imposto_resgate; if (!t) return "";
                const dica = t.isento_ir ? "Isento de IR para pessoa física" : `IR ${t.aliquota_ir_pct != null ? fmtNum(t.aliquota_ir_pct, 1) + "%" : "pela idade de cada aporte"}${t.sem_data ? " (sem data de aplicação: estimado pela maior faixa)" : ""}${t.iof_rs ? ` + IOF ${fmtBRL(t.iof_rs)}` : ""}`;
                return `<div class="muted" title="${esc(dica)}">Líquido se resgatar hoje: ${fmtBRL(t.valor_liquido)}${t.isento_ir ? " · isento" : ""}</div>`; })()}`
            : it.preco_publico != null
            ? `${fmtBRL(it.preco_publico)}<div class="muted">${esc(it.horario_publico || "")}</div>`
            : `<span class="muted">Aguardando</span>`;
        const precoApi =
          it.classe === "renda_fixa"
            ? `<span class="muted">—</span>`
            : it.preco_api != null
            ? `${fmtBRL(it.preco_api)}<div class="muted">${esc(it.fonte_api)}</div>`
            : `<span class="muted">Não configurada</span>`;
        return `<tr>
          <td><strong>${esc(it.ticker)}</strong> ${it.exemplo ? '<span class="tag">exemplo</span>' : ""}<div class="muted">${esc(it.nome)}</div></td>
          <td>${esc(it.classe_rotulo)}<div class="muted">${esc(it.setor_nome || it.setor)}</div></td>
          <td class="num">${fmtNum(it.quantidade, it.quantidade % 1 ? 4 : 0)}</td>
          <td class="num">${precoPub}</td>
          <td class="num">${precoApi}</td>
          <td class="num"><strong>${fmtBRL(it.valor_atual)}</strong></td>
          <td class="num">${fmtNum(it.peso_pct, 1)}%</td>
          <td class="num ${it.lucro_rs >= 0 ? "pos" : "neg"}">${fmtBRL(it.lucro_rs)}<div class="muted">${it.lucro_pct >= 0 ? "+" : ""}${fmtNum(it.lucro_pct)}%</div></td>
          <td><button class="btn-del" data-del="${it.id}" title="Remover">✕</button></td>
        </tr>`;
      })
      .join("") || '<tr><td colspan="9" class="muted">Nenhum ativo encontrado.</td></tr>';
}

async function carregarMercado(force = false) {
  const meta = document.getElementById("mercado-meta");
  const tbody = document.getElementById("tbody-mercado");
  if (meta) meta.textContent = "Carregando lista completa da B3...";
  if (tbody && !MERCADO) tbody.innerHTML = '<tr><td colspan="11" class="muted">Buscando ativos da B3...</td></tr>';
  try {
    const r = await fetch("/api/mercado" + (force ? "?force=1" : ""));
    const d = await r.json();
    if (!d.ok) { if (meta) meta.textContent = "Erro ao carregar B3."; return; }
    MERCADO = d;
    renderMercado();
  } catch {
    if (meta) meta.textContent = "Falha de rede ao buscar B3.";
  }
}

/* A tabela "Todos os ativos da B3" tem um dono só: o catálogo da memória local
   (carregarCatalogoMemoriaB3). Antes duas funções escreviam nela com colunas diferentes
   e a de baixo deslocava tudo uma casa (o preço de Graham aparecia embaixo de ROE). */
let _mercadoMf = "todos";
function renderMercado() {
  if (ABA_ATUAL === "mercado") carregarCatalogoMemoriaB3(document.getElementById("mercado-busca")?.value || "", _mercadoMf);
}

function renderLobos() {
  const funds = ESTADO.fundamentos || [];
  document.getElementById("tbody-fundamentos").innerHTML =
    funds.map((f) => {
      const vi = f.graham_vi != null ? fmtBRL(f.graham_vi) : "—";
      const mg = f.graham_margem_pct != null ? `<span class="${f.graham_margem_pct >= 0 ? "pos" : "neg"}">${f.graham_margem_pct >= 0 ? "+" : ""}${fmtNum(f.graham_margem_pct, 1)}%</span>` : "—";
      return `<tr>
        <td><strong>${esc(f.ticker)}</strong><div class="muted">${esc(f.nome || "")}</div></td>
        <td class="num">${f.preco != null ? fmtBRL(f.preco) : "—"}</td>
        <td class="num">${f.pl != null ? fmtNum(f.pl, 1) : "—"}</td>
        <td class="num">${f.pvp != null ? fmtNum(f.pvp, 2) : "—"}</td>
        <td class="num ${f.roic >= 15 ? "pos" : ""}">${f.roic != null ? fmtNum(f.roic, 1) + "%" : "—"}</td>
        <td class="num ${f.roe >= 15 ? "pos" : ""}">${f.roe != null ? fmtNum(f.roe, 1) + "%" : "—"}</td>
        <td class="num"><strong>${vi}</strong></td>
        <td class="num">${mg}</td>
        <td>${(f.sinais || []).map((s) => `<span class="tag">${esc(s)}</span>`).join(" ")}</td>
        <td><button class="pill-btn pill-dark" data-cruzar="${esc(f.ticker)}">Cruzar Lentes</button></td>
      </tr>`;
    }).join("") || '<tr><td colspan="10" class="muted">Clique em Atualizar para puxar os indicadores reais das ações.</td></tr>';

  const lobos = ESTADO.lobos || [];
  window._lobos = lobos;
  if (window._loboSel == null || window._loboSel >= lobos.length) window._loboSel = 0;
  document.getElementById("lobos-grid").innerHTML = lobos
    .map((l, i) => `<button class="lobo-aba ${i === window._loboSel ? "active" : ""}" role="tab" aria-selected="${i === window._loboSel}" data-lobo="${i}" title="${esc(l.autor)}">${esc(String(l.autor || "").trim().split(" ").pop())}</button>`)
    .join("");
  renderLoboDetalhe();
}
function renderLoboDetalhe() {
  const l = (window._lobos || [])[window._loboSel || 0];
  const el = document.getElementById("lobo-detalhe");
  if (!el || !l) return;
  const funds = ESTADO.fundamentos || [];
  const chave = (l.autor || "").split(" ").pop().toLowerCase();
  { const g = document.getElementById("card-graham"); if (g) g.hidden = chave !== "graham"; }   // a calculadora de Graham só aparece na lente de Graham
  const passam = funds.filter((f) => (f.sinais || []).some((s) => s.toLowerCase().includes(chave)));
  el.innerHTML = `<div class="lobo-det-esq">
      <h3>${esc(l.nome)}</h3>
      <p class="lobo-autor">${esc(l.autor)}</p>
      <code class="lobo-formula">${esc(l.formula)}</code>
    </div>
    <div class="lobo-det-dir">
      <p><strong>O que mede.</strong> ${esc(l.o_que_mede)}</p>
      <p class="muted"><strong>Onde falha.</strong> ${esc(l.onde_falha)}</p>
      ${funds.length ? `<p class="lobo-passam"><strong>Na sua carteira:</strong> ${passam.length ? passam.map((f) => `<button class="link-btn" onclick="abrirRaioX('${esc(f.ticker)}')">${esc(f.ticker)}</button>`).join(", ") : '<span class="muted">nenhum ativo tem sinal deste lobo agora</span>'}</p>` : ""}
    </div>`;
}
document.getElementById("lobos-grid")?.addEventListener("click", (e) => {
  const b = e.target.closest("[data-lobo]");
  if (!b) return;
  window._loboSel = Number(b.dataset.lobo);
  document.querySelectorAll("#lobos-grid .lobo-aba").forEach((x, i) => { x.classList.toggle("active", i === window._loboSel); x.setAttribute("aria-selected", String(i === window._loboSel)); });
  renderLoboDetalhe();
});

function renderCriseDetalhe() {
  const c = (window._crises || [])[window._criseSel || 0];
  const el = document.getElementById("crise-detalhe");
  if (!el || !c) return;
  const indisp = c.status === "INDISPONIVEL" || c.impacto_pct == null;
  const pos = !indisp && c.impacto_rs >= 0;
  const marcos = Object.entries(c.marcos_reais || {}).map(([k, v]) => `<span class="tag">${esc(k.toUpperCase())} ${esc(v)}</span>`).join("");
  const det = (c.detalhes || []).filter((d) => d.pct != null);
  const mx = Math.max(1, ...det.map((d) => Math.abs(d.pct)));
  const barras = det.map((d) => `<div class="cr-barra"><span>${esc(d.ticker)}</span>
      <div class="cr-trilho"><i class="${d.pct >= 0 ? "pos-bg" : "neg-bg"}" style="width:${(Math.abs(d.pct) / mx) * 100}%"></i></div>
      <b class="num ${d.pct >= 0 ? "pos" : "neg"}">${d.pct >= 0 ? "+" : ""}${fmtNum(d.pct, 1)}%</b></div>`).join("");
  el.innerHTML = `<div class="cr-cabeca">
      <div><span class="cr-tipo">${esc(c.ano)} · ${esc(c.tipo)}</span><h3>${esc(c.titulo)}</h3></div>
      <div class="cr-impacto">${indisp ? '<strong class="muted">Sem dado suficiente</strong>' : `<small>Sua carteira hoje teria</small><strong class="num ${pos ? "pos" : "neg"}">${pos ? "+" : ""}${fmtNum(c.impacto_pct, 1)}%</strong><span class="num ${pos ? "pos" : "neg"}">${pos ? "+" : ""}${fmtBRL(c.impacto_rs)}</span>`}</div>
    </div>
    <div class="cr-corpo">
      <div class="cr-texto">
        <p class="cr-resumo">${esc(c.resumo)}</p>
        ${c.causas ? `<h4>Por que aconteceu</h4><p>${esc(c.causas)}</p>` : ""}
        ${c.reacao_bancos_centrais ? `<h4>O que os bancos centrais fizeram</h4><p>${esc(c.reacao_bancos_centrais)}</p>` : ""}
        ${c.comportamento_investidores ? `<h4>Como os investidores reagiram</h4><p>${esc(c.comportamento_investidores)}</p>` : ""}
        ${c.licao ? `<p class="cr-licao"><strong>Lição:</strong> ${esc(c.licao)}</p>` : ""}
      </div>
      <div class="cr-lado">
        <h4>O que mexeu no mercado</h4><div class="crise-marcos">${marcos || '<span class="muted">—</span>'}</div>
        <h4>Seus ativos naquela crise</h4>${barras || '<p class="muted">Nenhum ativo seu tem histórico nesse período.</p>'}
        <p class="muted cr-nota">${c.tempo_recuperacao_meses ? `Recuperação de referência: ~${c.tempo_recuperacao_meses} meses. ` : ""}Ativos sem histórico próprio na época usam um parecido (nível B a D da cobertura).</p>
      </div>
    </div>`;
}
document.getElementById("crises-grid")?.addEventListener("click", (e) => {
  const b = e.target.closest("[data-crise]");
  if (!b) return;
  window._criseSel = Number(b.dataset.crise);
  document.querySelectorAll("#crises-grid .crise-aba").forEach((x, i) => x.classList.toggle("active", i === window._criseSel));
  renderCriseDetalhe();
});

function renderCrisesEDocs() {
  const cr = (ESTADO.crises && ESTADO.crises.crises) || [];
  window._crises = cr;
  if (window._criseSel == null || window._criseSel >= cr.length) window._criseSel = 0;
  document.getElementById("crises-grid").innerHTML = `<div class="crise-linha" role="tablist" aria-label="Linha do tempo das crises" style="--n:${cr.length}">${cr.map((c, i) => {
    const indisp = c.status === "INDISPONIVEL" || c.impacto_pct == null;
    return `<button class="crise-aba ${i === window._criseSel ? "active" : ""}" data-crise="${i}" role="tab" title="${esc(c.titulo || "")}">
      <b class="num">${esc((String(c.ano).match(/\d{4}/) || [c.ano])[0])}</b><i aria-hidden="true"></i>
      <em class="num ${indisp ? "muted" : c.impacto_pct >= 0 ? "pos" : "neg"}">${indisp ? "sem dado" : (c.impacto_pct >= 0 ? "+" : "") + fmtNum(c.impacto_pct, 1) + "%"}</em>
      <span>${esc((c.titulo || "").split(/[(:—-]/)[0].trim().slice(0, 34))}</span></button>`;
  }).join("")}</div><div id="crise-detalhe" class="crise-detalhe"></div>`;
  renderCriseDetalhe();

  const sem = ESTADO.semelhanca || {};
  const semBox = document.getElementById("semelhanca-box");
  if (semBox) {
    if (sem.status === "CALCULADO" && (sem.periodos || []).length) {
      const par = (l) => (l || []).map((x) => `${esc(x.variavel)} ${x.atual} hoje, ${x.historico} na época`).join(" · ");
      semBox.innerHTML = `
        <div class="sm-lista">${sem.periodos.slice(0, 5).map((p) => { const normal = /normal/i.test(p.tipo || ""); return `<div class="sm-linha ${normal ? "normal" : "crise"}">
            <div class="sm-nome"><b>${esc(/^\d{4}-\d{2}$/.test(p.periodo) ? ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"][Number(p.periodo.slice(5)) - 1] + " de " + p.periodo.slice(0, 4) : p.periodo)}</b><small><i aria-hidden="true"></i>${normal ? "época normal" : "época de crise"}</small></div>
            <div class="sm-medida"><span class="sm-trilho"><u style="width:${Math.max(0, Math.min(100, Number(p.similaridade_indice) || 0))}%"></u></span><b class="num">${fmtNum(p.similaridade_indice, 0)}</b></div>
            <div class="sm-texto">${p.evolucao_posterior ? `<p><strong>O que veio depois:</strong> ${esc(p.evolucao_posterior)}</p>` : ""}
              ${(p.indicadores_semelhantes || []).length ? `<p class="muted">Parecido em: ${par(p.indicadores_semelhantes)}</p>` : ""}
              ${(p.indicadores_divergentes || []).length ? `<p class="muted">Diferente em: ${par(p.indicadores_divergentes)}</p>` : ""}</div>
          </div>`; }).join("")}</div>
        <div class="sm-legenda">
          <span><i class="sm-ponto normal"></i>Época normal</span><span><i class="sm-ponto crise"></i>Época de crise</span>
          <span>O número vai de 0 a 100: quanto maior, mais ${(sem.variaveis_utilizadas || []).length ? esc((sem.variaveis_utilizadas || []).join(", ")) : "os indicadores"} de hoje se parecem com os daquela época.</span>
          <span>${esc(sem.aviso || "Semelhança não é previsão.")}</span>
        </div>`;
    } else {
      semBox.innerHTML = `<p class="muted">${esc(sem.motivo || "Atualize os dados macro para comparar períodos.")}</p>`;
    }
  }

  const docs = ESTADO.documentos || [];
  document.getElementById("docs-list").innerHTML =
    docs.map((d) => {
      const clsN = (n) => (n === "critico" ? "tag-crit" : n === "positivo" ? "tag-ok" : "tag-hot");
      const tags = (d.alertas || []).length
        ? d.alertas.map((a) => `<span class="tag ${clsN(a.nivel)}" title="${esc(a.evidencia)}">${esc(a.rotulo)} (${a.ocorrencias}x)</span>`).join(" ")
        : '<span class="tag">Sem alertas críticos</span>';
      return `<div class="news-item">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
          <strong>[${esc(d.ticker)}] ${esc(d.titulo)}</strong>
          <button class="btn-del" data-del-doc="${d.id}" title="Remover">✕</button>
        </div>
        <div class="news-meta" style="margin:6px 0">${tags}</div>
        <div class="muted">${esc((d.trecho || "").slice(0, 220))}...</div>
      </div>`;
    }).join("") || '<p class="muted">Nenhum documento escaneado ainda.</p>';
}

let PAG_NOTICIA = 0;
function renderNoticias() {
  const q = BUSCA.toLowerCase();
  const todas = ESTADO.noticias || [];
  const busca = (n) => !q || (n.titulo + " " + n.fonte + " " + n.ticker).toLowerCase().includes(q);
  // contagem em cada filtro, para ninguém clicar num filtro vazio sem saber
  document.querySelectorAll("#tab-noticias .f-pill").forEach((b) => {
    const k = b.dataset.cat, qtd = todas.filter((n) => (k === "todas" || n.categoria === k) && busca(n)).length;
    if (!b.dataset.nome) b.dataset.nome = b.textContent.trim();
    b.innerHTML = `${esc(b.dataset.nome)} <span class="num">${qtd}</span>`;
  });
  const list = todas.filter((n) => (FILTRO_NOTICIA === "todas" || n.categoria === FILTRO_NOTICIA) && busca(n));
  const box = document.getElementById("noticias-list");
  if (!list.length) {
    box.innerHTML = `<div class="vazio-bloco"><strong>Nada ${q ? "com essa busca" : "nessa seção"} agora</strong><p>${q ? "Apague a busca lá em cima para ver tudo." : "As notícias chegam sozinhas a cada 15 minutos. Volte daqui a pouco ou veja as outras seções."}</p></div>`;
    return;
  }
  const titulo = (n) => esc(n.titulo.replace(/\s+-\s+[^-]{2,40}$/, ""));
  const selos = (n) => `${n.ticker ? `<span class="tag">${esc(n.ticker)}</span>` : ""}${(n.temas || []).slice(0, 2).map((t) => `<span class="tag tag-hot">${esc(t)}</span>`).join("")}`;
  const meta = (n) => `<div class="nt-meta"><span>${esc(n.fonte)}</span><span>${haQuanto(n.publicado_ts)}</span><span class="nt-secao">${SECAO_NOME[n.categoria] || ""}</span></div>`;
  const comVisual = list.filter((n) => n.imagem || n.ticker), semVisual = list.filter((n) => !n.imagem && !n.ticker);
  // primeira página: 1 destaque (metade da largura) + 4 ao lado + 8 embaixo. As outras: 12 (três fileiras de quatro)
  const fatias = [comVisual.slice(0, 13)];
  for (let i = 13; i < comVisual.length; i += 12) fatias.push(comVisual.slice(i, i + 12));
  PAG_NOTICIA = Math.min(Math.max(PAG_NOTICIA, 0), Math.max(fatias.length - 1, 0));
  const pagina = fatias[PAG_NOTICIA] || [];
  const temDestaque = PAG_NOTICIA === 0 && pagina.length >= 5 && pagina.some((n) => n.imagem);
  if (temDestaque) {   // destaque: a mais nova com foto que toca num tema de mercado (juros, dólar, fiscal...); sem isso, a mais nova com foto
    let i = pagina.findIndex((n) => n.imagem && (n.temas || []).length);
    if (i < 0) i = pagina.findIndex((n) => n.imagem);
    pagina.unshift(pagina.splice(i, 1)[0]);
  }
  const card = (n, i) => `<a class="nt-card${temDestaque && i === 0 ? " destaque" : ""}${n.imagem ? "" : " so-logo"}" href="${esc(n.link)}" target="_blank" rel="noopener">
      <div class="nt-foto">${visualNoticia(n)}</div>
      <div class="nt-texto">${meta(n)}<h4>${titulo(n)}</h4>${temDestaque && i === 0 && n.resumo ? `<p>${esc(n.resumo)}</p>` : ""}<div class="nt-selos">${selos(n)}</div></div>
    </a>`;
  box.innerHTML = `
    ${pagina.length ? `<div class="nt-grade">${pagina.map(card).join("")}</div>` : ""}
    ${fatias.length > 1 ? `<div class="paginador"><button type="button" class="pill-btn pill-dark" data-nt-pg="-1" ${PAG_NOTICIA === 0 ? "disabled" : ""}>Anterior</button><span>${PAG_NOTICIA + 1} de ${fatias.length} · ${comVisual.length} com imagem</span><button type="button" class="pill-btn pill-dark" data-nt-pg="1" ${PAG_NOTICIA >= fatias.length - 1 ? "disabled" : ""}>Próxima</button></div>` : ""}
    ${semVisual.length ? `<div class="nt-mais"><h4 class="nt-mais-tit">Mais manchetes</h4><div class="table-wrap" data-paginar="10"><div class="pag-lista nt-lista">${semVisual.map((n) => `<a class="nt-linha" href="${esc(n.link)}" target="_blank" rel="noopener">${meta(n)}<strong>${titulo(n)}</strong><div class="nt-selos">${selos(n)}</div></a>`).join("")}</div></div></div>` : ""}`;
  box.querySelectorAll("[data-nt-pg]").forEach((b) => (b.onclick = () => { PAG_NOTICIA += Number(b.dataset.ntPg); renderNoticias(); document.getElementById("tab-noticias").scrollIntoView({ block: "start" }); }));
  window.ligarRecolherPaginar?.(box);
}

function renderConfigs() { /* a tela de Conexões se pinta sozinha: static/conexoes.js */ }

function abrirModalAgora() { irParaAba("agora"); }
/* ---------- Impacto agora ---------- */
const AG = { dados: null, filtro: "todos", aberto: null, meu: null };
const AG_FATOR = { ibov_pct: ["Ibovespa", "%"], sp500_pct: ["S&P 500", "%"], dolar_pct: ["Dólar", "%"], brent_pct: ["Petróleo", "%"], selic_pp: ["Selic", " p.p."], minerio_pct: ["Minério de ferro", "%"], us10y_bps: ["Juros dos EUA", " p.b."] };
const agSinal = (v, casas = 2) => `${v >= 0 ? "+" : "−"}${fmtNum(Math.abs(v), casas)}`;
const agReais = (v) => `${v >= 0 ? "+" : "−"}${fmtBRL(Math.abs(v))}`;

async function carregarAgora() {
  const body = document.getElementById("agora-body");
  if (!AG.dados) body.innerHTML = '<p class="muted">Cruzando sua carteira com notícias de hoje e cenários de estresse...</p>';
  const r = await fetch("/api/agora");
  AG.dados = await r.json();
  pintarAgora();
}

function agDetalhe(s) {
  const choques = Object.entries(s.choques || {}).filter(([, v]) => Number(v)).map(([k, v]) => {
    const [nome, un] = AG_FATOR[k] || [k, ""];
    return `<span class="ag-choque"><em>${esc(nome)}</em><b class="num">${agSinal(Number(v), Number.isInteger(Number(v)) ? 0 : 1)}${un}</b></span>`;
  }).join("");
  const maior = Math.max(0.01, ...[...(s.mais_afetados || []), ...(s.mais_protegidos || [])].map((a) => Math.abs(a.impacto_pct)));
  const lista = (itens) => itens.map((a) => `<div class="ag-ativo" data-abrir-ativo="${esc(a.ticker)}">
      <span class="ag-ativo-nome"><b class="ca-tk">${esc(a.ticker)}</b><small>${esc(a.setor_nome || "")}</small></span>
      <span class="ag-ativo-barra"><i class="${a.impacto_pct >= 0 ? "pos" : "neg"}" style="width:${Math.max(2, (Math.abs(a.impacto_pct) / maior) * 100)}%"></i></span>
      <span class="ag-ativo-num num ${a.impacto_pct >= 0 ? "pos" : "neg"}">${agSinal(a.impacto_pct)}%<small>${a.impacto_rs != null ? agReais(a.impacto_rs) : ""}</small></span>
    </div>`).join("") || '<p class="muted">Nenhum ativo nesse grupo.</p>';
  // impacto de 0,00% não é perder nem segurar: sai das barras e vira uma linha só
  const mexe = (a) => Math.abs(a.impacto_pct) >= 0.005;
  const perdem = (s.mais_afetados || []).filter(mexe), seguram = (s.mais_protegidos || []).filter(mexe);
  const parados = [...(s.mais_afetados || []), ...(s.mais_protegidos || [])].filter((a) => !mexe(a)).filter((a, i, l) => l.findIndex((b) => b.ticker === a.ticker) === i);
  const medido = s.cobertura_regressao_pct != null
    ? `<p class="ag-medido">De onde vem a conta: <b>${fmtNum(s.cobertura_regressao_pct, 0)}%</b> da carteira medido pelo histórico de cada papel, <b>${fmtNum(s.cobertura_premissa_setorial_pct || 0, 0)}%</b> pela regra do setor, <b>${fmtNum(s.cobertura_formula_financeira_pct || 0, 0)}%</b> pela conta da renda fixa${s.cobertura_sem_dados_pct ? ` e <b>${fmtNum(s.cobertura_sem_dados_pct, 0)}%</b> sem dado` : ""}. O resto não é exposto a esse choque.</p>` : "";
  return `<div class="ag-detalhe">
      ${s.contexto ? `<p class="ag-contexto">${esc(s.contexto)}</p>` : ""}
      ${choques ? `<div class="ag-choques">${choques}</div>` : ""}
      <div class="ag-duas">
        <div><h5>Quem mais perde</h5>${lista(perdem)}</div>
        <div><h5>Quem segura</h5>${lista(seguram)}${parados.length ? `<p class="ag-parados">Não se mexem nesse cenário: ${parados.map((a) => esc(a.ticker)).join(", ")}.</p>` : ""}</div>
      </div>
      ${(s.alertas || []).map((a) => `<p class="ag-medido">${esc(a)}</p>`).join("")}
      ${medido}
    </div>`;
}

function pintarAgora() {
  const d = AG.dados, body = document.getElementById("agora-body");
  if (!d) return;
  const todos = [...(AG.meu ? [AG.meu] : []), ...d.simulacoes];
  const ord = d.simulacoes.slice().sort((x, y) => x.impacto_total_pct - y.impacto_total_pct);
  const pior = ord[0], melhor = ord[ord.length - 1];
  const pauta = d.simulacoes.filter((x) => x.tema_quente_hoje).length;
  const temas = (d.temas_quentes_hoje || []).map((t) => `${esc(t.tema)} (${t.mencoes})`).join(", ");
  const lista = (AG.filtro === "pauta" ? todos.filter((x) => x.tema_quente_hoje || x.meu) : todos).slice().sort((x, y) => (y.meu ? 1 : 0) - (x.meu ? 1 : 0) || x.impacto_total_pct - y.impacto_total_pct);
  const mx = Math.max(1, ...todos.map((x) => Math.abs(x.impacto_total_pct)));
  const celula = (rot, s, classe) => s ? `<button type="button" class="ag-cel" data-ag-abrir="${esc(s.id)}"><span>${rot}</span><b class="num ${classe}">${agSinal(s.impacto_total_pct)}%</b><em class="num">${agReais(s.impacto_total_rs)}</em><small>${esc(s.nome.replace(/\s*\(.*$/, ""))}</small></button>` : "";
  body.innerHTML = `
    <div class="ag-resumo">
      ${celula("Pior cenário para você", pior, pior && pior.impacto_total_pct < 0 ? "neg" : "pos")}
      ${celula("Melhor cenário para você", melhor, melhor && melhor.impacto_total_pct < 0 ? "neg" : "pos")}
      <button type="button" class="ag-cel" data-goto="noticias"><span>Em pauta hoje</span><b class="num">${pauta} de ${d.simulacoes.length}</b><em>${pauta === 1 ? "cenário ligado" : "cenários ligados"} às notícias</em><small>${temas ? `Temas: ${temas}` : "Nenhum tema crítico nas notícias agora"}</small></button>
    </div>
    <div class="ag-barra">
      <div class="seg"><button type="button" class="seg-btn ${AG.filtro === "todos" ? "on" : ""}" data-ag-filtro="todos">Todos os cenários · ${todos.length}</button><button type="button" class="seg-btn ${AG.filtro === "pauta" ? "on" : ""}" data-ag-filtro="pauta">Só os em pauta hoje · ${pauta}</button></div>
      <span class="ag-legenda"><i class="neg"></i>perde <i class="pos"></i>ganha</span>
    </div>
    <div class="ag-placar">${lista.map((x) => {
      const aberto = AG.aberto === x.id;
      return `<div class="ag-item${aberto ? " aberto" : ""}${x.meu ? " meu" : ""}">
        <button type="button" class="ag-linha" data-ag-abrir="${esc(x.id)}" aria-expanded="${aberto}">
          <span class="ag-nome">${esc(x.nome.replace(/\s*\(.*$/, ""))}${x.meu ? " <em>montado por você</em>" : x.tema_quente_hoje ? " <em>em pauta</em>" : ""}</span>
          <span class="ag-eixo"><span class="ag-neg">${x.impacto_total_pct < 0 ? `<i style="width:${(Math.abs(x.impacto_total_pct) / mx) * 100}%"></i>` : ""}</span><span class="ag-pos">${x.impacto_total_pct >= 0 ? `<i style="width:${(x.impacto_total_pct / mx) * 100}%"></i>` : ""}</span></span>
          <b class="num ${x.impacto_total_rs >= 0 ? "pos" : "neg"}">${agSinal(x.impacto_total_pct)}%</b>
          <b class="num ag-rs ${x.impacto_total_rs >= 0 ? "pos" : "neg"}">${agReais(x.impacto_total_rs)}</b>
          <span class="ag-seta" aria-hidden="true"></span>
        </button>
        ${aberto ? agDetalhe(x) : ""}
      </div>`; }).join("") || '<p class="muted ag-aviso">Nenhum cenário ligado às notícias de hoje.</p>'}</div>
    <p class="muted ag-aviso">${esc(d.aviso)}</p>`;
}

document.getElementById("agora-body").addEventListener("click", (e) => {
  const f = e.target.closest("[data-ag-filtro]");
  if (f) { AG.filtro = f.dataset.agFiltro; pintarAgora(); return; }
  const a = e.target.closest("[data-ag-abrir]");
  if (!a) return;
  const id = a.dataset.agAbrir, daCelula = a.classList.contains("ag-cel");
  AG.aberto = AG.aberto === id && !daCelula ? null : id;
  if (daCelula) AG.filtro = "todos";
  // o cenário clicado fica no mesmo lugar da tela: quem abre e fecha é o que está embaixo dele
  const antes = daCelula ? null : a.getBoundingClientRect().top;
  pintarAgora();
  const linha = document.querySelector(`.ag-linha[data-ag-abrir="${CSS.escape(id)}"]`);
  if (!linha) return;
  if (antes == null) linha.scrollIntoView({ block: "center", behavior: "smooth" });
  else window.scrollBy(0, linha.getBoundingClientRect().top - antes);
});

// Navegacao
document.querySelectorAll(".nav-item[data-area]").forEach((b) => b.addEventListener("click", () => irParaArea(b.dataset.area)));
renderSubnav("overview");
document.getElementById("subnav")?.addEventListener("click", (e) => { const b = e.target.closest("[data-subtab]"); if (b) irParaAba(b.dataset.subtab); });
document.getElementById("top-abas")?.addEventListener("click", (e) => { const b = e.target.closest("[data-subtab]"); if (b) irParaAba(b.dataset.subtab); });
// vale também para botão criado depois (painéis desenhados pelo JavaScript)
document.addEventListener("click", (e) => { const b = e.target.closest("[data-goto]"); if (b) irParaAba(b.dataset.goto); });
document.querySelectorAll("[data-area-ir]").forEach((b) => b.addEventListener("click", () => irParaArea(b.dataset.areaIr)));

document.getElementById("period-pills").addEventListener("click", (e) => {
  const p = e.target.dataset?.p;
  if (!p) return;
  PERIODO = p;
  document.querySelectorAll(".p-pill").forEach((x) => x.classList.toggle("active", x.dataset.p === p));
  renderAreaChart();
});

document.querySelectorAll("#tab-noticias .f-pill").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll("#tab-noticias .f-pill").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    FILTRO_NOTICIA = b.dataset.cat;
    PAG_NOTICIA = 0;
    renderNoticias();
  })
);

const searchInput = document.getElementById("global-search");
searchInput.addEventListener("input", () => {
  BUSCA = searchInput.value.trim();
  renderCarteira();
  renderNoticias();
  if (MERCADO) renderMercado();
});
window.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    searchInput.focus();
  }
});

document.getElementById("btn-atualizar").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.classList.add("spin");
  btn.disabled = true;
  try {
    await fetch("/api/atualizar", { method: "POST" });
    await carregarEstado();
  } finally {
    btn.classList.remove("spin");
    btn.disabled = false;
  }
});

// Cadastro de ativo: uma gaveta só, chamada de qualquer lugar (Início, card "Suas posições")
function abrirCadastroAtivo() {
  const f = document.getElementById("form-add");
  f.classList.toggle("rf", f.classe.value === "renda_fixa");
  f._abrirFicha?.();
}
window.abrirCadastroAtivo = abrirCadastroAtivo;
document.getElementById("btn-quick-add").addEventListener("click", () => { irParaAba("carteira"); abrirCadastroAtivo(); });
document.getElementById("btn-toggle-add").addEventListener("click", abrirCadastroAtivo);
// Ao dizer desde quando tem o papel, o preço daquele pregão entra no campo (a pessoa troca se pagou outro valor)
(function () {
  const f = document.getElementById("form-add"), dica = document.getElementById("add-desde-dica");
  if (!f || !dica) return;
  const padrao = dica.textContent;
  let auto = "", seq = 0;
  const hoje = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
  async function sugerir() {
    f.desde.max = hoje();
    const tk = f.ticker.value.trim().toUpperCase(), dia = f.desde.value;
    if (!tk || !dia || f.classe.value === "renda_fixa") { dica.textContent = padrao; return; }
    const n = ++seq;
    let r = {};
    try { r = await (await fetch(`/api/carteira/preco-no-dia?ticker=${encodeURIComponent(tk)}&data=${dia}`, { cache: "no-store" })).json(); } catch (_) {}
    if (n !== seq) return;
    if (!r.ok || r.preco == null) { dica.textContent = padrao; return; }
    if (!f.preco_medio.value || f.preco_medio.value === auto) { auto = Number(r.preco).toFixed(2); f.preco_medio.value = auto; }
    const pg = r.pregao || dia;
    dica.innerHTML = `${esc(tk)} fechou a <b>${fmtBRL(r.fechamento)}</b> em ${pg.slice(8, 10)}/${pg.slice(5, 7)}/${pg.slice(0, 4)}${r.ajustado
      ? `, o que dá <b>${fmtBRL(r.preco)}</b> por ação de hoje, contando desdobramentos e bonificações que vieram depois` : ""}. Se você pagou outro valor, troque o preço.`;
  }
  f.desde.addEventListener("change", sugerir);
  f.ticker.addEventListener("change", sugerir);
  f.addEventListener("reset", () => { auto = ""; seq++; dica.textContent = padrao; });
  f.desde.max = hoje();
})();
// o card "Faltam as datas" da tela de Proventos abre a gaveta com uma data por papel
document.addEventListener("click", (ev) => {
  if (ev.target.closest("#div-dashboard-box [data-fd-abrir]")) window.FaltamDatas?.abrir(() => carregarDividendos());
});
// os campos de renda fixa só aparecem quando a classe é renda fixa
document.getElementById("form-add").addEventListener("change", (e) => { const f = e.currentTarget; f.classList.toggle("rf", f.classe.value === "renda_fixa"); });
document.getElementById("form-add").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  let resp = {};
  try { resp = await (await fetch("/api/ativos", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json(); } catch (_) {}
  const tk = String(body.ticker || "").toUpperCase();
  if (resp.ok === false) { window.toast?.(resp.erro || `Não deu para salvar ${tk}. Tente de novo.`, "erro", 9000); return; }   // o que a pessoa digitou fica no formulário
  e.target.reset();
  e.target.classList.remove("rf");
  const num = (v) => Number(v || 0).toLocaleString("pt-BR", { maximumFractionDigits: 6 });
  if (resp.somou) {   // o papel já estava na carteira: somou na posição em vez de criar outra linha
    window.toast?.(`${tk} já estava na carteira: somei na posição. Agora são ${num(resp.quantidade)}, preço médio ${fmtBRL(resp.preco_medio)}.`, "ok", 9000);
    if (resp.sem_data > 0) window.toast?.(`${num(resp.sem_data)} de ${tk} ainda estão sem data. Informe em Proventos, no card "Faltam as datas".`, "info", 12000);
  } else window.toast?.(`${tk} entrou na carteira.`, "ok");
  if (resp.aviso) window.toast?.(resp.aviso, "info", 12000);
  window.CarteiraAvancada?.recarregar();   // a lista de posições volta em menos de 1 s; o resto do app atualiza em seguida
  await carregarEstado();
});
document.getElementById("tbody-ativos").addEventListener("click", async (e) => {
  const id = e.target.dataset?.del;
  if (!id) return;
  await fetch("/api/ativos/" + id, { method: "DELETE" });
  await carregarEstado();
});
document.getElementById("btn-limpar-exemplos").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  if (!b.dataset.confirma) { // apaga dados: pede um segundo clique, sem popup
    b.dataset.confirma = "1"; b.textContent = "Apagar os exemplos? Clique de novo";
    setTimeout(() => { delete b.dataset.confirma; b.textContent = "Começar do zero"; }, 5000);
    return;
  }
  await fetch("/api/ativos/limpar-exemplos", { method: "POST" });
  await carregarEstado();
  window.CarteiraAvancada?.recarregar();
});

document.getElementById("mercado-filtros").addEventListener("click", (e) => {
  const mf = e.target.dataset?.mf;
  if (!mf) return;
  FILTRO_MERCADO = mf;
  document.querySelectorAll("#mercado-filtros .f-pill").forEach((x) => x.classList.toggle("active", x.dataset.mf === mf));
  renderMercado();
});
document.getElementById("mercado-busca").addEventListener("input", (e) => {
  BUSCA_MERCADO = e.target.value.trim();
  renderMercado();
});
document.getElementById("btn-mercado-refresh").addEventListener("click", renderMercado);

document.getElementById("form-graham").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/graham", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  const box = document.getElementById("graham-result");
  box.classList.remove("hidden");
  box.innerHTML = d.valido
    ? `<strong>Valor Intrínseco (Graham): ${fmtBRL(d.valor_intrinseco)}</strong> · Margem: <strong class="${d.margem_seguranca_pct >= 0 ? "pos" : "neg"}">${fmtNum(d.margem_seguranca_pct)}%</strong><div class="muted">${esc(d.leitura)}</div>`
    : `<span class="neg">${esc(d.motivo)}</span>`;
});

document.getElementById("form-doc").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const btn = e.target.querySelector("button[type=submit]");
  btn.disabled = true;
  btn.textContent = "Escaneando...";
  try {
    const r = await fetch("/api/documentos", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json();
    if (!d.ok) alert(d.erro || "Falha ao escanear documento.");
    else e.target.reset();
    await carregarEstado();
  } finally {
    btn.disabled = false;
    btn.textContent = "Escanear documento";
  }
});
document.getElementById("docs-list").addEventListener("click", async (e) => {
  const id = e.target.dataset?.delDoc;
  if (!id) return;
  await fetch("/api/documentos/" + id, { method: "DELETE" });
  await carregarEstado();
});

["btn-agora", "btn-agora-2"].forEach((id) => document.getElementById(id)?.addEventListener("click", abrirModalAgora));
document.getElementById("btn-config").addEventListener("click", () => irParaAba("config"));
ganchoAba("agora", carregarAgora);
document.getElementById("btn-ia-enviar").addEventListener("click", async () => {
  const inp = document.getElementById("ia-pergunta");
  const out = document.getElementById("ia-resposta");
  out.classList.remove("hidden");
  out.textContent = "Consultando sua IA...";
  const r = await fetch("/api/ia", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pergunta: inp.value }) });
  const d = await r.json();
  out.textContent = d.ok ? d.resposta : d.erro;
});
document.getElementById("form-config")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  await fetch("/api/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (window.toast) window.toast("Conexões salvas neste computador.", "ok");
  await carregarEstado();
});
document.querySelectorAll("[data-close]").forEach((b) =>
  b.addEventListener("click", () => document.getElementById(b.dataset.close).classList.add("hidden"))
);

document.getElementById("tbody-fundamentos").addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-cruzar]");
  if (!btn) return;
  const tk = btn.dataset.cruzar;
  const box = document.getElementById("lentes-cruzamento");
  box.classList.remove("hidden");
  box.innerHTML = `<p class="muted">Cruzando todas as lentes dos Lobos para ${esc(tk)}...</p>`;
  const r = await fetch("/api/lentes?ticker=" + encodeURIComponent(tk));
  const d = await r.json();
  if (!d.ok) { box.innerHTML = `<p class="neg">${esc(d.erro || "Erro")}</p>`; return; }
  const m = d.metodologias || {};
  const linhas = [
    ["Benjamin Graham", m.graham?.status, m.graham?.valor_intrinseco != null ? `VI ${fmtBRL(m.graham.valor_intrinseco)} (MS ${fmtNum(m.graham.margem_seguranca_pct, 1)}%)` : (m.graham?.motivo || "—"), m.graham?.como_calculamos?.formula || ""],
    ["Warren Buffett", m.buffett?.status, `ROIC ${m.buffett?.roic_pct ?? "—"}% · Conv. Caixa ${m.buffett?.conversao_lucro_caixa ?? "—"}x · OE ${m.buffett?.owner_earnings != null ? fmtCompact(m.buffett.owner_earnings) : "—"}`, m.buffett?.como_calculamos?.formula || ""],
    ["Joseph Piotroski", m.piotroski?.status, m.piotroski?.resumo || "—", m.piotroski?.como_calculamos?.formula || ""],
    ["Edward Altman", m.altman?.status, m.altman?.z_score != null ? `Z = ${m.altman.z_score} (${m.altman.zona})` : (m.altman?.motivo || "—"), m.altman?.como_calculamos?.formula || ""],
    ["Joel Greenblatt", m.greenblatt?.status, m.greenblatt?.earnings_yield_pct != null ? `EY ${fmtNum(m.greenblatt.earnings_yield_pct, 1)}% · ROIC ${m.greenblatt.roic_pct ?? "—"}%` : (m.greenblatt?.motivo || "—"), m.greenblatt?.como_calculamos?.formula || ""],
    ["Peter Lynch", m.lynch?.status, m.lynch?.peg != null ? `PEG ${m.lynch.peg} (P/L ${m.lynch.pl} / Cresc ${m.lynch.crescimento_lpa_pct}%)` : (m.lynch?.motivo || "—"), m.lynch?.como_calculamos?.formula || ""],
    ["Décio Bazin", m.bazin?.status, m.bazin?.preco_teto != null ? `Teto ${fmtBRL(m.bazin.preco_teto)} (DY ${m.bazin.dividend_yield_pct}%${m.bazin.regua ? " · " + m.bazin.regua : ""})` : (m.bazin?.motivo || "—"), m.bazin?.como_calculamos?.substituicao || m.bazin?.como_calculamos?.formula || ""],
  ];
  if (m.fundo) linhas.unshift(["Fundo (P/VP e constância)", m.fundo.status,
    m.fundo.p_vp != null ? `P/VP ${fmtNum(m.fundo.p_vp, 2)} (${m.fundo.faixa_p_vp}) · DY 12m ${m.fundo.dy_12m_pct ?? "—"}% · ${m.fundo.anos_pagando_seguidos ?? "—"} anos pagando` : `DY 12m ${m.fundo.dy_12m_pct ?? "—"}% · ${m.fundo.motivo || ""}`,
    m.fundo.como_calculamos?.substituicao || ""]);
  const divsHtml = (d.divergencias || []).length
    ? d.divergencias.map((x) => `<div class="alert-item">${esc(x)}</div>`).join("")
    : '<p class="muted" style="font-size:12px">Sem divergências críticas detectadas entre as lentes disponíveis.</p>';
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
      <strong>Cruzamento das Lentes — ${esc(d.ticker)} (${esc(d.identidade?.companhia || "")} · ${esc(d.identidade?.setor_nome || "")})</strong>
      <button class="btn-del" onclick="document.getElementById('lentes-cruzamento').classList.add('hidden')">✕</button>
    </div>
    ${divsHtml}
    <div class="table-wrap" style="margin-top:8px"><table>
      <thead><tr><th>Metodologia</th><th>Status</th><th>Resultado</th><th>Como chegamos a esse resultado?</th></tr></thead>
      <tbody>${linhas.map(([nm, st, res, fm]) => `<tr><td><strong>${esc(nm)}</strong></td><td><span class="tag">${esc(st || "—")}</span></td><td>${esc(res)}</td><td class="muted"><code>${esc(fm)}</code></td></tr>`).join("")}</tbody>
    </table></div>
  `;
});

document.getElementById("form-choque").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries([...new FormData(e.target).entries()].filter(([, v]) => String(v).trim() !== ""));
  if (!Object.keys(body).length) { window.toast?.("Preencha pelo menos um campo do choque."); return; }
  const r = await fetch("/api/simular-choque", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  const det = (d.detalhes || []).slice().sort((a, b) => a.impacto_pct - b.impacto_pct);
  AG.meu = {
    ...d, id: "meu-choque", meu: true, nome: "Seu choque",
    contexto: "Choque montado por você. A conta usa a sensibilidade de cada papel medida no histórico e, onde não há histórico, a regra do setor.",
    choques: Object.fromEntries(Object.entries(body).map(([k, v]) => [k, Number(v)])),
    mais_afetados: det.filter((x) => x.impacto_pct < 0),
    mais_protegidos: det.filter((x) => x.impacto_pct >= 0).reverse(),
    alertas: [...(d.alertas_extrapolacao || []), ...(d.efeitos_indiretos_hipoteticos || [])],
  };
  AG.aberto = "meu-choque"; AG.filtro = "todos";
  if (!AG.dados) await carregarAgora(); else pintarAgora();
  document.querySelector('.ag-linha[data-ag-abrir="meu-choque"]')?.scrollIntoView({ block: "center", behavior: "smooth" });
});

const btnBootRet = document.getElementById("btn-bootstrap-retomar");
if (btnBootRet) {
  btnBootRet.addEventListener("click", async () => {
    await fetch("/api/rotinas", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ executar: "bootstrap" }) });
    await carregarEstado();
  });
}

// ============================================================================
// MÓDULOS V3.0 / V3.1 (Estratégias, Carteiras, Dividendos, Movs, Terminal, Backtest, Replay, Alertas)
// ============================================================================
async function carregarCarteirasUI() {
  const r = await fetch("/api/carteiras");
  const d = await r.json();
  const box = document.getElementById("carteiras-lista-box");
  if (!box) return;
  const lista = d.carteiras || [];
  // comparar só faz sentido com duas ou mais: antes disso o botão não aparece
  document.getElementById("btn-comparar-carteiras")?.classList.toggle("hidden", lista.length < 2);
  if (!lista.length) {
    box.innerHTML = '<p class="muted">Nenhuma carteira de teste ainda. Crie a primeira no botão abaixo.</p>';
    return;
  }
  box.innerHTML = `<div class="table-wrap"><table>
    <thead><tr><th></th><th>Nome</th><th>Tipo</th><th>Método</th><th class="num">Capital</th><th class="num">Ativos</th><th></th></tr></thead>
    <tbody>${lista.map((c) => `<tr>
      <td><input type="checkbox" class="chk-cart-comp" value="${c.id}" aria-label="Marcar ${esc(c.nome)} para comparar" /></td>
      <td><strong>${esc(c.nome)}</strong></td>
      <td class="muted">${esc(c.tipo)}</td>
      <td class="muted">${esc(((window._estrategias || []).find((x) => x.id === c.estrategia_id) || {}).nome || "—")}</td>
      <td class="num">${fmtBRL(c.capital_inicial)}</td>
      <td class="num">${(c.itens || []).length}</td>
      <td style="white-space:nowrap">
        <button class="pill-btn pill-dark" style="padding:3px 7px;font-size:12px" onclick="duplicarCarteiraUI(${c.id})">Duplicar</button>
        <button class="pill-btn pill-dark" style="padding:3px 7px;font-size:12px" onclick="exportarCarteiraUI(${c.id},'json')">JSON</button>
        <button class="pill-btn pill-dark" style="padding:3px 7px;font-size:12px" onclick="exportarCarteiraUI(${c.id},'csv')">CSV</button>
        <button class="btn-del" onclick="excluirCarteiraUI(${c.id})">✕</button>
      </td>
    </tr>`).join("")}</tbody></table></div>`;
}
window.duplicarCarteiraUI = async (id) => {
  await fetch("/api/carteiras/duplicar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id }) });
  await carregarCarteirasUI();
};
window.excluirCarteiraUI = async (id) => {
  await fetch(`/api/carteiras/${id}`, { method: "DELETE" });
  await carregarCarteirasUI();
};
window.exportarCarteiraUI = async (id, fmt) => {
  const r = await fetch(`/api/carteiras/exportar?id=${id}&formato=${fmt}`);
  const d = await r.json();
  const io = document.getElementById("carteira-io-box");
  if (io) io.innerHTML = d.ok
    ? `<div class="muted" style="font-size:12px;margin-bottom:4px">Exportação (${fmt.toUpperCase()}):</div><textarea rows="4" style="width:100%" readonly>${esc(d.conteudo || "")}</textarea>`
    : `<span class="neg">${esc(d.erro || "Erro")}</span>`;
};

const virgula = (t) => String(t).replace(/(\d)\.(\d)/g, "$1,$2");
async function carregarEstrategias() {
  const r = await fetch("/api/estrategias");
  const d = await r.json();
  const idf = d.identificador || {};
  const mBox = document.getElementById("estrategia-match-box");
  window._estrategias = d.estrategias || [];
  if (idf.status === "CALCULADO" && (idf.ranking || []).length) {
    const limpa = (t) => esc(virgula(String(t).replace("HHI Emissor", "Concentração por emissor (HHI)").replace("Qtd ativos", "Quantidade de ativos")));
    const n = (x) => [(x.criterios_atendidos || []).length, (x.criterios_nao_atendidos || []).length, (x.criterios_indisponiveis || []).length];
    // empate em %: vale mais quem foi conferido em mais regras
    const rk = idf.ranking.slice().sort((a, b) => b.aderencia_pct - a.aderencia_pct || n(b)[0] - n(a)[0]);
    const linha = (x) => {
      const [ok, nao, sem] = n(x);
      return `<details class="ad-linha"><summary>
          <span class="ad-nome"><strong>${esc(x.nome)}</strong><small>${esc(x.autor)}</small></span>
          <span class="ad-barra"><i style="width:${Math.max(2, x.aderencia_pct)}%"></i></span>
          <b class="num">${fmtNum(x.aderencia_pct, 0)}%</b>
          <small class="ad-conta">${ok} de ${ok + nao} ${ok + nao === 1 ? "regra" : "regras"}${sem ? ` · ${sem} sem dado` : ""}</small></summary>
        <ul class="ad-crit">
          ${(x.criterios_atendidos || []).map((c) => `<li class="ok">${limpa(c)}</li>`).join("")}
          ${(x.criterios_nao_atendidos || []).map((c) => `<li class="nao">${limpa(c)}</li>`).join("")}
          ${(x.criterios_indisponiveis || []).map((c) => `<li class="sem">${limpa(c)} (sem dado para conferir)</li>`).join("")}
        </ul>
        <button type="button" class="pill-btn pill-dark" data-pt="${esc(x.id)}">Aplicar ${esc(x.nome)} na minha carteira</button></details>`;
    };
    const top = rk[0], [tok, tnao] = n(top);
    const empate = rk.slice(1).filter((x) => x.aderencia_pct === top.aderencia_pct && n(x)[0] === tok).map((x) => x.nome);
    mBox.classList.remove("muted");
    mBox.innerHTML = `<div class="ad-topo"><span class="ad-topo-nome">${esc(top.nome)}</span><span class="ad-topo-sub">de ${esc(top.autor)} · cumpre ${tok} de ${tok + tnao} ${tok + tnao === 1 ? "regra" : "regras"} do método${empate.length ? ` · empatado com ${empate.map(esc).join(" e ")}` : ""}</span></div>
      <div class="ad-lista">${rk.slice(0, 5).map(linha).join("")}</div>
      ${rk.length > 5 ? `<details class="ad-resto"><summary>Ver os outros ${rk.length - 5} métodos</summary><div class="ad-lista">${rk.slice(5).map(linha).join("")}</div></details>` : ""}`;
  } else {
    mBox.innerHTML = '<p class="muted">Adicione ativos na Carteira para o app comparar com os métodos.</p>';
  }
  const ests = d.estrategias || [];
  const selExec = document.getElementById("sel-est-exec");
  const selCart = document.getElementById("sel-cart-estrategia");
  if (selExec && !selExec.options.length) {
    selExec.innerHTML = ests.map((e) => `<option value="${esc(e.id)}">${esc(e.nome)} (${esc(e.autor)})</option>`).join("");
  }
  if (selCart && selCart.options.length <= 1) {
    selCart.innerHTML = '<option value="">Sem método fixo</option>' + ests.map((e) => `<option value="${esc(e.id)}">${esc(e.nome)}</option>`).join("");
  }
  const grid = document.getElementById("estrategias-grid");
  if (grid && window.Panteao) {
    window.Panteao.render(grid, ests);
  } else if (grid) {
    grid.innerHTML = ests.map((e) => `<div class="lobo-card">
      <span class="tag tag-hot">${esc(e.autor)} · ${esc(e.tipo_origem)}</span>
      <h4>${esc(e.nome)}</h4>
      <code>${esc(e.formula)}</code>
      <p style="font-size:12px;margin:6px 0">${esc(e.filosofia)}</p>
      <div class="muted" style="font-size:12px">Horizonte: ${esc(e.horizonte)} · Rebal: ${esc(e.rebalanceamento)}</div>
    </div>`).join("");
  }
  await carregarCarteirasUI();
}

/* Calendário de proventos: grade do mês (seg a dom) com data-com e pagamento marcados no dia. */
const hojeLocalIso = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const CAL = { mes: hojeLocalIso().slice(0, 7), escopo: "carteira", eventos: [], dia: null };
const MESES_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const TIPO_PT = { dividendo: "Dividendo", jcp: "JCP", rendimento_fii: "Rendimento", rendimento_fiagro: "Rendimento", dividendo_internacional: "Dividendo exterior", amortizacao: "Amortização" };
function moverMesCal(delta) {
  const [a, m] = CAL.mes.split("-").map(Number);
  const d = new Date(a, m - 1 + delta, 1);
  CAL.mes = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
  CAL.dia = null;
  carregarCalendarioDiv();
}
async function carregarCalendarioDiv() {
  const box = document.getElementById("div-calendario-box");
  if (!box) return;
  const [a, m] = CAL.mes.split("-").map(Number);
  document.getElementById("cal-titulo").textContent = `${MESES_PT[m - 1]} ${a}`;
  box.classList.add("carregando");
  const r = await fetch(`/api/dividendos/calendario?mes=${CAL.mes}&escopo=${CAL.escopo}`);
  const d = await r.json();
  box.classList.remove("carregando");
  CAL.eventos = d.eventos || [];
  const porDia = {};
  const marca = (dia, tipo, ev) => { if (dia && dia.startsWith(CAL.mes)) (porDia[dia] = porDia[dia] || []).push({ tipo, ev }); };
  CAL.eventos.forEach((ev) => { marca(ev.data_com, "com", ev); marca(ev.data_pagamento, "pag", ev); if (!ev.data_com && !ev.data_pagamento) marca(ev.data_ex, "ex", ev); });
  const primeiro = new Date(a, m - 1, 1);
  const vazios = (primeiro.getDay() + 6) % 7;
  const diasMes = new Date(a, m, 0).getDate();
  const hoje = hojeLocalIso();
  const cab = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"].map((x) => `<div class="cal-sem">${x}</div>`).join("");
  let cel = "";
  for (let k = 0; k < vazios; k++) cel += '<div class="cal-cel fora"></div>';
  for (let dd = 1; dd <= diasMes; dd++) {
    const iso = `${CAL.mes}-${String(dd).padStart(2, "0")}`;
    const itens = porDia[iso] || [];
    const max = 3;
    const chips = itens.slice(0, max).map((x) => `<span class="cal-chip mk-${x.tipo}">${esc(x.ev.ticker)}</span>`).join("");
    const mais = itens.length > max ? `<span class="cal-mais">+${itens.length - max}</span>` : "";
    const fds = ((vazios + dd - 1) % 7) >= 5 ? " fds" : "";
    cel += `<button class="cal-cel${iso === hoje ? " hoje" : ""}${itens.length ? " tem" : ""}${CAL.dia === iso ? " sel" : ""}${fds}" data-dia="${iso}"><span class="cal-n">${dd}</span>${chips}${mais}</button>`;
  }
  box.innerHTML = cab + cel;
  const pagMes = CAL.eventos.filter((e) => (e.data_pagamento || "").startsWith(CAL.mes));
  const totalMes = pagMes.reduce((s, e) => s + (e.valor_liquido || 0), 0);
  renderDiaCal(CAL.dia, CAL.escopo === "carteira" && pagMes.length
    ? `${pagMes.length} ${pagMes.length === 1 ? "pagamento" : "pagamentos"} neste mês${totalMes ? ` · você recebe <strong class="num">${fmtBRL(totalMes)}</strong>` : ""}`
    : `${CAL.eventos.length} evento(s) neste mês`);
}
function renderDiaCal(dia, resumoMes) {
  const el = document.getElementById("cal-dia");
  if (!el) return;
  const lista = dia ? CAL.eventos.filter((e) => e.data_com === dia || e.data_pagamento === dia || (!e.data_com && !e.data_pagamento && e.data_ex === dia)) : CAL.eventos;
  const fmtD = (x) => (x ? `${x.slice(8, 10)}/${x.slice(5, 7)}/${x.slice(2, 4)}` : "—");
  const titulo = dia ? `Dia ${fmtD(dia)}` : (resumoMes || "");
  const linhas = lista.slice(0, dia ? 200 : 12).map((e) => `<tr>
      <td><strong>${esc(e.ticker)}</strong></td><td class="muted">${esc(TIPO_PT[e.tipo_evento] || e.tipo_evento)}</td>
      <td class="num">${fmtD(e.data_com)}</td><td class="num">${fmtD(e.data_pagamento)}</td>
      <td class="num">R$ ${fmtNum(e.valor_por_ativo, 4)}</td>
      <td class="num">${e.quantidade_elegivel === 0 || e.valor_bruto == null ? "—" : fmtBRL(e.valor_bruto)}</td>
      <td class="num">${e.quantidade_elegivel === 0 || e.imposto_retido == null ? "—" : e.imposto_retido > 0 ? "− " + fmtBRL(e.imposto_retido) : '<span class="muted">sem imposto</span>'}</td>
      <td class="num">${e.quantidade_elegivel === 0 ? '<span class="muted" title="Pelo seu extrato, você não tinha o ativo na data-com">sem direito</span>' : e.valor_liquido != null ? `<strong>${fmtBRL(e.valor_liquido)}</strong>` : "—"}</td>
      <td>${e.status_pagamento === "PAGAMENTO_CONFIRMADO" ? '<span class="tag tag-ok">pago</span>' : '<span class="tag">a pagar</span>'}</td></tr>`).join("");
  el.innerHTML = lista.length
    ? `<div class="cal-dia-cab"><strong>${titulo}</strong>${dia ? ' <button class="link-btn" id="cal-limpa-dia">ver o mês todo</button>' : ""}</div>
       <div class="table-wrap"><table><thead><tr><th>Ativo</th><th>Tipo</th><th class="num">Data-com</th><th class="num">Pagamento</th><th class="num">Por cota</th><th class="num">Sem imposto</th><th class="num">Imposto de renda</th><th class="num">Cai na conta</th><th></th></tr></thead><tbody>${linhas}</tbody></table></div>
       ${!dia && lista.length > 12 ? `<p class="muted" style="text-align:center">Mostrando 12 de ${lista.length}. Clique num dia para ver só ele.</p>` : ""}`
    : `<p class="muted" style="text-align:center">${CAL.escopo === "carteira" ? "Nenhum provento da sua carteira neste mês." : "Nenhum provento na bolsa neste mês."}</p>`;
}
document.getElementById("div-calendario-box")?.addEventListener("click", (e) => {
  const b = e.target.closest("[data-dia]");
  if (!b) return;
  CAL.dia = CAL.dia === b.dataset.dia ? null : b.dataset.dia;
  document.querySelectorAll("#div-calendario-box .cal-cel").forEach((x) => x.classList.toggle("sel", x.dataset.dia === CAL.dia));
  renderDiaCal(CAL.dia);
});
document.getElementById("cal-dia")?.addEventListener("click", (e) => { if (e.target.id === "cal-limpa-dia") { CAL.dia = null; carregarCalendarioDiv(); } });
document.getElementById("cal-ant")?.addEventListener("click", () => moverMesCal(-1));
document.getElementById("cal-prox")?.addEventListener("click", () => moverMesCal(1));
document.getElementById("cal-hoje")?.addEventListener("click", () => { CAL.mes = hojeLocalIso().slice(0, 7); CAL.dia = null; carregarCalendarioDiv(); });
document.querySelectorAll("#cal-escopo .f-pill").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("#cal-escopo .f-pill").forEach((x) => x.classList.toggle("active", x === b));
  CAL.escopo = b.dataset.escopo; CAL.dia = null; carregarCalendarioDiv();
}));

async function carregarMovimentacoesUI() {
  const r = await fetch("/api/movimentacoes");
  const d = await r.json();
  const box = document.getElementById("mov-lista-box");
  if (!box) return;
  const filtro = (document.getElementById("mov-busca")?.value || "").trim().toUpperCase();
  const movs = (d.movimentacoes || []).filter((m) => !filtro || String(m.ticker).toUpperCase().includes(filtro));
  const qtd = (v) => Number(v || 0).toLocaleString("pt-BR", { maximumFractionDigits: 4 });
  const dl = document.getElementById("mov-corretoras");
  if (dl) dl.innerHTML = (d.corretoras || []).map((c) => `<option value="${esc(c)}">`).join("");
  // a corretora separa o day trade: compra e venda sem ela ganham um "informar" que vira campo ali mesmo
  const corretoraCel = (m) => !/^(compra|venda)$/i.test(m.tipo || "") ? `<td class="muted">—</td>`
    : m.instituicao ? `<td class="mov-corretora"><button type="button" class="link-btn" data-mov-campo="corretora" data-mov-id="${m.id}" data-atual="${esc(m.instituicao)}" title="Trocar a corretora">${esc(m.instituicao)}</button></td>`
    : `<td class="mov-corretora"><button type="button" class="link-btn mov-informar" data-mov-campo="corretora" data-mov-id="${m.id}" data-atual="">informar</button></td>`;
  const custosCel = (m) => !/^(compra|venda)$/i.test(m.tipo || "") ? `<td class="num muted">—</td>`
    : `<td class="num mov-custos"><button type="button" class="link-btn ${m.custos ? "" : "mov-vazio"}" data-mov-campo="custos" data-mov-id="${m.id}" data-atual="${m.custos ? String(m.custos).replace(".", ",") : ""}" title="Custos da nota de corretagem">${m.custos ? fmtBRL(m.custos) : "informar"}</button></td>`;
  // extrato importado antes de o app guardar a corretora: reimportar o mesmo arquivo preenche, sem duplicar
  const semCorretoraB3 = (d.movimentacoes || []).filter((m) => /^(compra|venda)$/i.test(m.tipo || "") && !m.instituicao && /^B3 /.test(m.observacao || "")).length;
  let dica = document.getElementById("mov-dica-corretora");
  if (!dica) { dica = document.createElement("p"); dica.id = "mov-dica-corretora"; dica.className = "mov-dica"; box.before(dica); }
  dica.hidden = !semCorretoraB3;
  dica.innerHTML = semCorretoraB3 ? `${semCorretoraB3} ${semCorretoraB3 > 1 ? "compras e vendas vieram" : "operação veio"} do extrato da B3 antes de o app guardar a corretora. Importe o mesmo extrato de <b>Negociação</b> de novo: nada duplica e a corretora se preenche sozinha. Ela separa o day trade de cada corretora no imposto.` : "";
  box.innerHTML = `<table>
    <thead><tr><th>Data</th><th>Ativo</th><th>Operação</th><th>Corretora</th><th class="num">Quantidade</th><th class="num">Preço</th><th class="num">Total</th><th class="num">Custos da nota</th><th></th></tr></thead>
    <tbody>${movs.map((m) => `<tr>
      <td class="num mov-data">${esc(fmtDataBR(m.data))}</td><td><strong>${esc(m.ticker)}</strong>${/^posição inicial/.test(m.observacao || "") ? `<small class="mov-nota">${esc(m.observacao)}</small>` : ""}</td><td><span class="mov-tipo ${/venda/i.test(m.tipo) ? "venda" : /compra/i.test(m.tipo) ? "compra" : ""}">${esc(String(m.tipo || "").replace(/_/g, " "))}</span></td>
      ${corretoraCel(m)}<td class="num">${qtd(m.quantidade)}</td><td class="num">${fmtBRL(m.preco_unitario)}</td><td class="num">${fmtBRL((m.quantidade || 0) * (m.preco_unitario || 0))}</td>${custosCel(m)}
      <td class="num"><button type="button" class="link-btn mov-apagar" data-mov-apagar="${m.id}">apagar</button></td>
    </tr>`).join("") || `<tr><td colspan="9" class="muted">${filtro ? "Nenhum lançamento de " + esc(filtro) + "." : "Nenhuma operação lançada ainda. Importe o extrato da B3 ou lance a primeira compra."}</td></tr>`}</tbody></table>`;
  window.ligarRecolherPaginar?.(box.parentElement);
}
document.getElementById("mov-busca")?.addEventListener("input", () => carregarMovimentacoesUI());
ganchoAba("lancamentos", () => carregarMovimentacoesUI());
// apagar uma operação muda proventos e imposto: pede um segundo clique, sem popup
document.getElementById("mov-lista-box")?.addEventListener("click", (e) => {
  const c = e.target.closest("[data-mov-campo]");
  if (!c) return;
  const td = c.parentElement, id = c.dataset.movId, campo = c.dataset.movCampo;
  td.innerHTML = campo === "corretora"
    ? `<input class="mov-corretora-in" list="mov-corretoras" value="${esc(c.dataset.atual)}" placeholder="Corretora" aria-label="Corretora">`
    : `<input class="mov-corretora-in num" inputmode="decimal" value="${esc(c.dataset.atual)}" placeholder="R$ 0,00" aria-label="Custos da nota">`;
  const inp = td.querySelector("input");
  inp.focus(); inp.select();
  let feito = false;
  const salvar = async () => {
    if (feito) return; feito = true;
    const nome = inp.value.trim();
    if (nome === c.dataset.atual) { carregarMovimentacoesUI(); return; }
    const r = await (await fetch("/api/movimentacoes/detalhes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, [campo]: nome }) })).json();
    const okMsg = campo === "corretora" ? (nome ? `Corretora salva. O imposto já separa o day trade de ${r.ticker} por ela.` : "Corretora apagada.")
      : `Custos de ${fmtBRL(r.custos || 0)} salvos: entram no preço médio e no resultado da venda de ${r.ticker}.`;
    window.toast?.(r.ok ? okMsg : (r.erro || "Não deu para salvar."), r.ok ? "ok" : "erro");
    carregarMovimentacoesUI();
  };
  inp.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); salvar(); } if (ev.key === "Escape") { feito = true; carregarMovimentacoesUI(); } });
  inp.addEventListener("blur", salvar);
});
document.getElementById("mov-lista-box")?.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-mov-apagar]");
  if (!b) return;
  if (!b.dataset.confirma) { b.dataset.confirma = "1"; b.textContent = "apagar mesmo?"; b.classList.add("perigo"); setTimeout(() => { if (b.isConnected) { delete b.dataset.confirma; b.textContent = "apagar"; b.classList.remove("perigo"); } }, 4000); return; }
  await fetch(`/api/movimentacoes/${b.dataset.movApagar}`, { method: "DELETE" });
  window.toast?.("Operação apagada.", "ok");
  await carregarMovimentacoesUI();
  carregarEstado();
});


async function carregarFiltrosSalvosDiv() {
  const r = await fetch("/api/dividendos/filtros");
  const d = await r.json();
  const box = document.getElementById("div-filtros-salvos");
  if (!box) return;
  box.innerHTML = (d.filtros || []).map((f) => `<span class="tag" style="display:inline-flex;align-items:center;gap:6px">
    <a href="#" style="color:inherit;text-decoration:none" onclick='aplicarFiltroSalvoDiv(${JSON.stringify(f.criterios)});return false;'>${esc(f.nome)}</a>
    <button class="btn-del" style="padding:0 4px" onclick="excluirFiltroDivUI(${f.id})">✕</button>
  </span>`).join("");
}
window.aplicarFiltroSalvoDiv = async (crit) => {
  const form = document.getElementById("form-radar-filtros");
  if (form) {
    Object.entries(crit || {}).forEach(([k, v]) => {
      const el = form.elements[k];
      if (!el) return;
      if (el.type === "checkbox") el.checked = Boolean(v);
      else el.value = v;
    });
  }
  await carregarRadarDiv(crit || {});
};
window.excluirFiltroDivUI = async (id) => {
  await fetch(`/api/dividendos/filtros/${id}`, { method: "DELETE" });
  await carregarFiltrosSalvosDiv();
};

async function carregarRadarDiv(params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params || {}).forEach(([k, v]) => { if (v !== "" && v != null && v !== false) qs.set(k, String(v)); });
  const r = await fetch(`/api/dividendos/radar?${qs}`);
  const dr = await r.json();
  const cov = dr.cobertura_universo || {};
  const covEl = document.getElementById("div-radar-cov");
  if (covEl) {
    const pc = cov.por_classe || {};
    const tot = cov.total_universo ?? dr.total_analisados, ok = cov.validos ?? 0, conf = cov.conferir ?? 0, fila = cov.pendentes ?? 0;
    covEl.classList.remove("muted");
    covEl.innerHTML = UI.regua([
      { id: "ok", rot: "conferidos", valor: ok, tom: "pos" },
      { id: "conferir", rot: "para conferir", valor: conf, tom: "ambar" },
      { id: "fila", rot: "na fila", valor: fila },
      { id: "sem", rot: "sem dado", valor: Math.max(0, tot - ok - conf - fila) },
    ], { titulo: "Cobertura da bolsa", fmt: (f) => fmtNum(f.valor, 0) + " ativos" }) + `<p class="muted regua-nota">${fmtNum(tot, 0)} ativos da B3 · ${dr.total_filtrados} no filtro atual</p>`;
  }
  document.getElementById("div-radar-box").innerHTML = `<table>
    <thead><tr><th>Ativo</th><th>Classe</th><th>Setor</th><th class="num">Preço</th><th class="num" title="Soma dos dividendos e JCP pagos por ação nos últimos 12 meses, em reais">Pagou por ação</th><th class="num" title="O que pagou em 12 meses dividido pelo preço de hoje">Rende ao ano</th><th class="num" title="Quanto do lucro virou dividendo">Do lucro, pagou</th><th class="num" title="Preço máximo para render 6% ao ano em dividendos (método Bazin)">Preço-teto Bazin</th><th class="num" title="Quanto o preço de hoje está abaixo (positivo) ou acima (negativo) do preço-teto">Folga</th><th class="num">Piotroski</th><th>Status</th></tr></thead>
    <tbody>${(dr.itens || []).slice(0, 1000).map((x) => `<tr>
      <td><strong>${esc(x.ticker)}</strong></td>
      <td class="muted">${esc(rotuloClasse(x.classe) || "—")}</td>
      <td class="muted">${esc(x.setor_nome || "—")}</td>
      <td class="num">${x.preco != null ? fmtBRL(x.preco) : "—"}</td>
      <td class="num">${x.dpa_12m != null ? `<strong>${fmtBRL(x.dpa_12m)}</strong>` : "—"}</td>
      <td class="num">${x.dy_12m != null ? fmtNum(x.dy_12m, 2) + "%" : "—"}</td>
      <td class="num">${x.payout != null ? fmtNum(x.payout, 1) + "%" : "—"}</td>
      <td class="num">${x.preco_teto_bazin != null ? fmtBRL(x.preco_teto_bazin) : "—"}</td>
      <td class="num ${(x.margem_bazin_pct || 0) >= 0 ? "pos" : "neg"}">${x.margem_bazin_pct != null ? fmtNum(x.margem_bazin_pct, 1) + "%" : "—"}</td>
      <td class="num">${x.piotroski != null ? x.piotroski + "/9" : "—"}</td>
      <td>${x.status_dados === "VALIDO" ? '<span class="tag tag-ok">conferido</span>' : x.status_dados === "CONFERIR" ? `<span class="tag tag-hot" title="${esc(x.motivo_status || "")}">conferir</span>` : `<span class="tag">${x.status_dados === "PENDENTE_COLETA" ? "na fila" : "sem dado"}</span>`}</td>
    </tr>`).join("") || '<tr><td colspan="11" class="muted">Nenhum ativo atende aos filtros selecionados.</td></tr>'}</tbody></table>`;
}

let DIV_IND = {}, DIV_SEM_CARTEIRA = false, TRAP_FEITA = false;
async function carregarDividendos() {
  const rd = await fetch("/api/dividendos/dashboard");
  const dd = await rd.json();
  const ind = dd.indicadores || {};
  // papéis digitados sem data de compra: o valor deles é estimativa (quantidade de hoje) até a pessoa informar a data
  await window.FaltamDatas?.carregar();
  const est = dd.estimado_posicao_atual || {};
  const cardDatas = window.FaltamDatas?.cardHtml(est.recebidos_ano
    ? `Enquanto isso, os proventos deles são estimados com a quantidade de hoje: ${fmtBRL(est.recebidos_ano)} do recebido em ${new Date().getFullYear()} é estimativa, e o imposto não conta estimativa.`
    : "Sem a data de compra, os proventos desses papéis são estimados com a quantidade de hoje, e o imposto não conta estimativa.") || "";
  const pct = (v) => (v != null ? fmtNum(v, 2) + "%" : "—");
  const mensal = ((dd.series || {}).mensal || []).map((m) => m.valor);
  const fontes = ((dd.participacao || {}).por_empresa || []).map((x) => ({ id: x.chave, rot: x.chave, valor: x.valor }));
  const anual = (dd.series || {}).anual || [];
  const proximos = (dd.proximos_pagamentos || []).map((x) => Number(x.valor_liquido_brl ?? x.valor_total ?? x.valor ?? 0)).filter((v) => v > 0).slice(0, 12);
  const selic = Number(ESTADO?.carteira?.macro?.selic?.valor) || 0;
  DIV_IND = ind;
  DIV_SEM_CARTEIRA = !ESTADO?.carteira?.itens?.length;
  document.getElementById("div-dashboard-box").innerHTML = `
    ${cardDatas}
    ${UI.faixa([
      { rot: "Recebido em " + new Date().getFullYear(), val: UI.dinheiro(ind.recebidos_ano), sub: "mês a mês, últimos 12", cls: "ambar", traco: mensal.slice(-12) },
      { rot: "Média por mês", val: UI.dinheiro(ind.media_mensal_12m), sub: "cada barra é um mês", mini: UI.barras(mensal.slice(-12)) },
      { rot: "A receber", val: UI.dinheiro(ind.anunciados), sub: proximos.length ? `${proximos.length} ${proximos.length === 1 ? "pagamento anunciado" : "pagamentos anunciados"}` : "nada anunciado ainda", cls: ind.anunciados ? "pos" : "", mini: UI.barras(proximos, "pos") },
      { rot: "Rende sobre o valor atual", val: pct(ind.dy_carteira_pct), sub: selic ? `a Selic está em ${fmtNum(selic, 2)}%` : "ao ano", mini: UI.medidor(ind.dy_carteira_pct, selic) },
      { rot: "Rende sobre o custo", val: pct(ind.yoc_carteira_pct), sub: selic ? "a barra cheia é a Selic" : "ao ano", mini: UI.medidor(ind.yoc_carteira_pct, selic) },
      { rot: "Desde o início", val: UI.dinheiro(ind.acumulados), sub: anual.length ? `ano a ano, desde ${anual[0].periodo}` : "tudo já recebido", mini: UI.barras(anual.map((a) => a.valor)) },
    ])}
    <div class="ir-bloco"><span class="regua-titulo">Com e sem imposto de renda</span><div class="ir-grade">${[
        ["Recebido em " + new Date().getFullYear(), ind.recebidos_ano_bruto, ind.recebidos_ano_ir, ind.recebidos_ano],
        ["A receber", ind.anunciados_bruto, ind.anunciados_ir, ind.anunciados],
        ["Desde o início", ind.acumulados_bruto, ind.acumulados_ir, ind.acumulados],
      ].map(([rot, bruto, ir, liq]) => `<div class="ir-item"><small>${rot}</small><div class="ir-conta">
          <span><i>Sem imposto</i><b class="num">${fmtBRL(bruto ?? liq)}</b></span><em>−</em>
          <span><i>Imposto retido</i><b class="num">${fmtBRL(ir || 0)}</b></span><em>=</em>
          <span class="liq"><i>Cai na conta</i><b class="num">${fmtBRL(liq)}</b></span></div></div>`).join("")}</div>
      <p class="ir-nota">O imposto é o que a fonte pagadora já desconta (no JCP, por exemplo). Os valores do topo da tela são os que caem na conta.</p></div>
    ${fontes.length ? `<div class="regua-bloco"><span class="regua-titulo">De onde veio a sua renda</span>${UI.regua(fontes, { clicavel: true, titulo: "Renda por ativo", fmt: (f) => fmtBRL(f.valor) })}</div>` : ""}
    ${dd.modo_elegibilidade === "SIMULACAO_POSICAO_ATUAL" && !cardDatas ? `<p class="muted div-aviso">Sem compras e vendas registradas, parte da conta usa a posição de hoje. Registre o extrato para o valor exato.</p>` : ""}`;
  pintarChipsCarteira();
  simularBolaDeNeve(true);
  // a armadilha já abre com a carteira inteira auditada, do mais arriscado ao mais seguro
  auditarCarteira();
  await Promise.all([carregarCalendarioDiv(), carregarMovimentacoesUI()]);
}

function renderEstudosUI(estudos) {
  const box = document.getElementById("term-estudos-box");
  if (!box) return;
  box.innerHTML = (estudos || []).map((st) => `<div class="news-item" style="display:flex;justify-content:space-between;align-items:center">
    <div><strong>${esc(st.nome)}</strong> <span class="tag">${esc(st.tipo)}</span> <span class="muted">(${esc(st.timeframe)}) ${st.dados?.preco ? "· R$ " + st.dados.preco : ""} ${esc(st.dados?.nota || "")}</span></div>
    <button class="btn-del" onclick="excluirEstudoUI(${st.id})">✕</button>
  </div>`).join("") || '<p class="muted" style="font-size:12px">Nenhum estudo salvo para este ativo.</p>';
}
window.excluirEstudoUI = async (id) => {
  await fetch(`/api/tecnica/estudos/${id}`, { method: "DELETE" });
  await carregarTerminal();
};

let _termController = null;
let _termMultiControllers = [];
let _ativoContexto = "PETR4";

function definirAtivoContexto(ticker) {
  const tk = (ticker || "").trim().toUpperCase();
  if (!tk) return;
  _ativoContexto = tk;
  const pill = document.getElementById("ativo-contexto-pill");
  if (pill) pill.textContent = `Ativo: ${tk}`;
  const evTk = document.getElementById("ev-ticker");
  if (evTk && !evTk.dataset.userEdited) evTk.value = tk;
}
window.definirAtivoContexto = definirAtivoContexto;

function fmtDataBR(iso) {
  if (!iso) return "—";
  const s = String(iso);
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return s;
  const resto = s.length > 10 ? " " + s.slice(11, 16) : "";
  return `${m[3]}/${m[2]}/${m[1]}${resto}`;
}

async function carregarDesenhosTerminal(tk, tf) {
  try {
    const r = await fetch(`/api/desenhos?ticker=${encodeURIComponent(tk)}&timeframe=${encodeURIComponent(tf)}`);
    const d = await r.json();
    const list = d.desenhos || [];
    const box = document.getElementById("term-desenhos-v33-box");
    if (box) {
      box.innerHTML = list.length
        ? `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center"><span class="muted" style="font-size:12px">Desenhos ancorados (${list.length}):</span>${list.map((ds) => `<span class="tag" style="display:inline-flex;align-items:center;gap:5px">${esc(ds.nome || ds.tipo)}<button class="btn-del" style="padding:0 3px" onclick="excluirDesenhoV33(${ds.id})">✕</button></span>`).join("")}</div>`
        : '<span class="muted" style="font-size:12px">Nenhum desenho ancorado salvo neste ativo. Selecione uma ferramenta acima ou clique com o botão direito no gráfico.</span>';
    }
    return list;
  } catch (_) {
    return [];
  }
}
window.excluirDesenhoV33 = async (id) => {
  await fetch(`/api/desenhos/${id}`, { method: "DELETE" });
  await carregarTerminal();
};

async function carregarTerminal() {
  const tk = (document.getElementById("term-ticker")?.value || _ativoContexto || "PETR4").trim().toUpperCase();
  definirAtivoContexto(tk);
  const tf = document.getElementById("term-tf")?.value || "1D";
  const tipo = document.getElementById("term-tipo")?.value || "candle";
  const escala = document.getElementById("term-escala")?.value || "linear";
  const layoutQtd = Number(document.getElementById("term-layout")?.value || 1);
  const [r, desenhos] = await Promise.all([
    fetch(`/api/tecnica/terminal?ticker=${encodeURIComponent(tk)}&tf=${encodeURIComponent(tf)}&tipo=${encodeURIComponent(tipo)}`),
    carregarDesenhosTerminal(tk, tf),
  ]);
  const d = await r.json();
  const meta = document.getElementById("term-meta");
  renderEstudosUI(d.estudos || []);
  if (!d.ok || !d.candles?.length) {
    document.getElementById("terminal-canvas").style.display="none";
    document.getElementById("term-multi-grid").classList.add("hidden");
    document.getElementById("term-ind-strip").textContent="";
    if(meta) meta.textContent=d.erro||"Sem dados para este ativo e período.";
    return;
  }
  document.getElementById("terminal-canvas").style.display="block";
  if (meta) meta.textContent = `${d.ticker} · ${d.timeframe} · ${d.candles.length} candles · Scroll = zoom · Arrastar = mover · Botão direito = ações`;

  const opts = {
    modo: tipo,
    escala,
    sma: document.getElementById("chk-ind-sma")?.checked !== false,
    ema: !!document.getElementById("chk-ind-ema")?.checked,
    bollinger: !!document.getElementById("chk-ind-bb")?.checked,
    vwap: !!document.getElementById("chk-ind-vwap")?.checked,
    drawings: desenhos,
    onSaveDrawing: async (des) => {
      const resp = await fetch("/api/desenhos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ticker: tk,
          timeframe: tf,
          tipo: des.tipo,
          nome: des.nome,
          pontos: des.pontos,
          estilo: des.estilo || {},
        }),
      });
      const saved = await resp.json();
      if (saved.ok && saved.id) des.id = saved.id;
      await carregarDesenhosTerminal(tk, tf);
    },
    onDeleteDrawing: async (id) => {
      await fetch(`/api/desenhos/${id}`, { method: "DELETE" });
      await carregarDesenhosTerminal(tk, tf);
    },
    onRulerMeasure: (m) => {
      const el = document.getElementById("term-regua-readout");
      if (el) {
        el.classList.remove("hidden");
        el.textContent = `Régua: ${fmtDataBR(m.p1.t)} → ${fmtDataBR(m.p2.t)} · ${m.bars} barras · ${m.diff >= 0 ? "+" : ""}R$ ${m.diff.toFixed(2)} (${m.pct >= 0 ? "+" : ""}${m.pct.toFixed(2)}%)`;
      }
    },
    onContextAction: (acao, ctxData) => {
      document.getElementById("ev-tf").value = tf;
      if (acao === "criar_alerta") {
        document.getElementById("ev-logica").value = "E";
        irParaAba("regra"); abrirConstrutorRegra();
        _evCondicoes = [
          { campo: "fechamento", operador: ">", valor: Number(ctxData.price.toFixed(2)) },
          { campo: "volume_relativo_20", operador: ">", valor: 1.5 },
        ];
        const nm = document.getElementById("ev-nome");
        if (nm) nm.value = `Rompimento ${tk} acima de R$ ${ctxData.price.toFixed(2)}`;
        const tkInp = document.getElementById("ev-ticker");
        if (tkInp) tkInp.value = tk;
        renderEvCondicoes();
        document.getElementById("ev-nome").scrollIntoView({block:"center"});
      } else if (acao === "iniciar_replay") {
        irParaAba("simulacao");
        const f = document.getElementById("form-replay");
        if (f) {
          f.elements.ticker.value = tk;
          if(f.elements.timeframe) f.elements.timeframe.value=tf;
          if (ctxData.date) f.elements.data_inicio.value = String(ctxData.date).slice(0, 10);
          f.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
        }
      } else if (acao === "usar_estrategia") {
        irParaAba("regra"); abrirConstrutorRegra();
        _evCondicoes.push({ campo: "fechamento", operador: ">", valor: Number(ctxData.price.toFixed(2)) });
        const tkInp = document.getElementById("ev-ticker");
        if (tkInp) tkInp.value = tk;
        renderEvCondicoes();
      }
    },
    onViewChange: (vs, ve) => {
      _termMultiControllers.forEach((ctrl) => ctrl.syncView(vs, ve));
    },
  };

  if (window.renderTerminalChart) {
    _termController = window.renderTerminalChart(document.getElementById("terminal-canvas"), d, opts);
  }

  // Multi-gráfico sincronizado (2 ou 4)
  const mGrid = document.getElementById("term-multi-grid");
  _termMultiControllers = [];
  if (mGrid) {
    if (layoutQtd > 1) {
      mGrid.classList.remove("hidden");
      const extras = ["VALE3", "ITUB4", "WEGE3"].filter((x) => x !== tk).slice(0, layoutQtd - 1);
      mGrid.innerHTML = extras.map((etk, i) => `<div><div class="muted" style="font-size:12px;margin-bottom:4px">${esc(etk)} (${esc(tf)} · sincronizado)</div><canvas id="term-sub-${i}"></canvas></div>`).join("");
      for (let i = 0; i < extras.length; i++) {
        try {
          const rs = await fetch(`/api/tecnica/terminal?ticker=${encodeURIComponent(extras[i])}&tf=${encodeURIComponent(tf)}&tipo=${encodeURIComponent(tipo)}`);
          const ds = await rs.json();
          if (ds.ok && window.renderTerminalChart) {
            const subCtrl = window.renderTerminalChart(document.getElementById(`term-sub-${i}`), ds, { modo: tipo, escala, sma: opts.sma });
            if (subCtrl) _termMultiControllers.push(subCtrl);
          }
        } catch (_) {}
      }
    } else {
      mGrid.classList.add("hidden");
      mGrid.innerHTML = "";
    }
  }

  const ind = d.indicadores || {};
  const ult = (arr) => (arr && arr.length ? arr[arr.length - 1] : null);
  document.getElementById("term-ind-strip").innerHTML = `RSI(14): <strong>${ult(ind.rsi) ?? "—"}</strong> · MACD: <strong>${ult(ind.macd?.macd) ?? "—"}</strong> · ADX(14): <strong>${ult(ind.adx_dmi?.adx) ?? "—"}</strong> · ATR(14): <strong>${ult(ind.atr) ?? "—"}</strong> · Vol Rel: <strong>${ult(ind.volume_relativo) ?? "—"}x</strong>`;
  const pads = (d.padroes && d.padroes.ocorrencias) || [];
  document.getElementById("term-padroes-box").innerHTML = pads.slice(-5).map((p) => `<span class="tag tag-hot">${esc(p.padrao)} (${esc(fmtDataBR(p.data_confirmacao))})</span>`).join(" ") || '<span class="muted">Nenhum padrão recente detectado.</span>';
}

async function carregarContaVirtual() {
  const r = await fetch("/api/trading/conta");
  const d = await r.json();
  const box = document.getElementById("trading-conta-box");
  if (!box) return;
  box.innerHTML = `<div class="muted" style="font-size:12px;margin-bottom:6px">${esc(d.aviso)}</div>
    <div>Saldo virtual: <strong>${fmtBRL(d.conta?.saldo_disponivel)}</strong> · Resultado realizado: <strong>${fmtBRL(d.resultado_realizado_total)}</strong> · Abertas: ${(d.abertas || []).length}</div>`;
}

async function carregarAlertas() {
  const [r, rf, rc] = await Promise.all([
    fetch("/api/alertas"),
    fetch("/api/notificacoes/fila?limite=30"),
    fetch("/api/notificacoes/canais"),
  ]);
  const d = await r.json();
  const df = await rf.json();
  const dc = await rc.json();

  const rBox = document.getElementById("alertas-regras-box");
  if (rBox) {
    rBox.innerHTML = (d.regras || []).map((rg) => `<span class="tag" style="margin:2px;display:inline-flex;align-items:center;gap:6px">
      ${esc(rg.tipo === "regra_visual" ? (rg.resumo_regra || "Regra Visual") : rg.tipo)}${rg.ticker ? ` (${esc(rg.ticker)})` : ""} · ${esc(rg.parametros?.timeframe || "")} · ${esc(rg.canal === "app+smtp" ? "E-mail e app" : rg.canal || "app")} · ${rg.intervalo_min}m
      <button class="btn-del" style="padding:0 4px" onclick="excluirRegraAlertaUI(${rg.id})">✕</button>
    </span>`).join("") || '<span class="muted" style="font-size:12px">Nenhuma regra configurada ainda.</span>';
  }
  const box = document.getElementById("alertas-box");
  if (box) {
    box.innerHTML = (d.disparos || []).map((a) => `<div class="news-item"><strong>[${esc(a.ticker || "MERCADO")}] ${esc(a.titulo)}</strong> <span class="tag">${esc(a.tipo)}</span><div class="muted">${esc(a.mensagem)} · ${esc(fmtDataBR(a.criado_em))}</div></div>`).join("") || '<p class="muted">Nenhum alerta disparado ainda.</p>';
  }
  const fBox = document.getElementById("alertas-fila-box");
  if (fBox) {
    const fila = df.fila || [];
    fBox.innerHTML = `<table><thead><tr><th>Canal</th><th>Destino</th><th>Assunto</th><th>Status</th><th>Tentativas</th><th>Atualizado</th></tr></thead><tbody>${fila.map((it) => `<tr>
      <td><span class="tag">${esc(it.canal)}</span></td>
      <td class="muted">${esc(it.destino)}</td>
      <td>${esc(it.assunto)}${it.ultimo_erro ? `<div class="neg" style="font-size:12px">${esc(it.ultimo_erro)}</div>` : ""}</td>
      <td><span class="tag ${it.status === "entregue" || it.status === "aceito_provedor" ? "tag-ok" : it.status === "falha" ? "tag-crit" : "tag-hot"}">${esc(it.canal==="whatsapp_simulado"?"Simulado":({aceito_provedor:"Aceito pelo servidor",enviando:"Enviando",pendente:"Pendente",resultado_incerto:"Confirme na caixa de e-mail",falha:"Falhou"})[it.status]||it.status)}</span></td>
      <td class="num">${it.tentativas}</td>
      <td class="muted">${esc(fmtDataBR(it.atualizado_em))}</td>
    </tr>`).join("") || '<tr><td colspan="6" class="muted">Fila vazia.</td></tr>'}</tbody></table>`;
  }
  const smtpCfg = dc.canais?.smtp;
  const stBox = document.getElementById("smtp-status-box");
  if (stBox && smtpCfg && !stBox.dataset.feedback) {
    const f=document.getElementById("form-smtp-config");
    if(!f.dataset.loaded && !f.contains(document.activeElement)) {
      for(const k of ["host","porta","usuario","seguranca"]) if(smtpCfg.config?.[k]) f.elements[k].value=smtpCfg.config[k];
      f.dataset.loaded="1";
    }
    stBox.textContent = `${smtpCfg.habilitado?"SMTP ativo":"E-mail pausado. Revise os destinatários e salve para reativar"} · ${smtpCfg.config?.host || "—"}:${smtpCfg.config?.porta || 587} (${(smtpCfg.config?.seguranca || "starttls").toUpperCase()}) · Senha: ${smtpCfg.tem_segredo ? `protegida (${smtpCfg.armazenamento_segredo})` : "não informada"}`;
  }
}
window.excluirRegraAlertaUI = async (id) => {
  await fetch(`/api/alertas/regras/${id}`, { method: "DELETE" });
  await carregarAlertas();
};

document.getElementById("btn-estrategias-reload")?.addEventListener("click", carregarEstrategias);
document.getElementById("btn-div-reload")?.addEventListener("click", carregarDividendos);
document.getElementById("btn-term-load")?.addEventListener("click", carregarTerminal);

document.getElementById("form-estrategia-exec")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const raw = Object.fromEntries(new FormData(e.target).entries());
  const params = {};
  for (const k of ["pl_max", "pvp_max", "dy_min", "roic_min", "top_n"]) {
    if (raw[k] !== "" && raw[k] != null) params[k] = Number(raw[k]);
  }
  const r = await fetch("/api/estrategias/executar", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ estrategia_id: raw.estrategia_id, tickers: raw.tickers || "", parametros: params }),
  });
  const d = await r.json();
  const out = document.getElementById("est-exec-result");
  const est = (window._estrategias || []).find((x) => x.id === raw.estrategia_id) || { nome: raw.estrategia_id, autor: "" };
  const aloc = d.alocacao || {}, falt = d.dados_faltantes || [];
  const exc = (d.excluidos || []).filter((x) => !falt.includes(x.ticker));          // o método olhou e barrou
  const semDado = [...new Set([...(d.excluidos || []).filter((x) => falt.includes(x.ticker)).map((x) => x.ticker), ...falt])]; // não deu para olhar
  const aprov = Object.keys(aloc).length ? Object.entries(aloc).sort((a, b) => b[1] - a[1]) : (d.selecionados || []).map((t) => [t, null]);
  const onde = raw.tickers ? "nos ativos que você escolheu" : "na sua carteira";
  const pl = (q, um, varios) => `${q} ${q === 1 ? um : varios}`;
  const frase = aprov.length
    ? `${esc(est.nome)} ficaria com <strong>${pl(aprov.length, "ativo", "ativos")}</strong>${exc.length ? ` e barraria ${exc.length}` : ""}.`
    : `Nenhum ativo passou nas regras de ${esc(est.nome)}.`;
  const tk = (t) => `<button type="button" class="mr-tk" onclick="abrirRaioX('${esc(t)}')"><b>${esc(t)}</b></button>`;
  out.innerHTML = `
    <div class="mr-cab"><div><small>${esc(est.autor || "Método")} · aplicado ${onde}</small><h3>${frase}</h3>
      ${est.filosofia ? `<p class="mr-filo">${esc(est.filosofia)}</p>` : ""}</div>
      <button type="button" class="ficha-x" id="btn-mr-fechar" aria-label="Fechar resultado">×</button></div>
    <div class="mr-cols">
      <div><h4>Passaram <span>${aprov.length}</span></h4>
        ${aprov.length ? `<ul class="mr-lista">${aprov.map(([t, v]) => `<li>${tk(t)}${v != null ? `<span class="mr-peso"><i style="width:${Math.round(v * 100)}%"></i></span><em class="num">${fmtNum(v * 100, 1)}%</em>` : "<span></span><em></em>"}</li>`).join("")}</ul>
        <p class="muted mr-nota">A barra é o peso que o método daria a cada um.</p>` : `<p class="muted">Nenhum dos ativos avaliados cumpre as regras hoje.</p>`}</div>
      <div><h4>Barrados pelo método <span>${exc.length}</span></h4>
        ${exc.length ? `<ul class="mr-lista fora">${exc.map((x) => `<li>${tk(x.ticker)}<span class="mr-motivo">${esc(virgula(x.motivo || "não atende às regras"))}</span></li>`).join("")}</ul>` : '<p class="muted">Nenhum ativo foi barrado.</p>'}
        ${semDado.length ? `<h4 class="mr-sem">Não deu para avaliar <span>${semDado.length}</span></h4>
          <p class="mr-semlista">${semDado.map(tk).join("")}</p>
          <p class="muted mr-nota">Faltam os números que este método usa (comum em renda fixa, fundos e ETFs).</p>` : ""}</div>
    </div>
    ${(est.criterios_selecao || []).length ? `<details class="mr-regras"><summary>As regras deste método</summary>
      <p><strong>Para entrar:</strong> ${est.criterios_selecao.map(esc).join(" · ")}</p>
      ${(est.criterios_exclusao || []).length ? `<p><strong>Fica de fora se:</strong> ${est.criterios_exclusao.map(esc).join(" · ")}</p>` : ""}
      ${est.limitacoes ? `<p><strong>Onde o método falha:</strong> ${esc(est.limitacoes)}</p>` : ""}
      ${d.frequencia_dias ? `<p class="muted">O método revisa a carteira a cada ${d.frequencia_dias} dias.</p>` : ""}</details>` : ""}`;
  const card = document.getElementById("est-resultado");
  card.classList.remove("hidden");
  card.scrollIntoView({ behavior: "smooth", block: "start" });
});

document.getElementById("form-carteira-nova")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const raw = Object.fromEntries(new FormData(e.target).entries());
  const itens = (raw.itens_texto || "").split(",").map((s) => s.trim()).filter(Boolean).map((p) => {
    const [tk, qtd, pm, peso] = p.split(":").map((x) => x.trim());
    return { ticker: (tk || "").toUpperCase(), quantidade: Number(qtd || 0), preco_medio: Number(pm || 0), peso_alvo_pct: Number(peso || 0) };
  }).filter((x) => x.ticker);
  await fetch("/api/carteiras", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nome: raw.nome, tipo: raw.tipo, capital_inicial: Number(raw.capital_inicial || 10000), estrategia_id: raw.estrategia_id || "", benchmark: raw.benchmark || "IBOV", itens }),
  });
  e.target.reset();
  await carregarCarteirasUI();
});

document.getElementById("btn-comparar-carteiras")?.addEventListener("click", async () => {
  const ids = Array.from(document.querySelectorAll(".chk-cart-comp:checked")).map((el) => Number(el.value));
  const box = document.getElementById("carteiras-comparacao-box");
  if (ids.length < 2) { box.innerHTML = '<p class="muted">Marque pelo menos duas carteiras na lista acima.</p>'; return; }
  const r = await fetch("/api/carteiras/comparar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
  const d = await r.json();
  box.innerHTML = d.ok
    ? `<div class="table-wrap"><table><thead><tr><th>Carteira</th><th>Estratégia</th><th class="num">Capital</th><th class="num">Qtd Ativos</th><th class="num">HHI</th></tr></thead><tbody>${(d.comparacao || []).map((c) => `<tr><td><strong>${esc(c.nome)}</strong></td><td class="muted">${esc(c.estrategia_id || "—")}</td><td class="num">${fmtBRL(c.capital_inicial)}</td><td class="num">${c.qtd_ativos}</td><td class="num">${fmtNum(c.hhi_pesos, 0)}</td></tr>`).join("")}</tbody></table></div>`
    : `<span class="neg">${esc(d.erro || "Falha ao comparar")}</span>`;
});

document.getElementById("form-carteira-importar")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/carteiras/importar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  document.getElementById("carteira-io-box").innerHTML = d.ok ? `<span class="pos">Carteira importada (#${d.id})!</span>` : `<span class="neg">${esc(d.erro || "Erro")}</span>`;
  await carregarCarteirasUI();
});


/* ---------- Proventos: atalhos com os ativos da carteira ---------- */
const itensCarteira = () => (ESTADO?.carteira?.itens || []).filter((i) => i.classe !== "renda_fixa");
function pintarChipsCarteira() {
  const chips = (acao) => itensCarteira().map((i) => `<button type="button" class="pv-chip" data-${acao}="${esc(i.ticker)}">${window.logoHtml ? window.logoHtml(i.ticker) : ""}${esc(i.ticker)}</button>`).join("");
  const pv = document.getElementById("pv-chips");
  if (pv) pv.innerHTML = chips("pv-tk") || '<span class="muted">Nenhum ativo de bolsa na carteira ainda.</span>';
}

/* Provento manual: ao escolher o ativo, busca os últimos anúncios dele e deixa preencher com um clique */
const PV = { pedido: 0 };
const dataIso = (n) => (n ? `${String(n).slice(0, 4)}-${String(n).slice(4, 6)}-${String(n).slice(6, 8)}` : "");
const TIPO_PV = { dividendo: "Dividendo", jcp: "JCP", rendimento: "Rendimento", amortizacao: "Amortização" };
function pvTotal() {
  const f = document.getElementById("form-provento-novo"), el = document.getElementById("pv-total");
  const tk = f.ticker.value.trim().toUpperCase(), v = Number(f.valor_por_ativo.value) || 0;
  const pos = itensCarteira().find((i) => i.ticker === tk);
  if (!tk || !v) { el.hidden = true; return; }
  el.hidden = false;
  el.innerHTML = pos
    ? `<span>Você tem ${fmtNum(pos.quantidade, 0)} ${pos.quantidade === 1 ? "unidade" : "unidades"} de ${esc(tk)} hoje</span><b class="num">${fmtBRL(pos.quantidade * v)}</b><small>${fmtNum(pos.quantidade, 0)} × R$ ${fmtNum(v, v < 0.1 ? 4 : 2)}, antes de imposto. O valor gravado usa a quantidade que você tinha na data-com.</small>`
    : `<span>${esc(tk)} não está na sua carteira hoje</span><b class="num">—</b><small>O provento fica registrado; o total depende de quantas unidades você tinha na data-com.</small>`;
}
async function pvEscolher(tk) {
  const f = document.getElementById("form-provento-novo"), box = document.getElementById("pv-sugestoes");
  tk = String(tk || "").trim().toUpperCase();
  f.ticker.value = tk;
  document.querySelectorAll("#pv-chips .pv-chip").forEach((b) => b.classList.toggle("on", b.dataset.pvTk === tk));
  pvTotal();
  if (!/^[A-Z0-9]{4,7}$/.test(tk)) { box.hidden = true; return; }
  const id = ++PV.pedido;
  box.hidden = false;
  box.innerHTML = '<p class="muted">Buscando os últimos anúncios…</p>';
  try {
    const r = await (await fetch("/api/bolsa/ultimos-proventos?ticker=" + encodeURIComponent(tk))).json();
    if (id !== PV.pedido) return;
    const itens = (r.ok && r.itens) || [];
    box.innerHTML = itens.length
      ? `<span>Últimos anúncios de ${esc(tk)} na memória da bolsa. Clique para preencher:</span>${itens.slice(0, 5).map((x, i) => `<button type="button" class="pv-sug" data-pv-sug="${i}">
          <b>${TIPO_PV[x.tipo] || esc(x.tipo)}</b><span class="num">R$ ${fmtNum(x.valor, x.valor < 0.1 ? 4 : 2)} por unidade</span>
          <small>com ${x.data_com ? fmtDataBR(dataIso(x.data_com)) : "—"} · paga ${x.pagamento ? fmtDataBR(dataIso(x.pagamento)) : "sem data"}</small></button>`).join("")}`
      : `<p class="muted">Não achei anúncio de ${esc(tk)} na memória da bolsa. Preencha os campos com o aviso da empresa.</p>`;
    PV.itens = itens;
  } catch (e) { box.hidden = true; }
}
(function () {
  const f = document.getElementById("form-provento-novo");
  if (!f) return;
  let t = null;
  f.ticker.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => pvEscolher(f.ticker.value), 400); });
  f.valor_por_ativo.addEventListener("input", pvTotal);
  f.addEventListener("click", (e) => {
    const c = e.target.closest("[data-pv-tk]");
    if (c) { pvEscolher(c.dataset.pvTk); return; }
    const sg = e.target.closest("[data-pv-sug]");
    if (!sg) return;
    const x = PV.itens[Number(sg.dataset.pvSug)];
    const hoje = Number(new Date().toISOString().slice(0, 10).replace(/-/g, ""));
    f.tipo_evento.value = x.tipo === "rendimento" ? "rendimento_fii" : x.tipo;   // o seletor da tela acompanha (fluido.js)
    f.tipo_evento.dispatchEvent(new Event("change", { bubbles: true }));
    f.valor_por_ativo.value = x.valor;
    f.data_com.value = dataIso(x.data_com);
    f.data_ex.value = dataIso(x.data_ex);
    f.data_pagamento.value = dataIso(x.pagamento);
    f.status.value = x.pagamento && x.pagamento <= hoje ? "PAGAMENTO_CONFIRMADO" : "PAGAMENTO_ANUNCIADO";
    f.status.dispatchEvent(new Event("change", { bubbles: true }));
    f.querySelectorAll(".pv-sug").forEach((b) => b.classList.toggle("on", b === sg));
    pvTotal();
  });
  f.addEventListener("ficha:abriu", () => { pintarChipsCarteira(); pvTotal(); });
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target).entries());
    const r = await fetch("/api/dividendos/proventos", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json();
    window.toast?.(d.ok ? `Provento de ${d.ticker} salvo.` : (d.erro || "Não deu para salvar o provento."), d.ok ? "ok" : "erro");
    if (d.ok) { e.target.reset(); document.getElementById("pv-sugestoes").hidden = true; document.getElementById("pv-total").hidden = true; }
    await carregarDividendos();
  });
})();

document.getElementById("form-mov-nova")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const d = await (await fetch("/api/movimentacoes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  if (!d.ok) { window.toast?.(d.erro || "Não deu para lançar.", "erro"); return; }
  const pos = d.posicao;
  window.toast?.(pos ? (pos.zerou ? `${d.ticker}: posição zerada, saiu da carteira.` : `${d.ticker} lançado. Posição: ${Number(pos.quantidade).toLocaleString("pt-BR")} a preço médio ${fmtBRL(pos.preco_medio)}.`) : `${d.ticker} lançado.`, "ok");
  e.target.reset();
  await carregarMovimentacoesUI();
  carregarEstado();
});

document.getElementById("form-mov-csv")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const d = await (await fetch("/api/movimentacoes/csv", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  const partes = [`${d.importados} ${d.importados === 1 ? "linha entrou" : "linhas entraram"}`];
  if (d.repetidas) partes.push(`${d.repetidas} já ${d.repetidas === 1 ? "estava" : "estavam"} no livro`);
  if (d.erros) partes.push(`${d.erros} com problema`);
  toast(partes.join(", ") + "." + (d.detalhes?.length ? " " + d.detalhes.slice(0, 3).join(" ") : ""), d.erros ? "erro" : "ok", d.erros ? 9000 : 4200);
  if (!d.erros) e.target.reset();
  await carregarMovimentacoesUI();
});

document.getElementById("mov-b3-arquivo")?.addEventListener("change", async (e) => {
  const f = e.target.files?.[0];
  const out = document.getElementById("mov-b3-resultado");
  if (!f) return;
  out.innerHTML = '<p class="muted">Lendo o extrato…</p>';
  const b64 = await new Promise((ok, erro) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = erro; r.readAsDataURL(f); });
  const d = await (await fetch("/api/movimentacoes/b3", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ arquivo: b64 }) })).json();
  e.target.value = "";
  if (!d.ok) { out.innerHTML = `<p class="neg">${esc(d.erro || "Não consegui ler o arquivo.")}</p>`; return; }
  const fmtQ = (v) => v == null ? "—" : Number(v).toLocaleString("pt-BR", { maximumFractionDigits: 4 });
  out.innerHTML = `<p class="pos">${esc(f.name)} (${d.formato === "negociacao" ? "Negociação" : "Movimentação"}): ${d.importadas} movimentações novas${d.repetidas ? `, ${d.repetidas} já estavam no livro` : ""}${d.precos_corrigidos ? `, ${d.precos_corrigidos} ${d.precos_corrigidos > 1 ? "frações vendidas em leilão ganharam" : "fração vendida em leilão ganhou"} o preço que estava faltando` : ""}${d.proventos_do_extrato ? `, ${d.proventos_do_extrato} ${d.proventos_do_extrato > 1 ? "proventos que caíram na conta passaram" : "provento que caiu na conta passou"} a conferir a declaração` : ""}.</p>
    ${d.posicao_digitada_substituida?.length ? `<p class="muted">${d.posicao_digitada_substituida.map(esc).join(", ")}: a posição que você digitou à mão deu lugar às compras do extrato${d.posicao_digitada_mantida?.length ? `; ficou com a data que você informou só a parte de antes do extrato (${d.posicao_digitada_mantida.map(esc).join(", ")})` : ""}.</p>` : ""}
    ${d.problemas.length ? `<ul class="b3-lista neg">${d.problemas.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
    ${d.divergencias.length ? `<p class="muted">Posição pelo extrato diferente da carteira cadastrada (a carteira não foi mexida):</p>
      <ul class="b3-lista">${d.divergencias.map((x) => `<li><b>${esc(x.ticker)}</b>: extrato ${fmtQ(x.extrato)} · carteira ${fmtQ(x.carteira)}</li>`).join("")}</ul>
      <p><button class="pill-btn pill-orange" type="button" onclick="montarCarteiraDoExtrato(this)">Montar minha carteira com o extrato</button>
      <span class="muted"> tira os ativos de exemplo e usa quantidade e preço médio do extrato (renda fixa e o que você cadastrou à mão fora do extrato ficam)</span></p>
      <p class="muted">Se o extrato não cobre desde a primeira compra, registre as compras antigas à mão acima.</p>` : ""}
    ${d.ignoradas.length ? `<details class="b3-ign"><summary>${d.ignoradas.reduce((a, x) => a + x.linhas, 0)} linhas ignoradas</summary><ul class="b3-lista">${d.ignoradas.map((x) => `<li>${esc(x.motivo)}: ${x.linhas}</li>`).join("")}</ul></details>` : ""}`;
  await carregarMovimentacoesUI();
  await carregarCalendarioDiv();
});

document.getElementById("form-radar-filtros")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const params = Object.fromEntries(fd.entries());
  await carregarRadarDiv(params);
});

document.getElementById("btn-salvar-filtro-div")?.addEventListener("click", async () => {
  const nome = (document.getElementById("inp-nome-filtro-div")?.value || "Meu Filtro").trim();
  const fd = new FormData(document.getElementById("form-radar-filtros"));
  const criterios = Object.fromEntries(fd.entries());
  await fetch("/api/dividendos/filtros", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ nome, criterios }) });
  await carregarFiltrosSalvosDiv();
});

document.getElementById("btn-radar-coletar")?.addEventListener("click", async (e) => {
  e.target.disabled = true;
  e.target.textContent = "Coletando lote B3...";
  try {
    await fetch("/api/dividendos/radar/atualizar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lote: 15 }) });
    await carregarRadarDiv();
  } finally {
    e.target.disabled = false;
    e.target.textContent = "Coletar próximo lote B3";
  }
});

document.getElementById("form-csv-ohlcv")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/tecnica/csv", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  document.getElementById("csv-ohlcv-result").innerHTML = d.ok
    ? `<span class="pos">Importados ${d.importados} candles em <code>${esc(d.tabela)}</code> (${esc(d.ticker)} · ${esc(d.timeframe)} · total armazenado: ${d.total_armazenado ?? d.importados}).</span>`
    : `<span class="neg">${esc(d.erro || "Erro na importação")}</span>`;
});

document.getElementById("form-estudo-novo")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const raw = Object.fromEntries(new FormData(e.target).entries());
  const tk = (document.getElementById("term-ticker")?.value || "PETR4").trim().toUpperCase();
  const tf = document.getElementById("term-tf")?.value || "1D";
  await fetch("/api/tecnica/estudos", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ticker: tk, timeframe: tf, nome: raw.nome, tipo: raw.tipo, dados: { preco: raw.preco ? Number(raw.preco) : null, nota: raw.nota || "" } }),
  });
  e.target.reset();
  await carregarTerminal();
});

document.getElementById("btn-radar-tec")?.addEventListener("click", async () => {
  const r = await fetch("/api/tecnica/radar");
  const d = await r.json();
  document.getElementById("radar-tec-box").innerHTML = `<div class="muted" style="margin-bottom:6px">${d.ativos_analisados} ativos analisados · ${esc(d.atraso_fonte)}</div><table>
    <thead><tr><th>Ativo</th><th class="num">Fech.</th><th class="num">Var.</th><th class="num">RSI</th><th>Sinais</th></tr></thead>
    <tbody>${(d.itens || []).map((x) => `<tr><td><strong>${esc(x.ticker)}</strong></td><td class="num">${fmtBRL(x.fechamento)}</td><td class="num">${fmtNum(x.variacao_dia_pct, 2)}%</td><td class="num">${x.rsi14 ?? "—"}</td><td>${(x.sinais || []).map((s) => `<span class="tag">${esc(s)}</span>`).join(" ")}</td></tr>`).join("")}</tbody></table>`;
});
document.getElementById("form-rebal")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/carteiras/rebalancear", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  document.getElementById("rebal-result").innerHTML = d.ok
    ? `<div class="table-wrap"><table><thead><tr><th>Ativo</th><th class="num">Atual</th><th class="num">Alvo</th><th class="num">Ajuste R$</th><th>Ação Simulada</th></tr></thead><tbody>${(d.ordens_simuladas || []).map((o) => `<tr><td><strong>${esc(o.ticker)}</strong></td><td class="num">${fmtNum(o.peso_atual_pct, 1)}%</td><td class="num">${fmtNum(o.peso_alvo_pct, 1)}%</td><td class="num">${fmtBRL(o.ajuste_rs)}</td><td><span class="tag">${esc(o.acao_simulada)}</span></td></tr>`).join("")}</tbody></table></div>`
    : `<span class="neg">${esc(d.erro)}</span>`;
});
/* ---------- Armadilha de dividendos: a carteira inteira, do mais arriscado ao mais seguro ---------- */
const TRAP = { lista: [], aberto: null };
const trapOrdem = (n) => (/ALTO|CR[IÍ]TICO|ELEVADO/.test(n) ? 0 : /ATEN/.test(n) ? 1 : /BAIXO|SAUD/.test(n) ? 3 : 2);
const trapTom = (n) => ["neg", "ambar", "", "pos"][trapOrdem(String(n || "").toUpperCase())];
const trapBusca = (tk) => fetch("/api/dividendos/trap?ticker=" + encodeURIComponent(tk)).then((r) => r.json()).catch(() => null);
function pintarTrap() {
  const box = document.getElementById("trap-result");
  if (!box) return;
  if (!TRAP.lista.length) { box.innerHTML = '<p class="muted">Nenhuma ação ou fundo imobiliário na carteira para auditar. Use "Auditar outro ativo".</p>'; return; }
  const p1 = (v) => (typeof v === "number" ? fmtNum(v, 1) + "%" : null);
  box.innerHTML = TRAP.lista.map((d) => {
    const aberto = d.ticker === TRAP.aberto, riscos = d.evidencias_risco || [], favor = d.evidencias_favoraveis || [], falta = d.dados_indisponiveis || [];
    const dy = [["hoje", p1(d.dy_divulgado)], ["média histórica", p1(d.dy_historico)], ["sem os extraordinários", p1(d.dy_recorrente_estimado)]].filter(([, v]) => v);
    return `<div class="trap-item ${aberto ? "aberto" : ""}">
      <button type="button" class="trap-linha" data-trap-tk="${esc(d.ticker)}" aria-expanded="${aberto}">
        <span class="trap-tk"><b class="ca-tk">${esc(d.ticker)}</b>${d.avulso ? '<em class="trap-fora">fora da carteira</em>' : ""}</span><span class="trap-nivel ${trapTom(d.nivel_risco)}">${esc(String(d.nivel_risco || "sem dado").replace(/_/g, " ").toLowerCase().replace(" observado", "").replace("atencao", "atenção"))}</span>
        <small>${riscos.length ? `${riscos.length} ${riscos.length === 1 ? "alerta" : "alertas"}` : "sem alerta"}</small><i class="ag-seta" aria-hidden="true"></i></button>
      ${aberto ? `<div class="trap-detalhe">
        ${d.avulso ? `<p class="trap-avulso"><span>Fora da sua carteira: você adicionou para auditar.</span><button type="button" class="link-btn" data-trap-tirar="${esc(d.ticker)}">Tirar da lista</button></p>` : ""}
        ${dy.length ? `<p class="trap-dy">Rendimento em proventos: ${dy.map(([r, v]) => `<b class="num">${v}</b> ${r}`).join(" · ")}${d.pagamentos_extraordinarios ? ". Teve pagamento extraordinário, que não se repete todo ano." : ""}</p>` : ""}
        ${riscos.length ? `<div class="trap-lista"><h5>O que preocupa</h5>${riscos.map((x) => `<p class="neg-item">${esc(x)}</p>`).join("")}</div>` : ""}
        ${favor.length ? `<div class="trap-lista"><h5>O que sustenta</h5>${favor.map((x) => `<p class="pos-item">${esc(x)}</p>`).join("")}</div>` : ""}
        ${falta.length ? `<p class="trap-falta">Sem dado para conferir: ${falta.map((x) => esc(String(x).replace(/\.$/, "").toLowerCase())).join("; ")}.</p>` : ""}
        ${!riscos.length && !favor.length ? '<p class="muted">Sem dados suficientes para auditar esse ativo.</p>' : ""}
      </div>` : ""}</div>`;
  }).join("");
}
async function auditarCarteira() {
  const alvos = itensCarteira().filter((i) => ["acao_br", "fii"].includes(i.classe)).map((i) => i.ticker);
  const extras = TRAP.lista.filter((d) => d.avulso && !alvos.includes(d.ticker));
  const res = (await Promise.all(alvos.map(trapBusca))).filter((d) => d && d.ticker);
  TRAP.lista = [...extras, ...res.sort((a, b) => trapOrdem(String(a.nivel_risco || "").toUpperCase()) - trapOrdem(String(b.nivel_risco || "").toUpperCase()) || (b.evidencias_risco || []).length - (a.evidencias_risco || []).length)];
  if (!TRAP.lista.some((d) => d.ticker === TRAP.aberto)) TRAP.aberto = null;   // nada aberto de saída: abre o que o investidor clicar
  pintarTrap();
}
async function auditarArmadilha(tk) {   // um ativo de fora da carteira entra no topo da lista
  tk = String(tk || "").trim().toUpperCase();
  if (!tk) return;
  const d = await trapBusca(tk);
  if (!d || !d.ticker) { window.toast?.(`Não deu para auditar ${tk}.`, "erro"); return; }
  if (!TRAP.lista.some((x) => x.ticker === d.ticker)) TRAP.lista.unshift({ ...d, avulso: true });
  TRAP.aberto = d.ticker;
  pintarTrap();
}
document.getElementById("trap-result")?.addEventListener("click", (e) => {
  const tirar = e.target.closest("[data-trap-tirar]");
  if (tirar) { TRAP.lista = TRAP.lista.filter((d) => d.ticker !== tirar.dataset.trapTirar); TRAP.aberto = null; pintarTrap(); return; }
  const b = e.target.closest("[data-trap-tk]");
  if (!b) return;
  const y = b.getBoundingClientRect().top;
  TRAP.aberto = TRAP.aberto === b.dataset.trapTk ? null : b.dataset.trapTk;
  pintarTrap();
  const novo = document.querySelector(`#trap-result [data-trap-tk="${b.dataset.trapTk}"]`);   // a linha clicada fica onde estava
  if (novo) window.scrollBy(0, novo.getBoundingClientRect().top - y);
});
document.getElementById("form-trap")?.addEventListener("submit", (e) => { e.preventDefault(); auditarArmadilha(new FormData(e.target).get("ticker")); });

/* ---------- Bola de neve (projeção) ---------- */
async function simularBolaDeNeve(primeira) {
  const f = document.getElementById("form-reinv"), box = document.getElementById("reinv-result");
  if (!f || !box) return;
  if (primeira && !f.dataset.ajustado) {
    // ponto de partida: a parte da carteira que paga proventos e quanto ela rendeu em 12 meses
    const base = itensCarteira().filter((i) => ["acao_br", "fii", "etf", "exterior"].includes(i.classe)).reduce((t, i) => t + (i.valor_atual || 0), 0);
    const renda12 = (DIV_IND.media_mensal_12m || 0) * 12;
    if (base > 0) {
      f.capital_inicial.value = Math.round(base);
      if (renda12 > 0) f.dy_anual_pct.value = Math.max(0.1, Math.round((renda12 / base) * 1000) / 10);
      f.dataset.daCarteira = "1";
    }
    const ipca = Number(ESTADO?.carteira?.macro?.ipca_12m?.valor);
    if (ipca > 0) f.inflacao_aa_pct.value = Math.round(ipca * 10) / 10;   // inflação: o IPCA dos últimos 12 meses
  }
  const body = Object.fromEntries(new FormData(f).entries());
  const d = await (await fetch("/api/dividendos/reinvestimento", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  const c = d.cenarios || {}, pr = d.premissas || {};
  const plano = c.seu_plano, gasta = c.gastando_com_aportes, semAporte = c.reinvestimento_integral;
  if (!plano) { box.innerHTML = '<p class="muted">Não deu para calcular a projeção agora.</p>'; return; }
  const curva = plano.curva, fim = plano.resumo_final, n = curva.length;
  const maxP = Math.max(1, ...curva.map((a) => a.patrimonio_nominal)), maxR = Math.max(0.01, ...curva.map((a) => a.renda_mensal_media));
  const virada = pr.aporte_mensal > 0 ? curva.findIndex((a) => a.renda_mensal_media >= pr.aporte_mensal) : -1;
  const pontos = curva.map((a, i) => `${((i + 0.5) / n) * 100},${100 - (a.renda_mensal_media / maxR) * 92}`).join(" ");
  const cel = (rot, cen, sub, ativo) => `<div class="${ativo ? "ativo" : ""}"><span>${rot}</span><b>${fmtBRL(cen.resumo_final.patrimonio_nominal)}</b><em>${fmtBRL(cen.resumo_final.renda_mensal_media)} por mês de renda · ${sub}</em></div>`;
  const p1 = (v, d2 = 1) => fmtNum(v, Number.isInteger(v) ? 0 : d2) + "%";
  box.innerHTML = `
    <div class="bnp-plano">
      <label><span>Você começa com</span><b><em>R$</em><input data-bnp="capital_inicial" type="number" min="0" step="100" inputmode="decimal" value="${Math.round(pr.capital_inicial || 0)}" aria-label="Capital inicial em reais"></b></label>
      <label><span>coloca todo mês</span><b><em>R$</em><input data-bnp="aporte_mensal" type="number" min="0" step="50" inputmode="decimal" value="${Math.round(pr.aporte_mensal || 0)}" aria-label="Aporte por mês em reais"></b></label>
      <label><span>durante</span><b><input data-bnp="prazo_anos" type="number" min="1" max="40" step="1" inputmode="numeric" value="${n}" aria-label="Prazo em anos"><em>${n === 1 ? "ano" : "anos"}</em></b></label>
      <p>O aporte entra todo mês e compra mais papel, junto com os proventos que você reinveste. Mude um número e a conta refaz.</p>
    </div>
    <div class="bnp-hero">
      <div><span>Em ${n} ${n === 1 ? "ano" : "anos"} você teria</span><b class="num">${UI.dinheiro(fim.patrimonio_nominal)}</b><small>${fmtBRL(fim.patrimonio_real)} em dinheiro de hoje · você terá colocado ${fmtBRL(fim.investido)}</small></div>
      <div><span>que pagam por mês</span><b class="num pos">${UI.dinheiro(fim.renda_mensal_media)}</b><small>${virada >= 0 ? `no ano ${curva[virada].ano} a renda passa do seu aporte de ${fmtBRL(pr.aporte_mensal)}` : pr.aporte_mensal > 0 ? `ainda abaixo do seu aporte de ${fmtBRL(pr.aporte_mensal)}` : "sem aportes mensais"}</small></div>
    </div>
    <div class="bn-chart">
      <div class="bn-leitura" id="bnp-leitura">Passe o mouse num ano</div>
      <div class="bn-area">
        <div class="bn-cols cresce sem-anim">${curva.map((a, i) => `<div class="bn-col" data-i="${i}"><i class="bn-prov" style="height:${(Math.max(0, a.patrimonio_nominal - a.investido) / maxP) * 100}%"></i><i class="bn-seu" style="height:${(Math.min(a.investido, a.patrimonio_nominal) / maxP) * 100}%"></i></div>`).join("")}</div>
        <svg class="bn-linha" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pontos}" vector-effect="non-scaling-stroke"/></svg>
        ${virada >= 0 ? `<div class="bn-marco" style="left:${((virada + 0.5) / n) * 100}%"><span>Renda passa do aporte</span></div>` : ""}
      </div>
      <div class="bn-eixo">${curva.map((a, i) => `<span>${n <= 16 || i % Math.ceil(n / 10) === 0 || i === n - 1 ? "ano " + a.ano : ""}</span>`).join("")}</div>
      <div class="bn-legenda"><span><i class="lg-seu"></i>O que você colocou</span><span><i class="lg-prov"></i>O que os proventos e a valorização somaram</span><span><i class="lg-renda"></i>Renda por mês</span></div>
    </div>
    <div class="bn-compara">
      ${cel(`Seu plano: reinveste ${p1(pr.reinvestimento_pct)}`, plano, "com os aportes", true)}
      ${cel("Gastando todo provento", gasta, `${fmtBRL(fim.patrimonio_nominal - gasta.resumo_final.patrimonio_nominal)} a menos`, false)}
      ${cel("Sem aportar mais nada", semAporte, "só o capital inicial, reinvestindo tudo", false)}
    </div>
    <p class="bn-nota">Conta feita com proventos de ${p1(pr.dy_anual_pct)} ao ano${f.dataset.daCarteira && !f.dataset.ajustado ? " (o que a sua carteira pagou nos últimos 12 meses)" : ""}, crescendo ${p1(pr.crescimento_div_aa_pct)} ao ano, preço subindo ${p1(pr.variacao_cotacao_aa_pct)} ao ano e inflação de ${p1(pr.inflacao_aa_pct)}${pr.tributacao_pct ? `, com imposto de ${p1(pr.tributacao_pct)} sobre o provento` : ""}. Tudo isso muda em Ajustar premissas. É uma projeção matemática, não promessa de retorno.</p>`;
  box.querySelectorAll("[data-bnp]").forEach((inp) => inp.addEventListener("change", () => {
    const v = Math.max(0, Number(inp.value) || 0);
    f[inp.dataset.bnp].value = inp.dataset.bnp === "prazo_anos" ? Math.min(40, Math.max(1, Math.round(v))) : v;
    f.dataset.ajustado = "1";
    simularBolaDeNeve(false);
  }));
  const leit = box.querySelector("#bnp-leitura");
  box.querySelector(".bn-cols").addEventListener("mousemove", (e) => {
    const col = e.target.closest(".bn-col"); if (!col) return;
    const a = curva[Number(col.dataset.i)];
    leit.innerHTML = `<b>Ano ${a.ano}</b> · patrimônio ${fmtBRL(a.patrimonio_nominal)} (${fmtBRL(a.patrimonio_real)} em dinheiro de hoje) · você colocou ${fmtBRL(a.investido)} · renda ${fmtBRL(a.renda_mensal_media)} por mês`;
  });
  box.querySelector(".bn-cols").addEventListener("mouseleave", () => (leit.textContent = "Passe o mouse num ano"));
}
document.getElementById("form-reinv")?.addEventListener("submit", (e) => { e.preventDefault(); e.target.dataset.ajustado = "1"; simularBolaDeNeve(false); });
document.getElementById("form-backtest")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/backtest", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  const m = d.metricas || {};
  document.getElementById("backtest-result").innerHTML = d.status === "CALCULADO"
    ? `<div class="cen-card">
        <strong>${esc(d.regra)} (${d.periodo.inicio} → ${d.periodo.fim})</strong>
        <div style="display:flex;gap:12px;flex-wrap:wrap;margin:6px 0;font-size:13px">
          <span>Cap. Inicial: <strong>${fmtBRL(m.capital_inicial)}</strong></span>
          <span>Aportes: <strong>${fmtBRL(m.aportes)}</strong></span>
          <span>Retiradas: <strong>${fmtBRL(m.retiradas)}</strong></span>
          <span>Cap. Líq. Investido: <strong>${fmtBRL(m.capital_liquido_investido)}</strong></span>
          <span>Patrimônio Final: <strong>${fmtBRL(m.patrimonio_final)}</strong></span>
          <span>Ganho Financeiro: <strong class="${(m.ganho_financeiro || 0) >= 0 ? "pos" : "neg"}">${fmtBRL(m.ganho_financeiro)}</strong></span>
          <span>TWR: <strong>${fmtNum(m.twr_pct, 2)}%</strong></span>
          <span>XIRR: <strong>${m.xirr_pct != null ? fmtNum(m.xirr_pct, 2) + "%" : "—"}</strong></span>
          <span>Anualizado: <strong>${m.retorno_anualizado_pct != null ? fmtNum(m.retorno_anualizado_pct, 2) + "%" : "—"}</strong></span>
          <span>Sharpe: <strong>${m.sharpe ?? "—"}</strong></span>
          <span>Max DD: <strong class="neg">${fmtNum(m.max_drawdown_pct, 2)}%</strong></span>
        </div>
        <div class="muted" style="font-size:12px">RF: ${esc(d.protecoes_integridade?.rf_fonte || "—")} · IPCA: ${esc(d.protecoes_integridade?.inflacao_fonte || "—")} · Walk-Forward OOS: <strong>${d.walk_forward?.out_of_sample_30_pct ?? "—"}%</strong></div>
      </div>`
    : `<span class="neg">${esc(d.motivo || d.erro || "Indisponível")}</span>`;
});
document.getElementById("btn-comparador")?.addEventListener("click", async () => {
  const f = document.getElementById("form-backtest");
  const body = Object.fromEntries(new FormData(f).entries());
  const r = await fetch("/api/comparador", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  const benches = Object.entries(d.benchmarks || {}).filter(([, v]) => v.status === "OBSERVADO").map(([k, v]) => `${k}: ${fmtNum(v.retorno_pct, 1)}%`).join(" · ");
  document.getElementById("backtest-result").innerHTML = `<div class="cen-card"><strong>Comparador (${d.periodo?.inicio} → ${d.periodo?.fim})</strong><div style="margin:6px 0">${(d.estrategias || []).map((s) => `<span class="tag tag-hot">${esc(s.regra)}: ${s.metricas ? fmtNum(s.metricas.twr_pct, 1) + "%" : "N/D"}</span>`).join(" ")}</div><div class="muted" style="font-size:12px">Benchmarks: ${esc(benches)}</div></div>`;
});
document.getElementById("form-ordem-v")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/trading/ordem", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  if (!d.ok) alert(d.erro || "Falha");
  await carregarContaVirtual();
});
let _replayId = null;
document.getElementById("form-replay")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/replay/criar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  if (!d.ok) { document.getElementById("replay-box").innerHTML = `<span class="neg">${esc(d.erro)}</span>`; return; }
  _replayId = d.id;
  renderReplay(d);
});
function renderReplay(d) {
  document.getElementById("replay-box").innerHTML = `<div><strong>${esc(d.ticker)} (${esc(d.timeframe)})</strong> · Fonte: <code>${esc(d.fonte_serie || "—")}</code> · Momento simulado: <strong>${esc(d.data_simulada)}</strong> · Preço: <strong>${fmtBRL(d.preco_atual)}</strong> · Candle ${d.indice_atual + 1}/${d.total_candles_sessao} · Patrimônio: <strong>${fmtBRL(d.patrimonio_simulado)}</strong></div>
    <div style="margin-top:8px;display:flex;gap:6px"><button class="pill-btn pill-dark" onclick="avancarReplayUI(1)">+1 Candle</button><button class="pill-btn pill-dark" onclick="avancarReplayUI(5)">+5 Candles</button><button class="pill-btn pill-orange" onclick="avancarReplayUI(1,'COMPRA',100)">Comprar 100</button></div>`;
}
window.avancarReplayUI = async (passos, acao = "", qtd = 0) => {
  if (!_replayId) return;
  const r = await fetch("/api/replay/avancar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: _replayId, passos, acao, quantidade: qtd }) });
  renderReplay(await r.json());
};
document.getElementById("form-alerta-regra")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  if(body.canal==="app+smtp"){
    const cfg=(await (await fetch("/api/notificacoes/canais")).json()).canais?.smtp;
    if(!cfg?.habilitado){alert("Configure e salve o e-mail abaixo antes de criar o alerta.");return;}
  }
  if(body.tipo==="fundamento") body.parametros={pl_max:Number(body.pl_max)};
  const rr=await fetch("/api/alertas/regras", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const resp=await rr.json();
  if(!resp.ok){alert(resp.erro);return;}
  await fetch("/api/alertas/avaliar", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await carregarAlertas();
});
document.getElementById("btn-avaliar-alertas")?.addEventListener("click", async () => {
  await fetch("/api/alertas/avaliar", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await carregarAlertas();
});

// ============================================================================
// MÓDULOS V3.2 (Memória de Mercado, Busca Global + Autocomplete, Radar Inteligente, Raio-X)
// ============================================================================
let _radarEscopo = "mercado";
let _radarCat = "descobertas";
let _radarItensAtuais = [];

async function conectarAutocompleteGlobalB3() {
  // Vincula todos os campos de ticker ao datalist da memoria de mercado
  document.querySelectorAll('input[name="ticker"], #term-ticker').forEach((inp) => {
    inp.setAttribute("list", "b3-ativos-datalist");
    inp.setAttribute("autocomplete", "off");
  });
  try {
    const r = await fetch("/api/mercado/buscar?limite=2600");
    const d = await r.json();
    const dl = document.getElementById("b3-ativos-datalist");
    if (dl && d.itens && d.itens.length) {
      dl.innerHTML = d.itens.map((x) => `<option value="${esc(x.ticker)}">${esc(x.ticker)} — ${esc(x.nome)} (${esc(x.classe)} · ${esc(x.setor || "")})</option>`).join("");
    }
  } catch (_) {}
}

window.acaoRapidaAtivo = async (acao, ticker) => {
  const tk = (ticker || "").toUpperCase();
  document.getElementById("global-search-dd")?.classList.add("hidden");
  if (acao === "raiox") return abrirRaioX(tk);
  if (acao === "grafico") {
    irParaAba("terminal");
    const inp = document.getElementById("term-ticker");
    if (inp) inp.value = tk;
    return carregarTerminal();
  }
  if (acao === "dividendos") {
    irParaAba("dividendos");
    const f = document.getElementById("form-trap");
    if (f) { f.elements.ticker.value = tk; f.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true })); }
    return;
  }
  if (acao === "lentes") return window.AtivoPagina ? window.AtivoPagina.abrir(tk, "lobos") : abrirRaioX(tk);
  if (acao === "noticias") {
    irParaAba("noticias");
    return;
  }
  if (acao === "crises") {
    irParaAba("crises");
    return;
  }
  if (acao === "carteira") {
    irParaAba("carteira");
    const f = document.getElementById("form-ativo");
    if (f && f.elements.ticker) { f.elements.ticker.value = tk; f.elements.ticker.focus(); }
    return;
  }
  if (acao === "favorito") {
    const fr = await (await fetch("/api/mercado/favoritos", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ticker: tk }) })).json().catch(() => ({}));
    if (fr.ok) {
      toast(fr.favorito ? `${tk} entrou nos favoritos.` : `${tk} saiu dos favoritos.`, "ok", 2600);
      if (window.AtivoPagina && window.AtivoPagina.atual() === tk) window.AtivoPagina.favorito(fr.favorito);
    } else toast(fr.erro || "Não foi possível favoritar.", "erro");
    if (_radarCat === "favoritos" || _radarEscopo === "favoritos") await carregarRadarInteligente();
    return;
  }
  if (acao === "alerta") {
    irParaAba("alertas");
    window.Avisos?.criar({ ticker: tk });
    return;
  }
  if (acao === "backtest") {
    irParaAba("simulacao");
    const f = document.getElementById("form-backtest");
    if (f && f.elements.tickers) { f.elements.tickers.value = tk; }
    return;
  }
};

// Busca Global Instantanea com navegacao por teclado e menu limpo (V3.3)
let _gsTimer = null;
let _gsIdx = -1;
let _gsResultados = [];
const _gsInput = document.getElementById("global-search");
const _gsDD = document.getElementById("global-search-dd");
if (_gsInput && _gsDD) {
  const atualizarDestaqueKb = () => {
    _gsDD.querySelectorAll(".gs-item").forEach((el, i) => el.classList.toggle("kb-active", i === _gsIdx));
  };
  _gsInput.addEventListener("keydown", (e) => {
    if (_gsDD.classList.contains("hidden") || !_gsResultados.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      _gsIdx = (_gsIdx + 1) % _gsResultados.length;
      atualizarDestaqueKb();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      _gsIdx = (_gsIdx - 1 + _gsResultados.length) % _gsResultados.length;
      atualizarDestaqueKb();
    } else if (e.key === "Enter" && _gsIdx >= 0 && _gsResultados[_gsIdx]) {
      e.preventDefault();
      definirAtivoContexto(_gsResultados[_gsIdx].ticker);
      acaoRapidaAtivo("raiox", _gsResultados[_gsIdx].ticker);
    } else if (e.key === "Escape") {
      _gsDD.classList.add("hidden");
    }
  });
  _gsInput.addEventListener("input", () => {
    clearTimeout(_gsTimer);
    const q = _gsInput.value.trim();
    if (!q) { _gsDD.classList.add("hidden"); _gsResultados = []; _gsIdx = -1; return; }
    _gsTimer = setTimeout(async () => {
      const r = await fetch(`/api/mercado/buscar?q=${encodeURIComponent(q)}&limite=10`);
      const d = await r.json();
      const itens = d.itens || [];
      _gsResultados = itens;
      _gsIdx = itens.length ? 0 : -1;
      if (!itens.length) {
        _gsDD.innerHTML = `<div class="muted" style="padding:10px;font-size:12px">Nenhum ativo encontrado para "${esc(q)}" (${d.tempo_ms} ms).</div>`;
      } else {
        _gsDD.innerHTML = `<div class="muted" style="padding:4px 8px;font-size:12px">${d.total_encontrados} resultado(s) em ${d.tempo_ms} ms · ↑↓ navegar · Enter abre a empresa</div>` + itens.map((x, idx) => `<div class="gs-item${idx === 0 ? " kb-active" : ""}">
          <div style="flex:1;min-width:0">
            <div onclick="definirAtivoContexto('${esc(x.ticker)}');acaoRapidaAtivo('raiox','${esc(x.ticker)}')" style="cursor:pointer">
              <strong>${esc(x.ticker)}</strong> <span class="muted">${esc(x.nome)}</span>
              <span class="tag">${esc(rotuloClasse(x.classe))}</span> <span class="muted" style="font-size:12px">${esc(x.setor || "")}</span>
            </div>
            <div class="gs-actions">
              <button class="gs-act-btn" onclick="definirAtivoContexto('${esc(x.ticker)}');acaoRapidaAtivo('raiox','${esc(x.ticker)}')">Abrir</button>
              <button class="gs-act-btn" onclick="definirAtivoContexto('${esc(x.ticker)}');acaoRapidaAtivo('grafico','${esc(x.ticker)}')">Gráfico</button>
              <button class="gs-act-btn" onclick="definirAtivoContexto('${esc(x.ticker)}');acaoRapidaAtivo('alerta','${esc(x.ticker)}')">Alerta</button>
              <button class="gs-act-btn" onclick="definirAtivoContexto('${esc(x.ticker)}');acaoRapidaAtivo('favorito','${esc(x.ticker)}')">${x.favorito ? "★" : "☆"} Fav</button>
              <select class="gs-act-btn" style="padding:2px 6px" onchange="if(this.value){definirAtivoContexto('${esc(x.ticker)}');acaoRapidaAtivo(this.value,'${esc(x.ticker)}');this.value='';}">
                <option value="">Mais…</option>
                <option value="dividendos">Dividendos</option>
                <option value="backtest">Backtest</option>
                <option value="carteira">Adicionar à carteira</option>
                <option value="noticias">Notícias</option>
              </select>
            </div>
          </div>
          <div class="num" style="white-space:nowrap">
            <div><strong>${x.preco != null ? fmtBRL(x.preco) : "—"}</strong></div>
            <div class="${(x.variacao_pct || 0) >= 0 ? "pos" : "neg"}" style="font-size:12px">${x.variacao_pct != null ? fmtNum(x.variacao_pct, 2) + "%" : ""}</div>
          </div>
        </div>`).join("");
      }
      _gsDD.classList.remove("hidden");
    }, 120);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-box")) _gsDD.classList.add("hidden");
  });
}

async function carregarNovidades() {
  const jan = document.getElementById("novidades-janela")?.value || "ultima_visita";
  const r = await fetch(`/api/radar/novidades?janela=${encodeURIComponent(jan)}`);
  const d = await r.json();
  const resEl = document.getElementById("novidades-resumo");
  const detEl = document.getElementById("novidades-detalhes");
  if (!resEl || !detEl) return;
  if (d.status !== "DISPONIVEL") {
    resEl.textContent = "Clique em 'Sincronizar B3' para iniciar o histórico incremental.";
    detEl.innerHTML = "";
    return;
  }
  const rs = d.resumo || {};
  resEl.innerHTML = UI.faixa([
    { rot: "Proventos novos", val: fmtNum(rs.novos_proventos || 0, 0), cls: rs.novos_proventos ? "ambar" : "" },
    { rot: "Balanços que melhoraram", val: fmtNum(rs.melhoras_fundamentos || 0, 0), cls: rs.melhoras_fundamentos ? "pos" : "" },
    { rot: "Balanços que pioraram", val: fmtNum(rs.pioras_fundamentos || 0, 0), cls: rs.pioras_fundamentos ? "neg" : "" },
    { rot: "Preço justo mudou", val: fmtNum(rs.alteracoes_valuation || 0, 0) },
    { rot: "Sinais novos", val: fmtNum(rs.novos_sinais || 0, 0) },
    { rot: "Ativos novos na bolsa", val: fmtNum(rs.novos_ativos || 0, 0) },
  ]);
  const dc = String(d.data_corte || "");
  detEl.textContent = dc ? `comparado com ${dc.slice(8, 10)}/${dc.slice(5, 7)}/${dc.slice(0, 4)}` : "";
}

function renderDetalheDescoberta(idx) {
  const it = _radarItensAtuais[idx];
  const panel = document.getElementById("radar-detail-panel");
  if (!it || !panel) return;
  const ctx = it.contexto || {};
  const sl = it.selos_lobos || {};
  const selosTxt = [
    sl.graham ? "Graham ✓" : null, sl.buffett ? "Buffett ✓" : null,
    sl.piotroski != null ? `Piotroski ${sl.piotroski}/9` : null,
    sl.greenblatt ? "Greenblatt ✓" : null, sl.lynch ? "Lynch ✓" : null,
    sl.bazin ? "Bazin ✓" : null, sl.barsi ? "Barsi ✓" : null,
  ].filter(Boolean).join(" · ") || "Sem selo convergente";
  panel.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px">
      <strong>${esc(it.titulo)}</strong>
      <span class="tag tag-hot">${esc(it.categoria)}</span>
    </div>
    <p style="font-size:13px;margin:0 0 8px">${esc(ctx.o_que_aconteceu || "")}</p>
    <div style="font-size:12px;margin-bottom:6px"><strong>Quanto mudou:</strong> ${esc(ctx.quanto_mudou || "—")} · <strong>Quando:</strong> ${esc(ctx.quando || "—")}</div>
    <div style="font-size:12px;margin-bottom:6px"><strong>Por que foi identificado:</strong> ${esc(ctx.por_que_identificado || "—")}</div>
    <div style="font-size:12px;margin-bottom:6px"><strong>Histórico:</strong> ${esc(ctx.comparacao_historico || "—")}</div>
    <div style="font-size:12px;margin-bottom:6px"><strong>Setor:</strong> ${esc(ctx.comparacao_setor || "—")}</div>
    <div class="alert-item" style="margin:8px 0;font-size:12px"><strong>Pontos de atenção:</strong> ${(ctx.riscos_contraditorios || []).map((x) => esc(x)).join(" · ")}</div>
    <div style="font-size:12px;margin-bottom:8px;color:var(--amber)">${esc(selosTxt)}</div>
    <div class="muted" style="font-size:12px;margin-bottom:10px">Qualidade: ${esc(ctx.qualidade_dados || "—")} · Fonte: ${esc(ctx.fonte || "—")}</div>
    <div style="display:flex;gap:6px;flex-wrap:wrap">
      <button class="pill-btn pill-orange" onclick="abrirRaioX('${esc(it.ticker)}')">Abrir página da empresa</button>
      <button class="pill-btn pill-dark" onclick="acaoRapidaAtivo('grafico','${esc(it.ticker)}')">Gráfico</button>
      <button class="pill-btn pill-dark" onclick="acaoRapidaAtivo('favorito','${esc(it.ticker)}')">${it.favorito ? "★ Favorito" : "☆ Favoritar"}</button>
      <button class="pill-btn pill-dark" onclick="acaoRapidaAtivo('alerta','${esc(it.ticker)}')">Criar Alerta</button>
    </div>
  `;
}
window.renderDetalheDescoberta = renderDetalheDescoberta;

let _radarPagina = 1;
let _radarTotalPaginas = 1;

function marcarDescoberta(idx) {
  document.querySelectorAll("#tbody-radar-intel tr").forEach((tr) => tr.classList.toggle("sel", tr.dataset.desc === String(idx)));
}
async function carregarRadarInteligente(registrarVisita = false) {
  const escopoEfetivo = _radarCat === "favoritos" ? "favoritos" : _radarEscopo;
  const catParam = (_radarCat === "setores" || _radarCat === "favoritos" || _radarCat === "historico") ? "descobertas" : _radarCat;
  const porPag = Number(document.getElementById("radar-por-pagina")?.value || 80);
  const statusSinal = document.getElementById("radar-status-sel")?.value || "ativos";
  const agruparEm = document.getElementById("radar-agrupar-emissor")?.checked ? 1 : 0;
  const qs = new URLSearchParams({
    categoria: catParam,
    escopo: escopoEfetivo,
    pagina: String(_radarPagina),
    por_pagina: String(porPag),
    status_sinal: statusSinal,
    agrupar_emissor: String(agruparEm),
    visita: registrarVisita ? "1" : "0",
  });
  const [rr, rm] = await Promise.all([
    fetch(`/api/radar/inteligente?${qs}`),
    fetch("/api/mercado/memoria"),
  ]);
  const dr = await rr.json();
  const dm = await rm.json();
  _radarItensAtuais = dr.itens || [];
  _radarPagina = dr.pagina || 1;
  _radarTotalPaginas = dr.total_paginas || 1;

  const pagInfo = document.getElementById("radar-pag-info");
  if (pagInfo) pagInfo.textContent = `${_radarPagina} de ${_radarTotalPaginas} · ${fmtNum(dr.total || 0, 0)} descobertas`;
  const btnPrev = document.getElementById("btn-radar-prev");
  const btnNext = document.getElementById("btn-radar-next");
  if (btnPrev) btnPrev.disabled = _radarPagina <= 1;
  if (btnNext) btnNext.disabled = _radarPagina >= _radarTotalPaginas;

  const metaEl = document.getElementById("radar-intel-meta");
  if (metaEl) {
    metaEl.textContent = `${fmtNum(dr.total || 0, 0)} descobertas em ${fmtNum(dm.total_ativos || 0, 0)} ativos da bolsa`;
  }

  const tb = document.getElementById("tbody-radar-intel");
  if (tb) {
    if (!_radarItensAtuais.length) {
      tb.innerHTML = (dm.total_ativos || 0) === 0
        ? '<tr><td colspan="6" class="muted">Carregando a bolsa inteira automaticamente (primeira abertura, alguns minutos). A lista aparece aqui sozinha.</td></tr>'
        : '<tr><td colspan="6" class="muted">Nenhuma descoberta para este filtro.</td></tr>';
    } else {
      tb.innerHTML = _radarItensAtuais.map((it, idx) => `<tr class="radar-row-click" data-desc="${idx}" onclick="definirAtivoContexto('${esc(it.ticker)}');renderDetalheDescoberta(${idx});marcarDescoberta(${idx})">
        <td><div class="cel-ativo"><strong>${esc(it.ticker)}</strong>${it.favorito ? " ★" : ""}<small>${esc((it.nome || "").slice(0, 28))}</small></div></td>
        <td><div class="cel-ativo"><span>${esc(it.titulo.replace(it.ticker + " — ", ""))}</span><small>${esc(it.categoria)}${it.setor ? " · " + esc(it.setor) : ""}</small></div></td>
        <td class="num" title="${esc(it.preco_quando ? "Preço de " + it.preco_quando.slice(8, 10) + "/" + it.preco_quando.slice(5, 7) + " " + it.preco_quando.slice(11, 16) + " · " + (it.status_preco || "") : "")}">${it.preco != null ? fmtBRL(it.preco) : "—"}</td>
        <td class="num">${it.pl != null ? fmtNum(it.pl, 1) : "—"}</td>
        <td class="num">${it.dy_pct != null ? fmtNum(it.dy_pct, 1) + "%" : "—"}</td>
        <td class="num">${it.selos_lobos?.convergencias || 0}</td>
      </tr>`).join("");
      marcarDescoberta(0);
      renderDetalheDescoberta(0);
    }
  }
}

/* Vitrine da B3: um cartão por tipo e por setor, cada um com os dez mais negociados. O título filtra a tabela. */
let MERCADO_TODOS = null, MV_TODOS_SETORES = false;
const MV_TIPOS = [["acao_br", "Ações"], ["fii", "Fundos imobiliários"], ["etf", "ETFs"], ["bdr", "BDRs"], ["fiagro", "Fiagros"], ["fi_infra", "FI-Infra"]];
function pintarVitrineMercado() {
  const box = document.getElementById("mercado-vitrine");
  if (!box || !MERCADO_TODOS) return;
  const sinal = (v, casas = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + fmtNum(Math.abs(v), casas) + "%";
  const linha = (x) => `<li><button type="button" class="mv-linha" data-mv-abrir="${esc(x.ticker)}" title="${esc(x.nome || x.ticker)}"><b class="ca-tk">${esc(x.ticker)}</b><span class="num">${x.preco != null ? fmtBRL(x.preco) : "—"}</span><em class="num ${x.variacao_pct == null || x.variacao_pct === 0 ? "" : x.variacao_pct > 0 ? "pos" : "neg"}">${x.variacao_pct == null ? "—" : sinal(x.variacao_pct)}</em></button></li>`;
  // Cada card tem três camadas: o título, a faixa "hoje" (como o grupo inteiro está no dia) e a lista dos mais negociados.
  const card = (titulo, itens, attr) => {
    const com = itens.filter((x) => x.variacao_pct != null), alta = com.filter((x) => x.variacao_pct > 0).length, baixa = com.filter((x) => x.variacao_pct < 0).length;
    const media = com.length ? com.reduce((t, x) => t + x.variacao_pct, 0) / com.length : null;
    const tom = media == null || Math.abs(media) < 0.005 ? "" : media > 0 ? "pos" : "neg";
    const hoje = media == null ? "" : `<div class="mv-hoje ${tom}" title="Média da variação de hoje dos ${fmtNum(com.length, 0)} ativos do grupo com cotação">
        <span class="mv-hoje-rot">Média do dia</span><strong class="num">${sinal(media)}</strong>
        <span class="mv-hoje-conta">${fmtNum(alta, 0)} em alta · ${fmtNum(baixa, 0)} em baixa</span>
        <i class="mv-barra" aria-hidden="true"><b style="flex:${alta}"></b><u style="flex:${Math.max(0, com.length - alta - baixa)}"></u><s style="flex:${baixa}"></s></i></div>`;
    return `<article class="card mv-card"><header><h3>${esc(titulo)}</h3><button type="button" class="link-btn" ${attr}>${itens.length > 10 ? `ver os ${fmtNum(itens.length, 0)}` : "abrir na tabela"} →</button></header>${hoje}<ol>${itens.slice(0, 10).map(linha).join("")}</ol></article>`;
  };
  const tipos = MV_TIPOS.map(([k, t]) => [k, t, MERCADO_TODOS.filter((x) => x.classe === k)]).filter(([, , l]) => l.length);
  const porSetor = new Map();
  MERCADO_TODOS.filter((x) => x.classe === "acao_br" && x.setor && !/^(geral|outros?)$/i.test(x.setor)).forEach((x) => { if (!porSetor.has(x.setor)) porSetor.set(x.setor, []); porSetor.get(x.setor).push(x); });
  const setores = [...porSetor.entries()].filter(([, l]) => l.length >= 2);
  const visiveis = MV_TODOS_SETORES ? setores : setores.slice(0, 8);
  box.innerHTML = `
    <div class="mv-secao"><h3 class="mv-tit">Por tipo de ativo <small>os dez mais negociados de cada um</small></h3>
      <div class="mv-grid" style="--mv-cols:${tipos.length % 4 === 0 ? 4 : tipos.length % 3 === 0 ? 3 : 4}">${tipos.map(([k, t, l]) => card(t, l, `data-mv-classe="${k}"`)).join("")}</div></div>
    ${setores.length ? `<div class="mv-secao"><div class="mv-tit-linha"><h3 class="mv-tit">Ações por setor <small>${setores.length} setores, do mais negociado ao menos negociado</small></h3>
        ${setores.length > 8 ? `<button type="button" class="pill-btn" data-mv-setores>${MV_TODOS_SETORES ? "Mostrar só os 8 primeiros" : `Mostrar os ${setores.length} setores`}</button>` : ""}</div>
      <div class="mv-grid">${visiveis.map(([st, l]) => card(st, l, `data-mv-setor="${esc(st)}"`)).join("")}</div></div>` : ""}`;
}
document.getElementById("mercado-vitrine")?.addEventListener("click", (e) => {
  const ab = e.target.closest("[data-mv-abrir]");
  if (ab) { abrirRaioX(ab.dataset.mvAbrir); return; }
  if (e.target.closest("[data-mv-setores]")) { MV_TODOS_SETORES = !MV_TODOS_SETORES; pintarVitrineMercado(); return; }
  const cl = e.target.closest("[data-mv-classe]"), st = e.target.closest("[data-mv-setor]");
  if (!cl && !st) return;
  const busca = document.getElementById("mercado-busca");
  if (busca) busca.value = "";
  if (cl) { _mercadoSetor = ""; document.querySelector(`#mercado-filtros [data-mf="${cl.dataset.mvClasse}"]`)?.click(); }
  else { _mercadoSetor = st.dataset.mvSetor; _mercadoMf = "todos"; pintarFiltroSetor(); carregarCatalogoMemoriaB3("", "todos"); }
  document.getElementById("mercado-tabela")?.scrollIntoView({ behavior: "smooth", block: "start" });
});

/* Filtro de setor (vem do "ver os N" de um card de setor): vira uma pastilha marcada na fila de filtros, com × para tirar. */
let _mercadoSetor = "", _mercadoPedido = 0;
function pintarFiltroSetor() {
  const fila = document.getElementById("mercado-filtros");
  if (!fila) return;
  fila.querySelector("[data-mf-setor]")?.remove();
  if (!_mercadoSetor) return;
  fila.querySelectorAll(".f-pill").forEach((x) => x.classList.remove("active"));
  const b = document.createElement("button");
  b.type = "button"; b.className = "f-pill active"; b.dataset.mfSetor = "1"; b.title = "Tirar o filtro de setor";
  b.textContent = `Setor: ${_mercadoSetor} ×`;
  b.addEventListener("click", (e) => { e.stopPropagation(); _mercadoSetor = ""; fila.querySelector('[data-mf="todos"]')?.click(); });
  fila.prepend(b);
}
async function carregarCatalogoMemoriaB3(q = "", mf = "todos") {
  const pedido = ++_mercadoPedido, setor = _mercadoSetor;
  const qs = new URLSearchParams({ q, escopo: _radarEscopo, limite: "5000" });
  if (setor) { qs.set("classe", "acao_br"); qs.set("setor", setor); }
  else if (["acao_br", "fii", "fiagro", "fi_infra", "etf", "bdr"].includes(mf)) qs.set("classe", mf);
  const r = await fetch(`/api/mercado/buscar?${qs}`);
  const d = await r.json();
  if (pedido !== _mercadoPedido) return; // já pediram outra lista depois desta: esta resposta chegou atrasada
  let itens = d.itens || [];
  if (setor) itens = itens.filter((x) => x.setor === setor); // a busca do servidor aceita nome parecido ("Saúde" trazia "Saúde e Farma")
  if (mf === "graham") itens = itens.filter((x) => x.graham_margem_pct != null && x.graham_margem_pct >= 20);
  if (mf === "roic") itens = itens.filter((x) => x.roic != null && x.roic >= 15);
  if (!q && mf === "todos" && !setor) { MERCADO_TODOS = itens; pintarVitrineMercado(); }
  const meta = document.getElementById("mercado-meta");
  if (meta) meta.textContent = setor
    ? `${fmtNum(itens.length, 0)} ${itens.length === 1 ? "ação" : "ações"} do setor ${setor}${q ? ` para "${q}"` : ""}, da mais negociada à menos negociada.`
    : `${fmtNum(itens.length, 0)} ${itens.length === 1 ? "ativo" : "ativos"}${q ? ` para "${q}"` : ""}, do mais negociado ao menos negociado.`;
  const tb = document.getElementById("tbody-mercado");
  if (tb) {
    tb.innerHTML = itens.map((x) => `<tr class="radar-row-click" onclick="abrirRaioX('${esc(x.ticker)}')">
      <td><div class="cel-ativo"><strong>${esc(x.ticker)}</strong>${x.favorito ? " ★" : ""}<small>${esc((x.nome || "").slice(0, 34))}</small></div></td>
      <td><div class="cel-ativo"><span>${esc(rotuloClasse(x.classe))}</span><small>${esc(x.setor && x.setor.toLowerCase() !== String(x.classe).toLowerCase() ? x.setor : "")}</small></div></td>
      <td class="num">${x.preco != null ? fmtBRL(x.preco) : "—"}</td>
      <td class="num ${(x.variacao_pct || 0) >= 0 ? "pos" : "neg"}">${x.variacao_pct != null ? (x.variacao_pct > 0 ? "+" : "") + fmtNum(x.variacao_pct, 2) + "%" : "—"}</td>
      <td class="num">${x.pl != null ? fmtNum(x.pl, 1) : "—"}</td>
      <td class="num">${x.pvp != null ? fmtNum(x.pvp, 2) : "—"}</td>
      <td class="num">${x.dy_pct != null ? fmtNum(x.dy_pct, 1) + "%" : "—"}</td>
      <td class="num">${x.roic != null ? fmtNum(x.roic, 1) + "%" : "—"}</td>
      <td class="num">${x.roe != null ? fmtNum(x.roe, 1) + "%" : "—"}</td>
      <td class="num ${(x.graham_margem_pct || 0) >= 0 ? "pos" : "neg"}">${x.graham_margem_pct != null ? (x.graham_margem_pct > 0 ? "+" : "") + fmtNum(x.graham_margem_pct, 1) + "%" : "—"}</td>
      <td class="cel-ir" aria-hidden="true">›</td>
    </tr>`).join("") || '<tr><td colspan="11" class="muted">Sem ativos na memória local ainda. Clique em "Sincronizar B3".</td></tr>';
  }
}

async function abrirRaioX(ticker) {
  // Toda empresa agora tem página própria (crises, lobos, dividendos, concorrentes)
  if (window.AtivoPagina) { document.getElementById("modal-raiox")?.classList.add("hidden"); return window.AtivoPagina.abrir(ticker); }
  const tk = (ticker || "").toUpperCase();
  const modal = document.getElementById("modal-raiox");
  const tit = document.getElementById("raiox-titulo");
  const body = document.getElementById("raiox-body");
  if (!modal || !body) return;
  tit.textContent = `Raio-X Individual — ${tk}`;
  body.innerHTML = `<p class="muted">Carregando raio-X completo e concorrentes de ${esc(tk)}...</p>`;
  modal.classList.remove("hidden");

  const r = await fetch(`/api/ativo/raio-x?ticker=${encodeURIComponent(tk)}`);
  const d = await r.json();
  if (!d.ok) { body.innerHTML = `<p class="neg">${esc(d.erro || "Ativo não encontrado")}</p>`; return; }

  const vg = d.visao_geral || {};
  const cot = d.cotacao_atual || {};
  const ind = d.indicadores_atuais || {};
  const val = d.valuation || {};
  const comp = d.comparacao_setorial_e_concorrentes || {};
  const trap = d.dividendos?.dividend_trap || {};
  const sl = d.lente_dos_lobos?.selos_mercado || {};
  const cs = comp.comparativo_setorial || {};

  const concRows = (comp.concorrentes || []).map((c) => `<tr>
    <td><strong style="cursor:pointer;color:var(--orange-bright)" onclick="abrirRaioX('${esc(c.ticker)}')">${esc(c.ticker)}</strong> <span class="muted">${esc((c.nome || "").slice(0, 24))}</span></td>
    <td class="num">${c.preco != null ? fmtBRL(c.preco) : "—"}</td>
    <td class="num">${c.pl != null ? fmtNum(c.pl, 1) : "—"}</td>
    <td class="num">${c.pvp != null ? fmtNum(c.pvp, 2) : "—"}</td>
    <td class="num">${c.dy_pct != null ? fmtNum(c.dy_pct, 1) + "%" : "—"}</td>
    <td class="num">${c.roe != null ? fmtNum(c.roe, 1) + "%" : "—"}</td>
    <td class="num">${c.roic != null ? fmtNum(c.roic, 1) + "%" : "—"}</td>
  </tr>`).join("") || '<tr><td colspan="7" class="muted">Sem concorrentes comparáveis encontrados na memória local.</td></tr>';

  body.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px">
      <div>
        <strong>${esc(vg.nome_comercial || tk)}</strong> · <span class="tag">${esc(vg.classe || "")}</span> <span class="tag">${esc(vg.setor || "")}</span>
        ${d.na_carteira ? '<span class="tag tag-ok">Na sua carteira</span>' : '<span class="tag">Fora da carteira</span>'}
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
        <button class="pill-btn pill-dark" onclick="acaoRapidaAtivo('favorito','${esc(tk)}')">${d.favorito ? "★ Favorito" : "☆ Favoritar"}</button>
        <button class="pill-btn pill-dark" onclick="acaoRapidaAtivo('grafico','${esc(tk)}')">Abrir Gráfico</button>
        <button class="pill-btn pill-dark" onclick="acaoRapidaAtivo('alerta','${esc(tk)}')">Criar Alerta</button>
        <button class="pill-btn pill-orange" onclick="acaoRapidaAtivo('carteira','${esc(tk)}')">Adicionar à carteira</button>
      </div>
    </div>
    <div class="raiox-grid">
      <div class="raiox-kpi"><small>Cotação</small><strong>${cot.preco != null ? fmtBRL(cot.preco) : "—"}</strong></div>
      <div class="raiox-kpi"><small>12 Meses</small><strong class="${(cot.perf_1a || 0) >= 0 ? "pos" : "neg"}">${cot.perf_1a != null ? fmtNum(cot.perf_1a, 1) + "%" : "—"}</strong></div>
      <div class="raiox-kpi"><small>P/L (Med. Setor: ${cs.pl?.mediana_setor ?? "—"})</small><strong>${ind.pl != null ? fmtNum(ind.pl, 1) : "—"}</strong></div>
      <div class="raiox-kpi"><small>P/VP (Med. Setor: ${cs.pvp?.mediana_setor ?? "—"})</small><strong>${ind.pvp != null ? fmtNum(ind.pvp, 2) : "—"}</strong></div>
      <div class="raiox-kpi"><small>DY 12m (Med. Setor: ${cs.dy_pct?.mediana_setor ?? "—"}%)</small><strong>${ind.dy_pct != null ? fmtNum(ind.dy_pct, 2) + "%" : "—"}</strong></div>
      <div class="raiox-kpi"><small>ROE / ROIC</small><strong>${ind.roe != null ? fmtNum(ind.roe, 1) + "%" : "—"} / ${ind.roic != null ? fmtNum(ind.roic, 1) + "%" : "—"}</strong></div>
      <div class="raiox-kpi"><small>Graham (VI)</small><strong>${val.graham_vi != null ? fmtBRL(val.graham_vi) : "—"}</strong></div>
      <div class="raiox-kpi"><small>Preço-Teto Bazin</small><strong>${val.preco_teto_bazin != null ? fmtBRL(val.preco_teto_bazin) : "—"}</strong></div>
    </div>
    <div class="cen-card" style="margin:10px 0;font-size:12px">
      <strong>Lente dos Lobos (${sl.convergencias || 0} convergências):</strong>
      Graham ${sl.graham ? "✓" : "—"} · Buffett ${sl.buffett ? "✓" : "—"} · Greenblatt ${sl.greenblatt ? "✓" : "—"} · Lynch ${sl.lynch ? "✓" : "—"} · Bazin ${sl.bazin ? "✓" : "—"} · Barsi ${sl.barsi ? "✓" : "—"} ·
      <strong>Dividend Trap:</strong> <span class="tag tag-hot">${esc(trap.nivel_risco || "—")}</span> ·
      <strong>Técnica:</strong> RSI(14) ${d.tecnica_resumo?.rsi14 ?? "—"} · SMA50 ${d.tecnica_resumo?.sma50 ?? "—"} · SMA200 ${d.tecnica_resumo?.sma200 ?? "—"}
    </div>
    <h4 style="margin:12px 0 6px">Concorrentes Operacionalmente Compatíveis (${esc(comp.setor_canonico || vg.setor || "Setor")} · amostra: ${comp.tamanho_amostra || 0} · Posição P/L: ${cs.pl?.posicao_ranking ?? "—"}º · Percentil DY: ${cs.dy_pct?.percentil ?? "—"}%)</h4>
    <div class="table-wrap"><table>
      <thead><tr><th>Concorrente</th><th class="num">Preço</th><th class="num">P/L</th><th class="num">P/VP</th><th class="num">DY</th><th class="num">ROE</th><th class="num">ROIC</th></tr></thead>
      <tbody>${concRows}</tbody>
    </table></div>
    ${(d.descobertas_recentes || []).length ? `<h4 style="margin:12px 0 6px">Descobertas Recentes do Radar</h4>${d.descobertas_recentes.map((s) => `<div class="cen-card" style="margin-bottom:6px;font-size:12px"><strong>${esc(s.titulo)}</strong> — ${esc(s.contexto?.o_que_aconteceu || "")}</div>`).join("")}` : ""}
  `;
}
window.abrirRaioX = abrirRaioX;

document.getElementById("btn-sync-memoria")?.addEventListener("click", async (e) => {
  e.target.disabled = true;
  e.target.textContent = "Sincronizando toda a B3...";
  try {
    await fetch("/api/mercado/sincronizar", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    await Promise.all([carregarNovidades(), carregarRadarInteligente(true), carregarCatalogoMemoriaB3(), conectarAutocompleteGlobalB3()]);
  } finally {
    e.target.disabled = false;
    e.target.textContent = "Sincronizar B3";
  }
});
document.getElementById("novidades-janela")?.addEventListener("change", carregarNovidades);
document.querySelectorAll("#radar-escopo-pills .f-pill").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("#radar-escopo-pills .f-pill").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  _radarEscopo = b.dataset.escopo;
  carregarRadarInteligente();
  carregarCatalogoMemoriaB3(document.getElementById("mercado-busca")?.value || "");
}));
document.querySelectorAll("#radar-cat-pills .f-pill").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("#radar-cat-pills .f-pill").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  _radarCat = b.dataset.rcat;
  carregarRadarInteligente();
}));
document.getElementById("mercado-busca")?.addEventListener("input", (e) => carregarCatalogoMemoriaB3(e.target.value, _mercadoMf));
document.querySelectorAll("#mercado-filtros .f-pill").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("#mercado-filtros .f-pill").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  _mercadoSetor = ""; pintarFiltroSetor();
  _mercadoMf = b.dataset.mf;
  carregarCatalogoMemoriaB3(document.getElementById("mercado-busca")?.value || "", b.dataset.mf);
}));
ganchoAba("mercado", () => carregarCatalogoMemoriaB3());
ganchoAba("descobertas", () => { carregarNovidades(); carregarRadarInteligente(true); });
ganchoAba("radar-div", () => { carregarFiltrosSalvosDiv(); carregarRadarDiv(); });

// ============================================================================
// MÓDULOS V3.3 (Paginação Radar, Editor Visual AST, Terminal Interativo, SMTP/WPP, Metas)
// ============================================================================
document.getElementById("ativo-contexto-pill")?.addEventListener("click", () => abrirRaioX(_ativoContexto));

// E1: Controles de paginação, status e agrupamento do Radar
document.getElementById("btn-radar-prev")?.addEventListener("click", () => {
  if (_radarPagina > 1) { _radarPagina--; carregarRadarInteligente(); }
});
document.getElementById("btn-radar-next")?.addEventListener("click", () => {
  if (_radarPagina < _radarTotalPaginas) { _radarPagina++; carregarRadarInteligente(); }
});
["radar-por-pagina", "radar-status-sel", "radar-agrupar-emissor"].forEach((id) => {
  document.getElementById(id)?.addEventListener("change", () => { _radarPagina = 1; carregarRadarInteligente(); });
});

// E2: Editor Visual de Estratégias Sem Código (AST compatível com regras_motor.py)
const evTF=()=>document.getElementById("ev-tf").value;
const evCanal=document.getElementById("ev-canal");
evCanal.onchange=()=>document.getElementById("ev-email").classList.toggle("hidden",!evCanal.value.includes("smtp"));
const af=document.getElementById("form-alerta-regra");
if (af) af.elements.tipo.onchange=()=>{
  const ativo=af.elements.tipo.value==="fundamento";
  af.elements.pl_max.classList.toggle("hidden",!ativo);
  af.elements.pl_max.required=ativo;
};
const OP_PT = { ">": "maior que", ">=": "maior ou igual a", "<": "menor que", "<=": "menor ou igual a", "==": "igual a", cruza_acima: "cruza para cima de", cruza_abaixo: "cruza para baixo de" };
function rotuloOpcao(selId, valor) {
  const o = [...(document.getElementById(selId)?.options || [])].find((x) => x.value === valor);
  return o ? o.textContent.replace(/\s*\((R\$|%)\)\s*$/, "") : ({ volume_relativo_20: "Volume em relação à média", vol_media20: "Volume médio de 20 dias" })[valor] || String(valor ?? "");
}
function rotuloCondicao(c){
  if (c.valor?.desenho_id) return "a linha nº " + esc(c.valor.desenho_id) + " do gráfico";
  const campo = c.valor_campo || c.valor?.campo;
  if (campo) return esc(rotuloOpcao("ev-valor-campo", campo));
  const pct = /%\)\s*$/.test([...(document.getElementById("ev-campo")?.options || [])].find((x) => x.value === c.campo)?.textContent || "");
  return esc(typeof c.valor === "number" ? fmtNum(c.valor, Number.isInteger(c.valor) ? 0 : 2) + (pct ? "%" : "") : c.valor);
}
function fraseCondicao(c) {
  return `${esc(rotuloOpcao("ev-campo", c.campo))} ${OP_PT[c.operador] || esc(c.operador)} ${rotuloCondicao(c)}`;
}
let _evCondicoes = [
  { campo: "dy_pct", operador: ">", valor: 6 },
  { campo: "fcf", operador: ">", valor: 0 },
];

function montarAstAtual() {
  const logica = document.getElementById("ev-logica")?.value || "E";
  return {
    op: logica,
    filhos: _evCondicoes.map((c) => {
      if (c.valor_campo) {
        return { campo: c.campo, operador: c.operador, valor: { campo: c.valor_campo } };
      }
      return { campo: c.campo, operador: c.operador, valor: c.valor };
    }),
  };
}

function renderEvCondicoes() {
  const list = document.getElementById("ev-condicoes-lista");
  const resumo = document.getElementById("ev-resumo-ptbr");
  if (!list) return;
  const logica = document.getElementById("ev-logica")?.value || "E";
  list.innerHTML = _evCondicoes.map((c, idx) => `<div class="ev-cond-row"><span>${fraseCondicao(c)}</span>
      <button type="button" class="btn-del" aria-label="Remover condição" onclick="removerEvCondicao(${idx})">✕</button></div>`).join("")
    || '<span class="muted">Nenhuma condição ainda. Escolha acima e clique em "Adicionar condição".</span>';
  if (resumo) {
    resumo.innerHTML = _evCondicoes.length
      ? `Procurar ativos com ${_evCondicoes.map((c) => `<strong>${fraseCondicao(c)}</strong>`).join(logica === "OU" ? " ou " : " e ")}.`
      : "Adicione uma condição para ver a regra em uma frase.";
  }
}
window.removerEvCondicao = (idx) => { _evCondicoes.splice(idx, 1); renderEvCondicoes(); };

document.getElementById("ev-ref-tipo")?.addEventListener("change", (e) => {
  const isCampo = e.target.value !== "valor";
  document.getElementById("ev-valor")?.classList.toggle("hidden", isCampo);
  document.getElementById("ev-valor-campo")?.classList.toggle("hidden",e.target.value!=="campo");
  document.getElementById("ev-linha").classList.toggle("hidden",e.target.value!=="linha_grafico");
  if(e.target.value==="linha_grafico") atualizarLinhas();
});
async function atualizarLinhas(){
  const el=document.getElementById("ev-linha");
  el.innerHTML="";
  const tk=document.getElementById("ev-ticker").value.trim().toUpperCase();
  const ds=await carregarDesenhosTerminal(tk,evTF());
  for(const d of ds.filter(d=>["linha_horizontal","horizontal","linha_tendencia","tendencia","raio","suporte","resistencia"].includes(d.tipo))) el.add(new Option(d.nome||d.tipo,d.id));
  if(!el.length) el.add(new Option("Desenhe uma linha no gráfico",""));
}
for (const id of ["ev-tf","ev-ticker"]) document.getElementById(id).addEventListener("change",()=>{if(document.getElementById("ev-ref-tipo").value==="linha_grafico") atualizarLinhas()});
document.getElementById("ev-logica")?.addEventListener("change", renderEvCondicoes);
document.getElementById("ev-ticker")?.addEventListener("input", (e) => { e.target.dataset.userEdited = "1"; });

document.getElementById("btn-ev-add-cond")?.addEventListener("click", () => {
  let campo = document.getElementById("ev-campo")?.value || "fechamento";
  if (campo === "volume_relativo") campo = "volume_relativo_20";
  const operador = document.getElementById("ev-op")?.value || ">";
  const refTipo = document.getElementById("ev-ref-tipo")?.value || "valor";
  if(refTipo==="linha_grafico"){
    const id=Number(document.getElementById("ev-linha").value);
    if(!id){alert("Selecione uma linha salva para o ativo e período.");return;}
    _evCondicoes.push({campo,operador,valor:{desenho_id:id}});
  } else if (refTipo === "valor") {
    const val = Number(document.getElementById("ev-valor")?.value || 0);
    _evCondicoes.push({ campo, operador, valor: val });
  } else {
    const vc = document.getElementById("ev-valor-campo")?.value || "sma20";
    _evCondicoes.push({ campo, operador, valor_campo: vc });
  }
  renderEvCondicoes();
});

document.getElementById("btn-ev-preset-romp")?.addEventListener("click", () => {
  document.getElementById("ev-nome").value = "Rompimento com volume";
  _evCondicoes = [
    { campo: "fechamento", operador: ">", valor_campo: "sma20" },
    { campo: "volume_relativo_20", operador: ">", valor: 1.5 },
  ];
  renderEvCondicoes();
});
document.getElementById("btn-ev-preset-renda")?.addEventListener("click", () => {
  document.getElementById("ev-nome").value = "Renda segura";
  _evCondicoes = [
    { campo: "dy_pct", operador: ">", valor: 6 },
    { campo: "fcf", operador: ">", valor: 0 },
    { campo: "roe", operador: ">=", valor: 12 },
  ];
  renderEvCondicoes();
});

async function carregarEstrategiasVisuaisUI() {
  try {
    const r = await fetch("/api/estrategias-visuais");
    const d = await r.json();
    const box = document.getElementById("ev-salvas-box");
    if (!box) return;
    const ests = d.estrategias || [];
    window._evSalvas=ests;
    box.innerHTML = ests.length
      ? `<h4 class="rs-tit">Salvas por você</h4><div class="rs-lista">${ests.map((e) => `<div class="rs-item">
          <button type="button" class="rs-abrir" onclick='carregarEvNoEditor(window._evSalvas.find(x=>x.id===${Number(e.id)}))'><strong>${esc(e.nome)}</strong><span>abrir para testar ou editar</span></button>
          <button type="button" class="btn-del" aria-label="Apagar regra" onclick="excluirEvUI(${e.id})">✕</button></div>`).join("")}</div>`
      : '<p class="muted rs-vazio">Você ainda não salvou nenhuma regra.</p>';
  } catch (_) {}
}
window.carregarEvNoEditor = (e) => {
  const ast=e?.regra||e?.regra_ast;
  if(!ast) return;
  document.getElementById("ev-nome").value=e.nome;
  document.getElementById("ev-logica").value=ast.op||"E";
  document.getElementById("ev-tf").value=e.universo?.timeframe||"1D";
  if(e.universo?.ticker)document.getElementById("ev-ticker").value=e.universo.ticker;
  _evCondicoes=(ast.filhos||[ast]).map(c=>({...c}));
  abrirConstrutorRegra();
};
window.excluirEvUI = async (id) => {
  await fetch(`/api/estrategias-visuais/${id}`, { method: "DELETE" });
  await carregarEstrategiasVisuaisUI();
};

document.getElementById("btn-ev-testar-radar")?.addEventListener("click", async () => {
  const out = document.getElementById("ev-resultado-box");
  out.innerHTML = '<span class="muted">Conferindo a regra em todos os ativos da bolsa…</span>';
  if(_evCondicoes.some(c=>c.valor?.desenho_id)){
    out.textContent="Esta regra usa uma linha desenhada no gráfico de um ativo. Use \"Quando aconteceu no passado\".";
    return;
  }
  const r = await fetch("/api/regras/avaliar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ regra_ast: montarAstAtual(), timeframe:evTF() }),
  });
  const d = await r.json();
  if (!d.ok) { out.innerHTML = `<span class="neg">${esc((d.erros || [d.erro]).join("; "))}</span>`; return; }
  const rows = (d.aprovados || []).map((a) => `<tr class="linha-clicavel" onclick="abrirRaioX('${esc(a.ticker)}')">
    <td><div class="cel-ativo"><strong>${esc(a.ticker)}</strong><small>${esc((a.nome || "").slice(0, 34))}</small></div></td>
    <td class="muted">${esc(a.setor || "—")}</td>
    <td class="num">${a.preco != null ? fmtBRL(a.preco) : "—"}</td>
    <td class="num">${a.dy_pct != null ? fmtNum(a.dy_pct, 1) + "%" : "—"}</td>
    <td class="num">${a.pl != null ? fmtNum(a.pl, 1) : "—"}</td>
    <td class="num">${a.roe != null ? fmtNum(a.roe, 1) + "%" : "—"}</td>
  </tr>`).join("");
  const nfmt = (v) => Number(v || 0).toLocaleString("pt-BR");
  out.innerHTML = `<div class="ev-teste"><p class="ev-teste-frase"><strong>${nfmt(d.total_aprovados)}</strong> ${d.total_aprovados === 1 ? "ativo atende" : "ativos atendem"} à regra hoje
      <span>de ${nfmt(d.total_avaliados)} avaliados${d.sem_dados ? ` · ${nfmt(d.sem_dados)} sem dado suficiente` : ""}</span></p>
    ${rows ? `<div class="table-wrap" data-paginar="10"><table><thead><tr><th>Ativo</th><th>Setor</th><th class="num">Preço</th><th class="num">DY</th><th class="num">P/L</th><th class="num">ROE</th></tr></thead><tbody>${rows}</tbody></table></div>` : '<p class="muted">Nenhum ativo da bolsa cumpre a regra hoje. Tente afrouxar uma condição.</p>'}</div>`;
  window.ligarRecolherPaginar?.(out);
});

document.getElementById("btn-ev-testar-hist")?.addEventListener("click", async () => {
  const tk = (document.getElementById("ev-ticker")?.value || _ativoContexto || "PETR4").trim().toUpperCase();
  const out = document.getElementById("ev-resultado-box");
  out.innerHTML = `<span class="muted">Simulando com o histórico disponível de ${esc(tk)}...</span>`;
  const r = await fetch("/api/regras/simular", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ticker: tk, regra_ast: montarAstAtual(), timeframe:evTF(), anos: 2 }),
  });
  const d = await r.json();
  if (!d.ok) { out.innerHTML = `<span class="neg">${esc(d.erro || "Erro na simulação")}</span>`; return; }
  const ult = (d.ocorrencias || []).slice(-10).reverse().map((o) => `<span class="ev-data"><b>${esc(fmtDataBR(o.data))}</b>${fmtBRL(o.fechamento)}</span>`).join("");
  out.innerHTML = `<div class="ev-teste"><p class="ev-teste-frase"><strong>${d.total_sinais}</strong> ${d.total_sinais === 1 ? "vez" : "vezes"} em ${esc(tk)}
      <span>de ${esc(fmtDataBR(d.inicio))} a ${esc(fmtDataBR(d.fim))} · ${Number(d.total_candles || 0).toLocaleString("pt-BR")} períodos olhados (${fmtNum(d.taxa_ocorrencia_pct, 1)}% deles)</span></p>
    ${ult ? `<p class="muted ev-teste-sub">As ${Math.min(10, d.total_sinais)} mais recentes, com o preço de fechamento do dia:</p><div class="ev-datas">${ult}</div>` : '<p class="muted">A regra não aconteceu nenhuma vez nesse período.</p>'}</div>`;
});

document.getElementById("btn-ev-salvar")?.addEventListener("click", async () => {
  const nome = (document.getElementById("ev-nome")?.value || "Estratégia Visual").trim();
  const r = await fetch("/api/estrategias-visuais", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nome, regra_ast: montarAstAtual(), universo:{ticker:document.getElementById("ev-ticker").value,timeframe:evTF()} }),
  });
  const d = await r.json();
  document.getElementById("ev-resultado-box").innerHTML = d.ok
    ? `<span class="pos">Regra "${esc(nome)}" salva. Ela aparece em "Suas regras", no topo desta página.</span>`
    : `<span class="neg">${esc((d.erros || [d.erro]).join("; "))}</span>`;
  await carregarEstrategiasVisuaisUI();
});

document.getElementById("btn-ev-virar-alerta")?.addEventListener("click", async () => {
  const tk = (document.getElementById("ev-ticker")?.value || _ativoContexto || "PETR4").trim().toUpperCase();
  const destino=document.getElementById("ev-email").value.trim();
  const saida=document.getElementById("ev-resultado-box");
  if(evCanal.value==="app+smtp"){
    if(!destino||!document.getElementById("ev-email").checkValidity()){saida.textContent="Informe o e-mail de destino.";return;}
    const cfg=(await (await fetch("/api/notificacoes/canais")).json()).canais?.smtp;
    if(!cfg?.habilitado||!cfg.config?.host){saida.textContent="Configure o e-mail na aba Alertas e volte aqui para ativar a regra.";return;}
  }
  const r = await fetch("/api/alertas/regras", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tipo: "regra_visual", ticker: tk, regra_visual: montarAstAtual(), parametros:{timeframe:evTF(),max_dias_defasagem:evTF()==="1M"?35:evTF()==="1S"?10:evTF()==="1D"?5:0}, canal:evCanal.value, destino:evCanal.value==="app"?"":destino, intervalo_min: 60 }),
  });
  const d = await r.json();
  if(d.ok) await fetch("/api/alertas/avaliar",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
  document.getElementById("ev-resultado-box").innerHTML = d.ok
    ? `<span class="pos">Pronto: você será avisado quando a regra acontecer em <strong>${esc(tk)}</strong> (${evCanal.value==="app"?"aqui no app":"no app e em "+esc(destino)}). Acompanhe em Alertas.</span>`
    : `<span class="neg">${esc(d.erro || "Erro ao criar alerta")}</span>`;
});

// E3: Controles do Terminal Interativo
document.querySelectorAll("[data-draw-tool]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("[data-draw-tool]").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    if (_termController) _termController.setTool(btn.dataset.drawTool);
  });
});
document.getElementById("btn-term-autofit")?.addEventListener("click", () => _termController?.autoFit());
document.getElementById("btn-term-latest")?.addEventListener("click", () => _termController?.goToLatest());
document.getElementById("btn-term-undo")?.addEventListener("click", () => _termController?.undo());
document.getElementById("btn-term-redo")?.addEventListener("click", () => _termController?.redo());
document.getElementById("term-goto-date")?.addEventListener("change", (e) => _termController?.goToDate(e.target.value));
["term-escala", "term-layout", "chk-ind-sma", "chk-ind-ema", "chk-ind-bb", "chk-ind-vwap"].forEach((id) => {
  document.getElementById(id)?.addEventListener("change", carregarTerminal);
});
document.getElementById("btn-term-fullscreen")?.addEventListener("click", () => {
  const card = document.getElementById("term-card-principal");
  if (!card) return;
  if (!document.fullscreenElement) card.requestFullscreen?.();
  else document.exitFullscreen?.();
});
document.getElementById("btn-term-save-ws")?.addEventListener("click", async () => {
  const nome = window.prompt("Nome do workspace gráfico:", `Workspace ${_ativoContexto}`) || "Workspace Padrão";
  await fetch("/api/workspaces", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      nome,
      config: {
        ticker: document.getElementById("term-ticker")?.value,
        tf: document.getElementById("term-tf")?.value,
        tipo: document.getElementById("term-tipo")?.value,
        escala: document.getElementById("term-escala")?.value,
        layout: document.getElementById("term-layout")?.value,
      },
    }),
  });
  alert(`Workspace "${nome}" salvo localmente.`);
});

// E4 + E5: SMTP, WhatsApp Simulado e Fila Persistente
document.getElementById("form-smtp-config")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const raw = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/notificacoes/canais", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      canal: "smtp",
      habilitado: true,
      config: { host: raw.host, porta: Number(raw.porta || 587), seguranca: raw.seguranca, usuario: raw.usuario, remetente: raw.usuario },
      segredo: raw.segredo || null,
    }),
  });
  const d = await r.json();
  if(d.ok) e.target.elements.segredo.value="";
  document.getElementById("smtp-status-box").dataset.feedback="1";
  document.getElementById("smtp-status-box").innerHTML = d.ok
    ? `<span class="pos">SMTP salvo (${esc(d.armazenamento_segredo)}). Senha não gravada no SQLite.</span>`
    : `<span class="neg">${esc(d.erro)}</span>`;
});
document.getElementById("btn-smtp-testar-con")?.addEventListener("click", async () => {
  const raw = Object.fromEntries(new FormData(document.getElementById("form-smtp-config")).entries());
  const box = document.getElementById("smtp-status-box");
  box.dataset.feedback="1";
  box.textContent = "Testando conexão TLS/STARTTLS...";
  const r = await fetch("/api/notificacoes/smtp/testar-conexao", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ config: { host: raw.host, porta: Number(raw.porta || 587), seguranca: raw.seguranca, usuario: raw.usuario }, segredo: raw.segredo || null }),
  });
  const d = await r.json();
  box.innerHTML = d.ok ? `<span class="pos">${esc(d.mensagem)}</span>` : `<span class="neg">${esc(d.erro)}</span>`;
});
document.getElementById("btn-smtp-enviar-teste")?.addEventListener("click", async () => {
  const raw = Object.fromEntries(new FormData(document.getElementById("form-smtp-config")).entries());
  const box = document.getElementById("smtp-status-box");
  box.dataset.feedback="1";
  if (!raw.destino_teste) { box.innerHTML = '<span class="neg">Informe o e-mail de destino para o teste.</span>'; return; }
  box.textContent = "Enviando e-mail de teste...";
  const r = await fetch("/api/notificacoes/smtp/enviar-teste", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ config: { host: raw.host, porta: Number(raw.porta || 587), seguranca: raw.seguranca, usuario: raw.usuario }, destino: raw.destino_teste, segredo: raw.segredo || null }),
  });
  const d = await r.json();
  box.innerHTML = d.ok ? `<span class="pos">${esc(d.mensagem)}</span>` : `<span class="neg">${esc(d.erro)}</span>`;
});
document.getElementById("form-wpp-sim")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const raw = Object.fromEntries(new FormData(e.target).entries());
  const r = await fetch("/api/notificacoes/whatsapp/simular", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(raw),
  });
  const d = await r.json();
  document.getElementById("wpp-sim-box").innerHTML = `<div class="cen-card">
    <div class="muted" style="font-size:12px;margin-bottom:6px">${esc(d.aviso)}</div>
    <pre style="white-space:pre-wrap;margin:0;font-size:12px">${esc(d.mensagem)}</pre>
    <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
      <a class="pill-btn pill-dark" href="${esc(d.wa_me_url)}" target="_blank" rel="noopener">Abrir no WhatsApp (manual)</a>
      <span class="tag tag-ok">Privacidade verificada</span>
    </div>
  </div>`;
  await carregarAlertas();
});
document.getElementById("btn-processar-fila")?.addEventListener("click", async () => {
  await fetch("/api/notificacoes/fila/processar", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await carregarAlertas();
});

// E6: Simulador Esforço × Tempo × Retorno & Horas Operacionais
/* ---------- Metas ---------- */
const mesesTxt = (n) => { const a = Math.floor(n / 12), m = n % 12; return [a ? `${a} ${a === 1 ? "ano" : "anos"}` : "", m ? `${m} ${m === 1 ? "mês" : "meses"}` : ""].filter(Boolean).join(" e ") || "agora"; };
const dataEm = (n) => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() + n); return d.toLocaleDateString("pt-BR", { month: "long", year: "numeric" }); };
const dataCurta = (n) => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() + n); return d.toLocaleDateString("pt-BR", { month: "short", year: "numeric" }).replace(". de ", "/").replace(" de ", "/"); };
const META_GUARDADA = "carteirada_meta", METAS_GUARDADAS = "carteirada_metas";
/* Várias metas com nome (casa, aposentadoria, reserva). Ficam guardadas neste navegador. */
const METAS = { lista: [], ativa: 0, nova: false };
(function lerMetas() {
  try { METAS.lista = JSON.parse(localStorage.getItem(METAS_GUARDADAS) || "[]") || []; } catch (e) { METAS.lista = []; }
  if (!METAS.lista.length) {   // quem já tinha a meta única continua com ela
    try { const antiga = JSON.parse(localStorage.getItem(META_GUARDADA) || "null"); if (antiga) METAS.lista = [{ nome: "Minha meta", ...antiga }]; } catch (e) {}
  }
  METAS.ativa = Math.min(Math.max(0, Number(localStorage.getItem("carteirada_meta_ativa")) || 0), Math.max(0, METAS.lista.length - 1));
})();
function guardarMetas() { try { localStorage.setItem(METAS_GUARDADAS, JSON.stringify(METAS.lista)); localStorage.setItem("carteirada_meta_ativa", String(METAS.ativa)); } catch (e) {} }

function metaPadrao(f) {
  // ponto de partida: o que a pessoa tem hoje e a inflação dos últimos 12 meses
  f.reset();
  const total = Number(ESTADO?.carteira?.resumo?.total_atual) || 0, ipca = Number(ESTADO?.carteira?.macro?.ipca_12m?.valor) || 0;
  if (total > 0) { f.capital_inicial.value = Math.round(total); f.meta.value = Math.max(100000, Math.ceil((total * 3) / 50000) * 50000); }
  if (ipca > 0) f.inflacao_anual_pct.value = Math.round(ipca * 10) / 10;
}
function metaNoForm(f, m) {
  if (m) Object.entries(m).forEach(([k, v]) => { if (f.elements[k]) f.elements[k].value = v; }); else metaPadrao(f);
  f.objetivo.dispatchEvent(new Event("change", { bubbles: true }));
}
function pintarListaMetas() {
  const box = document.getElementById("metas-lista");
  if (!box) return;
  box.innerHTML = METAS.lista.length
    ? `<div class="mt-metas-abas" role="tablist">${METAS.lista.map((m, i) => `<button type="button" role="tab" class="p-pill${i === METAS.ativa ? " active" : ""}" data-meta-i="${i}" aria-selected="${i === METAS.ativa}">${esc(m.nome || "Meta " + (i + 1))}</button>`).join("")}</div>
       <button type="button" class="link-btn mt-apagar" data-meta-apagar>Apagar esta meta</button>`
    : `<p class="mt-metas-vazio"><b>Você ainda não criou nenhuma meta.</b> A conta abaixo é um exemplo com o que você tem hoje na carteira.</p>`;
}
function abrirFormMeta(nova) {
  const f = document.getElementById("form-metas-sim");
  METAS.nova = nova;
  if (nova) { metaPadrao(f); f.nome.value = ""; f.objetivo.dispatchEvent(new Event("change", { bubbles: true })); }
  const dlg = f.closest("dialog"), tit = dlg?.querySelector(".ficha-cab strong"), env = f.querySelector('button[type="submit"]');
  if (tit) tit.textContent = nova ? "Criar meta" : "Ajustar esta meta";
  if (env) env.textContent = nova ? "Criar meta" : "Salvar meta";
  if (dlg && !dlg.open) { dlg.showModal(); f.nome.focus({ preventScroll: true }); }
}

function prepararFormMetas() {
  const f = document.getElementById("form-metas-sim");
  if (!f || f.dataset.pronto) return;
  f.dataset.pronto = "1";
  const alternar = () => f.classList.toggle("por-renda", f.objetivo.value === "renda");
  f.objetivo.addEventListener("change", alternar);
  metaNoForm(f, METAS.lista[METAS.ativa]);
  const acoes = f.closest(".card")?.querySelector(".card-acoes");
  const ajustar = acoes?.querySelector('[data-ficha-de="form-metas-sim"]');
  if (acoes && !acoes.querySelector("[data-meta-criar]")) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "pill-btn pill-orange"; b.dataset.metaCriar = ""; b.textContent = "Criar meta";
    acoes.appendChild(b);
    b.addEventListener("click", () => abrirFormMeta(true));
  }
  // o botão de ajustar só faz sentido quando existe uma meta criada; ao abrir, o formulário volta para a meta ativa
  ajustar?.addEventListener("click", () => { METAS.nova = false; metaNoForm(f, METAS.lista[METAS.ativa]); abrirFormMeta(false); }, true);
  f.closest("dialog")?.addEventListener("close", () => { if (METAS.nova) { METAS.nova = false; metaNoForm(f, METAS.lista[METAS.ativa]); } });
  document.getElementById("metas-lista")?.addEventListener("click", (e) => {
    const t = e.target.closest("[data-meta-i]");
    if (t) { METAS.ativa = Number(t.dataset.metaI); guardarMetas(); metaNoForm(f, METAS.lista[METAS.ativa]); executarSimulacaoMetas(); return; }
    const ap = e.target.closest("[data-meta-apagar]");
    if (!ap) return;
    if (!ap.dataset.confirma) { ap.dataset.confirma = "1"; ap.textContent = "Apagar mesmo?"; ap.classList.add("perigo"); setTimeout(() => { if (ap.isConnected) { delete ap.dataset.confirma; ap.textContent = "Apagar esta meta"; ap.classList.remove("perigo"); } }, 4000); return; }
    METAS.lista.splice(METAS.ativa, 1); METAS.ativa = Math.max(0, METAS.ativa - 1); guardarMetas();
    metaNoForm(f, METAS.lista[METAS.ativa]); executarSimulacaoMetas();
    window.toast?.("Meta apagada.", "ok");
  });
}

async function executarSimulacaoMetas(salvar) {
  const f = document.getElementById("form-metas-sim");
  if (!f) return;
  prepararFormMetas();
  const raw = Object.fromEntries(new FormData(f).entries());
  if (salvar) {   // enviar o formulário cria a meta nova ou salva a que está aberta
    raw.nome = String(raw.nome || "").trim() || (raw.objetivo === "renda" ? "Viver de renda" : "Meta " + (METAS.nova || !METAS.lista.length ? METAS.lista.length + 1 : METAS.ativa + 1));
    if (METAS.nova || !METAS.lista.length) { METAS.lista.push(raw); METAS.ativa = METAS.lista.length - 1; window.toast?.(`Meta "${raw.nome}" criada.`, "ok"); }
    else METAS.lista[METAS.ativa] = raw;
    METAS.nova = false;
    guardarMetas();
  }
  pintarListaMetas();
  { const aj = document.querySelector('[data-ficha-de="form-metas-sim"]'); if (aj) aj.hidden = !METAS.lista.length; }
  const d = await (await fetch("/api/metas/simular", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(raw) })).json();
  const box = document.getElementById("metas-resultado-box");
  const rb = d.resultado_base || {}, pr = d.parametros || {}, sens = d.sensibilidade || {}, al = d.alavancas || {}, pz = d.prazo_desejado;
  const real = pr.modo_retorno === "real";
  if (!box) return;
  if (rb.meses == null) {
    box.innerHTML = `<div class="vazio-bloco"><b>Com esses números a meta não fecha</b><p>${esc(rb.motivo || "Aumente o aporte, o prazo ou o retorno esperado.")}</p></div>`;
  } else {
    const trs = d.trajetorias || [], base = trs.find((t) => t.nome === "Base") || trs[1] || trs[0];
    const pts = base.pontos, H = pts[pts.length - 1].mes;
    const yMax = Math.max(pr.meta * 1.12, 1);
    const xy = (p, campo) => `${(p.mes / H) * 100},${100 - (Math.min(p[campo], yMax) / yMax) * 100}`;
    const yMeta = 100 - (pr.meta / yMax) * 100;
    // cada linha para no mês em que bate a meta; o ponto de chegada fica em cima da linha da meta
    const ate = (t) => (t.meses != null ? t.pontos.filter((p) => p.mes < t.meses) : t.pontos);
    const linha = (t, cls) => `<polyline class="${cls}" points="${ate(t).map((p) => xy(p, "valor")).join(" ")}${t.meses != null ? ` ${(t.meses / H) * 100},${yMeta}` : ""}" vector-effect="non-scaling-stroke"/>`;
    const chegada = (t, cls) => (t.meses != null ? `<i class="mt-chegada ${cls}" style="left:${(t.meses / H) * 100}%;top:${yMeta}%"></i>` : "");
    const ptsArea = ate(base), fimArea = base.meses != null ? (base.meses / H) * 100 : 100;
    const ultimoAp = base.meses != null ? pts.find((p) => p.mes >= base.meses) || pts[pts.length - 1] : pts[pts.length - 1];
    const area = `<polygon class="mt-aporte" points="0,100 ${ptsArea.map((p) => xy(p, "aportado")).join(" ")} ${fimArea},${100 - (Math.min(ultimoAp.aportado, yMax) / yMax) * 100} ${fimArea},100"/>`;
    const anos = Math.round(H / 12), passoAno = Math.max(1, Math.ceil(anos / 8));
    const eixo = Array.from({ length: Math.floor(anos / passoAno) + 1 }, (_, i) => i * passoAno);
    const hoje = Math.min(100, (pr.capital_inicial / pr.meta) * 100);
    const cen = (c) => `<div class="${c.nome === "Base" ? "ativo" : ""}"><span>${esc(c.nome)} · ${fmtNum(c.taxa_aplicada_pct, 1)}% ao ano${real ? " acima da inflação" : ""}</span>
      <b>${c.meses != null ? esc(dataEm(c.meses)) : "não fecha"}</b><em>${c.meses != null ? `${mesesTxt(c.meses)} · ${fmtBRL(c.total_aportado)} do bolso, ${fmtBRL(c.juros_acumulados)} de rendimento` : esc(c.motivo || "")}</em></div>`;
    const quanto = (m) => (m == null ? "—" : m === 0 ? "não muda o prazo" : `${mesesTxt(Math.abs(m))} ${m > 0 ? "antes" : "depois"}`);
    const alav = [
      { rot: `Aportando ${fmtBRL(sens.aporte_extra)} a mais por mês`, val: quanto(sens.economia_meses), tom: sens.economia_meses > 0 ? "pos" : "" },
      pz ? { rot: `Para chegar em ${fmtNum(pz.anos, Number.isInteger(pz.anos) ? 0 : 1)} ${pz.anos === 1 ? "ano" : "anos"}`, val: pz.aporte_necessario == null ? "—" : `${fmtBRL(pz.aporte_necessario)} por mês`, sub: pz.diferenca > 0 ? `${fmtBRL(pz.diferenca)} a mais que o aporte de hoje` : pz.diferenca < 0 ? `sobram ${fmtBRL(-pz.diferenca)} do aporte de hoje` : "", tom: "ambar" }
         : { rot: "Aumentando o aporte 5% a cada ano", val: quanto(al.aporte_crescendo_5_meses), tom: al.aporte_crescendo_5_meses > 0 ? "pos" : "" },
      { rot: "Se render 1 ponto a mais por ano", val: quanto(al.retorno_mais_1pp_meses), tom: al.retorno_mais_1pp_meses > 0 ? "pos" : "" },
      { rot: "Se render 1 ponto a menos por ano", val: quanto(al.retorno_menos_1pp_meses), tom: al.retorno_menos_1pp_meses < 0 ? "neg" : "" },
    ];
    box.innerHTML = `
      <div class="mt-hero">
        <div class="mt-quando"><span>${pr.renda_mensal_desejada ? `Para receber ${fmtBRL(pr.renda_mensal_desejada)} por mês você precisa de ${fmtBRL(pr.meta)}. Você chega em` : `Você chega em ${fmtBRL(pr.meta)} em`}</span>
          <b>${esc(dataEm(rb.meses))}</b>
          <small>${rb.meses === 0 ? "Você já tem esse valor." : `Daqui a ${mesesTxt(rb.meses)}, aportando ${fmtBRL(pr.aporte_mensal)} por mês${pr.crescimento_aporte_aa_pct ? ` e aumentando ${fmtNum(pr.crescimento_aporte_aa_pct, 1)}% por ano` : ""}.`}</small></div>
        <div class="mt-caminho"><span>Hoje você tem ${fmtNum(hoje, hoje < 10 ? 1 : 0)}% da meta</span>
          <div class="mt-trilho"><i style="width:${hoje}%"></i>${(d.marcos || []).slice(0, 3).map((m) => `<u style="left:${m.pct}%"></u>`).join("")}</div>
          <div class="mt-marcos">${(d.marcos || []).map((m) => `<div><b>${m.pct}%</b><span>${m.mes == null ? "—" : m.mes === 0 ? "já tem" : esc(dataCurta(m.mes))}</span></div>`).join("")}</div>
          <div class="mt-partes"><div><span>Sai do seu bolso</span><b class="num">${fmtBRL(rb.total_aportado)}</b></div><div><span>Vem do rendimento</span><b class="num pos">${fmtBRL(rb.juros_acumulados)}</b></div></div>
        </div>
      </div>
      <div class="mt-chart">
        <div class="bn-leitura" id="mt-leitura">Passe o mouse no gráfico</div>
        <div class="mt-area" id="mt-area">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${area}${trs[0] && trs[0] !== base ? linha(trs[0], "mt-l cons") : ""}${trs[2] ? linha(trs[2], "mt-l otim") : ""}${linha(base, "mt-l base")}
            <line class="mt-meta" x1="0" x2="100" y1="${yMeta}" y2="${yMeta}" vector-effect="non-scaling-stroke"/></svg>
          <span class="mt-meta-rot" style="top:${yMeta}%">meta · ${fmtBRL(pr.meta)}</span>
          ${trs[0] && trs[0] !== base ? chegada(trs[0], "cons") : ""}${trs[2] ? chegada(trs[2], "otim") : ""}${chegada(base, "base")}
          <i class="mt-cursor" id="mt-cursor" hidden></i>
        </div>
        <div class="mt-eixo">${eixo.map((a) => `<span style="left:${((a * 12) / H) * 100}%">${a === 0 ? "hoje" : a + (a === 1 ? " ano" : " anos")}</span>`).join("")}</div>
        <div class="bn-legenda"><span><i class="lg-seu"></i>O que saiu do seu bolso</span><span><i class="lg-mt base"></i>Base</span><span><i class="lg-mt otim"></i>Otimista</span><span><i class="lg-mt cons"></i>Conservador</span></div>
      </div>
      <div class="mt-trio">${(d.cenarios || []).map(cen).join("")}</div>
      <div class="mt-alav-bloco"><h4>O que encurta o caminho</h4>
        <div class="mt-alavancas">${alav.map((x) => `<div><span>${x.rot}</span><b class="${x.tom || ""}">${x.val}</b>${x.sub ? `<small>${x.sub}</small>` : ""}</div>`).join("")}</div></div>
      <p class="bn-nota">${real ? "Valores em dinheiro de hoje: o retorno já desconta a inflação informada. " : "Valores na moeda da época, sem descontar a inflação. "}Conta com retorno constante: a bolsa oscila e nenhum retorno é garantido.</p>`;
    const areaEl = box.querySelector("#mt-area"), leit = box.querySelector("#mt-leitura"), cur = box.querySelector("#mt-cursor");
    areaEl.addEventListener("mousemove", (e) => {
      const r = areaEl.getBoundingClientRect(), fx = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
      const i = Math.round(fx * (pts.length - 1)), p = pts[i];
      cur.hidden = false; cur.style.left = (p.mes / H) * 100 + "%";
      leit.innerHTML = `<b>${esc(dataEm(p.mes))}</b> · ${trs.map((t) => `${esc(t.nome.toLowerCase())} ${t.meses != null && p.mes >= t.meses ? "já chegou" : fmtBRL(t.pontos[i].valor)}`).join(" · ")} · do bolso ${fmtBRL(p.aportado)}`;
    });
    areaEl.addEventListener("mouseleave", () => { cur.hidden = true; leit.textContent = "Passe o mouse no gráfico"; });
  }
  const divBox = document.getElementById("metas-div-obs-box"), dv = d.dividendos_observados || {};
  if (divBox) {
    const em = (dv.concentracao_emissores || []).slice(0, 5), maxEm = Math.max(1, ...em.map((x) => x.valor));
    divBox.innerHTML = `
      <div class="mt-renda"><div><span>Com ${fmtBRL(pr.meta)} rendendo ${fmtNum(sens.dy_carteira_pct, 1)}% ao ano em proventos</span><b class="num pos">${UI.dinheiro(sens.renda_mensal_na_meta)}</b><small>por mês</small></div>
        <div><span>Se os proventos caírem ${fmtNum(sens.corte_dividendo_pct, 0)}%</span><b class="num">${UI.dinheiro(sens.renda_mensal_apos_corte)}</b><small>por mês</small></div></div>
      ${dv.disponivel ? `<div class="mt-quem"><h4>De quem vem a sua renda hoje</h4><p class="muted">${fmtBRL(dv.total_12m)} em 12 meses, ${fmtBRL(dv.media_mensal)} por mês em média. ${dv.top1_pct >= 40 ? `Atenção: ${fmtNum(dv.top1_pct, 0)}% vem de uma empresa só.` : `As três maiores pagam ${fmtNum(dv.top3_pct, 0)}% do total.`}</p>
        ${em.map((x) => `<div class="mt-barra"><b>${esc(x.emissor)}</b><i><u style="width:${(x.valor / maxEm) * 100}%"></u></i><span class="num">${fmtBRL(x.valor)}</span><em>${fmtNum(x.peso_pct, 0)}%</em></div>`).join("")}</div>`
        : '<p class="muted">Ainda não há proventos registrados nos últimos 12 meses para mostrar de quem vem a sua renda.</p>'}`;
  }
}

async function executarSimulacaoHoras() {
  const f = document.getElementById("form-metas-horas");
  if (!f) return;
  const raw = Object.fromEntries(new FormData(f).entries());
  const d = await (await fetch("/api/metas/horas", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(raw) })).json();
  const box = document.getElementById("metas-horas-box");
  if (!box) return;
  const maxV = Math.max(1, d.valor_final_carteira || 0, d.valor_final_benchmark || 0), ganhou = (d.excesso_reais || 0) >= 0;
  box.innerHTML = `
    <div class="mt-renda"><div><span>Cada hora sua rendeu</span><b class="num ${ganhou ? "pos" : "neg"}">${d.reais_por_hora != null ? UI.dinheiro(d.reais_por_hora) : "—"}</b><small>${fmtNum(d.horas_totais, 0)} horas em ${esc(String(raw.meses_periodo))} meses</small></div>
      <div><span>${ganhou ? "A mais que o índice" : "A menos que o índice"}</span><b class="num">${UI.dinheiro(Math.abs(d.excesso_reais || 0))}</b><small>${d.excesso_pct >= 0 ? "+" : ""}${fmtNum(d.excesso_pct, 2)}% no período</small></div></div>
    <div class="mt-quem">
      <div class="mt-barra"><b>Sua carteira</b><i><u style="width:${((d.valor_final_carteira || 0) / maxV) * 100}%"></u></i><span class="num">${fmtBRL(d.valor_final_carteira)}</span><em>${fmtNum(Number(raw.retorno_carteira_anual_pct), 1)}%</em></div>
      <div class="mt-barra cinza"><b>${esc(d.nome_benchmark || "Índice")}</b><i><u style="width:${((d.valor_final_benchmark || 0) / maxV) * 100}%"></u></i><span class="num">${fmtBRL(d.valor_final_benchmark)}</span><em>${fmtNum(Number(raw.retorno_benchmark_anual_pct), 1)}%</em></div>
    </div>
    <p class="bn-nota">${f.dataset.ajustado ? "Com os números que você informou" : "Exemplo, ainda sem os seus números"}: ${fmtNum(Number(raw.horas_por_semana), 1)} horas por semana durante ${esc(String(raw.meses_periodo))} meses, ${fmtBRL(Number(raw.capital_inicial))} de início e ${fmtBRL(Number(raw.aporte_mensal))} por mês.${f.dataset.ajustado ? "" : " Troque pelos seus em Ajustar a comparação."}</p>`;
}

document.getElementById("form-metas-sim")?.addEventListener("submit", (e) => { e.preventDefault(); executarSimulacaoMetas(true); });
document.getElementById("form-metas-horas")?.addEventListener("submit", (e) => { e.preventDefault(); e.target.dataset.ajustado = "1"; executarSimulacaoHoras(); });
ganchoAba("metas", () => {
  executarSimulacaoMetas();
  executarSimulacaoHoras();
});
ganchoAba("regra", () => {
  renderEvCondicoes();
  carregarEstrategiasVisuaisUI();
});

renderEvCondicoes();
carregarEstado();
conectarAutocompleteGlobalB3();

setInterval(()=>{
  if(!document.hidden && document.getElementById("tab-alertas")?.classList.contains("active") && !document.querySelector("#tab-alertas form:focus-within")) carregarAlertas().catch(()=>{});
},12000);

/* ---------------------------------------------------------------------
   Polish de formulários: todo campo ganha rótulo visível (o placeholder
   some quando há valor), botões vão para uma linha de ações no fim e
   cada painel fica com um único botão principal.
   --------------------------------------------------------------------- */
(function polirFormularios() {
  const ROTULOS = {
    classe: "Classe", indexador: "Indexador", tipo: "Tipo", estrategia_id: "Estratégia", formato: "Formato",
    modo: "Modo", visao: "Visão", escopo: "Escopo", janela: "Período", tipo_evento: "Tipo de provento",
    status: "Status", ranking: "Ordenar por", timeframe: "Tempo gráfico", regra: "Estratégia", lado: "Lado",
    horizonte: "Horizonte", canal: "Avisar por", seguranca: "Segurança", modo_retorno: "Retorno",
    ai_provider: "IA",
  };
  const pularForm = (f) => f.closest(".config-form, .ia-row, .search-box, #pg-add, .modal, .sem-polir") || f.id === "pg-add";

  function rotuloDe(el) {
    if (el.dataset.label) return [el.dataset.label, el.placeholder];
    let ph = (el.getAttribute("placeholder") || "").trim();
    if (ph) {
      let m = ph.match(/^(.*?)\s*\((.*)\)\s*$/);        // "Ticker (ex: PETR4)"
      if (m && m[1]) return [m[1], m[2]];
      m = ph.match(/^([^:]{2,40}):\s*(.+)$/);           // "Importar CSV: ticker,data,..."
      if (m) return [m[1], m[2]];
      return [ph, el.tagName === "TEXTAREA" ? ph : ""];
    }
    if (el.title) return [el.title, ""];
    if (el.getAttribute("aria-label")) return [el.getAttribute("aria-label"), ""];
    if (el.name && ROTULOS[el.name]) return [ROTULOS[el.name], ""];
    return ["", ""];
  }

  document.querySelectorAll(".main-wrap form, .main-wrap div.add-form").forEach((form) => {
    if (pularForm(form)) return;
    form.classList.add("form-polido");
    // desembrulha <div> de layout que só agrupa campos/botões
    [...form.children].forEach((d) => {
      if (d.tagName !== "DIV" || d.id || d.className) return;
      const kids = [...d.children];
      if (kids.length && kids.every((k) => /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(k.tagName))) {
        kids.forEach((k) => form.insertBefore(k, d));
        d.remove();
      }
    });
    [...form.querySelectorAll("input, select, textarea")].forEach((el) => {
      if (el.type === "hidden" || el.type === "checkbox" || el.type === "radio" || el.closest("label")) return;
      if (el.parentElement !== form) return; // só campos soltos no grid
      const [rot, ph] = rotuloDe(el);
      const lab = document.createElement("label");
      lab.className = "fld" + (el.tagName === "TEXTAREA" ? " fld-wide" : "") + (el.classList.contains("hidden") || el.hidden ? " hidden" : "");
      const sp = document.createElement("span");
      sp.textContent = rot || "\u00a0";
      // estilos de posicionamento do campo passam para o rótulo
      ["gridColumn", "gridRow"].forEach((k) => { if (el.style[k]) { lab.style[k] = el.style[k]; el.style[k] = ""; } });
      el.style.width = ""; el.style.minWidth = ""; el.style.maxWidth = ""; el.style.margin = "";
      form.insertBefore(lab, el);
      lab.appendChild(sp); lab.appendChild(el);
      if (ph !== undefined && el.getAttribute("placeholder")) el.setAttribute("placeholder", ph);
      // se o JS esconder/mostrar o campo, o rótulo acompanha
      new MutationObserver(() => lab.classList.toggle("hidden", el.classList.contains("hidden") || el.hidden)).observe(el, { attributes: true, attributeFilter: ["class", "hidden"] });
    });
    // <label>Texto <input></label> já existentes: texto em cima, campo embaixo
    [...form.querySelectorAll(":scope > label")].forEach((lab) => {
      const campo = lab.querySelector("input:not([type=checkbox]):not([type=radio]), select, textarea");
      if (!campo || lab.classList.contains("fld")) return;
      const texto = [...lab.childNodes].filter((n) => n.nodeType === 3 || (n.nodeType === 1 && !n.matches("input, select, textarea")))
        .map((n) => n.textContent).join(" ").replace(/\s+/g, " ").trim();
      [...lab.childNodes].forEach((n) => { if (n !== campo) n.remove(); });
      const sp = document.createElement("span"); sp.textContent = texto || "\u00a0";
      lab.insertBefore(sp, campo);
      lab.className = (lab.className + " fld").trim();
      lab.removeAttribute("style");
      campo.style.width = ""; campo.style.minWidth = ""; campo.style.display = "";
    });
    // checkboxes soltos viram linha com texto
    const botoes = [...form.children].filter((c) => c.tagName === "BUTTON");
    if (botoes.length) {
      const acoes = document.createElement("div");
      acoes.className = "form-actions";
      botoes.forEach((b) => acoes.appendChild(b));
      form.appendChild(acoes);
    }
  });

  // um botão principal por painel
  document.querySelectorAll(".main-wrap .card").forEach((card) => {
    const prim = [...card.querySelectorAll(".pill-orange, .pill-orange-lg")].filter((b) => !b.closest(".card .card") || b.closest(".card") === card);
    prim.slice(1).forEach((b) => { b.classList.remove("pill-orange", "pill-orange-lg"); b.classList.add("pill-dark"); });
  });
})();


// ---------------------------------------------------------------- atualização sem F5
// 1) App atualizado (arquivos da tela mudaram): a página recarrega sozinha e volta para onde você estava.
// 2) Dado novo no servidor (cotação, notícia, provento, alerta, memória da bolsa): só a tela que mostra aquilo
//    é recarregada, sem piscar o resto. Se você estiver digitando, espera você sair do campo.
(function () {
  const CHAVE = "carteirada_voltar_para";
  let versao = null, avisado = false;
  const dados = {};
  const pendentes = new Set();
  const ATUALIZAR = {
    estado: async () => { await carregarEstado(); window.CarteiraAvancada?.recarregar(); },
    alertas: () => { if (ABA_ATUAL === "alertas") return carregarAlertas(); },
    mercado: () => {
      if (ABA_ATUAL === "mercado") return renderMercado();
      if (ABA_ATUAL === "dividendos") return carregarDividendos();
    },
    bolsa: () => { window.ModoRenda?.recarregar(); window.Pagadoras?.recarregar(); },
  };
  function lugarAtual() {
    return { aba: typeof ABA_ATUAL !== "undefined" ? ABA_ATUAL : null, ativo: window.AtivoPagina && window.AtivoPagina.atual ? window.AtivoPagina.atual() : null, y: window.scrollY };
  }
  function recarregar() { sessionStorage.setItem(CHAVE, JSON.stringify(lugarAtual())); location.reload(); }
  function digitando() {
    const a = document.activeElement;
    return !!(a && (a.tagName === "INPUT" || a.tagName === "TEXTAREA" || a.tagName === "SELECT" || a.isContentEditable) && (a.value || a.tagName === "SELECT"));
  }
  function avisar() {
    if (avisado) return;
    avisado = true;
    const b = document.createElement("div");
    b.className = "aviso-atualizacao";
    b.innerHTML = '<span>O Carteirada foi atualizado.</span><button type="button">Recarregar agora</button>';
    b.querySelector("button").onclick = recarregar;
    document.body.appendChild(b);
  }
  function conferir(nova) {
    if (!nova) return;
    if (versao === null) { versao = nova; return; }
    if (nova === versao) return;
    if (digitando()) avisar(); else recarregar();
  }
  async function aplicarPendentes() {
    if (digitando() || document.hidden) return;
    for (const k of [...pendentes]) {
      pendentes.delete(k);
      try { await ATUALIZAR[k]?.(); } catch (e) { console.warn("atualização ao vivo:", k, e); }
    }
  }
  function conferirDados(novos) {
    for (const [k, v] of Object.entries(novos || {})) {
      if (dados[k] !== undefined && dados[k] !== v) pendentes.add(k);
      dados[k] = v;
    }
    if (pendentes.size) aplicarPendentes();
  }
  async function perguntar() {
    try {
      const d = await (await fetch("/api/versao", { cache: "no-store" })).json();
      conferir(d.versao);
      conferirDados(d.dados);
    } catch (_) {}
  }
  window.CarteiradaVersao = { conferir, conferirDados, pendentes: () => [...pendentes], pedir: (k) => { pendentes.add(k); aplicarPendentes(); } };
  perguntar();
  setInterval(() => { if (!document.hidden) perguntar(); }, 15000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) perguntar(); });
  document.addEventListener("focusout", () => setTimeout(aplicarPendentes, 300));
  // F5 ou reabrir o navegador: volta para a tela em que estava. O endereço guarda a tela (#/alertas, #/ativo/PETR4).
  const ROLAGEM = "carteirada_rolagem";
  window.addEventListener("carteirada:aba", (ev) => setTimeout(() => {
    const tk = ev.detail === "ativo" && window.AtivoPagina?.atual ? window.AtivoPagina.atual() : "";
    const h = "#/" + ev.detail + (tk ? "/" + encodeURIComponent(tk) : "");
    if (location.hash !== h) history.replaceState(null, "", h);
  }, 0));
  window.addEventListener("pagehide", () => sessionStorage.setItem(ROLAGEM, JSON.stringify({ h: location.hash, y: window.scrollY })));
  function voltarAoLugar() {
    const m = /^#\/([a-z0-9-]+)(?:\/(.+))?$/i.exec(location.hash);
    if (!m || !document.getElementById("tab-" + m[1])) return;
    if (m[1] === "ativo") { if (m[2] && window.AtivoPagina) window.AtivoPagina.abrir(decodeURIComponent(m[2])); }
    else if (m[1] !== "overview") irParaAba(m[1]);
    let r = null;
    try { r = JSON.parse(sessionStorage.getItem(ROLAGEM) || "null"); } catch (_) {}
    if (r && r.h === location.hash && r.y) setTimeout(() => window.scrollTo(0, r.y), 600);
  }
  // endereço trocado com a página já aberta (link #/config colado, favorito): vai para a tela, sem precisar recarregar
  window.addEventListener("hashchange", () => {
    const m = /^#\/([a-z0-9-]+)(?:\/(.+))?$/i.exec(location.hash);
    if (!m || !document.getElementById("tab-" + m[1])) return;
    if (m[1] === "ativo") { if (m[2] && window.AtivoPagina) window.AtivoPagina.abrir(decodeURIComponent(m[2])); }
    else if (!document.getElementById("tab-" + m[1]).classList.contains("active")) irParaAba(m[1]);
  });
  // depois de recarregar por atualização: volta para onde estava
  const voltar = sessionStorage.getItem(CHAVE);
  if (!voltar) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", voltarAoLugar); else voltarAoLugar();
  }
  if (voltar) {
    sessionStorage.removeItem(CHAVE);
    try {
      const v = JSON.parse(voltar);
      setTimeout(() => {
        if (v.aba === "ativo" && v.ativo && window.AtivoPagina) window.AtivoPagina.abrir(v.ativo);
        else if (v.aba && typeof irParaAba === "function") irParaAba(v.aba);
        setTimeout(() => window.scrollTo(0, v.y || 0), 600);
      }, 400);
    } catch (_) {}
  }
})();


async function montarCarteiraDoExtrato(btn) {
  if (btn) { btn.disabled = true; btn.textContent = "Montando…"; }
  try {
    const r = await fetch("/api/carteira/montar-do-extrato", { method: "POST" }).then((x) => x.json());
    if (!r.ok) throw new Error(r.erro || "falhou");
    if (btn) btn.textContent = `Carteira montada: ${r.posicoes.length} posição(ões) do extrato · ${r.exemplos_removidos} exemplo(s) removido(s)`;
    if (typeof carregarEstado === "function") carregarEstado();
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = "Não deu: " + e.message; }
  }
}

document.getElementById("div-dashboard-box")?.addEventListener("click", (e) => {
  const f = e.target.closest("[data-regua]");
  if (f) abrirRaioX(f.dataset.regua);
});

// Radar de dividendos: escolher classe ou ordem já aplica, sem botão
document.getElementById("form-radar-filtros")?.addEventListener("change", (e) => {
  if (e.target.matches('select[name="classe"], select[name="ranking"]')) e.currentTarget.requestSubmit();
});

// Estratégias: fechar resultado do método; abrir e fechar o construtor de regra
document.getElementById("est-resultado")?.addEventListener("click", (e) => {
  if (e.target.closest("#btn-mr-fechar")) document.getElementById("est-resultado").classList.add("hidden");
});
function abrirConstrutorRegra() {
  const c = document.getElementById("card-editor-visual-v33");
  if (!c) return;
  c.classList.remove("hidden");
  renderEvCondicoes();
  c.scrollIntoView({ behavior: "smooth", block: "start" });
}
document.getElementById("btn-ev-nova")?.addEventListener("click", () => {
  document.getElementById("ev-nome").value = "Minha regra";
  _evCondicoes = [];
  abrirConstrutorRegra();
});
document.getElementById("btn-ev-fechar")?.addEventListener("click", () => document.getElementById("card-editor-visual-v33").classList.add("hidden"));
["btn-ev-preset-romp", "btn-ev-preset-renda"].forEach((id) => document.getElementById(id)?.addEventListener("click", abrirConstrutorRegra));

// Carteiras de teste: os ativos entram linha a linha (nada de digitar "PETR4:100:35:50")
(function () {
  const caixa = document.getElementById("ct-itens");
  if (!caixa) return;
  const form = caixa.closest("form"), linhas = caixa.querySelector(".ct-itens-linhas"), oculto = form.querySelector('[name="itens_texto"]');
  const campo = (rot, extra) => `<input ${extra} aria-label="${rot}" autocomplete="off">`;
  function novaLinha() {
    const d = document.createElement("div");
    d.className = "ct-item";
    d.innerHTML = campo("Ativo", 'data-k="tk" placeholder="PETR4" list="b3-ativos-datalist"') + campo("Quantidade", 'data-k="qtd" type="number" min="0" step="any" placeholder="100"')
      + campo("Preço médio", 'data-k="pm" type="number" min="0" step="any" placeholder="35,00"') + campo("Peso desejado", 'data-k="peso" type="number" min="0" max="100" step="any" placeholder="50"')
      + '<button type="button" class="btn-del" aria-label="Remover ativo">✕</button>';
    linhas.appendChild(d);
    return d;
  }
  function gravar() {
    oculto.value = [...linhas.querySelectorAll(".ct-item")].map((l) => {
      const v = (k) => l.querySelector(`[data-k="${k}"]`).value.trim();
      return v("tk") ? [v("tk").toUpperCase(), v("qtd") || 0, v("pm") || 0, v("peso") || 0].join(":") : "";
    }).filter(Boolean).join(", ");
  }
  caixa.addEventListener("input", gravar);
  caixa.addEventListener("click", (e) => {
    if (e.target.closest("#btn-ct-mais")) { novaLinha().querySelector("input").focus(); return; }
    const del = e.target.closest(".btn-del");
    if (del) { del.closest(".ct-item").remove(); if (!linhas.children.length) novaLinha(); gravar(); }
  });
  form.addEventListener("reset", () => setTimeout(() => { linhas.innerHTML = ""; novaLinha(); gravar(); }));
  novaLinha();
})();
