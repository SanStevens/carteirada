/* Sincronização da história completa da bolsa: letreiro "viagem no tempo" + chip discreto. */
(function () {
  const API = "/api/bolsa/sync";
  const CHAVE_MIN = "carteirada_sync_minimizado";
  const reduzir = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let ultimo = null, timer = null, anoMostrado = null, fechadoNaSessao = false;
  let ENTRADA = null, emReprise = false, repTimer = null, jaReprisou = false;   // ENTRADA: a tela está servindo de último passo dos primeiros passos

  const fmtInt = (n) => Number(n || 0).toLocaleString("pt-BR");

  function montar() {
    if (document.getElementById("sync-ov")) return;
    const ov = document.createElement("div");
    ov.id = "sync-ov";
    ov.className = "sync-ov";
    ov.hidden = true;
    ov.setAttribute("role", "dialog");
    ov.setAttribute("aria-label", "Sincronizando a história da bolsa");
    ov.innerHTML = `
      <div class="sync-box">
        <div class="sync-rotulo">Sincronizando com toda a história da bolsa brasileira</div>
        <div class="sync-flap" id="sync-flap" aria-live="polite">${[0, 1, 2, 3].map(() => `<span class="flap"><b>-</b></span>`).join("")}</div>
        <div class="sync-fase" id="sync-fase">Conectando à B3…</div>
        <div class="sync-marco" id="sync-marco" hidden><span class="sync-marco-ano"></span><span class="sync-marco-txt"></span></div>
        <div class="sync-barras" id="sync-barras"></div>
        <div class="sync-eixo" id="sync-eixo"></div>
        <div class="sync-progresso"><i id="sync-prog"></i></div>
        <div class="sync-numeros">
          <div><b id="sync-n-reg">0</b><span>registros de pregão</span></div>
          <div><b id="sync-n-ativos">0</b><span>ativos já negociados</span></div>
          <div><b id="sync-n-anos">0</b><span>anos de história</span></div>
        </div>
        <div class="sync-etapas" id="sync-etapas"></div>
        <div class="sync-trocas" id="sync-trocas" hidden></div>
        <div class="sync-pronto" id="sync-pronto" hidden></div>
        <div class="sync-acoes">
          <button class="sync-usar" id="sync-usar" type="button">Continuar em segundo plano</button>
          <p class="sync-entrar-dica" id="sync-entrar-dica" hidden>Não precisa esperar: o download continua sozinho em segundo plano e o progresso fica no aviso do canto da tela.</p>
        </div>
        <p class="sync-nota">Pregões oficiais da B3, proventos do Fundamentus, desdobramentos do Yahoo, inflação e CDI do Banco Central. Cada evento é conferido contra o preço. Tudo fica no seu computador e funciona sem internet.</p>
      </div>`;
    document.body.appendChild(ov);

    const chip = document.createElement("button");
    chip.id = "sync-chip";
    chip.className = "sync-chip";
    chip.type = "button";
    chip.hidden = true;
    chip.title = "Ver sincronização da bolsa";
    document.body.appendChild(chip);

    document.getElementById("sync-usar").addEventListener("click", () => {
      const e = ENTRADA;
      minimizar();
      if (e) { sairEntrada(); if (e.aoEntrar) e.aoEntrar(); }
    });
    chip.addEventListener("click", () => { fechadoNaSessao = false; localStorage.removeItem(CHAVE_MIN); abrir(); });
    document.getElementById("sync-barras").addEventListener("mousemove", (e) => {
      const b = e.target.closest(".sync-bar");
      const f = document.getElementById("sync-fase");
      if (b && ultimo) f.textContent = b.dataset.info;
    });
    document.getElementById("sync-barras").addEventListener("mouseleave", () => ultimo && pintarFase(ultimo));
  }

  function abrir() { document.getElementById("sync-ov").hidden = false; document.getElementById("sync-chip").hidden = true; agendar(1000); }
  function minimizar() {
    fechadoNaSessao = true;
    localStorage.setItem(CHAVE_MIN, "1");
    document.getElementById("sync-ov").hidden = true;
    if (ultimo && !ultimo.completo) document.getElementById("sync-chip").hidden = false;
    agendar(5000);
  }

  function virarAno(ano) {
    if (ano == null || ano === anoMostrado) return;
    const txt = String(ano).padStart(4, " ");
    const caixas = document.querySelectorAll("#sync-flap .flap");
    const antigo = anoMostrado == null ? "    " : String(anoMostrado).padStart(4, " ");
    caixas.forEach((cx, i) => {
      if (txt[i] === antigo[i] && anoMostrado != null) return;
      cx.querySelector("b").textContent = txt[i];
      if (!reduzir) { cx.classList.remove("vira"); void cx.offsetWidth; cx.classList.add("vira"); }
    });
    anoMostrado = ano;
  }

  function pintarFase(s) {
    const f = document.getElementById("sync-fase");
    const a = s.ano_em_andamento;
    if (s.completo && (s.fase === "em_dia" || s.fase === "parado")) f.textContent = `História completa: ${s.anos[0]?.ano || 1986} → hoje, em dia até o último pregão`;
    else if (s.fase === "baixando") f.textContent = `Voltando no tempo · baixando ${a} · ${String(s.pct_ano).replace(".", ",")}%`;
    else if (s.fase === "processando") f.textContent = `Organizando os pregões de ${a}…`;
    else if (s.fase === "atualizando") f.textContent = "Buscando os pregões mais recentes…";
    else if (s.fase === "indicadores") f.textContent = "Baixando inflação e CDI desde 1980…";
    else if (s.fase === "eventos") f.textContent = "Buscando os proventos e desdobramentos de cada ativo…";
    else if (s.fase === "verificando") f.textContent = "Conferindo cada evento contra o preço…";
    else if (s.fase === "reprocessando") f.textContent = `Ligando tickers antigos · relendo ${a}`;
    else if (s.fase === "sucessoes") f.textContent = "Ligando empresas que trocaram de ticker (ITAU4 → ITUB4)…";
    else if (s.fase === "marcas") f.textContent = "Relendo as datas ex dos anos 80 e 90 para contar os anos seguidos pagando…";
    else if (s.fase === "bonus") f.textContent = "Procurando nos arquivos da B3 as bonificações antigas que explicam saltos de preço…";
    else if (s.fase === "com_erro") f.textContent = `Uma parte não veio (${s.erro}). Tento de novo sozinho em alguns minutos.`;
    else f.textContent = "Conectando à B3…";
  }

  function pintarBarras(s) {
    const el = document.getElementById("sync-barras");
    const hoje = new Date().getFullYear();
    const porAno = Object.fromEntries((s.anos || []).map((a) => [a.ano, a]));
    const temDados = (a) => a && (a.status === "ok" || a.status === "reprocessar");
    const max = Math.max(1, ...(s.anos || []).filter(temDados).map((a) => a.ativos || 0));
    let html = "";
    for (let ano = 1986; ano <= hoje; ano++) {
      const a = porAno[ano];
      const ok = temDados(a);
      const atual = ano === s.ano_em_andamento && !s.completo;
      const h = ok ? Math.max(4, Math.round((a.ativos / max) * 100)) : 4;
      const info = ok ? `${ano} · ${fmtInt(a.ativos)} ativos negociados · ${fmtInt(a.pregoes)} pregões` : atual ? `${ano} · chegando agora` : `${ano} · na fila`;
      html += `<i class="sync-bar ${ok ? "ok" : ""} ${atual ? "atual" : ""} ${s.marcos[ano] ? "marco" : ""}" style="--h:${h}%" data-info="${info}"></i>`;
    }
    el.innerHTML = html;
    // rótulos na posição real de cada ano (centro da barra)
    const n = hoje - 1986 + 1;
    const pos = (ano) => ((ano - 1986 + 0.5) / n) * 100;
    document.getElementById("sync-eixo").innerHTML = [1986, 1994, 2008, 2020]
      .map((a) => `<span style="left:${pos(a)}%">${a}</span>`).join("") + `<span class="fim">hoje</span>`;
  }

  function pintarMarco(s) {
    const box = document.getElementById("sync-marco");
    // o marco do ano em andamento, ou o mais antigo já sincronizado
    let ano = s.ano_em_andamento;
    if (!s.marcos[ano]) {
      const prontos = (s.anos || []).filter((a) => (a.status === "ok" || a.status === "reprocessar") && s.marcos[a.ano]).map((a) => a.ano);
      ano = prontos.length ? Math.min(...prontos) : null;
    }
    if (ENTRADA && s.completo && box.dataset.ano) return;   // depois da reprise fica o último marco, sem voltar para 1986
    if (!ano || !s.marcos[ano]) { box.hidden = true; return; }
    if (box.dataset.ano === String(ano)) return;
    box.dataset.ano = String(ano);
    box.querySelector(".sync-marco-ano").textContent = ano;
    box.querySelector(".sync-marco-txt").textContent = s.marcos[ano];
    box.hidden = false;
    if (!reduzir) { box.classList.remove("entra"); void box.offsetWidth; box.classList.add("entra"); }
  }

  const CURTO = { precos: "PREGÕES", indicadores: "INFLAÇÃO E CDI", proventos: "PROVENTOS", desdobramentos: "DESDOBRAMENTOS", verificacao: "CONFERINDO", identidade: "LIGANDO TICKERS ANTIGOS", sucessoes: "SUCESSÕES", marcas: "DATAS EX ANTIGAS", bonus: "BONIFICAÇÕES ANTIGAS" };
  const etapaAtiva = (s) => (s.etapas || []).find((e) => e.status === "executando");

  function pintarEtapas(s) {
    const el = document.getElementById("sync-etapas");
    const icone = { ok: "✓", executando: "▸", erro: "!", pendente: "·" };
    el.innerHTML = (s.etapas || []).map((e) => {
      const pct = e.total ? Math.min(100, (e.feito / e.total) * 100) : e.status === "ok" ? 100 : 0;
      const conta = e.total && e.status !== "pendente" ? `${fmtInt(e.feito)} / ${fmtInt(e.total)}` : e.status === "ok" ? "pronto" : "";
      // etapa que falhou diz o que acontece agora (antes era só um "!" sem explicação); o motivo técnico fica na dica
      const nota = e.status === "executando" && e.detalhe ? ` <em>${escT(e.detalhe)}</em>`
        : e.status === "erro" ? ` <em title="${escT(e.detalhe)}">a fonte não respondeu, tento de novo em alguns minutos</em>` : "";
      return `<div class="sync-etapa ${e.status}">
        <span class="se-ic">${icone[e.status] || "·"}</span>
        <span class="se-nome">${e.nome}${nota}</span>
        <span class="se-barra"><i style="width:${pct}%"></i></span>
        <span class="se-conta">${conta}</span>
      </div>`;
    }).join("");
  }

  const escT = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const dataBr = (n) => { const t = String(n || ""); return t.length === 8 ? `${t.slice(6)}/${t.slice(4, 6)}/${t.slice(0, 4)}` : t; };
  let trocasCarregadas = false;

  // Trocas de ticker que o detector achou: nada entra no cálculo sem o "é a mesma empresa" de quem usa.
  async function pintarTrocas() {
    const el = document.getElementById("sync-trocas");
    if (!el) return;
    try {
      const d = await (await fetch("/api/bolsa/sucessoes", { cache: "no-store" })).json();
      const xs = (d.sugestoes || []);
      if (!xs.length) { el.hidden = true; return; }
      const mostrar = xs.slice(0, 8);
      el.hidden = false;
      el.innerHTML = `<div class="st-titulo">Achei ${xs.length} empresas que parecem ter trocado de ticker</div>
        <p class="st-nota">Se for a mesma empresa, o histórico de preço e de proventos do ticker antigo passa a contar no novo (anos seguidos pagando, bola de neve). Confira o nome e o preço na troca.</p>
        ${mostrar.map((x) => `<div class="st-linha" data-a="${escT(x.antigo)}" data-n="${escT(x.novo)}">
          <span class="st-par"><b>${escT(x.antigo)}</b> → <b>${escT(x.novo)}</b> <em>${dataBr(x.data)}</em></span>
          <span class="st-nome">${escT(x.nota)}</span>
          <span class="st-det">${escT((x.detalhe || "").replace(/ em \d{8}/g, ""))}${x.fator !== 1 ? ` · troca ${x.fator}:1` : ""}</span>
          <span class="st-bts"><button type="button" data-ok="1">É a mesma</button><button type="button" data-ok="0">Não é</button></span>
          <span class="st-msg"></span>
        </div>`).join("")}
        ${xs.length > mostrar.length ? `<p class="st-nota">e mais ${xs.length - mostrar.length} depois destas.</p>` : ""}`;
      el.querySelectorAll(".st-linha button").forEach((b) => b.onclick = async () => {
        const ln = b.closest(".st-linha");
        ln.querySelectorAll("button").forEach((x) => (x.disabled = true));
        const r = await (await fetch("/api/bolsa/sucessoes/decidir", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ antigo: ln.dataset.a, novo: ln.dataset.n, aceitar: b.dataset.ok === "1" }) })).json();
        if (!r.ok) { ln.querySelector(".st-msg").textContent = r.erro || "Não deu."; ln.querySelectorAll("button").forEach((x) => (x.disabled = false)); return; }
        pintarTrocas();
      });
    } catch (_) { el.hidden = true; }
  }

  function pintar(s) {
    ultimo = s;
    if (s.completo && !s.trabalhando && !trocasCarregadas) { trocasCarregadas = true; pintarTrocas(); }
    pintarEtapas(s);
    const contar = window.contarAte || ((el, v, f) => (el.textContent = f(v)));
    const rot = document.querySelector("#sync-ov .sync-rotulo");
    if (rot) rot.textContent = s.completo ? "Toda a história da bolsa brasileira, neste computador" : "Sincronizando com toda a história da bolsa brasileira";
    if (emReprise && !s.completo) { clearInterval(repTimer); emReprise = false; anoMostrado = null; }   // a reprise só vale com a história completa
    if (ENTRADA && s.completo && !jaReprisou) reprise(s);
    if (!emReprise) {
      virarAno(s.completo ? new Date().getFullYear() : s.ano_em_andamento ?? anoMostrado);
      pintarFase(s);
      pintarBarras(s);
      pintarMarco(s);
    }
    document.getElementById("sync-prog").style.width = `${s.progresso_pct}%`;
    if (!emReprise) {
      contar(document.getElementById("sync-n-reg"), s.pregoes_registrados, fmtInt, 600);
      contar(document.getElementById("sync-n-ativos"), s.ativos, fmtInt, 600);
      contar(document.getElementById("sync-n-anos"), s.anos_prontos, fmtInt, 600);
    }

    const pronto = document.getElementById("sync-pronto");
    const botao = document.getElementById("sync-usar");
    if (s.usavel && s.pronto_desde) {
      const hoje = new Date().getFullYear();
      pronto.hidden = false;
      const et = etapaAtiva(s);
      pronto.innerHTML = s.completo && et
        ? `<b>Todos os pregões já estão aqui.</b> Agora chegam ${et.nome.charAt(0).toLowerCase() + et.nome.slice(1)} (${fmtInt(et.feito)} de ${fmtInt(et.total)}), começando pelos ativos da sua carteira. Pode usar à vontade.`
        : s.completo
        ? `<b>Pronto.</b> Toda a história da bolsa está no seu computador, conferida e em dia.`
        : `<b>Você já pode usar.</b> ${s.pronto_desde}–${hoje} já estão aqui: carteira, gráficos e rentabilidade funcionam. O resto chega sozinho enquanto você usa.`;
      botao.textContent = s.completo && !etapaAtiva(s) ? "Fechar" : "Usar o Carteirada agora";
      botao.classList.add("primario");
    } else {
      pronto.hidden = true;
      botao.textContent = "Continuar em segundo plano";
      botao.classList.remove("primario");
    }
    if (ENTRADA) {                                // ninguém fica preso esperando o download: dá para entrar a qualquer momento
      botao.textContent = s.completo ? (ENTRADA.rotulo || "Entrar no Carteirada") : "Entrar enquanto baixa";
      botao.classList.add("primario");
      botao.disabled = false;
      const dica = document.getElementById("sync-entrar-dica");
      if (dica) dica.hidden = !!s.completo;
    }

    const chip = document.getElementById("sync-chip");
    const et = etapaAtiva(s);
    if (!s.completo) chip.textContent = s.ano_em_andamento ? `SYNC ${s.ano_em_andamento} · ${Math.round(s.progresso_pct)}%` : `SYNC ${Math.round(s.progresso_pct)}%`;
    else if (et) chip.textContent = `${CURTO[et.id] || et.nome.toUpperCase()} ${et.total ? `${fmtInt(et.feito)}/${fmtInt(et.total)}` : "…"}`;
    const ov = document.getElementById("sync-ov");
    const mostrarChip = !s.completo || (s.trabalhando && et);
    if (!mostrarChip) chip.hidden = true;
    else if (ov.hidden) chip.hidden = false;
  }

  /* Com a história já completa não há download para mostrar: a tela refaz a viagem de 1986 até hoje, uma vez. */
  function reprise(s) {
    jaReprisou = true;
    if (reduzir) return;
    clearInterval(repTimer);
    emReprise = true;
    const hoje = new Date().getFullYear(), passo = 90, total = (hoje - 1986 + 1) * passo;
    pintarBarras(s);
    const barras = [...document.querySelectorAll("#sync-barras .sync-bar")];
    barras.forEach((b) => { b.dataset.h = b.style.getPropertyValue("--h"); b.style.setProperty("--h", "4%"); b.classList.add("espera"); });
    const marco = document.getElementById("sync-marco");
    marco.hidden = true; delete marco.dataset.ano;
    [["sync-n-reg", s.pregoes_registrados], ["sync-n-ativos", s.ativos], ["sync-n-anos", s.anos_prontos]].forEach(([id, v]) => {
      const el = document.getElementById(id), t0 = performance.now();
      cancelAnimationFrame(el._contaRaf);
      const anda = (t) => {
        const f = Math.min(1, (t - t0) / total);
        el.textContent = fmtInt(Math.round((Number(v) || 0) * f));
        if (f < 1 && emReprise) el._contaRaf = requestAnimationFrame(anda);
      };
      el._contaRaf = requestAnimationFrame(anda);
    });
    document.getElementById("sync-prog").style.width = "0%";
    anoMostrado = null;
    let ano = 1986;
    repTimer = setInterval(() => {
      if (!ENTRADA) { clearInterval(repTimer); emReprise = false; if (ultimo) pintar(ultimo); return; }
      virarAno(ano);
      const b = barras[ano - 1986];
      if (b) { b.style.setProperty("--h", b.dataset.h); b.classList.remove("espera"); }
      if (s.marcos[ano]) {
        marco.dataset.ano = String(ano);
        marco.querySelector(".sync-marco-ano").textContent = ano;
        marco.querySelector(".sync-marco-txt").textContent = s.marcos[ano];
        marco.hidden = false;
        marco.classList.remove("entra"); void marco.offsetWidth; marco.classList.add("entra");
      }
      document.getElementById("sync-fase").textContent = `Refazendo a viagem · ${ano}`;
      document.getElementById("sync-prog").style.width = `${((ano - 1986 + 1) / (hoje - 1986 + 1)) * 100}%`;
      if (ano >= hoje) { clearInterval(repTimer); emReprise = false; pintar(ultimo || s); return; }
      ano++;
    }, passo);
  }

  function entrada(op) {
    montar();
    ENTRADA = op || {};
    jaReprisou = false;
    const ov = document.getElementById("sync-ov"), b = document.getElementById("sync-usar");
    ov.classList.add("entrada");
    ov.scrollTop = 0;
    b.textContent = ENTRADA.rotulo || "Entrar no Carteirada";
    b.classList.add("primario");
    abrir();
    if (ultimo) pintar(ultimo);
    b.focus({ preventScroll: true });
  }
  function sairEntrada(op) {
    ENTRADA = null;
    clearInterval(repTimer); emReprise = false;
    const ov = document.getElementById("sync-ov");
    if (!ov) return;
    ov.classList.remove("entrada");
    const dica = document.getElementById("sync-entrar-dica");
    if (dica) dica.hidden = true;
    if (op && op.esconder) ov.hidden = true;
    if (ultimo) pintar(ultimo);
  }

  function agendar(ms) { clearTimeout(timer); timer = setTimeout(atualizar, ms); }

  async function atualizar() {
    try {
      const r = await fetch(API, { cache: "no-store" });
      const s = await r.json();
      if (!s.ok) return agendar(15000);
      const ov = document.getElementById("sync-ov");
      const primeira = ultimo == null;
      pintar(s);
      if (primeira && !s.completo && !fechadoNaSessao && !localStorage.getItem(CHAVE_MIN) && !document.body.classList.contains("bv-aberto")) abrir();
      else if (primeira && (!s.completo || s.trabalhando)) document.getElementById("sync-chip").hidden = !(!s.completo || etapaAtiva(s));
      const ativo = !s.completo || s.trabalhando;
      agendar(!ativo ? 60000 : ov.hidden || document.hidden ? 5000 : 1000);
    } catch (_) {
      agendar(10000);
    }
  }

  function iniciar() { montar(); atualizar(); }
  window.SincroniaBolsa = { abrir: () => { montar(); abrir(); }, status: () => ultimo, entrada, sairEntrada };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", iniciar);
  else iniciar();
})();
