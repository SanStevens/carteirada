/* Opções: cadeia da B3 com volatilidade implícita, gregas (1ª e 2ª ordem), GEX/DEX por strike,
   gamma flip, paredes e dor máxima. Dados: /api/opcoes/* (arquivo diário da B3 + posição em aberto + spot ao vivo). */
(function () {
  const $ = (id) => document.getElementById(id);
  const e = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const n = (v, d = 2) => (v == null || isNaN(v) ? "—" : Number(v).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const sig = (v, d = 3) => (v == null ? "—" : Math.abs(v) >= 1 ? n(v, 2) : Number(v).toLocaleString("pt-BR", { maximumSignificantDigits: d }));
  const int = (v) => (v == null ? "—" : Number(v).toLocaleString("pt-BR", { maximumFractionDigits: 0 }));
  const comp = (v) => {
    if (v == null) return "—";
    const a = Math.abs(v), s = v < 0 ? "−" : v > 0 ? "+" : "";
    if (a >= 1e9) return s + n(a / 1e9, 2) + " bi";
    if (a >= 1e6) return s + n(a / 1e6, 1) + " mi";
    if (a >= 1e3) return s + n(a / 1e3, 0) + " mil";
    return s + n(a, 0);
  };
  const qtdC = (v) => (v == null ? "—" : v >= 1e6 ? n(v / 1e6, 1) + " mi" : v >= 1e3 ? n(v / 1e3, 0) + " mil" : int(v));
  const dIso = (i) => { const s = String(i); return `${s.slice(6, 8)}/${s.slice(4, 6)}`; };
  const cls = (v) => (v == null ? "" : v > 0 ? "pos" : v < 0 ? "neg" : "");

  const LS = "carteirada_opcoes";
  const est = Object.assign({ ativo: "BOVA11", venc: null, modo: "principais", faixa: 15, soAtivas: true }, JSON.parse(localStorage.getItem(LS) || "{}"));
  const salvar = () => localStorage.setItem(LS, JSON.stringify({ ativo: est.ativo, modo: est.modo, faixa: est.faixa, soAtivas: est.soAtivas }));
  let ATIVOS = null, D = null, VIVO = {}, timer = null, ocupado = false;

  async function api(url) { return (await fetch(url, { cache: "no-store" })).json(); }

  async function carregar(silencioso) {
    const root = $("opc-root");
    if (!root || ocupado) return;
    ocupado = true;
    if (!silencioso && !D) root.innerHTML = '<div class="card"><p class="muted">Baixando a cadeia de opções da B3…</p></div>';
    try {
      if (!ATIVOS) ATIVOS = await api("/api/opcoes/ativos");
      const q = new URLSearchParams({ ativo: est.ativo });
      if (est.venc) q.set("venc", est.venc);
      const d = await api("/api/opcoes/cadeia?" + q);
      if (d.ok && D && (D.ativo !== d.ativo || D.venc !== d.venc)) VIVO = {};
      D = d;
      if (d.ok) est.venc = d.venc;
      render();
    } catch (err) {
      root.innerHTML = `<div class="card"><p class="neg">Falha ao carregar as opções (${e(err.message)}).</p></div>`;
    } finally {
      ocupado = false;
    }
  }

  function barraAtivos() {
    const lista = (ATIVOS && ATIVOS.ativos) || [];
    return `<div class="opc-bar">
      <div class="opc-ativos">${lista.slice(0, 9).map((a) => `<button class="opc-chip ${a.ticker === est.ativo ? "on" : ""}" data-ativo="${e(a.ticker)}" title="${int(a.negocios)} negócios em opções no pregão">${e(a.ticker)}</button>`).join("")}</div>
      <form class="opc-busca" data-busca><input id="opc-input" maxlength="8" placeholder="Outro papel" aria-label="Papel-base" /><button class="btn">Ver</button></form>
    </div>`;
  }

  function cardsHtml() {
    const x = D.exposicao, t = D.exposicao_total;
    const dist = (p) => (p == null ? "" : ` <small class="${cls(p - D.spot)}">${p >= D.spot ? "+" : ""}${n(((p - D.spot) / D.spot) * 100, 1)}%</small>`);
    const card = (rot, valor, leitura, c = "") => `<div class="card opc-card"><small>${rot}</small><strong class="num ${c}">${valor}</strong><span class="muted">${leitura}</span></div>`;
    return `<div class="opc-cards">
      ${card(`${e(D.ativo)} agora`, "R$ " + n(D.spot), `${e(D.spot_fonte)} · ${e(String(D.spot_quando).slice(11, 16) || D.spot_quando)}`)}
      ${card("Oscilação esperada pelo mercado", D.iv_atm_pct == null ? "—" : n(D.iv_atm_pct, 1) + "% ao ano", `volatilidade implícita no strike ${n(D.atm)}, o mais perto do preço`)}
      ${card("Preço de virada (gamma flip)", (x.gamma_flip == null ? "—" : "R$ " + n(x.gamma_flip)) + dist(x.gamma_flip), "acima dele o mercado tende a segurar o preço; abaixo, a soltar")}
      ${card("Paredes de contratos", `<span class="pos">teto ${x.call_wall == null ? "—" : n(x.call_wall)}</span> · <span class="neg">piso ${x.put_wall == null ? "—" : n(x.put_wall)}</span>`, `strikes com mais contratos em aberto · dor máxima R$ ${x.max_pain == null ? "—" : n(x.max_pain)}`)}
      ${card("Força que amortece o preço (GEX)", comp(x.gex_total), `${e(x.regime || "estimativa")} · em R$ a cada 1% que o papel anda`, cls(x.gex_total))}
      ${card("Aposta direcional (DEX)", comp(x.dex_total), `puts ÷ calls em aberto: ${x.pcr_oi == null ? "—" : n(x.pcr_oi)} · calls cobertas ${x.calls_cobertas_pct == null ? "—" : n(x.calls_cobertas_pct, 1) + "%"}`, cls(x.dex_total))}
    </div>`;
  }

  /* Opções e gregas em língua de gente: abre na lateral, a partir do botão "O que é isso?" */
  const GLOSSARIO = [
    ["Opção", "Um contrato que dá o direito de comprar ou vender um papel por um preço combinado até uma data. Quem compra a opção paga um prêmio por esse direito."],
    ["Call e put", "Call é o direito de comprar: ganha valor quando o papel sobe. Put é o direito de vender: ganha valor quando o papel cai."],
    ["Strike e vencimento", "Strike é o preço combinado no contrato. Vencimento é o último dia em que o direito vale."],
    ["Dentro do dinheiro", "A opção que já valeria a pena exercer hoje: call com strike abaixo do preço, put com strike acima. Na tabela aparece com fundo âmbar."],
    ["E e A ao lado da série", "E é europeia: só pode exercer no vencimento. A é americana: pode exercer antes."],
    ["Volatilidade implícita", "Quanto o mercado espera que o papel oscile, tirado do preço das próprias opções. Volatilidade alta deixa a opção mais cara."],
    ["Delta (Δ)", "Quanto o preço da opção muda quando o papel anda R$ 1. Também serve de palpite da chance de a opção terminar dentro do dinheiro."],
    ["Gama (Γ)", "Quanto o delta muda quando o papel anda R$ 1. Gama alto é opção nervosa, perto do strike e do vencimento."],
    ["Theta (Θ)", "Quanto a opção perde de valor a cada pregão só pelo tempo passando."],
    ["Vega", "Quanto a opção muda de preço quando a volatilidade implícita sobe 1 ponto."],
    ["GEX", "Soma do gama de todos os contratos em aberto. Positivo: quem vende opção compra na queda e vende na alta, e o preço fica mais preso. Negativo: o movimento tende a se ampliar."],
    ["DEX", "Soma do delta dos contratos em aberto: mostra para que lado o conjunto das opções está apostando."],
    ["Preço de virada (gamma flip)", "O preço em que o GEX troca de sinal. É a fronteira entre o mercado que amortece e o que amplia o movimento."],
    ["Paredes e dor máxima", "Paredes são os strikes com mais contratos em aberto: costumam funcionar como teto (calls) e piso (puts). Dor máxima é o preço em que mais opções viram pó no vencimento."],
  ];
  function abrirGlossario() {
    if (!window.abrirGaveta) return;
    const d = window.abrirGaveta({
      titulo: "Opções em língua de gente", ajuda: "O que significa cada nome e cada número desta tela. É uma leitura do mercado, não recomendação.",
      campos: `<dl class="opc-gloss">${GLOSSARIO.map(([t, x]) => `<div><dt>${t}</dt><dd>${x}</dd></div>`).join("")}</dl>`,
      enviar: "Entendi", aoEnviar: () => {},
    });
    return d;
  }

  function vencHtml() {
    return `<div class="opc-vencs">${D.vencimentos.map((v) => `<button class="opc-venc ${v.venc === D.venc ? "on" : ""}" data-venc="${v.venc}" title="${int(v.negocios)} negócios · ${qtdC(v.aberto)} em aberto">
      <b>${dIso(v.venc)}</b><small>${v.dias_uteis === 0 ? "vence hoje" : v.dias_uteis + " d.u."}</small></button>`).join("")}</div>`;
  }

  function faixa(lista) {
    const lo = D.spot * (1 - est.faixa / 100), hi = D.spot * (1 + est.faixa / 100);
    return lista.filter((l) => l.strike >= lo && l.strike <= hi);
  }

  function gexHtml() {
    const ps = faixa(D.exposicao.por_strike).filter((p) => p.oi_call || p.oi_put);
    if (!ps.length) return '<div class="card"><p class="muted">Sem contratos em aberto nesta faixa de strikes.</p></div>';
    const maxG = Math.max(1, ...ps.map((p) => Math.max(Math.abs(p.gex_call), Math.abs(p.gex_put))));
    const maxO = Math.max(1, ...ps.map((p) => Math.max(p.oi_call, p.oi_put)));
    const rows = [];
    let marcouSpot = false;
    ps.slice().reverse().forEach((p) => {
      if (!marcouSpot && p.strike < D.spot) { rows.push(`<div class="opc-g-spot"><span>▶ agora R$ ${n(D.spot)}</span></div>`); marcouSpot = true; }
      const flip = D.exposicao.gamma_flip;
      rows.push(`<div class="opc-g-row ${p.strike === D.exposicao.call_wall ? "wall-c" : ""} ${p.strike === D.exposicao.put_wall ? "wall-p" : ""}" title="Strike ${n(p.strike)} · GEX ${comp(p.gex)} · DEX ${comp(p.dex)} · calls ${int(p.oi_call)} · puts ${int(p.oi_put)} em aberto">
        <span class="opc-g-k num">${n(p.strike)}${flip != null && Math.abs(p.strike - flip) < (D.spot * 0.004) ? ' <i class="opc-flip">flip</i>' : ""}</span>
        <span class="opc-g-bar"><i class="neg-b" style="width:${(Math.abs(p.gex_put) / maxG) * 50}%"></i><i class="pos-b" style="width:${(p.gex_call / maxG) * 50}%"></i></span>
        <span class="opc-g-v num ${cls(p.gex)}">${comp(p.gex)}</span>
        <span class="opc-g-oi"><i class="oi-c" style="width:${(p.oi_call / maxO) * 100}%"></i><i class="oi-p" style="width:${(p.oi_put / maxO) * 100}%"></i></span>
      </div>`);
    });
    if (!marcouSpot) rows.push(`<div class="opc-g-spot"><span>▶ agora R$ ${n(D.spot)}</span></div>`);
    return `<div class="card"><div class="card-head-row"><h3>Exposição de gama por strike · ${dIso(D.venc)}</h3>
        <span class="muted"><i class="opc-leg pos-b"></i> calls <i class="opc-leg neg-b"></i> puts · barras finas: contratos em aberto</span></div>
      <div class="opc-g">${rows.join("")}</div></div>`;
  }

  const COLS = {
    principais: [["ultimo", "Últ."], ["negocios", "Neg."], ["aberto", "Aberto"], ["iv_pct", "Vol."], ["delta", "Δ"], ["gamma", "Γ"], ["theta", "Θ"], ["vega", "Vega"]],
    secundarias: [["ultimo", "Últ."], ["teorico", "Teórico"], ["vanna", "Vanna"], ["charm", "Charm"], ["vomma", "Vomma"], ["rho", "Rho"], ["coberto", "Cob."], ["descoberto", "Desc."]],
  };

  function celula(o, k) {
    if (!o) return "";
    const v = o[k];
    if (k === "ultimo") {
      const vivo = VIVO[o.ticker];
      return vivo ? `<b class="opc-vivo" title="Ao vivo ${e(vivo.hora || "")} (fechamento anterior ${n(v)})">${n(vivo.ultimo)}</b>` : (o.negocios ? n(v) : `<span class="muted">${n(v)}</span>`);
    }
    if (k === "negocios" || k === "aberto" || k === "coberto" || k === "descoberto") return v ? qtdC(v) : '<span class="muted">0</span>';
    if (k === "iv_pct") return v == null ? "—" : `<span class="${o.iv_origem === "interpolada" ? "muted" : ""}" title="${o.iv_origem === "interpolada" ? "Sem negócio: vol. do sorriso" : "Do último negócio"}">${n(v, 1)}%</span>`;
    if (k === "teorico") return v == null ? "—" : n(v);
    if (k === "delta") return v == null ? "—" : n(v, 2);
    return sig(v);
  }

  const tk = (o) => (o ? e(o.ticker) + (o.estilo === "E" ? '<small class="opc-est" title="Europeia: só exerce no vencimento">E</small>' : '<small class="opc-est" title="Americana: pode exercer antes">A</small>') : "");

  function cadeiaHtml() {
    const cols = COLS[est.modo];
    let ls = faixa(D.linhas);
    if (est.soAtivas) ls = ls.filter((l) => [l.C, l.P].some((o) => o && (o.negocios || o.aberto)));
    const head = cols.map(([, t]) => `<th class="num">${t}</th>`);
    const linha = (l) => {
      const itmC = l.strike < D.spot, itmP = l.strike > D.spot;
      const ladoC = cols.slice().reverse().map(([k]) => `<td class="num ${itmC ? "itm" : ""}">${celula(l.C, k)}</td>`).join("");
      const ladoP = cols.map(([k]) => `<td class="num ${itmP ? "itm" : ""}">${celula(l.P, k)}</td>`).join("");
      return `<tr class="${l.strike === D.atm ? "opc-atm" : ""}">
        <td class="opc-tk ${itmC ? "itm" : ""}">${tk(l.C)}</td>${ladoC}
        <td class="opc-k num">${n(l.strike)}</td>
        ${ladoP}<td class="opc-tk ${itmP ? "itm" : ""}">${tk(l.P)}</td></tr>`;
    };
    return `<div class="card">
      <div class="card-head-row"><h3>Cadeia · ${e(D.ativo)} · vence ${dIso(D.venc)}</h3>
        <div class="opc-ctrl">
          <button class="opc-chip ${est.modo === "principais" ? "on" : ""}" data-modo="principais" title="Delta, gama, theta e vega">Gregas principais</button>
          <button class="opc-chip ${est.modo === "secundarias" ? "on" : ""}" data-modo="secundarias" title="Vanna, charm, vomma, rho e contratos cobertos">Secundárias</button>
          <select data-faixa aria-label="Faixa de strikes">${[5, 10, 15, 25, 50].map((f) => `<option value="${f}" ${f === est.faixa ? "selected" : ""}>±${f}%</option>`).join("")}</select>
          <label class="opc-lbl"><input type="checkbox" data-ativas ${est.soAtivas ? "checked" : ""}/> esconder séries paradas</label>
          <button type="button" class="pill-btn" data-vivo title="Busca o último preço das dez séries mais perto do preço atual">Atualizar preço das séries</button>
          <button type="button" class="pill-btn" data-glossario>O que é isso?</button>
        </div></div>
      <div class="table-wrap opc-tab-wrap"><table class="opc-tab">
        <thead><tr><th colspan="${cols.length + 1}" class="opc-lado pos">Calls · direito de comprar</th><th></th><th colspan="${cols.length + 1}" class="opc-lado neg">Puts · direito de vender</th></tr>
          <tr><th>Série</th>${head.slice().reverse().join("")}<th class="num">Strike</th>${head.join("")}<th>Série</th></tr></thead>
        <tbody>${ls.map(linha).join("") || `<tr><td colspan="${cols.length * 2 + 3}" class="muted">Nenhuma série nesta faixa.</td></tr>`}</tbody>
      </table></div>
      <p class="muted opc-nota">Fundo âmbar = dentro do dinheiro. E = europeia, A = americana; havendo mais de uma série no mesmo strike, aparece a de mais contratos em aberto. Vol. cinza = série sem negócio (usa o sorriso do vencimento). Δ e Γ por R$ 1 do papel · Θ e Charm por pregão · Vega, Vanna e Vomma por 1 ponto de vol. · Rho por 1 p.p. de juro.</p>
    </div>`;
  }

  function metodoHtml() {
    const m = D.metodo;
    return `<div class="card"><details><summary>Como calculamos e de onde vêm os números</summary>
      <ul class="opc-met">${Object.entries({ "Volatilidade": m.volatilidade, "Gregas": m.gregas, "Tempo e juro": m.tempo_e_juro, "GEX": m.gex, "DEX": m.dex, "Gamma flip": m.gamma_flip, "Dor máxima": m.dor_maxima, "Paredes": m.paredes })
        .map(([k, v]) => `<li><b>${k}:</b> ${e(v)}</li>`).join("")}</ul>
      <p class="muted">${e(D.fontes)} Cadeia do pregão de ${dIso(D.data_cadeia)}${D.data_posicao ? ", posição em aberto de " + dIso(D.data_posicao) : ""}. Selic ${n(D.selic_pct)}%.</p>
    </details></div>`;
  }

  function render() {
    const root = $("opc-root");
    if (!root) return;
    if (!D || !D.ok) { root.innerHTML = barraAtivos() + `<div class="card"><p class="neg">${e((D && D.erro) || (ATIVOS && ATIVOS.erro) || "Sem dados de opções.")}</p></div>`; return; }
    root.innerHTML = `<div class="card opc-controle">${barraAtivos()}${vencHtml()}</div>` + cardsHtml()
      + (D.avisos.length ? `<div class="aviso-linha">${D.avisos.map(e).join("<br>")}</div>` : "")
      + gexHtml() + cadeiaHtml() + metodoHtml();
  }

  async function precosAoVivo() {
    const perto = faixa(D.linhas).filter((l) => [l.C, l.P].some((o) => o && (o.negocios || o.aberto)))
      .sort((a, b) => Math.abs(a.strike - D.spot) - Math.abs(b.strike - D.spot)).slice(0, 10);
    const tks = perto.flatMap((l) => [l.C?.ticker, l.P?.ticker]).filter(Boolean);
    const r = await api("/api/opcoes/ao-vivo?tickers=" + encodeURIComponent(tks.join(",")));
    Object.assign(VIVO, r.cotacoes || {});
    render();
  }

  document.addEventListener("click", (ev) => {
    if (!ev.target.closest("#opc-root")) return;
    const a = ev.target.closest("[data-ativo]");
    if (a) { est.ativo = a.dataset.ativo; est.venc = null; VIVO = {}; salvar(); carregar(); return; }
    const v = ev.target.closest("[data-venc]");
    if (v) { est.venc = +v.dataset.venc; VIVO = {}; carregar(); return; }
    const m = ev.target.closest("[data-modo]");
    if (m) { est.modo = m.dataset.modo; salvar(); render(); return; }
    if (ev.target.closest("[data-glossario]")) { abrirGlossario(); return; }
    if (ev.target.closest("[data-vivo]")) { ev.target.closest("[data-vivo]").textContent = "Consultando…"; precosAoVivo(); }
  });
  document.addEventListener("change", (ev) => {
    if (!ev.target.closest("#opc-root")) return;
    if (ev.target.matches("[data-faixa]")) { est.faixa = +ev.target.value; salvar(); render(); }
    if (ev.target.matches("[data-ativas]")) { est.soAtivas = ev.target.checked; salvar(); render(); }
  });
  document.addEventListener("submit", (ev) => {
    if (!ev.target.matches("#opc-root [data-busca]")) return;
    ev.preventDefault();
    const t = ($("opc-input").value || "").trim().toUpperCase();
    if (t) { est.ativo = t; est.venc = null; VIVO = {}; salvar(); carregar(); }
  });

  // o preço do papel muda no pregão: as gregas são recalculadas a cada minuto enquanto a aba está aberta
  function ligarRelogio() {
    clearInterval(timer);
    timer = setInterval(() => { if ($("tab-opcoes")?.classList.contains("active") && !document.hidden) carregar(true); }, 60000);
  }
  ganchoAba("opcoes", () => { carregar(); ligarRelogio(); });
  if ($("tab-opcoes")?.classList.contains("active")) { carregar(); ligarRelogio(); }
})();
