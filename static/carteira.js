/* Carteira avançada: resumo, destaques, posições por classe com a nota dos Lobos, % ideal e "comprar?",
   rentabilidade mês a mês × CDI, patrimônio aplicado × ganho e aportes. Dados: /api/carteira/avancada */
(function () {
  const $ = (id) => document.getElementById(id);
  const e = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const n = (v, d = 2) => (v == null || isNaN(v) ? "—" : Number(v).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const brl = (v) => (v == null ? "—" : "R$ " + n(v));
  const pct = (v, d = 2) => (v == null ? "—" : (v > 0 ? "+" : "") + n(v, d) + "%");
  const cls = (v) => (v == null ? "" : v > 0 ? "pos" : v < 0 ? "neg" : "");
  const qtd = (v) => (v == null ? "—" : Number(v).toLocaleString("pt-BR", { maximumFractionDigits: 8 }));
  const mesBR = (m) => { const [a, b] = m.split("-"); return ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][+b - 1] + "/" + a.slice(2); };
  const dataBR = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}/${d.slice(0, 4)}` : "—");

  let D = null, carregando = false;
  const abertas = new Set();   // toda classe começa fechada; abre quem o investidor clicar

  async function carregar() {
    const box = $("cart-avancada");
    if (!box || carregando) return;
    carregando = true;
    if (!D) box.innerHTML = '<div class="card"><p class="muted">Montando a carteira avançada…</p></div>';
    try {
      D = await (await fetch("/api/carteira/avancada", { cache: "no-store" })).json();
      render();
    } catch (err) {
      box.innerHTML = `<div class="card"><p class="neg">Não deu para montar a carteira avançada (${e(err.message)}).</p></div>`;
    } finally {
      carregando = false;
    }
  }

  function notaHtml(p) {
    const l = p.lobos;
    if (!l) return '<span class="muted" title="Os Lobos analisam ações e fundos listados">—</span>';
    if (!l.calculadas) return '<span class="muted" title="Sem dados suficientes para nenhuma lente">s/ dado</span>';
    const tip = l.criterios.map((c) => `${c.aprova ? "✓" : "✗"} ${c.lente}: ${c.regra} (${c.valor})`).join("\n");
    const frac = l.aprovam / l.calculadas;
    const nivel = frac >= 0.67 ? "ca-nota-alta" : frac >= 0.34 ? "ca-nota-media" : "ca-nota-baixa";
    return `<button class="ca-nota ${nivel}" data-lobos="${e(p.ticker)}" title="${e(tip)}">${l.aprovam}/${l.calculadas}</button>`;
  }

  function comprarHtml(p) {
    if (p.ideal_pct == null) return '<span class="muted">—</span>';
    const c = p.comprar;
    return c.sim
      ? `<span class="tag tag-ok" title="Faltam ${n(c.falta_pct)} p.p. para o ideal">Sim · ${brl(c.falta_rs)}</span>`
      : `<span class="tag" title="${c.falta_pct < 0 ? "Acima do ideal em " + n(-c.falta_pct) + " p.p." : "No ideal"}">Não</span>`;
  }

  function precoHtml(p) {
    if (p.classe === "renda_fixa") {
      const mm = p.rf_mercado;
      // Tesouro: o saldo é o preço de resgate de hoje; a curva é o que ele paga se você levar até o vencimento
      const mercado = !mm ? ""
        : mm.valor_mercado != null
          ? `<div class="ca-sub rf-mm" title="${e(`${mm.titulo} · ${n(mm.titulos, 4)} títulos × ${brl(mm.pu_venda)} (preço de resgate de ${dataBR(mm.data_preco)}). Valor bruto, antes do IR e da taxa da B3. Fonte: ${mm.fonte}`)}">a mercado ${brl(mm.valor_mercado)}${mm.taxa_mercado_aa != null ? ` <span class="muted">· taxa de hoje ${/IPCA/.test(mm.titulo) ? "IPCA + " : /Selic/.test(mm.titulo) ? "Selic + " : ""}${n(mm.taxa_mercado_aa)}%</span>` : ""}</div>
             <div class="ca-sub muted">na curva ${brl(p.rf_curva)} <span class="${cls(mm.valor_mercado - p.rf_curva)}">(${mm.valor_mercado >= p.rf_curva ? "+" : "−"}${brl(Math.abs(mm.valor_mercado - p.rf_curva))})</span></div>`
          : `<div class="ca-sub muted" title="${e(mm.motivo || "")}">a mercado: ${e(mm.motivo || "indisponível")}</div>`;
      return `${e(p.indexador || "PRE")}${p.taxa_estimada_aa ? ` <span class="muted">~${n(p.taxa_estimada_aa)}% a.a.</span>` : ""}`
        + (p.duration != null ? `<div class="ca-sub muted">dur. ${n(p.duration)} a · ${e(p.status_rf || "")}</div>` : "") + mercado;
    }
    const api = p.preco_api != null ? `<div class="ca-sub muted" title="Preço da sua API configurada">${e(p.fonte_api || "Sua API")}: ${brl(p.preco_api)}</div>` : "";
    return brl(p.preco) + (p.horario_preco ? `<div class="ca-sub muted">${e(String(p.horario_preco).slice(11, 16) || p.horario_preco)}</div>` : "") + api;
  }

  function tabelaClasse(c) {
    return `<div class="table-wrap"><table class="ca-tab">
      <thead><tr><th>Ativo</th><th class="num">Qtd</th><th class="num">Preço médio</th><th class="num">Preço</th><th class="num">Dia</th>
        <th class="num">Resultado</th><th class="num">Saldo</th><th class="num" title="Lentes dos Lobos que aprovam ÷ lentes calculadas">Lobos</th>
        <th class="num">% carteira</th><th class="num" title="A fatia ideal da classe dividida por igual entre os ativos dela">% ideal</th><th>Comprar?</th><th></th></tr></thead>
      <tbody>${c.posicoes.map((p) => `<tr${p.id != null ? ` class="ca-editavel" data-lancar="" data-id="${e(p.id)}" title="${p.classe === "renda_fixa" ? "Aplicar mais ou resgatar" : "Lançar compra ou venda de " + e(p.ticker)}"` : ""}>
        <td><button class="link-btn ca-tk" data-abrir="${e(p.ticker)}">${e(p.ticker)}</button>${p.exemplo ? ' <span class="tag">exemplo</span>' : ""}
          <div class="muted ca-sub">${e(p.setor || p.nome || "")}</div></td>
        <td class="num">${qtd(p.quantidade)}</td>
        <td class="num">${brl(p.preco_medio)}</td>
        <td class="num" title="${e((p.fonte_preco || "") + (p.horario_preco ? " · " + p.horario_preco : ""))}">${precoHtml(p)}</td>
        <td class="num ${cls(p.variacao_dia_pct)}">${pct(p.variacao_dia_pct)}</td>
        <td class="num ${cls(p.resultado_pct)}">${pct(p.resultado_pct)}<div class="ca-sub ${cls(p.resultado_rs)}">${brl(p.resultado_rs)}</div></td>
        <td class="num">${brl(p.valor)}</td>
        <td class="num">${notaHtml(p)}</td>
        <td class="num">${n(p.peso_pct)}%</td>
        <td class="num">${p.ideal_pct == null ? '<span class="muted">—</span>' : n(p.ideal_pct, 1) + "%"}</td>
        <td>${comprarHtml(p)}</td>
        <td class="num ca-acoes">${p.id != null ? (p.classe === "renda_fixa"
          ? `<button type="button" class="pill-btn sm" data-lancar="aporte" data-id="${e(p.id)}">Aplicar</button><button type="button" class="pill-btn sm" data-lancar="resgate" data-id="${e(p.id)}">Resgatar</button>`
          : `<button type="button" class="pill-btn sm" data-lancar="compra" data-id="${e(p.id)}">Comprar</button><button type="button" class="pill-btn sm" data-lancar="venda" data-id="${e(p.id)}">Vender</button>`) : ""}</td>
      </tr>`).join("")}</tbody></table></div>`;
  }

  function classesHtml() {
    return `<div class="ca-classes">` + D.classes.map((c) => {
      const aberta = abertas.has(c.classe);
      return `<div class="ca-classe${aberta ? " aberta" : ""}">
        <button class="ca-classe-topo" data-classe="${e(c.classe)}" aria-expanded="${aberta}">
          <strong class="ca-classe-nome">${e(c.rotulo)}</strong>
          <span><small>Ativos</small><b class="num">${c.ativos}</b></span>
          <span><small>Valor</small><b class="num">${brl(c.valor)}</b></span>
          <span><small>Resultado</small><b class="num ${cls(c.resultado_pct)}">${pct(c.resultado_pct)}</b></span>
          <span><small>% carteira / ideal</small><b class="num">${n(c.peso_pct, 1)}% / ${c.ideal_pct != null ? n(c.ideal_pct, 1) + "%" : "—"}</b></span>
          <i class="ca-seta">${aberta ? "▴" : "▾"}</i>
        </button>
        ${aberta ? tabelaClasse(c) : ""}
      </div>`;
    }).join("") + `</div>`;
  }

  /* Carteira ideal: uma barra por classe. Barra cheia = quanto você tem; marca = quanto quer ter. */
  const EXEMPLOS_IDEAL = [
    ["Mais conservadora", { renda_fixa: 70, acao_br: 15, fii: 10, exterior: 5, cripto: 0 }],
    ["Equilibrada", { renda_fixa: 40, acao_br: 30, fii: 15, exterior: 15, cripto: 0 }],
    ["Mais arrojada", { renda_fixa: 15, acao_br: 45, fii: 15, exterior: 20, cripto: 5 }],
  ];
  const ROTULOS = { acao_br: "Ações", fii: "FIIs e Fiagros", etf: "ETFs", exterior: "Exterior (BDR e ações lá de fora)", cripto: "Cripto", renda_fixa: "Renda fixa" };
  const ORDEM = ["acao_br", "fii", "etf", "exterior", "cripto", "renda_fixa"];

  function idealHtml() {
    const al = D.alocacao || [];
    const definido = al.some((a) => a.ideal_pct != null);
    const teto = Math.max(10, ...al.map((a) => Math.max(a.atual_pct || 0, a.ideal_pct || 0)));
    const linhas = al.map((a) => {
      const falta = a.falta_rs;
      const acao = a.ideal_pct == null ? '<span class="muted">sem meta</span>'
        : Math.abs(a.falta_pct) <= 0.5 ? '<span class="ci-ok">no ideal</span>'
        : falta > 0 ? `<span class="ci-comprar">comprar ${brl(falta)}</span>` : `<span class="ci-acima">${brl(-falta)} acima</span>`;
      return `<div class="ci-linha">
        <span class="ci-nome"><b>${e(a.rotulo)}</b><small>${a.ativos} ${a.ativos === 1 ? "ativo" : "ativos"} · ${brl(a.valor)}</small></span>
        <span class="ci-trilho"><i class="ci-atual" style="width:${(a.atual_pct / teto) * 100}%"></i>${a.ideal_pct != null ? `<i class="ci-marca" style="left:${(a.ideal_pct / teto) * 100}%"></i>` : ""}</span>
        <span class="ci-num num"><b>${n(a.atual_pct, 1)}%</b><small>${a.ideal_pct != null ? "ideal " + n(a.ideal_pct, 1) + "%" : "ideal —"}</small></span>
        <span class="ci-acao num">${acao}</span>
      </div>`; }).join("");
    const soma = D.destaques.soma_ideal_pct;
    return `<div class="card ca-ideal-card">
      <div class="card-head-row"><div><h3>Carteira ideal</h3>
        <p class="muted">${definido ? `Você define a fatia de cada classe; a fatia de cada ativo sai sozinha, dividida por igual dentro da classe.${soma != null && Math.abs(soma - 100) > 0.5 ? ` A soma está em ${n(soma, 1)}%: falta fechar 100%.` : ""}` : "Diga quanto quer ter em ações, FIIs, ETFs, exterior, cripto e renda fixa. O Carteirada divide por ativo e mostra o que comprar para chegar lá."}</p></div>
        <div class="card-acoes"><button type="button" class="pill-btn ${definido ? "pill-dark" : "pill-orange"}" data-definir-ideal>${definido ? "Ajustar carteira ideal" : "Definir carteira ideal"}</button></div></div>
      <div class="ci-legenda"><span><i class="ci-atual"></i>Quanto você tem</span><span><i class="ci-marca"></i>Quanto quer ter</span></div>
      ${(D.avisos_ideal || []).map((a) => `<p class="ci-aviso">${e(a)}</p>`).join("")}
      <div class="ci-lista">${linhas}</div>
      ${definido ? "" : `<div class="ci-exemplos"><span>Exemplos de divisão para servir de ponto de partida (não são recomendação):</span>
        ${EXEMPLOS_IDEAL.map(([nome], i) => `<button type="button" class="pill-btn pill-dark" data-definir-ideal="${i}">${nome}</button>`).join("")}</div>`}
    </div>`;
  }

  function abrirIdeal(exemplo) {
    const atual = Object.fromEntries((D.alocacao || []).map((a) => [a.classe, a]));
    const base = exemplo != null ? EXEMPLOS_IDEAL[exemplo][1] : (D.ideal_por_classe || {});
    const campos = ORDEM.map((cl) => `<label class="fld fld-wide ci-campo"><span>${ROTULOS[cl]} <em>hoje ${n(atual[cl]?.atual_pct || 0, 1)}%</em></span>
        <input name="${cl}" type="number" min="0" max="100" step="0.5" inputmode="decimal" placeholder="0" value="${base[cl] != null && base[cl] !== 0 ? base[cl] : ""}"><b>%</b></label>`).join("")
      + `<div class="ci-soma" id="ci-soma"></div>`;
    window.abrirGaveta({
      titulo: "Carteira ideal",
      ajuda: "Quanto do patrimônio você quer em cada classe. A soma precisa fechar em 100%. O ideal de cada ativo é a fatia da classe dividida por igual entre os ativos dela.",
      campos, enviar: "Salvar carteira ideal",
      aoAbrir: (d, form) => {
        const pinta = () => {
          const soma = ORDEM.reduce((t, cl) => t + (Number(form[cl].value) || 0), 0);
          const el = d.querySelector("#ci-soma");
          el.className = "ci-soma " + (Math.abs(soma - 100) < 0.01 ? "ok" : soma > 100 ? "passou" : "");
          el.innerHTML = `<span>Soma</span><b class="num">${n(soma, 1)}%</b><small>${Math.abs(soma - 100) < 0.01 ? "fechou" : soma > 100 ? `passou ${n(soma - 100, 1)} pontos` : soma === 0 ? "em branco apaga a carteira ideal" : `faltam ${n(100 - soma, 1)} pontos`}</small><i style="width:${Math.min(100, soma)}%"></i>`;
        };
        form.addEventListener("input", pinta); pinta();
      },
      aoEnviar: async (v, d) => {
        const soma = ORDEM.reduce((t, cl) => t + (Number(v[cl]) || 0), 0);
        if (soma !== 0 && Math.abs(soma - 100) > 0.01) { d.erro(`A soma está em ${n(soma, 1)}%. Ajuste até fechar 100%.`); return false; }
        const r = await (await fetch("/api/carteira/ideal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ classes: v }) })).json();
        if (!r.ok) { d.erro(r.erro || "Não deu para salvar."); return false; }
        window.toast?.(soma ? "Carteira ideal salva." : "Carteira ideal apagada.", "ok");
        carregar();
      },
    });
  }

  /* A posição não se edita: ela muda por compra ou venda lançada. Cada lançamento entra no livro,
     recalcula o preço médio (ou apura o resultado da venda) e o histórico fica inteiro. */
  const hojeISO = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
  const post = async (url, corpo) => (await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) })).json();
  const num = (v) => Number(String(v ?? "").replace(/\./g, (m, i, t) => (t.includes(",") ? "" : m)).replace(",", ".")) || 0;
  const alternador = (opcoes, ativo) => `<div class="lc-tipo" role="group">${opcoes.map(([v, t]) => `<button type="button" data-lc="${v}" class="${v === ativo ? "active" : ""}" aria-pressed="${v === ativo}">${t}</button>`).join("")}</div>`;

  /* Papéis digitados sem dizer desde quando a pessoa os tem. Sem a data, proventos e imposto não sabem o que ela
     tinha em cada data-com. O card aparece em Proventos e em Imposto; o botão abre a gaveta com uma data por papel. */
  const FaltamDatas = {
    itens: [],
    async carregar() {
      try { const r = await (await fetch("/api/carteira/sem-data", { cache: "no-store" })).json(); this.itens = r.ok ? r.itens : []; } catch (_) { this.itens = []; }
      return this.itens;
    },
    cardHtml(frase) {
      const it = this.itens;
      if (!it.length) return "";
      return `<div class="card fd-card"><div class="card-head-row"><div><h3>${it.length === 1 ? "Falta a data de 1 papel" : `Faltam as datas de ${it.length} papéis`}</h3>
          <p class="muted">${frase}</p></div>
          <div class="card-acoes"><button type="button" class="pill-btn pill-orange" data-fd-abrir>Informar as datas</button></div></div>
        <div class="fd-papeis">${it.map((x) => `<span>${e(x.ticker)}</span>`).join("")}</div></div>`;
    },
    abrir(aoSalvar) {
      const it = this.itens, hoje = hojeISO();
      if (!it.length) return;
      window.abrirGaveta({
        titulo: "Desde quando você tem",
        ajuda: "Diga a data da compra de cada papel. Dali em diante os proventos e o imposto contam a posição. Se você comprou em várias datas, use a primeira, ou importe o extrato da B3 em Compras e vendas para a conta ficar exata.",
        campos: it.map((x) => `<label class="fd-linha"><span><b>${e(x.ticker)}</b><small>${qtd(x.quantidade)} ${x.quantidade === 1 ? "unidade" : "unidades"} a ${brl(x.preco_medio)}</small></span>
          <input type="date" name="d_${e(x.ticker)}" max="${hoje}"></label>`).join(""),
        enviar: "Salvar datas",
        aoEnviar: async (v, dlg) => {
          const datas = {};
          Object.entries(v).forEach(([k, val]) => { if (k.startsWith("d_") && val) datas[k.slice(2)] = val; });
          if (!Object.keys(datas).length) { dlg.erro("Informe a data de pelo menos um papel."); return false; }
          const r = await post("/api/carteira/datas", { datas });
          if (!r.feitos?.length) { dlg.erro((r.erros || []).join(" ") || "Não deu para salvar."); return false; }
          this.itens = r.faltam || [];
          window.toast?.(`${r.feitos.length === 1 ? "Data de " + r.feitos[0] + " salva" : "Datas de " + r.feitos.length + " papéis salvas"}. Proventos e imposto já contam ${r.feitos.length === 1 ? "esse papel" : "esses papéis"}.`, "ok");
          [...(r.avisos || []), ...(r.erros || [])].forEach((a) => window.toast?.(a, "info", 12000));
          carregar(); carregarEstado?.();
          aoSalvar?.(r);
        },
      });
    },
  };
  window.FaltamDatas = FaltamDatas;

  function removerDaCarteira(d, p) {
    const rem = d.querySelector("[data-ce-remover]");
    if (!rem) return;
    rem.addEventListener("click", async () => {   // apaga dado: pede um segundo clique, sem popup
      if (!rem.dataset.confirma) { rem.dataset.confirma = "1"; rem.textContent = `Clique de novo para tirar ${p.ticker}`; rem.classList.add("perigo"); return; }
      await fetch("/api/ativos/" + p.id, { method: "DELETE" });
      d.close();
      window.toast?.(`${p.ticker} saiu da carteira. O histórico continua em Compras e vendas.`, "ok");
      carregar(); carregarEstado();
    });
  }

  async function abrirLancamento(id, tipoInicial) {
    const p = D.classes.flatMap((c) => c.posicoes).find((x) => String(x.id) === String(id));
    if (!p) return;
    if (p.classe === "renda_fixa") return abrirRendaFixa(p, tipoInicial || "aporte");
    let S = { carteira: { quantidade: p.quantidade, preco_medio: p.preco_medio, desde: "" }, precisa_inicial: false, movimentacoes: [] };
    try { const r = await (await fetch("/api/carteira/lancamentos?ticker=" + encodeURIComponent(p.ticker), { cache: "no-store" })).json(); if (r.ok) S = r; } catch (_) {}
    let tipo = tipoInicial === "venda" ? "venda" : "compra";
    const q0 = Number(S.carteira.quantidade) || 0, pm0 = Number(S.carteira.preco_medio) || 0, hoje = hojeISO();
    const historico = () => S.movimentacoes.length
      ? `<ul class="lc-linhas">${S.movimentacoes.map((m) => `<li><span class="num">${dataBR(m.data)}</span><span class="mov-tipo ${m.tipo === "venda" ? "venda" : m.tipo === "compra" ? "compra" : ""}">${e(m.tipo)}</span>
          <span class="num lc-q">${qtd(m.quantidade)} × ${brl(m.preco_unitario)}${m.instituicao ? `<small>${e(m.instituicao)}</small>` : ""}${m.observacao && !/^posição inicial/.test(m.observacao) ? `<small>${e(m.observacao)}</small>` : ""}</span>
          <button type="button" class="link-btn mov-apagar" data-lc-apagar="${m.id}">apagar</button>${/^posição inicial/.test(m.observacao || "") ? `<small class="lc-nota">${e(m.observacao)}</small>` : ""}</li>`).join("")}</ul>`
      : `<p class="muted lc-vazio">Nenhum lançamento ainda. As ${qtd(q0)} que já estão na carteira entram no histórico como posição inicial junto com o primeiro lançamento.</p>`;
    const campos = `<input type="hidden" name="ticker" value="${e(p.ticker)}"><input type="hidden" name="tipo" value="${tipo}">
      ${alternador([["compra", "Comprei"], ["venda", "Vendi"]], tipo)}
      <label class="fld"><span>Quantidade</span><input name="quantidade" type="number" step="any" min="0" inputmode="decimal" required placeholder="100"></label>
      <label class="fld"><span>Preço por unidade, em R$</span><input name="preco" type="number" step="any" min="0" inputmode="decimal" required value="${p.preco != null ? Number(p.preco).toFixed(2) : ""}"></label>
      <label class="fld"><span>Data da operação</span><input name="data" type="date" required max="${hoje}" value="${hoje}"></label>
      <label class="fld"><span>Corretora</span><input name="corretora" list="lc-corretoras" autocomplete="off" placeholder="Onde você operou" value="${e((S.corretoras || [])[0] || "")}"><datalist id="lc-corretoras">${(S.corretoras || []).map((c) => `<option value="${e(c)}">`).join("")}</datalist></label>
      <label class="fld fld-wide"><span>Custos da nota, em R$ (opcional)</span><input name="custos" type="text" inputmode="decimal" autocomplete="off" placeholder="corretagem + emolumentos + liquidação: reduzem o imposto"></label>
      ${S.precisa_inicial ? `<label class="fld fld-wide"><span>Desde quando você tem as ${qtd(q0)} que já estão na carteira</span><input name="desde" type="date" max="${hoje}" value="${e(S.carteira.desde || hoje)}"></label>` : ""}
      <div class="lc-conta" id="lc-conta"></div>
      <div class="lc-hist"><strong>Histórico de ${e(p.ticker)}</strong><div id="lc-hist">${historico()}</div></div>`;
    const d = window.abrirGaveta({
      titulo: p.ticker,
      ajuda: `${p.nome && p.nome !== p.ticker ? p.nome + ". " : ""}Lance o que você comprou ou vendeu. O preço médio se ajusta sozinho e nada do histórico se perde.`,
      campos, enviar: "Lançar compra",
      extra: `<button type="button" class="pill-btn ce-remover" data-ce-remover>Tirar da carteira</button>`,
      aoAbrir: (dlg, form) => {
        const pinta = () => {
          const q = num(form.quantidade.value), px = num(form.preco.value), venda = tipo === "venda";
          const q1 = venda ? q0 - q : q0 + q;
          const pm1 = venda ? pm0 : (q0 + q > 0 ? (q0 * pm0 + q * px) / (q0 + q) : 0);
          const passou = venda && q > q0 + 1e-9;
          const res = venda && q > 0 && px > 0 ? (px - pm0) * q : null;
          dlg.querySelector("#lc-conta").innerHTML = `
            <div><small>Hoje</small><b class="num">${qtd(q0)}</b><span class="num">preço médio ${brl(pm0)}</span></div>
            <i aria-hidden="true">→</i>
            <div class="${passou ? "lc-erro" : ""}"><small>Depois</small><b class="num">${passou ? "—" : qtd(Math.max(0, q1))}</b><span class="num">${passou ? `você tem ${qtd(q0)}` : q1 <= 1e-9 && venda && q > 0 ? "sai da carteira" : "preço médio " + brl(pm1)}</span></div>
            ${venda ? `<p class="lc-res"><span>Resultado desta venda</span><b class="num ${cls(res)}">${res == null || passou ? "—" : (res > 0 ? "+" : "") + brl(res)}</b></p>` : `<p class="lc-res"><span>Total da compra</span><b class="num">${q > 0 && px > 0 ? brl(q * px) : "—"}</b></p>`}`;
          form.querySelector('button[type="submit"]').textContent = venda ? "Lançar venda" : "Lançar compra";
        };
        dlg.addEventListener("click", async (ev) => {
          const b = ev.target.closest("[data-lc]");
          if (b) { tipo = b.dataset.lc; form.tipo.value = tipo; dlg.querySelectorAll("[data-lc]").forEach((x) => { x.classList.toggle("active", x === b); x.setAttribute("aria-pressed", x === b); }); pinta(); return; }
          const ap = ev.target.closest("[data-lc-apagar]");
          if (!ap) return;
          if (!ap.dataset.confirma) { ap.dataset.confirma = "1"; ap.textContent = "apagar mesmo?"; ap.classList.add("perigo"); return; }
          await fetch("/api/movimentacoes/" + ap.dataset.lcApagar, { method: "DELETE" });
          dlg.close(); window.toast?.("Lançamento apagado. A posição foi refeita pelo histórico.", "ok");
          carregar(); carregarEstado();
        });
        form.addEventListener("input", pinta); pinta();
      },
      aoEnviar: async (v, dlg) => {
        const r = await post("/api/carteira/lancar", v);
        if (!r.ok) { dlg.erro(r.erro || "Não deu para lançar."); return false; }
        const pos = r.posicao || {};
        window.toast?.(r.tipo === "venda"
          ? `Venda de ${p.ticker} lançada. Resultado: ${(r.resultado > 0 ? "+" : "") + brl(r.resultado)}.${pos.zerou ? " A posição zerou e saiu da carteira." : ""}`
          : `Compra de ${p.ticker} lançada. Agora são ${qtd(pos.quantidade)} a preço médio ${brl(pos.preco_medio)}.`, "ok");
        carregar(); carregarEstado();
      },
    });
    removerDaCarteira(d, p);
  }

  function abrirRendaFixa(p, tipoInicial) {
    let tipo = ["aporte", "resgate", "dados"].includes(tipoInicial) ? tipoInicial : "aporte";
    const aplicado = (Number(p.quantidade) || 1) * (Number(p.preco_medio) || 0), hoje = hojeISO();
    const campos = `<input type="hidden" name="id" value="${e(p.id)}"><input type="hidden" name="tipo" value="${tipo}">
      ${alternador([["aporte", "Apliquei mais"], ["resgate", "Resgatei"], ["dados", "Dados do título"]], tipo)}
      <label class="fld" data-rf="mov"><span>Valor, em R$</span><input name="valor" type="number" step="any" min="0" inputmode="decimal" placeholder="1.000,00"></label>
      <label class="fld" data-rf="mov"><span>Data</span><input name="data" type="date" max="${hoje}" value="${hoje}"></label>
      <div class="lc-conta" id="lc-conta" data-rf="mov"></div>
      <label class="fld fld-wide" data-rf="dados"><span>Indexador</span><select name="indexador">${[["", "Não informar"], ["SELIC", "Selic"], ["CDI", "% do CDI"], ["IPCA", "IPCA +"], ["PRE", "Prefixado"]].map(([v, t]) => `<option value="${v}" ${String(p.indexador || "").toUpperCase() === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label class="fld fld-wide" data-rf="dados"><span>Taxa ao ano (6,5 ou 110 para % do CDI)</span><input name="taxa_anual" type="number" step="any" inputmode="decimal" value="${p.taxa_anual ?? ""}"></label>
      <label class="fld" data-rf="dados"><span>Data da aplicação</span><input name="data_aplicacao" type="date" value="${e(p.data_aplicacao || "")}"></label>
      <label class="fld" data-rf="dados"><span>Vencimento</span><input name="data_vencimento" type="date" value="${e(p.data_vencimento || "")}"></label>`;
    const d = window.abrirGaveta({
      titulo: p.ticker,
      ajuda: `${p.nome && p.nome !== p.ticker ? p.nome + ". " : ""}Lance o que você aplicou a mais ou resgatou. O valor aplicado se ajusta e o lançamento fica no histórico.`,
      campos, enviar: "Lançar aplicação",
      extra: `<button type="button" class="pill-btn ce-remover" data-ce-remover>Tirar da carteira</button>`,
      aoAbrir: (dlg, form) => {
        const pinta = () => {
          dlg.querySelectorAll("[data-rf]").forEach((x) => { x.hidden = (x.dataset.rf === "dados") !== (tipo === "dados"); });
          const v = num(form.valor.value), depois = tipo === "resgate" ? aplicado - v : aplicado + v, passou = depois < -0.005;
          dlg.querySelector("#lc-conta").innerHTML = `
            <div><small>Aplicado hoje</small><b class="num">${brl(aplicado)}</b><span class="num">vale ${brl(p.valor)}</span></div>
            <i aria-hidden="true">→</i>
            <div class="${passou ? "lc-erro" : ""}"><small>Depois</small><b class="num">${passou ? "—" : brl(Math.max(0, depois))}</b><span class="num">${passou ? "maior que o aplicado" : depois <= 0.005 && v > 0 ? "sai da carteira" : "valor aplicado"}</span></div>`;
          form.querySelector('button[type="submit"]').textContent = tipo === "dados" ? "Salvar dados" : tipo === "resgate" ? "Lançar resgate" : "Lançar aplicação";
        };
        dlg.addEventListener("click", (ev) => {
          const b = ev.target.closest("[data-lc]");
          if (!b) return;
          tipo = b.dataset.lc; form.tipo.value = tipo;
          dlg.querySelectorAll("[data-lc]").forEach((x) => { x.classList.toggle("active", x === b); x.setAttribute("aria-pressed", x === b); });
          pinta();
        });
        form.addEventListener("input", pinta); pinta();
      },
      aoEnviar: async (v, dlg) => {
        if (v.tipo === "dados") {
          const r = await post("/api/ativos/editar", { id: v.id, quantidade: p.quantidade, preco_medio: p.preco_medio, indexador: v.indexador, taxa_anual: v.taxa_anual, data_aplicacao: v.data_aplicacao, data_vencimento: v.data_vencimento });
          if (!r.ok) { dlg.erro(r.erro || "Não deu para salvar."); return false; }
          window.toast?.(`Dados de ${p.ticker} salvos.`, "ok");
        } else {
          const r = await post("/api/carteira/renda-fixa/movimentar", v);
          if (!r.ok) { dlg.erro(r.erro || "Não deu para lançar."); return false; }
          window.toast?.(r.zerou ? `${p.ticker} resgatado por inteiro e fora da carteira.` : `${v.tipo === "resgate" ? "Resgate" : "Aplicação"} lançada. Aplicado agora: ${brl(r.aplicado)}.`, "ok");
        }
        carregar(); carregarEstado();
      },
    });
    removerDaCarteira(d, p);
  }

  /* Gráfico de linhas simples em SVG: acumulado da carteira × CDI, mês a mês. */
  function linhasSvg(ms) {
    const W = 760, H = 230, pl = 46, pr = 12, pt = 14, pb = 26;
    const serie = (k) => ms.map((m) => (m[k] == null ? null : Number(m[k])));
    const a = serie("acumulado_pct"), c = serie("cdi_acumulado_pct");
    const vals = [...a, ...c, 0].filter((v) => v != null);
    if (ms.length < 2 || vals.length < 3) return '<p class="muted ca-vazio">Poucos meses medidos para desenhar a curva. Ela aparece sozinha conforme os meses fecham.</p>';
    let lo = Math.min(...vals), hi = Math.max(...vals);
    if (hi - lo < 1) { hi += 1; lo -= 1; }
    const x = (i) => pl + (i * (W - pl - pr)) / (ms.length - 1);
    const y = (v) => pt + ((hi - v) * (H - pt - pb)) / (hi - lo);
    const path = (arr) => arr.map((v, i) => (v == null ? null : `${x(i).toFixed(1)},${y(v).toFixed(1)}`)).filter(Boolean).join(" ");
    const ticks = [];
    const passo = Math.pow(10, Math.floor(Math.log10((hi - lo) / 3 || 1)));
    for (let t = Math.ceil(lo / passo) * passo; t <= hi; t += passo * Math.ceil((hi - lo) / passo / 4)) ticks.push(t);
    const cada = Math.max(1, Math.ceil(ms.length / 8));
    const ultimo = ms.length - 1;
    return `<svg class="ca-linhas" viewBox="0 0 ${W} ${H}" role="img" aria-label="Rentabilidade acumulada da carteira comparada ao CDI">
      ${ticks.map((t) => `<line x1="${pl}" x2="${W - pr}" y1="${y(t)}" y2="${y(t)}" class="ca-grade${Math.abs(t) < 1e-9 ? " zero" : ""}"/><text x="${pl - 6}" y="${y(t) + 4}" text-anchor="end" class="ca-eixo">${n(t, passo < 1 ? 1 : 0)}%</text>`).join("")}
      ${ms.map((m, i) => (i % cada === 0 || i === ultimo ? `<text x="${x(i)}" y="${H - 6}" text-anchor="middle" class="ca-eixo">${mesBR(m.mes)}</text>` : "")).join("")}
      <polyline points="${path(c)}" class="ca-l-cdi"/>
      <polyline points="${path(a)}" class="ca-l-cart"/>
      ${a[ultimo] != null ? `<circle cx="${x(ultimo)}" cy="${y(a[ultimo])}" r="4" class="ca-p-cart"/>` : ""}
    </svg>`;
  }
  /* Aportes: barra para cima = compras, para baixo = vendas. */
  function aportesSvg(ap) {
    if (!ap.length) return '<p class="muted ca-vazio">Nenhum aporte registrado ainda.</p>';
    const W = 760, H = 170, pl = 46, pr = 12, pt = 10, pb = 24;
    const mx = Math.max(1, ...ap.map((a) => Math.max(a.compras || 0, a.vendas || 0)));
    const meio = pt + (H - pt - pb) / 2;
    const esc_ = (v) => (v / mx) * ((H - pt - pb) / 2);
    const bw = Math.max(3, Math.min(26, ((W - pl - pr) / ap.length) * 0.62));
    const x = (i) => pl + ((i + 0.5) * (W - pl - pr)) / ap.length;
    const cada = Math.max(1, Math.ceil(ap.length / 8));
    return `<svg class="ca-aportes" viewBox="0 0 ${W} ${H}" role="img" aria-label="Compras e vendas por mês">
      <line x1="${pl}" x2="${W - pr}" y1="${meio}" y2="${meio}" class="ca-grade zero"/>
      <text x="${pl - 6}" y="${pt + 8}" text-anchor="end" class="ca-eixo">${brl(mx).replace(",00", "")}</text>
      ${ap.map((a, i) => `<g><title>${mesBR(a.mes)}: compras ${brl(a.compras)} · vendas ${brl(a.vendas)}</title>
        <rect x="${x(i) - bw / 2}" y="${meio - esc_(a.compras || 0)}" width="${bw}" height="${esc_(a.compras || 0)}" rx="3" class="ca-b-compra"/>
        <rect x="${x(i) - bw / 2}" y="${meio}" width="${bw}" height="${esc_(a.vendas || 0)}" rx="3" class="ca-b-venda"/></g>
        ${i % cada === 0 ? `<text x="${x(i)}" y="${H - 6}" text-anchor="middle" class="ca-eixo">${mesBR(a.mes)}</text>` : ""}`).join("")}
    </svg>`;
  }

  function rentHtml() {
    const h = D.historico || {};
    const crono = (h.meses || []).slice();
    const ms = crono.slice().reverse();
    const maxV = Math.max(1, ...ms.map((m) => m.patrimonio || 0));
    const linhas = ms.map((m) => `<tr>
      <td>${mesBR(m.mes)}${m.parcial ? ' <span class="muted">(parcial)</span>' : ""}</td>
      <td class="num ${cls(m.rentabilidade_pct)}">${m.rentabilidade_pct == null ? '<span class="muted">sem medição</span>' : pct(m.rentabilidade_pct)}</td>
      ${h.com_proventos ? `<td class="num ${cls(m.rentabilidade_preco_pct)}">${pct(m.rentabilidade_preco_pct)}</td>` : ""}
      <td class="num">${m.cdi_pct == null ? "—" : pct(m.cdi_pct)}</td>
      <td class="num ${cls(m.acumulado_pct)}">${pct(m.acumulado_pct)}</td>
      <td class="num">${pct(m.cdi_acumulado_pct)}</td>
      <td class="num">${brl(m.patrimonio)}</td>
      <td><div class="ca-barra" title="Aplicado ${brl(m.aplicado)} · ganho ${brl(m.ganho)}">
        <i class="ca-aplicado" style="width:${(Math.min(m.aplicado, m.patrimonio) / maxV) * 100}%"></i>
        <i class="${m.ganho >= 0 ? "ca-ganho" : "ca-perda"}" style="width:${(Math.abs(m.ganho) / maxV) * 100}%"></i></div></td>
    </tr>`).join("");
    const apCrono = (h.aportes || []).slice();
    const ap = apCrono.slice().reverse();
    const ult = crono[crono.length - 1] || {};
    const totC = apCrono.reduce((s, a) => s + (a.compras || 0), 0), totV = apCrono.reduce((s, a) => s + (a.vendas || 0), 0);
    return `<div class="ca-graf-grid">
      <div class="card">
        <div class="ca-graf-cab"><h3>Rentabilidade × CDI</h3>
          <span class="muted">${h.medindo_desde ? "medindo desde " + dataBR(h.medindo_desde) : "registro desde " + dataBR(h.desde)}${/livro/.test(h.fonte_aportes || "") && D.classes.some((c) => c.posicoes.some((p) => p.exemplo)) ? " · pelo seu extrato da B3, não pela carteira de exemplo" : ""}</span></div>
        <div class="ca-graf-num"><span><i class="ca-leg-l cart"></i>Carteira <b class="num ${cls(ult.acumulado_pct)}">${pct(ult.acumulado_pct)}</b></span>
          <span><i class="ca-leg-l cdi"></i>CDI <b class="num">${pct(ult.cdi_acumulado_pct)}</b></span></div>
        ${linhasSvg(crono)}
        ${h.aviso ? `<p class="muted ca-aviso">${e(h.aviso)}</p>` : ""}
        <details class="ca-metodo"><summary>Ver mês a mês</summary>
          <div class="table-wrap" data-paginar="12"><table class="ca-tab">
            <thead><tr><th>Mês</th><th class="num">Carteira${h.com_proventos ? " (com proventos)" : ""}</th>${h.com_proventos ? '<th class="num">Só preço</th>' : ""}<th class="num">CDI</th><th class="num">Acumulado</th><th class="num">CDI acum.</th>
              <th class="num">Patrimônio</th><th>Aplicado <span class="ca-leg ca-aplicado"></span> × ganho <span class="ca-leg ca-ganho"></span></th></tr></thead>
            <tbody>${linhas || '<tr><td colspan="8" class="muted">Ainda sem meses registrados.</td></tr>'}</tbody></table></div>
          <p class="muted">${e(h.metodo || "")}</p>
        </details>
      </div>
      <div class="card">
        <div class="ca-graf-cab"><h3>Aportes por mês</h3><span class="muted">${e(h.fonte_aportes || "")}</span></div>
        <div class="ca-graf-num"><span><i class="ca-leg-l compra"></i>Compras <b class="num">${brl(totC)}</b></span>
          <span><i class="ca-leg-l venda"></i>Vendas <b class="num">${brl(totV)}</b></span></div>
        ${aportesSvg(apCrono)}
        ${ap.length ? `<details class="ca-metodo"><summary>Ver tabela</summary><div class="table-wrap" data-paginar="12"><table class="ca-tab"><thead><tr><th>Mês</th><th class="num">Compras</th><th class="num">Vendas</th><th class="num">Líquido</th></tr></thead>
          <tbody>${ap.map((a) => `<tr><td>${mesBR(a.mes)}</td><td class="num pos">${brl(a.compras)}</td><td class="num neg">${brl(a.vendas)}</td><td class="num">${brl(a.compras - a.vendas)}</td></tr>`).join("")}</tbody></table></div></details>` : ""}
      </div>
    </div>`;
  }

  function render() {
    const box = $("cart-avancada");
    if (!box || !D) return;
    // posições ainda de exemplo + histórico vindo do extrato importado: os dois números medem carteiras diferentes, então o rótulo diz qual é qual
    const misturado = /livro/.test((D.historico || {}).fonte_aportes || "") && (D.classes || []).some((c) => (c.posicoes || []).some((p) => p.exemplo));
    // os cards de alocação e risco são do HTML fixo (app.js desenha dentro deles): guarda antes de redesenhar
    const estoque = document.getElementById("cart-graficos");
    ["card-alocacao", "card-risco"].forEach((id) => { const c = document.getElementById(id); if (c && box.contains(c) && estoque) estoque.appendChild(c); });
    if (!D.ok) { box.innerHTML = `<div class="card"><p class="neg">${e(D.erro || "Erro")}</p></div>`; return; }
    const r = D.resumo, d = D.destaques;
    const lucroPct = d.total ? Math.round((d.no_lucro / d.total) * 100) : 0;
    const kpi = (rot, val, sub, c = "") => `<div class="card ca-card"><small>${rot}</small><strong class="num ${c}">${val}</strong><span class="muted">${sub}</span></div>`;
    const totalAtivos = D.classes.reduce((t, c) => t + c.ativos, 0);
    const comprar = (D.alocacao || []).filter((a) => a.falta_rs != null && a.falta_pct > 0.5);
    // ordem da tela: números do topo, destaques, as posições (o que a pessoa veio ver), carteira ideal, histórico e, por último, risco
    box.innerHTML = `
      <div class="ca-topo">
        <div class="ca-col">
          ${kpi("Patrimônio", brl(r.patrimonio), "aplicado " + brl(r.investido))}
          ${kpi("Ganho de capital", brl(r.ganho_capital), `<span class="${cls(r.ganho_capital_pct)}">${pct(r.ganho_capital_pct)}</span> sobre o aplicado`, cls(r.ganho_capital))}
        </div>
        <div id="ca-aloc-slot" class="ca-centro"></div>
        <div class="ca-col">
          ${kpi("Proventos em 12 meses", brl(r.proventos_12m), `${brl(r.renda_mensal_media)} por mês · a receber ${brl(r.a_receber)}`)}
          ${kpi(misturado ? "Rentabilidade do seu extrato × CDI" : "Rentabilidade × CDI", r.rentabilidade_acumulada_pct == null ? "—" : pct(r.rentabilidade_acumulada_pct), r.cdi_acumulado_pct == null ? "medindo a partir de hoje" : "CDI " + pct(r.cdi_acumulado_pct) + (misturado ? " · conta pelas compras e vendas do extrato, não pela carteira de exemplo" : " no mesmo período"), cls(r.rentabilidade_acumulada_pct))}
        </div>
      </div>
      <div class="ca-tres">
        <div class="card ca-card"><small>Melhor posição</small><strong class="num pos">${d.melhor ? e(d.melhor.ticker) + " " + pct(d.melhor.resultado_pct) : "—"}</strong>
          <span class="muted">pior: <b class="${cls(d.pior?.resultado_pct)}">${d.pior ? e(d.pior.ticker) + " " + pct(d.pior.resultado_pct) : "—"}</b></span></div>
        <div class="card ca-card"><small>Posições no lucro</small><strong class="num">${d.no_lucro} de ${d.total}</strong>
          <div class="ca-lucro"><i style="width:${lucroPct}%"></i></div></div>
        <div class="card ca-card"><small>Comprar para chegar no ideal</small>
          <strong class="num">${d.soma_ideal_pct == null ? "—" : comprar.length ? brl(comprar.reduce((t, a) => t + a.falta_rs, 0)) : "Tudo no ideal"}</strong>
          <span class="muted">${d.soma_ideal_pct == null ? "Defina a carteira ideal por classe, logo abaixo das posições." : comprar.length ? "em " + comprar.map((a) => a.rotulo).join(", ") : "Nenhuma classe abaixo da meta."}</span></div>
      </div>
      <div class="card ca-pos">
        <div class="card-head-row"><div><h3>Suas posições</h3>
          <p class="muted">${totalAtivos} ${totalAtivos === 1 ? "ativo" : "ativos"} em ${D.classes.length} ${D.classes.length === 1 ? "classe" : "classes"}. Clique na classe para abrir. A posição muda por compra ou venda lançada, e o histórico fica guardado.</p></div>
          <div class="card-acoes"><button type="button" class="pill-btn pill-orange" data-add-ativo>Adicionar ativo</button></div></div>
        ${classesHtml()}
        <p class="muted ca-regra">${e(D.regra_nota)}</p>
      </div>
      ${idealHtml()}
      ${rentHtml()}
      <div id="ca-risco-slot"></div>`;
    const aloc = document.getElementById("card-alocacao"), risco = document.getElementById("card-risco");
    if (aloc) document.getElementById("ca-aloc-slot")?.appendChild(aloc);
    // a rosca fica ao lado do cartão "Patrimônio": os dois mostram o mesmo retrato (antes cada um vinha de uma
    // leitura diferente e, com preço andando, apareciam dois patrimônios na mesma tela)
    PATRIMONIO_NA_TELA = r.patrimonio;
    const gt = document.getElementById("gauge-total");
    if (gt && r.patrimonio != null) gt.textContent = brl(r.patrimonio);
    if (risco) document.getElementById("ca-risco-slot")?.appendChild(risco);
    if (window.ligarRecolherPaginar) window.ligarRecolherPaginar(box);
  }

  document.addEventListener("click", async (ev) => {
    const del = ev.target.closest("[data-del-pos]");
    if (del && del.closest("#cart-avancada")) {
      await fetch("/api/ativos/" + del.dataset.delPos, { method: "DELETE" });
      carregar(); carregarEstado();
      return;
    }
    if (ev.target.closest("[data-add-ativo]")) { window.abrirCadastroAtivo?.(); return; }
    const di = ev.target.closest("[data-definir-ideal]");
    if (di && di.closest("#cart-avancada")) { abrirIdeal(di.dataset.definirIdeal === "" ? null : Number(di.dataset.definirIdeal)); return; }
    const t = ev.target.closest("[data-classe]");
    if (t && t.closest("#cart-avancada")) {
      const c = t.dataset.classe;
      abertas.has(c) ? abertas.delete(c) : abertas.add(c);
      // a classe clicada fica parada na tela: o que abre e fecha é a tabela embaixo dela
      const antes = t.getBoundingClientRect().top;
      render();
      const depois = document.querySelector(`#cart-avancada [data-classe="${CSS.escape(c)}"]`);
      if (depois) window.scrollBy(0, depois.getBoundingClientRect().top - antes);
      return;
    }
    const lb = ev.target.closest("[data-lobos]");
    if (lb && lb.closest("#cart-avancada") && window.AtivoPagina) { window.AtivoPagina.abrir(lb.dataset.lobos, "lobos"); return; }
    const ab = ev.target.closest("[data-abrir]");
    if (ab && ab.closest("#cart-avancada") && window.AtivoPagina) { window.AtivoPagina.abrir(ab.dataset.abrir); return; }
    const ed = ev.target.closest("[data-lancar]");
    if (ed && ed.closest("#cart-avancada") && !window.getSelection().toString()) abrirLancamento(ed.dataset.id, ed.dataset.lancar || "");
  });
  ganchoAba("carteira", carregar);
  let PATRIMONIO_NA_TELA = null;
  window.CarteiraAvancada = {
    patrimonio: () => PATRIMONIO_NA_TELA,
    recarregar: () => { if (document.getElementById("tab-carteira")?.classList.contains("active")) carregar(); },
  };
  if (document.getElementById("tab-carteira")?.classList.contains("active")) carregar();
})();
