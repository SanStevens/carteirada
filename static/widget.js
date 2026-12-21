/* Widget: o Carteirada fora do navegador. Instala o app da barra do Mac (ou da bandeja do Windows) num clique
   e ensina a pôr a extensão do Chrome. Quem instala é o próprio app, rodando os instaladores de widget/. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const e = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pega = async (u) => { try { return await (await fetch(u, { cache: "no-store" })).json(); } catch (_) { return null; } };
  const manda = async (u) => { try { return await (await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).json(); } catch (_) { return { ok: false, erro: "O Carteirada não respondeu." }; } };
  const svg = (d, n = 22) => `<svg viewBox="0 0 24 24" width="${n}" height="${n}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const IC = {
    tela: svg('<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>'),
    chrome: svg('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.5"/><path d="M12 8.500h8.300M8.970 13.750L4.800 6.600M15.030 13.750l-4.150 7.200"/>'),
    certo: svg('<path d="M5 12.500l4.500 4.500L19 7.500"/>', 16),
    seta: svg('<path d="M7 17L17 7M9 7h8v8"/>', 16),
  };
  const MARCA = `<svg viewBox="0 0 32 32" width="13" height="13" aria-hidden="true"><path d="M2 5L11 10L16 6L21 10L30 5L26 21L16 30L6 21ZM7 11L9 19L14 23L12 15ZM25 11L20 15L18 23L23 19Z" fill="currentColor" fill-rule="evenodd"/></svg>`;
  const NOME = { mac: "Mac", windows: "Windows" };
  const ONDE = { mac: "na barra de menu, lá em cima, e na mesa do Mac", windows: "na bandeja, perto do relógio, e na área de trabalho" };
  let E = null, vigia = null, msg = "";

  // o desenho do widget, só para mostrar o que vai aparecer (valores de mentira)
  const PREVIA = `<div class="wg-previa" aria-hidden="true">
      <div class="wg-p-cartao">
        <div class="wg-p-topo"><span class="wg-p-chip"><i>${MARCA}</i>+1,05% hoje</span><span class="wg-p-sino"></span></div>
        <b class="wg-p-valor"><small>R$</small>48.210,90</b>
        <svg class="wg-p-curva" viewBox="0 0 300 60" preserveAspectRatio="none"><path d="M0 44 C30 40 40 30 62 34 S96 18 120 24 150 40 172 30 210 8 236 16 270 26 300 12" fill="none" stroke="rgba(255,255,255,.85)" stroke-width="2"/></svg>
      </div>
      <div class="wg-p-linha"><span class="wg-p-logo"></span><span><b>PETR4</b><small>Dividendo · em 2 dias</small></span><b class="wg-p-rs">R$ 302,60</b></div>
      <div class="wg-p-botoes"><span></span><span></span><span class="wg-p-pilula">Proventos</span><span class="wg-p-pilula escura">Abrir</span></div>
    </div>`;

  async function carregar() {
    const r = await pega("/api/widget");
    if (r) E = r;
    pintar();
    clearTimeout(vigia);
    if (E && E.tarefa && E.tarefa.rodando) vigia = setTimeout(carregar, 1200);   // acompanha a instalação
  }

  function estadoPc() {
    const t = E.tarefa || {};
    if (t.rodando) return ["meio", t.acao === "remover" ? "Tirando…" : "Instalando… leva menos de um minuto"];
    if (E.instalado && E.ligado) return ["on", "Instalado e ligado"];
    if (E.instalado) return ["meio", "Instalado, mas desligado agora"];
    return ["off", "Ainda não instalado"];
  }

  function pintar() {
    const box = $("#wg-tela");
    if (!box) return;
    if (!E) { box.innerHTML = `<p class="cx-intro">Carregando…</p>`; return; }
    const t = E.tarefa || {}, [cls, txt] = estadoPc(), nome = NOME[E.plataforma];
    const acabou = !t.rodando && t.ok !== null && t.ok !== undefined && t.fim;
    const resultado = acabou ? (t.ok ? `<p class="em-status ok" role="status">${t.acao === "remover" ? "Pronto, tirei o widget deste computador." : `Pronto! Olhe ${e(ONDE[E.plataforma] || "na tela")}.`}</p>`
      : `<p class="em-status ruim" role="status">Não deu certo. ${e((t.linhas || []).slice(-1)[0] || "")}</p>`) : msg ? `<p class="em-status ruim" role="status">${e(msg)}</p>` : "";
    const andamento = t.rodando && (t.linhas || []).length ? `<ol class="wg-log">${t.linhas.slice(-4).map((l) => `<li>${e(l)}</li>`).join("")}</ol>` : "";

    const pc = !E.disponivel ? `<p class="av-oque">${E.plataforma === "outro" ? "Por enquanto o widget é para Mac e Windows." : "O instalador do widget não está nesta pasta do Carteirada."}</p>`
      : `<p class="av-oque">Fica ${e(ONDE[E.plataforma])}. Mostra o dia da carteira, o próximo provento e liga ou desliga o Carteirada sem abrir o navegador. Abre sozinho quando você liga o computador.</p>
         ${andamento}
         <div class="av-canal-acoes">${E.instalado
            ? `<button type="button" class="pill-btn" data-wg="instalar" ${t.rodando ? "disabled" : ""}>Reinstalar</button><button type="button" class="link-btn av-sair" data-wg="remover" ${t.rodando ? "disabled" : ""}>Tirar do ${e(nome)}</button>`
            : `<button type="button" class="pill-btn pill-orange-lg" data-wg="instalar" ${t.rodando ? "disabled" : ""}>${t.rodando ? "Instalando…" : `Instalar no ${e(nome)}`}</button>`}</div>
         ${resultado}`;

    const passos = [
      ["Clique no botão abaixo", "Abro a pasta da extensão e a página de extensões do Chrome."],
      ["Ligue o Modo do desenvolvedor", "É a chavinha no canto de cima, à direita, da página de extensões."],
      ["Arraste a pasta para a página", `Ou clique em <b>Carregar sem compactação</b> e escolha a pasta <code>${e(E.pasta_extensao)}</code>.`],
    ];
    box.innerHTML = `
      <div class="wg-topo">
        <div class="wg-topo-texto">
          <h2>O Carteirada sem abrir o Carteirada</h2>
          <p>Um cantinho na tela com o dia da sua carteira. Passou o mouse, abre o resto. Os números vêm deste computador e não vão para lugar nenhum.</p>
        </div>
        ${PREVIA}
      </div>
      <div class="wg-cartoes">
        <div class="card av-canal">
          <div class="av-canal-topo"><span class="av-marca">${IC.tela}</span><div><h3>No ${e(nome || "computador")}${E.plataforma === "windows" ? ` <span class="wg-teste">em teste</span>` : ""}</h3><p class="av-estado ${cls}"><i></i>${e(txt)}</p></div></div>
          ${pc}
        </div>
        <div class="card av-canal">
          <div class="av-canal-topo"><span class="av-marca">${IC.chrome}</span><div><h3>No Chrome</h3><p class="av-estado ${E.ligado ? "on" : "off"}"><i></i>${E.ligado ? "Pronto para usar" : "Funciona com o widget ligado"}</p></div></div>
          <p class="av-oque">A variação do dia no ícone e, nas páginas de ações do Investidor10, Status Invest e Google Finance, um selo com a sua posição naquele papel.</p>
          ${E.extensao ? `<ol class="wg-passos">${passos.map(([b, s], i) => `<li><span>${i + 1}</span><div><b>${b}</b><small>${s}</small></div></li>`).join("")}</ol>
          <div class="av-canal-acoes"><button type="button" class="pill-btn" data-wg="extensao">Abrir a pasta e o Chrome ${IC.seta}</button></div>` : `<p class="av-oque">A pasta da extensão não está aqui.</p>`}
        </div>
      </div>`;
  }

  document.addEventListener("click", async (ev) => {
    const b = ev.target.closest("[data-wg]");
    if (!b || !$("#wg-tela")?.contains(b)) return;
    const acao = b.dataset.wg;
    msg = "";
    if (acao === "remover" && !confirmarRemover()) return;
    if (acao === "extensao") {
      const r = await manda("/api/widget/extensao");
      if (!r.ok) { msg = r.erro || "Não consegui abrir."; pintar(); }
      else window.toast?.("Abri a pasta e a página de extensões do Chrome", "ok");
      return;
    }
    const r = await manda("/api/widget/" + acao);
    if (!r.ok) msg = r.erro || "Não deu certo.";
    carregar();
  });
  // tirar o widget pede um segundo clique no mesmo botão (sem janela de confirmação do navegador)
  let armado = 0;
  function confirmarRemover() {
    const b = $("[data-wg='remover']");
    if (Date.now() - armado < 4000) { armado = 0; return true; }
    armado = Date.now();
    if (b) { b.textContent = "Clique de novo para tirar"; setTimeout(() => { if (b.isConnected) pintar(); }, 4000); }
    return false;
  }

  // a novidade aparece uma vez na tela inicial, para quem ainda não instalou; fechou ou abriu, some de vez
  const VISTO = "carteirada_widget_visto";
  async function avisarNovidade() {
    if (localStorage.getItem(VISTO)) return;
    const r = await pega("/api/widget");
    const casa = $("#tab-overview");
    if (!r || !r.disponivel || r.instalado || !casa || $(".wg-novo")) return;
    const div = document.createElement("div");
    div.className = "wg-novo";
    div.innerHTML = `<span><b>Novo:</b> o Carteirada num cantinho da tela do ${e(NOME[r.plataforma])}, sem abrir o navegador.</span>
      <button type="button" class="pill-btn pill-orange" data-wg-novo="ver">Ver como fica</button>
      <button type="button" class="link-btn wg-novo-x" data-wg-novo="fechar">Agora não</button>`;
    casa.prepend(div);
    div.addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-wg-novo]");
      if (!b) return;
      localStorage.setItem(VISTO, "1");
      div.remove();
      if (b.dataset.wgNovo === "ver") window.irParaAba ? irParaAba("widget") : (location.hash = "#/widget");
    });
  }
  setTimeout(avisarNovidade, 2500);   // depois que a tela inicial assentou (e fora do caminho dos primeiros passos)

  window.WidgetTela = { carregar };
  if (typeof ganchoAba === "function") ganchoAba("widget", carregar);
})();
