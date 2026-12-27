"use strict";
// The blocks of the page: which ones, in which order. "Arrange blocks" in the settings dialog folds them
// into cards right where they are: drag one, or select it and use its arrows; hidden ones wait below.
// Every change is kept at once (theme.js: "blocks", the ids shown in their order, or "none").
const panel = $(".panel"), shelf = $("#shelf"), said = $("#arrange-status");
const BLOCKS = [...panel.children].map((t) => t.id.slice(2));
const blockName = (t) => t.querySelector("h2").textContent;
const shownBlocks = () => [...panel.children].filter((t) => !t.hidden && !("off" in t.dataset));
let arranging = false, drag = null, saidTimer = 0;

function placeBlocks() {
  const saved = allswellSettings.get().blocks, on = saved ? [...new Set(saved.split(" "))].filter((id) => BLOCKS.includes(id)) : BLOCKS;
  const order = [...new Set([...on, ...BLOCKS])].map((id) => document.getElementById("t-" + id));
  const now = [...panel.children].map((t) => t.id.slice(2)).filter((id) => on.includes(id));
  if (now.join() !== on.join()) panel.append(...order);      // not after every step: it would drop the focus
  for (const t of order) t.toggleAttribute("data-off", !on.includes(t.id.slice(2)));
  countTiles();
}

function keepBlocks() {
  const on = [...panel.children].filter((t) => !("off" in t.dataset)).map((t) => t.id.slice(2)).join(" ");
  allswellSettings.set("blocks", on === BLOCKS.join(" ") ? "" : on || "none");
  countTiles();
}

function say(text) {      // late and from empty, so that a focus moved by the same step doesn't swallow it
  said.textContent = "";
  clearTimeout(saidTimer);
  saidTimer = setTimeout(() => (said.textContent = text), 500);
}

// Do `change`, then let every card travel from where it was (or from `start`, for the one just dropped).
function glide(change, start = new Map()) {
  const before = new Map(shownBlocks().map((t) => [t, start.get(t) ?? t.getBoundingClientRect()]));
  change();
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  for (const t of shownBlocks()) {
    const a = before.get(t), b = t.getBoundingClientRect();
    if (a && (a.x !== b.x || a.y !== b.y))
      t.animate([{ translate: `${a.x - b.x}px ${a.y - b.y}px` }, { translate: "0 0" }], { duration: 180, easing: "ease-out" });
  }
}

function pick(t) {        // the selected card shows its arrows
  for (const x of panel.children) x.toggleAttribute("data-picked", x === t);
  if (!t) return;
  const all = shownBlocks(), i = all.indexOf(t);
  const arrows = getComputedStyle(panel).gridTemplateColumns.split(" ").length === 1 ? "↑↓"
    : document.documentElement.dir === "rtl" ? "→←" : "←→";
  [".earlier", ".later"].forEach((cls, k) => {
    const b = t.querySelector(cls);
    b.textContent = arrows[k];
    b.disabled = i === (k ? all.length - 1 : 0);
  });
}

function moved(t) {
  keepBlocks();
  pick(t);
  const all = shownBlocks();
  say(tr("arr_place", { name: iso(blockName(t)), n: fmt(all.indexOf(t) + 1), total: fmt(all.length) }));
}

function step(t, by, focus) {
  const next = shownBlocks()[shownBlocks().indexOf(t) + by];
  if (!next) return;
  glide(() => { by < 0 ? next.before(t) : next.after(t); });
  moved(t);
  (focus.disabled ? t.querySelector(".grip") : focus).focus({ preventScroll: true });
  t.scrollIntoView({ block: "nearest" });
}

function turn(t, off) {
  const all = shownBlocks(), i = all.indexOf(t);
  glide(() => t.toggleAttribute("data-off", off));
  keepBlocks();
  fillShelf();
  if (off) pick(null);
  (off ? all[i + 1] ?? all[i - 1] : t)?.querySelector(off ? ".hide" : ".grip").focus();
}

function button(cls, text, name, act) {
  const b = el("button", text, { type: "button", class: cls });
  if (name) b.setAttribute("aria-label", `${tr(cls)}: ${name}`);
  if (cls === "earlier" || cls === "later") b.title = tr(cls);
  b.addEventListener("click", () => act(b));
  return b;
}

function fillShelf() {
  const off = [...panel.children].filter((t) => !t.hidden && "off" in t.dataset);
  shelf.hidden = !off.length;
  shelf.querySelector("ul").replaceChildren(...off.map((t) => {
    const li = el("li", blockName(t));
    li.append(button("show", tr("show"), blockName(t), () => turn(t, false)));
    return li;
  }));
}

function arrange(on) {
  arranging = on;
  document.body.toggleAttribute("data-arrange", on);
  $("#arrange").hidden = !on;
  shelf.hidden = true;
  panel.querySelectorAll(".grip, .tools").forEach((e) => e.remove());
  if (on) {
    for (const t of panel.children) {
      const name = blockName(t), tools = el("div", "", { class: "tools" });
      const grip = button("grip", "", null, () => pick(t));
      grip.setAttribute("aria-label", `${tr("move")}: ${name}`);
      tools.append(button("earlier", "", name, (b) => step(t, -1, b)), button("later", "", name, (b) => step(t, 1, b)),
        button("hide", tr("hide"), name, () => turn(t, true)));
      t.prepend(grip);
      t.append(tools);
    }
    fillShelf();
    scrollTo(0, 0);
    (shownBlocks()[0] ?? shelf).querySelector("button")?.focus();
  } else {
    pick(null);
    drawAll();
    $("#open-settings").focus();
  }
}

