// The words of events and failing checks: trouble() of static/app.js for every kind and value the
// daemon can send (allswell: TEXTS, CHECKS, Alerts.add), in every language.
// Run: node --test tests/events.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (name) => readFileSync(new URL(`../${name}`, import.meta.url), "utf8");
const app = read("static/app.js");
const ctx = {};
vm.runInNewContext(read("static/i18n.js"), ctx);
const I18N = ctx.allswellI18n;
const pick = (re) => app.match(re)[0];
const src = [pick(/const BITS = .*;/), pick(/const bits = .*;/), pick(/const iso = .*;/), pick(/const SCALES = \{[\s\S]*?\n\};/),
             pick(/function unitOf\([\s\S]*?\n\}/), pick(/const nameOf = .*;/), pick(/const text = [\s\S]*?\n\};/), pick(/const amount = [\s\S]*?\n\};/),
             pick(/function trouble\([\s\S]*?\n\}/)].join("\n");

function page(lang, temperature = "c") {
  const dict = I18N[lang], loc = dict._locale;
  const fmt = (v) => (v == null ? "—" : new Intl.NumberFormat(loc, { maximumFractionDigits: 0 }).format(v));
  const tr = (key, vars = {}) => dict[key].replace(/\{(\w+)\}/g, (m, k) => ({ host: "Pi", ...vars })[k]);
  const text = new Function("tr", "fmt", "uptime", "anyFmt", "listFmt", "dict", "chosen", "api", `${src}; return trouble;`)(
    tr, fmt, (s) => `${s} s`, new Intl.NumberFormat(loc, { maximumFractionDigits: 2 }), new Intl.ListFormat(loc), dict, { temperature }, {});
  return (e) => text(e).replace(/[\u2068\u2069]/g, "");
}

const CASES = [
  [{ kind: "service", name: "nginx", value: null }, "nginx: не працює"],
  [{ kind: "mount", name: "/mnt/usb", value: null }, "/mnt/usb: не підключено"],
  [{ kind: "disk", name: "/", value: 95 }, "/: заповнено на 95 %"],
  [{ kind: "temp", name: "", value: 80.4 }, "Температура: 80 °C"],
  [{ kind: "ram", name: "", value: 50 }, "Пам’ять: 50 МБ вільно"],
  [{ kind: "throttled", name: "", value: 0x50001 }, "Живлення: низька напруга живлення"],
  [{ kind: "throttled", name: "", value: null }, "Живлення: обмеження"],           // from the state file before the log
  [{ kind: "dip", name: "", value: 1 }, "Короткочасно: низька напруга живлення"],
  [{ kind: "reboot", name: "", value: null }, "Pi перезапустився"],
  [{ kind: "restart", name: "", value: null }, "Оновлення чекають на перезапуск Pi"],
  [{ kind: "sample", name: "", value: null }, "allswell не отримує показників"],
  [{ kind: "file", name: "backup", value: null }, "backup: файлу немає"],
  [{ kind: "file", name: "backup", value: { age: 7200 } }, "backup: без оновлень 7200 s"],
  [{ kind: "file", name: "boiler", value: 71.5, unit: "°C" }, "boiler: 71,5 °C"],
  [{ kind: "file", name: "boiler", value: 0, unit: null }, "boiler: 0"],
  [{ kind: "file", name: "boiler", value: "" }, 'boiler: ""'],
  [{ kind: "dns", name: "Unbound", value: null }, "Unbound: не відповідає"],
  [{ kind: "dns", name: "Unbound", value: "SERVFAIL" }, "Unbound: помилка SERVFAIL"],
  [{ kind: "http", name: "example.org", value: 502 }, "example.org: помилка 502"],
];

test("Ukrainian words", () => {
  for (const [e, text] of CASES) assert.equal(page("uk")(e), text);
});

test("Fahrenheit, where the unit is a degree", () => {
  const said = CASES.filter(([, text]) => text.includes("°C")).map(([e]) => page("uk", "f")(e));
  assert.deepEqual(said, ["Температура: 177 °F", "boiler: 160,7 °F"]);
});

test("every language words every case with its name and nothing undefined", () => {
  for (const lang of Object.keys(I18N))
    for (const [e] of CASES) {
      const text = page(lang)(e);
      assert.ok(text.includes(e.name) && !/undefined|null|NaN|\{|\[object/.test(text), `${lang} ${e.kind}: ${text}`);
    }
});

test("every kind the daemon can send is worded here", () => {
  const daemon = read("allswell");
  const kinds = [...daemon.match(/^    "uk": \{[\s\S]*?^    \}/m)[0].matchAll(/^        "(\w+)_ok": /gm), ...daemon.matchAll(/alerts\.add\("(\w+)"/g)].map((m) => m[1]);
  assert.ok(kinds.length >= 12, kinds.join());
  for (const k of kinds) assert.ok(CASES.some(([e]) => e.kind === k), k);
});
