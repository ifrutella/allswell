"use strict";
// Runs in <head> before the first paint: applies the style (term | paper), the mode
// (auto | light | dark) and the language (i18n.js, loaded just before) chosen in the settings
// dialog, kept in localStorage. The language is by default the one of the settings file (allswell
// fills in data-language) or else the browser's. A language other than Ukrainian hides the page until app.js
// has put its text in place, so the Ukrainian of index.html never flashes.
// Auto follows the system's colour scheme, also when it changes while the page is open.
// app.js redraws the charts on the "allswell-theme" event.
(() => {
  const dark = matchMedia("(prefers-color-scheme: dark)");
  const root = document.documentElement;
  const CHOICES = { style: ["term", "paper"], mode: ["auto", "light", "dark"], lang: Object.keys(allswellI18n) };
  const first = { style: "term", mode: "auto", lang: [root.dataset.language, ...navigator.languages.map((l) => l.split("-")[0]), "en"]
    .find((l) => CHOICES.lang.includes(l)) };
  function get() {
    const s = {};
    for (const [key, ok] of Object.entries(CHOICES)) {
      let v = null;
      try { v = localStorage.getItem("allswell-" + key); } catch {}
      s[key] = ok.includes(v) ? v : first[key];
    }
    return s;
  }
  function apply() {
    const s = get();
    root.dataset.style = s.style;
    root.dataset.mode = s.mode === "auto" ? (dark.matches ? "dark" : "light") : s.mode;
    root.lang = allswellI18n[s.lang]._locale;
    root.dir = allswellI18n[s.lang]._dir;
    document.dispatchEvent(new Event("allswell-theme"));
  }
  window.allswellSettings = {
    get,
    set(key, value) {
      try { localStorage.setItem("allswell-" + key, value); } catch {}
      apply();
    },
  };
  dark.addEventListener("change", apply);
  if (get().lang !== "en") root.dataset.i18n = "pending";
  apply();
})();
