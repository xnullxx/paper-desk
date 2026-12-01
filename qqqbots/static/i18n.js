"use strict";
// Paper Desk — idioma del panel (español / English). El panel está escrito en español; con "EN" se traduce lo que
// se ve en pantalla (textos, botones, ayudas, avisos) con un diccionario, sin tocar los datos ni los números.
// Para añadir un idioma: otra tabla como I18N_EN y una opción en el selector de index.html.

const I18N_LANG = localStorage.getItem("pd_lang") || "es";

function i18nTr(s) { return s; }  // se rellena abajo si el idioma no es el español

(function () {
  const sel = document.getElementById("langSel");
  if (sel) {
    sel.value = I18N_LANG;
    sel.addEventListener("change", () => { localStorage.setItem("pd_lang", sel.value); location.reload(); });
  }
  if (I18N_LANG === "es" || typeof I18N_EN === "undefined") return;
  const D = I18N_EN;
  const FRAG = Object.entries(D.frag).sort((a, b) => b[0].length - a[0].length);
  const LETTERS = /[a-záéíóúñü¿¡]/i;
  const cache = new Map();

  function tr(s) {
    const t = s.trim();
    if (!t || !LETTERS.test(t)) return s;
    if (cache.has(t)) { const c = cache.get(t); return c === null ? s : s.replace(t, c); }
    let out = D.exact[t];
    if (out == null) {  // frases con números: patrones y luego trozos conocidos, en cadena
      let x = t;
      for (const [re, rep] of D.re) { re.lastIndex = 0; if (re.test(x)) { re.lastIndex = 0; x = x.replace(re, rep); } }
      if (D.exact[x] != null) x = D.exact[x];
      for (const [a, b] of FRAG) if (x.includes(a)) x = x.split(a).join(b);
      out = x !== t ? x : null;
    }
    if (cache.size > 20000) cache.clear();
    cache.set(t, out);
    return out == null ? s : s.replace(t, out);
  }
  i18nTr = tr;  // eslint-disable-line no-func-assign

  const SKIP = new Set(["SCRIPT", "STYLE", "TEXTAREA", "CODE", "PRE"]);
  const own = (el) => el && el.closest && el.closest("[data-noi18n]");  // lo que escribe la persona no se traduce
  const ATTRS = ["placeholder", "title", "aria-label", "data-l"];
  function walk(root) {
    if (root.nodeType === 3) {
      const p = root.parentNode;
      if (p && !SKIP.has(p.nodeName) && !own(p)) { const v = tr(root.nodeValue); if (v !== root.nodeValue) root.nodeValue = v; }
      return;
    }
    if (root.nodeType !== 1 || SKIP.has(root.nodeName)) return;
    for (const a of ATTRS) {
      if (a !== "data-l" && own(root)) continue;  // el nombre de la columna sí se traduce; lo que escribió la persona, no
      const v = root.getAttribute && root.getAttribute(a);
      if (v) { const w = tr(v); if (w !== v) root.setAttribute(a, w); }
    }
    if (own(root)) return;
    for (let n = root.firstChild; n; n = n.nextSibling) walk(n);
  }
  document.documentElement.lang = "en";
  document.title = "Paper Desk";
  walk(document.body);
  new MutationObserver((muts) => {
    for (const m of muts) {
      if (m.type === "characterData") walk(m.target);
      else if (m.type === "attributes") walk(m.target);
      else m.addedNodes.forEach(walk);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  const c0 = window.confirm.bind(window), a0 = window.alert.bind(window);
  window.confirm = (m) => c0(tr(String(m)));
  window.alert = (m) => a0(tr(String(m)));
})();
