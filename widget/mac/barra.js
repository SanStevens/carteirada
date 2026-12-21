// Carteirada na barra de menu do Mac.
// Só o que já vem no macOS (JavaScript for Automation + Cocoa + WebKit): nada para instalar.
// Não roda com "osascript arquivo.js": o osascript segura o script e as chamadas do relógio e dos cliques travam.
// O instalar.py vira este arquivo num miniapp (osacompile -s), em que o próprio macOS mantém o app aberto.
// Clique: abre o painel. Botão direito (ou Control+clique): menu com ligar/desligar, abrir e sair.
ObjC.import("Cocoa");
ObjC.import("WebKit");
ObjC.import("CoreGraphics");
ObjC.import("QuartzCore");

const WIDGET = "http://127.0.0.1:8766";
const LARGURA = 384, ALTURA = 812;

// o instalar.py escreve CARTEIRADA_CONFIG = {python, controle} no topo do app
var CONFIG = typeof CARTEIRADA_CONFIG !== "undefined" ? CARTEIRADA_CONFIG : {};
var VIVOS = {};
var LOG = $("~/Library/Logs/CarteiradaWidget.log").stringByExpandingTildeInPath.js;
function registrar(msg) {   // erro dentro do app não aparece em lugar nenhum: vai para este arquivo
  try {
    const linha = $(new Date().toISOString() + " " + msg + "\n").dataUsingEncoding($.NSUTF8StringEncoding);
    if (!$.NSFileManager.defaultManager.fileExistsAtPath(LOG)) $.NSFileManager.defaultManager.createFileAtPathContentsAttributes(LOG, $(), $());
    const h = $.NSFileHandle.fileHandleForWritingAtPath(LOG);
    h.seekToEndOfFile; h.writeData(linha); h.closeFile;
  } catch (e) {}
}
function seguro(fn) { return function (...a) { try { return fn(...a); } catch (e) { registrar(String(e && e.message || e) + " | " + (e && e.stack)); } }; }

