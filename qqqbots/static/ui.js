"use strict";
// Paper Desk — piezas de la interfaz: un solo juego de iconos, ayudas de una línea, gráficos con ficha y aviso de cambios.
// Se carga el último: los textos ya están traducidos cuando llegan aquí.

// ------------------------------------------------------------------ iconos: mismos trazos en todo el panel
const GLYPH = {
  "▲": ["M12 6 20 18H4Z", 1, "sube"], "▼": ["M12 18 4 6H20Z", 1, "baja"], "◀": ["M15 5 8 12l7 7"], "▶": ["m9 5 7 7-7 7"], "✎": ["M4 20h4L19 9l-4-4L4 16Z"],
  "✕": ["M6 6l12 12M18 6 6 18"], "✗": ["M6 6l12 12M18 6 6 18"], "✓": ["m5 12.5 4.5 4.5L19 7"], "⚠": ["M12 4 2.8 20h18.4ZM12 10v4.5M12 17.2v.1"], "ℹ": ["M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17ZM12 11v5.5M12 7.6v.1"],
  "↶": ["M8 5 4 9l4 4M4 9h10a6 6 0 0 1 0 12h-3"], "→": ["M4 12h16M14 6l6 6-6 6"], "←": ["M20 12H4M10 6l-6 6 6 6"], "↑": ["M12 20V4M6 10l6-6 6 6"], "↓": ["M12 4v16M6 14l6 6 6-6"],
  "⏳": ["M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17ZM12 7.5V12l3 2"], "○": ["M12 5.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13Z"], "⊘": ["M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17ZM6 18 18 6"],
  "⏸": ["M8 5v14M16 5v14"], "◇": ["M12 4l8 8-8 8-8-8Z"], "⛔": ["M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17ZM7.5 12h9"], "💳": ["M3.5 6h17v12h-17ZM3.5 10h17"],
};
(function () {
  const RE = new RegExp(`(${Object.keys(GLYPH).join("|")})\\uFE0F?`, "u"), SKIP = new Set(["SCRIPT", "STYLE", "TEXTAREA", "PRE", "OPTION", "TITLE", "svg"]);
  function swap(node) {
    const t = node.nodeValue;
    if (!RE.test(t)) return;
    const p = node.parentNode;
    if (!p || SKIP.has(p.nodeName) || (p.closest && p.closest("[data-noi18n]:not(button)"))) return;
    const f = document.createDocumentFragment();
    for (const part of t.split(new RegExp(RE.source, "gu"))) {
      const g = GLYPH[part];
      if (!g) { if (part) f.append(part); continue; }
      const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      s.setAttribute("viewBox", "0 0 24 24");
      s.setAttribute("class", g[1] ? "g fill" : "g");
      if (g[2]) { s.setAttribute("role", "img"); s.setAttribute("aria-label", i18nTr(g[2])); } else s.setAttribute("aria-hidden", "true");
      const d = document.createElementNS("http://www.w3.org/2000/svg", "path");
      d.setAttribute("d", g[0]);
      s.append(d);
      f.append(s);
    }
    p.replaceChild(f, node);
  }
  function walk(root) {
    if (root.nodeType === 3) return swap(root);
    if (root.nodeType !== 1 || SKIP.has(root.nodeName)) return;
    const it = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), list = [];
    while (it.nextNode()) if (RE.test(it.currentNode.nodeValue)) list.push(it.currentNode);
    list.forEach(swap);
  }
  walk(document.body);
  new MutationObserver((ms) => ms.forEach((m) => (m.type === "characterData" ? swap(m.target) : m.addedNodes.forEach(walk)))).observe(document.body, { childList: true, subtree: true, characterData: true });
})();

