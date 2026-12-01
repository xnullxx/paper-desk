"use strict";
// Paper Desk — accesibilidad: lo que se puede deducir de lo que hay en pantalla se añade aquí una sola vez, para el lector
// de pantalla (qué botón está elegido, cómo se llama cada casilla) y para el teclado.

(function () {
  const PRESS = ".seg button, .hchip, .swatch, .lgd";
  const name = (el, t) => { if (t && !el.getAttribute("aria-label") && !(el.labels && el.labels.length)) el.setAttribute("aria-label", t); };
  function fix(root) {
    if (root.nodeType !== 1) return;
    const all = (s) => [...(root.matches(s) ? [root] : []), ...root.querySelectorAll(s)];
    all(PRESS).forEach((b) => { if (!b.getAttribute("role")) b.setAttribute("aria-pressed", String(b.classList.contains("lgd") ? !b.classList.contains("off") : b.classList.contains("on"))); });
    // casillas de una fila: se llaman como la fila
    all(".cfrow input, .cfrow select, .cfrow textarea, .setrow input, .setrow select").forEach((x) => {
      const row = x.closest(".cfrow, .setrow"), b = row && row.querySelector("b");
      if (b) name(x, b.textContent.trim());
    });
    all(".cfrow .seg, .setrow .seg, .cfrow .hours, .cfrow .swatches").forEach((x) => {
      const b = x.closest(".cfrow, .setrow").querySelector("b");
      if (b && !x.getAttribute("role")) { x.setAttribute("role", "group"); x.setAttribute("aria-label", b.textContent.trim()); }
    });
    all(".cond select, .cond input").forEach((x) => {
      const kind = x.dataset.cbKind || "";
      name(x, /left$/.test(kind) ? "qué mirar" : /right$/.test(kind) ? "con qué compararlo" : x.classList.contains("opsel") ? "comparación" : "valor");
    });
    all(".ruleblock").forEach((x) => {
      const h = x.querySelector("h3");
      if (h && !x.hasAttribute("role")) { x.setAttribute("role", "group"); x.setAttribute("aria-label", h.textContent.replace("…", "").trim()); }
    });
    all("input[placeholder], textarea[placeholder]").forEach((x) => name(x, x.placeholder));
    all(".tablewrap").forEach((x) => { if (x.scrollWidth > x.clientWidth + 2 && !x.hasAttribute("tabindex")) x.setAttribute("tabindex", "0"); });
  }
  fix(document.body);
  new MutationObserver((ms) => {
    for (const m of ms) {
      if (m.type === "attributes") { if (m.target.matches(PRESS)) fix(m.target); } else m.addedNodes.forEach(fix);
    }
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });

  // pestañas: con las flechas se pasa de una a otra
  document.addEventListener("keydown", (e) => {
    const t = e.target.closest && e.target.closest(".subtabs [role=tab]");
    if (!t || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    const list = [...t.parentNode.querySelectorAll('[role="tab"]')], x = list[(list.indexOf(t) + (e.key === "ArrowRight" ? 1 : list.length - 1)) % list.length];
    const key = x.dataset.htab !== undefined ? `[data-htab="${x.dataset.htab}"]` : `.subtabs [data-crtab="${x.dataset.crtab}"]`;
    x.click();
    setTimeout(() => { const y = document.querySelector(key); if (y) y.focus(); }, 120);
  });
  document.querySelector(".skip").addEventListener("click", (e) => {
    e.preventDefault();
    const c = document.getElementById("contenido");
    c.focus();
    c.scrollIntoView();
  });
})();
