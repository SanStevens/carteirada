/* Conexões: a IA, os canais de aviso, o token brapi e a memória da bolsa, num lugar só. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const e = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pega = async (u) => { try { return await (await fetch(u, { cache: "no-store" })).json(); } catch (_) { return {}; } };
  const manda = async (u, corpo = {}) => { try { return await (await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) })).json(); } catch (_) { return { ok: false, erro: "O Carteirada não respondeu. Ele está aberto?" }; } };
  const aviso = (msg, tipo) => window.toast?.(msg, tipo || "ok");
  const svg = (d) => `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const IC = {
    ia: svg('<path d="M12 3l1.8 4.7L18.500 9.500l-4.700 1.800L12 16l-1.800-4.700L5.500 9.500l4.700-1.800z"/><path d="M18.500 15.500l.8 2.200 2.200.8-2.200.8-.8 2.200-.8-2.200-2.200-.8 2.200-.8z"/>'),
    preco: svg('<path d="M4 19V5M4 19h16"/><path d="M7.500 15l3.500-4 3 2.500 4.500-6"/>'),
    bolsa: svg('<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.700 3.100 3 7 3s7-1.300 7-3V6"/><path d="M5 12v6c0 1.700 3.100 3 7 3s7-1.300 7-3v-6"/>'),
    guia: svg('<circle cx="12" cy="12" r="9"/><path d="M15.500 8.500l-2 5-5 2 2-5z"/>'),
    termos: svg('<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><path d="M10 12h5M10 16h5"/>'),
  };
  let P = [], C = {}, BOLSA = {}, testeIA = null;

  const provedor = (id) => P.find((x) => x.id === id) || null;
  const inteiro = (n) => Number(n || 0).toLocaleString("pt-BR");

  async function carregar() {
    const [p, o] = await Promise.all([pega("/api/ia/provedores"), pega("/api/onboarding")]);
    P = p.provedores || [];
    C = p.configs || {};
    BOLSA = o.bolsa || {};
    pintar();
    window.Avisos?.carregar();          // WhatsApp, e-mail e robôs de fora: os mesmos cartões da tela de Alertas
  }

  function pintar() {
    const box = $("#cx-tela");
    if (!box) return;
    const at = provedor(C.ai_provider);
    const iaEstado = at ? ["on", `Ligada · ${at.nome}${C.ai_model ? " · " + C.ai_model : ""}`] : ["off", "Desligada"];
    const b = BOLSA;
    const bolsaEstado = b.completo ? ["on", `Completa · ${inteiro(b.anos_prontos)} anos · ${inteiro(b.ativos)} ativos`]
      : b.anos_prontos ? ["meio", `Baixando · ${String(b.progresso_pct ?? 0).replace(".", ",")}% · ${b.usavel ? "já dá para usar" : "preparando os anos mais recentes"}`]
      : ["off", "Ainda não começou"];
    box.innerHTML = `
      <p class="cx-intro">Nada aqui é obrigatório. Preços, balanços e proventos vêm de fontes públicas (B3, CVM, Banco Central). Aqui você liga os extras, e tudo fica salvo só neste computador.</p>
      <div class="card cx-ia">
        <div class="cx-ia-texto">
          <div class="av-canal-topo"><span class="av-marca">${IC.ia}</span><div><h3>Inteligência artificial</h3><p class="av-estado ${iaEstado[0]}"><i></i>${e(iaEstado[1])}</p></div></div>
          <p class="av-oque">Entende mensagem solta no robô (“peguei dez do Itaú ontem”), responde no Impacto agora e analisa os números com você. Não recomenda compra nem venda.</p>
          <div class="av-canal-acoes"><button type="button" class="pill-btn ${at ? "" : "pill-orange"}" data-cx="ia">${at ? "Trocar ou ajustar" : "Conectar uma IA"}</button>
            ${at ? `<button type="button" class="pill-btn" data-cx="ia-testar">Testar</button><button type="button" class="link-btn av-sair" data-cx="ia-desligar">Desligar</button>` : ""}</div>
          <p class="em-status ${testeIA ? (testeIA.ok ? "ok" : "ruim") : ""}" id="cx-ia-status" role="status">${testeIA ? e(testeIA.texto) : ""}</p>
        </div>
        <div class="cx-quais"><p class="cx-quais-titulo">Funciona com</p>
          <div class="cx-quais-lista">${P.map((p) => `<button type="button" class="${at && at.id === p.id ? "active" : ""}" data-cx-prov="${e(p.id)}"><b>${e(p.nome)}</b><small>${e(p.onde)}</small></button>`).join("")}</div></div>
      </div>
      <div class="av-canais" id="cx-canais"></div>
      <div class="av-canais">
        <div class="card av-canal"><div class="av-canal-topo"><span class="av-marca">${IC.preco}</span><div><h3>Preço da sua conta brapi</h3><p class="av-estado ${C.brapi_token_configurado ? "on" : "off"}"><i></i>${C.brapi_token_configurado ? "Token guardado" : "Sem token"}</p></div></div>
          <p class="av-oque">Para quem já tem conta na brapi: mostra o preço dela ao lado do preço público, para comparar. Sem token o app funciona igual.</p>
          <div class="av-canal-acoes"><button type="button" class="pill-btn" data-cx="brapi">${C.brapi_token_configurado ? "Trocar o token" : "Colocar o token"}</button>
            ${C.brapi_token_configurado ? `<button type="button" class="link-btn av-sair" data-cx="brapi-tirar">Tirar</button>` : ""}</div></div>
        <div class="card av-canal"><div class="av-canal-topo"><span class="av-marca">${IC.bolsa}</span><div><h3>Memória da bolsa</h3><p class="av-estado ${bolsaEstado[0]}"><i></i>${e(bolsaEstado[1])}</p></div></div>
          <p class="av-oque">A história inteira dos pregões da B3 fica guardada neste computador. É ela que deixa as telas rápidas e funcionando sem internet.</p>
          <div class="av-canal-acoes"><button type="button" class="pill-btn" data-cx="bolsa">Ver o andamento</button></div></div>
        <div class="card av-canal"><div class="av-canal-topo"><span class="av-marca">${IC.guia}</span><div><h3>Primeiros passos</h3><p class="av-estado on"><i></i>Já feitos neste computador</p></div></div>
          <p class="av-oque">A apresentação de quando o Carteirada abre pela primeira vez: como começar a carteira e o que está sendo baixado.</p>
          <div class="av-canal-acoes"><button type="button" class="pill-btn" data-cx="guia">Ver de novo</button></div></div>
        <div class="card av-canal"><div class="av-canal-topo"><span class="av-marca">${IC.termos}</span><div><h3>Termos e privacidade</h3><p class="av-estado on"><i></i>Seus dados ficam neste computador</p></div></div>
          <p class="av-oque">O que o Carteirada é e o que não é (não recomenda investimento), de onde vêm os dados, o que fica guardado aqui e o que sai quando você liga IA, WhatsApp ou e-mail.</p>
          <div class="av-canal-acoes"><button type="button" class="pill-btn" data-cx="legal-termos">Termos de uso</button><button type="button" class="pill-btn" data-cx="legal-privacidade">Privacidade</button></div></div>
      </div>`;
  }

  /* ------------------------------------------------------------------ gaveta: a IA */
  function abrirIA(pre) {
    let prov = (pre && provedor(pre) ? pre : "") || C.ai_provider || "ollama";
    if (!provedor(prov)) prov = (P[0] || {}).id;
    let modelos = [];
    const campos = `<div class="cx-quais-lista cx-escolha fld-wide" id="cx-escolha" role="group" aria-label="De quem é a IA">${P.map((p) => `<button type="button" data-prov="${e(p.id)}"><b>${e(p.nome)}</b><small>${e(p.onde)}</small></button>`).join("")}</div>
      <label class="fld fld-wide" id="cx-f-base"><span>Endereço do serviço</span><input name="base_url" autocomplete="off" spellcheck="false"></label>
      <label class="fld fld-wide" id="cx-f-chave"><span></span><input name="api_key" type="password" autocomplete="new-password" spellcheck="false"></label>
      <p class="av-dica fld-wide" id="cx-dica"></p>
      <label class="fld fld-wide"><span>Modelo</span><input name="model" autocomplete="off" spellcheck="false" placeholder="Busque os modelos ou escreva o nome"></label>
      <div class="cx-modelos fld-wide" id="cx-modelos" hidden></div>
      <p class="em-status fld-wide" id="cx-status" role="status"></p>`;
    window.abrirGaveta({
      titulo: "Inteligência artificial", ajuda: "Escolha de quem é a IA, cole a chave, busque os modelos e teste antes de salvar.", campos, enviar: "Salvar e ligar",
      extra: `<button type="button" class="pill-btn" data-cxa="modelos">Buscar modelos</button><button type="button" class="pill-btn" data-cxa="testar">Testar</button>`,
      aoAbrir: (d, form) => {
        const st = $("#cx-status", d), lista = $("#cx-modelos", d);
        const dizer = (txt, tom) => { st.className = "em-status fld-wide " + (tom || ""); st.textContent = txt; };
        const corpo = () => ({ provider: prov, base_url: $("#cx-f-base", d).hidden ? "" : form.base_url.value.trim(), api_key: form.api_key.value.trim(), model: form.model.value.trim() });
        const pintarModelos = () => {
          const f = form.model.value.trim().toLowerCase();
          const ver = modelos.filter((m) => !f || m.toLowerCase().includes(f) || modelos.includes(form.model.value.trim()));
          lista.hidden = !modelos.length;
          lista.innerHTML = ver.map((m) => `<button type="button" class="${m === form.model.value.trim() ? "active" : ""}" data-modelo="${e(m)}">${e(m)}</button>`).join("") || `<p class="av-dica">Nenhum modelo com esse nome.</p>`;
        };
        const ajustar = () => {
          const p = provedor(prov) || {}, mesmo = prov === C.ai_provider;
          d.querySelectorAll("[data-prov]").forEach((b2) => b2.classList.toggle("active", b2.dataset.prov === prov));
          $("#cx-f-base", d).hidden = p.chave && prov !== "compativel";
          form.base_url.value = (mesmo && C.ai_base_url) || p.base || "";
          form.base_url.placeholder = p.base || "https://endereco-do-servico/v1";
          $("#cx-f-chave", d).hidden = !p.chave && prov !== "compativel";
          $("#cx-f-chave span", d).textContent = `Chave ${prov === "compativel" ? "(se o serviço pedir)" : "do " + p.nome}${mesmo && C.ai_key_configurada ? " · em branco mantém a guardada" : ""}`;
          form.api_key.value = "";
          form.model.value = mesmo ? (C.ai_model || "") : "";
          $("#cx-dica", d).textContent = !p.chave && prov !== "compativel"
            ? `O ${p.nome} roda neste computador: deixe o programa aberto antes de testar. Nada sai da sua máquina e não custa nada.`
            : prov === "compativel" ? "Serve para qualquer serviço que fale o formato da OpenAI. O endereço costuma terminar em /v1."
            : `A chave é criada na área de API do site do ${p.nome}. Não é a senha da conta, e o uso é cobrado por lá. Ela vai para o cofre do sistema, não para o banco.`;
          modelos = []; pintarModelos(); dizer("");
        };
        ajustar();
        form.model.addEventListener("input", pintarModelos);
        d.addEventListener("click", async (ev) => {
          const pv = ev.target.closest("[data-prov]"), md = ev.target.closest("[data-modelo]"), ac = ev.target.closest("[data-cxa]");
          if (pv) { prov = pv.dataset.prov; return ajustar(); }
          if (md) { form.model.value = md.dataset.modelo; return pintarModelos(); }
          if (!ac) return;
          ac.disabled = true;
          if (ac.dataset.cxa === "modelos") {
            dizer("Perguntando quais modelos estão disponíveis…");
            const r = await manda("/api/ia/modelos", corpo());
            modelos = r.ok ? r.modelos || [] : [];
            pintarModelos();
            dizer(r.ok ? (modelos.length ? `${modelos.length} modelos disponíveis. Clique em um.` : "A conexão respondeu, mas sem nenhum modelo de conversa.") : (r.erro || "Não funcionou."), r.ok && modelos.length ? "ok" : "ruim");
          } else {
            dizer("Mandando uma pergunta de teste…");
            const r = await manda("/api/ia/testar", corpo());
            dizer(r.ok ? `Funcionou em ${String((r.ms / 1000).toFixed(1)).replace(".", ",")} s com ${r.modelo}. Respondeu: “${r.resposta}”` : (r.erro || "Não funcionou."), r.ok ? "ok" : "ruim");
          }
          ac.disabled = false;
        });
        d._corpo = corpo;
      },
      aoEnviar: async (_v, d) => {
        const c = d._corpo(), p = provedor(c.provider) || {};
        if (p.chave && c.provider !== C.ai_provider && !c.api_key) { d.erro(`Cole a chave do ${p.nome}.`); return false; }
        if (!c.model && !["ollama", "anthropic"].includes(c.provider)) { d.erro("Escolha um modelo: clique em Buscar modelos."); return false; }
        if (c.provider === "compativel" && !c.base_url) { d.erro("Informe o endereço do serviço."); return false; }
        const r = await manda("/api/config", { ai_provider: c.provider, ai_model: c.model, ai_base_url: c.base_url, ...(c.api_key ? { ai_api_key: c.api_key } : {}) });
        if (!r.ok) { d.erro(r.erro || "Não deu para salvar."); return false; }
        testeIA = null;
        aviso(`IA ligada: ${p.nome}.`);
        await carregar();
        window.carregarEstado?.();
      },
    });
  }

  function abrirBrapi() {
    window.abrirGaveta({
      titulo: "Token da brapi", ajuda: "Só para quem já tem conta na brapi. O preço dela aparece ao lado do preço público.",
      campos: `<label class="fld fld-wide"><span>Token${C.brapi_token_configurado ? " · em branco mantém o guardado" : ""}</span><input name="brapi_token" type="password" autocomplete="new-password" spellcheck="false"></label>`,
      enviar: "Guardar",
      aoEnviar: async (v, d) => {
        if (!(v.brapi_token || "").trim()) { if (C.brapi_token_configurado) return; d.erro("Cole o token."); return false; }
        const r = await manda("/api/config", { brapi_token: v.brapi_token.trim() });
        if (!r.ok) { d.erro("Não deu para salvar."); return false; }
        aviso("Token da brapi guardado neste computador.");
        await carregar();
      },
    });
  }

  let confirma = { chave: "", quando: 0 };
  function duasVezes(botao, chave, texto) {      // ação que desfaz algo pede um segundo clique
    if (confirma.chave === chave && Date.now() - confirma.quando < 6000) { confirma = { chave: "", quando: 0 }; return true; }
    confirma = { chave, quando: Date.now() };
    botao.textContent = texto;
    return false;
  }

  document.addEventListener("click", async (ev) => {
    const tela = ev.target.closest("#tab-config");
    if (!tela) return;
    const pv = ev.target.closest("[data-cx-prov]"), a = ev.target.closest("[data-cx]");
    if (pv) return abrirIA(pv.dataset.cxProv);
    if (!a) return;
    const q = a.dataset.cx;
    if (q === "ia") return abrirIA();
    if (q === "brapi") return abrirBrapi();
    if (q === "bolsa") return window.SincroniaBolsa?.abrir();
    if (q === "guia") return window.BoasVindas?.abrir({ rever: true });
    if (q === "legal-termos" || q === "legal-privacidade") return window.abrirLegal?.(q.slice(6));
    if (q === "ia-testar") {
      const st = $("#cx-ia-status");
      st.className = "em-status"; st.textContent = "Mandando uma pergunta de teste…";
      a.disabled = true;
      const r = await manda("/api/ia/testar", {});
      testeIA = { ok: !!r.ok, texto: r.ok ? `Funcionou em ${String((r.ms / 1000).toFixed(1)).replace(".", ",")} s com ${r.modelo}. Respondeu: “${r.resposta}”` : (r.erro || "Não funcionou.") };
      return pintar();
    }
    if (q === "ia-desligar") {
      if (!duasVezes(a, q, "Clique de novo para desligar")) return;
      await manda("/api/config", { ai_provider: "__LIMPAR__" });
      testeIA = null;
      aviso("IA desligada. A chave continua guardada para quando você ligar de novo.");
      await carregar();
      return window.carregarEstado?.();
    }
    if (q === "brapi-tirar") {
      if (!duasVezes(a, q, "Clique de novo para tirar")) return;
      await manda("/api/config", { brapi_token: "__LIMPAR__" });
      aviso("Token da brapi removido.");
      return carregar();
    }
  });

  window.Conexoes = { carregar, abrirIA };
  window.addEventListener("carteirada:aba", (ev) => { if (ev.detail === "config") carregar(); });
})();
