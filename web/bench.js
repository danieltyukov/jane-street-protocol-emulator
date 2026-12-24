// SPDX-License-Identifier: Apache-2.0
// The last part of the page: runs a program on the project's reference model and shows what the pins do.
"use strict";
{
const $ = id => document.getElementById(id), CLOCK = 60, UNITS = 256, NS = 1000 / CLOCK / UNITS;
let cases = [], current, original = "", given = "", shown = null, ghost = null, view = [0, 1], pointer = null, busy = false, again = false;

const launch = () => Model.start(), ask = message => Model.ask(message);
const say = (text, bad) => { $("status").textContent = text; $("status").style.color = bad ? "var(--mark)" : ""; };

// -- times in words
function span(units) {
  const ns = Math.abs(units * NS);
  return ns < 1000 ? ns.toFixed(ns < 100 ? 2 : 1) + " ns" : ns < 1e6 ? (ns / 1e3).toFixed(3) + " µs" : ns < 1e9 ? (ns / 1e6).toFixed(3) + " ms" : (ns / 1e9).toFixed(3) + " s";
}
const clocks = t => `${Math.floor(t / UNITS).toLocaleString("en")} clocks and ${Math.round(t) % UNITS}/256`;

// -- the waveform
const canvas = $("wave"), pen = canvas.getContext("2d"), LEFT = innerWidth < 600 ? 64 : 92, SCALE = 66;
const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
function colour(name) {                                  // light-dark() has to be resolved by the browser
  const probe = colour.probe || (colour.probe = document.body.appendChild(document.createElement("i")));
  probe.style.cssText = `position:absolute;color:var(${name})`;
  return getComputedStyle(probe).color;
}
const lanes = () => shown ? shown.lanes : [];
const X = t => LEFT + (t - view[0]) / (view[1] - view[0]) * (canvas.clientWidth - LEFT);
const T = x => view[0] + (x - LEFT) / (canvas.clientWidth - LEFT) * (view[1] - view[0]);
function after(wave, t) {                                // index of the first change later than t
  let a = 0, b = wave.length / 2;
  while (a < b) { const m = a + b >> 1; wave[2 * m] > t ? b = m : a = m + 1; }
  return a;
}

function trace(wave, y, h, pick) {
  const width = canvas.clientWidth, n = wave.length / 2;
  let i = Math.max(after(wave, view[0]) - 1, 0), level = wave[2 * i + 1], x = LEFT, py = y - level * h;
  const strokes = new Map();
  const add = (style, fn) => { if (!strokes.has(style)) strokes.set(style, new Path2D()); fn(strokes.get(style)); };
  while (x < width) {
    const t = i + 1 < n ? wave[2 * i + 2] : Infinity, x2 = Math.min(Math.max(X(t), LEFT), width);
    const style = pick(Math.max(wave[2 * i], view[0]), level);
    add(style, p => { p.moveTo(x, y - level * h); p.lineTo(x2, y - level * h); });
    if (t === Infinity || x2 >= width) break;
    add(pick(t, wave[2 * i + 3]), p => { p.moveTo(x2, y); p.lineTo(x2, y - h); });
    i++;
    if (X(wave[2 * i + 2] ?? Infinity) - x2 < .7 && i + 1 < n) {      // denser than the screen: skip to the next pixel
      i = Math.max(i, after(wave, T(x2 + 1)) - 1);
    }
    level = wave[2 * i + 1]; x = x2;
  }
  return strokes;
}

function draw() {
  const width = canvas.clientWidth, rows = Math.max(lanes().length, 3), row = rows > 5 ? 46 : 60, height = rows * row + SCALE + 14, dpr = devicePixelRatio || 1;
  canvas.style.height = height + "px";
  if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) { canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr); }
  pen.setTransform(dpr, 0, 0, dpr, 0, 0);
  pen.clearRect(0, 0, width, height);
  const ink = colour("--ink"), soft = colour("--soft"), groove = colour("--groove"), chip = colour("--chip"), other = colour("--other"), mark = colour("--mark");
  const bottom = rows * row + 14, perClock = (width - LEFT) / (view[1] - view[0]) * UNITS;
  pen.font = "15px Barlow, sans-serif"; pen.textBaseline = "middle"; pen.lineWidth = 1;

  // the clock, across all lanes once it can be told apart
  if (perClock >= 9) {
    pen.strokeStyle = groove; pen.globalAlpha = Math.min(1, perClock / 40); pen.beginPath();
    for (let c = Math.ceil(view[0] / UNITS); c * UNITS <= view[1]; c++) { const x = X(c * UNITS); pen.moveTo(x, 0); pen.lineTo(x, bottom); }
    pen.stroke(); pen.globalAlpha = 1;
  }
  lanes().forEach((lane, k) => {
    const y = 14 + (k + 1) * row - 14, h = row - 26;
    pen.fillStyle = ink; pen.textAlign = "right"; pen.fillText(lane.name, LEFT - 14, y - h / 2, LEFT - 20);
    pen.save(); pen.beginPath(); pen.rect(LEFT, 0, width - LEFT, bottom); pen.clip();
    if (ghost && ghost.waves[lane.pin]) {
      pen.lineWidth = 1.5; pen.setLineDash([2, 3]); pen.strokeStyle = soft;
      for (const p of trace(ghost.waves[lane.pin], y, h, () => soft).values()) pen.stroke(p);
      pen.setLineDash([]);
    }
    pen.lineWidth = 2;
    const theirs = shown.outside[lane.pin];
    const pick = theirs.length ? t => { const i = after(theirs, t) - 1; return i >= 0 && theirs[2 * i + 1] >= 0 ? other : chip; } : () => chip;
    for (const [style, p] of trace(shown.waves[lane.pin], y, h, pick)) { pen.strokeStyle = style; pen.stroke(p); }
    pen.restore();
  });

  // the caliper: time on the main scale, clocks and their 256ths on the vernier
  pen.strokeStyle = ink; pen.fillStyle = ink; pen.textAlign = "center"; pen.lineWidth = 1;
  pen.beginPath(); pen.moveTo(LEFT, bottom + .5); pen.lineTo(width, bottom + .5);
  const nsShown = (view[1] - view[0]) * NS, rough = nsShown / ((width - LEFT) / 110), ten = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map(m => m * ten).find(s => s >= rough), first = Math.ceil(view[0] * NS / step);
  const unit = step >= 1e6 ? ["ms", 1e6] : step >= 1e3 ? ["µs", 1e3] : ["ns", 1], digits = Math.max(0, -Math.floor(Math.log10(step / unit[1]) + 1e-9));
  for (let i = first * 10 - 10; i * step / 10 <= view[1] * NS; i++) {
    const x = X(i * step / 10 / NS); if (x < LEFT) continue;
    pen.moveTo(x, bottom); pen.lineTo(x, bottom + (i % 10 ? i % 5 ? 5 : 8 : 13));
    if (i % 10 === 0 && x > LEFT + 24 && x < width - 24) pen.fillText(`${(i * step / 10 / unit[1]).toFixed(digits)} ${unit[0]}`, x, bottom + 23);
  }
  pen.stroke();
  if (perClock >= 9) {
    pen.strokeStyle = soft; pen.fillStyle = soft; pen.beginPath();
    const base = height - 1, every = [256, 64, 16, 4, 1].filter(s => perClock * s / UNITS >= 7).pop() || 256;
    const label = Math.max(1, Math.ceil(64 / perClock)), from = Math.ceil(view[0] / every);
    for (let i = from; i * every <= view[1]; i++) {
      const u = i * every, x = X(u), whole = u % 256 === 0;
      pen.moveTo(x, base); pen.lineTo(x, base - (whole ? 13 : u % 64 === 0 ? 9 : u % 16 === 0 ? 6 : 4));
      if (whole && u / 256 % label === 0 && x > LEFT + 20 && x < width - 20) pen.fillText(String(u / 256), x, base - 20);
      else if (!whole && u % 64 === 0 && perClock > 300 && x > LEFT + 20) pen.fillText(`${u % 256}`, x, base - 17);
    }
    pen.stroke(); pen.textAlign = "right"; pen.fillText("clock", LEFT - 14, base - 12);
  }
  if (pointer && pointer.t >= view[0] && pointer.t <= view[1]) {
    const k = lanes().findIndex(l => l.pin === pointer.pin), y = 14 + (k + 1) * row - 14, x = X(pointer.t);
    pen.strokeStyle = mark; pen.lineWidth = 1.5; pen.beginPath(); pen.moveTo(x, 4); pen.lineTo(x, height); pen.stroke();
    pen.beginPath(); pen.arc(x, y - (row - 26) / 2, 5, 0, 7); pen.stroke();
  }
}

