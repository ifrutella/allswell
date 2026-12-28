"use strict";
// allswell page: current readings from /api every 10 s while the tab is visible,
// a chart of the chosen period in each tile from /api/history.

const STEP = 10;
const STALE = 60;      // s: older readings are not called "all good"
const SPANS = { "1h": 3600, "24h": 86400, "7d": 604800, "30d": 2592000 };
const REFETCH = { "1h": 0, "24h": 60, "7d": 600, "30d": 600 }; // s; 1h appends live points
const BITS = [[1, "bit_volt"], [2, "bit_freq"], [4, "bit_thr"], [8, "bit_soft"]];
const CHARTS = [
  // [key, label key in i18n.js, colour slot, line: "max" thin dashed, "dash" dashed, none solid]; what: see unitOf()
  { id: "t-cpu", what: "cpu", floor: 5, series: [["cpu", "s_avg", 1], ["cpu_max", "s_max", 1, "max"]] },
  { id: "t-temp", what: "temp", series: [["temp", "s_temp_avg", 1], ["temp_max", "s_max", 1, "max"]] },
  { id: "t-mem", what: "mem", floor: 10, series: [["mem", "s_used", 1], ["swap", "s_swap", 2, "dash"]] },
  { id: "t-disk", what: "disk", floor: 1, series: [["sd", "s_sd", 1]] },    // USB is in the note: its nightly
  //   copy (~17 000 kB/s) would flatten SD (~3 kB/s) on a shared scale
  { id: "t-net", what: "net", floor: 1, series: [["rx", "s_rx", 1], ["tx", "s_tx", 2, "dash"]] },
  { id: "t-fan", what: "fan", floor: 100, series: [["fan", "u_rpm", 1]] },
];
// The units (names from i18n.js) with d decimals. /api has °C, %, kB/s, MB and GB; k and plus make the first unit of them. A number
// that reaches `from` goes on to the next unit, `step` times as large and with one decimal.
const SCALES = {
  cpu: { units: ["%"], d: 1 },
  c: { units: ["°C"], d: 1 },
  f: { units: ["°F"], d: 1, k: 1.8, plus: 32 },
  fan: { units: ["u_rpm"], d: 0 },
  bytes: { units: ["u_kbs", "u_mbs", "u_gbs"], d: 1, step: 1024, from: 1000 },
  bits: { units: ["u_kbit", "u_mbit", "u_gbit"], d: 1, k: 8.192, step: 1000, from: 1000 },      // a kB is 1024 bytes
  mem: { units: ["u_mb", "u_gb", "u_tb"], d: 0, step: 1024, from: 10000 },
  bigmem: { units: ["u_mb", "u_gb", "u_tb"], d: 0, step: 1024, from: 1000 },
  day: { units: ["u_mb", "u_gb", "u_tb"], d: 1, step: 1024, from: 10000 },
  space: { units: ["u_gb", "u_tb"], d: 0, step: 1024, from: 10000 },
};
const CLOCKS = { 24: { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }, 12: { hour: "numeric", minute: "2-digit", hourCycle: "h12" } };
const HEIGHT = 140;
const RECENT = 10;     // events shown at once; the older ones unfold
// y gridline steps: only 1, 2 and 5 times a power of ten, so tickDecimals() prints every label
// exactly (uPlot's defaults include 2.5, shown as 3 with no decimals)
const Y_INCRS = [-2, -1, 0, 1, 2, 3, 4, 5, 6].flatMap((e) => [1, 2, 5].map((m) => +(m + "e" + e)));

// The labels of the system disk when it is not an SD card
const NOT_SD = { s_sd: "s_sys", to_sd: "to_sys", days: "days_sys" };
// allswell puts the name of the machine into the title; the demo has a title of its own and the name beside it
const TITLE = document.title, HOST = document.documentElement.dataset.host ?? TITLE;

