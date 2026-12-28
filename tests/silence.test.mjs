// A machine that is switched off does not refuse a connection, it stays silent: getJSON() of static/app.js has
// to give up by itself, or the page goes on saying "All good".
// Run: node --test tests/silence.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../static/app.js", import.meta.url), "utf8");
const getJSON = new Function(src.match(/async function getJSON\([\s\S]*?\n\}/)[0] + "return getJSON;")();

test("a silent server is given up after the time allowed, one that answers is read", { timeout: 5000 }, async (t) => {
  const server = createServer((req, res) => { if (req.url === "/api") res.end('{"step":10}'); });
  t.after(() => { server.closeAllConnections(); server.close(); });      // also when the time of the test is up
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const url = `http://127.0.0.1:${server.address().port}/`;
  assert.deepEqual(await getJSON(url + "api", 2), { step: 10 });
  await assert.rejects(getJSON(url + "silent", 0.2), { name: "TimeoutError" });
});

test("the page asks for the readings before the next ones are due", () => {
  assert.ok(+src.match(/getJSON\("api", (\d+)\)/)[1] < 10);
});
