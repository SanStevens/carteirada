/* Imposto do investidor: apuração mês a mês com DARF (código 6015) e os dados da declaração anual.
   Dados: /api/imposto/apuracao e /api/imposto/declaracao (livro do extrato da B3 + memória da bolsa). */
(function () {
  const $ = (id) => document.getElementById(id);
  const e = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const n = (v, d = 2) => (v == null || isNaN(v) ? "—" : Number(v).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const brl = (v) => (v == null ? "—" : "R$ " + n(v));
  const cls = (v) => (v == null ? "" : v > 0 ? "pos" : v < 0 ? "neg" : "");
  const mesBR = (m) => ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][+m.slice(5, 7) - 1] + "/" + m.slice(0, 4);
  const dataBR = (d) => (d ? d.slice(8, 10) + "/" + d.slice(5, 7) + "/" + d.slice(0, 4) : "—");
  let ANO = null, AP = null, DEC = null, ABA = "meses", DARF = null;

  async function carregar() {
    const root = $("ir-root");
    if (!root) return;
    if (!AP) root.innerHTML = '<div class="card"><p class="muted">Apurando pelo seu livro de movimentações…</p></div>';
    AP = await (await fetch("/api/imposto/apuracao" + (ANO ? "?ano=" + ANO : ""), { cache: "no-store" })).json();
    if (AP.ok && !AP.vazio) {
      ANO = AP.ano;
      DEC = await (await fetch("/api/imposto/declaracao?ano=" + ANO, { cache: "no-store" })).json();
    } else if (AP.ok) {   // sem bolsa, mas com renda fixa cadastrada: a declaração ainda tem Bens e Direitos
      const h = new Date();
      ANO = ANO || (h.getMonth() < 5 ? h.getFullYear() - 1 : h.getFullYear());
      DEC = await (await fetch("/api/imposto/declaracao?ano=" + ANO, { cache: "no-store" })).json();
    }
    await window.FaltamDatas?.carregar();
    render();
  }

  function catCel(c) {
    if (!c || !c.resultado) return '<td class="num muted">—</td>';
    return `<td class="num" title="Prejuízo anterior ${brl(c.prejuizo_anterior)} · compensado ${brl(c.compensado)} · base ${brl(c.base)} · a compensar ${brl(c.prejuizo_a_compensar)}">
      <span class="${cls(c.resultado)}">${brl(c.resultado)}</span>${c.compensado ? `<div class="ir-sub">abateu ${brl(c.compensado)} de prejuízo</div>` : ""}</td>`;
  }

  function darfCel(m) {
    if (m.darf) {
      const d = m.darf;
      return `<td><button class="ir-darf ${d.vencido ? "vencido" : ""}" data-darf="${e(m.mes)}" title="Clique para ver os campos do DARF">
        <b>${brl(d.atraso ? d.atraso.total : d.valor)}</b><small>${d.vencido ? "venceu" : "vence"} ${dataBR(d.vencimento)}${d.atraso ? " · com multa e juros" : ""}</small></button></td>`;
    }
    if (m.acumulado_para_proximo) return `<td class="muted" title="DARF abaixo de R$ 10 não se paga: soma com o próximo">guardado ${brl(m.acumulado_para_proximo)}</td>`;
    return '<td class="muted">Nada a pagar</td>';
  }

  function statusMes(m) {
    const cs = m.categorias;
    if (m.darf) return ["darf", "DARF"];
    if (m.incompleto) return ["inc", "incompleto"];
    if (m.ir_bruto) return ["ir", "IR guardado"];
    if (cs.comum.resultado < 0 || cs.fii.resultado < 0 || cs.day_trade.resultado < 0) return ["prej", "prejuízo"];
    if (m.ganho_isento_acoes + m.ganho_isento_fi_infra > 0) return ["isento", "isento"];
    if (m.vendas_total) return ["venda", "vendeu"];
    return ["vazio", "sem venda"];
  }

  function faixaHtml() {
    return `<div class="ir-faixa">${AP.meses.map((m) => {
      const [k, t] = statusMes(m);
      return `<button class="ir-mes ${k}" ${m.vendas_total || m.incompleto ? `data-ops="${e(m.mes)}"` : "disabled"} title="${mesBR(m.mes)}: ${t}">
        <span>${mesBR(m.mes).slice(0, 3)}</span><b>${t}</b></button>`;
    }).join("")}</div>`;
  }

  function mesesHtml() {
    const linhas = AP.meses.filter((m) => m.vendas_total || m.incompleto || m.darf);
    const quietos = AP.meses.filter((m) => !(m.vendas_total || m.incompleto || m.darf)).map((m) => mesBR(m.mes).slice(0, 3));
    const fim = AP.meses[AP.meses.length - 1];
    const pz = AP.resumo.prejuizo_a_compensar;
    return `<div class="card"><p class="ir-ajuda">Cada quadrinho é um mês. Clique num mês com venda para ver as operações; clique no valor do DARF para ver os campos da guia.</p>
      ${faixaHtml()}
      ${darfHtml()}
      ${!linhas.length ? `<p class="muted ir-centro">Nenhuma venda em ${ANO}: sem imposto a apurar no ano.</p>` : `
      <div class="table-wrap"><table class="ir-tab">
        <thead><tr><th>Mês</th><th class="num">Vendas de ações</th><th class="num">Comuns (15%)</th><th class="num">Day trade (20%)</th>
          <th class="num">FII e Fiagro (20%)</th><th class="num">Isento</th><th class="num">IR do mês</th><th class="num">IRRF abatido</th><th>DARF 6015</th></tr></thead>
        <tbody>${linhas.map((m) => `<tr>
          <td><button class="link-btn" data-ops="${e(m.mes)}">${mesBR(m.mes)} ▾</button>${m.incompleto ? `<div class="ir-sub neg" title="Vendas sem a compra ou sem o preço no livro ficam fora do imposto até serem corrigidas">incompleto: ${m.vendas_sem_custo ? `${brl(m.vendas_sem_custo)} vendidos sem custo` : "venda sem preço"}</div>` : ""}</td>
          <td class="num">${m.vendas_acoes_swing ? brl(m.vendas_acoes_swing) : '<span class="muted">—</span>'}${m.vendas_acoes_swing ? `<div class="ir-sub ${m.isento_20k ? "pos" : ""}">${m.isento_20k ? "até R$ 20 mil: isento" : "acima de R$ 20 mil"}</div>` : ""}</td>
          ${catCel(m.categorias.comum)}${catCel(m.categorias.day_trade)}${catCel(m.categorias.fii)}
          <td class="num pos">${m.ganho_isento_acoes + m.ganho_isento_fi_infra ? brl(m.ganho_isento_acoes + m.ganho_isento_fi_infra) : '<span class="muted">—</span>'}</td>
          <td class="num">${m.ir_bruto ? brl(m.ir_bruto) : '<span class="muted">—</span>'}</td>
          <td class="num">${m.irrf.abatido ? brl(m.irrf.abatido) : '<span class="muted">—</span>'}</td>
          ${darfCel(m)}
        </tr>
        <tr class="ir-ops hidden" data-ops-de="${e(m.mes)}"><td colspan="9">${opsHtml(m)}</td></tr>`).join("")}</tbody>
        <tfoot><tr><td><b>Fim de ${ANO}</b></td><td></td>
          <td class="num">${pz.comum ? `<span class="neg">${brl(pz.comum)}</span><div class="ir-sub">prejuízo que abate lucro futuro</div>` : '<span class="muted">—</span>'}</td>
          <td class="num">${pz.day_trade ? `<span class="neg">${brl(pz.day_trade)}</span><div class="ir-sub">prejuízo que abate lucro futuro</div>` : '<span class="muted">—</span>'}</td>
          <td class="num">${pz.fii ? `<span class="neg">${brl(pz.fii)}</span><div class="ir-sub">prejuízo que abate lucro futuro</div>` : '<span class="muted">—</span>'}</td>
          <td class="num pos">${AP.resumo.ganho_isento ? brl(AP.resumo.ganho_isento) : ""}</td><td></td><td></td>
          <td class="muted">${fim.acumulado_para_proximo ? `${brl(fim.acumulado_para_proximo)} guardado (abaixo de R$ 10)` : ""}</td></tr></tfoot></table></div>`}
      ${quietos.length && linhas.length ? `<p class="ir-sub ir-centro">Sem venda em ${quietos.join(", ")}: nada a apurar nesses meses, os saldos só passam adiante.</p>` : ""}
    </div>`;
  }

  function opsHtml(m) {
    return `<table class="ir-tab ir-mini"><thead><tr><th>Data</th><th>Papel</th><th>Tipo</th><th class="num">Qtd</th><th class="num">Venda</th><th class="num">Custo médio</th><th class="num">Resultado</th></tr></thead>
      <tbody>${m.operacoes.map((o) => `<tr><td>${dataBR(o.data)}</td><td>${e(o.ticker)}</td><td>${o.day_trade ? "day trade" : o.abertura_lancador ? "opção · lançamento" : o.vencida ? "opção · venceu sem exercício" : o.evento_opcao ? "opção · recompra" : e(o.tipo)}${o.isencao_20k && !o.day_trade ? " · isenção 20 mil" : ""}</td>
        <td class="num">${n(o.quantidade, o.quantidade % 1 ? 4 : 0)}</td><td class="num">${brl(o.valor_venda)}</td><td class="num">${o.sem_custo ? '<span class="neg">falta a compra</span>' : o.sem_preco ? '<span class="neg">falta o preço</span>' : brl(o.custo)}</td><td class="num ${cls(o.resultado)}">${o.sem_custo || o.sem_preco ? '<span class="muted">fora do cálculo</span>' : brl(o.resultado)}</td></tr>`).join("")}</tbody></table>`;
  }

  function darfHtml() {
    const m = DARF && AP.meses.find((x) => x.mes === DARF);
    if (!m || !m.darf) return "";
    const d = m.darf;
    const campos = [["02 · Período de apuração", dataBR(d.periodo_apuracao)], ["03 · CPF", "o seu"], ["04 · Código da receita", d.codigo],
      ["06 · Data de vencimento", dataBR(d.vencimento)], ["07 · Valor do principal", n(d.valor)],
      ...(d.atraso ? [["08 · Valor da multa", n(d.atraso.multa)], ["09 · Valor dos juros", n(d.atraso.juros)], ["10 · Valor total", n(d.atraso.total)]] : [["10 · Valor total", n(d.valor)]])];
    return `<div class="ficha ir-darf-painel"><div class="ficha-cab"><strong>DARF de ${mesBR(m.mes)}</strong><button type="button" class="ficha-x" data-fechar-darf aria-label="Fechar">×</button></div>
      <div class="ir-darf-campos">${campos.map(([k, v]) => `<div><span>${k}</span><b class="num">${e(v)}</b><button class="link-btn" data-copiar="${e(v)}">copiar</button></div>`).join("")}</div>
      ${d.inclui_meses_anteriores ? `<p class="muted">Inclui ${brl(d.inclui_meses_anteriores)} de meses anteriores que ficaram abaixo de R$ 10.</p>` : ""}
      ${d.atraso ? `<p class="neg">Venceu há ${d.atraso.dias} dia${d.atraso.dias === 1 ? "" : "s"}. Pagando hoje (${dataBR(d.atraso.pagando_em)}): multa de ${n(d.atraso.multa_pct)}% (0,33% ao dia, até 20%) e juros de ${n(d.atraso.juros_pct)}% (Selic dos meses de atraso + 1% no mês do pagamento)${d.atraso.juros_estimado ? ", com a Selic do último mês publicado repetida nos meses que o Banco Central ainda não divulgou" : ""}. Pague no mesmo dia: os valores mudam a cada dia. O Sicalc da Receita confere a conta.</p>` : ""}
      <p class="muted">Gere e pague pelo Sicalc Web da Receita Federal ou pelo app da Receita, com estes campos. Composição: IR ${brl(m.ir_bruto)} − IRRF ${brl(m.irrf.abatido)}${d.inclui_meses_anteriores ? " + acumulado " + brl(d.inclui_meses_anteriores) : ""}.</p></div>`;
  }

  function bensTabela(lista, ano) {
    return `<div class="table-wrap"><table class="ir-tab ir-bens"><thead><tr><th>Papel</th><th>Grupo · código</th><th>CNPJ</th><th>Discriminação</th><th class="num">31/12/${ano - 1}</th><th class="num">31/12/${ano}</th><th></th></tr></thead>
      <tbody>${lista.map((b) => `<tr><td class="ir-nowrap"><b>${e(b.ticker)}</b></td><td>${b.grupo ? `<b class="num">${b.grupo} · ${b.codigo}</b>` : '<span class="neg">conferir</span>'}<div class="ir-sub">${e(b.grupo ? b.codigo_nome : "confira grupo e código no programa da Receita")}</div></td>
        <td class="num ir-nowrap">${e(b.cnpj || "—")}</td><td class="ir-disc">${e(b.discriminacao)}</td><td class="num">${brl(b.situacao_anterior)}</td><td class="num"><b>${brl(b.situacao_atual)}</b></td>
        <td><button class="link-btn" data-copiar="${e(b.discriminacao)}">copiar</button></td></tr>`).join("")}</tbody></table></div>`;
  }

  function declaracaoHtml() {
    if (!DEC || !DEC.ok || DEC.vazio) return "";
    const ri = DEC.rendimentos_isentos, te = DEC.tributacao_exclusiva;
    const ativos = DEC.bens_e_direitos.filter((b) => b.situacao_atual > 0);
    const zerados = DEC.bens_e_direitos.filter((b) => !(b.situacao_atual > 0) && b.situacao_anterior > 0);
    const linha = (rot, v, sub) => `<div class="ir-linha"><span>${rot}${sub ? `<small>${sub}</small>` : ""}</span><b class="num">${brl(v)}</b></div>`;
    return `<div class="card"><p class="ir-ajuda">É o que você copia para o programa da Receita em ${DEC.ano + 1}, ficha por ficha. Confira com o informe de rendimentos da corretora antes de enviar.</p>
      <h4 class="ir-h4">Bens e Direitos · em carteira em 31/12/${DEC.ano} <span class="muted">(${ativos.length}, pelo custo de compra)</span></h4>
      ${ativos.length ? bensTabela(ativos, DEC.ano) : '<p class="muted">Nenhuma posição no fim do ano.</p>'}
      ${zerados.length ? `<h4 class="ir-h4">Vendidos no ano · declarar com R$ 0,00 em 31/12/${DEC.ano} <span class="muted">(${zerados.length})</span></h4>${bensTabela(zerados, DEC.ano)}` : ""}
      <div class="ir-cols">
        <div class="ir-bloco"><h4>Rendimentos Isentos e Não Tributáveis</h4>
          ${linha("Lucros e dividendos recebidos", ri.dividendos, ri.dividendos_irrf > 0 ? `retido na fonte ${brl(ri.dividendos_irrf)} (10% acima de R$ 50 mil no mês da mesma empresa)` : "")}
          ${linha("Rendimentos de FII e Fiagro", ri.rendimentos_fii_fiagro)}
          ${linha("Ganho com ações", ri.ganho_acoes_ate_20mil, "meses com vendas até R$ 20 mil")}
          ${ri.ganho_fi_infra ? linha("Ganho com FI-Infra", ri.ganho_fi_infra) : ""}</div>
        <div class="ir-bloco"><h4>Rendimentos Sujeitos à Tributação Exclusiva</h4>
          ${linha("Juros sobre capital próprio (líquido)", te.jcp_liquido, `bruto ${brl(te.jcp_bruto)} · retido na fonte ${brl(te.jcp_irrf)}`)}
          ${te.etf_renda_fixa_resultado || te.etf_renda_fixa_distribuicoes ? linha("ETF de renda fixa (IR retido pela administradora)", (te.etf_renda_fixa_resultado || 0) + (te.etf_renda_fixa_distribuicoes || 0), `${(te.etf_renda_fixa_papeis || []).map(e).join(", ")} · vendas ${brl(te.etf_renda_fixa_resultado || 0)} · distribuições ${brl(te.etf_renda_fixa_distribuicoes || 0)} · o líquido está no informe`) : ""}
          ${DEC.tributaveis_exterior?.bdr_dividendos ? `<h4>Rendimentos Tributáveis do Exterior</h4>${linha("Dividendos de BDR", DEC.tributaveis_exterior.bdr_dividendos, `${DEC.tributaveis_exterior.papeis.map(e).join(", ")} · tributável, confira no informe da corretora`)}` : ""}
          ${DEC.a_conferir?.valor ? `<h4>A conferir no informe</h4>${linha("Proventos de ETF e outros", DEC.a_conferir.valor, `${DEC.a_conferir.papeis.map(e).join(", ")} · o tratamento depende do tipo de fundo`)}` : ""}
          <h4>Renda Variável</h4><p class="ir-sub">O resultado de cada mês, o prejuízo acumulado e o IR pago são os da apuração mensal acima.</p></div>
      </div>
    </div>`;
  }

  function proventosHtml() {
    const semData = window.FaltamDatas?.itens || [];
    if (!DEC || !DEC.ok || DEC.vazio || !DEC.proventos.length) return `<div class="card"><p class="muted ir-centro">${semData.length
      ? `Nenhum provento entrou em ${ANO} porque o histórico de compras não mostra posição nas datas de corte. Informe as datas no card acima e eles aparecem aqui.`
      : `Pelo seu histórico de compras e vendas, você não tinha papel com direito a provento pago em ${ANO}. Se comprou antes do período do extrato importado, importe o extrato desde a primeira compra.`}</p></div>`;
    const agora = new Date(), hoje = new Date(agora.getTime() - agora.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const bruto = DEC.proventos.reduce((t, p) => t + (p.bruto || 0), 0), liq = DEC.proventos.reduce((t, p) => t + (p.liquido || 0), 0);
    const aCair = DEC.proventos.filter((p) => p.pagamento > hoje), liqCair = aCair.reduce((t, p) => t + (p.liquido || 0), 0);
    const origem = { informada: "pela data que você informou", lancada: "por compra que você lançou", extrato: "só no extrato da B3" };
    const selo = (p) => p.conferido_extrato ? '<small class="ir-origem ir-conferido">conferido no extrato</small>' : p.fora_do_extrato ? '<small class="ir-origem neg">não está no extrato</small>' : "";
    return `<div class="card"><p class="ir-ajuda">São os dividendos, JCP e rendimentos que somamos nas fichas da declaração: só entra o que você tinha direito na data-com. Total bruto ${brl(bruto)}, líquido ${brl(liq)}${aCair.length
      ? `, sendo ${brl(liqCair)} com pagamento marcado até o fim do ano (a aba Proventos mostra esse valor em A receber)` : ""}.</p>
      <div class="table-wrap" data-paginar="12"><table class="ir-tab"><thead><tr><th>Papel</th><th>Tipo</th><th>Data-com</th><th>Pagamento</th><th class="num">Quantidade</th><th class="num">Por papel</th><th class="num">Bruto</th><th class="num">Líquido</th></tr></thead>
      <tbody>${DEC.proventos.map((p) => `<tr><td><b>${e(p.ticker)}</b>${origem[p.origem] ? `<small class="ir-origem">${origem[p.origem]}</small>` : ""}${p.origem === "extrato" ? "" : selo(p)}</td><td>${e(p.tipo)}${p.tipo_incerto ? " ?" : ""}</td><td>${dataBR(p.data_com)}</td><td>${dataBR(p.pagamento)}${p.estimado_pagamento ? " *" : ""}</td>
        <td class="num">${n(p.quantidade, 0)}</td><td class="num">${n(p.valor_por_papel, 4)}</td><td class="num">${brl(p.bruto)}</td><td class="num">${brl(p.liquido)}</td></tr>`).join("")}</tbody></table></div>
      ${DEC.proventos.some((p) => p.estimado_pagamento) ? '<p class="ir-sub ir-centro">* data de pagamento estimada: a empresa ainda não publicou a data.</p>' : ""}</div>`;
  }

  function conferirHtml(avisos) {
    return `<div class="card ir-avisos"><p class="ir-ajuda">${avisos.length === 1 ? "Um ponto" : avisos.length + " pontos"} em que a conta precisou assumir alguma coisa, ou que dependem de um documento que o extrato da B3 não traz. Confira cada um antes de declarar.</p>
      <div class="ir-avisos-lista">${avisos.map((v) => { const i = v.indexOf(":"); const tem = i > 0 && i < 24 && /^[A-Z0-9]{4,7}$/.test(v.slice(0, i)); const t = tem ? v.slice(i + 1).trim() : v;
        return `<div class="ir-aviso"><b>${tem ? e(v.slice(0, i)) : "Geral"}</b><p>${e(t.charAt(0).toUpperCase() + t.slice(1))}</p></div>`; }).join("")}</div></div>`;
  }

  function veredito(r) {
    const venc = AP.meses.filter((m) => m.darf && m.darf.vencido).length;
    if (AP.meses.some((m) => m.incompleto)) return `${ANO}: cálculo incompleto, faltam compras no livro (veja os meses marcados)`;
    if (venc) return `${ANO}: ${venc} DARF vencido${venc > 1 ? "s" : ""}, pague pelo Sicalc com multa e juros`;
    if (r.darf_total) return `${ANO}: ${brl(r.darf_total)} em ${r.darfs} DARF${r.darfs > 1 ? "s" : ""}`;
    return `${ANO}: nenhum DARF a pagar`;
  }

  /* Bonificação sem o custo por ação que a empresa atribui: as ações novas entram a custo zero, o preço médio fica baixo
     e o imposto da venda sai maior. O valor está no aviso aos acionistas; a pessoa informa aqui. */
  function bonusCardHtml() {
    const it = AP?.bonificacoes_sem_custo || [];
    if (!it.length) return "";
    return `<div class="card fd-card"><div class="card-head-row"><div><h3>${it.length === 1 ? "Bonificação sem custo" : `${it.length} bonificações sem custo`}</h3>
        <p class="muted">As ações bonificadas entraram com custo zero: o preço médio fica baixo e o imposto na venda sai maior. O custo por ação está no aviso aos acionistas da empresa.</p></div>
        <div class="card-acoes"><button type="button" class="pill-btn pill-orange" data-bonus-abrir>Informar o custo</button></div></div>
      <div class="fd-papeis">${it.map((x) => `<span>${e(x.ticker)} · ${dataBR(x.data)}</span>`).join("")}</div></div>`;
  }

  function abrirBonus() {
    const it = AP?.bonificacoes_sem_custo || [];
    if (!it.length || !window.abrirGaveta) return;
    window.abrirGaveta({
      titulo: "Custo das bonificações",
      ajuda: "Para cada bonificação, o custo por ação que a empresa atribuiu (está no aviso aos acionistas ou no informe de rendimentos). Ele soma ao custo das suas ações e baixa o imposto da venda.",
      campos: it.map((x, i) => `<label class="fd-linha"><span><b>${e(x.ticker)}</b><small>${n(x.quantidade, x.quantidade % 1 ? 4 : 0)} ações em ${dataBR(x.data)}</small></span>
        <input type="text" inputmode="decimal" name="c_${i}" placeholder="R$ por ação"></label>`).join(""),
      enviar: "Salvar custos",
      aoEnviar: async (v, dlg) => {
        const itens = it.map((x, i) => ({ ticker: x.ticker, data: x.data, custo: ((t) => (t.includes(",") ? t.replace(/\./g, "").replace(",", ".") : t))(String(v["c_" + i] || "").trim()) }))
          .filter((x) => Number(x.custo) > 0);
        if (!itens.length) { dlg.erro("Informe o custo de pelo menos uma bonificação."); return false; }
        const r = await (await fetch("/api/imposto/custo-bonificacao", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ itens }) })).json();
        if (!r.ok) { dlg.erro((r.erros || []).join(" ") || "Não deu para salvar."); return false; }
        window.toast?.(`Custo salvo. O preço médio e o imposto já contam ${itens.length === 1 ? "essa bonificação" : "essas bonificações"}.`, "ok");
        AP = null; carregar();
      },
    });
  }

  function render() {
    const root = $("ir-root");
    if (!root) return;
    if (!AP || !AP.ok) { root.innerHTML = `<div class="card"><p class="neg">${e((AP && AP.erro) || "Falha na apuração.")}</p></div>`; return; }
    const fd = window.FaltamDatas?.cardHtml("Sem a data de compra, a conta do imposto não sabe o que você tinha em cada data de corte e deixa esses papéis de fora.") || "";
    if (AP.vazio) {
      root.innerHTML = `${fd}<div class="card ir-vazio"><h3>Imposto do investidor</h3><p>${e(AP.aviso)}</p>
        <p class="muted">Com o extrato, o app apura cada mês (isenção de R$ 20 mil, day trade, FII, prejuízo a compensar, IRRF), mostra o DARF com vencimento e monta Bens e Direitos, rendimentos isentos e JCP da declaração.</p></div>${DEC && DEC.ok && !DEC.vazio ? declaracaoHtml() : ""}`;
      return;
    }
    const r = AP.resumo, pz = r.prejuizo_a_compensar;
    const avisos = [...(AP.avisos || []), ...((DEC && DEC.avisos) || [])].filter((v, i, a) => a.indexOf(v) === i);
    const temDec = DEC && DEC.ok && !DEC.vazio;
    const abas = [["meses", "Mês a mês e DARF"], ...(temDec ? [["declaracao", "Declaração anual"], ["proventos", `Proventos considerados (${DEC.proventos.length})`]] : []), ...(avisos.length ? [["conferir", `Para conferir (${avisos.length})`]] : []), ["regras", "Regras da conta"]];
    if (!abas.some(([k]) => k === ABA)) ABA = "meses";
    const prej = pz.comum + pz.day_trade + pz.fii;
    root.innerHTML = `
      <div class="ir-topo"><div class="opc-ativos">${AP.anos.map((a) => `<button class="opc-chip ${a === ANO ? "on" : ""}" data-ano="${a}">${a}</button>`).join("")}</div>
        <p class="ir-veredito ${r.darf_total ? "deve" : "ok"}">${veredito(r)}</p></div>
      ${fd}
      ${bonusCardHtml()}
      ${UI.faixa([
        { rot: "A pagar em DARF no ano", val: UI.dinheiro(r.darf_total), cls: r.darf_total ? "ambar" : "", sub: `${r.darfs} guia${r.darfs === 1 ? "" : "s"} · código 6015${r.darf_total_hoje > r.darf_total + 0.004 ? ` · ${brl(r.darf_total_hoje)} pagando hoje, com multa e juros dos vencidos` : ""}${r.abaixo_de_10_guardado ? ` · ${brl(r.abaixo_de_10_guardado)} guardado: abaixo de R$ 10 só paga quando somar` : ""}` },
        { rot: "Lucro que ficou isento", val: UI.dinheiro(r.ganho_isento), cls: r.ganho_isento ? "pos" : "", sub: "ações em meses com vendas até R$ 20 mil não pagam IR" },
        { rot: "Prejuízo guardado", val: UI.dinheiro(prej), cls: prej ? "neg" : "", sub: prej ? `abate o imposto dos próximos lucros · comuns ${brl(pz.comum)} · day trade ${brl(pz.day_trade)} · FII ${brl(pz.fii)}` : "nenhum prejuízo para abater" },
        { rot: "IR retido que sobrou", val: UI.dinheiro(r.irrf_sobra_para_declaracao), sub: "o “dedo-duro” da corretora: entra na declaração anual" },
      ])}
      <div class="card ir-baixar">
        <div class="card-head-row"><div><h3>Levar para a declaração</h3>
          <p class="muted">O pacote de ${ANO} num arquivo só: relatório para imprimir ou salvar em PDF e cinco planilhas (Bens e Direitos com a discriminação pronta, rendimentos, renda variável mês a mês, DARFs e proventos). O programa da Receita não importa arquivo de fora: os valores são copiados ficha por ficha.${avisos.length ? ` Antes, veja a aba "Para conferir".` : ""}</p></div>
          <div class="card-acoes"><a class="pill-btn pill-orange" href="/api/imposto/arquivo?ano=${ANO}" download="carteirada-imposto-${ANO}.zip">Baixar tudo de ${ANO}</a></div></div>
      </div>
      <div class="abas-pasta" role="tablist">${abas.map(([k, t]) => `<button role="tab" aria-selected="${k === ABA}" class="${k === ABA ? "on" : ""}" data-ir-aba="${k}">${t}</button>`).join("")}</div>
      ${ABA === "meses" ? mesesHtml() : ABA === "declaracao" ? declaracaoHtml() : ABA === "proventos" ? proventosHtml() : ABA === "conferir" ? conferirHtml(avisos)
        : `<div class="card"><p class="ir-ajuda">As regras da Receita que esta conta segue, em texto corrido.</p><pre class="ir-regras">${e(AP.regras)}</pre></div>`}`;
    window.ligarRecolherPaginar?.(root);
  }

  document.addEventListener("click", (ev) => {
    const cp = ev.target.closest("[data-copiar]");
    if (cp && cp.closest("#ir-root")) { navigator.clipboard?.writeText(cp.dataset.copiar); cp.textContent = "copiado"; return; }
    if (!ev.target.closest("#ir-root")) return;
    if (ev.target.closest("[data-fd-abrir]")) { window.FaltamDatas?.abrir(() => { AP = null; carregar(); }); return; }
    if (ev.target.closest("[data-bonus-abrir]")) { abrirBonus(); return; }
    const a = ev.target.closest("[data-ano]");
    if (a) { ANO = +a.dataset.ano; AP = null; DARF = null; carregar(); return; }
    const ab = ev.target.closest("[data-ir-aba]");
    if (ab) { ABA = ab.dataset.irAba; render(); return; }
    if (ev.target.closest("[data-fechar-darf]")) { DARF = null; render(); return; }
    const d = ev.target.closest("[data-darf]");
    if (d) { DARF = d.dataset.darf; render(); document.querySelector(".ir-darf-painel")?.scrollIntoView({ block: "center", behavior: "smooth" }); return; }
    const o = ev.target.closest("[data-ops]");
    if (o) document.querySelector(`[data-ops-de="${o.dataset.ops}"]`)?.classList.toggle("hidden");
  });

  ganchoAba("imposto", carregar);
  if ($("tab-imposto")?.classList.contains("active")) carregar();
})();
