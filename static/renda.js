/* A lente do investidor de dividendos: bola de neve (página do ativo), Modo Renda (início) e Pagadoras da bolsa. */
(function () {
  const reduzir = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const brl = (v, d = 2) => (v == null ? "—" : "R$ " + Number(v).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const int = (v) => (v == null ? "—" : Math.round(v).toLocaleString("pt-BR"));
  const pct = (v, d = 1) => (v == null ? "—" : Number(v).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }) + "%");
  const dataBR = (n) => { const s = String(n || ""); return s.length === 8 ? `${s.slice(6)}/${s.slice(4, 6)}/${s.slice(0, 4)}` : s.includes("-") ? s.split("-").reverse().join("/") : "—"; };
  const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const mesAno = (n) => { const s = String(n); return `${MESES[Number(s.slice(4, 6)) - 1]}/${s.slice(0, 4)}`; };
  const contar = (el, v, f) => (window.contarAte ? window.contarAte(el, v, f, 900) : (el.textContent = f(v)));
  const iso = (d) => d.toISOString().slice(0, 10);
  const anosAtras = (n) => { const d = new Date(); d.setFullYear(d.getFullYear() - n); return iso(d); };

  /* ================================================================ BOLA DE NEVE */
  const BN = { tk: null, desde: anosAtras(10), valor: 10000, aporte: 0, reinvestir: true, dados: null, pedido: 0 };
  const INICIOS = [
    ["5a", "5 anos", () => anosAtras(5)], ["10a", "10 anos", () => anosAtras(10)], ["15a", "15 anos", () => anosAtras(15)],
    ["20a", "20 anos", () => anosAtras(20)], ["2008", "No fundo de 2008", () => "2008-11-21"], ["covid", "Na Covid", () => "2020-03-23"],
    ["inicio", "Desde o início", () => "1994-07-01"],
  ];

  function montarBola(root, tk) {
    if (!root) return;
    if (BN.tk !== tk) { BN.tk = tk; BN.dados = null; }
    root.innerHTML = `
      <div class="card bn-card">
        <div class="bn-controles">
          <div class="bn-grupo"><span class="bn-rot">Começar</span>
            <div class="seg bn-inicios">${INICIOS.map(([k, t]) => `<button class="seg-btn" data-bn-ini="${k}">${t}</button>`).join("")}</div>
            <input type="date" class="bn-data" id="bn-data" value="${BN.desde}" min="1986-01-02" max="${iso(new Date())}" aria-label="Data de início">
          </div>
          <div class="bn-grupo"><label class="bn-rot" for="bn-valor">Valor inicial</label><input id="bn-valor" class="bn-num" type="number" min="1" step="100" value="${BN.valor}"></div>
          <div class="bn-grupo"><label class="bn-rot" for="bn-aporte">Aporte por mês</label><input id="bn-aporte" class="bn-num" type="number" min="0" step="50" value="${BN.aporte}"></div>
          <label class="bn-toggle"><input type="checkbox" id="bn-reinv" ${BN.reinvestir ? "checked" : ""}><span>Reinvestir os proventos</span></label>
        </div>
        <div id="bn-resultado" class="bn-resultado"><p class="muted">Rodando a simulação…</p></div>
      </div>`;
    root.querySelectorAll("[data-bn-ini]").forEach((b) => (b.onclick = () => {
      const it = INICIOS.find((x) => x[0] === b.dataset.bnIni); BN.desde = it[2](); root.querySelector("#bn-data").value = BN.desde; simular(root);
    }));
    let t = null;
    const mudou = () => { clearTimeout(t); t = setTimeout(() => {
      BN.desde = root.querySelector("#bn-data").value || BN.desde;
      BN.valor = Math.max(1, Number(root.querySelector("#bn-valor").value) || 10000);
      BN.aporte = Math.max(0, Number(root.querySelector("#bn-aporte").value) || 0);
      BN.reinvestir = root.querySelector("#bn-reinv").checked;
      simular(root);
    }, 350); };
    ["#bn-data", "#bn-valor", "#bn-aporte", "#bn-reinv"].forEach((s) => root.querySelector(s).addEventListener("input", mudou));
    if (BN.dados && BN.dados.ticker === tk) pintarBola(root, BN.dados, false); else simular(root);
  }

  async function simular(root) {
    const id = ++BN.pedido;
    const q = new URLSearchParams({ ticker: BN.tk, desde: BN.desde, valor: BN.valor, aporte: BN.aporte, reinvestir: BN.reinvestir ? "1" : "0" });
    root.querySelectorAll("[data-bn-ini]").forEach((b) => b.classList.toggle("on", INICIOS.find((x) => x[0] === b.dataset.bnIni)[2]() === BN.desde));
    try {
      const r = await (await fetch("/api/bolsa/bola-de-neve?" + q)).json();
      if (id !== BN.pedido) return;
      if (!r.ok) { root.querySelector("#bn-resultado").innerHTML = `<p class="muted">${esc(r.erro)}</p>`; return; }
      BN.dados = r;
      pintarBola(root, r, true);
    } catch (e) {
      root.querySelector("#bn-resultado").innerHTML = `<p class="muted">Não consegui simular agora.</p>`;
    }
  }

  function pintarBola(root, r, animar) {
    const el = root.querySelector("#bn-resultado");
    const c = r.comparacao || {};
    const g = c.gastando_os_proventos || {};
    const ganhoRenda = r.reinvestindo && g.renda_mensal ? r.renda_mensal / Math.max(g.renda_mensal, 0.01) : null;
    const anos = r.anos || [];
    const maxQ = Math.max(1, ...anos.map((a) => a.acoes_seu_dinheiro + a.acoes_dos_proventos));
    const maxR = Math.max(0.01, ...anos.filter((a) => !a.parcial).map((a) => a.renda_mensal));
    const n = anos.length;
    const pontos = anos.map((a, i) => (a.parcial ? null : `${((i + 0.5) / n) * 100},${100 - (a.renda_mensal / maxR) * 92}`)).filter(Boolean);
    const marcoIdx = (m) => anos.findIndex((a) => a.ano === Math.floor(m.data / 10000));
    el.innerHTML = `
      <div class="bn-hero">
        <p class="bn-frase">Começando com ${brl(BN.valor, 0)} em ${dataBR(r.desde)}${BN.aporte ? ` e ${brl(BN.aporte, 0)} por mês` : ""}, hoje você teria</p>
        <div class="bn-numeros">
          <div><b class="bn-grande" id="bn-q">0</b><span>ações ${esc(r.ticker)}</span></div>
          <div class="bn-sep">que pagam</div>
          <div><b class="bn-grande bn-renda" id="bn-r">R$ 0</b><span>por mês, hoje</span></div>
        </div>
        ${r.reinvestindo ? `<p class="bn-explica">Você comprou <b>${int(r.acoes_seu_dinheiro)}</b> com o seu dinheiro. As outras <b class="bn-dest">${int(r.acoes_dos_proventos)}</b> foram compradas pelos próprios proventos.${ganhoRenda && ganhoRenda > 1.05 ? ` Por isso a renda é <b>${ganhoRenda.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}x</b> a de quem gastou os proventos.` : ""}</p>`
          : `<p class="bn-explica">Gastando os proventos, você recebeu <b>${brl(r.recebido_total, 0)}</b> ao longo do caminho e ficou com as mesmas ${int(r.quantidade_final)} ações.</p>`}
      </div>
      <div class="bn-chart">
        <div class="bn-leitura" id="bn-leitura">Passe o mouse num ano</div>
        <div class="bn-area">
          <div class="bn-cols">${anos.map((a, i) => {
            const hs = (a.acoes_seu_dinheiro / maxQ) * 100, hp = (a.acoes_dos_proventos / maxQ) * 100;
            return `<div class="bn-col ${a.parcial ? "parcial" : ""}" data-i="${i}" style="--d:${animar && !reduzir ? i * 35 : 0}ms"><i class="bn-prov" style="height:${hp}%"></i><i class="bn-seu" style="height:${hs}%"></i></div>`;
          }).join("")}</div>
          <svg class="bn-linha" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pontos.join(" ")}" vector-effect="non-scaling-stroke"/></svg>
          ${(() => { const k = anos.map((a) => !a.parcial).lastIndexOf(true); if (k < 0) return ""; const a = anos[k];
            return `<div class="bn-rot-renda" style="left:${((k + 0.5) / n) * 100}%;top:${100 - (a.renda_mensal / maxR) * 92}%">${brl(a.renda_mensal, 0)}/mês em ${a.ano}</div>`; })()}
          ${(r.marcos || []).map((m) => { const i = marcoIdx(m); return i < 0 ? "" : `<div class="bn-marco" style="left:${((i + 0.5) / n) * 100}%"><span>${m.tipo === "devolveu" ? "Se pagou" : "Virada"}</span></div>`; }).join("")}
        </div>
        <div class="bn-eixo">${anos.map((a, i) => `<span>${n <= 16 || i % Math.ceil(n / 12) === 0 || i === n - 1 ? a.ano : ""}</span>`).join("")}</div>
        <div class="bn-legenda"><span><i class="lg-seu"></i>Ações compradas com o seu dinheiro</span><span><i class="lg-prov"></i>Ações compradas pelos proventos</span><span><i class="lg-renda"></i>Renda por mês no ano</span></div>
      </div>
      ${(r.marcos || []).length ? `<div class="bn-marcos">${r.marcos.map((m) => `<div class="bn-marco-item ${m.tipo}"><b>${m.tipo === "virada" ? m.data.toString().slice(0, 4) : mesAno(m.data)}</b><span>${esc(m.texto)}</span></div>`).join("")}</div>` : ""}
      <div class="bn-compara">
        <div class="${r.reinvestindo ? "ativo" : ""}"><span>Reinvestindo</span><b>${brl(c.reinvestindo?.renda_mensal)}<small>/mês</small></b><em>${int(c.reinvestindo?.quantidade_final)} ações · ${brl(c.reinvestindo?.patrimonio, 0)}</em></div>
        <div class="${!r.reinvestindo ? "ativo" : ""}"><span>Gastando os proventos</span><b>${brl(g.renda_mensal)}<small>/mês</small></b><em>${int(g.quantidade_final)} ações · ${brl(g.patrimonio, 0)} com o que recebeu</em></div>
        <div><span>Mesmo dinheiro no CDI</span><b>${brl(c.cdi_mesmo_dinheiro, 0)}</b><em>${c.cdi_mesmo_dinheiro && r.patrimonio ? (r.patrimonio >= c.cdi_mesmo_dinheiro ? `a ação rendeu ${brl(r.patrimonio - c.cdi_mesmo_dinheiro, 0)} a mais` : `o CDI rendeu ${brl(c.cdi_mesmo_dinheiro - r.patrimonio, 0)} a mais`) : ""}</em></div>
        <div><span>Investido, em reais de hoje</span><b>${brl(c.investido_em_reais_de_hoje, 0)}</b><em>${brl(r.investido, 0)} corrigidos pela inflação (IPCA)</em></div>
      </div>
      <div class="bn-rodape">
        <span>Recebido no caminho: <b>${brl(r.recebido_total, 0)}</b></span>
        <span>Rende sobre o que você pagou: <b>${pct(r.yield_on_cost)}</b> ao ano</span>
        <span>Troco em caixa: <b>${brl(r.caixa)}</b></span>
      </div>
      ${(r.avisos || []).map((a) => `<p class="bn-aviso">${esc(a)}</p>`).join("")}
      <p class="bn-nota">Compra só ações inteiras, como na vida real; o troco espera a próxima compra. Provento entra no dia do pagamento, JCP já com o IR retido (15% até 2025, 17,5% de 2026 em diante) e dividendo acima de R$ 50 mil no mês da mesma empresa com os 10%. Desdobramentos e bonificações conferidos contra o preço. Sem corretagem.</p>`;
    contar(el.querySelector("#bn-q"), r.quantidade_final, int);
    contar(el.querySelector("#bn-r"), r.renda_mensal, (v) => brl(v));
    const leit = el.querySelector("#bn-leitura");
    el.querySelector(".bn-cols").addEventListener("mousemove", (e) => {
      const col = e.target.closest(".bn-col"); if (!col) return;
      const a = anos[Number(col.dataset.i)];
      leit.innerHTML = `<b>${a.ano}${a.parcial ? " (até hoje)" : ""}</b> · ${int(a.acoes_seu_dinheiro + a.acoes_dos_proventos)} ações na base de hoje (${int(a.acoes_dos_proventos)} dos proventos)${a.acoes_na_epoca && Math.round(a.acoes_na_epoca) !== Math.round(a.acoes_seu_dinheiro + a.acoes_dos_proventos) ? `, eram ${int(a.acoes_na_epoca)} na época` : ""} · renda ${brl(a.renda_mensal)}/mês · recebido até aqui ${brl(a.recebido_acumulado, 0)} · patrimônio ${brl(a.patrimonio, 0)}`;
    });
    el.querySelector(".bn-cols").addEventListener("mouseleave", () => (leit.textContent = "Passe o mouse num ano"));
    if (animar && !reduzir) requestAnimationFrame(() => el.querySelector(".bn-cols").classList.add("cresce"));
    else el.querySelector(".bn-cols").classList.add("cresce", "sem-anim");
  }

  /* ================================================================ MODO RENDA (início) */
  const CHAVE_MODO = "carteirada_modo_inicio";
  const CHAVE_META = "carteirada_meta_renda";
  let RENDA = null;

  function prepararModoRenda() {
    const card = document.querySelector(".hero-card");
    if (!card || card.querySelector(".modo-inicio")) return;
    const head = card.querySelector(".hero-head");
    const seg = document.createElement("div");
    seg.className = "seg modo-inicio";
    seg.innerHTML = `<button class="seg-btn" data-modo="patrimonio">Patrimônio</button><button class="seg-btn" data-modo="renda">Renda</button>`;
    head.insertBefore(seg, head.firstChild);
    const painel = document.createElement("div");
    painel.id = "hero-renda";
    painel.className = "hero-renda";
    painel.hidden = true;
    card.appendChild(painel);
    seg.addEventListener("click", (e) => { const b = e.target.closest("[data-modo]"); if (b) aplicarModo(b.dataset.modo); });
    aplicarModo(localStorage.getItem(CHAVE_MODO) || "patrimonio");
  }

  function ladoRenda() {
    let el = document.getElementById("renda-lado");
    if (!el) {
      el = document.createElement("div");
      el.id = "renda-lado";
      el.className = "renda-lado";
      el.hidden = true;
      const dir = document.querySelector("#tab-overview .bento-right");
      dir.insertBefore(el, dir.firstChild);
    }
    return el;
  }

  function aplicarModo(modo) {
    localStorage.setItem(CHAVE_MODO, modo);
    const card = document.querySelector(".hero-card");
    card.querySelectorAll("[data-modo]").forEach((b) => b.classList.toggle("on", b.dataset.modo === modo));
    card.classList.toggle("modo-renda", modo === "renda");
    document.getElementById("hero-renda").hidden = modo !== "renda";
    // a coluna da direita acompanha: no modo Renda entram os próximos pagamentos e a meta de renda
    document.getElementById("tab-overview").classList.toggle("modo-renda", modo === "renda");
    ladoRenda().hidden = modo !== "renda";
    if (modo === "renda") carregarRenda();
  }

  async function carregarRenda() {
    const p = document.getElementById("hero-renda");
    if (!RENDA) p.innerHTML = `<p class="muted">Somando os proventos da sua carteira…</p>`;
    try {
      RENDA = await (await fetch("/api/bolsa/renda-carteira")).json();
      pintarRenda();
    } catch (e) { p.innerHTML = `<p class="muted">Não consegui calcular a renda agora.</p>`; }
  }

  function pintarRenda() {
    const r = RENDA, p = document.getElementById("hero-renda");
    if (!r || !r.ok) { p.innerHTML = `<p class="muted">${esc(r?.erro || "Sem dados")}</p>`; return; }
    const max = Math.max(0.01, ...r.meses.map((m) => m.valor));
    const meta = Number(localStorage.getItem(CHAVE_META) || 0);
    const mensal = r.renda_mensal_atual ?? r.renda_mensal;   // a carteira de hoje: suas ações × o que cada uma pagou em 12 meses
    const progresso = meta ? Math.min(100, (mensal / meta) * 100) : 0;
    const bateu = meta && mensal >= meta;
    const falta = meta && !bateu && r.dy_carteira ? ((meta - mensal) * 12) / (r.dy_carteira / 100) : null;
    p.innerHTML = `
      <div class="hr-topo">
        <div><div class="card-kicker">Renda passiva por mês</div><div class="hr-valor num" id="hr-valor">R$ 0,00</div>
          <div class="hr-sub">Rende ${pct(r.yield_on_cost, 2)} ao ano sobre o que você pagou · ${pct(r.dy_carteira, 2)} sobre o preço de hoje</div></div>
        <div class="hr-receber"><span>Nos últimos 12 meses</span><b>${brl(r.renda_12m)}</b></div>
      </div>
      <div class="hr-meses">${r.meses.map((m) => `<div class="hr-mes" title="${m.mes}: ${brl(m.valor)}"><i style="height:${(m.valor / max) * 100}%"></i><span>${MESES[Number(m.mes.slice(5)) - 1]}</span></div>`).join("")}</div>
      <div class="hr-ativos">${r.itens.slice(0, 6).map((i) => `<div class="hr-ativo" data-abrir-ativo="${esc(i.ticker)}"><b>${esc(i.ticker)}</b><span class="num">${brl(i.renda_mensal_atual ?? i.renda_mensal)}/mês</span><span class="muted">rende ${pct(i.yield_on_cost, 1)} sobre o que você pagou</span><span class="muted">${i.anos_seguidos ? `${i.anos_seguidos} anos seguidos pagando` : "sem histórico de proventos"}</span></div>`).join("")}${r.sem_dados.slice(0, Math.max(0, 6 - r.itens.length)).map((tk) => `<div class="hr-ativo sem" data-abrir-ativo="${esc(tk)}"><b>${esc(tk)}</b><span class="num">sem proventos</span><span class="muted">nenhum pagamento registrado na memória da bolsa</span></div>`).join("")}</div>
      <div class="hr-resto"><span>${r.itens.length > 6 ? `Mostrando os 6 que mais pagam, de ${r.itens.length}.` : `${r.itens.length} ${r.itens.length === 1 ? "ativo paga" : "ativos pagam"} você hoje.`}${r.sem_dados.length > Math.max(0, 6 - r.itens.length) ? ` Sem proventos registrados: ${r.sem_dados.map(esc).join(", ")}.` : ""}</span><button type="button" class="pill-btn pill-dark" data-goto="dividendos">Ver tudo em Proventos</button></div>
      <p class="hr-nota">${esc(r.nota)} A renda por mês é a da carteira de hoje: as ações que você tem × o que cada uma pagou nos últimos 12 meses. ${r.base_quantidade === "livro" ? "No total de 12 meses e no gráfico, cada provento usa quantas ações você tinha na data com (pelas suas movimentações)."
        : r.base_quantidade === "misto" ? "Ativos com movimentações registradas usam a quantidade de cada data com; os outros, a quantidade de hoje."
        : "Sem movimentações registradas: tudo calculado com a quantidade de hoje. Registre as compras com data e o valor fica exato."}</p>`;
    contar(p.querySelector("#hr-valor"), mensal, (v) => brl(v));
    const tipoNome = (x) => (x.tipo === "jcp" ? "JCP" : x.tipo === "rendimento" ? "Rendimento" : x.tipo === "amortizacao" ? "Amortização (capital)" : "Dividendo");
    const lado = ladoRenda();
    lado.innerHTML = `
      <div class="card hr-card">
        <div class="card-head-row"><div><h3>Próximos pagamentos</h3><p class="muted">${r.proximos.length ? `${brl(r.a_receber_total)} já marcados pra cair` : "Nada anunciado por enquanto"}</p></div></div>
        <div class="hr-proximos">${r.proximos.slice(0, 5).map((x) => `<div class="hr-linha" data-abrir-ativo="${esc(x.ticker)}">
            <b>${esc(x.ticker)}</b><span class="num">${brl(x.valor)}</span>
            <small>${tipoNome(x)}${x.confirmado ? "" : " · anunciado"}</small><small class="num">${dataBR(x.pagamento)}${x.pagamento_estimado ? ' <em class="hr-est" title="A fonte não informou a data de pagamento: estimada pelo prazo de costume do papel entre a data ex e o pagamento">estimada</em>' : ""}</small>
          </div>`).join("") || '<p class="muted">Quando uma empresa da sua carteira anunciar um pagamento, ele aparece aqui com a data.</p>'}</div>
      </div>
      <div class="card hr-card hr-meta">
        <div class="card-head-row"><div><h3>Viver de renda</h3><p class="muted">Quanto falta para a renda pagar o que você quer</p></div></div>
        <label class="hr-meta-in"><span>Quero receber por mês</span><input type="number" id="hr-meta" min="0" step="100" value="${meta || ""}" placeholder="5000" inputmode="numeric"></label>
        ${meta ? `<div class="hr-barra"><i style="width:${progresso}%"></i></div><p class="hr-meta-txt">Você já tem <b>${pct(progresso, 1)}</b> da meta. ${bateu ? "Meta batida." : falta ? `No rendimento atual da carteira (${pct(r.dy_carteira, 2)} ao ano), faltam <b>${brl(falta, 0)}</b> investidos.` : "A carteira ainda não tem proventos nos últimos 12 meses para medir quanto falta."}</p>` : '<p class="hr-meta-txt muted">Diga quanto quer por mês e eu mostro quanto falta investir.</p>'}
      </div>`;
    const inp = lado.querySelector("#hr-meta");
    inp.addEventListener("change", () => { localStorage.setItem(CHAVE_META, String(Math.max(0, Number(inp.value) || 0))); pintarRenda(); });
  }

  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-abrir-ativo]");
    if (a && window.AtivoPagina) window.AtivoPagina.abrir(a.dataset.abrirAtivo);
  });

  /* ================================================================ PAGADORAS DA BOLSA */
  const PG = { tipo: "todos", min: 5, dados: null, mostrar: 100, iliquidos: false };

  function secaoPagadoras() {
    let sec = document.getElementById("tab-pagadoras");
    if (sec) return sec;
    const ref = document.getElementById("tab-lobos");
    sec = document.createElement("section");
    sec.id = "tab-pagadoras";
    sec.className = "view";
    ref.parentNode.insertBefore(sec, ref);
    return sec;
  }

  async function carregarPagadoras() {
    const sec = secaoPagadoras();
    sec.innerHTML = `
      <div class="card pg-card">
        <div class="card-head-row"><div><h3>As pagadoras da bolsa inteira</h3>
          <p class="muted pg-sub">Ordenadas por anos seguidos pagando proventos, depois por menos cortes e maior dividend yield. Dados de todas as ações e FIIs vivos, na base de ações de hoje.</p></div>
          <div class="card-acoes"><label class="busca-campo busca-larga"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg><input id="pg-busca" type="search" placeholder="Código ou nome da empresa" autocomplete="off" aria-label="Procurar uma pagadora" value="${esc(PG.busca || "")}"></label></div></div>
        <div class="pg-filtros">
          <div class="seg">${[["todos", "Todos"], ["acao", "Ações"], ["fii", "FIIs"]].map(([k, t]) => `<button class="seg-btn ${PG.tipo === k ? "on" : ""}" data-pg-tipo="${k}">${t}</button>`).join("")}</div>
          <div class="seg">${[1, 5, 10, 15, 20].map((n) => `<button class="seg-btn ${PG.min === n ? "on" : ""}" data-pg-min="${n}">${n}+ anos</button>`).join("")}</div>
        </div>
        <div id="pg-tabela"><p class="muted">Ordenando a bolsa…</p></div>
      </div>`;
    sec.querySelector("#pg-busca").oninput = (ev) => { PG.busca = ev.target.value; pintarPagadoras(); };
    sec.querySelectorAll("[data-pg-tipo]").forEach((b) => (b.onclick = () => { PG.tipo = b.dataset.pgTipo; PG.mostrar = 100; carregarPagadoras(); }));
    sec.querySelectorAll("[data-pg-min]").forEach((b) => (b.onclick = () => { PG.min = Number(b.dataset.pgMin); PG.mostrar = 100; carregarPagadoras(); }));
    PG.voltas = 0;
    await buscarPagadoras();
  }

  // Busca o ranking e, enquanto o servidor estiver montando ou refazendo a conta, pergunta de novo sozinho
  // (sem redesenhar o cabeçalho: o que você digitou na busca fica onde está).
  async function buscarPagadoras() {
    clearTimeout(PG.timer);
    const el = document.getElementById("pg-tabela");
    if (!el) return;
    try {
      PG.dados = await (await fetch(`/api/bolsa/ranking-renda?tipo=${PG.tipo}&min_anos=${PG.min}&limite=1000&todos_liquidez=${PG.iliquidos ? 1 : 0}`)).json();
    } catch (e) { el.innerHTML = '<p class="muted">Não consegui montar o ranking agora.</p>'; return; }
    // só redesenha se a lista mudou: quem está folheando as páginas não volta para a primeira à toa
    const assinatura = PG.dados.preparando ? "preparando" : JSON.stringify([PG.tipo, PG.min, PG.iliquidos, (PG.dados.itens || []).map((x) => [x.ticker, x.anos_seguidos, x.dy_12m])]);
    if (assinatura !== PG.assinatura || !el.querySelector("table, .pg-preparando")) {
      PG.assinatura = assinatura;
      if (PG.dados.preparando) el.innerHTML = '<p class="muted pg-preparando">Montando o ranking pela primeira vez: leva perto de um minuto e aparece aqui sozinho. Os proventos ainda estão chegando, então a lista cresce nos próximos minutos.</p>';
      else pintarPagadoras();
    }
    const naTela = () => document.getElementById("tab-pagadoras")?.classList.contains("active");
    if ((PG.dados.preparando || PG.dados.atualizando) && PG.voltas < 40) {
      PG.voltas++;
      PG.timer = setTimeout(() => { if (naTela() && !document.hidden) buscarPagadoras(); }, PG.dados.preparando ? 5000 : 30000);
    }
  }

  function pintarPagadoras() {
    const el = document.getElementById("pg-tabela");
    const d = PG.dados;
    if (!d || !d.ok) { el.innerHTML = '<p class="muted">Sem dados ainda: os proventos estão sendo coletados.</p>'; return; }
    const alvo = String(PG.busca || "").trim().toUpperCase();
    const posicao = new Map(d.itens.map((x, i) => [x.ticker, i + 1]));   // a colocação no ranking não muda quando se filtra
    const itens = alvo ? d.itens.filter((x) => String(x.ticker).toUpperCase().includes(alvo) || String(x.nome || "").toUpperCase().includes(alvo)) : d.itens;
    el.innerHTML = `
      <div class="pg-topo"><p class="pg-total">${alvo ? `${int(itens.length)} de ${int(d.total)} para "${esc(PG.busca.trim())}"` : `${int(d.total)} ativos com ${PG.min}+ anos seguidos pagando`}${d.atualizando ? ' <span class="muted">· lista sendo atualizada, novos ativos entram sozinhos</span>' : ""}</p>
        ${d.pouco_negociados ? `<label class="bn-toggle pg-liq"><input type="checkbox" id="pg-iliq" ${PG.iliquidos ? "checked" : ""}><span>Mostrar também os ${int(d.pouco_negociados)} pouco negociados</span></label>` : ""}</div>
      <div class="tabela-wrap table-wrap" data-paginar="25"><table class="pg-tab">
        <thead><tr><th>#</th><th>Ativo</th><th class="num">Anos seguidos</th><th class="num">DY 12m</th><th class="num">DY médio 5a</th><th class="num">Proventos 5a</th><th class="num">Cortes em 10a</th><th class="num">Preço</th></tr></thead>
        <tbody>${itens.map((x, i) => `<tr data-abrir-ativo="${esc(x.ticker)}">
          <td class="num muted">${posicao.get(x.ticker) || i + 1}</td>
          <td><b>${esc(x.ticker)}</b> <span class="muted">${esc(x.nome || "")}</span>${x.tipo === "fii" ? ' <span class="pg-fii">FII</span>' : ""}</td>
          <td class="num"><b>${x.anos_seguidos}</b> <span class="muted">desde ${x.desde || "—"}</span>${x.registro_desde && x.desde === x.registro_desde ? '<span class="pg-reg" title="A sequência começa onde começa o registro: pode ser maior">+</span>' : ""}${x.valores_desde && x.desde && x.desde < x.valores_desde ? `<span class="pg-marca" title="De ${x.desde} a ${x.valores_desde - 1} a B3 marcou data ex de provento todo ano; o valor só está registrado a partir de ${x.valores_desde}">B3</span>` : ""}</td>
          <td class="num">${pct(x.dy_12m)}${x.suspeito ? '<span class="pg-alerta" title="DY fora do comum: pode ser provento extraordinário, devolução de capital ou erro da fonte. Confira na página do ativo.">!</span>' : ""}${x.liquido === false ? '<span class="pg-iliq-tag" title="Negocia pouco: o preço (e o DY) pode não querer dizer nada">pouco negociado</span>' : ""}</td><td class="num">${pct(x.dy_medio_5a)}</td>
          <td class="num ${x.cagr_5a == null ? "" : x.cagr_5a >= 0 ? "up" : "down"}">${x.cagr_5a == null ? "—" : (x.cagr_5a >= 0 ? "+" : "") + pct(x.cagr_5a) + " a.a."}</td>
          <td class="num ${x.cortes_10a ? "down" : ""}">${x.cortes_10a ?? "—"}</td>
          <td class="num">${brl(x.preco)}</td></tr>`).join("")}</tbody>
      </table></div>

      <p class="pg-nota">"B3": parte dos anos foi contada pela marca de data ex que a própria B3 põe no papel (prova de que houve provento, desde 1986), antes de o valor estar registrado. "+": a sequência começa onde começa o registro, então pode ser ainda maior. Corte = ano com proventos 25% menores que o anterior. Amortização (devolução de capital) não conta como provento. Por padrão só aparece quem negociou em 30 dos últimos 60 pregões, com R$ 20 mil por dia em média. Empresas que trocaram de ticker (ITAU4 → ITUB4) contam a história inteira.</p>`;
    const il = el.querySelector("#pg-iliq");
    if (il) il.onchange = () => { PG.iliquidos = il.checked; PG.mostrar = 100; carregarPagadoras(); };
    const mais = el.querySelector("#pg-mais");
    if (mais) mais.onclick = () => { PG.mostrar += 100; pintarPagadoras(); };
    window.ligarRecolherPaginar?.(el);
  }

  /* ================================================================ ligações */
  function iniciar() {
    prepararModoRenda();
    if (typeof ganchoAba === "function") {
      ganchoAba("pagadoras", carregarPagadoras);
      ganchoAba("overview", () => { if (localStorage.getItem(CHAVE_MODO) === "renda") carregarRenda(); });
    }
    secaoPagadoras();
  }
  window.BolaDeNeve = { montar: montarBola };
  window.ModoRenda = {
    aplicar: aplicarModo,
    // atualização ao vivo: só recalcula se o modo renda estiver na tela
    recarregar: () => { if (localStorage.getItem(CHAVE_MODO) === "renda" && !document.getElementById("hero-renda").hidden) carregarRenda(); },
  };
  window.Pagadoras = { recarregar: () => { if (document.getElementById("tab-pagadoras")?.classList.contains("active")) carregarPagadoras(); } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar); else iniciar();
})();