// -- moving about
function show(a, b) {
  const end = shown ? shown.end : 1, size = Math.min(Math.max(b - a, 40), end * 1.02);
  a = Math.min(Math.max(a - (size - (b - a)) / 2, -end * .01), end * 1.01 - size);
  view = [a, a + size]; draw();
}
const zoom = (by, t = (view[0] + view[1]) / 2) => show(t - (t - view[0]) * by, t + (view[1] - t) * by);
function point(pin, i) {
  const wave = shown.waves[pin], lane = lanes().find(l => l.pin === pin);
  if (!lane || i < 1 || i >= wave.length / 2) return;
  const t = wave[2 * i];
  pointer = { pin, i, t };
  const line = $("readout"); line.replaceChildren();
  const strong = document.createElement("b"); strong.textContent = `${lane.name} ${wave[2 * i + 1] ? "rises" : "falls"}`;
  const before = i > 1 ? `, ${span(t - wave[2 * i - 2])} after its last edge` : "";
  line.append(strong, ` at ${clocks(t)}, ${span(t)}${before}.`);
}
function nearest(x, y) {
  const all = lanes(); if (!all.length) return;
  const row = all.length > 5 ? 46 : 60, lane = all[Math.min(Math.max(Math.floor((y - 7) / row), 0), all.length - 1)], wave = shown.waves[lane.pin], i = after(wave, T(x));
  const at = j => j >= 1 && j < wave.length / 2 ? Math.abs(X(wave[2 * j]) - x) : Infinity, best = at(i) < at(i - 1) ? i : i - 1;
  if (at(best) < 60) { point(lane.pin, best); draw(); }
}
let drag = null;
const fingers = new Map();
/** Where two fingers are: the middle, and how far apart. */
const pair = () => { const [a, b] = [...fingers.values()]; return [Math.max((a + b) / 2, LEFT), Math.max(Math.abs(a - b), 20)]; };
canvas.addEventListener("pointerdown", e => {
  fingers.set(e.pointerId, e.offsetX); canvas.setPointerCapture(e.pointerId);
  drag = { x: e.offsetX, y: e.offsetY, view: [...view], moved: fingers.size > 1, pair: fingers.size === 2 && pair() };
});
const lift = e => {
  fingers.delete(e.pointerId);
  if (e.type === "pointerup" && shown && drag && !drag.moved && e.pointerType === "touch") nearest(e.offsetX, e.offsetY);
  drag = fingers.size ? { x: [...fingers.values()][0], y: 0, view: [...view], moved: true } : null;
};
canvas.addEventListener("pointerup", lift); canvas.addEventListener("pointercancel", lift);
canvas.addEventListener("pointermove", e => {
  if (!shown) return;
  if (fingers.has(e.pointerId)) fingers.set(e.pointerId, e.offsetX);
  if (drag && Math.hypot(e.offsetX - drag.x, e.offsetY - drag.y) > 8) drag.moved = true;
  if (drag && drag.pair) {
    const [mid, apart] = pair(), size = (drag.view[1] - drag.view[0]) * drag.pair[1] / apart, room = canvas.clientWidth - LEFT;
    const t = drag.view[0] + (drag.pair[0] - LEFT) / room * (drag.view[1] - drag.view[0]), from = t - (mid - LEFT) / room * size; show(from, from + size);
  } else if (drag) { const by = (drag.x - e.offsetX) / (canvas.clientWidth - LEFT) * (drag.view[1] - drag.view[0]); show(drag.view[0] + by, drag.view[1] + by); }
  else nearest(e.offsetX, e.offsetY);
});
canvas.addEventListener("wheel", e => { if (!shown) return; e.preventDefault(); zoom(Math.exp(Math.sign(e.deltaY) * Math.min(Math.abs(e.deltaY), 120) * .003), T(Math.max(e.offsetX, LEFT))); }, { passive: false });
canvas.addEventListener("keydown", e => {
  if (!shown) return;
  const size = view[1] - view[0], jump = by => { if (!pointer) return first(); point(pointer.pin, pointer.i + by); show(pointer.t - size / 2, pointer.t + size / 2); };
  const act = { ArrowLeft: () => show(view[0] - size / 8, view[1] - size / 8), ArrowRight: () => show(view[0] + size / 8, view[1] + size / 8),
    "+": () => zoom(.6), "=": () => zoom(.6), "-": () => zoom(1 / .6), n: () => jump(1), p: () => jump(-1), Home: () => $("all").click() }[e.key];
  if (act) { e.preventDefault(); act(); }
});
const first = () => { const lane = lanes().find(l => shown.waves[l.pin].length > 4) || lanes()[0]; if (lane) point(lane.pin, Math.min(2, shown.waves[lane.pin].length / 2 - 1)); };
$("all").onclick = () => shown && show(-shown.end * .01, shown.end * 1.01);
$("in").onclick = () => zoom(.5, pointer ? pointer.t : undefined);
$("out").onclick = () => zoom(2, pointer ? pointer.t : undefined);
$("edge").onclick = () => { if (!shown) return; if (!pointer) first(); if (pointer) show(pointer.t - 900, pointer.t + 900); };
new ResizeObserver(draw).observe($("scope"));
addEventListener("theme", draw);

