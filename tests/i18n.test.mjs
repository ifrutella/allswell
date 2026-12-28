// Every language in static/i18n.js has exactly the Ukrainian keys and, string by string, the same
// {placeholders}; every key the page asks for exists, and none is left unused.
// Run: node --test tests/i18n.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (name) => readFileSync(new URL(`../static/${name}`, import.meta.url), "utf8");
const ctx = {};
vm.runInNewContext(read("i18n.js"), ctx);
const I18N = ctx.allswellI18n, uk = I18N.uk;
const holes = (s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");
const app = read("app.js") + read("arrange.js"), html = read("index.html");

test("12 languages, Ukrainian first", () => {
  assert.deepEqual(Object.keys(I18N), ["uk", "en", "zh", "hi", "es", "ar", "fr", "bn", "pt", "ru", "id", "de"]);
});

test("every language has exactly the Ukrainian keys", () => {
  for (const [code, d] of Object.entries(I18N)) assert.deepEqual(Object.keys(d).sort(), Object.keys(uk).sort(), code);
});

test("the text written in the page is the English one", () => {
  assert.match(html, /<html lang="en"/);
  const texts = [...html.matchAll(/data-i18n="(\w+)"[^>]*>([^<]+)</g)];
  assert.ok(texts.length > 20);
  for (const [, k, text] of texts) assert.equal(text, I18N.en[k], k);
});

test("every string keeps the placeholders of its Ukrainian source", () => {
  for (const [code, d] of Object.entries(I18N))
    for (const k of Object.keys(uk)) assert.equal(holes(d[k]), holes(uk[k]), `${code}.${k}`);
});

test("verdicts end without a full stop", () => {
  for (const [code, d] of Object.entries(I18N))
    for (const k of ["v_alert", "v_warn", "v_nosvc", "v_ok", "v_stale", "v_down"]) assert.doesNotMatch(d[k], /[.。।]$/, `${code}.${k}`);
});

test("every key the page asks for exists, and every key is used", () => {
  const asked = [...app.matchAll(/tr\("(\w+)"/g), ...app.matchAll(/\["\w+", "(\w+)", \d/g), ...app.matchAll(/\[\d, "(\w+)"\]/g),
                 ...html.matchAll(/data-i18n(?:-label)?="(\w+)"/g)].map((m) => m[1]);
  for (const k of asked) assert.ok(k in uk, `missing key ${k}`);
  for (const k of Object.keys(uk).filter((k) => !k.startsWith("_")))
    assert.ok(asked.includes(k) || app.includes(`"${k}"`) || app.includes(`dict.${k}`), `unused key ${k}`);
});

test("the banner of the demo is written in every language", () => {
  const demo = readFileSync(new URL("../demo/demo.js", import.meta.url), "utf8");
  const words = vm.runInNewContext("(" + demo.match(/const WORDS = (\{[\s\S]*?\n  \});/)[1] + ")");
  assert.deepEqual(Object.keys(words), Object.keys(I18N));
  for (const [code, list] of Object.entries(words)) assert.ok(list.length === 4 && list.every(Boolean), code);
  const html = readFileSync(new URL("../demo/banner.html", import.meta.url), "utf8");
  for (const i of [0, 1, 3]) assert.ok(html.includes(`>${words.en[i]}<`), `banner.html does not say "${words.en[i]}"`);
});

test("the page opens in the language of the browser, else of the settings, else in English", () => {
  const opens = (setting, browser, chosen = null, page = {}) => {
    const root = { dataset: { language: setting, ...page } };
    vm.runInNewContext(read("theme.js"), { allswellI18n: I18N, window: ctx, navigator: { languages: browser }, Event: class {},
      matchMedia: () => ({ addEventListener() {} }), localStorage: { getItem: (k) => (k === "allswell-lang" ? chosen : null) },
      document: { documentElement: root, dispatchEvent() {} } });
    return `${root.lang} ${root.dataset.style}`;
  };
  assert.equal(opens("uk", ["de-DE"]), "de-DE term");
  assert.equal(opens("uk", ["nb-NO"]), "uk-UA term");
  assert.equal(opens("uk", ["de-DE"], "fr"), "fr-FR term");
  assert.equal(opens("", ["nb-NO", "de-AT", "en"]), "de-DE term");
  assert.equal(opens("", ["nb-NO"]), "en-GB term");
  assert.equal(opens("", ["en"], null, { pageStyle: "mono" }), "en-GB mono");
  assert.equal(opens("", ["en"], null, { pageStyle: "{style}" }), "en-GB term");
});
