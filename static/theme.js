"use strict";
// Runs in <head> before the first paint: applies the style, the mode, the colour and the language (i18n.js,
// loaded just before) chosen in the settings dialog, kept in localStorage; arrange.js does the same with the
// blocks, app.js with the units and the clock. What this browser has not chosen comes from the settings file
// (allswell fills in the data-page-… of <html>), then from the list below; the language, from the browser before
// both. A language other than English hides the page until app.js has put its text in place, so the English of
// index.html never flashes.
// Auto follows the system's colour scheme, also when it changes while the page is open.
// app.js redraws the page on the "allswell-theme" event.
(() => {
  const dark = matchMedia("(prefers-color-scheme: dark)");
  const root = document.documentElement;
  const CHOICES = { style: ["term", "paper", "display", "recorder", "mono"], mode: ["auto", "light", "dark"],
    colour: ["own", "green", "blue", "violet", "rose"], temperature: ["c", "f"], network: ["bytes", "bits"], clock: ["24", "12"],
    lang: Object.keys(allswellI18n) };
  const page = (key) => root.dataset["page" + key[0].toUpperCase() + key.slice(1)];
  const set = (key) => (CHOICES[key].includes(page(key)) ? page(key) : CHOICES[key][0]);
  const first = { ...Object.fromEntries(Object.keys(CHOICES).map((key) => [key, set(key)])),
    lang: [...navigator.languages.map((l) => l.split("-")[0]), root.dataset.language, "en"].find((l) => CHOICES.lang.includes(l)) };
  function get() {
    const s = {}, kept = (key) => { try { return localStorage.getItem("allswell-" + key); } catch { return null; } };
    for (const [key, ok] of Object.entries(CHOICES)) s[key] = ok.includes(kept(key)) ? kept(key) : first[key];
    s.blocks = kept("blocks") ?? page("blocks") ?? "";       // "": all of them in their first order
    return s;
  }
  function apply() {
    const s = get();
    root.dataset.style = s.style;
    root.dataset.colour = s.colour;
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
    reset(...keys) {
      try { for (const key of keys) localStorage.removeItem("allswell-" + key); } catch {}
      apply();
    },
  };
  dark.addEventListener("change", apply);
  if (get().lang !== "en") root.dataset.i18n = "pending";
  apply();
})();