// ---- Dragging: the card follows the pointer, a line shows where it will land, a frame the place it left

function aim() {
  const t = drag.t, home = panel.getBoundingClientRect();
  t.style.translate = `${drag.px - drag.x}px ${drag.py - drag.y + scrollY - drag.scroll}px`;
  let best = null, near = Infinity;
  for (const x of shownBlocks()) {          // the card's own place counts too, so that it can be put back
    const r = x === t ? new DOMRect(home.x + t.offsetLeft, home.y + t.offsetTop, t.offsetWidth, t.offsetHeight) : x.getBoundingClientRect();
    const d = Math.hypot(Math.max(r.left - drag.px, 0, drag.px - r.right), Math.max(r.top - drag.py, 0, drag.py - r.bottom));
    if (d < near) { near = d; best = [x, r]; }
  }
  const [x, r] = best, line = r.width > 0.6 * panel.clientWidth;      // alone in its row: above or below it
  const first = line ? drag.py < r.top + r.height / 2 : (drag.px < r.left + r.width / 2) !== (document.documentElement.dir === "rtl");
  const all = shownBlocks(), beside = all[all.indexOf(x) + (first ? -1 : 1)];
  drag.to = x === t || beside === t ? null : [x, first ? "before" : "after"];
  for (const e of panel.children) delete e.dataset.drop;
  if (drag.to) x.dataset.drop = (line ? "line-" : "") + drag.to[1];
  panel.dataset.slot = drag.to ? "left" : "home";
}

function scrollAtEdge(now) {
  if (!drag?.on) return;
  const zone = 70, over = Math.min(0, drag.py - zone) + Math.max(0, drag.py - innerHeight + zone);
  if (over) { scrollBy(0, Math.max(-1, Math.min(1, over / zone)) * 0.7 * Math.min(50, now - drag.at)); aim(); }
  drag.at = now;
  requestAnimationFrame(scrollAtEdge);
}

function endDrag(drop) {
  const { t, on, to } = drag;
  drag = null;
  if (!on) return;
  const from = new Map([[t, t.getBoundingClientRect()]]);
  delete t.dataset.drag;
  delete panel.dataset.slot;
  for (const x of panel.children) delete x.dataset.drop;
  glide(() => { t.style.translate = ""; if (drop && to) to[0][to[1]](t); }, from);
  if (drop && to) moved(t);
}

panel.addEventListener("pointerdown", (e) => {
  const t = e.target.closest(".tile");
  if (!arranging || drag || !t || e.button || e.target.closest(".tools button")) return;
  drag = { t, id: e.pointerId, x: e.clientX, y: e.clientY, px: e.clientX, py: e.clientY, scroll: scrollY, on: false, to: null };
  t.setPointerCapture(e.pointerId);
});
panel.addEventListener("pointermove", (e) => {
  if (e.pointerId !== drag?.id) return;
  drag.px = e.clientX;
  drag.py = e.clientY;
  if (!drag.on) {
    if (Math.hypot(drag.px - drag.x, drag.py - drag.y) < 5) return;
    drag.on = true;
    drag.at = performance.now();
    drag.t.dataset.drag = "";
    for (const side of ["Left", "Top", "Width", "Height"]) panel.style.setProperty("--slot-" + side.toLowerCase(), drag.t["offset" + side] + "px");
    requestAnimationFrame(scrollAtEdge);
  }
  aim();
});
panel.addEventListener("pointerup", (e) => {
  if (e.pointerId !== drag?.id) return;
  const { t } = drag;
  endDrag(true);
  pick(t);
  t.querySelector(".grip").focus({ preventScroll: true });
});
panel.addEventListener("lostpointercapture", (e) => { if (e.pointerId === drag?.id) endDrag(false); });
panel.addEventListener("mousedown", (e) => { if (arranging && !e.target.closest(".hide")) e.preventDefault(); });    // no text selection
panel.addEventListener("focusin", (e) => { if (arranging) pick(e.target.closest(".tile")); });

document.addEventListener("keydown", (e) => {
  if (!arranging) return;
  if (e.key === "Escape") return drag?.on ? endDrag(false) : arrange(false);
  const by = { ArrowUp: -1, ArrowDown: 1, ArrowLeft: -1, ArrowRight: 1 }[e.key], grip = e.target.closest?.(".grip");
  if (!by || !grip) return;
  e.preventDefault();
  step(grip.closest(".tile"), document.documentElement.dir === "rtl" && /Left|Right/.test(e.key) ? -by : by, grip);
});

$("#open-arrange").addEventListener("click", () => { dialog.close(); arrange(true); });
$("#arrange-done").addEventListener("click", () => arrange(false));
$("#arrange-reset").addEventListener("click", () => { allswellSettings.reset("blocks"); fillShelf(); pick(null); });
document.addEventListener("allswell-theme", placeBlocks);
placeBlocks();