const $ = (s) => document.querySelector(s);
// What is chosen (theme.js keeps it): strings from i18n.js, numbers and dates in the locale of the language, units, clock.
let chosen, lang, dict, nfs, anyFmt, timeFmt, secFmt, dayFmt, fullFmt, listFmt;
// tr(key, { name: value }) is the chosen language's string with its {name} placeholders filled, {host} by itself.
// A value that already ends in a full stop (German "Min.") takes the place of the template's own.
const stop = (value, after) => (/\.$/.test(value) && after.startsWith(".") ? after.slice(1) : after);
const tr = (key, vars = {}) => dict[key].replace(/\{(\w+)\}(\.?)/g, (m, k, dot) => {
  const v = k === "host" ? iso(HOST) : vars[k];
  return v + stop(String(v), dot);
});
const trDisk = (key, vars) => tr(NOT_SD[key] && !/^mmcblk/.test(api?.disk ?? "mmcblk") ? NOT_SD[key] : key, vars);
// A heading inside a sentence: first letter only, never an acronym (CPU) or a German noun.
const lc = (s) => (lang === "de" || /^\p{Lu}{2}/u.test(s) ? s : s[0].toLocaleLowerCase(dict._locale) + s.slice(1));
const sentences = (...parts) => parts.filter(Boolean).join(dict._sep);
// Lines for `content` in style.css, which keeps room for the widest of them
const room = (lines) => `"${lines.join("\\a ")}"`;

function setLang() {
  chosen = allswellSettings.get();
  lang = chosen.lang;
  dict = allswellI18n[lang];
  const loc = dict._locale, hm = CLOCKS[chosen.clock];
  nfs = [0, 1, 2].map((d) => new Intl.NumberFormat(loc, { minimumFractionDigits: d, maximumFractionDigits: d }));
  anyFmt = new Intl.NumberFormat(loc, { maximumFractionDigits: 2 });
  timeFmt = new Intl.DateTimeFormat(loc, hm);
  secFmt = new Intl.DateTimeFormat(loc, { ...hm, second: "2-digit" });
  dayFmt = new Intl.DateTimeFormat(loc, { day: "numeric", month: "short" });
  fullFmt = new Intl.DateTimeFormat(loc, { day: "numeric", month: "short", ...hm });
  listFmt = new Intl.ListFormat(loc, { type: "conjunction" });
  // the longest dates of this month and the last: style.css keeps their room in the legends
  const now = new Date(), dates = [0, 1].flatMap((back) => [10, 22].map((h) => fullFmt.format(new Date(now.getFullYear(), now.getMonth() - back, 28, h, 0))));
  document.documentElement.style.setProperty("--when", room(dates));
  delete document.documentElement.dataset.i18n;     // theme.js hid the page until its text is in place
  document.querySelectorAll("[data-i18n]").forEach((e) => (e.textContent = tr(e.dataset.i18n)));
  document.querySelectorAll("[data-i18n-label]").forEach((e) => {
    e.setAttribute("aria-label", tr(e.dataset.i18nLabel));
    if (e.title) e.title = tr(e.dataset.i18nLabel);       // the gear button's hover hint
  });
  for (const [c, format] of Object.entries(CLOCKS)) $("#clock-" + c).textContent = new Intl.DateTimeFormat(loc, format).format(new Date(2026, 0, 1, 16, 30));
}

const fmt = (v, d = 0) => (v == null ? "—" : nfs[d].format(v));
const mb = (bytes) => bytes / 1048576;

// The unit for a reading of `what` (a chart, "day": written in a day, "space": on a disk), or for several with this maximum:
// its name, its decimals, to(reading) and back(number)
function unitOf(what, max) {
  const scale = what === "temp" ? chosen.temperature : what === "net" ? chosen.network : what === "disk" ? "bytes"
    : what === "mem" && api?.mem_total >= SCALES.mem.from ? "bigmem" : what;      // so the free memory of a big machine does not hop between MB and GB
  let { units, d, k = 1, plus = 0, step, from } = SCALES[scale], i = 0;
  for (; i < units.length - 1 && max * k >= from; i++) [k, d] = [k / step, 1];
  return { name: units[i], d, to: (v) => (v == null ? null : v * k + plus), back: (n) => (n == null ? null : (n - plus) / k) };
}
const nameOf = (u) => dict[u.name] ?? u.name;

let range = ["1h", "24h", "7d", "30d"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "1h";
let hist = null, histAt = 0, api = null, failed = null, lastOk = 0, timer = 0, daysKey = "", old = false;
const charts = {};

// A machine that is off does not refuse, it stays silent, and a browser alone waits for more than a minute
async function getJSON(url, seconds) {
  const r = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(seconds * 1000) });
  if (!r.ok) throw Object.assign(new Error(`HTTP ${r.status}`), { status: r.status });
  return r.json();
}

