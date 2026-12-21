// O painel é a mesma página do widget, servida pelo Carteirada neste computador.
const WIDGET = "http://127.0.0.1:8766";
fetch(WIDGET + "/api/fase", { cache: "no-store" })
  .then((r) => { if (!r.ok) throw new Error(); document.getElementById("painel").src = WIDGET + "/?tam=g"; })
  .catch(() => document.body.classList.add("sem-widget"));

// o painel avisa a altura do que tem dentro: o popup encolhe junto (até 600, o máximo do Chrome)
window.addEventListener("message", (ev) => {
  if (ev.origin !== WIDGET || !ev.data || typeof ev.data.carteirada_altura !== "number") return;
  const h = Math.max(260, Math.min(600, Math.round(ev.data.carteirada_altura)));
  document.documentElement.style.height = document.body.style.height = h + "px";
});
