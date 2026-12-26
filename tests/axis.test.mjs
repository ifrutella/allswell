// Y-axis labels of the page's charts. uPlot picks the smallest increment whose gridlines
// are at least `space` px apart; with only 1-2-5 increments tickDecimals() must print
// every gridline value exactly (2.5 printed as "3" was the bug).
// Run: node --test tests/axis.test.mjs
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const src = readFileSync(new URL("../static/app.js", import.meta.url), "utf8");
const grab = (re) => src.match(re)[0];
const { Y_INCRS, tickDecimals } = new Function(
  grab(/const Y_INCRS = [^;]+;/) + grab(/function tickDecimals[\s\S]+?\n}\n/) +
  "return { Y_INCRS, tickDecimals };")();

function labels(max, px, space = 28) {
  const incr = Y_INCRS.find((i) => (i * px) / max >= space);
  const splits = [];
  for (let k = 0; k * incr <= max + 1e-9; k++) splits.push(+(k * incr).toPrecision(12));
  const d = tickDecimals(splits);
  return splits.map((v) => [v, v.toFixed(d)]);
}

test("increments are 1, 2, 5 times a power of ten", () => {
  assert.ok(Y_INCRS.every((i) => ["1", "2", "5"].includes(i.toExponential().charAt(0))));
});

test("every label equals its gridline value", () => {
  for (const max of [0.0924, 0.924, 9.24, 92.4, 924, 9240, 18920])     // 0..8.4 etc. + 10 % headroom
    for (const px of [90, 110, 140])
      for (const [v, text] of labels(max, px)) assert.equal(Number(text), v, `max ${max}, ${px}px`);
});

test("0..8.4 on the CPU chart: no 2.5 step", () => {
  assert.deepEqual(labels(9.24, 110).map(([, t]) => t), ["0", "5"]);
});