function el(tag, text, attrs = {}) {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

// Uptime in its two largest units, worded by Intl.DurationFormat in the page language (plurals,
// the Arabic dual); the up_* strings of i18n.js where the browser lacks it.
function uptimeParts(s) {
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? { days: d, hours: h } : h ? { hours: h, minutes: m } : m ? { minutes: m } : { seconds: Math.floor(s) };
}

function uptime(s) {
  const p = uptimeParts(s);
  if (Intl.DurationFormat) return new Intl.DurationFormat(dict._locale, { style: "long" }).format(p);
  const v = { d: fmt(p.days), h: fmt(p.hours), m: fmt(p.minutes ?? 0) };
  return p.days ? tr("up_d", v) : p.hours ? tr("up_h", v) : tr("up_m", v);
}

// ---- Current readings ----------------------------------------------------------

// Old readings stay on the page, but nothing there says "now" or shines green any more
function setOld(on) {
  if (on === old) return;
  old = on;
  document.body.toggleAttribute("data-old", on);
  if (!document.body.hasAttribute("data-arrange")) drawAll();
}

function tile(id, value, unit, note, state = "") {
  const t = document.getElementById(id);
  const small = unit && el("small", " ");
  if (small) small.append(el("bdi", unit));       // °C stays °C on an RTL page
  t.querySelector(".value").replaceChildren(value, small || "");
  t.querySelector(".note").textContent = note;
  t.querySelector(".badge").textContent = state ? tr(state) : "";   // "warn" or "bad"
  t.dataset.state = state;
}

const space = (bytes) => text("space", bytes / 1073741824, bytes < 10737418240 ? 1 : undefined);
const bits = (x) => listFmt.format(BITS.filter(([b]) => x & b).map(([, k]) => tr(k)));

// A path, a name or a number with its unit keeps its own order inside right-to-left text.
const iso = (s) => "\u2068" + s + "\u2069";

// A reading of `what` with its unit
const text = (what, v, d) => {
  const u = unitOf(what, v);
  return iso(fmt(u.to(v), d ?? u.d) + " " + nameOf(u));
};

// A value of a [file ...] check: a number with its unit (°C as chosen), or the text found in place of a number.
const amount = (v, unit) => {
  if (typeof v === "string") return iso(`"${v}"`);
  const f = unit === "°C" && chosen.temperature === "f";
  return iso(anyFmt.format(f ? +unitOf("temp").to(v).toFixed(1) : v) + (unit ? " " + (f ? "°F" : unit) : ""));
};

// What is wrong, for an event or a failing check: {kind, name, value} as the daemon gives them.
function trouble({ kind, name: id, value: v, unit }) {
  const name = iso(id);
  switch (kind) {
    case "service": return tr("ev_service", { name });
    case "mount": return tr("disk_missing", { mount: name });
    case "disk": return tr("ev_full", { name, v: fmt(v) });
    case "temp": return tr("ev_value", { name: tr("temp"), v: text("temp", v, 0) });
    case "ram": return tr("ev_value", { name: tr("mem"), v: tr("mem_free", { unit: text("mem", v) }) });
    case "throttled": return tr("ev_value", { name: tr("power"), v: v ? bits(v) : tr("pw_limit") });
    case "dip": return tr("ev_dip", { list: bits(v) });
    case "reboot": return tr("ev_reboot");
    case "restart": return tr("restart");
    case "sample": return tr("ev_sample");
    case "file": return v == null ? tr("ev_missing", { name }) : v.age ? tr("ev_old", { name, d: uptime(v.age) })
      : tr("ev_value", { name, v: amount(v, unit) });
    default: return v ? tr("ev_error", { name, v }) : tr("ev_silent", { name });      // dns, http
  }
}

function renderEvents(a, active) {
  const t = $("#t-events"), [first, older] = t.querySelectorAll(".events"), more = t.querySelector("details");
  const shown = Math.max(RECENT, active.length);
  const row = (e) => {
    const li = el("li"), at = new Date(e.start * 1000);
    li.append(el("time", fullFmt.format(at), { datetime: at.toISOString() }), el("span", e.text, { class: "what" }),
      el("span", e.end == null ? tr("ev_on", { d: uptime(Math.max(1, a.t - e.start)) })
        : e.end > e.start ? uptime(e.end - e.start) : "", { class: "length" }));
    li.dataset.state = active.includes(e) ? "bad" : "";
    return li;
  };
  first.replaceChildren(...(a.events.length ? a.events.slice(0, shown).map(row) : [el("li", tr("ev_none"), { class: "none" })]));
  older.replaceChildren(...a.events.slice(shown).map(row));
  more.hidden = a.events.length <= shown;
  more.querySelector("summary").textContent = tr("ev_older", { n: fmt(a.events.length - shown) });
}

// How many tiles share the rows: style.css sets four of them two by two
function countTiles() {
  $(".panel").dataset.tiles = [...document.querySelectorAll(".tile:not(.wide)")].filter((t) => t.offsetParent).length;
}

function render(a) {
  const p = a.point, lim = a.limits;
  const thr = a.throttled ?? 0, now = thr & 0xf, past = (thr >> 16) & 0xf;
  const days = a.days || [];
  // No data, no tile
  for (const [id, on] of Object.entries({ "s-power": a.has.power, "s-services": a.has.services, "t-temp": a.has.temp,
    "t-fan": a.has.fan, "t-net": a.interface, "t-disk": a.disk, "t-days": a.disk })) document.getElementById(id).hidden = !on;
  countTiles();
  $("#t-days h2").textContent = trDisk("days");
  const today = days.at(-1), yesterday = days.at(-2);

  tile("t-cpu", fmt(p.cpu, 1), "%", tr("cpu_note", { v: a.load.map((x) => fmt(x, 2)).join(" · ") }));
  const heat = unitOf("temp");
  tile("t-temp", fmt(heat.to(p.temp), heat.d), heat.name, tr("temp_note", { t: amount(lim.temp, "°C") }),
    p.temp >= lim.temp ? "bad" : p.temp >= lim.temp - 5 ? "warn" : "");
  const free = unitOf("mem", p.avail), swap = unitOf("mem", p.swap), alike = !p.swap || swap.name === unitOf("mem", a.swap_total).name;
  tile("t-mem", fmt(free.to(p.avail), free.d), tr("mem_free", { unit: nameOf(free) }),
    tr("mem_note", { total: text("mem", a.mem_total), swap: alike ? fmt(swap.to(p.swap), swap.d) : text("mem", p.swap), swap_total: text("mem", a.swap_total) }),
    p.avail < lim.ram ? "bad" : p.avail < 2 * lim.ram ? "warn" : "");
  const used = Math.round((24 * (a.mem_total - p.avail)) / a.mem_total);     // the term theme's ■□ bar
  $("#t-mem .membar").replaceChildren("■".repeat(used), el("span", "□".repeat(24 - used)));
  const written = { today: today && text("day", mb(today[1])), yesterday: yesterday && text("day", mb(yesterday[1])) }, speed = unitOf("disk", p.sd);
  tile("t-disk", fmt(speed.to(p.sd), speed.d), trDisk("to_sd", { unit: nameOf(speed) }), [!today ? "" : yesterday ? tr("disk_two", written)
    : tr("disk_today", written), a.usb && `${a.usb} ${text("disk", p.usb)}`.replaceAll(" ", "\u00a0").replace("/", "/\u2060")].filter(Boolean).join("; "));
  $("#t-net h2").textContent = tr("net") + " " + a.interface;
  const net = unitOf("net", Math.max(p.rx, p.tx)), short = (v) => fmt(net.to(v), net.to(v) < 100 ? net.d : 0);      // two numbers on one line
  tile("t-net", `↓ ${short(p.rx)}  ↑ ${short(p.tx)}`, nameOf(net), tr("net_note"));
  tile("t-fan", fmt(p.fan), tr("u_rpm"), a.pwm == null ? "" : tr("fan_note", { v: fmt((100 * a.pwm) / 255) }));

  const power = $("#s-power");
  power.querySelector(".state").textContent = a.throttled == null ? tr("pw_none") : now ? tr("pw_limit") : tr("pw_ok");
  power.querySelector(".note").textContent = a.throttled == null ? tr("pw_nocmd")
    : now ? bits(now) : past ? tr("pw_past", { list: bits(past) }) : tr("pw_clean");
  power.dataset.state = now ? "bad" : past ? "warn" : "";

  $("#s-disks .disks").replaceChildren(...a.disks.map((d) => {
    const li = el("li");
    if (d.missing) {
      const line = el("div", null, { class: "line" });
      line.append(el("span", tr("disk_missing", { mount: d.mount })));
      li.append(line);
      li.dataset.state = "bad";
      return li;
    }
    const line = el("div", null, { class: "line" });
    line.append(el("span", `${d.mount} ${fmt(d.pct)}\u00a0%`, { dir: "ltr" }), el("span", tr("disk_free", { free: space(d.free), total: space(d.total) })));
    const bar = el("div", null, { class: "bar", "aria-hidden": "true" });
    const fill = el("span");
    fill.style.inlineSize = `${Math.min(100, d.pct)}%`;
    bar.append(fill);
    li.append(line, bar);
    li.dataset.state = d.pct >= lim.disk ? "bad" : "";
    return li;
  }));

  const svc = Object.entries(a.services || {});
  $("#s-services .services").replaceChildren(...(svc.length ? svc.map(([name, state]) => {
    const li = el("li", state === "active" ? name : `${name}: ${state}`);
    li.dataset.state = state === "active" ? "" : "bad";
    return li;
  }) : [el("li", tr("no_data"), { "data-state": "none" })]));

  $("#s-checks").hidden = !a.checks.length;
  $("#s-checks .services").replaceChildren(...a.checks.map((c) => {
    const value = c.kind === "file" && c.value != null;
    const li = el("li", c.ok === false ? trouble(c) : value ? tr("ev_value", { name: c.name, v: amount(c.value, c.unit) }) : c.name);
    li.dataset.state = c.ok ? "" : c.ok === false ? "bad" : "none";
    return li;
  }));

  const unit = (e) => a.checks.find((c) => c.kind === e.kind && c.name === e.name)?.unit;
  a.events.forEach((e) => (e.text = trouble({ ...e, unit: unit(e) })));
  const active = a.events.filter((e) => e.end == null && e.kind !== "restart");      // that one is a note, not an alarm
  renderEvents(a, active);

  // The verdict
  const down = svc.filter(([, s]) => s !== "active").map(([n]) => n)
    .concat(a.checks.filter((c) => c.ok === false).map((c) => c.name));
  const warn = [...document.querySelectorAll(".tile[data-state=warn], .tile[data-state=bad], #s-power[data-state]:not([data-state=''])")]
    .map((t) => lc(t.querySelector("h2").textContent))
    .concat(a.disks.filter((d) => d.missing || d.pct >= lim.disk).map((d) => d.mount));
  const top = $(".top"), summary = $("#summary");
  const issues = (down, look) => sentences(down.length && tr("sum_down", { list: listFmt.format(down) }),
    look.length && tr("sum_look", { list: listFmt.format(look) }));
  const up = () => {
    const [before, after] = tr("sum_up", { uptime: "{uptime}" }).split("{uptime}");
    const u = uptime(a.uptime);
    summary.replaceChildren(before, el("b", u), stop(u, after));
  };
  if (a.age > STALE) {
    top.dataset.state = "bad";
    $("#verdict").textContent = tr("v_stale");
    summary.textContent = sentences(tr("err_last", { time: timeFmt.format(a.t * 1000) }), tr("err_stale"), issues(down, warn));
  } else if (active.length) {
    top.dataset.state = "bad";
    $("#verdict").textContent = tr("v_alert");
    summary.replaceChildren(...active.map((e) => el("span", e.text, { class: "line" })));
  } else if (down.length || warn.length) {
    top.dataset.state = "warn";
    $("#verdict").textContent = tr("v_warn");
    summary.textContent = issues(down, warn);
  } else if (a.has.services && !svc.length) {
    top.dataset.state = "warn";
    $("#verdict").textContent = tr("v_nosvc");
    up();
  } else {
    top.dataset.state = "";
    $("#verdict").textContent = tr("v_ok");
    up();
  }
  document.title = `${TITLE}: ` + lc($("#verdict").textContent);
  $("#notes").replaceChildren(...[a.paused && tr("paused", { time: fullFmt.format(a.paused * 1000) }), a.restart && tr("restart")]
    .filter(Boolean).map((text) => el("li", text)));
  setOld(a.age > STALE);
  $("#updated").textContent = old ? "" : tr("updated", { time: secFmt.format(a.t * 1000) });
  $("#version").textContent = `allswell ${a.version}`;
}

function renderError(err) {
  failed = err;
  $(".top").dataset.state = "bad";
  $("#verdict").textContent = tr("v_down");
  $("#summary").textContent = err.status ? sentences(tr("err_http", { status: err.status }), tr("retry"))
    : sentences(lastOk && tr("err_last", { time: timeFmt.format(lastOk) }), tr("err_net"), tr("retry"));
  document.title = `${TITLE}: ` + tr("t_down");
  $("#updated").textContent = "";
  setOld(true);
}

// ---- Charts ----------------------------------------------------------------------

function columns(h, keys) {
  const t = [], cols = keys.map(() => []);
  for (let i = 0; i < h.t.length; i++) {
    if (i && h.t[i] - h.t[i - 1] > 1.5 * h.step) {        // a gap: break the line
      t.push(h.t[i - 1] + h.step);
      cols.forEach((c) => c.push(null));
    }
    t.push(h.t[i]);
    keys.forEach((k, j) => cols[j].push(h[k][i]));
  }
  return [t, ...cols];
}

function tickDecimals(splits) {
  const step = splits.length > 1 ? Math.abs(splits[1] - splits[0]) : 1;
  return Math.min(2, Math.max(0, -Math.floor(Math.log10(step) + 1e-9)));
}

const measure = document.createElement("canvas").getContext("2d");

// The y axis is as wide as its widest label in the axis font (fixed 44 px clipped «10 000»),
// at least 44 px so the first time label under it is not cut off.
function ySize(font) {
  return (u, values) => {
    if (!values) return 44;
    measure.font = font;
    return Math.max(44, Math.ceil(Math.max(...values.map((s) => measure.measureText(s).width))) + 12);
  };
}

// The label of the highest gridline names the unit.
function baseOpts(width, unit) {
  const css = getComputedStyle(document.documentElement);
  const v = (n) => css.getPropertyValue(n).trim();
  const axis = { stroke: v("--ink-2"), grid: { stroke: v("--rule"), width: 1 }, ticks: { show: false },
                 font: `12px ${v("--text")}` };
  measure.font = axis.font;
  const half = Math.ceil(measure.measureText(timeFmt.format(new Date(2026, 0, 1, 22, 0))).width / 2);      // of the last label: "10:00 p. m." is wide
  return {
    color: (n) => v(`--series-${n}`),
    opts: {
      width, height: HEIGHT,
      padding: [6, Math.max(30, half + 1), 0, 0],
      cursor: { drag: { x: false, y: false }, points: { size: 8, width: 2 } },
      legend: { markers: { dash: (u, i) => (u.series[i].dash ? "dashed" : "solid") } },
      axes: [
        { ...axis, size: 30, space: 84, values: (u, splits, ai, space, incr) =>
            splits.map((s) => (incr >= 86400 ? dayFmt : incr < 60 ? secFmt : timeFmt).format(s * 1000)) },
        { ...axis, size: ySize(axis.font), space: 28, incrs: Y_INCRS,
          values: (u, splits) => splits.map((s, i) => fmt(s, tickDecimals(splits)) + (i === splits.length - 1 ? " " + nameOf(unit) : "")) },
      ],
    },
  };
}

// The unit of a chart, the one its largest reading asks for. write() is for the legend: the number alone, or each with a
// unit that suits it where these differ, so that 3 kB/s is not 0.0 because the chart reaches 20 MB/s.
function chartUnit(what, cols, named) {
  const all = cols.flat().filter((v) => v != null), unit = unitOf(what, Math.max(0, ...all)), largest = {};
  for (const v of all) {
    const { name } = unitOf(what, v);
    largest[name] = Math.max(largest[name] ?? 0, v);
  }
  named ||= Object.keys(largest).length > 1;
  return { ...unit, named, largest: Object.values(largest), write: (v) => (named ? text(what, v) : fmt(unit.to(v), unit.d)) };
}

// The legend shows the value under the cursor, or the newest value when the cursor is away.
function legendValue(unit) {
  return (u, v, si, idx) => {
    if (idx == null) v = u.data[si].findLast((x) => x != null);
    return unit.write(unit.back(v));
  };
}

function plotWidth(t) {
  return Math.max(200, t.querySelector(".plot").clientWidth);
}

function describe(box, t, label, data, what, unit) {
  const vals = data[1].filter((v) => v != null);
  box.style.setProperty("--widest", room(unit.largest.map(unit.write)));
  box.setAttribute("role", "img");
  box.setAttribute("aria-label", vals.length
    ? tr("c_aria", { title: t.querySelector("h2").textContent, label: trDisk(label), now: text(what, vals.at(-1)),
        min: text(what, Math.min(...vals)), max: text(what, Math.max(...vals)) })
    : tr("no_data"));
}

function readings(spec, h) {
  const series = spec.series.filter(([key]) => key in h), data = columns(h, series.map(([key]) => key));
  return { series, data, unit: chartUnit(spec.what, data.slice(1)) };
}
const inUnit = ([t, ...cols], unit) => [t, ...cols.map((c) => c.map(unit.to))];

function lineChart(spec, h) {
  const t = document.getElementById(spec.id), box = t.querySelector(".plot");
  charts[spec.id]?.destroy();
  delete charts[spec.id];
  if (h.t.length < 2) {
    box.replaceChildren(el("p", tr("c_empty"), { class: "empty" }));
    return;
  }
  box.replaceChildren();
  const { series, data, unit } = readings(spec, h), { color, opts } = baseOpts(plotWidth(t), unit);
  opts.scales = { x: { time: true, range: (u, min, max) => [max - SPANS[h.range], max] }, y: { range: (u, min, max) =>
    spec.floor == null ? [Math.floor(min - 1), Math.ceil(max + 1)] : [0, Math.max(unit.to(spec.floor), max * 1.1)] } };
  opts.series = [{ label: tr("c_time"), value: (u, ts) => (ts == null && !old ? tr("c_now") : fullFmt.format((ts ?? u.data[0].at(-1)) * 1000)) },
    ...series.map(([, label, c, line]) => ({
      label: trDisk(label), stroke: color(c), width: line === "max" ? 1.25 : 2, dash: line ? [5, 4] : undefined,
      points: { show: false }, value: legendValue(unit),
    }))];
  charts[spec.id] = Object.assign(new uPlot(opts, inUnit(data, unit), box), { unit });
  describe(box, t, series[0][1], data, spec.what, unit);
}

function daysChart(days) {
  const t = $("#t-days"), box = t.querySelector(".plot");
  charts["t-days"]?.destroy();
  if (!days.length) {
    box.replaceChildren(el("p", tr("c_empty_days"), { class: "empty" }));
    return;
  }
  box.replaceChildren();
  const written = days.map(([, sd]) => mb(sd)), unit = chartUnit("day", [written], true);
  const { color, opts } = baseOpts(plotWidth(t), unit);
  const ts = days.map(([day]) => new Date(day + "T12:00").getTime() / 1000);
  opts.scales = { x: { time: true, auto: false, min: ts.at(-1) - 29.5 * 86400, max: ts.at(-1) + 43200 },
                  y: { range: (u, min, max) => [0, Math.max(1, max * 1.1)] } };
  opts.axes[0].incrs = [86400, 2 * 86400, 7 * 86400, 14 * 86400];    // always whole days, the axis spans 30 of them
  opts.axes[0].space = 76;
  opts.axes[0].values = (u, splits) => splits.map((s) => dayFmt.format(s * 1000));
  opts.series = [{ label: tr("c_day"), value: (u, s) => (s == null && !old ? tr("c_today") : dayFmt.format((s ?? ts.at(-1)) * 1000)) },
    { label: trDisk("s_sd"), stroke: color(1), fill: color(1), width: 0,
      paths: uPlot.paths.bars({ size: [0.6, 28], radius: 0.15 }), points: { show: false },
      value: legendValue(unit) }];
  charts["t-days"] = new uPlot(opts, inUnit([ts, written], unit), box);
  describe(box, t, "s_sd", [ts, written], "day", unit);
}

function drawAll() {
  if (hist) CHARTS.forEach((spec) => lineChart(spec, hist));
  if (api?.days) daysChart(api.days);
}

async function loadHistory() {
  try {
    hist = await getJSON(`api/history?range=${range}`, 30);
    histAt = Date.now() / 1000;
    CHARTS.forEach((spec) => lineChart(spec, hist));
  } catch (err) {
    renderError(err);
  }
}

function appendLive(a) {
  const p = a.point, last = hist.t.at(-1) ?? 0;
  if (p.cpu == null || a.t <= last) return;
  hist.t.push(a.t);
  for (const key of Object.keys(hist)) if (Array.isArray(hist[key]) && key !== "t") hist[key].push(p[key] ?? null);
  while (hist.t.length && hist.t[0] < a.t - 3600) for (const key of Object.keys(hist)) if (Array.isArray(hist[key])) hist[key].shift();
  for (const spec of CHARTS) {
    const ch = charts[spec.id], { series, data, unit } = readings(spec, hist);
    if (ch?.unit.name !== unit.name || ch.unit.named !== unit.named) { lineChart(spec, hist); continue; }
    ch.setData(inUnit(data, unit));
    describe(ch.root.parentElement, document.getElementById(spec.id), series[0][1], data, spec.what, unit);
  }
}

// ---- Refresh loop --------------------------------------------------------------

// The last answer, and what went wrong since
function show() {
  const err = failed;
  if (api?.starting) {
    $(".top").dataset.state = $("#summary").textContent = "";
    $("#verdict").textContent = tr("v_starting");
  } else if (api) render(api);
  if (err) renderError(err);
}

async function tick() {
  clearTimeout(timer);
  try {
    api = await getJSON("api", 8);
    lastOk = Date.now();
    failed = null;
    show();
  } catch (err) {
    renderError(err);
    return again();      // nobody to ask for the history either: it would only put off the next try
  }
  if (!hist || (range === "1h" && hist.t.length && api?.t - hist.t.at(-1) > 3 * STEP)
      || (REFETCH[range] && Date.now() / 1000 - histAt > REFETCH[range])) {
    await loadHistory();
  } else if (range === "1h" && api?.point) {
    appendLive(api);
  }
  const key = JSON.stringify(api?.days?.at(-1));
  if (api?.days && key !== daysKey) { daysKey = key; daysChart(api.days); }
  again();
}

function again() {
  if (!document.hidden) timer = setTimeout(tick, (STEP - ((Date.now() / 1000) % STEP) + 1) * 1000);
}

document.addEventListener("visibilitychange", () => {
  clearTimeout(timer);
  if (!document.hidden) tick();
});

document.querySelectorAll("input[name=range]").forEach((input) => {
  input.checked = input.value === range;
  input.addEventListener("change", () => {
    range = input.value;
    history.replaceState(null, "", "#" + range);
    loadHistory();
  });
});

new ResizeObserver(() => {
  for (const [id, ch] of Object.entries(charts)) ch.setSize({ width: plotWidth(document.getElementById(id)), height: HEIGHT });
}).observe($(".panel"));

// Settings: every choice applies at once (theme.js keeps it); Escape or the button closes.
setLang();
$("#lang").replaceChildren(...Object.entries(allswellI18n).map(([code, d]) => el("option", d._name, { value: code, lang: d._locale })));
const dialog = $("#settings"), opener = $("#open-settings");
function fillSettings() {
  const s = allswellSettings.get(), { mode } = document.documentElement.dataset;
  dialog.querySelectorAll("input").forEach((i) => (i.checked = i.value === s[i.name]));
  $("#lang").value = s.lang;
  dialog.querySelectorAll(".peek, .swatch").forEach((e) => (e.dataset.mode = mode));
  dialog.querySelectorAll(".peek").forEach((e) => (e.dataset.colour = s.colour));
  $("#same").textContent = ["[page]", `style = ${s.style}`, `mode = ${s.mode}`, s.colour !== "own" && `colour = ${s.colour}`,
    s.blocks && `blocks = ${s.blocks}`, s.temperature === "f" && "temperature = F", s.network === "bits" && "network = bits",
    s.clock === "12" && "clock = 12"].filter(Boolean).join("\n");
}
opener.addEventListener("click", () => { fillSettings(); dialog.showModal(); });
dialog.addEventListener("change", (e) => allswellSettings.set(e.target.name, e.target.value));
$("#reset").addEventListener("click", () => allswellSettings.reset("style", "mode", "colour"));
dialog.addEventListener("close", () => opener.focus());
if (!("closedBy" in HTMLDialogElement.prototype)) dialog.addEventListener("click", (e) => {      // Safari: a tap beside the dialog
  const r = dialog.getBoundingClientRect();
  if (e.target === dialog && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)) dialog.close();
});
document.addEventListener("allswell-theme", () => {      // theme.js: something was chosen
  const s = allswellSettings.get();
  if (["lang", "temperature", "network", "clock"].some((key) => s[key] !== chosen[key])) { setLang(); show(); }
  if (dialog.open) fillSettings();
  if (!document.body.hasAttribute("data-arrange")) drawAll();
});
document.fonts?.ready.then(drawAll);    // axis labels use Fixel once it has loaded

tick();
