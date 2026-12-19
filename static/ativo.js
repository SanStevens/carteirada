/* Página do ativo: tudo sobre uma empresa num lugar só.
   Resumo · Indicadores · Resultados · Dividendos · Estratégias · Lobos · Crises · Concorrentes */
(function () {
  const $ = (id) => document.getElementById(id);
  const e = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const n = (v, d = 2) => (v == null || isNaN(v) ? "—" : Number(v).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const brl = (v) => (v == null ? "—" : "R$ " + n(v));
  const pct = (v, d = 1) => (v == null ? "—" : (v > 0 ? "+" : "") + n(v, d) + "%");
  const cls = (v) => (v == null ? "" : v > 0 ? "pos" : v < 0 ? "neg" : "");
  const meses = (m) => { const v = Math.max(1, Math.round(m || 0)); return v === 1 ? "1 mês" : v + " meses"; };
  const ROTULO_CLASSE = { acao_br: "Ação", fii: "FII", fiagro: "Fiagro", fi_infra: "FI-Infra", etf: "ETF", bdr: "BDR", cripto: "Cripto",
    exterior: "Exterior", renda_fixa: "Renda fixa", outros: "Outro" };
  const RISCO = { BAIXO: "Baixo", ATENCAO: "Atenção", MODERADO: "Moderado", ALTO: "Alto", CRITICO: "Crítico" };
  const risco = (v) => RISCO[v] || v || "—";
  const dataBR = (s) => (s ? s.slice(0, 10).split("-").reverse().join("/") : "—");
  const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const compacto = (v) => {
    if (v == null || isNaN(v)) return "—";
    const a = Math.abs(v), s = v < 0 ? "−" : "";
    if (a >= 1e12) return s + n(a / 1e12, 2) + " tri";
    if (a >= 1e9) return s + n(a / 1e9, a >= 1e11 ? 0 : 1) + " bi";
    if (a >= 1e6) return s + n(a / 1e6, a >= 1e8 ? 0 : 1) + " mi";
    if (a >= 1e3) return s + n(a / 1e3, 0) + " mil";
    return s + n(a, 0);
  };

  const S = {
    tk: null, aba: "resumo", raiox: null, crises: null, lentes: null, trap: null, hist: null, estr: null,
    periodo: "1A", resModo: "anual", resMet: "rl", indSel: "pl", provTodos: false, carregando: {},
  };
  let IBOV = null; // preços do Ibovespa, compartilhado entre empresas

  async function json(url) {
    const r = await fetch(url);
    return r.json();
  }

  function abrir(ticker, aba) {
    const tk = (ticker || "").trim().toUpperCase();
    if (!tk) return;
    if (tk !== S.tk) Object.assign(S, { tk, raiox: null, crises: null, lentes: null, trap: null, hist: null, estr: null, provTodos: false, carregando: {} });
    S.aba = aba || "resumo";
    irParaAba("ativo");
    renderCasca();
    renderAba(); // mostra o esqueleto na hora
    carregarRaioX();
    carregarHist();
    // pré-carrega o resto em segundo plano
    carregarEstr(); carregarCrises(); carregarLentes(); carregarTrap(); carregarIbov();
  }

  // ------------------------------------------------------------ carga
  async function carregar(chave, url, abas) {
    if (S[chave] || S.carregando[chave]) return;
    const tk = S.tk;
    S.carregando[chave] = true;
    let d;
    try { d = await json(url); } catch (_) { d = { ok: false, erro: "Servidor local não respondeu." }; }
    if (tk !== S.tk) return; // usuário já abriu outra empresa
    S[chave] = d;
    S.carregando[chave] = false;
    if (chave === "raiox") { renderCabecalho(); vigiarPreco(); }
    if (!abas || abas.includes(S.aba)) renderAba();
  }
  const q = () => encodeURIComponent(S.tk);
  const carregarRaioX = () => carregar("raiox", `/api/ativo/raio-x?ticker=${q()}`);
  const carregarHist = () => carregar("hist", `/api/ativo/historico?ticker=${q()}`);
  const carregarEstr = () => carregar("estr", `/api/ativo/estrategias?ticker=${q()}`, ["resumo", "estrategias"]);
  const carregarCrises = () => carregar("crises", `/api/ativo/crises?ticker=${q()}`, ["resumo", "crises"]);
  const carregarLentes = () => carregar("lentes", `/api/lentes?ticker=${q()}`, ["lobos"]);
  const carregarTrap = () => carregar("trap", `/api/dividendos/trap?ticker=${q()}`, ["dividendos"]);
  async function carregarIbov() {
    if (IBOV) return;
    IBOV = { carregando: true };
    try { IBOV = await json("/api/ativo/precos?ticker=IBOV"); } catch (_) { IBOV = { ok: false }; }
    if (S.aba === "resumo") renderAba();
  }

  // ------------------------------------------------------------ casca
  const ABAS = [
    ["resumo", "Resumo"], ["indicadores", "Indicadores"], ["resultados", "Resultados"], ["dividendos", "Dividendos"],
    ["bola", "Bola de neve"], ["estrategias", "Estratégias"], ["lobos", "Lobos"], ["crises", "Crises"], ["concorrentes", "Concorrentes"],
  ];

  const SEM_BALANCO = ["etf", "indice", "cripto", "moeda"];
  const semBalanco = () => SEM_BALANCO.includes((((S.raiox || {}).visao_geral || {}).classe || "").toLowerCase());
  const abasDoAtivo = () => (semBalanco() ? ABAS.filter(([k]) => ["resumo", "dividendos", "bola", "crises"].includes(k)) : ABAS);
  function pintarAbas() {
    const box = document.querySelector("#subnav .at-abas");
    if (!box) return;
    if (!abasDoAtivo().some(([k]) => k === S.aba)) { S.aba = "resumo"; renderAba(); }
    box.innerHTML = abasDoAtivo().map(([k, t]) => `<button class="subnav-aba ${k === S.aba ? "active" : ""}" data-at-aba="${k}">${t}</button>`).join("");
    box.querySelectorAll("[data-at-aba]").forEach((b) => (b.onclick = () => irAba(b.dataset.atAba)));
  }

  function irAba(aba) { S.aba = aba; renderCasca(); renderAba(); window.scrollTo({ top: 0 }); }

  function renderCasca() {
    $("subnav").innerHTML = `
      <div class="at-voltar"><button class="link-btn" id="at-voltar">← Voltar</button></div>
      <div class="at-head" id="at-head"></div>
      <div class="subnav-abas at-abas">${abasDoAtivo().map(([k, t]) => `<button class="subnav-aba ${k === S.aba ? "active" : ""}" data-at-aba="${k}">${t}</button>`).join("")}</div>`;
    $("at-voltar").onclick = () => history.length > 1 && window._abaAnterior ? irParaAba(window._abaAnterior) : irParaArea("mercado");
    $("subnav").querySelectorAll("[data-at-aba]").forEach((b) => (b.onclick = () => irAba(b.dataset.atAba)));
    renderCabecalho();
    $("tab-ativo").innerHTML = '<div id="at-corpo"></div>';
  }

  function renderCabecalho() {
    const el = $("at-head");
    if (!el) return;
    const d = S.raiox || {};
    const vg = d.visao_geral || {}, cot = d.cotacao_atual || {};
    const rotClasse = vg.classe ? (ROTULO_CLASSE[vg.classe] || vg.classe) : "";
    const setor = vg.setor && String(vg.setor).toLowerCase() !== String(rotClasse).toLowerCase() && String(vg.setor).toLowerCase() !== "geral" ? vg.setor : "";
    el.innerHTML = `
      <div class="at-id">
        <div class="at-ticker">${e(S.tk)}</div>
        <div class="at-nome">${e(vg.nome_comercial || (d.ok === false ? d.erro : "Carregando…"))}</div>
        <div class="at-tags">${rotClasse ? `<span class="tag">${e(rotClasse)}</span>` : ""}${setor ? `<span class="tag">${e(setor)}</span>` : ""}${d.na_carteira ? '<span class="tag tag-ok">Na sua carteira</span>' : ""}</div>
      </div>
      <div class="at-preco" id="at-preco">${precoHtml(cot)}</div>
      <div class="at-acoes">
        <button class="pill-btn pill-orange" onclick="acaoRapidaAtivo('carteira','${e(S.tk)}')">Adicionar à carteira</button>
        <button class="pill-btn" onclick="acaoRapidaAtivo('alerta','${e(S.tk)}')">Criar alerta</button>
        <button class="pill-btn" onclick="acaoRapidaAtivo('favorito','${e(S.tk)}')" aria-pressed="${!!d.favorito}">${d.favorito ? "★ Favorito" : "☆ Favoritar"}</button>
        <span class="at-acoes-sep" aria-hidden="true"></span>
        <button class="pill-btn" onclick="acaoRapidaAtivo('grafico','${e(S.tk)}')">Gráfico técnico</button>
        <button class="pill-btn" id="at-pregao">Pregão ao vivo</button>
      </div>`;
    pintarAbas();
    $("at-pregao").onclick = () => {
      localStorage.setItem("pg_ticker", S.tk);
      window._pregaoPedido = S.tk;
      irParaAba("pregao");
    };
  }

  // Preço do cabeçalho: valor, moeda, fonte, horário EFETIVO do dado, atraso da fonte e estado do mercado.
  // A situação vem do servidor pela idade real do dado: cache velho aparece como "desatualizado", nunca como ao vivo.
  const SIT_CLASSE = { "ao vivo": "pos", "fechamento do último pregão": "", "fechamento oficial": "", desatualizado: "neg" };
  function precoHtml(cot) {
    if (cot.preco == null) return `<div class="at-px num">—</div><div class="at-px-fonte muted">Sem cotação em nenhuma fonte agora.</div>`;
    const moeda = cot.moeda && cot.moeda !== "BRL" ? cot.moeda + " " : "";
    const q = cot.preco_quando ? cot.preco_quando.slice(8, 10) + "/" + cot.preco_quando.slice(5, 7) + " " + cot.preco_quando.slice(11, 16) : "";
    const sit = cot.status_preco || "";
    const sitCls = sit.startsWith("atrasado") ? "" : (SIT_CLASSE[sit] ?? "");
    return `
      <div class="at-px num">${moeda}${n(cot.preco, cot.preco >= 1000 ? 0 : 2)}</div>
      <div class="at-perf num ${cls(cot.variacao_pct)}">${cot.variacao_pct != null ? pct(cot.variacao_pct, 2) + " no dia" : ""}</div>
      <div class="at-px-fonte muted" title="Horário do dado, não da consulta">
        ${sit ? `<b class="${sitCls}">${e(sit)}</b> · ` : ""}${cot.estado_mercado ? "mercado " + e(cot.estado_mercado) + " · " : ""}${q ? "dado de " + q + " · " : ""}${e(cot.preco_fonte || "")}
      </div>`;
  }

  // Atualiza só o preço do ativo aberto, só com a aba visível; para ao sair da tela ou esconder a janela.
  let relogioPreco = null;
  function vigiarPreco() {
    clearTimeout(relogioPreco);
    const tela = $("tab-ativo");
    if (!S.tk || !tela || !tela.classList.contains("active") || document.hidden) { relogioPreco = null; return; }
    const cot = (S.raiox && S.raiox.cotacao_atual) || {};
    const passo = cot.tipo === "cripto" ? 10000 : /^(aberto|leilão|after|pós)/.test(cot.estado_mercado || "") ? 30000 : 300000;
    relogioPreco = setTimeout(async () => {
      const tk = S.tk;
      if (!$("tab-ativo").classList.contains("active") || document.hidden) { relogioPreco = null; return; }
      try {
        const d = await json(`/api/precos?t=${encodeURIComponent(tk)}`);
        const p = d[tk];
        if (p && tk === S.tk && S.raiox) {
          Object.assign(S.raiox.cotacao_atual = S.raiox.cotacao_atual || {}, {
            preco: p.preco, variacao_pct: p.variacao_pct, preco_quando: p.quando, preco_fonte: p.fonte, moeda: p.moeda,
            atraso_min: p.atraso_min, estado_mercado: p.estado_mercado, status_preco: p.status_preco, ao_vivo: p.ao_vivo, tipo: p.tipo });
          const el = $("at-preco");
          if (el) el.innerHTML = precoHtml(S.raiox.cotacao_atual);
        }
      } catch (_) { /* servidor fora: tenta de novo no próximo passo */ }
      vigiarPreco();
    }, passo);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) vigiarPreco(); });
  window.addEventListener("carteirada:aba", vigiarPreco);

  function renderAba() {
    const c = $("at-corpo");
    if (!c) return;
    const f = {
      resumo: abaResumo, indicadores: abaIndicadores, resultados: abaResultados, dividendos: abaDividendos,
      estrategias: abaEstrategias, lobos: abaLobos, crises: abaCrises, concorrentes: abaConcorrentes,
      bola: () => '<div id="bn-root"></div>',
    }[S.aba];
    c.innerHTML = f ? f() : "";
    if (S.aba === "bola" && window.BolaDeNeve) window.BolaDeNeve.montar($("bn-root"), S.tk);
  }

  // esqueleto no formato da tela final, em vez de "Carregando…"
  const carregandoHtml = (o) => `
    <div class="esq-wrap" aria-busy="true" aria-label="Carregando ${o}">
      <div class="at-kpis">${'<div class="at-kpi"><i class="esq esq-s"></i><i class="esq esq-l"></i></div>'.repeat(5)}</div>
      <div class="card"><i class="esq esq-t"></i>${'<i class="esq esq-linha"></i>'.repeat(5)}<p class="muted esq-legenda">Carregando ${o}…</p></div>
    </div>`;
  const erroHtml = (d) => `<div class="card"><p class="neg">${e(d.erro || "Não encontrado.")}</p></div>`;
  const kpi = (rot, v, sub, c = "") => `<div class="at-kpi"><span>${rot}</span><strong class="num ${c}">${v}</strong>${sub ? `<small>${sub}</small>` : ""}</div>`;

  // ------------------------------------------------------------ gráficos (SVG + HTML, sem biblioteca)
  const CH = {}; // id -> dados para o hover

  function reduzir(xs, ys, max = 700) {
    if (xs.length <= max) return [xs, ys];
    const passo = Math.ceil(xs.length / max), ox = [], oy = [];
    for (let i = 0; i < xs.length; i += passo) { ox.push(xs[i]); oy.push(ys[i]); }
    if (ox[ox.length - 1] !== xs[xs.length - 1]) { ox.push(xs[xs.length - 1]); oy.push(ys[ys.length - 1]); }
    return [ox, oy];
  }

  function grafLinha(id, datas, vals, { altura = 260, fmt = (v) => n(v), comparar = null } = {}) {
    if (!datas.length) return '<p class="muted">Sem preços para este período.</p>';
    const [xs, ys] = reduzir(datas, vals);
    let ys2 = null;
    if (comparar) ys2 = reduzir(datas, comparar)[1];
    const todos = ys2 ? ys.concat(ys2.filter((v) => v != null)) : ys;
    let lo = Math.min(...todos), hi = Math.max(...todos);
    const pad = (hi - lo) * 0.06 || hi * 0.02 || 1;
    lo -= pad; hi += pad;
    const W = 1000, H = 100;
    const X = (i) => (i / Math.max(1, xs.length - 1)) * W;
    const Y = (v) => H - ((v - lo) / (hi - lo)) * H;
    const path = (arr) => arr.map((v, i) => (v == null ? "" : `${i === 0 || arr[i - 1] == null ? "M" : "L"}${X(i).toFixed(1)},${Y(v).toFixed(2)}`)).join("");
    const sobe = ys[ys.length - 1] >= ys[0];
    const cor = sobe ? "var(--up)" : "var(--down)";
    const linhas = [0.25, 0.5, 0.75].map((f) => `<line x1="0" x2="${W}" y1="${f * H}" y2="${f * H}" class="ch-grid"/>`).join("");
    const rotY = [0, 0.25, 0.5, 0.75, 1].map((f) => `<span class="ch-y" style="top:${f * 100}%">${fmt(hi - f * (hi - lo))}</span>`).join("");
    const longo = (new Date(xs[xs.length - 1]) - new Date(xs[0])) / 864e5 > 400;
    const fx = (s) => (longo ? s.slice(5, 7) + "/" + s.slice(0, 4) : s.slice(8, 10) + "/" + s.slice(5, 7));
    const rotX = [0, 0.25, 0.5, 0.75, 1].map((f) => { const i = Math.round(f * (xs.length - 1)); return `<span class="ch-x ${f === 0 ? "ini" : f === 1 ? "fim" : ""}" style="left:${f * 100}%">${fx(xs[i])}</span>`; }).join("");
    CH[id] = { xs, ys, ys2, lo, hi, fmt };
    return `
      <div class="ch-linha" data-ch="${id}" style="height:${altura}px">
        <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" class="ch-svg">
          ${linhas}
          <path d="${path(ys)}L${W},${H}L0,${H}Z" class="ch-area" style="fill:${cor}"/>
          ${ys2 ? `<path d="${path(ys2)}" class="ch-comp" vector-effect="non-scaling-stroke"/>` : ""}
          <path d="${path(ys)}" class="ch-path" style="stroke:${cor}" vector-effect="non-scaling-stroke"/>
        </svg>
        ${rotY}${rotX}
        <i class="ch-cruz"></i><i class="ch-ponto" style="background:${cor}"></i>
        <div class="ch-tip"></div>
      </div>`;
  }

  // barras: rotulos[], series [{nome, vals[], cor}]
  function grafBarras(id, rotulos, series, { altura = 220, fmt = compacto, destaque = null, sub = null, subNome = "" } = {}) {
    if (!rotulos.length) return '<p class="muted">Sem dados.</p>';
    const vals = series.flatMap((s) => s.vals.filter((v) => v != null));
    const hi = Math.max(0, ...vals), lo = Math.min(0, ...vals);
    const amp = hi - lo || 1;
    const zero = (hi / amp) * 100; // % do topo até o zero
    CH[id] = { rotulos, series, fmt, sub, subNome };
    const leg = series.length > 1 ? `<div class="ch-leg">${series.map((s) => `<span><i style="background:${typeof s.cor === "function" ? "var(--up)" : s.cor}"></i>${e(s.nome)}</span>`).join("")}</div>` : "";
    return `${leg}
      <div class="ch-barras ${sub ? "com-sub" : ""}" data-chb="${id}" style="height:${altura}px">
        <div class="chb-zero" style="top:${zero}%"></div>
        ${rotulos.map((r, i) => `
          <div class="chb-col ${destaque === i ? "on" : ""}" data-i="${i}">
            <div class="chb-area">${series.map((s) => {
              const v = s.vals[i];
              if (v == null) return `<div class="chb-bar vazio"></div>`;
              const h = (Math.abs(v) / amp) * 100;
              const top = v >= 0 ? zero - h : zero;
              const cor = typeof s.cor === "function" ? s.cor(v) : s.cor;
              return `<div class="chb-bar"><i style="top:${top}%;height:${Math.max(h, 0.6)}%;background:${cor}"></i></div>`;
            }).join("")}</div>
            <span class="chb-rot">${e(r)}</span>${sub ? `<span class="chb-sub num">${e(sub[i] ?? "")}</span>` : ""}
          </div>`).join("")}
      </div>
      <div class="chb-leitura" id="chbl-${id}">${leituraBarra(id, rotulos.length - 1)}</div>`;
  }
  function leituraBarra(id, i) {
    const c = CH[id];
    if (!c) return "";
    return `<strong>${e(c.rotulos[i])}</strong>${c.series.map((s) => ` · ${e(s.nome)} <span class="num ${s.vals[i] < 0 ? "neg" : ""}">${s.vals[i] == null ? "—" : c.fmt(s.vals[i])}</span>`).join("")}${c.sub && c.sub[i] ? ` · ${e(c.subNome)} <span class="num">${e(c.sub[i])}</span>` : ""}`;
  }

  function sparkline(vals) {
    const v = vals.filter((x) => x != null);
    if (v.length < 2) return '<svg class="spark"></svg>';
    const lo = Math.min(...v), hi = Math.max(...v), amp = hi - lo || 1;
    const pts = vals.map((x, i) => (x == null ? null : `${((i / (vals.length - 1)) * 76 + 2).toFixed(1)},${(20 - ((x - lo) / amp) * 16).toFixed(1)}`)).filter(Boolean).join(" ");
    const cor = v[v.length - 1] >= v[0] ? "var(--up)" : "var(--down)";
    return `<svg class="spark" viewBox="0 0 80 22"><polyline points="${pts}" style="stroke:${cor}"/></svg>`;
  }

  document.addEventListener("mousemove", (ev) => {
    const el = ev.target.closest(".ch-linha");
    if (el) {
      const c = CH[el.dataset.ch];
      if (!c) return;
      const r = el.getBoundingClientRect();
      const f = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
      const i = Math.round(f * (c.xs.length - 1));
      const x = (i / Math.max(1, c.xs.length - 1)) * 100;
      const y = (1 - (c.ys[i] - c.lo) / (c.hi - c.lo)) * 100;
      el.classList.add("hover");
      el.querySelector(".ch-cruz").style.left = x + "%";
      const p = el.querySelector(".ch-ponto");
      p.style.left = x + "%"; p.style.top = y + "%";
      const var0 = (c.ys[i] / c.ys[0] - 1) * 100;
      const tip = el.querySelector(".ch-tip");
      tip.innerHTML = `<span>${dataBR(c.xs[i])}</span><strong class="num">${c.fmt(c.ys[i])}</strong><em class="num ${cls(var0)}">${pct(var0)} no período</em>`;
      tip.style.left = x + "%";
      tip.classList.toggle("esq", x > 70);
      return;
    }
    const col = ev.target.closest(".chb-col");
    if (col) {
      const box = col.closest(".ch-barras");
      const id = box.dataset.chb;
      box.querySelectorAll(".chb-col.on").forEach((x) => x.classList.remove("on"));
      col.classList.add("on");
      const l = $("chbl-" + id);
      if (l) l.innerHTML = leituraBarra(id, +col.dataset.i);
    }
  });
  document.addEventListener("mouseout", (ev) => {
    const el = ev.target.closest && ev.target.closest(".ch-linha");
    if (el && !el.contains(ev.relatedTarget)) el.classList.remove("hover");
  });

  // ------------------------------------------------------------ preço (período + simulação)
  const PERIODOS = [["1M", 1], ["6M", 6], ["1A", 12], ["5A", 60], ["10A", 120], ["MÁX", 0]];
  function inicioPeriodo(t, meses) {
    if (!meses) return 0;
    const d = new Date(t[t.length - 1]);
    d.setMonth(d.getMonth() - meses);
    const lim = d.toISOString().slice(0, 10);
    const i = t.findIndex((x) => x >= lim);
    return i < 0 ? 0 : i;
  }
  function valorEm(serieT, serieV, data) { // último valor até a data
    let lo = 0, hi = serieT.length - 1, r = -1;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (serieT[m] <= data) { r = m; lo = m + 1; } else hi = m - 1; }
    return r >= 0 ? serieV[r] : null;
  }

  function cardPreco() {
    const h = S.hist;
    if (!h) return `<div class="card at-preco-card"><i class="esq esq-t"></i><div class="esq" style="height:260px"></div></div>`;
    const p = h.precos;
    if (!p || new Set(p.t).size < 3) return `<div class="card at-preco-card"><div class="card-head-row"><h3>Cotação</h3></div><div class="vazio-bloco"><b>Ainda sem histórico de preço de ${e(S.tk)}</b><p>A memória da bolsa não tem a série deste ativo. O gráfico e a comparação com o Ibovespa aparecem quando o histórico for baixado.</p></div></div>`;
    const meses_ = (PERIODOS.find((x) => x[0] === S.periodo) || PERIODOS[2])[1];
    const i0 = inicioPeriodo(p.t, meses_);
    const t = p.t.slice(i0), c = p.c.slice(i0), a = p.a.slice(i0);
    const comProv = 1000 * (a[a.length - 1] / a[0]);
    const soPreco = 1000 * (c[c.length - 1] / c[0]);
    let ibov = null;
    if (IBOV && IBOV.ok) {
      const v0 = valorEm(IBOV.t, IBOV.c, t[0]), v1 = valorEm(IBOV.t, IBOV.c, t[t.length - 1]);
      if (v0 && v1) ibov = 1000 * (v1 / v0);
    }
    const desde = dataBR(t[0]);
    const rot = S.periodo === "MÁX" ? `desde ${desde}` : `há ${({ "1M": "1 mês", "6M": "6 meses", "1A": "1 ano", "5A": "5 anos", "10A": "10 anos" })[S.periodo]}`;
    const sim = (rotulo, v, sub, destaque) => `<div class="sim-item ${destaque ? "on" : ""}"><span>${rotulo}</span><strong class="num ${cls(v - 1000)}">${brl(v)}</strong><small class="num ${cls(v - 1000)}">${pct((v / 1000 - 1) * 100)}</small>${sub ? `<em>${sub}</em>` : ""}</div>`;
    return `
      <div class="card at-preco-card">
        <div class="card-head-row">
          <h3>Cotação</h3>
          <div class="seg">${PERIODOS.map(([k]) => `<button class="seg-btn ${k === S.periodo ? "on" : ""}" data-per="${k}">${k}</button>`).join("")}</div>
        </div>
        ${grafLinha("preco", t, c, { fmt: (v) => n(v) })}
        <div class="sim">
          <div class="sim-tit">R$ 1.000 investidos ${rot} hoje valem:</div>
          ${sim(`Em ${e(S.tk)}, com proventos reinvestidos`, comProv, "", true)}
          ${sim("Só pela cotação", soPreco, "sem contar dividendos")}
          ${ibov != null ? sim("No Ibovespa", ibov, "mesmo período") : IBOV && IBOV.carregando ? '<div class="sim-item"><span>No Ibovespa</span><strong class="muted">…</strong></div>' : ""}
        </div>
        <p class="muted at-fonte">Preço ajustado por desdobramentos. Fonte: ${e((h.fontes || {}).precos || "")}.</p>
      </div>`;
  }

  // "Atenção" sem nenhuma evidência a favor e só falta de histórico é ausência de dado, não um alerta
  const semBaseTrap = (t) => !!t && t.nivel_risco === "ATENCAO" && !(t.evidencias_favoraveis || []).length &&
    (t.evidencias_risco || []).length > 0 && (t.evidencias_risco || []).every((x) => /insuficiente/i.test(x));

  // ------------------------------------------------------------ resumo
  function abaResumo() {
    const d = S.raiox;
    if (!d) return carregandoHtml("o resumo");
    if (!d.ok) return erroHtml(d);
    const ind = d.indicadores_atuais || {}, val = d.valuation || {};
    const cs = (d.comparacao_setorial_e_concorrentes || {}).comparativo_setorial || {};
    const sl = (d.lente_dos_lobos || {}).selos_mercado || {};
    const trap = (d.dividendos || {}).dividend_trap || {};
    const med = (k, suf = "") => (cs[k] && cs[k].mediana_setor ? `setor: ${n(cs[k].mediana_setor, k === "pvp" ? 2 : 1)}${suf}` : "");
    const lobos = [["Graham", sl.graham], ["Buffett", sl.buffett], ["Greenblatt", sl.greenblatt], ["Lynch", sl.lynch], ["Bazin", sl.bazin], ["Barsi", sl.barsi]];
    const cr = S.crises && S.crises.ok ? S.crises.resumo : null;
    const m = d.manchete || {};
    const manchete = m.ok ? `
      <div class="at-manchete tom-${e(m.tom)}">
        <div class="mc-txt">
          <span class="mc-kicker">O que chama atenção em ${e(S.tk)}</span>
          <h2>${e(m.titulo)}</h2>
          <p>${e(m.texto)}</p>
          ${(m.tambem || []).length ? `<p class="mc-tambem">Também: ${m.tambem.map(e).join(" · ")}</p>` : ""}
        </div>
        <div class="mc-nums">${(m.metricas || []).map((x) => `<div><span>${e(x.rotulo)}</span><strong class="num">${e(x.valor)}</strong></div>`).join("")}</div>
        <p class="mc-aviso">${e(m.aviso)}</p>
      </div>` : "";
    const es = S.estr && S.estr.ok ? S.estr : null;
    const aprovadas = es ? es.estrategias.filter((x) => x.veredito === "aprova") : [];
    const h = S.hist && S.hist.ok ? S.hist : null;
    const dyAnos = h ? h.dy_anos.slice(-10) : [];
    const mesesPaga = h ? h.meses_pagamento.map((v, i) => (v ? MESES[i] : null)).filter(Boolean) : [];
    const kpis = [
      ind.pl != null && kpi("P/L", n(ind.pl, 1), med("pl")),
      ind.pvp != null && kpi("P/VP", n(ind.pvp, 2), med("pvp")),
      ind.dy_pct != null && kpi("Dividend yield 12m", n(ind.dy_pct, 2) + "%", med("dy_pct", "%")),
      ind.roe != null && kpi("ROE", n(ind.roe, 1) + "%"),
      ind.margem_liquida != null && kpi("Margem líquida", n(ind.margem_liquida, 1) + "%"),
      val.graham_vi != null && kpi("Preço justo Graham", brl(val.graham_vi), val.graham_margem_pct != null ? `margem ${pct(val.graham_margem_pct, 0)}` : ""),
      val.preco_teto_bazin != null && kpi("Preço-teto Bazin", brl(val.preco_teto_bazin), val.margem_bazin_pct != null ? `margem ${pct(val.margem_bazin_pct, 0)}` : ""),
      h && h.cagr.lucro_5a != null && kpi("Lucro 5 anos", pct(h.cagr.lucro_5a) + " a.a.", "crescimento médio por ano", cls(h.cagr.lucro_5a)),
    ].filter(Boolean);
    const comBalanco = !semBalanco();
    return manchete + cardPreco() + `
      ${kpis.length ? `<div class="at-kpis" style="--n:${kpis.length > 4 ? Math.ceil(kpis.length / 2) : kpis.length}">${kpis.join("")}</div>` : ""}
      ${comBalanco ? `<div class="at-grid2">
        <div class="card">
          <div class="card-head-row"><h3>Estratégias</h3><button class="link-btn" data-ir="estrategias">Ver todas →</button></div>
          ${es ? `<div class="at-placar"><strong class="num">${es.aprovam}</strong><span>de ${es.avaliaveis} ${es.avaliaveis === 1 ? "estratégia de escolher ação aprova" : "estratégias de escolher ação aprovam"} ${e(S.tk)} hoje</span></div>
            ${aprovadas.length ? `<div class="at-chips">${aprovadas.map((x) => `<span class="tag tag-ok">✓ ${e(x.nome)}</span>`).join("")}</div>` : '<p class="muted">Nenhuma aprova no preço e nos números atuais.</p>'}`
            : '<p class="muted">Rodando as 24 estratégias com esta ação…</p>'}
        </div>
        <div class="card">
          <div class="card-head-row"><h3>Lobos</h3><button class="link-btn" data-ir="lobos">Ver análise →</button></div>
          <div class="at-selos">${lobos.map(([nm, ok]) => `<div class="at-selo ${ok ? "ok" : ""}" title="${ok == null ? "Sem o dado necessário ou método que não se aplica a esta classe" : ok ? "Aprova no preço atual" : "Não aprova no preço atual"}"><span>${ok == null ? "n/d" : ok ? "✓" : "✗"}</span>${nm}</div>`).join("")}</div>
          <p class="muted">${lobos.some(([, v]) => v != null) ? `${sl.convergencias || 0} de ${lobos.filter(([, v]) => v != null).length} metodologias aprovam o preço atual.` : "Sem dados de mercado para aplicar os selos aqui (não é reprovação). A análise completa usa as demonstrações disponíveis: Ver análise →"}</p>
        </div>
      </div>` : ""}
      <div class="at-grid2">
        <div class="card">
          <div class="card-head-row"><h3>Dividendos</h3><button class="link-btn" data-ir="dividendos">Ver proventos →</button></div>
          ${dyAnos.length ? grafBarras("res-dy", dyAnos.map((x) => String(x.ano) + (x.parcial ? "*" : "")), [{ nome: "Dividend yield", vals: dyAnos.map((x) => x.dy), cor: "var(--amber)" }], { altura: 120, fmt: (v) => n(v, 1) + "%" }) : ""}
          <p>Risco de armadilha: ${semBaseTrap(trap) ? '<span class="tag">Dados insuficientes</span>' : `<span class="tag ${trap.nivel_risco === "BAIXO" ? "tag-ok" : trap.nivel_risco === "ALTO" ? "tag-crit" : "tag-hot"}">${e(risco(trap.nivel_risco))}</span>`}
          ${mesesPaga.length ? `<span class="muted"> · costuma ter data-ex em ${mesesPaga.join(", ")}</span>` : ""}</p>
        </div>
        <div class="card">
          <div class="card-head-row"><h3>Nas crises</h3><button class="link-btn" data-ir="crises">Ver todas →</button></div>
          ${cr && !cr.crises_analisadas ? `<div class="vazio-bloco"><b>${e(S.tk)} ainda não passou por nenhuma crise medida</b><p>Falta histórico longo de preço para comparar com as crises da bolsa.</p></div>` : cr ? `<div class="at-mini">
              <div><span>Crises analisadas</span><strong class="num">${cr.crises_analisadas}</strong></div>
              <div><span>Queda média</span><strong class="num neg">${pct(cr.queda_media_pct)}</strong></div>
              <div><span>Melhor que o Ibov</span><strong class="num">${cr.comparaveis_ibov ? cr.vezes_melhor_que_ibov + " de " + cr.comparaveis_ibov : "—"}</strong></div>
              <div><span>Recuperação</span><strong class="num">${cr.meses_medios_recuperacao != null ? n(cr.meses_medios_recuperacao, 0) + " meses" : "—"}</strong></div>
            </div>${cr.pior_crise ? `<p class="muted">Pior momento: ${e(cr.pior_crise)} (${pct(cr.pior_queda_pct)}).</p>` : ""}`
            : `<p class="muted">${S.crises && !S.crises.ok ? e(S.crises.erro) : "Buscando o histórico longo…"}</p>`}
        </div>
      </div>
      ${(d.descobertas_recentes || []).length ? `<div class="card"><h3>O radar notou</h3>${d.descobertas_recentes.filter((s, i, a) => a.findIndex((x) => x.titulo === s.titulo) === i).map((s) => `<div class="alert-item"><strong>${e(s.titulo)}</strong> — ${e((s.contexto || {}).o_que_aconteceu || "")}</div>`).join("")}</div>` : ""}
    `;
  }

  // ------------------------------------------------------------ indicadores
  // chave -> [rótulo, formato, explicação]
  const MET = {
    pl: ["P/L no fim do ano", "x", "Preço de fechamento do ano ÷ lucro por ação do ano"],
    dy: ["Dividend yield", "pct", "Proventos com data-ex no ano ÷ preço no fim do ano"],
    payout: ["Payout", "pct", "Quanto do lucro virou dividendo"],
    margem_liquida: ["Margem líquida", "pct", "Lucro ÷ receita"],
    margem_bruta: ["Margem bruta", "pct", "Lucro bruto ÷ receita"],
    margem_ebitda: ["Margem EBITDA", "pct", "EBITDA ÷ receita"],
    roa: ["ROA", "pct", "Lucro ÷ ativo total"],
    div_ebitda: ["Dívida bruta / EBITDA", "x", "Quantos anos de EBITDA pagam a dívida"],
    lpa: ["Lucro por ação", "brl", ""],
    dpa: ["Dividendo por ação", "brl", ""],
    cresc_receita: ["Crescimento da receita", "pct", "Contra o ano anterior"],
    cresc_lucro: ["Crescimento do lucro", "pct", "Contra o ano anterior"],
    receita: ["Receita", "mon", ""],
    lucro: ["Lucro líquido", "mon", ""],
    ebitda: ["EBITDA", "mon", ""],
    fcl: ["Caixa livre", "mon", "Caixa das operações menos investimentos"],
    divida_bruta: ["Dívida bruta", "mon", ""],
  };
  const fmtMet = (v, t) => (v == null ? "—" : t === "x" ? n(v, 2) : t === "pct" ? n(v, 1) + "%" : t === "brl" ? n(v, 2) : compacto(v));

  function abaIndicadores() {
    const d = S.raiox, h = S.hist;
    if (!d || !h) return carregandoHtml("os indicadores");
    if (!d.ok) return erroHtml(d);
    const ind = d.indicadores_atuais || {}, val = d.valuation || {};
    const cs = (d.comparacao_setorial_e_concorrentes || {}).comparativo_setorial || {};
    const anos = h.ok ? h.anos : [];
    const ult = anos[anos.length - 1] || {};
    const cg = (h.ok && h.cagr) || {};
    const setor = (k, dd = 1, suf = "") => (cs[k] && cs[k].mediana_setor ? `mediana do setor: ${n(cs[k].mediana_setor, dd)}${suf}` : "");
    // [rótulo, valor, sub, chave do histórico (clicável)]
    const tile = (rot, v, sub, hk, c = "") => `<button class="ind-tile ${hk ? "tem-hist" : ""} ${hk && hk === S.indSel ? "on" : ""}" ${hk ? `data-ind="${hk}"` : "disabled"}>
        <span>${rot}</span><strong class="num ${c}">${v}</strong><small>${sub || "&nbsp;"}</small>${hk ? '<em>ver histórico</em>' : ""}</button>`;
    const grupo = (tit, tiles) => `<div class="ind-grupo"><h4>${tit}</h4><div class="ind-tiles">${tiles.join("")}</div></div>`;
    const p = (v, dd = 1) => (v != null ? n(v, dd) + "%" : "—");
    const anoRef = ult.ano ? `em ${ult.ano}` : "";
    const grupos = [
      grupo("Valuation", [
        tile("P/L", n(ind.pl, 2), setor("pl"), "pl"),
        tile("P/VP", n(ind.pvp, 2), setor("pvp", 2)),
        tile("Dividend yield 12m", p(ind.dy_pct, 2), setor("dy_pct", 1, "%"), "dy"),
        tile("Earnings yield", p(ind.ebit_ev), "EBIT ÷ valor da firma"),
        tile("Preço justo Graham", brl(val.graham_vi), val.graham_margem_pct != null ? `margem de segurança ${pct(val.graham_margem_pct, 0)}` : "", null, cls(val.graham_margem_pct)),
        tile("Preço-teto Bazin", brl(val.preco_teto_bazin), val.margem_bazin_pct != null ? `margem ${pct(val.margem_bazin_pct, 0)}` : "", null, cls(val.margem_bazin_pct)),
      ]),
      grupo("Rentabilidade", [
        tile("ROE", p(ind.roe), "lucro ÷ patrimônio"),
        tile("ROIC", p(ind.roic), "retorno sobre capital investido"),
        tile("Margem líquida", p(ind.margem_liquida), setor("margem_liquida", 1, "%"), "margem_liquida"),
        tile("Margem bruta", p(ult.margem_bruta), anoRef, "margem_bruta"),
        tile("Margem EBITDA", p(ult.margem_ebitda), anoRef, "margem_ebitda"),
        tile("ROA", p(ult.roa), anoRef, "roa"),
      ]),
      grupo("Endividamento", [
        tile("Dívida / patrimônio", n(ind.div_pl, 2), ""),
        tile("Dívida bruta / EBITDA", n(ult.div_ebitda, 2), anoRef, "div_ebitda"),
        tile("Liquidez corrente", n(ind.liquidez_corrente, 2), "ativo ÷ passivo de curto prazo"),
        tile("Dívida bruta", compacto(ult.divida_bruta), anoRef, "divida_bruta"),
      ]),
      grupo("Crescimento", [
        tile("Receita · 5 anos", cg.receita_5a != null ? pct(cg.receita_5a) : "—", "média por ano", "receita", cls(cg.receita_5a)),
        tile("Lucro · 5 anos", cg.lucro_5a != null ? pct(cg.lucro_5a) : "—", "média por ano", "lucro", cls(cg.lucro_5a)),
        tile("Receita · 10 anos", cg.receita_10a != null ? pct(cg.receita_10a) : "—", "média por ano", "cresc_receita", cls(cg.receita_10a)),
        tile("Lucro · 10 anos", cg.lucro_10a != null ? pct(cg.lucro_10a) : "—", "média por ano", "cresc_lucro", cls(cg.lucro_10a)),
        tile("Lucro por ação", brl(ult.lpa), anoRef, "lpa"),
      ]),
      grupo("Dividendos", [
        tile("Payout", p(ult.payout, 0), anoRef, "payout"),
        tile("Dividendo por ação", brl(ult.dpa), anoRef, "dpa"),
      ]),
    ].join("");

    if (!h.ok || !anos.length) return `<div class="ind-grupos">${grupos}</div><div class="card"><p class="muted">${e(h.erro || "Sem demonstrações anuais para esta empresa.")}</p></div>`;

    const janela = anos.slice(-12);
    const sel = MET[S.indSel] ? S.indSel : "pl";
    const [selRot, selFmt, selExp] = MET[sel];
    const serieSel = janela.map((a) => a[sel]);
    const corSel = ["cresc_receita", "cresc_lucro", "lucro", "fcl"].includes(sel) ? (v) => (v >= 0 ? "var(--up)" : "var(--down)") : "var(--amber)";
    const linhas = Object.keys(MET).map((k) => {
      const [rot, f] = MET[k];
      const vs = janela.map((a) => a[k]);
      if (vs.every((v) => v == null)) return "";
      return `<tr class="ind-linha ${k === sel ? "on" : ""}" data-ind="${k}">
        <th>${rot}</th><td class="ind-spark">${sparkline(vs)}</td>
        ${vs.map((v) => `<td class="num ${f === "pct" && (k.startsWith("cresc")) ? cls(v) : ""}">${fmtMet(v, f)}</td>`).join("")}</tr>`;
    }).join("");
    return `
      <div class="ind-grupos">${grupos}</div>
      <div class="card">
        <div class="card-head-row"><h3>${selRot} por ano</h3><span class="muted">${e(selExp)}</span></div>
        ${grafBarras("ind-sel", janela.map((a) => String(a.ano)), [{ nome: selRot, vals: serieSel, cor: corSel }], { altura: 200, fmt: (v) => fmtMet(v, selFmt), destaque: janela.length - 1 })}
      </div>
      <div class="card">
        <div class="card-head-row"><h3>Histórico por ano</h3><span class="muted">Clique numa linha para ver no gráfico</span></div>
        <div class="table-wrap"><table class="ind-tab">
          <thead><tr><th></th><th></th>${janela.map((a) => `<th class="num">${a.ano}</th>`).join("")}</tr></thead>
          <tbody>${linhas}</tbody>
        </table></div>
        <p class="muted at-fonte">Demonstrações: ${e(h.fontes.demonstracoes)}. Preço de fim de ano: ${e(h.fontes.precos)}. Valores em R$.</p>
      </div>`;
  }

  // ------------------------------------------------------------ resultados
  const RES_MET = [["rl", "Receita e lucro"], ["ebitda", "EBITDA"], ["fcl", "Caixa livre"], ["divida_bruta", "Dívida bruta"], ["margem_liquida", "Margem líquida"]];
  function abaResultados() {
    const h = S.hist;
    if (!h) return carregandoHtml("os resultados");
    if (!h.ok) return erroHtml(h);
    const tri = S.resModo === "tri";
    let base = tri ? h.trimestres.slice(-16) : h.anos.slice(-15);
    if (tri) base = base.map((x) => ({ ...x, margem_liquida: x.receita ? (x.lucro / x.receita) * 100 : null }));
    if (!base.length) return `<div class="card"><p class="muted">Sem demonstrações ${tri ? "trimestrais" : "anuais"} para ${e(S.tk)}.</p></div>`;
    const rot = base.map((x) => (tri ? x.rotulo : String(x.ano)));
    const verdeVermelho = (v) => (v >= 0 ? "var(--up)" : "var(--down)");
    let series;
    if (S.resMet === "rl") series = [{ nome: "Receita", vals: base.map((x) => x.receita), cor: "var(--line-strong)" }, { nome: "Lucro líquido", vals: base.map((x) => x.lucro), cor: verdeVermelho }];
    else if (S.resMet === "margem_liquida") series = [{ nome: "Margem líquida", vals: base.map((x) => x.margem_liquida), cor: verdeVermelho }];
    else series = [{ nome: (RES_MET.find((r) => r[0] === S.resMet) || [])[1], vals: base.map((x) => x[S.resMet]), cor: S.resMet === "divida_bruta" ? "var(--amber)" : verdeVermelho }];
    const fmt = S.resMet === "margem_liquida" ? (v) => n(v, 1) + "%" : (v) => "R$ " + compacto(v);
    const ult = base[base.length - 1], ant = tri ? base[base.length - 5] : base[base.length - 2];
    const varia = (k) => (ult && ant && ant[k] ? ((ult[k] - ant[k]) / Math.abs(ant[k])) * 100 : null);
    const comp = tri ? `vs. ${ant ? ant.rotulo : "—"}` : `vs. ${ant ? ant.ano : "—"}`;
    const colunas = ["receita", "lucro", "margem_liquida", "ebitda", "fcl", "divida_bruta"].filter((k) => base.some((x) => x[k] != null));
    const nomes = { receita: "Receita", lucro: "Lucro líquido", margem_liquida: "Margem líquida", ebitda: "EBITDA", fcl: "Caixa livre", divida_bruta: "Dívida bruta" };
    // no anual, o número de hoje é o dos últimos 12 meses oficiais (soma dos 4 trimestres da CVM), não o do ano fechado
    const of = h.oficial || {}, t12 = !tri && of.ttm ? of.ttm : null;
    const v12 = (k12, kAno) => (t12 && ult && ult[kAno] ? ((t12[k12] - ult[kAno]) / Math.abs(ult[kAno])) * 100 : null);
    const conf = of.conferencia || [], bate = conf.filter((c) => c.bate).length;
    const confTxt = conf.length ? ` Conferido com o ITR/DFP oficial da CVM: ${bate} de ${conf.length} trimestres batem (receita ±1%, lucro ±2%).${conf.filter((c) => !c.bate).map((c) => ` ${c.rotulo}: receita ${pct(c.div_receita_pct, 2)}, lucro ${c.div_lucro_pct == null ? "—" : pct(c.div_lucro_pct, 2)}.`).join("")}` : "";
    return `
      <div class="at-kpis">
        ${t12 ? kpi(`Receita 12 meses · até ${t12.ate}`, "R$ " + compacto(t12.receita), v12("receita", "receita") != null ? `${pct(v12("receita", "receita"))} vs. ${ult.ano}` : "") :
          kpi(`Receita ${tri ? ult.rotulo : ult.ano}`, "R$ " + compacto(ult.receita), varia("receita") != null ? `${pct(varia("receita"))} ${comp}` : "")}
        ${t12 ? kpi(`Lucro 12 meses · até ${t12.ate}`, "R$ " + compacto(t12.lucro), v12("lucro", "lucro") != null ? `${pct(v12("lucro", "lucro"))} vs. ${ult.ano}` : "", cls(t12.lucro)) :
          kpi(`Lucro ${tri ? ult.rotulo : ult.ano}`, "R$ " + compacto(ult.lucro), varia("lucro") != null ? `${pct(varia("lucro"))} ${comp}` : "", cls(ult.lucro))}
        ${t12 ? kpi("Margem líquida · 12 meses", t12.receita ? n((t12.lucro / t12.receita) * 100, 1) + "%" : "—") : kpi("Margem líquida", ult.receita ? n((ult.lucro / ult.receita) * 100, 1) + "%" : "—")}
        ${kpi("Receita · 5 anos", h.cagr.receita_5a != null ? pct(h.cagr.receita_5a) + " a.a." : "—", "crescimento médio", cls(h.cagr.receita_5a))}
        ${kpi("Lucro · 5 anos", h.cagr.lucro_5a != null ? pct(h.cagr.lucro_5a) + " a.a." : "—", "crescimento médio", cls(h.cagr.lucro_5a))}
      </div>
      <div class="card">
        <div class="card-head-row">
          <div class="seg">${RES_MET.map(([k, t]) => `<button class="seg-btn ${k === S.resMet ? "on" : ""}" data-res-met="${k}">${t}</button>`).join("")}</div>
          <div class="seg">${[["anual", "Anual"], ["tri", "Trimestral"]].map(([k, t]) => `<button class="seg-btn ${k === S.resModo ? "on" : ""}" data-res-modo="${k}">${t}</button>`).join("")}</div>
        </div>
        ${grafBarras("res", rot, series, { altura: 260, fmt, destaque: rot.length - 1 })}
      </div>
      <div class="card">
        <div class="table-wrap"><table class="ind-tab">
          <thead><tr><th></th>${rot.map((r) => `<th class="num">${e(r)}</th>`).join("")}</tr></thead>
          <tbody>${colunas.map((k) => `<tr><th>${nomes[k]}</th>${base.map((x) => `<td class="num ${k === "lucro" || k === "fcl" ? cls(x[k]) : ""}">${k === "margem_liquida" ? (x[k] == null ? "—" : n(x[k], 1) + "%") : compacto(x[k])}</td>`).join("")}</tr>`).join("")}</tbody>
        </table></div>
        <p class="muted at-fonte">Fonte: ${e(h.fontes.demonstracoes)}. Valores em R$.${tri ? ` Trimestre mais recente: ${e(h.trimestre_atual || "—")}.` : ""}${t12 ? ` 12 meses: ${e(t12.fonte)}.` : ""}${e(confTxt)}</p>
      </div>`;
  }

  // ------------------------------------------------------------ dividendos
  function abaDividendos() {
    const d = S.trap, h = S.hist, rx = S.raiox;
    if (!d || !h) return carregandoHtml("os dividendos");
    const ind = (rx && rx.indicadores_atuais) || {};
    const anoCorr = new Date().getFullYear();
    const dyAnos = h.ok ? h.dy_anos.slice(-15) : [];
    const completos = dyAnos.filter((x) => !x.parcial && x.dy != null).slice(-5);
    const dyMedio = completos.length ? completos.reduce((s, x) => s + x.dy, 0) / completos.length : null;
    const ult = h.ok && h.anos.length ? h.anos[h.anos.length - 1] : {};
    const mp = h.ok ? h.meses_pagamento : [];
    const maxM = Math.max(1, ...mp);
    const provs = h.ok ? h.proventos : [];
    const mostra = S.provTodos ? provs : provs.slice(0, 15);
    const nivel = d.ok ? d.nivel_risco : null;
    const lista = (arr, c) => (arr || []).map((x) => `<li class="${c}">${e(typeof x === "string" ? x : x.descricao || JSON.stringify(x))}</li>`).join("");
    const temCom = provs.some((p) => p.data_com), temPag = provs.some((p) => p.pagamento);
    const TIPO = { dividendo: "Dividendo", jcp: "JCP", juros_sobre_capital: "JCP", rendimento: "Rendimento", amortizacao: "Amortização", bonificacao: "Bonificação" };
    return `
      <div class="at-kpis">
        ${kpi("Dividend yield 12m", ind.dy_pct != null ? n(ind.dy_pct, 2) + "%" : "—")}
        ${kpi("DY médio 5 anos", dyMedio != null ? n(dyMedio, 2) + "%" : "—", completos.length ? `${completos[0].ano}–${completos[completos.length - 1].ano}` : "")}
        ${kpi("Payout", ult.payout != null ? n(ult.payout, 0) + "%" : "—", ult.ano ? `em ${ult.ano}` : "")}
        ${kpi("Dividendo por ação", brl(ult.dpa), ult.ano ? `em ${ult.ano}` : "")}
        ${kpi("Risco de armadilha", semBaseTrap(d) ? "Dados insuficientes" : e(risco(nivel)), d.ok && d.dy_recorrente_estimado != null ? `DY recorrente ${n(d.dy_recorrente_estimado, 1)}%` : "", nivel === "BAIXO" ? "pos" : nivel === "ALTO" ? "neg" : "")}
      </div>
      <div class="at-grid2 at-grid-dv">
        <div class="card">
          <div class="card-head-row"><h3>Proventos por ano</h3><span class="muted">R$ por ação · ${anoCorr}* parcial</span></div>
          ${grafBarras("dv-anos", dyAnos.map((x) => String(x.ano) + (x.parcial ? "*" : "")), [
            { nome: "Por ação", vals: dyAnos.map((x) => x.valor), cor: "var(--amber)" },
          ], { altura: 200, fmt: (v) => "R$ " + n(v, 2), destaque: dyAnos.length - 1, sub: dyAnos.map((x) => (x.dy != null ? n(x.dy, 1) + "%" : "")), subNome: "Dividend yield" })}
          <p class="muted at-fonte">Embaixo de cada ano: dividend yield (proventos do ano ÷ preço de fechamento do ano).</p>
        </div>
        <div class="card">
          <div class="card-head-row"><h3>Meses com data-ex</h3><span class="muted">últimos 5 anos</span></div>
          <div class="dv-meses">${MESES.map((m, i) => `<div class="dv-mes" style="--f:${mp[i] / maxM}"><span>${m}</span><strong class="num">${mp[i] || ""}</strong></div>`).join("")}</div>
          <p class="muted">${mp.some(Boolean) ? `Mais comum: ${MESES.filter((_, i) => mp[i] === maxM).join(", ")}. Número = quantas vezes teve data-ex naquele mês.` : "Sem proventos nos últimos 5 anos."}</p>
        </div>
      </div>
      <div class="card">
        <div class="card-head-row"><h3>Histórico de proventos</h3><span class="muted">${provs.length} pagamentos · ${e(h.proventos_fonte || "")}</span></div>
        <div class="table-wrap"><table>
          <thead><tr><th>Tipo</th>${temCom ? '<th class="num">Data com</th>' : ""}<th class="num">Data ex</th>${temPag ? '<th class="num">Pagamento</th>' : ""}<th class="num">Valor por ação</th></tr></thead>
          <tbody>${mostra.map((p) => `<tr><td>${e(TIPO[(p.tipo || "").toLowerCase()] || p.tipo || "Provento")}</td>${temCom ? `<td class="num">${dataBR(p.data_com)}</td>` : ""}<td class="num">${dataBR(p.data_ex)}</td>${temPag ? `<td class="num">${dataBR(p.pagamento)}</td>` : ""}<td class="num">R$ ${n(p.valor, 4)}${p.a_receber ? ' <span class="tag-receber">a receber</span>' : ""}${p.fonte === "Yahoo" ? ' <span class="tag-fonte" title="Fonte reserva: o Fundamentus não tem este provento">Yahoo</span>' : ""}</td></tr>`).join("") || '<tr><td colspan="5" class="muted">Nenhum provento encontrado.</td></tr>'}</tbody>
        </table></div>
        ${provs.length > 15 ? `<button class="link-btn dv-todos" data-prov-todos>${S.provTodos ? "Mostrar menos" : `Ver todos os ${provs.length}`}</button>` : ""}
      </div>
      ${d.ok ? `<div class="at-grid2">
        <div class="card"><h3>A favor</h3><ul class="dv-lista">${lista(d.evidencias_favoraveis, "pos") || '<li class="muted">Nada encontrado.</li>'}</ul></div>
        <div class="card"><h3>Riscos</h3><ul class="dv-lista">${lista(d.evidencias_risco, "neg") || '<li class="muted">Nenhum risco detectado.</li>'}</ul></div>
      </div>` : ""}`;
  }

  // ------------------------------------------------------------ estratégias
  function abaEstrategias() {
    const d = S.estr;
    if (!d) return carregandoHtml("as estratégias");
    if (!d.ok) return erroHtml(d);
    const por = (v) => d.estrategias.filter((x) => x.veredito === v);
    const card = (x, c) => `<div class="es-card ${c}">
        <div class="es-top"><strong>${e(x.nome)}</strong><span class="muted">${e(x.autor || "")}</span></div>
        <p>${e(x.motivo)}</p>
        ${x.criterios.length ? `<div class="es-crit">${x.criterios.slice(0, 5).map((k) => `<span>${e(k)}</span>`).join("")}</div>` : ""}
      </div>`;
    const secao = (tit, arr, c, sub = "") => (arr.length ? `<div class="es-secao"><h3>${tit} <span class="muted">${arr.length}</span></h3>${sub ? `<p class="muted">${sub}</p>` : ""}<div class="es-grid">${arr.map((x) => card(x, c)).join("")}</div></div>` : "");
    const aloc = por("alocacao");
    return `
      <div class="at-placar grande"><strong class="num">${d.aprovam}</strong><span>de ${d.avaliaveis} estratégias que escolhem ação aprovam ${e(S.tk)} com os números de hoje</span></div>
      ${secao("Aprovam", por("aprova"), "ok")}
      ${secao("Reprovam", por("reprova"), "nao", "O motivo é o primeiro critério que a ação não cumpre.")}
      ${secao("Faltam dados", por("sem_dados"), "sem")}
      ${secao("Comparam com o mercado inteiro", por("ranking"), "sem", "Estas escolhem as melhores do ranking. Uma ação sozinha não tem nota.")}
      ${aloc.length ? `<div class="card es-aloc"><h3>Estratégias de montar carteira</h3><p class="muted">Dividem o dinheiro entre classes de ativo; não escolhem ação por ação.</p><div class="at-chips">${aloc.map((x) => `<span class="tag">${e(x.nome)}</span>`).join("")}</div></div>` : ""}
      <p class="muted at-fonte">Cada estratégia foi rodada só com ${e(S.tk)}, com os mesmos critérios da aba Estratégias. <button class="link-btn" onclick="irParaAba('estrategias')">Abrir a aba Estratégias →</button></p>`;
  }

  // ------------------------------------------------------------ crises
  function abaCrises() {
    const d = S.crises;
    if (!d) return carregandoHtml("o histórico de crises (primeira vez baixa ~25 anos de preços)");
    if (!d.ok) return erroHtml(d);
    const r = d.resumo || {};
    const maxQ = Math.max(10, ...d.crises.flatMap((c) => [Math.abs(c.ativo.queda_max_pct), Math.abs((c.ibov || {}).queda_max_pct || 0)]));
    const barra = (v, tipo) => `<div class="cr-bar"><i class="${tipo}" style="width:${(Math.abs(v || 0) / maxQ) * 100}%"></i></div>`;
    return `
      <div class="at-kpis">
        <div class="at-kpi"><span>Crises com dados</span><strong class="num">${r.crises_analisadas}</strong><small>desde ${dataBR(d.inicio_historico)}</small></div>
        <div class="at-kpi"><span>Queda média</span><strong class="num neg">${pct(r.queda_media_pct)}</strong></div>
        <div class="at-kpi"><span>Pior queda</span><strong class="num neg">${pct(r.pior_queda_pct)}</strong><small>${e(r.pior_crise)}</small></div>
        <div class="at-kpi"><span>Caiu menos que o Ibov</span><strong class="num">${r.vezes_melhor_que_ibov} de ${r.comparaveis_ibov}</strong></div>
        <div class="at-kpi"><span>Tempo médio p/ recuperar</span><strong class="num">${r.meses_medios_recuperacao != null ? n(r.meses_medios_recuperacao, 0) + " meses" : "—"}</strong></div>
      </div>
      <div class="card">
        <div class="table-wrap"><table class="cr-tab">
          <thead><tr><th>Crise</th><th>Queda: ${e(S.tk)} <span class="cr-leg a"></span> × Ibov <span class="cr-leg b"></span></th><th class="num">Fundo</th><th class="num">Recuperou em</th><th class="num" title="Do preço de antes da crise até hoje, com proventos reinvestidos">De lá até hoje*</th></tr></thead>
          <tbody>${d.crises.map((c) => `
            <tr>
              <td class="cr-nome"><span class="cr-ano">${e(c.ano)}</span><strong>${e(c.titulo)}</strong><small>${e(c.leitura)}</small></td>
              <td class="cr-q">
                <div class="cr-linha"><span class="num neg">${pct(c.ativo.queda_max_pct)}</span>${barra(c.ativo.queda_max_pct, "a")}</div>
                <div class="cr-linha"><span class="num muted">${c.ibov ? pct(c.ibov.queda_max_pct) : "—"}</span>${barra(c.ibov && c.ibov.queda_max_pct, "b")}</div>
              </td>
              <td class="num">${dataBR(c.ativo.data_fundo)}</td>
              <td class="num">${c.ativo.queda_max_pct === 0 ? "não caiu" : c.ativo.recuperou ? meses(c.ativo.meses_ate_recuperar) : '<span class="neg">ainda não</span>'}</td>
              <td class="num ${cls(c.ativo.desde_inicio_ate_hoje_pct)}">${pct(c.ativo.desde_inicio_ate_hoje_pct)}</td>
            </tr>`).join("")}</tbody>
        </table></div>
        <p class="muted at-metodo">* Retorno total com proventos reinvestidos (preço ajustado). ${e(d.metodo)} Fonte: ${e(d.fonte)}.</p>
      </div>`;
  }

  // ------------------------------------------------------------ lobos
  const ROT = {
    valor_intrinseco: ["Valor intrínseco", "brl"], margem_seguranca_pct: ["Margem de segurança", "pct"], preco_teto: ["Preço-teto", "brl"],
    roic_pct: ["ROIC", "pct0"], roe_pct: ["ROE", "pct0"], margem_operacional_pct: ["Margem operacional", "pct0"], margem_liquida_pct: ["Margem líquida", "pct0"],
    div_pl: ["Dívida/PL", "n2"], conversao_lucro_caixa: ["Lucro → caixa", "n2"], pl: ["P/L", "n2"], pvp: ["P/VP", "n2"], peg: ["PEG", "n2"],
    crescimento_lpa_pct: ["Crescimento do LPA", "pct0"], earnings_yield_pct: ["Earnings yield", "pct0"], f_score: ["F-Score", "n0"], z_score: ["Z-Score", "n2"],
    dy_pct: ["Dividend yield", "pct0"], liquidez_corrente: ["Liquidez corrente", "n2"],
    p_vp: ["P/VP", "n2"], vp_cota: ["Patrimônio por cota", "brl"], preco: ["Preço", "brl"], preco_teto_12m: ["Teto pelos últimos 12 meses", "brl"],
    dividend_yield_pct: ["Dividend yield", "pct0"], dy_12m_pct: ["DY 12 meses", "pct0"], dy_medio_5a_pct: ["DY médio 5 anos", "pct0"],
    variacao_vp_12m_pct: ["Patrimônio da cota em 12m", "pct0"], anos_pagando_seguidos: ["Anos seguidos pagando", "n0"],
    pagamentos_ultimo_ano: ["Pagamentos no último ano", "n0"], cotistas: ["Cotistas", "n0"],
  };
  const ROT_ORIGEM = { lpa: "LPA", vpa: "VPA", pl: "P/L", pvp: "P/VP", roe: "ROE", roa: "ROA", roic: "ROIC", ebit: "EBIT", ev: "Valor da firma",
    market_cap: "Valor de mercado", margem_liquida: "Margem líquida", margem_bruta: "Margem bruta", margem_operacional: "Margem operacional",
    liquidez_corrente: "Liquidez corrente", div_pl: "Dívida/PL", fcf: "Fluxo de caixa livre", eps_growth_yoy: "Crescimento do LPA",
    lucros_retidos: "Lucros retidos", acoes_emitidas: "Quantidade de ações", close: "Preço" };
  const fmt = (v, t) => (v == null ? null : t === "brl" ? brl(v) : t === "pct" ? pct(v) : t === "pct0" ? n(v, 1) + "%" : t === "n0" ? n(v, 0) : n(v, 2));

  function origemHtml(o) {
    if (!o) return "";
    const calc = Object.entries(o.calculados_aqui || {});
    return `<details class="card lb-origem"><summary>De onde vieram os números</summary>
      <p class="muted">Fontes: ${e((o.fontes || []).join(" · "))}</p>
      ${calc.length ? `<p class="muted">Calculados aqui a partir do balanço oficial, porque a fonte de mercado não mandou:</p>
        <ul class="lb-evid">${calc.map(([k, v]) => `<li><b>${e(ROT_ORIGEM[k] || k)}</b>: ${e(v)}</li>`).join("")}</ul>` : ""}
    </details>`;
  }

  function abaLobos() {
    const d = S.lentes;
    if (!d) return carregandoHtml("as lentes dos lobos");
    if (!d.ok) return erroHtml(d);
    const todas = Object.values(d.metodologias || {});
    const ms = todas.filter((m) => m.status !== "NAO_APLICAVEL");
    const naoSe = todas.filter((m) => m.status === "NAO_APLICAVEL");
    const st = (s) => (s === "CALCULADO" ? "tag-ok" : s === "PARCIAL" ? "tag-hot" : "");
    return `
      <p class="muted at-aviso">${e(d.aviso || "")}</p>
      <div class="lobos-grid">${ms.map((m) => {
        const nums = Object.entries(ROT).map(([k, [rot, t]]) => [rot, fmt(m[k], t)]).filter(([, v]) => v != null).slice(0, 8);
        const evid = (m.evidencias || m.criterios_defensivo || []).slice(0, 4).map((x) => typeof x === "string" ? x : `${x.criterio || ""}${x.atendido != null ? (x.atendido ? " ✓" : " ✗") : ""}`);
        return `<div class="lobo-card">
          <div class="card-head-row"><h4>${e(m.metodologia)}</h4><span class="tag ${st(m.status)}">${e((m.status || "").toLowerCase())}</span></div>
          ${m.resumo ? `<p>${e(m.resumo)}</p>` : ""}
          ${nums.length ? `<div class="lb-nums">${nums.map(([r, v]) => `<div><span>${r}</span><strong class="num">${v}</strong></div>`).join("")}</div>` : ""}
          ${m.motivo ? `<p class="muted">${e(m.motivo)}</p>` : ""}
          ${evid.length ? `<ul class="lb-evid">${evid.map((x) => `<li>${e(x)}</li>`).join("")}</ul>` : ""}
          ${(m.sinais || []).length ? `<ul class="lb-evid lb-sinais">${m.sinais.map((x) => `<li>${e(x)}</li>`).join("")}</ul>` : ""}
          ${m.como_calculamos && m.como_calculamos.formula ? `<code>${e(m.como_calculamos.formula)}</code>` : ""}
          ${m.como_calculamos && m.como_calculamos.substituicao ? `<code class="lb-conta">${e(m.como_calculamos.substituicao)}</code>` : ""}
          ${m.como_calculamos && m.como_calculamos.limitacoes ? `<p class="muted lb-lim">${e(m.como_calculamos.limitacoes)}</p>` : ""}
          <p class="muted lb-ref">${e(m.fonte || m.referencia || "")}</p>
        </div>`;
      }).join("")}</div>
      ${naoSe.length ? `<div class="card lb-nao"><h4>Não se aplicam a este papel</h4><ul class="lb-evid">${naoSe.map((m) => `<li><b>${e(m.metodologia)}</b>: ${e(m.motivo || "")}</li>`).join("")}</ul></div>` : ""}
      ${origemHtml(d.origem_dados)}
      ${(d.divergencias || []).length ? `<div class="card"><h3>Onde os lobos discordam</h3>${d.divergencias.map((x) => `<div class="alert-item">${e(typeof x === "string" ? x : x.descricao || JSON.stringify(x))}</div>`).join("")}</div>` : ""}`;
  }

  // ------------------------------------------------------------ concorrentes
  function abaConcorrentes() {
    const d = S.raiox;
    if (!d) return carregandoHtml("os concorrentes");
    if (!d.ok) return erroHtml(d);
    const comp = d.comparacao_setorial_e_concorrentes || {};
    const cs = comp.comparativo_setorial || {};
    const lin = (comp.concorrentes || []).map((c) => `<tr class="radar-row-click" data-abrir="${e(c.ticker)}">
        <td><strong>${e(c.ticker)}</strong> <span class="muted">${e((c.nome || "").slice(0, 32))}</span></td>
        <td class="num">${brl(c.preco)}</td><td class="num">${n(c.pl, 1)}</td><td class="num">${n(c.pvp, 2)}</td>
        <td class="num">${c.dy_pct != null ? n(c.dy_pct, 1) + "%" : "—"}</td><td class="num">${c.roe != null ? n(c.roe, 1) + "%" : "—"}</td><td class="num">${c.roic != null ? n(c.roic, 1) + "%" : "—"}</td></tr>`).join("");
    return `<div class="card">
      <div class="card-head-row"><h3>${e(comp.setor_canonico || "Setor")}</h3><span class="muted">${comp.tamanho_amostra || 0} empresas comparáveis · P/L: ${cs.pl && cs.pl.posicao_ranking ? cs.pl.posicao_ranking + "º mais barato" : "—"}</span></div>
      <div class="table-wrap"><table><thead><tr><th>Empresa</th><th class="num">Preço</th><th class="num">P/L</th><th class="num">P/VP</th><th class="num">DY</th><th class="num">ROE</th><th class="num">ROIC</th></tr></thead>
      <tbody>${lin || '<tr><td colspan="7" class="muted">Sem concorrentes comparáveis na memória local. Sincronize a B3 em Mercado.</td></tr>'}</tbody></table></div>
      <p class="muted">Clique numa empresa para abrir a página dela.</p></div>`;
  }

  // ------------------------------------------------------------ eventos
  document.addEventListener("click", (ev) => {
    const alvo = ev.target.closest("#tab-ativo [data-ir], #tab-ativo [data-abrir], #tab-ativo [data-per], #tab-ativo [data-res-met], #tab-ativo [data-res-modo], #tab-ativo [data-ind], #tab-ativo [data-prov-todos]");
    if (!alvo) return;
    const ds = alvo.dataset;
    if (ds.ir) return irAba(ds.ir);
    if (ds.abrir) return abrir(ds.abrir);
    if (ds.per) { S.periodo = ds.per; return renderAba(); }
    if (ds.resMet) { S.resMet = ds.resMet; return renderAba(); }
    if (ds.resModo) { S.resModo = ds.resModo; return renderAba(); }
    if (ds.ind) { S.indSel = ds.ind; return renderAba(); }
    if ("provTodos" in ds) { S.provTodos = !S.provTodos; return renderAba(); }
  });

  function favorito(v) { if (S.raiox) { S.raiox.favorito = v; renderCabecalho(); } }
  function proxAba(delta) {
    const i = ABAS.findIndex(([k]) => k === S.aba);
    irAba(ABAS[(i + delta + ABAS.length) % ABAS.length][0]);
  }
  window.AtivoPagina = { abrir, atual: () => S.tk, favorito, proxAba };
})();
