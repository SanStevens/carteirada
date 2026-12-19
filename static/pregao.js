/* Pregão ao vivo — negócios públicos da B3 empurrados via SSE (sem F5). */
(function () {
  const $ = (id) => document.getElementById(id);
  const brl = (v, d = 2) => (v == null ? "—" : Number(v).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d }));
  const int = (v) => (v == null ? "—" : Number(v).toLocaleString("pt-BR", { maximumFractionDigits: Math.abs(v) < 10 && v % 1 ? 6 : 0 }));
  const qtdFmt = (v) => (v == null ? "—" : Number(v).toLocaleString("pt-BR", { maximumFractionDigits: 6 }));
  const compacto = (v) => {
    if (v == null) return "—";
    const a = Math.abs(v);
    if (a >= 1e9) return brl(v / 1e9, 2) + " bi";
    if (a >= 1e6) return brl(v / 1e6, 2) + " mi";
    if (a >= 1e3) return brl(v / 1e3, 1) + " mil";
    return int(v);
  };
  const escH = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));

  const S = {
    ticker: null,
    assistindo: JSON.parse(localStorage.getItem("pg_assistindo") || "[]"),
    snap: null,
    minutos: 1,
    dia: "",
    es: null,
    aberto: false,
    ultimoPulso: 0,
    resumos: {},
  };

  const ICONE = {"tempo": "<path d=\"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2\" />", "offline": "<path d=\"M3 3l18 18M9 6q8-1 13 5M5 8l-3 3m3 5q3-4 8-3M12 20h.1\" />", "atualizar": "<path d=\"M20 10A8 8 0 0 0 5 7L3 10m0-6v6h6M4 14a8 8 0 0 0 15 3l2-3m0 6v-6h-6\" />", "atencao": "<path d=\"M12 3 2 20h20ZM12 9v5m0 3h.1\" />", "calendario": "<path d=\"M3 5h18v16H3ZM3 10h18M8 3v4m8-4v4M7 14h2m3 0h2m-7 3h2\" />", "replay": "<path d=\"M3 10a9 9 0 1 1 1 7M3 4v6h6M10 8l6 4-6 4Z\" />", "informacao": "<path d=\"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.5\" />"};

  // Aviso de situação: deixa claro se é ao vivo, atrasado, sem conexão, fechado, vazio ou gravado.
  function renderAviso() {
    const el = $("pg-aviso");
    if (!el) return;
    const sn = S.snap;
    const dataBR = (x) => (x ? x.split("-").reverse().join("/") : "");
    let a = null;
    if (S.offline) a = ["offline", "neg", "Sem conexão com o servidor local", "Tentando reconectar a cada 3 segundos. O que está na tela é do último recebimento."];
    else if (sn && sn.cripto) a = null;
    else if (S.carregando && !sn) a = ["atualizar", "info", "Buscando negócios na B3", "A primeira consulta do dia baixa o arquivo completo de negócios. Pode levar alguns segundos."];
    else if (S.erroFonte) a = ["atencao", "neg", "A B3 não respondeu", S.erroFonte + " Os dados já baixados continuam salvos; tentamos de novo no próximo ciclo."];
    else if (S.dia) a = ["replay", "info", "Pregão gravado de " + dataBR(S.dia), "Dados salvos no seu computador. Escolha \"Hoje\" para voltar ao vivo."];
    else if (sn && !(sn.negocios || []).length) a = ["calendario", "info", "Nenhum negócio ainda hoje", S.emPregao === false ? "O pregão está fechado. A negociação regular da B3 vai das 10h às 17h55." : "Os negócios aparecem aqui assim que a B3 publicar o arquivo do dia."];
    else if (sn && sn.resumo && sn.resumo.fechamento_oficial) {
      const of = sn.resumo.fechamento_oficial, br = (v) => Number(v).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      a = ["informacao", "lag", "Fechamento oficial: R$ " + br(of.preco), "O arquivo da B3 de hoje vai só até " + sn.retrato + " (último negócio a R$ " + br(sn.resumo.ultimo_arquivo) + "). Os minutos finais e o leilão de fechamento só saem no arquivo completo, publicado no dia seguinte — aí o painel completa sozinho. Fechamento oficial via " + of.fonte + "."];
    }
    else if (S.emPregao === false && sn && sn.retrato) a = ["calendario", "lag", "Pregão fechado · dados até " + sn.retrato, "O arquivo da B3 de hoje é um retrato parcial. Os minutos finais e o leilão de fechamento entram quando a B3 publicar o arquivo completo, no dia seguinte."];
    else if (S.emPregao === false) a = ["calendario", "info", "Pregão fechado", "Mostrando o último pregão" + (sn && sn.data ? " (" + dataBR(sn.data) + ")" : "") + ". A negociação regular da B3 vai das 10h às 17h55."];
    else if (sn && sn.resumo && sn.resumo.fonte_ultimo === "cotacao") a = ["tempo", "lag", "Preço com 15 min de atraso, andando sozinho", "Preço, máxima, mínima e gráfico vêm do site de cotações da B3 e mudam a cada ~10 s, sempre 15 min atrás (o padrão de qualquer dado gratuito). Os negócios um a um e as corretoras vêm do arquivo da B3, que sai só algumas vezes por dia (hoje às 06:23, 10:23 e 14:24)" + (sn.retrato ? " (o último vai até " + sn.retrato + ")" : "") + "."];
    else if (sn && sn.atraso_s != null && sn.atraso_s >= 900) a = ["tempo", "lag", "Cotação com atraso", "O último negócio no arquivo da B3 é de " + Math.floor(sn.atraso_s / 60) + " min atrás. A B3 publica em lotes; o painel atualiza sozinho quando chegar o próximo."];
    if (!a) { el.classList.add("hidden"); el.innerHTML = ""; return; }
    const [ic, tom, tit, txt] = a;
    const chave = tom + tit;
    if (el.dataset.chave === chave && !el.classList.contains("hidden")) { el.querySelector("p").textContent = txt; return; }
    el.dataset.chave = chave;
    el.className = "pg-aviso tom-" + tom;
    el.innerHTML = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONE[ic]}</svg><div><strong>${escH(tit)}</strong><p>${escH(txt)}</p></div>`;
  }

  function salvarLista() { localStorage.setItem("pg_assistindo", JSON.stringify(S.assistindo)); }

  // ---------------------------------------------------------------- dados
  async function carregar(ticker) {
    S.ticker = ticker;
    localStorage.setItem("pg_ticker", ticker);
    $("pg-ticker").textContent = ticker;
    $("pg-status-txt").textContent = "Buscando negócios na B3…";
    S.carregando = true; S.erroFonte = null; if (S.snap && S.snap.ticker !== ticker) S.snap = null; renderAviso();
    const qs = new URLSearchParams({ ticker, minutos: S.minutos });
    if (S.dia) qs.set("data", S.dia);
    try {
      const r = await fetch("/api/pregao/snapshot?" + qs);
      const d = await r.json();
      S.carregando = false; S.offline = false;
      if (!d.ok && d.erro) { $("pg-status-txt").textContent = d.erro; S.erroFonte = d.erro; renderAviso(); return; }
      S.snap = d;
      if (!S.assistindo.includes(ticker)) { S.assistindo.push(ticker); salvarLista(); }
      renderTudo();
      carregarDias(ticker);
    } catch (e) {
      $("pg-status-txt").textContent = "Servidor local não respondeu.";
      S.carregando = false; S.offline = true; renderAviso();
    }
  }

  async function carregarDias(ticker) {
    try {
      const d = await (await fetch("/api/pregao/dias?ticker=" + encodeURIComponent(ticker))).json();
      const sel = $("pg-dia");
      const hoje = S.snap && !S.dia ? S.snap.data : null;
      const atual = S.dia;
      sel.innerHTML = '<option value="">Hoje (ao vivo)</option>' +
        (d.dias || []).filter((x) => x !== hoje).map((x) => `<option value="${x}">${x.split("-").reverse().join("/")}</option>`).join("");
      sel.value = atual;
    } catch (_) { /* opcional */ }
  }

  function conectar() {
    if (S.es) S.es.close();
    const qs = S.assistindo.length ? "?tickers=" + encodeURIComponent(S.assistindo.join(",")) : "";
    const es = new EventSource("/api/pregao/stream" + qs);
    S.es = es;
    es.addEventListener("conectado", (e) => {
      S.offline = false;
      try {
        const d = JSON.parse(e.data);
        if (typeof d.em_pregao === "boolean") S.emPregao = d.em_pregao;
        if (d.versao_app && window.CarteiradaVersao) window.CarteiradaVersao.conferir(d.versao_app);
      } catch (_) {}
      if (S.ticker && !S.dia) recarregarSilencioso();  // reconectou (servidor reiniciado, rede voltou): puxa tudo de novo
      setStatus();
    });
    es.addEventListener("pulso", (e) => {
      const d = JSON.parse(e.data); S.ultimoPulso = Date.now(); S.emPregao = d.em_pregao; if (naFrente()) setStatus();
      Object.entries(d.resumos || {}).forEach(([t, r]) => { S.resumos[t] = r; pintarChip(t); });
    });
    es.addEventListener("erro", (e) => {
      const d = JSON.parse(e.data);
      if (d.ticker === S.ticker) { $("pg-fonte").textContent = d.erro; S.erroFonte = d.erro; renderAviso(); }
    });
    es.addEventListener("ok", (e) => {
      const d = JSON.parse(e.data);
      if (d.ticker === S.ticker && S.erroFonte) { S.erroFonte = null; renderAviso(); renderFonte(); }
    });
    es.addEventListener("cotacao", (e) => {
      const d = JSON.parse(e.data);
      chipFlash(d.ticker, d.resumo);
      if (d.ticker !== S.ticker || S.dia || !S.snap) return;
      S.erroFonte = null;
      const sn = S.snap;
      sn.resumo = d.resumo;
      sn.atraso_s = d.atraso_s;
      if (S.minutos === 1) {
        for (const c of d.candles_recentes || []) {
          const i = sn.candles.findIndex((x) => x.t === c.t);
          if (i >= 0) sn.candles[i] = c; else sn.candles.push(c);
        }
      } else { clearTimeout(S._reTf); S._reTf = setTimeout(() => recarregarSilencioso(), 1500); }
      renderQuote(true); desenharGrafico(); setStatus();
    });
    es.addEventListener("negocios", (e) => {
      const d = JSON.parse(e.data);
      chipFlash(d.ticker, d.resumo);
      if (d.ticker !== S.ticker || S.dia || !S.snap) return;
      S.erroFonte = null;
      aplicarNovos(d);
    });
    es.onerror = () => { $("pg-led").className = "pg-led off"; $("pg-status-txt").textContent = "Reconectando…"; S.offline = true; renderAviso(); };
  }

  function aplicarNovos(d) {
    const sn = S.snap;
    sn.resumo = d.resumo;
    sn.atraso_s = d.atraso_s;
    sn.arquivo = d.arquivo;
    if (d.retrato !== undefined) sn.retrato = d.retrato;
    sn.atualizado_em = Date.now() / 1000;
    sn.negocios = d.novos.concat(sn.negocios).slice(0, 300);
    // candles: substitui/acrescenta os últimos minutos recebidos (base 1 min) e reagrega se preciso
    if (S.minutos === 1) {
      for (const c of d.candles_recentes) {
        const i = sn.candles.findIndex((x) => x.t === c.t);
        if (i >= 0) sn.candles[i] = c; else sn.candles.push(c);
      }
    } else {
      // em 5/15 min, pede o snapshot de novo de forma barata (só gráfico)
      clearTimeout(S._reTf);
      S._reTf = setTimeout(() => recarregarSilencioso(), 1500);
    }
    renderQuote(true);
    renderTT(d.novos.length);
    desenharGrafico();
    S._reAgg = S._reAgg || setTimeout(() => { S._reAgg = null; recarregarSilencioso(); }, 20000);
  }

  window.addEventListener("carteirada:tema", () => { if (S.snap) desenharGrafico(); });
  setInterval(() => {
    if (S.snap && S.snap.cripto && !S.dia && !document.hidden && document.getElementById("tab-pregao")?.classList.contains("active")) recarregarSilencioso().then(() => { renderTT(0); setStatus(); });
  }, 2000);

  async function recarregarSilencioso() {
    if (!S.ticker) return;
    const qs = new URLSearchParams({ ticker: S.ticker, minutos: S.minutos });
    if (S.dia) qs.set("data", S.dia);
    try {
      const d = await (await fetch("/api/pregao/snapshot?" + qs)).json();
      if (d.ok) { S.snap = d; renderQuote(false); renderBrokers(); renderPerfil(); desenharGrafico(); renderFonte(); }
    } catch (_) {}
  }

  // ---------------------------------------------------------------- status
  function setStatus() {
    renderAviso();
    const led = $("pg-led"), txt = $("pg-status-txt");
    const sn = S.snap;
    if (sn && sn.cripto) { led.className = "pg-led on"; txt.textContent = "Ao vivo · Binance " + sn.par + " · tempo real, 24h"; return; }
    if (S.dia) { led.className = "pg-led replay"; txt.textContent = "Pregão de " + S.dia.split("-").reverse().join("/"); return; }
    const atraso = sn && sn.atraso_s;
    if (S.emPregao === false) { led.className = "pg-led off"; txt.textContent = "Fora do pregão"; return; }
    if (atraso == null) { led.className = "pg-led on"; txt.textContent = "Ao vivo · aguardando negócios"; return; }
    const min = Math.floor(atraso / 60), seg = atraso % 60;
    if (sn.resumo && sn.resumo.fonte_ultimo === "cotacao") {
      led.className = "pg-led " + (atraso < 1200 ? "on" : "lag");
      txt.textContent = "Ao vivo · 15 min de atraso · preço das " + (sn.resumo.hora_ultimo || "").slice(0, 8) + (sn.retrato ? " · negócios até " + sn.retrato : "");
      return;
    }
    led.className = "pg-led " + (atraso < 120 ? "on" : "lag");
    txt.textContent = "Ao vivo · último negócio há " + (min ? min + " min " : "") + seg + " s" + (sn.retrato ? " · arquivo B3 das " + sn.retrato : "");
  }
  // o contador anda sempre; a tela só é redesenhada com o Pregão aberto na frente
  const naFrente = () => !document.hidden && !!document.getElementById("tab-pregao")?.classList.contains("active");
  setInterval(() => { if (S.aberto && S.snap && S.snap.atraso_s != null && !S.dia) { S.snap.atraso_s += 1; if (naFrente()) setStatus(); } }, 1000);
  document.addEventListener("visibilitychange", () => { if (S.aberto && naFrente()) setStatus(); });

  // ---------------------------------------------------------------- render
  function renderTudo() { renderChips(); renderQuote(false); renderTT(0); renderBrokers(); renderPerfil(); desenharGrafico(); renderFonte(); setStatus(); }

  function renderChips() {
    $("pg-chips").innerHTML = S.assistindo.map((t) => `
      <button class="pg-chip ${t === S.ticker ? "active" : ""}" data-t="${escH(t)}">
        <span class="pg-chip-t">${escH(t)}</span><span class="pg-chip-v num" id="pg-chip-${escH(t)}"></span>
        <span class="pg-chip-x" data-x="${escH(t)}" title="Parar de acompanhar">×</span>
      </button>`).join("");
    S.assistindo.forEach(pintarChip);
  }

  function pintarChip(t) {
    const el = document.getElementById("pg-chip-" + t), r = S.resumos[t];
    if (!el || !r) return;
    const v = r.variacao_pct;
    el.textContent = brl(r.ultimo) + (v != null ? "  " + (v > 0 ? "+" : "") + brl(v) + "%" : "");
    el.className = "pg-chip-v num " + (v > 0 ? "pos" : v < 0 ? "neg" : "");
  }
  function chipFlash(t, resumo) {
    if (!resumo) return;
    const mudou = !S.resumos[t] || S.resumos[t].ultimo !== resumo.ultimo;
    S.resumos[t] = { ultimo: resumo.ultimo, variacao_pct: resumo.variacao_pct };
    pintarChip(t);
    const el = document.getElementById("pg-chip-" + t);
    if (el && mudou) { el.parentElement.classList.remove("flash"); void el.parentElement.offsetWidth; el.parentElement.classList.add("flash"); }
  }

  function renderQuote(piscar) {
    const r = (S.snap && S.snap.resumo) || {};
    const last = $("pg-last");
    const anterior = last.dataset.v ? Number(last.dataset.v) : null;
    last.textContent = r.ultimo != null ? brl(r.ultimo) : "—";
    last.dataset.v = r.ultimo ?? "";
    if (piscar && anterior != null && r.ultimo != null && r.ultimo !== anterior) {
      last.classList.remove("up", "down"); void last.offsetWidth;
      last.classList.add(r.ultimo > anterior ? "up" : "down");
    }
    const v = r.variacao_pct;
    const vEl = $("pg-var");
    vEl.textContent = v != null ? (v > 0 ? "▲ +" : v < 0 ? "▼ " : "") + brl(v) + "%" : "";
    vEl.className = "pg-var num " + (v > 0 ? "pos" : v < 0 ? "neg" : "");
    // com a cotação na frente, volume/financeiro/VWAP/agressão ainda são só do arquivo: dizer até quando
    const ate = r.fonte_ultimo === "cotacao" && r.hora_arquivo ? " até " + r.hora_arquivo.slice(0, 5) : "";
    const cell = (k, val, cls = "") => `<div class="pg-stat"><span>${k}</span><strong class="num ${cls}">${val}</strong></div>`;
    $("pg-stats").innerHTML =
      cell("Abertura", brl(r.abertura)) + cell("Máxima", brl(r.maxima), "pos") + cell("Mínima", brl(r.minima), "neg") +
      cell("VWAP" + ate, brl(r.vwap)) + cell("Fech. ant.", brl(r.fechamento_anterior)) +
      (r.negocios_dia ? cell("Negócios no dia", int(r.negocios_dia)) : cell("Negócios", int(r.negocios))) + cell("Volume" + ate, compacto(r.volume)) + cell("Financeiro" + ate, "R$ " + compacto(r.financeiro)) +
      (r.fechamento_oficial
        ? cell("Fechamento", r.fechamento_oficial.hora + " · oficial") + cell("Último no arquivo", brl(r.ultimo_arquivo) + " · " + (r.hora_ultimo || "").slice(0, 5))
        : r.fonte_ultimo === "cotacao"
        ? cell("Preço das", (r.hora_ultimo || "").slice(0, 5) + " · cotação") + (r.hora_arquivo ? cell("Negócios até", r.hora_arquivo.slice(0, 5) + " · arquivo") : "")
        : cell("Último às", r.hora_ultimo || "—"));
    $("pg-last").title = r.fechamento_oficial ? "Fechamento oficial com leilão (" + r.fechamento_oficial.fonte + ")" : "";
    const c = r.agressao_compra || 0, vd = r.agressao_venda || 0, tot = c + vd;
    $("pg-aggr-buy").style.width = tot ? (c / tot * 100).toFixed(1) + "%" : "50%";
    $("pg-aggr-txt").innerHTML = tot ? `<span class="pos">${(c / tot * 100).toFixed(0)}% compra</span> · <span class="neg">${(vd / tot * 100).toFixed(0)}% venda</span>${ate ? ` <span class="muted">·${ate}</span>` : ""}` : "";
    if (S.ticker && r.ultimo != null) chipFlash(S.ticker, r);
  }

  function renderTT(novos) {
    const ns = (S.snap && S.snap.negocios) || [];
    $("pg-tt-body").innerHTML = ns.slice(0, 200).map((n, i) => `
      <tr class="${n.lado > 0 ? "tt-buy" : n.lado < 0 ? "tt-sell" : ""} ${i < novos ? "tt-new" : ""}">
        <td class="num">${n.hora.slice(0, 12)}</td>
        <td class="num">${brl(n.preco)}</td>
        <td class="num">${qtdFmt(n.qtd)}</td>
        <td class="num">${escH(n.comprador)}</td>
        <td class="num">${escH(n.vendedor)}</td>
      </tr>`).join("") || '<tr><td colspan="5" class="muted">Nenhum negócio ainda.</td></tr>';
    $("pg-tt-info").textContent = ns.length ? "mais recentes primeiro" : "";
  }

  function renderBrokers() {
    const titulo = document.querySelector("#pg-buy")?.closest(".card")?.querySelector(".card-head-row");
    const lv = S.snap && S.snap.livro;
    if (titulo) titulo.innerHTML = lv
      ? `<h3>Livro de ofertas</h3><span class="muted">spread ${brl(lv.spread)} · ${lv.desequilibrio_pct > 0 ? "mais compra" : "mais venda"} no livro (${lv.desequilibrio_pct > 0 ? "+" : ""}${brl(lv.desequilibrio_pct, 1)}%)</span>`
      : `<h3>Saldo por corretora</h3><span class="muted" title="A B3 publica a corretora que intermediou cada negócio, não o investidor por trás dela. Uma corretora soma muitos clientes, e um mesmo investidor pode usar várias.">corretora intermediária (código B3), não o investidor final</span>`;
    if (lv) {
      const mx = Math.max(1e-12, ...lv.compra.map((x) => x[1]), ...lv.venda.map((x) => x[1]));
      const lin = (x, cls) => `<tr><td class="num ${cls}">${brl(x[0])}</td><td class="num">${qtdFmt(x[1])}</td><td class="pg-lv-bar"><i class="${cls}-b" style="width:${(x[1] / mx) * 100}%"></i></td></tr>`;
      $("pg-buy").innerHTML = lv.compra.map((x) => lin(x, "pos")).join("") || '<tr><td class="muted">—</td></tr>';
      $("pg-sell").innerHTML = lv.venda.map((x) => lin(x, "neg")).join("") || '<tr><td class="muted">—</td></tr>';
      return;
    }
    const c = (S.snap && S.snap.corretoras) || { compradores: [], vendedores: [] };
    const linha = (a) => `<tr><td class="num pg-bk">${escH(a.codigo)}</td><td class="num ${a.saldo > 0 ? "pos" : "neg"}">${a.saldo > 0 ? "+" : ""}${compacto(a.saldo)}</td>
      <td class="num muted">${brl(a.saldo > 0 ? a.preco_medio_compra : a.preco_medio_venda)}</td></tr>`;
    $("pg-buy").innerHTML = c.compradores.map(linha).join("") || '<tr><td class="muted">—</td></tr>';
    $("pg-sell").innerHTML = c.vendedores.map(linha).join("") || '<tr><td class="muted">—</td></tr>';
  }

  function renderPerfil() {
    const p = (S.snap && S.snap.perfil) || [];
    const max = Math.max(1, ...p.map((x) => x.v));
    const ultimo = S.snap && S.snap.resumo && S.snap.resumo.ultimo;
    $("pg-perfil").innerHTML = p.map((x) => {
      const w = (x.v / max) * 100, wc = x.v ? (x.compra / x.v) * w : 0, wv = x.v ? (x.venda / x.v) * w : 0;
      const atual = ultimo != null && Math.abs(x.preco - ultimo) < 0.005;
      return `<div class="pf-row ${atual ? "atual" : ""}"><span class="num pf-p">${brl(x.preco)}</span>
        <div class="pf-bar"><i class="pf-c" style="width:${wc}%"></i><i class="pf-v" style="width:${wv}%"></i><i class="pf-n" style="width:${Math.max(0, w - wc - wv)}%"></i></div>
        <span class="num pf-q">${compacto(x.v)}</span></div>`;
    }).join("") || '<p class="muted">Sem dados.</p>';
  }

  function renderFonte() {
    const sn = S.snap;
    if (!sn) return;
    const quando = sn.atualizado_em ? new Date(sn.atualizado_em * 1000).toLocaleTimeString("pt-BR") : "—";
    const legPerfil = document.getElementById("pg-perfil")?.closest(".card")?.querySelector(".card-head-row .muted");
    if (legPerfil) legPerfil.textContent = sn.cripto ? "verde = compra agressora · vermelho = venda agressora (exato, Binance)" : "verde = compra · vermelho = venda (estimado)";
    if (sn.cripto) {
      $("pg-fonte").textContent = `${sn.fonte} · consultado às ${quando}. Dia de 00:00 a 23:59 de Brasília; "fech. ant." é o preço às 00:00. ` +
        `A Binance não revela quem compra e quem vende: no lugar do saldo por corretora vai o livro de ofertas (10 melhores níveis). ${sn.erro || ""}`;
      return;
    }
    $("pg-fonte").textContent = `${sn.fonte}${sn.cotacao ? " · cotação consultada às " + sn.cotacao.consultado : ""} · arquivo ${sn.arquivo || "—"}${sn.retrato ? " (retrato das " + sn.retrato + ")" : " (completo)"} · consultado às ${quando}. ` +
      `Agressão e lados estimados pela regra do tick. Livro de ofertas não faz parte do arquivo público. ${sn.erro || ""}`;
  }

  // ---------------------------------------------------------------- gráfico
  function desenharGrafico() {
    const cv = $("pg-canvas");
    if (!cv || !S.snap) return;
    const dpr = window.devicePixelRatio || 1;
    const W = cv.clientWidth || 800, H = 380;
    cv.width = W * dpr; cv.height = H * dpr; cv.style.height = H + "px";
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.fillStyle = corTema("--chart-bg", "#0c0c0a"); g.fillRect(0, 0, W, H);
    const cs = S.snap.candles || [];
    if (!cs.length) { g.fillStyle = corTema("--muted", "#858278"); g.font = "12px ui-monospace,Menlo,monospace"; g.fillText("Sem negócios ainda.", 16, 24); return; }
    const padR = 62, padB = 22, volH = 70, top = 10;
    const priceH = H - padB - volH - top - 8;
    const maxCandles = Math.max(20, Math.floor((W - padR) / 6));
    const vis = cs.slice(-maxCandles);
    const step = (W - padR - 8) / vis.length;
    const bw = Math.max(1, Math.min(10, step * 0.65));
    let hi = -Infinity, lo = Infinity, vmax = 0;
    vis.forEach((c) => { hi = Math.max(hi, c.h); lo = Math.min(lo, c.l); vmax = Math.max(vmax, c.v); });
    const vwap = S.snap.resumo && S.snap.resumo.vwap;
    const fa = S.snap.resumo && S.snap.resumo.fechamento_anterior;
    if (vwap) { hi = Math.max(hi, vwap); lo = Math.min(lo, vwap); }
    const pad = (hi - lo) * 0.06 || 0.05; hi += pad; lo -= pad;
    const y = (p) => top + (hi - p) / (hi - lo) * priceH;
    const x = (i) => 4 + i * step + step / 2;

    // grade + escala
    g.font = "10.5px ui-monospace,Menlo,monospace"; g.textAlign = "left";
    for (let k = 0; k <= 5; k++) {
      const p = lo + (hi - lo) * (k / 5), yy = y(p);
      g.strokeStyle = corTema("--chart-grid", "#1d1c19"); g.beginPath(); g.moveTo(0, yy); g.lineTo(W - padR, yy); g.stroke();
      g.fillStyle = corTema("--chart-text", "#6f6d65"); g.fillText(brl(p), W - padR + 6, yy + 3);
    }
    // eixo de tempo
    g.fillStyle = corTema("--chart-text", "#6f6d65"); g.textAlign = "center";
    const cada = Math.max(1, Math.round(vis.length / 7));
    vis.forEach((c, i) => { if (i % cada === 0 && x(i) > 18 && x(i) < W - padR - 18) g.fillText(c.hora, x(i), H - 6); });

    // fechamento anterior
    if (fa && fa >= lo && fa <= hi) {
      g.setLineDash([2, 4]); g.strokeStyle = corTema("--chart-ref", "#5d5b54"); g.beginPath(); g.moveTo(0, y(fa)); g.lineTo(W - padR, y(fa)); g.stroke(); g.setLineDash([]);
    }
    // volume
    const vy0 = H - padB;
    vis.forEach((c, i) => {
      const h = vmax ? (c.v / vmax) * volH : 0;
      g.fillStyle = c.c >= c.o ? "rgba(43,212,125,0.35)" : "rgba(255,84,64,0.35)";
      g.fillRect(x(i) - bw / 2, vy0 - h, bw, h);
    });
    // candles
    vis.forEach((c, i) => {
      const up = c.c >= c.o, col = up ? "#2bd47d" : "#ff5440";
      g.strokeStyle = col; g.fillStyle = col;
      const y1 = y(Math.max(c.o, c.c)), y2 = y(Math.min(c.o, c.c));
      if (c.so_fechamento) {
        // minuto que ainda não chegou no arquivo: só o fechamento da cotação (vela vazada, sem pavio inventado)
        g.strokeRect(x(i) - bw / 2 + 0.5, y1 + 0.5, Math.max(1, bw - 1), Math.max(1, y2 - y1));
        return;
      }
      g.beginPath(); g.moveTo(x(i), y(c.h)); g.lineTo(x(i), y(c.l)); g.stroke();
      g.fillRect(x(i) - bw / 2, y1, bw, Math.max(1, y2 - y1));
    });
    const iCot = vis.findIndex((c) => c.so_fechamento);
    if (iCot > 0) {
      const xc = x(iCot) - step / 2;
      g.setLineDash([2, 3]); g.strokeStyle = corTema("--chart-ref", "#5d5b54"); g.beginPath(); g.moveTo(xc, top); g.lineTo(xc, H - padB); g.stroke(); g.setLineDash([]);
      g.fillStyle = corTema("--muted", "#858278"); g.textAlign = "left"; g.font = "10px ui-monospace,Menlo,monospace";
      g.fillText("cotação →", xc + 4, top + 10);
    }
    // VWAP
    if (vwap) {
      g.strokeStyle = corTema("--amber", "#ffb000"); g.lineWidth = 1; g.setLineDash([6, 3]);
      g.beginPath(); g.moveTo(0, y(vwap)); g.lineTo(W - padR, y(vwap)); g.stroke(); g.setLineDash([]);
      g.fillStyle = corTema("--amber", "#ffb000"); g.textAlign = "left"; g.fillText("VWAP", 6, y(vwap) - 4);
    }
    // último preço
    const ult = vis[vis.length - 1].c, yu = y(ult);
    g.fillStyle = corTema("--amber", "#ffb000"); g.fillRect(W - padR, yu - 8, padR, 16);
    g.fillStyle = "#000"; g.textAlign = "left"; g.font = "bold 10.5px ui-monospace,Menlo,monospace"; g.fillText(brl(ult), W - padR + 5, yu + 4);
  }

  // ---------------------------------------------------------------- eventos
  function ligarEventos() {
    $("pg-add").addEventListener("submit", (e) => {
      e.preventDefault();
      const t = $("pg-add-input").value.trim().toUpperCase();
      if (!/^[A-Z0-9]{4,12}$/.test(t)) return;
      $("pg-add-input").value = "";
      if (!S.assistindo.includes(t)) { S.assistindo.push(t); salvarLista(); }
      fetch("/api/pregao/assistir", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tickers: [t] }) });
      S.dia = ""; carregar(t);
    });
    $("pg-chips").addEventListener("click", (e) => {
      const x = e.target.closest("[data-x]");
      if (x) {
        e.stopPropagation();
        const t = x.dataset.x;
        S.assistindo = S.assistindo.filter((z) => z !== t); salvarLista();
        fetch("/api/pregao/remover", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ticker: t }) });
        if (S.ticker === t && S.assistindo.length) carregar(S.assistindo[0]); else renderChips();
        return;
      }
      const b = e.target.closest("[data-t]");
      if (b) { S.dia = ""; carregar(b.dataset.t); }
    });
    $("pg-tf").addEventListener("click", (e) => {
      const b = e.target.closest("[data-m]"); if (!b) return;
      S.minutos = Number(b.dataset.m);
      $("pg-tf").querySelectorAll(".p-pill").forEach((z) => z.classList.toggle("active", z === b));
      recarregarSilencioso();
    });
    $("pg-dia").addEventListener("change", (e) => { S.dia = e.target.value; carregar(S.ticker); });
    window.addEventListener("resize", () => { if (S.aberto) desenharGrafico(); });
  }

  let ligado = false;
  window.Pregao = {
    abrir(tickerPedido) {
      S.aberto = true;
      if (tickerPedido) {
        const tk = tickerPedido.toUpperCase();
        if (!S.assistindo.includes(tk)) { S.assistindo.push(tk); salvarLista(); fetch("/api/pregao/assistir", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tickers: [tk] }) }).catch(() => {}); }
        S.ticker = tk;
      }
      if (!ligado) { ligarEventos(); ligado = true; }
      if (!S.assistindo.length) { S.assistindo = ["PETR4", "VALE3", "ITUB4", "BBDC4"]; salvarLista(); }
      if (!S.es) conectar();
      const t = S.ticker || localStorage.getItem("pg_ticker") || S.assistindo[0];
      renderChips();
      carregar(t);
    },
  };
})();
