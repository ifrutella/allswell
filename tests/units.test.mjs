// The units of static/app.js: what is chosen in the settings, when a number moves to the next unit, and the way back
// from a chart's unit to the reading.
// Run: node --test tests/units.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const app = readFileSync(new URL("../static/app.js", import.meta.url), "utf8");
const ctx = {};
vm.runInNewContext(readFileSync(new URL("../static/i18n.js", import.meta.url), "utf8"), ctx);
const pick = (re) => app.match(re)[0];
const src = [pick(/const SCALES = \{[\s\S]*?\n\};/), pick(/function unitOf\([\s\S]*?\n\}/), pick(/const nameOf = .*;/), pick(/const iso = .*;/),
             pick(/const text = [\s\S]*?\n\};/), pick(/const amount = [\s\S]*?\n\};/)].join("\n");

function page(chosen = {}, mem_total = 1980, dict = ctx.allswellI18n.en) {
  const fmt = (v, d = 0) => (v == null ? "—" : new Intl.NumberFormat(dict._locale, { minimumFractionDigits: d, maximumFractionDigits: d }).format(v));
  const all = new Function("chosen", "api", "dict", "fmt", "anyFmt", `${src}; return { SCALES, unitOf, text, amount };`)(
    { temperature: "c", network: "bytes", ...chosen }, { mem_total }, dict, fmt, new Intl.NumberFormat(dict._locale, { maximumFractionDigits: 2 }));
  const plain = (f) => (...a) => f(...a).replace(/[\u2068\u2069]/g, "");
  return { ...all, text: plain(all.text), amount: plain(all.amount) };
}

test("speeds change their unit from 1000, a kB being 1024 bytes", () => {
  const { text } = page();
  assert.deepEqual([null, 0, 999.9, 1000, 17000, 120000, 1024000].map((v) => text("disk", v)),
    ["— kB/s", "0.0 kB/s", "999.9 kB/s", "1.0 MB/s", "16.6 MB/s", "117.2 MB/s", "1.0 GB/s"]);
  assert.equal(text("net", 17000), "16.6 MB/s");
});

test("the network in bits, 1000 a step; the disks stay in bytes", () => {
  const { text } = page({ network: "bits" });
  assert.deepEqual([1, 122, 122.1, 17000, 122070.4].map((v) => text("net", v)), ["8.2 kbit/s", "999.4 kbit/s", "1.0 Mbit/s", "139.3 Mbit/s", "1.0 Gbit/s"]);
  assert.equal(text("disk", 17000), "16.6 MB/s");
});

test("memory of a small machine stays in MB, a big one has GB from 1000 MB on", () => {
  assert.deepEqual([24, 9999].map((v) => page().text("mem", v)), ["24 MB", "9,999 MB"]);
  assert.deepEqual([80, 999, 9000, 12345].map((v) => page({}, 15900).text("mem", v)), ["80 MB", "999 MB", "8.8 GB", "12.1 GB"]);
});

test("a day's writes and the space on the disks", () => {
  const { text } = page();
  assert.deepEqual([420.34, 9999.9, 12345].map((v) => text("day", v)), ["420.3 MB", "9,999.9 MB", "12.1 GB"]);
  assert.deepEqual([931, 9999, 11175.9].map((v) => text("space", v)), ["931 GB", "9,999 GB", "10.9 TB"]);
});

test("°F for the processor and for checks in °C, and for nothing else", () => {
  const c = page(), f = page({ temperature: "f" });
  assert.deepEqual([c.text("temp", 47.2), f.text("temp", 47.2), f.text("temp", 80, 0)], ["47.2 °C", "117.0 °F", "176 °F"]);
  assert.deepEqual([c.amount(61.5, "°C"), f.amount(61.5, "°C"), f.amount(80, "°C"), f.amount(45.8, "°C"), f.amount(61.5, "%"), f.amount("err", "°C"), f.amount(5)],
    ["61.5 °C", "142.7 °F", "176 °F", "114.4 °F", "61.5 %", '"err"', "5"]);
});

test("the legend of a chart gets the reading back from the chart's unit", () => {
  for (const chosen of [{}, { temperature: "f", network: "bits" }])
    for (const what of ["temp", "net", "disk", "mem", "day", "space", "cpu", "fan"])
      for (const max of [10, 5000, 2e6]) {
        const { unitOf, text } = page(chosen), u = unitOf(what, max);
        for (const v of [0, 0.1, 3.1, 122, 122.1, 999.9, 1000, 9999.9]) assert.equal(text(what, u.back(u.to(v))), text(what, v), `${what} ${v}`);
        assert.equal(u.back(u.to(null)), null);
      }
});

test("every unit has a name in every language", () => {
  const { SCALES } = page();
  for (const [code, dict] of Object.entries(ctx.allswellI18n))
    for (const { units } of Object.values(SCALES))
      for (const name of units) assert.ok(dict[name] ?? /^(%|°C|°F)$/.test(name), `${code} ${name}`);
  assert.equal(page({ network: "bits" }, 1980, ctx.allswellI18n.uk).text("net", 17000), "139,3 Мбіт/с");
});