// ------------------------------------------------------------------ ayudas: una línea y «más» si no cabe
(function () {
  const SEL = ".setrow > div > .muted.small:not(.full):not([id]), .cflab > .muted.small";
  function fit(el) {
    if (!el.isConnected || !el.clientWidth) return;
    if (!el.classList.contains("help")) {
      el.classList.add("help");
      const br = document.createElement("span");  // la ayuda va debajo del título, aunque sobre sitio a su lado
      br.className = "hbr";
      el.before(br);
    }
    const more = el.nextElementSibling && el.nextElementSibling.classList.contains("helpmore") ? el.nextElementSibling : null;
    const cut = el.scrollWidth > el.clientWidth + 2;
    if (!cut && more && !el.classList.contains("open")) more.remove();
    if (cut && !more) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "helpmore";
      b.setAttribute("aria-expanded", "false");
      b.textContent = i18nTr("más");
      el.after(b);
    }
  }
  let wait = null;
  const all = () => { wait = null; document.querySelectorAll(SEL).forEach(fit); };
  const soon = () => { if (!wait) wait = setTimeout(all, 30); };
  new MutationObserver(soon).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"] });
  addEventListener("resize", soon);
  document.addEventListener("click", (e) => {
    const b = e.target.closest(".helpmore");
    if (!b) return;
    e.preventDefault();
    const open = b.previousElementSibling.classList.toggle("open");
    b.setAttribute("aria-expanded", String(open));
    b.textContent = i18nTr(open ? "menos" : "más");
  });
  soon();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(soon);  // con la letra puesta se mide bien
})();

// ------------------------------------------------------------------ lo que cambia de verdad se marca un momento
const LIVE = new Map();
function markChanges(root) {
  for (const el of root.querySelectorAll("[data-live]")) {
    const k = el.dataset.live, v = el.textContent;
    if (LIVE.has(k) && LIVE.get(k) !== v) el.classList.add("chg");
    LIVE.set(k, v);
  }
}
const skel = (n = 4) => `<div role="status" aria-label="${i18nTr("Cargando…")}">${Array.from({ length: n }, (_, i) => `<span class="sk w${(i % 3) + 1}"></span>`).join("")}</div>`;

// ------------------------------------------------------------------ gráficos: ficha con los valores al pasar por encima
// list = () => [{ s: serie, name, color, f: (v) => texto }]
function chartTip(box, chart, list) {
  if (box.dataset.tip || !chart.subscribeCrosshairMove || !window.LightweightCharts) return;
  box.dataset.tip = "1";
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.hidden = true;
  box.append(tip);
  const when = (t) => { const d = typeof t === "string" ? new Date(t + "T12:00:00Z") : typeof t === "number" ? new Date(t * 1000) : new Date(Date.UTC(t.year, t.month - 1, t.day, 12)); return d.toLocaleDateString(I18N_LANG === "en" ? "en-US" : "es-ES", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) + (typeof t === "number" ? ` ${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}` : ""); };
  chart.subscribeCrosshairMove((p) => {
    if (!p.time || !p.point || p.point.x < 0 || p.point.y < 0 || p.point.x > box.clientWidth) { tip.hidden = true; return; }
    const rows = list().map((x) => { const d = x.s && p.seriesData.get(x.s), v = d && (d.value ?? d.close); return v == null ? "" : `<div class="trow"><i style="background:${x.color}"></i><span data-noi18n>${esc(x.name)}</span><b>${x.f(v)}</b></div>`; }).join("");
    if (!rows) { tip.hidden = true; return; }
    tip.innerHTML = `<div class="tday" data-noi18n>${when(p.time)}</div>${rows}`;
    tip.hidden = false;
    const w = tip.offsetWidth, left = p.point.x + 16 + w > box.clientWidth - 60 ? p.point.x - w - 16 : p.point.x + 16;
    tip.style.left = `${Math.max(0, left)}px`;
    tip.style.top = `${Math.max(0, Math.min(p.point.y - 20, box.clientHeight - tip.offsetHeight - 30))}px`;
  });
}
const shortName = (s, n = 16) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
// color con transparencia a partir de una variable del tema (para los rellenos de los gráficos)
function tint(name, a) {
  const h = cv(name).replace("#", "");
  return `rgba(${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)},${a})`;
}