// -- running
const WORD = /^-?(0x[0-9a-f]+|\d+)$/i;
function words() {
  return $("words").value.split(/[\s,]+/).filter(Boolean).map(w => {
    if (!WORD.test(w)) throw new Error(`"${w}" is not a number. Write words like 255 or 0xff.`);
    return Number(w) >>> 0;
  });
}
async function run(keep) {
  if (busy) { again = true; return; }
  const test = !current.words; let sent = []; if (!test) try { sent = words(); } catch (e) { return say(e.message, true); }
  const shift = +$("skew").value, pin = $("skewpin").value;
  busy = true; $("run").disabled = true; $("stop").hidden = false; say("Running");
  const started = performance.now();
  const got = await ask({ name: current.name, source: $("source").value, words: sent, skews: shift ? { [pin]: shift } : {} });
  busy = false; $("run").disabled = false; $("stop").hidden = true;
  if (got.error) { say(got.error, true); return; }
  got.lanes = [...Array(8).keys()].filter(p => current.pins[p] || got.waves[p].length > 4).map(p => ({ pin: p, name: current.pins[p] || `pin ${p}` }));
  if (!shift) ghost = null; else if (!ghost && shown) ghost = shown;
  $("ghostkey").hidden = !ghost;
  const same = keep && shown; shown = got;
  const untouched = $("source").value === original && $("words").value === given;
  const wrong = untouched && current.answers && String((got.answers.find(a => a[0] === 0) || []).slice(1)) !== String(current.answers);
  $("answers").classList.toggle("bad", !!wrong);
  if (test) $("words").value = hex(got.sent);
  const complaint = wrong ? " A bit was misread: the answer is wrong." : got.complaint ? ` ${test ? "The test fails" : "The device complains"}: ${got.complaint}` : "";
  const flags = got.flags.length && (!test || complaint) ? ` Flags: ${got.flags.join(", ")}.` : "", verdict = !test || complaint ? "" : got.whole ? " The test passes." : " The test goes on for longer than this.";
  say(`${span(got.end)} of signal in ${((performance.now() - started) / 1000).toFixed(1)} s.${verdict}${flags}${complaint}`, !!(flags || complaint));
  $("answers").textContent = got.answers.length ? got.answers.map(([t, ...ws]) => `thread ${t}: ` + ws.map(w => "0x" + w.toString(16).padStart(8, "0")).join(" ")).join("\n") : "None";
  if (same) { if (pointer) { const wave = got.waves[pointer.pin], i = after(wave, pointer.t); point(pointer.pin, [i - 1, i].filter(j => j >= 1 && j < wave.length / 2).sort((a, b) => Math.abs(wave[2 * a] - pointer.t) - Math.abs(wave[2 * b] - pointer.t))[0]); } draw(); }
  else { pointer = null; $("readout").textContent = matchMedia("(pointer: coarse)").matches ? "Tap an edge to read its time. Drag to move, pinch to zoom." : "Point at an edge to read its time. Drag to move, scroll to zoom."; $("all").click(); }
  if (again) { again = false; run(true); }
}
const hex = list => list.map(w => w > 9 ? "0x" + w.toString(16) : w).join(" ");
async function choose(name) {
  current = cases.find(c => c.name === name) || cases[0];
  $("case").value = current.name;
  const { source, error } = await ask({ job: "source", file: current.file });
  if (error) return say(error, true);
  original = Object.entries(current.settings).reduce((s, [k, v]) => s.replace(new RegExp(`^\\.equ ${k} .*$`, "m"), `.equ ${k} ${v}`), source);
  $("source").value = original;
  $("words").value = given = hex(current.words || []); $("words").readOnly = !current.words;
  $("skewpin").replaceChildren(...Object.entries(current.pins).map(([p, n]) => new Option(n, p)));
  $("skew").value = 0; $("skewed").textContent = "0 ns"; ghost = null;
  $("judge").textContent = current.decoder ? `What sigrok's decoder for ${current.decoder} must read` : current.words ? "What to try" : "What this test does";
  $("expect").textContent = current.expect.join("\n");
  $("expectnote").textContent = current.decoder ? "From the tests, for the program and the words as they are given here." : current.words ? "" : "It sends the words itself. Change the program or shift a pin, and see whether it still passes.";
  run(false);
}
$("run").onclick = () => { ghost = null; run(true); };
$("stop").onclick = () => { Model.stop(); busy = false; $("stop").hidden = true; say("Stopped. Loading Python again"); launch().then(() => { say("Ready"); $("run").disabled = false; }); };
$("case").onchange = e => { history.replaceState(null, "", "#" + e.target.value); choose(e.target.value); };
$("skew").oninput = () => { const s = +$("skew").value; $("skewed").textContent = `${s < 0 ? "−" : ""}${span(s)}, ${s}/256`; if (current.seconds < .005) run(true); };
$("skew").onchange = () => { if (current.seconds >= .005) run(true); };
$("skewpin").onchange = () => { $("skew").value = 0; $("skew").oninput(); };
$("unskew").onclick = () => { $("skew").value = 0; $("skew").oninput(); if (current.seconds >= .005) run(true); };
addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $("run").click(); });
addEventListener("hashchange", () => { const name = location.hash.slice(1); if (cases.some(c => c.name === name) && name !== current.name) choose(name); });

draw();
const begin = () => launch().then(got => {
  if (got.error) return say(got.error, true);
  cases = got.cases;
  const group = (label, list) => { const g = document.createElement("optgroup"); g.label = label; g.append(...list.map(c => new Option(c.name.replaceAll("_", " "), c.name))); return g; };
  const byName = (a, b) => a.name.localeCompare(b.name), [margins, ...rest] = cases;
  $("case").replaceChildren(group("Find a device's limits", [margins]), group("One transfer, with words you can change", rest.filter(c => c.words).sort(byName)), group("A whole test, with its device", rest.filter(c => !c.words).sort(byName)));
  for (const id of ["case", "run", "source", "words", "skew", "skewpin", "unskew"]) $(id).disabled = false;
  choose(cases.some(c => c.name === location.hash.slice(1)) ? location.hash.slice(1) : "spi_margins");
});
new IntersectionObserver((seen, watch) => {
  if (!seen.some(s => s.isIntersecting)) return;
  watch.disconnect(); say("Loading Python, about 10 MB the first time"); begin();
}, { rootMargin: "200px" }).observe($("bench"));
if (location.hash.length > 1 && !document.getElementById(location.hash.slice(1))) $("bench").scrollIntoView();
}
