// The uptime wording of static/app.js: Intl.DurationFormat in the page language, the up_* strings of
// i18n.js without it, and never two full stops when the uptime itself ends in one.
// Run: node --test tests/uptime.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (name) => readFileSync(new URL(`../static/${name}`, import.meta.url), "utf8");
const app = read("app.js");
const ctx = {};
vm.runInNewContext(read("i18n.js"), ctx);
const I18N = ctx.allswellI18n;
const pick = (re) => app.match(re)[0];
const src = [pick(/const stop = .*;/), pick(/function uptimeParts\(s\) \{[\s\S]*?\n\}/), pick(/function uptime\(s\) \{[\s\S]*?\n\}/)].join("\n");

// uptime() as the page runs it, for one language; intl: {} takes the fallback without DurationFormat.
function page(lang, intl = Intl) {
  const dict = I18N[lang];
  const fmt = (v) => (v == null ? "—" : new Intl.NumberFormat(dict._locale).format(v));
  const tr = (key, vars) => dict[key].replace(/\{(\w+)\}/g, (m, k) => vars[k]);
  return new Function("dict", "fmt", "tr", "Intl", `${src}; return { stop, uptime };`)(dict, fmt, tr, intl);
}
const summary = (lang, s, intl) => {
  const { stop, uptime } = page(lang, intl), u = uptime(s), [before, after] = I18N[lang].sum_up.replace("{host}", "attic").split("{uptime}");
  return before + u + stop(u, after);
};
const H6M37 = 6 * 3600 + 37 * 60;

test("Arabic plural and dual come from the formatter", () => {
  assert.equal(page("ar").uptime(H6M37), "6 ساعات و37 دقيقة");
  assert.equal(page("ar").uptime(2 * 3600 + 2 * 60), "ساعتان ودقيقتان");
  assert.equal(page("uk").uptime(3 * 86400 + 2 * 3600), "3 дні і 2 години");
});

test("an uptime that ends in a full stop gets no second one", () => {
  assert.equal(summary("de", H6M37, {}), "attic läuft seit 6 Std. 37 Min.");
  assert.equal(summary("de", H6M37), "attic läuft seit 6 Stunden, 37 Minuten.");
  assert.equal(summary("en", H6M37, {}), "attic has been up for 6 h 37 min.");
});

test("under a minute still reads as a duration", () => {
  assert.notEqual(page("en").uptime(42), "");
});
