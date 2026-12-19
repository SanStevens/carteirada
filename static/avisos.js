/* Tela de Alertas: onde o Carteirada fala com o investidor (WhatsApp, e-mail, bots de fora),
   os avisos em frase de gente e a conversa com o robô da carteira. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const e = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const brl = (v) => "R$ " + Number(v || 0).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const num = (v) => Number(v).toLocaleString("pt-BR", { maximumFractionDigits: 2 });
  const pega = async (u) => { try { return await (await fetch(u, { cache: "no-store" })).json(); } catch (_) { return {}; } };
  const manda = async (u, corpo = {}) => { try { return await (await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) })).json(); } catch (_) { return { ok: false, erro: "O Carteirada não respondeu." }; } };
  const quando = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(iso || ""); return m ? `${m[3]}/${m[2]} ${m[4]}:${m[5]}` : ""; };
  const aviso = (msg, tipo) => window.toast?.(msg, tipo || "ok");

  /* ------------------------------------------------------------------ os tipos de aviso, em frase de investidor */
  const TIPOS = [
    { g: "Preço", id: "preco_alvo", nome: "O preço chegou em um valor", campos: ["ticker", "valor"] },
    { g: "Preço", id: "variacao_dia", nome: "Subiu ou caiu forte no dia", campos: ["ticker", "pct"], pct: 3 },
    { g: "Minha carteira", id: "carteira_dia", nome: "A carteira mexeu no dia", campos: ["pct"], pct: 2 },
    { g: "Minha carteira", id: "noticia_carteira", nome: "Saiu notícia do que eu tenho", campos: ["ticker?"] },
    { g: "Proventos", id: "dividendo_anunciado", nome: "Anunciaram provento", campos: ["ticker?"] },
    { g: "Proventos", id: "data_com_proxima", nome: "A data-com está chegando", campos: ["ticker?"] },
    { g: "Proventos", id: "pagamento_proximo", nome: "O pagamento está chegando", campos: ["ticker?"] },
    { g: "Mercado", id: "crise", nome: "O noticiário de crise esquentou", campos: [] },
    { g: "Mercado", id: "noticia", nome: "Notícia forte de um ativo", campos: ["ticker?"] },
    { g: "Mais", id: "preco_teto", nome: "Chegou perto do preço-teto", campos: ["ticker"] },
    { g: "Mais", id: "fundamento", nome: "O P/L ficou abaixo de um valor", campos: ["ticker?", "pl_max"] },
    { g: "Mais", id: "aumento_dividendo", nome: "Aumentou o dividendo", campos: ["ticker?"] },
    { g: "Mais", id: "reducao_dividendo", nome: "Cortou o dividendo", campos: ["ticker?"] },
    { g: "Mais", id: "alteracao_payout", nome: "Mudou a fatia do lucro distribuída", campos: ["ticker?"] },
    { g: "Mais", id: "demonstracao", nome: "Saiu balanço novo", campos: ["ticker?"] },
    { g: "Mais", id: "cruzamento_tecnico", nome: "As médias se cruzaram no gráfico", campos: ["ticker?"] },
    { g: "Mais", id: "rompimento", nome: "Rompeu topo ou fundo", campos: ["ticker?"] },
    { g: "Mais", id: "volume", nome: "Volume fora do normal", campos: ["ticker?"] },
    { g: "Mais", id: "volatilidade", nome: "Oscilação fora do normal", campos: ["ticker?"] },
  ];
  const NOME_TIPO = Object.fromEntries(TIPOS.map((t) => [t.id, t.nome]));
  const CANAL = { app: "App", whatsapp: "WhatsApp", smtp: "E-mail", email: "E-mail", whatsapp_simulado: "WhatsApp simulado" };

  function frase(rg) {
    const p = rg.parametros || {}, tk = rg.ticker || "";
    if (rg.tipo === "regra_visual") return `${tk ? tk + ": " : ""}${rg.resumo_regra || "regra criada em Estratégias"}`;
    if (rg.tipo === "preco_alvo") return `${tk} ficar ${p.sentido === "abaixo" ? "abaixo" : "acima"} de ${brl(p.valor)}`;
    if (rg.tipo === "variacao_dia") return `${tk} subir ou cair ${num(p.pct || 3)}% ou mais no dia`;
    if (rg.tipo === "carteira_dia") return `A carteira subir ou cair ${num(p.pct || 2)}% ou mais no dia`;
    if (rg.tipo === "fundamento") return `P/L ${tk ? "de " + tk + " " : ""}abaixo de ${num(p.pl_max)}`;
    return `${NOME_TIPO[rg.tipo] || rg.tipo}${tk ? " · " + tk : ""}`;
  }

  /* ------------------------------------------------------------------ estado da tela */
  let W = {}, B = {}, SMTP = null, listaAtual = "disparos", confirmaSair = 0;

  function pintarCanais() {
    const caixas = document.querySelectorAll("#av-canais, #cx-canais");
    if (!caixas.length) return;
    const eu = W.eu || {}, dst = W.destino || {};
    const wEstado = !W.instalado ? ["off", "Falta instalar neste computador"]
      : W.estado === "conectado" ? ["on", dst.id ? `Conectado · fala ${dst.tipo === "eu" ? "no seu próprio número" : dst.tipo === "grupo" ? "no grupo " + (dst.nome || "escolhido") : "na conversa com " + (dst.nome || "a pessoa escolhida")}` : "Conectado. Falta escolher a conversa"]
      : W.estado === "aguardando_leitura" ? ["meio", "Esperando você ler o código no celular"]
      : W.ligada ? ["meio", "Conectando"] : ["off", W.tem_sessao ? "Desligado" : "Ainda não conectado"];
    const s = SMTP && SMTP.config && SMTP.config.host ? SMTP : null;
    const html = `
      <div class="card av-canal"><div class="av-canal-topo"><span class="av-marca">${ICONE.whats}</span><div><h3>WhatsApp</h3><p class="av-estado ${wEstado[0]}"><i></i>${e(wEstado[1])}</p></div></div>
        <p class="av-oque">${W.estado === "conectado" && dst.id ? "Os avisos chegam lá. O que você escrever lá (“comprei 10 PETR4”) entra na carteira e aparece na conversa com o robô, em Alertas." : "Receba os avisos e mande “comprei 10 PETR4” para anotar na carteira."}</p>
        <div class="av-canal-acoes"><button type="button" class="pill-btn ${W.estado === "conectado" && dst.id ? "" : "pill-orange"}" data-av="whats">${W.estado === "conectado" ? (dst.id ? "Trocar conversa" : "Escolher conversa") : "Conectar"}</button>
          ${W.estado === "conectado" && dst.id ? `<button type="button" class="pill-btn" data-av="whats-teste">Enviar teste</button>` : ""}
          ${W.estado === "conectado" || W.tem_sessao ? `<button type="button" class="link-btn av-sair" data-av="whats-sair">${Date.now() - confirmaSair < 6000 ? "Clique de novo para desconectar" : "Desconectar"}</button>` : ""}</div></div>
      <div class="card av-canal"><div class="av-canal-topo"><span class="av-marca">${ICONE.email}</span><div><h3>E-mail</h3><p class="av-estado ${s ? (s.habilitado && s.tem_segredo ? "on" : "meio") : "off"}"><i></i>${s ? e(s.config.usuario || s.config.host) + (s.tem_segredo ? "" : " · falta a senha") : "Ainda não configurado"}</p></div></div>
        <p class="av-oque">Os mesmos avisos, na sua caixa de entrada. A senha fica no cofre do sistema, fora do banco.</p>
        <div class="av-canal-acoes"><button type="button" class="pill-btn ${s ? "" : "pill-orange"}" data-av="email">${s ? "Ajustar" : "Configurar"}</button></div></div>
      <div class="card av-canal"><div class="av-canal-topo"><span class="av-marca">${ICONE.bot}</span><div><h3>Robôs de fora</h3><p class="av-estado ${B.ligado ? "on" : "off"}"><i></i>${B.ligado ? `Aberto · chave termina em ${e(B.final)}${B.pode_lancar ? "" : " · só consulta"}` : "Fechado"}</p></div></div>
        <p class="av-oque">Ligue o seu ChatGPT, Grok, Claude ou um script: ele consulta a carteira e lança compra e venda.</p>
        <div class="av-canal-acoes"><button type="button" class="pill-btn ${B.ligado ? "" : "pill-orange"}" data-av="bots">${B.ligado ? "Ajustar" : "Abrir para um bot"}</button></div></div>`;
    caixas.forEach((c) => { c.innerHTML = html; });
  }
  const ICONE = {
    whats: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20l1.3-4A8 8 0 1 1 8.2 18.8L4 20z"/><path d="M9 9.5c0 3 2.5 5.5 5.5 5.5l1.2-1.4-1.9-1-.8.8c-.9-.4-1.6-1.1-2-2l.8-.8-1-1.900L9 9.5z"/></svg>',
    email: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="M4 7.5l8 6 8-6"/></svg>',
    bot: '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 8V4.500M9 13v1.500M15 13v1.500M2 13v2M22 13v2"/><circle cx="12" cy="3.500" r="1"/></svg>',
  };

  function pintarRegras(regras) {
    const box = $("#av-regras");
    if (!box) return;
    box.innerHTML = (regras || []).length ? `<ul class="av-lista">${regras.map((rg) => `<li>
        <div class="av-frase"><b>${e(frase(rg))}</b><small>${(rg.canal || "app").split("+").map((c) => `<span class="av-chip">${e(CANAL[c] || c)}</span>`).join("")}
          ${rg.ultimo_disparo_em ? `<span class="av-ultimo">avisou em ${e(quando(rg.ultimo_disparo_em))}</span>` : `<span class="av-ultimo">ainda não disparou</span>`}</small></div>
        <button type="button" class="link-btn" data-av-apagar="${rg.id}">Tirar</button></li>`).join("")}</ul>`
      : `<div class="av-vazio"><b>Nenhum aviso criado</b><span>Peça para ser avisado quando um preço chegar onde você quer, quando sair provento ou quando a carteira mexer forte.</span>
          <button type="button" class="pill-btn pill-orange" data-av="criar">Criar o primeiro aviso</button></div>`;
  }

  function pintarDisparos(disparos) {
    const box = $("#alertas-box");
    if (!box) return;
    box.innerHTML = (disparos || []).length ? `<ul class="av-lista av-disparos">${disparos.slice(0, 40).map((a) => `<li class="${a.lido ? "lido" : ""}">
        <span class="av-tk">${e(a.ticker === "CARTEIRA" ? "Carteira" : a.ticker === "MERCADO" ? "Mercado" : a.ticker || "Mercado")}</span>
        <div class="av-frase"><b>${e(a.titulo)}</b><small>${e(a.mensagem)}</small></div><span class="av-hora num">${e(quando(a.criado_em))}</span></li>`).join("")}</ul>`
      : `<div class="av-vazio"><b>Nada disparou ainda</b><span>Quando uma condição acontecer, o aviso aparece aqui e vai para os canais que você escolheu.</span></div>`;
  }

  function pintarEnvios(fila) {
    const box = $("#alertas-fila-box");
    if (!box) return;
    const st = { entregue: ["ok", "Entregue"], aceito_provedor: ["ok", "Aceito pelo servidor"], pendente: ["meio", "Na fila"], enviando: ["meio", "Enviando"], falha: ["ruim", "Não foi"], expirado: ["ruim", "Venceu"], resultado_incerto: ["meio", "Sem confirmação"] };
    box.innerHTML = (fila || []).length ? `<table><thead><tr><th>Por onde</th><th>Aviso</th><th>Situação</th><th class="num">Quando</th></tr></thead><tbody>${fila.map((it) => {
      const s = st[it.status] || ["meio", it.status];
      return `<tr><td>${e(CANAL[it.canal] || it.canal)}</td><td>${e(it.assunto)}${it.ultimo_erro ? `<small class="av-erro">${e(it.ultimo_erro)}</small>` : ""}</td>
        <td><span class="av-sit ${s[0]}">${e(s[1])}</span></td><td class="num">${e(quando(it.atualizado_em))}</td></tr>`;
    }).join("")}</tbody></table>` : `<div class="av-vazio"><b>Nenhum envio ainda</b><span>Cada aviso mandado por WhatsApp ou e-mail aparece aqui, com a situação.</span></div>`;
  }

  function mostrarLista() {
    const d = $("#alertas-box"), f = $("#alertas-fila-box"), b = $("#av-enviar-fila");
    if (d) d.hidden = listaAtual !== "disparos";
    if (f) f.hidden = listaAtual !== "envios";
    if (b) b.hidden = listaAtual !== "envios";
  }

  async function carregar() {
    const [d, df, dc, w, b] = await Promise.all([pega("/api/alertas"), pega("/api/notificacoes/fila?limite=30"), pega("/api/notificacoes/canais"), pega("/api/whatsapp/estado"), pega("/api/bots/estado")]);
    W = w || {}; B = b || {}; SMTP = (dc.canais || {}).smtp || null;
    pintarCanais(); pintarRegras(d.regras); pintarDisparos(d.disparos); pintarEnvios(df.fila); mostrarLista();
    sincronizarConversa();
  }

  /* ------------------------------------------------------------------ conversa com o robô */
  const SUGESTOES = ["comprei 10 PETR4 a 40,50", "recebi 28,30 de PETR4", "proventos", "analisa PETR4", "carteira"];
  function bolha(texto, quem) {
    const c = $("#av-conversa");
    const b = document.createElement("div");
    b.className = "av-bolha " + quem;
    b.textContent = texto;
    c.appendChild(b);
    c.scrollTop = c.scrollHeight;
    return b;
  }
  const ORIGEM = { whatsapp: "pelo WhatsApp", bot: "por um bot" };
  let ultimoVisto = -1, falando = false;
  /* A conversa é uma só: o que você escreveu aqui, no WhatsApp ou o que um bot mandou. Vem do histórico do robô. */
  async function sincronizarConversa(forcar) {
    const c = $("#av-conversa");
    if (!c || falando) return;
    const h = await pega("/api/robo/historico?limite=14");
    if (!h.ok || falando) return;
    const itens = (h.itens || []).slice().reverse();
    const topo = itens.length ? itens[itens.length - 1].id : 0;
    if (!forcar && topo === ultimoVisto) return;
    const primeira = ultimoVisto === -1;
    ultimoVisto = topo;
    c.classList.add("quieto");
    c.innerHTML = "";
    if (!itens.length) bolha("Escreva como você fala. Eu anoto compra e venda, confiro provento com e sem imposto e analiso os números com você, sem recomendar.", "robo");
    for (const it of itens) {
      if (it.origem !== "tela") { const r = document.createElement("span"); r.className = "av-origem"; r.textContent = `${ORIGEM[it.origem] || it.origem} · ${quando(it.quando)}`; c.appendChild(r); }
      bolha(it.texto, "eu");
      bolha(it.resposta, "robo");
    }
    c.scrollTop = c.scrollHeight;
    requestAnimationFrame(() => c.classList.remove("quieto"));
    if (primeira) $("#av-sugestoes").innerHTML = SUGESTOES.map((s) => `<button type="button" class="av-sug">${e(s)}</button>`).join("");
    else if (itens.length && itens[itens.length - 1].origem !== "tela") window.carregarEstado?.();   // chegou coisa de fora: a carteira pode ter mudado
  }
  setInterval(() => { if (!document.hidden && document.getElementById("tab-alertas")?.classList.contains("active")) sincronizarConversa(); }, 4000);
  async function falar(texto) {
    texto = (texto || "").trim();
    if (!texto) return;
    falando = true;
    bolha(texto, "eu");
    const espera = bolha("…", "robo pensando");
    const r = await manda("/api/robo/mensagem", { texto });
    falando = false;
    espera.classList.remove("pensando");
    espera.textContent = r.resposta || r.erro || "Não consegui responder agora.";
    $("#av-conversa").scrollTop = 1e6;
    if (r.lancou) { window.carregarEstado?.(); aviso("Lançamento anotado na carteira."); }
    const h = await pega("/api/robo/historico?limite=1");
    if (h.itens && h.itens[0]) ultimoVisto = h.itens[0].id;
  }

  /* ------------------------------------------------------------------ gaveta: criar aviso */
  function criar(pre = {}) {
    let tipo = pre.tipo || "preco_alvo", sentido = "acima", maisAberto = false;
    const canais = new Set(["app"]);
    if (W.estado === "conectado" && (W.destino || {}).id) canais.add("whatsapp");
    const grupos = [...new Set(TIPOS.map((t) => t.g))];
    const campos = `<div class="av-g" id="av-g"></div><div class="av-campos" id="av-campos"></div>
      <div class="av-onde fld-wide"><span class="av-rot">Onde avisar</span><div class="av-chips" id="av-onde"></div><p class="av-dica" id="av-onde-dica"></p></div>
      <details class="av-finos fld-wide"><summary>Ajustes finos</summary>
        <label class="fld"><span>Esperar entre um aviso e outro, em minutos</span><input name="intervalo_min" type="number" min="1" value="60" inputmode="numeric"></label>
        <label class="fld"><span>Não avisar neste horário</span><input name="horario_silencioso" placeholder="22:00-07:00"></label></details>`;
    window.abrirGaveta({
      titulo: "Criar aviso", ajuda: "Escolha o que você quer saber. O Carteirada confere sozinho e avisa uma vez quando acontecer.", campos, enviar: "Criar aviso",
      aoAbrir: (d, form) => {
        const pintaTipos = () => {
          $("#av-g", d).innerHTML = grupos.map((g) => g === "Mais" && !maisAberto && !TIPOS.find((t) => t.id === tipo && t.g === "Mais")
            ? `<button type="button" class="link-btn av-mais" data-mais>Mais tipos de aviso</button>`
            : `<div class="av-grupo"><span class="av-rot">${e(g)}</span><div class="av-chips">${TIPOS.filter((t) => t.g === g).map((t) => `<button type="button" class="av-chip-b ${t.id === tipo ? "active" : ""}" data-tipo="${t.id}">${e(t.nome)}</button>`).join("")}</div></div>`).join("");
        };
        const pintaCampos = () => {
          const t = TIPOS.find((x) => x.id === tipo), tem = (c) => t.campos.includes(c), v = (n) => e(form[n]?.value || "");
          const tk = v("ticker") || e(pre.ticker || "");
          $("#av-campos", d).innerHTML = [
            tem("ticker") || tem("ticker?") ? `<label class="fld ${tem("valor") || tem("pct") || tem("pl_max") ? "" : "fld-wide"}"><span>${tem("ticker") ? "Ativo" : "Ativo (vazio vale para todos os seus)"}</span><input name="ticker" placeholder="PETR4" value="${tk}" autocapitalize="characters" style="text-transform:uppercase"></label>` : "",
            tem("valor") ? `<label class="fld"><span>Preço, em R$</span><input name="valor" type="number" step="any" min="0" inputmode="decimal" placeholder="42,00" value="${v("valor")}"></label>
              <div class="lc-tipo fld-wide" id="av-sentido"><button type="button" class="${sentido === "acima" ? "active" : ""}" data-sentido="acima">Quando passar para cima</button><button type="button" class="${sentido === "abaixo" ? "active" : ""}" data-sentido="abaixo">Quando cair abaixo</button></div>` : "",
            tem("pct") ? `<label class="fld ${tem("ticker") ? "" : "fld-wide"}"><span>A partir de quantos % no dia</span><input name="pct" type="number" step="any" min="0" inputmode="decimal" value="${v("pct") || t.pct}"></label>` : "",
            tem("pl_max") ? `<label class="fld"><span>P/L abaixo de</span><input name="pl_max" type="number" step="any" min="0" inputmode="decimal" value="${v("pl_max") || 8}"></label>` : "",
            tipo === "crise" ? `<p class="av-dica fld-wide">Avisa quando um tema de risco (dólar, juros, guerra, fiscal) aparece em muitas notícias em poucos dias, e mostra quanto um cenário de crise pesaria na sua carteira. É simulação, não previsão.</p>` : "",
          ].join("");
        };
        const pintaOnde = () => {
          const wOk = W.estado === "conectado" && (W.destino || {}).id, mOk = SMTP && SMTP.habilitado && SMTP.tem_segredo;
          $("#av-onde", d).innerHTML = [["app", "No app", true], ["whatsapp", "WhatsApp", wOk], ["smtp", "E-mail", mOk]].map(([id, nome, ok]) =>
            `<button type="button" class="av-chip-b ${canais.has(id) ? "active" : ""}" data-canal="${id}" ${id === "app" ? "disabled" : ""}>${nome}${ok ? "" : " (falta conectar)"}</button>`).join("")
            + (canais.has("smtp") ? `<label class="fld fld-wide av-para"><span>Mandar para o e-mail</span><input name="destino" type="email" placeholder="voce@exemplo.com" value="${e(form.destino?.value || (SMTP?.config?.usuario || ""))}"></label>` : "");
          $("#av-onde-dica", d).textContent = canais.has("whatsapp") && !wOk ? "O aviso fica guardado e sai quando o WhatsApp estiver conectado." : canais.has("smtp") && !mOk ? "Configure o e-mail no cartão E-mail para o envio funcionar." : "";
        };
        pintaTipos(); pintaCampos(); pintaOnde();
        d.addEventListener("click", (ev) => {
          const t = ev.target.closest("[data-tipo]"), s = ev.target.closest("[data-sentido]"), c = ev.target.closest("[data-canal]");
          if (ev.target.closest("[data-mais]")) { maisAberto = true; pintaTipos(); }
          if (t) { tipo = t.dataset.tipo; pintaTipos(); pintaCampos(); }
          if (s) { sentido = s.dataset.sentido; d.querySelectorAll("[data-sentido]").forEach((b) => b.classList.toggle("active", b === s)); }
          if (c && c.dataset.canal !== "app") { canais.has(c.dataset.canal) ? canais.delete(c.dataset.canal) : canais.add(c.dataset.canal); pintaOnde(); }
        });
      },
      aoEnviar: async (v, d) => {
        const parametros = {};
        if (tipo === "preco_alvo") Object.assign(parametros, { valor: Number(String(v.valor || "").replace(",", ".")), sentido });
        if (v.pct) parametros.pct = Number(String(v.pct).replace(",", "."));
        if (tipo === "fundamento") parametros.pl_max = Number(v.pl_max);
        const r = await manda("/api/alertas/regras", { tipo, ticker: (v.ticker || "").trim().toUpperCase(), parametros, canal: ["app", "whatsapp", "smtp"].filter((c) => canais.has(c)).join("+"),
          destino: canais.has("smtp") ? (v.destino || "") : "", intervalo_min: Number(v.intervalo_min) || 60, horario_silencioso: v.horario_silencioso || "" });
        if (!r.ok) { d.erro(r.erro || "Não deu para criar o aviso."); return false; }
        await manda("/api/alertas/avaliar");
        aviso("Aviso criado.");
        carregar();
      },
    });
  }

  /* ------------------------------------------------------------------ gaveta: WhatsApp */
  function abrirWhats() {
    let timer = null, modo = "", lista = null, filtro = "", pareando = false;
    const d = window.abrirGaveta({
      titulo: "WhatsApp", ajuda: "O Carteirada entra no seu WhatsApp como um aparelho conectado, igual ao WhatsApp Web, e só fala na conversa que você escolher.",
      campos: `<div class="wz fld-wide" id="wz"></div>`, enviar: "Concluir", aoEnviar: async () => { carregar(); },
      aoAbrir: (dlg) => {
        const box = $("#wz", dlg);
        const pinta = async () => {
          W = await pega("/api/whatsapp/estado");
          if (!dlg.isConnected) return;
          const chave = [W.instalado, W.ligada, W.estado, W.codigo, (W.destino || {}).id, modo, (W.qr_imagem || "").slice(400, 432) + (W.qr_imagem || "").slice(-32)].join("|");
          if (box.dataset.chave === chave) return;
          box.dataset.chave = chave;
          if (!W.instalado) {
            box.innerHTML = `<div class="wz-passo"><b>Falta um passo neste computador</b><p>A parte que fala com o WhatsApp é uma biblioteca separada (Baileys) e ainda não foi instalada. Na pasta do Carteirada, rode uma vez:</p>
              <code class="wz-cmd">${e(W.comando_instalar || "npm install --prefix whatsapp")}</code><p>Depois volte aqui: esta tela percebe sozinha.</p></div>`;
          } else if (!W.ligada) {
            box.innerHTML = `<div class="wz-passo"><b>${W.tem_sessao ? "O WhatsApp está desligado" : "Vamos conectar"}</b><p>${W.tem_sessao ? "Você já conectou antes. É só ligar de novo." : "Você vai ler um código com o celular, como no WhatsApp Web."}</p>
              <button type="button" class="pill-btn pill-orange" data-wz="ligar">${W.tem_sessao ? "Ligar o WhatsApp" : "Começar"}</button></div>`;
          } else if (W.estado === "conectado") {
            const dst = W.destino || {}, op = W.opcoes || {}, eu = W.eu || {};
            if (!lista) { const r = await pega("/api/whatsapp/conversas"); lista = r.conversas || []; W.minha = (r.eu || {}).conversa; }
            if (!modo) modo = dst.tipo || "eu";
            const itens = lista.filter((c) => (modo === "grupo") === !!c.grupo).filter((c) => !filtro || c.nome.toLowerCase().includes(filtro)).slice(0, 60);
            box.innerHTML = `<p class="wz-ok"><i></i>Conectado${eu.nome ? " como " + e(eu.nome) : ""}${eu.numero ? " · +" + e(eu.numero) : ""}</p>
              ${dst.id ? `<p class="wz-uso">Falando agora ${dst.tipo === "eu" ? "no <b>seu próprio número</b>" : dst.tipo === "grupo" ? "no grupo <b>" + e(dst.nome) + "</b>" : "na conversa com <b>" + e(dst.nome) + "</b>"}. Para trocar, escolha outra abaixo.</p>` : ""}
              <span class="av-rot">Em qual conversa o Carteirada fala</span>
              <div class="lc-tipo" id="wz-modo"><button type="button" class="${modo === "eu" ? "active" : ""}" data-modo="eu">No meu número</button><button type="button" class="${modo === "grupo" ? "active" : ""}" data-modo="grupo">Em um grupo</button><button type="button" class="${modo === "pessoa" ? "active" : ""}" data-modo="pessoa">Em uma conversa</button></div>
              ${modo === "eu" ? `<div class="wz-passo"><p>Os avisos chegam na conversa “você mesmo” do WhatsApp, e é lá que você escreve para o robô. Ninguém mais vê.</p>
                  <button type="button" class="pill-btn ${dst.tipo === "eu" ? "" : "pill-orange"}" data-wz="eu">${dst.tipo === "eu" ? "É a conversa em uso" : "Usar o meu número"}</button></div>`
                : `<input class="wz-busca" placeholder="${modo === "grupo" ? "Procurar grupo" : "Procurar conversa"}" value="${e(filtro)}" aria-label="Procurar">
                  <ul class="wz-lista">${itens.map((c) => `<li><button type="button" class="${c.id === dst.id ? "active" : ""}" data-conversa="${e(c.id)}" data-nome="${e(c.nome)}">${e(c.nome)}${c.id === dst.id ? "<small>em uso</small>" : ""}</button></li>`).join("") || `<li class="wz-nada">${modo === "grupo" ? "Nenhum grupo encontrado." : "As conversas aparecem aqui conforme chegam mensagens novas."}</li>`}</ul>
                  ${modo === "grupo" ? `<div class="wz-novo"><input name="wz_grupo" placeholder="Nome do grupo novo" value="Carteirada" aria-label="Nome do grupo novo"><button type="button" class="pill-btn" data-wz="grupo">Criar grupo só meu</button></div>` : ""}`}
              ${dst.id ? `<div class="wz-opcoes"><span class="av-rot">Como o robô se comporta</span>
                <label class="wz-liga"><input type="checkbox" data-op="comandos" ${op.comandos ? "checked" : ""}><span>Entender o que eu escrevo nessa conversa (comprei, vendi, recebi)</span></label>
                ${dst.tipo === "grupo" || dst.tipo === "pessoa" ? `<label class="wz-liga"><input type="checkbox" data-op="outras_pessoas" ${op.outras_pessoas ? "checked" : ""}><span>Aceitar comandos de outras pessoas dessa conversa</span></label>` : ""}
                <label class="wz-liga"><input type="checkbox" data-op="esconder_valores" ${op.esconder_valores ? "checked" : ""}><span>Esconder os valores em reais da carteira nos avisos automáticos</span></label></div>
                <div class="wz-rodape"><button type="button" class="pill-btn" data-wz="teste">Enviar um teste</button><button type="button" class="link-btn" data-wz="sair">Desconectar este computador</button></div>` : ""}`;
          } else if (W.estado === "aguardando_leitura" && W.codigo) {
            box.innerHTML = `<div class="wz-passo"><b>Digite este código no celular</b><div class="wz-codigo num">${e(W.codigo.slice(0, 4))}<i></i>${e(W.codigo.slice(4))}</div>
              <ol class="wz-como"><li>Abra o WhatsApp no celular</li><li>Aparelhos conectados › Conectar um aparelho</li><li>Toque em “Conectar com número de telefone” e digite o código</li></ol></div>`;
          } else if (W.estado === "aguardando_leitura" && W.qr_imagem) {
            box.innerHTML = `<div class="wz-passo wz-qr"><img src="${W.qr_imagem}" alt="Código para ler com o WhatsApp" width="240" height="240">
              <ol class="wz-como"><li>Abra o WhatsApp no celular</li><li>Aparelhos conectados › Conectar um aparelho</li><li>Aponte a câmera para este código</li></ol>
              <div class="wz-novo"><input name="wz_numero" inputmode="numeric" placeholder="5511999998888" aria-label="Seu número com DDI e DDD"><button type="button" class="pill-btn" data-wz="parear">Prefiro digitar um código</button></div></div>`;
          } else {
            box.innerHTML = `<div class="wz-passo"><b>${W.estado === "reconectando" ? "Reconectando" : "Ligando"}</b><p>${e(W.motivo || "Só um instante.")}</p></div>`;
          }
        };
        const refaz = () => { box.dataset.chave = ""; return pinta(); };
        pinta();
        timer = setInterval(() => { if (!box.contains(document.activeElement) || document.activeElement.tagName !== "INPUT") pinta(); }, 2000);
        dlg.addEventListener("close", () => clearInterval(timer));
        dlg.addEventListener("input", (ev) => {
          if (ev.target.classList.contains("wz-busca")) { filtro = ev.target.value.trim().toLowerCase(); const pos = ev.target.selectionStart; refaz().then(() => { const b = $(".wz-busca", dlg); if (b) { b.focus(); b.setSelectionRange(pos, pos); } }); }
        });
        dlg.addEventListener("change", async (ev) => {
          const op = ev.target.dataset.op;
          if (op) { await manda("/api/whatsapp/opcoes", { [op]: ev.target.checked }); aviso("Preferência guardada."); }
        });
        dlg.addEventListener("click", async (ev) => {
          const m = ev.target.closest("[data-modo]"), c = ev.target.closest("[data-conversa]"), a = ev.target.closest("[data-wz]");
          if (m) { modo = m.dataset.modo; filtro = ""; return refaz(); }
          if (c) { const r = await manda("/api/whatsapp/destino", { id: c.dataset.conversa, nome: c.dataset.nome, tipo: modo }); if (!r.ok) return d.erro(r.erro); aviso(`Avisos em ${c.dataset.nome}.`); return refaz(); }
          if (!a || pareando) return;
          const ac = a.dataset.wz;
          d.erro("");
          if (ac === "ligar") { a.disabled = true; a.textContent = "Ligando…"; const r = await manda("/api/whatsapp/ligar"); if (!r.ok) d.erro(r.erro); return refaz(); }
          if (ac === "eu") { const r = await manda("/api/whatsapp/destino", { id: W.minha || "", nome: "Meu número", tipo: "eu" }); if (!r.ok) return d.erro(r.erro); aviso("Avisos no seu próprio número."); return refaz(); }
          if (ac === "grupo") { a.disabled = true; const r = await manda("/api/whatsapp/grupo", { nome: $("[name=wz_grupo]", dlg).value }); if (!r.ok) { a.disabled = false; return d.erro(r.erro || "Não deu para criar o grupo."); } lista = null; aviso("Grupo criado e escolhido."); return refaz(); }
          if (ac === "parear") { pareando = true; a.textContent = "Pedindo o código…"; const r = await manda("/api/whatsapp/parear", { numero: $("[name=wz_numero]", dlg).value }); pareando = false; if (!r.ok) { a.textContent = "Prefiro digitar um código"; return d.erro(r.erro || "Não deu para gerar o código."); } return refaz(); }
          if (ac === "teste") { const r = await manda("/api/whatsapp/teste"); return r.ok ? aviso("Teste enviado. Confira no WhatsApp.") : d.erro(r.erro || "O teste não saiu."); }
          if (ac === "sair") {
            if (!a.dataset.confirma) { a.dataset.confirma = "1"; a.textContent = "Clique de novo para desconectar"; return; }
            await manda("/api/whatsapp/desconectar"); lista = null; modo = ""; aviso("WhatsApp desconectado deste computador."); return refaz();
          }
        });
      },
    });
    return d;
  }

  /* ------------------------------------------------------------------ gaveta: e-mail */
  function abrirEmail() {
    const c = (SMTP && SMTP.config) || {};
    let seg = c.seguranca || "starttls";
    const campos = `<label class="fld fld-wide"><span>Seu e-mail (quem envia)</span><input name="usuario" type="email" placeholder="voce@gmail.com" value="${e(c.usuario || "")}"></label>
      <label class="fld"><span>Servidor de envio</span><input name="host" placeholder="smtp.gmail.com" value="${e(c.host || "")}"></label>
      <label class="fld"><span>Porta</span><input name="porta" type="number" inputmode="numeric" value="${e(c.porta || 587)}"></label>
      <div class="lc-tipo fld-wide" id="em-seg"><button type="button" class="${seg === "starttls" ? "active" : ""}" data-seg="starttls" data-porta="587">Porta 587 (o mais comum)</button><button type="button" class="${seg === "tls" ? "active" : ""}" data-seg="tls" data-porta="465">Porta 465</button></div>
      <label class="fld fld-wide"><span>Senha de aplicativo${SMTP && SMTP.tem_segredo ? " (em branco mantém a que já está guardada)" : ""}</span><input name="segredo" type="password" autocomplete="new-password" placeholder="${SMTP && SMTP.tem_segredo ? "guardada no cofre do sistema" : "a senha criada no seu provedor para aplicativos"}"></label>
      <p class="av-dica fld-wide">No Gmail e no Outlook a senha normal não funciona aqui: crie uma “senha de app” na conta. Ela vai para o cofre do sistema (Keychain), nunca para o banco.</p>
      <label class="fld fld-wide"><span>Mandar o teste para</span><input name="destino_teste" type="email" placeholder="voce@gmail.com" value="${e(c.usuario || "")}"></label>
      <p class="em-status fld-wide" id="em-status" role="status"></p>`;
    window.abrirGaveta({
      titulo: "E-mail", ajuda: "O Carteirada envia os avisos pela sua própria conta de e-mail, direto deste computador.", campos, enviar: "Salvar",
      extra: `<button type="button" class="pill-btn" data-em="con">Testar conexão</button><button type="button" class="pill-btn" data-em="envio">Enviar teste</button>`,
      aoAbrir: (d, form) => {
        const st = $("#em-status", d);
        const corpo = () => ({ config: { host: form.host.value.trim(), porta: Number(form.porta.value || 587), seguranca: seg, usuario: form.usuario.value.trim() }, segredo: form.segredo.value || null });
        d.addEventListener("click", async (ev) => {
          const s = ev.target.closest("[data-seg]"), t = ev.target.closest("[data-em]");
          if (s) { seg = s.dataset.seg; form.porta.value = s.dataset.porta; d.querySelectorAll("[data-seg]").forEach((b) => b.classList.toggle("active", b === s)); }
          if (!t) return;
          const envio = t.dataset.em === "envio";
          if (envio && !form.destino_teste.value) { st.className = "em-status fld-wide ruim"; st.textContent = "Informe para qual e-mail mandar o teste."; return; }
          st.className = "em-status fld-wide"; st.textContent = envio ? "Enviando o teste…" : "Testando a conexão…";
          const r = await manda(envio ? "/api/notificacoes/smtp/enviar-teste" : "/api/notificacoes/smtp/testar-conexao", { ...corpo(), ...(envio ? { destino: form.destino_teste.value } : {}) });
          st.className = "em-status fld-wide " + (r.ok ? "ok" : "ruim"); st.textContent = r.ok ? r.mensagem : (r.erro || "Não funcionou.");
        });
        d._seg = () => seg;
      },
      aoEnviar: async (v, d) => {
        const r = await manda("/api/notificacoes/canais", { canal: "smtp", habilitado: true, config: { host: (v.host || "").trim(), porta: Number(v.porta || 587), seguranca: d._seg(), usuario: (v.usuario || "").trim() }, segredo: v.segredo || null });
        if (!r.ok) { d.erro(r.erro || "Não deu para salvar."); return false; }
        aviso("E-mail salvo. A senha ficou no cofre do sistema.");
        carregar();
      },
    });
  }

  /* ------------------------------------------------------------------ gaveta: robôs de fora */
  function abrirBots() {
    const base = location.origin;
    const exemplo = (chave) => `curl ${base}/api/bot/acao \\\n  -H "Authorization: Bearer ${chave}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"acao":"compra","ticker":"PETR4","quantidade":10,"preco":40.50}'`;
    const d = window.abrirGaveta({
      titulo: "Robôs de fora", ajuda: "Para ligar o seu próprio bot (ChatGPT, Grok, Claude, um script). Ele consulta a carteira e anota compra e venda. É anotação: o Carteirada não manda ordem para corretora.",
      campos: `<div class="bz fld-wide" id="bz"></div>`, enviar: "Concluir", aoEnviar: async () => { carregar(); },
      aoAbrir: (dlg) => {
        const box = $("#bz", dlg);
        let chave = "";
        const pinta = () => {
          const k = chave || "SUA_CHAVE";
          box.innerHTML = !B.ligado ? `<div class="wz-passo"><b>A porta está fechada</b><p>Nenhum programa de fora consegue mexer na carteira. Para abrir, gere uma chave e entregue só ao bot em que você confia.</p>
              <button type="button" class="pill-btn pill-orange" data-bz="chave">Gerar chave</button></div>`
            : `${chave ? `<div class="bz-chave"><span class="av-rot">Sua chave (aparece só agora, copie)</span><code class="wz-cmd" id="bz-k">${e(chave)}</code><button type="button" class="pill-btn" data-bz="copiar">Copiar chave</button></div>`
                : `<p class="wz-ok"><i></i>Aberta · chave termina em ${e(B.final)} · criada em ${e(quando(B.criada_em))}</p>`}
              <label class="wz-liga"><input type="checkbox" data-bz-op ${B.pode_lancar ? "checked" : ""}><span>Deixar o bot lançar compra e venda (desligado, ele só consulta)</span></label>
              <span class="av-rot">Jeito 1 · Chamada direta (qualquer bot ou script)</span><pre class="wz-cmd bz-pre">${e(exemplo(k))}</pre>
              <p class="av-dica">Ações: compra, venda, carteira, posicao, cotacao, proventos, conferir_provento, analisar, desfazer e mensagem (uma frase, como no WhatsApp).</p>
              <span class="av-rot">Jeito 2 · MCP (Claude, Cursor e apps que usam MCP)</span><pre class="wz-cmd bz-pre">${e(`Endereço: ${base}/mcp\nCabeçalho: Authorization: Bearer ${k}`)}</pre>
              <p class="av-dica">Se o app só aceita MCP por linha de comando, use o arquivo ferramentas/mcp_carteirada.py com a chave na variável CARTEIRADA_CHAVE.</p>
              <div class="wz-rodape"><button type="button" class="pill-btn" data-bz="chave">Trocar a chave</button><button type="button" class="link-btn" data-bz="fechar">Fechar a porta</button></div>`;
        };
        pinta();
        dlg.addEventListener("change", async (ev) => { if (ev.target.matches("[data-bz-op]")) { B = await manda("/api/bots/opcoes", { pode_lancar: ev.target.checked }); aviso(B.pode_lancar ? "O bot pode lançar compra e venda." : "O bot ficou só em consulta."); } });
        dlg.addEventListener("click", async (ev) => {
          const a = ev.target.closest("[data-bz]");
          if (!a) return;
          if (a.dataset.bz === "chave") { if (B.ligado && !a.dataset.confirma) { a.dataset.confirma = "1"; a.textContent = "Clique de novo: a chave antiga para de funcionar"; return; } const r = await manda("/api/bots/chave"); chave = r.chave || ""; B = r; pinta(); }
          if (a.dataset.bz === "copiar") { try { await navigator.clipboard.writeText(chave); aviso("Chave copiada."); } catch (_) { const k = $("#bz-k", dlg), s = getSelection(), rg = document.createRange(); rg.selectNodeContents(k); s.removeAllRanges(); s.addRange(rg); aviso("Selecionei a chave: copie com Ctrl+C."); } }
          if (a.dataset.bz === "fechar") { if (!a.dataset.confirma) { a.dataset.confirma = "1"; a.textContent = "Clique de novo para fechar"; return; } B = await manda("/api/bots/desligar"); chave = ""; aviso("Porta fechada. A chave parou de funcionar."); pinta(); }
        });
      },
    });
    return d;
  }

  /* ------------------------------------------------------------------ eventos da tela */
  document.addEventListener("click", async (ev) => {
    const tela = ev.target.closest("#tab-alertas, #cx-canais");
    if (!tela) return;
    const a = ev.target.closest("[data-av]"), ap = ev.target.closest("[data-av-apagar]"), l = ev.target.closest("[data-av-lista]"), s = ev.target.closest(".av-sug");
    if (ev.target.closest("#av-criar") || (a && a.dataset.av === "criar")) return criar();
    if (a && a.dataset.av === "whats") return abrirWhats();
    if (a && a.dataset.av === "email") return abrirEmail();
    if (a && a.dataset.av === "bots") return abrirBots();
    if (a && a.dataset.av === "whats-sair") {
      if (Date.now() - confirmaSair > 6000) { confirmaSair = Date.now(); a.textContent = "Clique de novo para desconectar"; return; }
      confirmaSair = 0;
      await manda("/api/whatsapp/desconectar");
      aviso("WhatsApp desconectado deste computador. Para voltar, clique em Conectar.");
      return carregar();
    }
    if (a && a.dataset.av === "whats-teste") { const r = await manda("/api/whatsapp/teste"); return aviso(r.ok ? "Teste enviado. Confira no WhatsApp." : (r.erro || "O teste não saiu."), r.ok ? "ok" : "erro"); }
    if (ap) {
      if (!ap.dataset.confirma) { ap.dataset.confirma = "1"; ap.textContent = "Tirar mesmo?"; return; }
      await fetch("/api/alertas/regras/" + ap.dataset.avApagar, { method: "DELETE" });
      return carregar();
    }
    if (l) { listaAtual = l.dataset.avLista; tela.querySelectorAll("[data-av-lista]").forEach((b) => b.classList.toggle("active", b === l)); return mostrarLista(); }
    if (s) return falar(s.textContent);
    if (ev.target.closest("#av-enviar-fila")) { const r = await manda("/api/notificacoes/fila/processar"); aviso(r.ok === false ? (r.erro || "Não deu para enviar agora.") : `${r.aceitos || 0} enviado${r.aceitos === 1 ? "" : "s"}, ${r.falhas || 0} com problema.`); return carregar(); }
  });
  document.addEventListener("submit", (ev) => {
    if (ev.target.id !== "av-envio") return;
    ev.preventDefault();
    const c = ev.target.texto;
    falar(c.value); c.value = ""; c.focus();
  });

  window.carregarAlertas = carregar;
  window.Avisos = { criar: (pre) => { carregar().then(() => criar(pre || {})); }, carregar };
  if (document.getElementById("tab-alertas")?.classList.contains("active")) carregar();
})();