function run() {
  const python = CONFIG.python || "/usr/bin/python3";
  const controle = CONFIG.controle || "";
  const app = $.NSApplication.sharedApplication;
  app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);   // sem ícone no Dock

  // ---------------------------------------------------------------- o controle (Python) roda junto
  let tarefa = null;
  function controleResponde() {
    const d = $.NSData.dataWithContentsOfURL($.NSURL.URLWithString(WIDGET + "/api/fase"));
    return !d.isNil();
  }
  if (controle && !controleResponde()) {
    tarefa = $.NSTask.alloc.init;
    tarefa.launchPath = python;
    tarefa.arguments = $([controle]);
    if (CONFIG.env) {   // variáveis do Carteirada (porta, banco) que o instalador guardou
      const env = $.NSMutableDictionary.dictionaryWithDictionary($.NSProcessInfo.processInfo.environment);
      for (const k in CONFIG.env) env.setObjectForKey($(CONFIG.env[k]), $(k));
      tarefa.environment = env;
    }
    tarefa.standardOutput = $.NSFileHandle.fileHandleWithNullDevice;
    tarefa.standardError = $.NSFileHandle.fileHandleWithNullDevice;
    tarefa.launch;
  }

  function pedir(rota, metodo, corpo) {
    try {
      const req = $.NSMutableURLRequest.requestWithURLCachePolicyTimeoutInterval($.NSURL.URLWithString(WIDGET + rota), 1, 3);
      if (metodo === "POST") {
        req.HTTPMethod = "POST";
        req.setValueForHTTPHeaderField("widget", "X-Carteirada");
        req.setValueForHTTPHeaderField("application/json", "Content-Type");
        req.HTTPBody = $(JSON.stringify(corpo || {})).dataUsingEncoding($.NSUTF8StringEncoding);
      }
      const resp = Ref(), err = Ref();
      const d = $.NSURLConnection.sendSynchronousRequestReturningResponseError(req, resp, err);
      if (d.isNil()) return null;
      return JSON.parse(ObjC.unwrap($.NSString.alloc.initWithDataEncoding(d, $.NSUTF8StringEncoding)));
    } catch (e) { return null; }
  }

  // ---------------------------------------------------------------- ícone: o símbolo do Carteirada desenhado à mão
  function simbolo() {
    const img = $.NSImage.alloc.initWithSize($.NSMakeSize(18, 18));
    img.lockFocus;
    const p = $.NSBezierPath.bezierPath;
    p.windingRule = $.NSWindingRuleEvenOdd;
    const s = 18 / 32, y = (v) => 18 - v * s;   // o desenho original é de cima para baixo; o do Cocoa, de baixo para cima
    const formas = [
      [[2, 5], [11, 10], [16, 6], [21, 10], [30, 5], [26, 21], [16, 30], [6, 21]],
      [[7, 11], [9, 19], [14, 23], [12, 15]],
      [[25, 11], [20, 15], [18, 23], [23, 19]],
    ];
    for (const f of formas) {
      p.moveToPoint($.NSMakePoint(f[0][0] * s, y(f[0][1])));
      for (const [px, py] of f.slice(1)) p.lineToPoint($.NSMakePoint(px * s, y(py)));
      p.closePath;
    }
    $.NSColor.blackColor.setFill;
    p.fill;
    img.unlockFocus;
    img.template = true;   // o macOS pinta de claro ou escuro conforme a barra
    return img;
  }

  const barra = $.NSStatusBar.systemStatusBar.statusItemWithLength($.NSVariableStatusItemLength);
  const botao = barra.button;
  botao.image = simbolo();
  botao.imagePosition = $.NSImageLeft;
  botao.toolTip = "Carteirada";

  // ---------------------------------------------------------------- painel: a mesma página do widget, num popover
  const cfg = $.WKWebViewConfiguration.alloc.init;
  const web = $.WKWebView.alloc.initWithFrameConfiguration($.NSMakeRect(0, 0, LARGURA, ALTURA), cfg);
  web.customUserAgent = "CarteiradaWidget/1 (Mac)";
  web.setValueForKey(false, "drawsBackground");   // fundo transparente: aparece o vidro do próprio popover
  const vc = $.NSViewController.alloc.init;
  vc.view = web;
  const pop = $.NSPopover.alloc.init;
  pop.contentViewController = vc;
  pop.contentSize = $.NSMakeSize(LARGURA, ALTURA);
  pop.behavior = $.NSPopoverBehaviorTransient;   // clicou fora, fecha
  pop.animates = true;
  let carregado = false;
  // claro ou escuro conforme a opção "Tema" do widget; "sistema" segue o Mac
  const aparencia = (tema) => tema === "escuro" ? $.NSAppearance.appearanceNamed("NSAppearanceNameDarkAqua")
    : tema === "claro" ? $.NSAppearance.appearanceNamed("NSAppearanceNameAqua") : null;
  pop.appearance = aparencia("claro");

  function abrirPainel(comFoco = true) {
    if (pop.shown) {
      if (comFoco && popPorHover) { popPorHover = false; app.activateIgnoringOtherApps(true); return; }   // aberto pelo mouse: o clique fixa
      pop.performClose(null);
      esperaSair = true;   // fechou no clique: só reabre pelo mouse depois de sair do ícone
      return;
    }
    if (!carregado) {
      web.loadRequest($.NSURLRequest.requestWithURL($.NSURL.URLWithString(WIDGET + "/")));
      carregado = true;
    } else {
      web.evaluateJavaScriptCompletionHandler("window.aoAbrir && aoAbrir()", null);   // entrada animada a cada abertura
    }
    if (comFoco) app.activateIgnoringOtherApps(true);   // aberto pelo mouse não rouba o foco do app em uso
    pop.showRelativeToRectOfViewPreferredEdge(botao.bounds, botao, $.NSRectEdgeMinY);
  }

  // ---------------------------------------------------------------- widget na área de trabalho
  // janela sem borda no nível dos ícones da mesa: fica atrás das janelas, em todas as mesas, com o vidro do macOS
  const TAMANHOS = { p: [164, 164, 22], m: [344, 164, 22], g: [344, 344, 22] };   // na medida dos widgets da Apple
  const PAGINA = { p: "p", m: "m", g: "l" };   // o grande da mesa é o quadrado; o painel completo é o que cresce
  const CRESCIDO = [344, 760, 22];   // mesma largura do quadrado: ao crescer, o cartão de cima fica parado e o resto desdobra embaixo
  // movimento da janela com curva própria (sem bloco: a ponte do JavaScript não segura bloco vivo)
  function animarJanela(rect, duracao, curva) {
    $.NSAnimationContext.beginGrouping;
    const ctx = $.NSAnimationContext.currentContext;
    ctx.duration = duracao;
    ctx.timingFunction = $.CAMediaTimingFunction.functionWithControlPoints(curva[0], curva[1], curva[2], curva[3]);
    mesa.animator.setFrameDisplay(rect, true);
    $.NSAnimationContext.endGrouping;
  }
  const GAVETA = [0.32, 0.72, 0, 1], VAI_E_VOLTA = [0.77, 0, 0.175, 1];
  const NIVEL_MESA = Number($.CGWindowLevelForKey(18)) + 1;   // 18 = kCGDesktopIconWindowLevelKey
  let mesa = null, mesaTam = "desligado", mesaWeb = null, mesaVidro = null, ponte = null, arrasto = null, opcoes = {};
  let expandido = false, base = null, sensor = null;   // base: onde e de que tamanho o widget fica quando não está crescido
  // widgets da Apple na mesa (são janelas da Central de Notificações, uma camada acima da nossa)
  function widgetsApple() {
    const tela = $.NSScreen.screens.objectAtIndex(0).frame.size.height;   // o CoreGraphics conta de cima; o Cocoa, de baixo
    const lista = ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1, 0));
    const out = [];
    for (let i = 0; i < lista.count; i++) {
      const o = ObjC.deepUnwrap(lista.objectAtIndex(i));
      if (o.kCGWindowLayer <= NIVEL_MESA - 2 || o.kCGWindowLayer > NIVEL_MESA + 2) continue;
      const dono = $.NSRunningApplication.runningApplicationWithProcessIdentifier(o.kCGWindowOwnerPID);
      if (dono.isNil() || ObjC.unwrap(dono.bundleIdentifier) !== "com.apple.notificationcenterui") continue;
      const b = o.kCGWindowBounds;
      out.push({ x: b.X, y: tela - b.Y - b.Height, w: b.Width, h: b.Height });
    }
    return out;
  }
  const cruza = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
  // primeiro lugar livre: embaixo da coluna dos widgets da Apple, com o mesmo respiro entre eles
  function lugarLivre(w, h) {
    const tela = $.NSScreen.mainScreen.visibleFrame, apple = widgetsApple(), RESPIRO = 16, MARGEM = 8;
    let x = apple.length ? Math.min(...apple.map((a) => a.x)) + MARGEM : tela.origin.x + 24;
    let y = (apple.length ? Math.min(...apple.map((a) => a.y)) + MARGEM : tela.origin.y + tela.size.height - 24) - RESPIRO - h;
    for (let volta = 0; volta < 40; volta++) {
      const caixa = { x, y, w, h }, bate = apple.find((a) => cruza(caixa, a));
      if (!bate) break;
      y = bate.y + MARGEM - RESPIRO - h;   // desce para baixo do que bateu
      if (y < tela.origin.y) { y = tela.origin.y + tela.size.height - 24 - h; x += Math.max(w, 180) + RESPIRO; }   // acabou a coluna: próxima
    }
    return [x, y];
  }
  // coberto por um widget da Apple (a pessoa moveu um deles, ou soltou o nosso em cima): sai de baixo
  function desencobrir() {
    if (!mesa || arrasto || expandido) return;
    const f = mesa.frame, caixa = { x: f.origin.x, y: f.origin.y, w: f.size.width, h: f.size.height };
    if (!widgetsApple().some((a) => cruza(caixa, a))) return;
    const [x, y] = lugarLivre(caixa.w, caixa.h);
    mesa.setFrameOrigin($.NSMakePoint(x, y));
    opcoes = pedir("/api/config", "POST", { mesa_x: x, mesa_y: y }) || opcoes;
  }
  function fecharMesa() {
    if (mesa) { mesa.orderOut(null); mesa.close; }
    mesa = null; mesaWeb = null; mesaVidro = null; mesaTam = "desligado"; expandido = false;
  }
  function abrirMesa(tam, c) {
    fecharMesa();
    const [w, h, raio] = TAMANHOS[tam];
    const tela = $.NSScreen.mainScreen.visibleFrame;
    let x = c.mesa_x, y = c.mesa_y;
    if (x == null || y == null) [x, y] = lugarLivre(w, h);
    x = Math.min(Math.max(x, tela.origin.x), tela.origin.x + tela.size.width - w);   // monitor trocado: não some da tela
    y = Math.min(Math.max(y, tela.origin.y), tela.origin.y + tela.size.height - h);
    mesa = $.NSWindow.alloc.initWithContentRectStyleMaskBackingDefer($.NSMakeRect(x, y, w, h), 0, 2, false);   // 0 = sem borda
    mesa.opaque = false;
    mesa.backgroundColor = $.NSColor.clearColor;
    mesa.hasShadow = true;
    mesa.level = NIVEL_MESA;
    mesa.collectionBehavior = 1 | 16 | 64;   // em todas as mesas, parado no Mission Control, fora do Cmd+Tab
    mesa.releasedWhenClosed = false;
    mesa.appearance = apagado ? aparencia("escuro") : aparencia(c.tema);
    const vidro = $.NSVisualEffectView.alloc.initWithFrame($.NSMakeRect(0, 0, w, h));
    vidro.material = 6;        // o mesmo vidro dos popovers
    vidro.blendingMode = 0;    // desfoca o que está atrás da janela (a área de trabalho)
    vidro.state = 1;           // sempre ativo: janela de fundo nunca tem foco
    vidro.wantsLayer = true;
    vidro.layer.cornerRadius = raio;
    vidro.layer.masksToBounds = true;
    const cfgMesa = $.WKWebViewConfiguration.alloc.init;
    cfgMesa.userContentController.addScriptMessageHandlerName(ponte, "carteirada");
    mesaWeb = $.WKWebView.alloc.initWithFrameConfiguration($.NSMakeRect(0, 0, w, h), cfgMesa);
    mesaWeb.customUserAgent = "CarteiradaWidget/1 (Mac)";
    mesaWeb.setValueForKey(false, "drawsBackground");
    mesaWeb.autoresizingMask = 18;
    mesaWeb.loadRequest($.NSURLRequest.requestWithURL($.NSURL.URLWithString(WIDGET + "/?mesa=1&tam=" + PAGINA[tam] + (apagado ? "&desbotado" : ""))));
    vidro.addSubview(mesaWeb);
    mesa.contentView = vidro;
    mesaVidro = vidro;
    rastrear(vidro, "mesa");
    mesa.orderFrontRegardless;
    mesaTam = tam;
  }
  // ---------------------------------------------------------------- avisos do Mac (caiu na conta, data com, DARF, fechamento)
  // o controle decide o que avisar e garante que cada aviso sai uma vez só; aqui só mostra
  const sistema = Application.currentApplication();
  sistema.includeStandardAdditions = true;
  function avisar(r) {
    for (const a of ((r && r.avisos) || []).slice(0, 3)) {
      try { sistema.displayNotification(a.texto, { withTitle: a.titulo }); } catch (e) { registrar("aviso: " + e); }
    }
  }

  // ---------------------------------------------------------------- apagado como os widgets da Apple
  // o macOS deixa os widgets sem cor quando um app está em uso, e coloridos quando a pessoa clica no fundo de tela
  // e as janelas saem da frente. Sem API para isso: Finder ativo e nenhuma janela ocupando a tela é a área de trabalho.
  let apagado = true;
  function mesaEmFoco() {
    const app = $.NSWorkspace.sharedWorkspace.frontmostApplication;
    if (app.isNil()) return null;
    const id = ObjC.unwrap(app.bundleIdentifier);
    if (id === "br.carteirada.widget") return null;   // clicou no próprio widget: fica como estava
    if (id !== "com.apple.finder") return false;
    return !janelaNaTela();
  }
  // alguma janela de app com pelo menos um quarto dela dentro da tela (as que o macOS afastou para a borda não contam)
  function janelaNaTela() {
    const tela = $.NSScreen.screens.objectAtIndex(0).frame.size;
    const lista = ObjC.castRefToObject($.CGWindowListCopyWindowInfo(1 | 16, 0));
    for (let i = 0; i < lista.count; i++) {
      const o = lista.objectAtIndex(i);
      if (Number(ObjC.unwrap(o.objectForKey("kCGWindowLayer"))) !== 0) continue;
      if (Number(ObjC.unwrap(o.objectForKey("kCGWindowAlpha"))) < 0.1) continue;
      const b = ObjC.deepUnwrap(o.objectForKey("kCGWindowBounds"));
      if (b.Width < 120 || b.Height < 120) continue;
      const vx = Math.max(0, Math.min(b.X + b.Width, tela.width) - Math.max(b.X, 0));
      const vy = Math.max(0, Math.min(b.Y + b.Height, tela.height) - Math.max(b.Y, 0));
      if (vx * vy > 0.25 * b.Width * b.Height) return true;
    }
    return false;
  }
  function pintarApagado() {
    if (!mesa || expandido) return;
    mesa.appearance = apagado ? aparencia("escuro") : aparencia(opcoes.tema);
    mesaWeb.evaluateJavaScriptCompletionHandler("window.desbotar && desbotar(" + apagado + ")", null);
  }
  function conferirFoco() {
    const foco = mesaEmFoco();
    if (foco === null || foco === !apagado) return;
    apagado = !foco;
    pintarApagado();
  }

  // ---------------------------------------------------------------- o widget da mesa cresce com o mouse em cima
  // cresce preso pelo canto de cima e, enquanto aberto, fica por cima dos widgets da Apple (ainda atrás das janelas)
  function expandir(sim) {
    if (!mesa || expandido === sim) return;
    const tela = $.NSScreen.mainScreen.visibleFrame;
    if (sim) {
      const f = mesa.frame;
      base = { x: f.origin.x, y: f.origin.y, w: f.size.width, h: f.size.height };
      const W = CRESCIDO[0], H = Math.min(CRESCIDO[1], tela.size.height - 16);
      const x = Math.max(tela.origin.x, Math.min(base.x, tela.origin.x + tela.size.width - W));
      const y = Math.max(tela.origin.y, base.y + base.h - H);
      expandido = true;
      mesa.level = NIVEL_MESA + 3;
      mesaVidro.layer.cornerRadius = CRESCIDO[2];
      mesa.appearance = aparencia(opcoes.tema);   // crescido, acende
      mesaWeb.evaluateJavaScriptCompletionHandler("window.desbotar && desbotar(false); window.mudarTam && mudarTam('g')", null);
      animarJanela($.NSMakeRect(x, y, W, H), 0.42, GAVETA);
    } else {
      expandido = false;
      animarJanela($.NSMakeRect(base.x, base.y, base.w, base.h), 0.3, VAI_E_VOLTA);
      depois(0.3, "recolhido:");   // a página volta ao tamanho pequeno só no fim: até lá, o painel some por baixo
    }
  }
  // o macOS avisa quando o mouse entra e sai (área de rastreio): parado, não gasta nada
  // espera um instante antes de abrir (passar por cima a caminho de outro lugar não abre) e antes de fechar
  const sobre = { mesa: false, botao: false, pop: false };
  let popPorHover = false, esperaSair = false;
  function rastrear(view, qual) {
    const info = $.NSDictionary.dictionaryWithObjectForKey($(qual), $("qual"));
    const area = $.NSTrackingArea.alloc.initWithRectOptionsOwnerUserInfo($.NSZeroRect, 0x01 | 0x80 | 0x200, sensor, info);   // entrou/saiu, sempre, área visível
    view.addTrackingArea(area);
    VIVOS["area_" + qual] = area;
  }
  const depois = (s, sel) => $.NSTimer.scheduledTimerWithTimeIntervalTargetSelectorUserInfoRepeats(s, alvo, sel, $(), false);
  function mouseMudou(qual, dentro) {
    sobre[qual] = dentro;
    if (opcoes.passar === "clique") return;
    if (qual === "mesa") depois(dentro ? 0.28 : 0.45, "conferirMesa:");
    if (qual === "botao") { if (!dentro) esperaSair = false; if (dentro && !pop.shown) depois(0.25, "conferirBarra:"); }
    if ((qual === "botao" || qual === "pop") && !dentro && popPorHover) depois(0.5, "conferirBarra:");
  }
  function conferirMesa() {
    if (!mesa || arrasto || CONFIG.teste) return;
    if (sobre.mesa && !expandido && !(Number($.NSEvent.pressedMouseButtons) & 1)) expandir(true);
    else if (!sobre.mesa && expandido) expandir(false);
  }
  function conferirBarra() {
    if (!pop.shown) {
      if (sobre.botao && !esperaSair && opcoes.passar !== "clique") { abrirPainel(false); popPorHover = true; }
    } else if (popPorHover && !sobre.botao && !sobre.pop) { pop.performClose(null); popPorHover = false; }
  }

  // as opções marcadas no painel valem aqui: barra de menu, área de trabalho e tema
  function aplicarOpcoes(c) {
    if (!c) return;
    const mudou = JSON.stringify(c) !== JSON.stringify(opcoes);
    const antes = opcoes;
    opcoes = c;
    if (!mudou) return;
    barra.visible = c.barra !== false || c.mesa === "desligado";   // nunca some tudo: sem mesa, a barra fica
    pop.appearance = aparencia(c.tema);
    if (c.passar === "clique" && expandido) expandir(false);
    if (c.passar === "clique" && popPorHover) { pop.performClose(null); popPorHover = false; }
    if (c.mesa === "desligado") fecharMesa();
    else if (c.mesa !== mesaTam) abrirMesa(c.mesa, c);
    else if (mesa) {
      mesa.appearance = aparencia(c.tema);
      if (antes.tema !== c.tema || antes.valores !== c.valores)
        mesaWeb.evaluateJavaScriptCompletionHandler("lerConfig().then(() => ultimo && pintar(ultimo))", null);
    }
    if (carregado && (antes.tema !== c.tema || antes.valores !== c.valores))
      web.evaluateJavaScriptCompletionHandler("lerConfig().then(() => ultimo && pintar(ultimo))", null);
  }

  // ---------------------------------------------------------------- texto da barra: variação do dia (colorida) ou a renda do mês
  function pintarTitulo(t) {
    let texto = " —", cor = $.NSColor.secondaryLabelColor;
    if (t && t.fase === "ligado" || t && t.texto && t.texto !== "—") {
      texto = " " + (t.barra || t.texto) + (t.tem_novidade ? " •" : "");
      cor = t.modo === "renda" ? $.NSColor.labelColor   // renda não sobe nem desce no dia: sem verde nem vermelho
        : !t.ao_vivo ? $.NSColor.secondaryLabelColor
        : t.direcao === "alta" ? $.NSColor.systemGreenColor
        : t.direcao === "queda" ? $.NSColor.systemRedColor : $.NSColor.labelColor;
    }
    if (t && t.fase === "desligado") texto = t.texto && t.texto !== "—" ? " " + t.texto : "";
    const fonte = $.NSFont.monospacedDigitSystemFontOfSizeWeight(12, $.NSFontWeightMedium);
    const attrs = $.NSDictionary.dictionaryWithObjectsForKeys($([cor, fonte]), $(["NSColor", "NSFont"]));
    // NSAttributedString.alloc.initWithString… não existe na ponte do JavaScript: monta pelo mutável
    const titulo = $.NSMutableAttributedString.alloc.init;
    titulo.replaceCharactersInRangeWithString($.NSMakeRange(0, 0), $(texto));
    titulo.setAttributesRange(attrs, $.NSMakeRange(0, titulo.length));
    botao.attributedTitle = titulo;
    botao.appearsDisabled = !!(t && t.fase !== "ligado");
  }

  // ---------------------------------------------------------------- menu do botão direito
  let ultimo = null;
  function menu() {
    const m = $.NSMenu.alloc.init;
    const fase = (ultimo && ultimo.fase) || "desligado";
    const add = (titulo, acao, ativo = true) => {
      const it = $.NSMenuItem.alloc.initWithTitleActionKeyEquivalent($(titulo), acao, $(""));
      it.target = alvo;
      it.enabled = ativo;
      m.addItem(it);
      return it;
    };
    const st = add({ ligado: "● Carteirada ligado", ligando: "◌ Ligando…", desligando: "◌ Desligando…", desligado: "○ Carteirada desligado" }[fase] || fase, null, false);
    m.addItem($.NSMenuItem.separatorItem);
    if (fase === "ligado") add("Desligar o Carteirada", "desligar:");
    if (fase === "desligado") add("Ligar o Carteirada", "ligar:");
    add("Abrir o Carteirada", "abrirApp:");
    add("Mostrar o painel", "painel:");
    add("Opções do widget…", "opcoes:");
    m.addItem($.NSMenuItem.separatorItem);
    add("Fechar o widget", "sair:");
    return m;
  }

  ObjC.registerSubclass({
    name: "CarteiradaAlvo",
    methods: {
      "clicou:": {
        types: ["void", ["id"]],
        implementation: seguro(function () {
          const ev = app.currentEvent;
          const direito = Number(ev.type) === Number($.NSEventTypeRightMouseUp) || (ev.modifierFlags & $.NSEventModifierFlagControl);
          if (direito) {
            barra.menu = menu();       // menu só neste clique: o clique normal continua abrindo o painel
            botao.performClick(null);
            barra.menu = null;
          } else abrirPainel(true);
        }),
      },
      "tique:": { types: ["void", ["id"]], implementation: seguro(function () {
        ultimo = pedir("/api/titulo") || { fase: "desligado", texto: "—" };
        pintarTitulo(ultimo);
        aplicarOpcoes(pedir("/api/config"));
        desencobrir();
        conferirFoco();
        pintarApagado();
        avisar(pedir("/api/avisos", "POST"));
      }) },
      "opcoes:": { types: ["void", ["id"]], implementation: seguro(function () {
        if (!pop.shown) abrirPainel(true);
        web.evaluateJavaScriptCompletionHandler("setTimeout(() => document.querySelector('[data-acao=opcoes]').click(), 350)", null);
      }) },
      // arrastar o widget da mesa: segue o mouse enquanto o botão estiver apertado, depois guarda o lugar
      "arrasto:": { types: ["void", ["id"]], implementation: seguro(function (t) {
        if (!arrasto || !mesa) { t.invalidate; arrasto = null; return; }
        const m = $.NSEvent.mouseLocation;
        if (Number($.NSEvent.pressedMouseButtons) & 1) {
          mesa.setFrameOrigin($.NSMakePoint(arrasto.wx + m.x - arrasto.x0, arrasto.wy + m.y - arrasto.y0));
          return;
        }
        t.invalidate;
        arrasto = null;
        const f = mesa.frame;
        let x = f.origin.x, y = f.origin.y;
        if (expandido) { y = f.origin.y + f.size.height - base.h; base.x = x; base.y = y; }   // guarda o lugar do widget pequeno, pelo canto de cima
        opcoes = pedir("/api/config", "POST", { mesa_x: x, mesa_y: y }) || opcoes;
        desencobrir();
      }) },
      "ligar:": { types: ["void", ["id"]], implementation: seguro(function () { pedir("/api/ligar", "POST"); ultimo = { fase: "ligando", texto: (ultimo || {}).texto }; pintarTitulo(ultimo); }) },
      "desligar:": { types: ["void", ["id"]], implementation: seguro(function () { pedir("/api/desligar", "POST"); ultimo = { fase: "desligando", texto: (ultimo || {}).texto }; pintarTitulo(ultimo); }) },
      "abrirApp:": { types: ["void", ["id"]], implementation: seguro(function () { pedir("/api/abrir", "POST"); }) },
      "painel:": { types: ["void", ["id"]], implementation: seguro(function () { abrirPainel(true); }) },
      "testeAbre:": { types: ["void", ["id"]], implementation: seguro(function () { registrar("teste: crescer"); expandir(true); registrar("teste: cresceu " + JSON.stringify([mesa.frame.size.width, mesa.frame.size.height])); }) },
      "testeFecha:": { types: ["void", ["id"]], implementation: seguro(function () { expandir(false); registrar("teste: voltou " + JSON.stringify([mesa.frame.size.width, mesa.frame.size.height])); }) },
      "appMudou:": { types: ["void", ["id"]], implementation: seguro(function () { conferirFoco(); }) },
      // o clique no fundo de tela com o Finder já ativo não troca de app: enquanto o Finder está na frente, confere de vez em quando
      "focoFinder:": { types: ["void", ["id"]], implementation: seguro(function () {
        const app = $.NSWorkspace.sharedWorkspace.frontmostApplication;
        if (mesa && !app.isNil() && ObjC.unwrap(app.bundleIdentifier) === "com.apple.finder") conferirFoco();
      }) },
      "recolhido:": { types: ["void", ["id"]], implementation: seguro(function () {
        if (!mesa || expandido) return;   // o mouse voltou no meio: fica crescido
        mesaVidro.layer.cornerRadius = TAMANHOS[mesaTam][2];
        mesa.level = NIVEL_MESA;
        mesaWeb.evaluateJavaScriptCompletionHandler("window.mudarTam && mudarTam('" + PAGINA[mesaTam] + "')", null);
        pintarApagado();
      }) },
      "conferirMesa:": { types: ["void", ["id"]], implementation: seguro(function () { conferirMesa(); }) },
      "conferirBarra:": { types: ["void", ["id"]], implementation: seguro(function () { conferirBarra(); }) },
      "sair:": {
        types: ["void", ["id"]],
        implementation: seguro(function () {
          if (tarefa && tarefa.running) tarefa.terminate;   // o controle sai junto; o Carteirada, se ligado, continua
          app.terminate(null);
        }),
      },
    },
  });
  const alvo = $.CarteiradaAlvo.alloc.init;
  ObjC.registerSubclass({
    name: "CarteiradaPonte",
    protocols: ["WKScriptMessageHandler"],
    methods: {
      "userContentController:didReceiveScriptMessage:": {
        types: ["void", ["id", "id"]],
        implementation: seguro(function (ucc, msg) {
          const corpo = ObjC.unwrap(msg.body);
          if (typeof corpo === "string" && corpo.startsWith("erro:")) { registrar("página: " + corpo); return; }
          if (corpo === "toque") { if (msg.webView.isEqual(web)) popPorHover = false; return; }   // clicou no painel aberto pelo mouse: fica aberto
          if (typeof corpo === "string" && corpo.startsWith("altura:")) {   // o painel cabe no que tem: sem sobra e sem rolagem à toa
            if (!msg.webView.isEqual(web)) return;
            const h = Math.max(260, Math.min(ALTURA, parseInt(corpo.slice(7), 10) || ALTURA));
            pop.contentSize = $.NSMakeSize(LARGURA, h);
            return;
          }
          if (corpo !== "arrastar" || !mesa || arrasto) return;
          const m = $.NSEvent.mouseLocation, f = mesa.frame;
          arrasto = { x0: m.x, y0: m.y, wx: f.origin.x, wy: f.origin.y };
          $.NSTimer.scheduledTimerWithTimeIntervalTargetSelectorUserInfoRepeats(1 / 60, alvo, "arrasto:", $(), true);
        }),
      },
    },
  });
  ponte = $.CarteiradaPonte.alloc.init;
  ObjC.registerSubclass({
    name: "CarteiradaSensor",
    methods: {
      "mouseEntered:": { types: ["void", ["id"]], implementation: seguro(function (ev) { mouseMudou(ObjC.unwrap(ev.trackingArea.userInfo.objectForKey("qual")), true); }) },
      "mouseExited:": { types: ["void", ["id"]], implementation: seguro(function (ev) { mouseMudou(ObjC.unwrap(ev.trackingArea.userInfo.objectForKey("qual")), false); }) },
    },
  });
  sensor = $.CarteiradaSensor.alloc.init;
  web.configuration.userContentController.addScriptMessageHandlerName(ponte, "carteirada");
  botao.target = alvo;
  botao.action = "clicou:";
  botao.sendActionOn($.NSEventMaskLeftMouseUp | $.NSEventMaskRightMouseUp);

  // primeira leitura quando o controle subir, depois a cada 15 s
  seguro(pintarTitulo)(null);
  $.NSTimer.scheduledTimerWithTimeIntervalTargetSelectorUserInfoRepeats(1.5, alvo, "tique:", $(), false);
  $.NSTimer.scheduledTimerWithTimeIntervalTargetSelectorUserInfoRepeats(15, alvo, "tique:", $(), true);
  rastrear(botao, "botao");
  $.NSWorkspace.sharedWorkspace.notificationCenter.addObserverSelectorNameObject(alvo, "appMudou:", $("NSWorkspaceDidActivateApplicationNotification"), $());
  $.NSTimer.scheduledTimerWithTimeIntervalTargetSelectorUserInfoRepeats(1, alvo, "focoFinder:", $(), true);
  if (CONFIG.teste) { depois(6, "testeAbre:"); depois(10, "testeFecha:"); }
  rastrear(web, "pop");
  Object.assign(VIVOS, { barra, botao, web, pop, alvo, ponte, tarefa, get mesa() { return mesa; } });
}
