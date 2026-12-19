/* Terminal Gráfico Financeiro Interativo Local (Open-Source MIT — Zero CDN) — Carteirada V3.3 (E3) */
(function () {
  function fmtBrDate(iso) {
    if (!iso) return "";
    const s = String(iso).slice(0, 10);
    const p = s.split("-");
    if (p.length !== 3) return s;
    const h = String(iso).length > 10 ? " " + String(iso).slice(11, 16) : "";
    return `${p[2]}/${p[1]}/${p[0]}${h}`;
  }

  class TerminalChartController {
    constructor(canvas, opts = {}) {
      window.addEventListener("carteirada:tema", () => { try { this.render(); } catch (e) {} });
      this.canvas = canvas;
      this.ctx = canvas.getContext("2d");
      this.opts = Object.assign({
        modo: "candle", // candle | linha | area | barras | heikin_ashi
        escala: "linear", // linear | log | percentual
        sma: true,
        ema: false,
        bollinger: false,
        vwap: false,
        benchmark: null,
        onSaveDrawing: null,
        onDeleteDrawing: null,
        onContextAction: null,
        onViewChange: null,
        onRulerMeasure: null,
        onHudUpdate: null,
      }, opts);

      this.payload = null;
      this.candles = [];
      this.viewStart = 0;
      this.viewEnd = 0;
      this.tool = "cursor";
      this.drawings = [];
      this.undoStack = [];
      this.redoStack = [];
      this.selectedDrawingId = null;
      this.pendingPoint = null;
      this.hoverIdx = -1;
      this.hoverX = -1;
      this.hoverY = -1;
      this.hoverPrice = null;
      this.isPanning = false;
      this.panStartX = 0;
      this.panStartView = [0, 0];
      this.lastMeasure = null;

      this._bindEvents();
    }

    setData(payload, drawings = []) {
      this.payload = payload || { candles: [] };
      this.candles = (this.payload.candles || []).slice();
      this.drawings = (drawings || []).map((d) => ({ ...d, pontos: (d.pontos || []).slice() }));
      this.autoFit(false);
      this.render();
    }

    setOptions(patch) {
      Object.assign(this.opts, patch || {});
      this.render();
    }

    setTool(toolName) {
      this.tool = toolName || "cursor";
      this.pendingPoint = null;
      this.canvas.style.cursor = this.tool === "cursor" ? "crosshair" : "cell";
      this.render();
    }

    autoFit(notify = true) {
      const n = this.candles.length;
      this.viewStart = Math.max(0, n - 120);
      this.viewEnd = n;
      if (notify && this.opts.onViewChange) this.opts.onViewChange(this.viewStart, this.viewEnd);
      this.render();
    }

    goToLatest() {
      const span = Math.max(20, this.viewEnd - this.viewStart);
      this.viewEnd = this.candles.length;
      this.viewStart = Math.max(0, this.viewEnd - span);
      this.render();
    }

    goToDate(isoDate) {
      if (!isoDate || !this.candles.length) return;
      const target = String(isoDate).slice(0, 10);
      let idx = this.candles.findIndex((c) => String(c.t || "").slice(0, 10) >= target);
      if (idx < 0) idx = this.candles.length - 1;
      const span = Math.max(30, this.viewEnd - this.viewStart);
      this.viewStart = Math.max(0, Math.min(this.candles.length - span, idx - Math.floor(span / 2)));
      this.viewEnd = Math.min(this.candles.length, this.viewStart + span);
      this.render();
    }

    syncView(start, end) {
      if (!this.candles.length) return;
      this.viewStart = Math.max(0, Math.min(this.candles.length - 10, start));
      this.viewEnd = Math.max(this.viewStart + 10, Math.min(this.candles.length, end));
      this.render();
    }

    undo() {
      if (!this.undoStack.length) return;
      this.redoStack.push(JSON.stringify(this.drawings));
      this.drawings = JSON.parse(this.undoStack.pop());
      this.render();
    }

    redo() {
      if (!this.redoStack.length) return;
      this.undoStack.push(JSON.stringify(this.drawings));
      this.drawings = JSON.parse(this.redoStack.pop());
      this.render();
    }

    _pushUndo() {
      this.undoStack.push(JSON.stringify(this.drawings));
      if (this.undoStack.length > 30) this.undoStack.shift();
      this.redoStack = [];
    }

    deleteSelected() {
      if (!this.selectedDrawingId) return;
      const d = this.drawings.find((x) => x.id === this.selectedDrawingId);
      if (!d || d.bloqueado) return;
      this._pushUndo();
      this.drawings = this.drawings.filter((x) => x.id !== this.selectedDrawingId);
      if (this.opts.onDeleteDrawing && d.id && Number(d.id) > 0) this.opts.onDeleteDrawing(d.id);
      this.selectedDrawingId = null;
      this.render();
    }

    _layout() {
      const rect = this.canvas.getBoundingClientRect();
      const W = Math.max(340, Math.floor(rect.width || 800));
      const H = Math.max(280, Math.floor(rect.height || 380));
      const padL = 12, padR = 72, padT = 26, padB = 28;
      const volH = Math.min(56, Math.floor(H * 0.16));
      const chartH = H - padT - padB - volH - 8;
      const chartW = W - padL - padR;
      return { W, H, padL, padR, padT, padB, volH, chartH, chartW };
    }

    _scaleTransform(v, basePrice) {
      if (this.opts.escala === "log") return Math.log(Math.max(1e-6, v));
      if (this.opts.escala === "percentual") {
        const b = basePrice && basePrice > 0 ? basePrice : 1;
        return ((v / b) - 1) * 100;
      }
      return v;
    }

    _invTransform(tv, basePrice) {
      if (this.opts.escala === "log") return Math.exp(tv);
      if (this.opts.escala === "percentual") {
        const b = basePrice && basePrice > 0 ? basePrice : 1;
        return b * (1 + tv / 100);
      }
      return tv;
    }

    _metrics() {
      const L = this._layout();
      const slice = this.candles.slice(this.viewStart, this.viewEnd);
      const basePrice = slice.length ? (slice[0].c || 1) : 1;
      let minV = Infinity, maxV = -Infinity, maxVol = 1;
      for (const c of slice) {
        minV = Math.min(minV, this._scaleTransform(c.l, basePrice));
        maxV = Math.max(maxV, this._scaleTransform(c.h, basePrice));
        maxVol = Math.max(maxVol, c.v || 0);
      }
      if (!isFinite(minV) || !isFinite(maxV)) { minV = 0; maxV = 100; }
      const span = maxV - minV || 1;
      minV -= span * 0.06;
      maxV += span * 0.06;
      const spanP = maxV - minV;
      const n = Math.max(1, slice.length);
      const xOf = (localIdx) => L.padL + ((localIdx + 0.5) / n) * L.chartW;
      const yOf = (price) => L.padT + (1 - (this._scaleTransform(price, basePrice) - minV) / spanP) * L.chartH;
      const priceAtY = (y) => {
        const frac = 1 - (y - L.padT) / L.chartH;
        const tv = minV + frac * spanP;
        return this._invTransform(tv, basePrice);
      };
      const localIdxAtX = (x) => {
        const raw = Math.floor(((x - L.padL) / L.chartW) * n);
        return Math.max(0, Math.min(slice.length - 1, raw));
      };
      const idxOfTs = (ts) => {
        const key = String(ts || "").slice(0, 10);
        for (let i = 0; i < this.candles.length; i++) {
          if (String(this.candles[i].t || "").slice(0, 10) >= key) return i;
        }
        return this.candles.length - 1;
      };
      return { ...L, slice, basePrice, minV, maxV, spanP, maxVol, n, xOf, yOf, priceAtY, localIdxAtX, idxOfTs };
    }

    _bindEvents() {
      const c = this.canvas;
      c.addEventListener("wheel", (e) => {
        if (!this.candles.length) return;
        e.preventDefault();
        const rect = c.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const M = this._metrics();
        const rel = Math.max(0, Math.min(1, (x - M.padL) / M.chartW));
        const span = this.viewEnd - this.viewStart;
        const factor = e.deltaY > 0 ? 1.15 : 0.87;
        const novoSpan = Math.max(15, Math.min(this.candles.length, Math.round(span * factor)));
        const anchor = this.viewStart + span * rel;
        let ns = Math.round(anchor - novoSpan * rel);
        let ne = ns + novoSpan;
        if (ns < 0) { ns = 0; ne = Math.min(this.candles.length, novoSpan); }
        if (ne > this.candles.length) { ne = this.candles.length; ns = Math.max(0, ne - novoSpan); }
        this.viewStart = ns;
        this.viewEnd = ne;
        if (this.opts.onViewChange) this.opts.onViewChange(ns, ne);
        this.render();
      }, { passive: false });

      c.addEventListener("mousedown", (e) => {
        if (e.button !== 0 || !this.candles.length) return;
        const rect = c.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const M = this._metrics();
        const lIdx = M.localIdxAtX(x);
        const gIdx = this.viewStart + lIdx;
        const candle = this.candles[gIdx];
        const price = Number(M.priceAtY(y).toFixed(2));
        const ts = candle ? String(candle.t) : "";

        if (this.tool === "cursor") {
          this.isPanning = true;
          this.panStartX = e.clientX;
          this.panStartView = [this.viewStart, this.viewEnd];
          return;
        }

        const oneClickTools = ["linha_horizontal", "suporte", "resistencia", "linha_vertical", "texto"];
        if (oneClickTools.includes(this.tool)) {
          let label = "";
          if (this.tool === "texto") {
            label = window.prompt("Texto da anotação no gráfico:", "Observação") || "Anotação";
          }
          const desenho = {
            id: -Date.now(),
            tipo: this.tool,
            nome: label || `${this.tool.replace("_", " ")} (${price.toFixed(2)})`,
            pontos: [{ t: ts, preco: price }],
            visivel: true,
            bloqueado: false,
            estilo: { cor: this.tool === "suporte" ? "#34d399" : this.tool === "resistencia" ? "#f87171" : "#f59e0b" },
          };
          this._pushUndo();
          this.drawings.push(desenho);
          this.selectedDrawingId = desenho.id;
          if (this.opts.onSaveDrawing) this.opts.onSaveDrawing(desenho);
          this.setTool("cursor");
          return;
        }

        // Ferramentas de 2 pontos (tendencia, raio, canal_paralelo, retangulo, fibonacci, regua)
        if (!this.pendingPoint) {
          this.pendingPoint = { t: ts, preco: price, gIdx };
          this.render();
        } else {
          const p1 = this.pendingPoint;
          const p2 = { t: ts, preco: price, gIdx };
          if (this.tool === "regua") {
            const bars = Math.abs(p2.gIdx - p1.gIdx);
            const diff = p2.preco - p1.preco;
            const pct = p1.preco > 0 ? (diff / p1.preco) * 100 : 0;
            this.lastMeasure = { p1, p2, bars, diff, pct };
            if (this.opts.onRulerMeasure) this.opts.onRulerMeasure(this.lastMeasure);
            this.pendingPoint = null;
            this.setTool("cursor");
            return;
          }
          const desenho = {
            id: -Date.now(),
            tipo: this.tool,
            nome: `${this.tool.replace("_", " ")} (${fmtBrDate(p1.t)} → ${fmtBrDate(p2.t)})`,
            pontos: [{ t: p1.t, preco: p1.preco }, { t: p2.t, preco: p2.preco }],
            visivel: true,
            bloqueado: false,
            estilo: { cor: "#fb923c" },
          };
          this._pushUndo();
          this.drawings.push(desenho);
          this.selectedDrawingId = desenho.id;
          this.pendingPoint = null;
          if (this.opts.onSaveDrawing) this.opts.onSaveDrawing(desenho);
          this.setTool("cursor");
        }
      });

      window.addEventListener("mousemove", (e) => {
        if (!this.candles.length) return;
        const rect = c.getBoundingClientRect();
        if (this.isPanning) {
          const M = this._metrics();
          const dx = e.clientX - this.panStartX;
          const barsShift = Math.round((-dx / M.chartW) * (this.panStartView[1] - this.panStartView[0]));
          const span = this.panStartView[1] - this.panStartView[0];
          let ns = Math.max(0, Math.min(this.candles.length - span, this.panStartView[0] + barsShift));
          this.viewStart = ns;
          this.viewEnd = ns + span;
          if (this.opts.onViewChange) this.opts.onViewChange(this.viewStart, this.viewEnd);
          this.render();
          return;
        }
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        if (x >= 0 && x <= rect.width && y >= 0 && y <= rect.height) {
          const M = this._metrics();
          this.hoverX = x;
          this.hoverY = y;
          this.hoverIdx = M.localIdxAtX(x);
          this.hoverPrice = M.priceAtY(y);
          if (this.opts.onHudUpdate && M.slice[this.hoverIdx]) {
            this.opts.onHudUpdate(M.slice[this.hoverIdx]);
          }
          this.render();
        }
      });

      window.addEventListener("mouseup", () => {
        this.isPanning = false;
      });

      c.addEventListener("mouseleave", () => {
        this.hoverIdx = -1;
        this.hoverX = -1;
        this.hoverY = -1;
        this.render();
      });

      c.addEventListener("dblclick", () => this.autoFit());

      c.addEventListener("contextmenu", (e) => {
        if (!this.candles.length) return;
        e.preventDefault();
        const rect = c.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const M = this._metrics();
        const lIdx = M.localIdxAtX(x);
        const candle = M.slice[lIdx] || M.slice[M.slice.length - 1];
        const price = Number(M.priceAtY(y).toFixed(2));
        this._showContextMenu(e.clientX, e.clientY, {
          price,
          date: candle ? String(candle.t) : "",
          candle,
          drawings: this.drawings,
        });
      });
    }

    _showContextMenu(clientX, clientY, ctxData) {
      const old = document.getElementById("chart-ctx-menu");
      if (old) old.remove();
      const menu = document.createElement("div");
      menu.id = "chart-ctx-menu";
      menu.className = "chart-ctx-menu";
      menu.style.left = `${clientX}px`;
      menu.style.top = `${clientY}px`;
      const itens = [
        { acao: "criar_alerta", label: `Criar alerta neste nível (R$ ${ctxData.price.toFixed(2)})` },
        { acao: "iniciar_replay", label: `Iniciar replay a partir de ${fmtBrDate(ctxData.date)}` },
        { acao: "usar_estrategia", label: `Usar nível R$ ${ctxData.price.toFixed(2)} na estratégia visual` },
        { acao: "marcar_resistencia", label: `Traçar resistência em R$ ${ctxData.price.toFixed(2)}` },
        { acao: "marcar_suporte", label: `Traçar suporte em R$ ${ctxData.price.toFixed(2)}` },
      ];
      menu.innerHTML = itens.map((it) => `<button type="button" data-acao="${it.acao}">${it.label}</button>`).join("");
      document.body.appendChild(menu);

      const close = () => { menu.remove(); document.removeEventListener("click", close); };
      setTimeout(() => document.addEventListener("click", close), 20);
      menu.querySelectorAll("button").forEach((b) => {
        b.addEventListener("click", () => {
          const acao = b.dataset.acao;
          if (acao === "marcar_resistencia" || acao === "marcar_suporte") {
            const tp = acao === "marcar_resistencia" ? "resistencia" : "suporte";
            const d = {
              id: -Date.now(),
              tipo: tp,
              nome: `${tp === "resistencia" ? "Resistência" : "Suporte"} R$ ${ctxData.price.toFixed(2)}`,
              pontos: [{ t: ctxData.date, preco: ctxData.price }],
              visivel: true,
              bloqueado: false,
              estilo: { cor: tp === "resistencia" ? "#f87171" : "#34d399" },
            };
            this._pushUndo();
            this.drawings.push(d);
            if (this.opts.onSaveDrawing) this.opts.onSaveDrawing(d);
            this.render();
          } else if (this.opts.onContextAction) {
            this.opts.onContextAction(acao, ctxData);
          }
          close();
        });
      });
    }

    _drawDrawings(ctx, M) {
      for (const d of this.drawings) {
        if (d.visivel === false) continue;
        const pts = d.pontos || [];
        if (!pts.length) continue;
        const cor = (d.estilo && d.estilo.cor) || (d.tipo === "suporte" ? "#34d399" : d.tipo === "resistencia" ? "#f87171" : "#f59e0b");
        ctx.save();
        ctx.strokeStyle = cor;
        ctx.fillStyle = cor;
        ctx.lineWidth = d.id === this.selectedDrawingId ? 2.4 : 1.6;

        if (d.tipo === "linha_horizontal" || d.tipo === "suporte" || d.tipo === "resistencia") {
          const y = M.yOf(pts[0].preco);
          if (d.tipo === "resistencia") ctx.setLineDash([6, 4]);
          ctx.beginPath(); ctx.moveTo(M.padL, y); ctx.lineTo(M.W - M.padR, y); ctx.stroke();
          ctx.setLineDash([]);
          ctx.font = "10px ui-monospace, monospace";
          ctx.fillText(`${d.nome || d.tipo} (${Number(pts[0].preco).toFixed(2)})`, M.padL + 6, y - 4);
        } else if (d.tipo === "linha_vertical") {
          const gi = M.idxOfTs(pts[0].t);
          const x = M.xOf(gi - this.viewStart);
          ctx.setLineDash([4, 4]);
          ctx.beginPath(); ctx.moveTo(x, M.padT); ctx.lineTo(x, M.padT + M.chartH); ctx.stroke();
        } else if (d.tipo === "texto") {
          const gi = M.idxOfTs(pts[0].t);
          const x = M.xOf(gi - this.viewStart);
          const y = M.yOf(pts[0].preco);
          ctx.font = "11px sans-serif";
          ctx.fillText(d.nome || "Nota", x, y);
        } else if (pts.length >= 2) {
          const x1 = M.xOf(M.idxOfTs(pts[0].t) - this.viewStart);
          const y1 = M.yOf(pts[0].preco);
          const x2 = M.xOf(M.idxOfTs(pts[1].t) - this.viewStart);
          const y2 = M.yOf(pts[1].preco);
          if (d.tipo === "linha_tendencia" || d.tipo === "raio") {
            let ex = x2, ey = y2;
            if (d.tipo === "raio" && x2 !== x1) {
              const slope = (y2 - y1) / (x2 - x1);
              ex = M.W - M.padR;
              ey = y1 + slope * (ex - x1);
            }
            ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(ex, ey); ctx.stroke();
            ctx.beginPath(); ctx.arc(x1, y1, 3, 0, Math.PI * 2); ctx.arc(x2, y2, 3, 0, Math.PI * 2); ctx.fill();
          } else if (d.tipo === "canal_paralelo") {
            ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
            ctx.setLineDash([4, 3]);
            ctx.beginPath(); ctx.moveTo(x1, y1 - 24); ctx.lineTo(x2, y2 - 24); ctx.stroke();
            ctx.fillStyle = "rgba(251,146,60,0.08)";
            ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.lineTo(x2, y2 - 24); ctx.lineTo(x1, y1 - 24); ctx.closePath(); ctx.fill();
          } else if (d.tipo === "retangulo") {
            ctx.fillStyle = "rgba(245,158,11,0.12)";
            ctx.fillRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
            ctx.strokeRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
          } else if (d.tipo === "fibonacci") {
            const niveis = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
            const pA = pts[0].preco, pB = pts[1].preco;
            ctx.font = "10px ui-monospace, monospace";
            niveis.forEach((nv) => {
              const pv = pA + (pB - pA) * nv;
              const yn = M.yOf(pv);
              ctx.setLineDash([3, 3]);
              ctx.beginPath(); ctx.moveTo(Math.min(x1, x2), yn); ctx.lineTo(M.W - M.padR, yn); ctx.stroke();
              ctx.fillText(`Fib ${(nv * 100).toFixed(1)}% (${pv.toFixed(2)})`, Math.min(x1, x2) + 4, yn - 3);
            });
          }
        }
        ctx.restore();
      }

      // Régua ativa (última medição)
      if (this.lastMeasure) {
        const { p1, p2, bars, diff, pct } = this.lastMeasure;
        const x1 = M.xOf(p1.gIdx - this.viewStart);
        const y1 = M.yOf(p1.preco);
        const x2 = M.xOf(p2.gIdx - this.viewStart);
        const y2 = M.yOf(p2.preco);
        ctx.save();
        ctx.fillStyle = pct >= 0 ? "rgba(52,211,153,0.14)" : "rgba(248,113,113,0.14)";
        ctx.strokeStyle = pct >= 0 ? "#34d399" : "#f87171";
        ctx.fillRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
        ctx.strokeRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
        ctx.fillStyle = corTema("--text", "#f5f5f4");
        ctx.font = "11px ui-monospace, monospace";
        ctx.fillText(`Régua: ${diff >= 0 ? "+" : ""}${diff.toFixed(2)} (${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%) · ${bars} barras`, Math.min(x1, x2) + 6, Math.min(y1, y2) + 14);
        ctx.restore();
      }
    }

    render() {
      if (!this.canvas || !this.candles.length) return;
      const dpr = window.devicePixelRatio || 1;
      const M = this._metrics();
      this.canvas.width = M.W * dpr;
      this.canvas.height = M.H * dpr;
      const ctx = this.ctx;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      ctx.clearRect(0, 0, M.W, M.H);
      ctx.fillStyle = corTema("--chart-bg", "#11100f");
      ctx.fillRect(0, 0, M.W, M.H);

      // Grid horizontal + eixo Y
      ctx.strokeStyle = corTema("--chart-grid", "rgba(255,255,255,0.06)");
      ctx.fillStyle = corTema("--chart-text", "#8b837b");
      ctx.font = "11px ui-monospace, monospace";
      for (let g = 0; g <= 4; g++) {
        const gy = M.padT + (g / 4) * M.chartH;
        const tv = M.maxV - (g / 4) * M.spanP;
        const label = this.opts.escala === "percentual"
          ? `${tv >= 0 ? "+" : ""}${tv.toFixed(1)}%`
          : this._invTransform(tv, M.basePrice).toFixed(2);
        ctx.beginPath(); ctx.moveTo(M.padL, gy); ctx.lineTo(M.W - M.padR, gy); ctx.stroke();
        ctx.fillText(label, M.W - M.padR + 6, gy + 4);
      }

      // Volume
      const volBase = M.H - M.padB;
      const barW = Math.max(2, (M.chartW / M.n) * 0.66);
      M.slice.forEach((c, i) => {
        const vh = ((c.v || 0) / M.maxVol) * M.volH;
        ctx.fillStyle = c.c >= c.o ? "rgba(52,211,153,0.28)" : "rgba(248,113,113,0.28)";
        ctx.fillRect(M.xOf(i) - barW / 2, volBase - vh, barW, vh);
      });

      const ind = (this.payload && this.payload.indicadores) || {};
      const drawSeries = (arr, color, dash = []) => {
        if (!arr || !arr.length) return;
        ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = 1.4; ctx.setLineDash(dash);
        ctx.beginPath(); let s = false;
        for (let i = 0; i < M.slice.length; i++) {
          const v = arr[this.viewStart + i];
          if (v == null) continue;
          const x = M.xOf(i), y = M.yOf(v);
          if (!s) { ctx.moveTo(x, y); s = true; } else ctx.lineTo(x, y);
        }
        ctx.stroke(); ctx.restore();
      };

      if (this.opts.bollinger && ind.bollinger) {
        drawSeries(ind.bollinger.superior, "rgba(96,165,250,0.5)", [4, 3]);
        drawSeries(ind.bollinger.inferior, "rgba(96,165,250,0.5)", [4, 3]);
      }
      if (this.opts.sma) {
        drawSeries(ind.sma20, "#f97316");
        drawSeries(ind.sma50, "#60a5fa");
      }
      if (this.opts.ema) {
        drawSeries(ind.ema9, "#a78bfa");
        drawSeries(ind.ema21, "#2dd4bf");
      }
      if (this.opts.vwap) {
        drawSeries(ind.vwap, "#facc15", [5, 3]);
      }

      // Candles / Linha / Área / Barras
      const modo = this.opts.modo || "candle";
      if (modo === "linha" || modo === "area") {
        ctx.beginPath();
        M.slice.forEach((c, i) => {
          const x = M.xOf(i), y = M.yOf(c.c);
          if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        });
        ctx.strokeStyle = "#fb923c"; ctx.lineWidth = 2; ctx.stroke();
        if (modo === "area") {
          ctx.lineTo(M.xOf(M.slice.length - 1), M.padT + M.chartH);
          ctx.lineTo(M.xOf(0), M.padT + M.chartH);
          ctx.closePath();
          const grad = ctx.createLinearGradient(0, M.padT, 0, M.padT + M.chartH);
          grad.addColorStop(0, "rgba(249,115,22,0.35)");
          grad.addColorStop(1, "rgba(249,115,22,0)");
          ctx.fillStyle = grad; ctx.fill();
        }
      } else {
        M.slice.forEach((c, i) => {
          const x = M.xOf(i);
          const yH = M.yOf(c.h), yL = M.yOf(c.l), yO = M.yOf(c.o), yC = M.yOf(c.c);
          const alta = c.c >= c.o;
          const cor = alta ? "#34d399" : "#f87171";
          ctx.strokeStyle = cor; ctx.fillStyle = cor; ctx.lineWidth = 1.2;
          ctx.beginPath(); ctx.moveTo(x, yH); ctx.lineTo(x, yL); ctx.stroke();
          if (modo === "barras") {
            ctx.beginPath(); ctx.moveTo(x - barW / 2, yO); ctx.lineTo(x, yO);
            ctx.moveTo(x, yC); ctx.lineTo(x + barW / 2, yC); ctx.stroke();
          } else {
            const top = Math.min(yO, yC), hBody = Math.max(1.5, Math.abs(yC - yO));
            ctx.fillRect(x - barW / 2, top, barW, hBody);
          }
        });
      }

      // Benchmark overlay (escala percentual normalizada sobre o período visível)
      if (this.opts.benchmark && this.opts.benchmark.candles && this.opts.benchmark.candles.length) {
        const bMap = new Map(this.opts.benchmark.candles.map((b) => [String(b.t).slice(0, 10), b.c]));
        let firstB = null;
        ctx.save(); ctx.strokeStyle = "#38bdf8"; ctx.lineWidth = 1.6; ctx.setLineDash([5, 3]);
        ctx.beginPath(); let s = false;
        M.slice.forEach((c, i) => {
          const bc = bMap.get(String(c.t).slice(0, 10));
          if (bc == null) return;
          if (firstB == null) firstB = bc;
          const equivPrice = M.basePrice * (bc / firstB);
          const x = M.xOf(i), y = M.yOf(equivPrice);
          if (!s) { ctx.moveTo(x, y); s = true; } else ctx.lineTo(x, y);
        });
        ctx.stroke(); ctx.restore();
      }

      // Desenhos ancorados
      this._drawDrawings(ctx, M);

      // Eixo X (datas BR)
      const stepX = Math.max(1, Math.floor(M.slice.length / 6));
      ctx.fillStyle = corTema("--chart-text", "#8b837b");
      ctx.font = "10px ui-monospace, monospace";
      M.slice.forEach((c, i) => {
        if (i % stepX === 0 || i === M.slice.length - 1) {
          ctx.fillText(fmtBrDate(c.t).slice(0, 10), M.xOf(i) - 24, M.H - 8);
        }
      });

      // HUD OHLCV no topo
      const hudC = (this.hoverIdx >= 0 && M.slice[this.hoverIdx]) ? M.slice[this.hoverIdx] : M.slice[M.slice.length - 1];
      if (hudC) {
        ctx.fillStyle = corTema("--text", "#e7e5e4");
        ctx.font = "11px ui-monospace, monospace";
        const varPct = hudC.o > 0 ? ((hudC.c / hudC.o) - 1) * 100 : 0;
        const hudTxt = `${this.payload.ticker || ""} · ${fmtBrDate(hudC.t)}  A:${Number(hudC.o).toFixed(2)}  M:${Number(hudC.h).toFixed(2)}  m:${Number(hudC.l).toFixed(2)}  F:${Number(hudC.c).toFixed(2)} (${varPct >= 0 ? "+" : ""}${varPct.toFixed(2)}%)  Vol:${Math.round(hudC.v || 0).toLocaleString("pt-BR")}`;
        ctx.fillText(hudTxt, M.padL, 16);
      }

      // Crosshair interativo
      if (this.hoverX >= M.padL && this.hoverX <= M.W - M.padR && this.hoverY >= M.padT && this.hoverY <= M.padT + M.chartH) {
        ctx.save();
        ctx.strokeStyle = corTema("--chart-ref", "rgba(255,255,255,0.28)");
        ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(this.hoverX, M.padT); ctx.lineTo(this.hoverX, M.padT + M.chartH); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(M.padL, this.hoverY); ctx.lineTo(M.W - M.padR, this.hoverY); ctx.stroke();
        ctx.setLineDash([]);
        // Badge de preço no eixo Y
        ctx.fillStyle = "#f59e0b";
        ctx.fillRect(M.W - M.padR + 2, this.hoverY - 9, M.padR - 4, 18);
        ctx.fillStyle = corTema("--chart-bg", "#11100f");
        ctx.font = "bold 10px ui-monospace, monospace";
        const pLbl = this.opts.escala === "percentual"
          ? `${this._scaleTransform(this.hoverPrice, M.basePrice).toFixed(1)}%`
          : Number(this.hoverPrice).toFixed(2);
        ctx.fillText(pLbl, M.W - M.padR + 6, this.hoverY + 3);
        ctx.restore();
      }

      // Ponto pendente de desenho de 2 cliques
      if (this.pendingPoint) {
        const px = M.xOf(this.pendingPoint.gIdx - this.viewStart);
        const py = M.yOf(this.pendingPoint.preco);
        ctx.fillStyle = "#f59e0b";
        ctx.beginPath(); ctx.arc(px, py, 4, 0, Math.PI * 2); ctx.fill();
      }
    }
  }

  window.TerminalChartController = TerminalChartController;

  // Compatibilidade retroativa com renderTerminalChart(canvas, payload, opts)
  window.renderTerminalChart = function (canvas, payload, opts = {}) {
    if (!canvas) return null;
    if (!canvas._tcController) {
      canvas._tcController = new TerminalChartController(canvas, opts);
    } else {
      canvas._tcController.setOptions(opts);
    }
    canvas._tcController.setData(payload, opts.drawings || canvas._tcController.drawings || []);
    return canvas._tcController;
  };
})();
