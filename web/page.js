// SPDX-License-Identifier: Apache-2.0
// The edge on the scale and its way through the layout, and the codec's map.
"use strict";
{
const $ = id => document.getElementById(id), CLOCK_NS = 1000 / 60;
const still = matchMedia("(prefers-reduced-motion: reduce)");
const known = new Map();
addEventListener("theme", () => known.clear());
const css = name => {                                   // light-dark() has to be resolved by the browser
  if (known.has(name)) return known.get(name);
  const probe = css.probe || (css.probe = document.body.appendChild(document.createElement("i")));
  probe.style.cssText = `position:absolute;color:var(${name})`;
  known.set(name, getComputedStyle(probe).color);
  return known.get(name);
};
const rgb = name => css(name).match(/[\d.]+/g).slice(0, 3).map(v => v / 255);
const fit = (canvas, height) => {
  const w = canvas.clientWidth, h = height || canvas.clientHeight, d = Math.min(devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(w * d) || canvas.height !== Math.round(h * d)) { canvas.width = Math.round(w * d); canvas.height = Math.round(h * d); }
  return [w, h, d];
};
const base = new URL(".", document.currentScript.src);

// ---------------------------------------------------------------- the edge
const CORNERS = { fast: "a cold chip at 1.32 V", typ: "a typical chip at 25 °C", slow: "a hot chip at 1.08 V" };
const chosen = name => document.querySelector(`input[name=${name}]:checked`).value;    // a browser may bring back an earlier choice
const state = { frac: 115, pin: +chosen("pin") || 0, corner: chosen("corner"), line: 0, whole: chosen("pin") === "all" };
let chip = null;
const LEFT = -.1, RIGHT = 2.06;                          // the time axis, in clocks

/** What src/vn_placer.v does with a fraction of a clock, in the same integers. */
function place(frac) {
  const steps = chip.calibration[state.corner], fall = frac >= 128, rest = fall ? frac - 128 : frac, prod = rest * steps;
  return { fall, tap: Math.min((prod >> 9) + (prod >> 8 & 1), 63) };
}

function unpack(info, raw) {
  const n = info.cells, m = info.wires;
  info.x = new Uint16Array(raw, 0, n); info.y = new Uint16Array(raw, 2 * n, n);
  info.wire = new Uint16Array(raw, 4 * n, 5 * m); info.w = new Uint8Array(raw, 4 * n + 10 * m, n);
  info.block = new Uint8Array(n);
  info.starts.forEach((s, b) => { if (b < info.blocks.length) info.block.fill(b, s, info.starts[b + 1]); });
  info.calibration = {}; info.step = {};
  for (const corner of Object.keys(CORNERS)) {          // four times the steps in half a clock, as the chip's own calibration finds it
    const all = info.lines.map(l => info.delays[`${l.pin}${l.line}`]?.[corner]).filter(d => d?.rise && d.fall).flatMap(d => [d.rise[43], d.fall[43]]);
    if (!all.length) { document.querySelector(`#corners [value=${corner}]`).disabled = true; continue; }
    info.step[corner] = all.reduce((a, b) => a + b) / all.length / 43 / 1000;
    info.calibration[corner] = Math.min(255, Math.round(4 * CLOCK_NS / 2 / info.step[corner]));
  }
  return info;
}

// -- the layout, seen from above
const gl = $("die").getContext("webgl2", { antialias: true, alpha: true, premultipliedAlpha: true });
let paint = null, grown = still.matches ? 2 : 0, ring = -1, heart = [28736, 23000];     // how far the cells have come, and the wave that leaves a pin
const eye = { x: 28736, y: 11844, w: 60000 };            // middle and width of what is seen, in units of the layout file

/** What else switches on the chip meanwhile: every cell of the finished layout, recorded in the simulation with its delays while four
    protocols run at once (scripts/switching.py). Each round of the time axis shows the next two clocks of it. */
const work = {
  info: null, raw: {}, when: null, clock: 1, shown: "",
  half(h, slot) {                                         // the cells that switch in half clock h, with 1 to 255 for the time in it
    const [start, n] = this.info.halves[state.corner][h], raw = this.raw[state.corner]; let at = start, cell = 0; const cells = new Uint16Array(n);
    for (let i = 0; i < n; i++) { let step; do { step = raw[at++]; cell += step; } while (step === 255); cells[i] = cell; }
    for (let i = 0; i < n; i++) this.when[2 * cells[i] + slot] = 1 + raw[at + i] * 254 / 255;
  },
  follow() {                                              // returns how far the current half clock has come
    if (!this.info || !this.raw[state.corner]) return -1;
    const t = 2 * (this.clock + show.t), h = Math.floor(t), shown = `${state.corner} ${h}`;
    if (shown !== this.shown) { this.shown = shown; this.when.fill(0); this.half(h, 0); this.half(h - 1, 1); gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.when); name(); }
    return t - h;
  },
  async load(corner) {
    if (corner in this.raw) return;
    this.raw[corner] = null;
    this.raw[corner] = new Uint8Array(await (await fetch(new URL(`data/switching_${corner}.bin`, base))).arrayBuffer());
  },
  next() { if (this.info) this.clock = this.clock + 5 < this.info.clocks ? this.clock + 2 : 1; },
};

function prepare() {
  const shader = (type, text) => { const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  const p = gl.createProgram();
  gl.attachShader(p, shader(gl.VERTEX_SHADER, `#version 300 es
    in vec2 corner; in vec2 at, when; in float wide; in float block; uniform vec2 eye, size, heart; uniform float lit, gap, tall, grown, ring, now, swell; out float on, kind, near, hot;
    float chance(vec2 v) { return fract(sin(dot(v, vec2(12.9898, 78.233))) * 43758.5453); }
    float flash(float t, float late) { float age = now + late - (t - 1.0) / 254.0; return t < .5 || age < 0.0 ? 0.0 : exp(-age / .24); }
    void main() { vec2 box = vec2(wide * 16.0, tall); hot = now < 0.0 ? 0.0 : max(flash(when.x, 0.0), flash(when.y, 1.0));
      float far = distance(at, heart) / 34000.0, here = clamp((grown - far * .72 - chance(at) * .16) / .12, 0.0, 1.0); here = 1.0 - pow(1.0 - here, 3.0);
      vec2 p = at + box * .5 + (mix(vec2(gap), box - gap, corner) - box * .5) * here + (corner - .5) * hot * swell;
      gl_Position = vec4((p - eye) / size * 2.0, 0, 1); on = abs(block - lit) < .5 ? 1.0 : 0.0; kind = block;
      float off = (distance(at, heart) - ring) / 700.0; near = ring < 0.0 ? 0.0 : exp(-off * off) * exp(-ring / 9000.0); }`));
  gl.attachShader(p, shader(gl.FRAGMENT_SHADER, `#version 300 es
    precision mediump float; in float on, kind, near, hot; uniform vec3 cell, high, edge, flash; uniform float fade; out vec4 c;
    void main() { float a = mix(.34 + .07 * mod(kind * 3.0, 5.0), .95, on); a *= fade; a = mix(mix(a, .8, near * .6), .9, hot * .8); c = vec4(mix(mix(mix(cell, high, on), edge, near * .75), flash, hot * .8) * a, a); }`));
  gl.linkProgram(p); gl.useProgram(p);
  const at = name => gl.getAttribLocation(p, name), data = (values, name, size, type, each) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, values, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(at(name)); gl.vertexAttribPointer(at(name), size, type, false, 0, 0); gl.vertexAttribDivisor(at(name), each); };
  const places = new Float32Array(2 * chip.cells);
  for (let i = 0; i < chip.cells; i++) { places[2 * i] = chip.x[i]; places[2 * i + 1] = chip.y[i]; }
  data(new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), "corner", 2, gl.FLOAT, 0);
  data(places, "at", 2, gl.FLOAT, 1); data(chip.w, "wide", 1, gl.UNSIGNED_BYTE, 1); data(chip.block, "block", 1, gl.UNSIGNED_BYTE, 1);
  data(work.when, "when", 2, gl.UNSIGNED_BYTE, 1);        // stays bound: work.follow() writes into it
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  const u = name => gl.getUniformLocation(p, name), at_ = { eye: u("eye"), size: u("size"), lit: u("lit"), gap: u("gap"), tall: u("tall"), cell: u("cell"), high: u("high"), fade: u("fade"), heart: u("heart"), grown: u("grown"), ring: u("ring"), edge: u("edge"), now: u("now"), flash: u("flash"), swell: u("swell") };
  return (w, h) => {
    gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(at_.eye, eye.x, eye.y); gl.uniform2f(at_.size, eye.w, eye.w * h / w);
    gl.uniform1f(at_.lit, pointed ?? -1); gl.uniform1f(at_.gap, Math.min(4, eye.w / w * .35)); gl.uniform1f(at_.tall, 126);
    gl.uniform3fv(at_.cell, rgb("--cell")); gl.uniform3fv(at_.high, rgb("--soft")); gl.uniform1f(at_.fade, .55 + .45 * Math.min(1, eye.w / 40000));
    gl.uniform2f(at_.heart, heart[0], heart[1]); gl.uniform1f(at_.grown, grown); gl.uniform1f(at_.ring, ring); gl.uniform3fv(at_.edge, rgb("--chip"));
    gl.uniform1f(at_.now, show.on ? work.follow() : -1); gl.uniform3fv(at_.flash, rgb("--ink")); gl.uniform1f(at_.swell, 2 * eye.w / w);      // two pixels, or a cell of the whole chip would hardly be seen
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, chip.cells);
  };
}

/** The cells and wires an edge runs through, in order: [cell, first wire, wires] or [cell, ...] pieces with their time in ps. */
function way(pin, line, tap) {
  const l = chip.lines.find(l => l.pin === pin && l.line === line), pieces = l.into.map(p => [p]), d = chip.step[state.corner];
  for (let k = 0; k < tap; k++) { const [a, b, f1, n1, f2, n2] = l.steps[k]; pieces.push([[a, f1, n1], [b, f2, n2]]); }
  const done = pieces.length;
  for (const p of [...l.taps[tap], ...l.tail]) pieces.push([p]);
  return { pieces, line: l, done, step: d };
}

let pointed = null, path = null, runs = [];                // runs: the edges on the time axis below, each with its way through the layout
function drawDie() {
  if (!chip) return;
  const under = $("die"), over = $("way"), [w, h, d] = fit(over), pen = over.getContext("2d");
  if (paint) { fit(under); paint(under.width, under.height); }
  const s = w / eye.w, X = x => (x - eye.x) * s + w / 2, Y = y => h / 2 - (y - eye.y) * s;
  pen.setTransform(d, 0, 0, d, 0, 0); pen.clearRect(0, 0, w, h);
  const ink = css("--ink"), soft = css("--soft"), blue = css("--chip"), groove = css("--groove");
  pen.strokeStyle = groove; pen.lineWidth = 1; pen.strokeRect(X(0), Y(chip.size[1]), chip.size[0] * s, chip.size[1] * s);
  const cell = i => pen.fillRect(X(chip.x[i]), Y(chip.y[i] + 126), Math.max(chip.w[i] * 16 * s, 1), Math.max(126 * s, 1));
  if (!paint) { pen.fillStyle = groove; for (let i = 0; i < chip.cells; i++) cell(i); }
  pen.font = "15px Barlow, sans-serif"; pen.textBaseline = "middle"; pen.textAlign = "center";
  for (const m of chip.macros) {
    const [mw, mh] = m.box; pen.fillStyle = groove; pen.globalAlpha = pointed === 8 ? .9 : .45; pen.fillRect(X(m.x), Y(m.y + mh), mw * s, mh * s); pen.globalAlpha = 1;
    pen.fillStyle = soft; if (mw * s > 80) pen.fillText("memory", X(m.x + mw / 2), Y(m.y + mh / 2));
  }
  pen.fillStyle = soft;
  for (let p = 0; p < 8; p++) {
    const [x, y] = chip.pins[`uio_out[${p}]`]; pen.fillStyle = state.whole || p === state.pin ? blue : soft; pen.fillRect(X(x) - 2, Y(y) - 1, 4, 7);
  }
  if (!path || show.intro) return;
  const wires = ([i, first, n]) => { for (let k = 5 * first; k < 5 * (first + n); k += 5) { pen.moveTo(X(chip.wire[k + 1]), Y(chip.wire[k + 2])); pen.lineTo(X(chip.wire[k + 3]), Y(chip.wire[k + 4])); } };
  const near = eye.w < 20000, thick = Math.max(near ? 2.2 : 1.6, 7 * s), moving = show.on;
  const mid = p => [X(chip.x[p[0]] + chip.w[p[0]] * 8), Y(chip.y[p[0]] + 63)];
  const draw = (pieces, alpha, wide) => { if (!pieces.length || alpha <= 0) return; pen.globalAlpha = alpha; pen.lineWidth = wide; pen.beginPath();
    for (const piece of pieces) for (const p of piece) { cell(p[0]); wires(p); } pen.stroke(); };
  pen.lineCap = "round"; pen.strokeStyle = blue; pen.fillStyle = blue;

  // the delay lines in use: all of them faintly, then the part that an edge has run through
  for (const l of new Set(runs.map(r => r.line))) draw(l.steps.map(([a, b, f1, n1, f2, n2]) => [[a, f1, n1], [b, f2, n2]]), moving ? .16 : .2, thick * .8);
  const marks = [];
  for (const run of moving ? runs : runs.filter(r => !r.second)) {
    const u = moving ? (show.t - run.launch) / Math.max(run.land - run.launch, .02) : 1, n = run.pieces.length;
    if (u < 0) continue;
    const upto = Math.min(u, 1) * n, gone = moving ? Math.max(0, (show.t - run.land - .3) / .3) : 0;
    draw(run.pieces.slice(0, Math.ceil(upto)), 1 - gone, thick);
    const last = run.pieces[run.done - 1][0][0];
    if (u >= 1) { if (gone < 1) marks.push([run.pieces[0][0][0], "in", 1 - gone], [last, `step ${run.done - 1}`, 1 - gone]); continue; }
    // the edge itself, between two cells
    const at = Math.min(Math.floor(upto), n - 1), [ax, ay] = mid(run.pieces[at][0]), [bx, by] = mid(run.pieces[Math.min(at + 1, n - 1)][0]), f = upto - at;
    const x = ax + (bx - ax) * f, y = ay + (by - ay) * f, size = near ? 46 : state.whole ? 15 : 30, glow = pen.createRadialGradient(x, y, 0, x, y, size), mark = css("--mark");
    draw(run.pieces.slice(Math.max(0, at - 5), at + 1), .55, thick * 2.4);
    glow.addColorStop(0, mark); glow.addColorStop(.3, mark.replace("rgb(", "rgba(").replace(")", ", .55)")); glow.addColorStop(1, mark.replace("rgb(", "rgba(").replace(")", ", 0)"));
    pen.globalAlpha = 1; pen.fillStyle = glow; pen.beginPath(); pen.arc(x, y, size, 0, 7); pen.fill(); pen.fillStyle = blue;
    if (near) marks.push([run.pieces[at][0][0], at < run.done ? `step ${at}` : "to the pin", 1]);
  }
  if (moving) for (const run of runs) {                   // the pin changes
    const since = show.t - run.land, [px, py] = chip.pins[`uio_out[${run.pin}]`];
    if (since < 0 || since > .4) continue;
    pen.globalAlpha = 1 - since / .4; pen.lineWidth = 3; pen.beginPath(); pen.arc(X(px), Math.max(Y(py), 8), 4 + since * 110, 0, 7); pen.stroke();
  }
  pen.globalAlpha = 1;
  if (near) for (const [i, text, alpha] of marks) {
    const x = X(chip.x[i] + chip.w[i] * 8), y = Y(chip.y[i] + 126) - 13, tw = pen.measureText(text).width / 2 + 6;
    pen.fillStyle = css("--steel"); pen.globalAlpha = .86 * alpha; pen.fillRect(x - tw, y - 11, 2 * tw, 21); pen.globalAlpha = alpha; pen.fillStyle = ink; pen.fillText(text, x, y);
  }
  pen.globalAlpha = 1;
}

/** The two edges a program would send here, a clock apart: they take the pin's two delay lines in turn. For the whole chip,
    every pin sends them, each an eighth of a clock after its neighbour. */
function compose() {
  runs = []; path = null;
  if (!chip) return;
  for (const pin of state.whole ? [0, 1, 2, 3, 4, 5, 6, 7] : [state.pin]) {
    const frac = state.whole ? state.frac + 32 * pin & 255 : state.frac, { fall, tap } = place(frac);
    for (const second of [0, 1]) runs.push({ pin, second, launch: second + (fall ? .5 : 0), land: second + frac / 256, ...way(pin, state.line ^ second, tap) });
  }
  path = runs[0];
}

function bounds(pin) {
  const at = chip.lines.filter(l => l.pin === pin).flatMap(l => l.steps.flatMap(s => [s[0], s[1]])), xs = at.map(i => chip.x[i]), ys = at.map(i => chip.y[i]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}
function aim() {
  const over = $("way"), ratio = over.clientHeight / over.clientWidth;
  if (state.whole) return { x: chip.size[0] / 2, y: chip.size[1] / 2, w: Math.max(chip.size[0] * 1.03, chip.size[1] * 1.06 / ratio) };
  const [x0, y0, x1, y1] = bounds(state.pin);
  return { x: (x0 + x1) / 2, y: (y0 + y1) / 2 + 60, w: Math.max((x1 - x0) * 1.15, (y1 - y0 + 126) * 1.22 / ratio) };
}
/** Everything that moves up here. t is the time on the axis below, in clocks: 33 ns take seven seconds, 200 million times
    slower than on the chip. */
const show = { t: 0, on: false, paused: still.matches, held: false, seen: true, intro: !still.matches, flight: null, grow: null, last: 0, ticking: false };
const wake = () => { if (!show.ticking) { show.ticking = true; show.last = performance.now(); requestAnimationFrame(tick); } };
function tick(now) {
  const dt = Math.min(Math.max(now - show.last, 0), 50) / 1000; show.last = now;
  if (show.flight) {
    const { from, to, start, time } = show.flight, t = Math.min(Math.max(now - start, 0) / time, 1), e = t < .5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2;
    eye.w = from.w * (to.w / from.w) ** e;               // equal zoom in equal time; the middle follows the zoom
    const k = Math.abs(to.w - from.w) < 1 ? e : (eye.w - from.w) / (to.w - from.w);
    eye.x = from.x + (to.x - from.x) * k; eye.y = from.y + (to.y - from.y) * k;
    if (t === 1) show.flight = null;
  }
  if (show.grow !== null) { grown = (now - show.grow) / 1300; if (grown > 1.6) { grown = 2; show.grow = null; } }
  if (show.on) {
    show.t += dt * .29; if (show.t > RIGHT + .12) { show.t = LEFT; work.next(); }
    const landed = runs.filter(r => show.t >= r.land && show.t < r.land + 1).at(-1);
    ring = -1;
    if (landed) { const [x, y] = chip.pins[`uio_out[${landed.pin}]`]; heart = [x, y]; ring = (show.t - landed.land) * 30000; }
  }
  drawDie(); drawScale();
  if (show.flight || show.grow !== null || show.on && show.seen) requestAnimationFrame(tick); else show.ticking = false;
}
function fly(slowly) {
  if (!chip) return;                                      // it will start in the right place
  const to = aim();
  if (still.matches || !slowly) { show.flight = null; Object.assign(eye, to); return drawDie(); }
  show.flight = { from: { ...eye }, to, start: performance.now(), time: 1500 }; wake();
}
function rest() { show.on = false; show.intro = false; ring = -1; drawDie(); drawScale(); }      // the whole way at once, for as long as the scale is in use
function send() {                                         // from the clock edge on
  $("move").textContent = show.paused ? "Play" : "Pause";
  if (show.intro && !show.paused && !show.held && show.flight) return void setTimeout(send, 200);
  show.intro = false;
  if (show.paused || show.held || !chip) return rest();
  show.t = runs[0].launch - .06; show.on = true; wake();
}
{
  const root = document.documentElement.style, dark = () => root.colorScheme === "dark", label = () => { $("shade").textContent = dark() ? "Light" : "Dark"; };
  label();
  $("shade").addEventListener("click", () => {
    root.colorScheme = dark() ? "light" : "dark"; label(); dispatchEvent(new Event("theme"));
    try { localStorage.shade = root.colorScheme; } catch { /* the choice then lasts as long as the page */ }
  });
}
$("move").addEventListener("click", () => { show.paused = !show.paused; send(); });
new IntersectionObserver(seen => { show.seen = seen.at(-1).isIntersecting; if (show.seen && show.on) wake(); }).observe($("way"));

// -- the scale: sixteenths of a clock, and a sliding scale whose sixteen divisions are as long as fifteen of them
function drawScale() {
  const c = $("scale"), [w, h, d] = fit(c), pen = c.getContext("2d"), X = t => (t - LEFT) / (RIGHT - LEFT) * w;
  pen.setTransform(d, 0, 0, d, 0, 0); pen.clearRect(0, 0, w, h);
  const ink = css("--ink"), soft = css("--soft"), blue = css("--chip"), groove = css("--groove"), t = state.frac / 256, narrow = w < 700;
  const clockY = 34, edgeY = 76, ruler = 118;
  pen.font = "15px Barlow, sans-serif"; pen.textBaseline = "middle"; pen.textAlign = "left"; pen.lineWidth = 1;
  pen.strokeStyle = groove; pen.beginPath();
  for (const v of [0, .5, 1, 1.5, 2]) { pen.moveTo(X(v), 8); pen.lineTo(X(v), ruler); }
  pen.stroke();
  const square = (y, at, colour, wide) => { pen.strokeStyle = colour; pen.lineWidth = wide; pen.beginPath(); pen.moveTo(0, y); let level = 0;
    for (const v of at) { pen.lineTo(X(v), y - level * 24); level ^= 1; pen.lineTo(X(v), y - level * 24); } pen.lineTo(w, y - level * 24); pen.stroke(); };
  square(clockY, [0, .5, 1, 1.5, 2], soft, 1.5);
  if (show.on) {                                          // what has happened is drawn in full, what is still to come faintly
    pen.globalAlpha = .22; square(edgeY, [t, t + 1], blue, 3); pen.globalAlpha = 1;
    pen.save(); pen.beginPath(); pen.rect(0, 0, X(show.t), h); pen.clip(); square(edgeY, [t, t + 1], blue, 3); pen.restore();
    const mark = css("--mark"); pen.strokeStyle = mark; pen.lineWidth = 1.5; pen.beginPath(); pen.moveTo(X(show.t), 4); pen.lineTo(X(show.t), ruler); pen.stroke();
    for (const r of runs) if (r.pin === state.pin && show.t > r.launch && show.t < r.land + .3) {      // from the clock edge to the pin
      const end = X(Math.min(show.t, r.land)); pen.globalAlpha = show.t < r.land ? 1 : 1 - (show.t - r.land) / .3; pen.lineWidth = 3; pen.beginPath(); pen.moveTo(X(r.launch), 44); pen.lineTo(end, 44); pen.stroke();
      pen.fillStyle = mark; pen.beginPath(); pen.arc(end, 44, 5, 0, 7); pen.fill(); pen.globalAlpha = 1;
    }
  } else square(edgeY, [t, t + 1], blue, 3);
  pen.fillStyle = soft; pen.fillText("clock", X(.5) + 8, clockY - 12); pen.fillStyle = blue; pen.fillText(`pin ${state.pin}`, X(t) + 10, edgeY - 12);

  // main scale
  pen.strokeStyle = ink; pen.fillStyle = ink; pen.lineWidth = 1; pen.textAlign = "center"; pen.beginPath(); pen.moveTo(0, ruler + .5); pen.lineTo(w, ruler + .5);
  for (let i = -1; i <= 32; i++) { const x = X(i / 16); pen.moveTo(x, ruler); pen.lineTo(x, ruler - (i % 16 === 0 ? 24 : i % 4 === 0 ? 17 : 10)); }
  pen.stroke();
  // sliding scale
  const hit = state.frac % 16, x0 = X(t), x1 = X(t + 15 / 16);
  pen.fillStyle = css("--plate"); pen.strokeStyle = groove; pen.beginPath(); pen.rect(x0 - 14, ruler + 1, x1 - x0 + 28, 46); pen.fill(); pen.stroke();
  for (let i = 0; i <= 16; i++) {
    const x = X(t + i * 15 / 256), on = i === hit; pen.strokeStyle = on ? blue : ink; pen.lineWidth = on ? 3 : 1; pen.beginPath();
    pen.moveTo(x, on ? ruler - 24 : ruler + 1); pen.lineTo(x, ruler + (i % 4 === 0 ? 17 : 11)); pen.stroke();
    if (on || (i % 4 === 0 && Math.abs(i - hit) > (narrow ? 3 : 1))) { pen.fillStyle = on ? blue : soft; pen.fillText(String(i), x, ruler + 31); }
  }
  pen.fillStyle = ink; pen.lineWidth = 1; pen.strokeStyle = blue; pen.setLineDash([2, 3]); pen.beginPath(); pen.moveTo(X(t) + .5, edgeY); pen.lineTo(X(t) + .5, ruler); pen.stroke(); pen.setLineDash([]);
  pen.fillStyle = soft; const ns = narrow ? [0, 1, 2] : [0, .5, 1, 1.5, 2];
  for (const v of ns) pen.fillText(`${(v * CLOCK_NS).toFixed(v ? 2 : 0)} ns`, Math.min(Math.max(X(v), 24), w - 30), h - 12);
}

const number = (v, n) => v.toFixed(n);
function set(frac, quiet) {
  state.frac = Math.min(Math.max(Math.round(frac), 0), 255);
  const ns = state.frac / 256 * CLOCK_NS, main = state.frac >> 4, fine = state.frac & 15;
  $("time").textContent = number(ns, 2);
  $("reading").textContent = `${main} sixteenths and ${fine} sixteenths of one: ${state.frac}/256 of a clock.`;
  const scale = $("scale"); scale.setAttribute("aria-valuenow", state.frac); scale.setAttribute("aria-valuetext", `${number(ns, 2)} nanoseconds after the clock`);
  if (chip) {
    const { fall, tap } = place(state.frac), step = chip.step[state.corner];
    compose();
    $("how").textContent = `On ${CORNERS[state.corner]}, the ${fall ? "falling" : "rising"} clock edge starts it, then ${tap === 1 ? "1 step" : `${tap} steps`} of ${number(step * 1000, 0)} ps delay it. The next edge takes the pin's other line, so that this one has time to settle.`;
    if (!quiet) { rest(); clearTimeout(set.later); if (!show.held) set.later = setTimeout(send, 900); }
  }
  drawScale();
}
{
  const scale = $("scale"); let grip = null;
  const at = e => { const b = scale.getBoundingClientRect(); return (LEFT + (e.clientX - b.left) / b.width * (RIGHT - LEFT)) * 256; };
  scale.addEventListener("pointerdown", e => {
    const t = at(e), on = t > state.frac - 12 && t < state.frac + 256;      // on the slide: hold it there; beside it: bring it here
    grip = on ? t - state.frac : 0; scale.setPointerCapture(e.pointerId); show.held = true; set(t - grip);
  });
  scale.addEventListener("pointermove", e => { if (grip !== null) set(at(e) - grip); });
  const drop = () => { if (grip !== null) { grip = null; show.held = false; clearTimeout(set.later); send(); } };
  scale.addEventListener("pointerup", drop); scale.addEventListener("pointercancel", drop);
  scale.addEventListener("keydown", e => {
    const by = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -16, PageUp: 16, Home: -256, End: 256 }[e.key];
    if (by) { e.preventDefault(); set(state.frac + by); }
  });
}
function choice(id, act) {
  $(id).addEventListener("change", e => act(e.target.value));
}
choice("pins", v => { state.whole = v === "all"; if (!state.whole) state.pin = +v; set(state.frac); fly(true); });
choice("corners", v => { state.corner = v; if (work.info) work.load(v); set(state.frac); });

// -- naming the blocks
const SAYS = {
  "threads": "Four programs take turns here, each with its own registers.", "storage": "Registers and queues of the four programs.",
  "pin stage": "Holds each pin's next moves until their time has come.", "edge placers": "Turn a fraction of a clock into a delay step.",
  "delay lines": "Sixteen lines of 63 steps, two for each pin.", "receivers": "Take in and send out whole words, with clock recovery.",
  "edge timers": "Four longer lines that time arriving edges.", "host port": "Where the host computer loads programs and exchanges words.",
  "memories": "Programs, 512 words of 32 bits, and data, 256 words.", "clock tree": "Brings the clock to every register at the same moment." };
const lookAt = e => {
  if (!chip) return;
  const over = $("way"), s = eye.w / over.clientWidth, x = eye.x + (e.offsetX - over.clientWidth / 2) * s, y = eye.y - (e.offsetY - over.clientHeight / 2) * s;
  let best = null, dist = Math.max(200, 9 * s) ** 2;
  if (chip.macros.some(m => x > m.x && x < m.x + m.box[0] && y > m.y && y < m.y + m.box[1])) best = 8;
  else for (let i = 0; i < chip.cells; i++) { const dx = chip.x[i] + chip.w[i] * 8 - x, dy = chip.y[i] + 63 - y, r = dx * dx + dy * dy; if (r < dist) { dist = r; best = chip.block[i]; } }
  if (best !== pointed) { pointed = best; name(); drawDie(); }
};
$("way").addEventListener("pointermove", lookAt); $("way").addEventListener("pointerdown", lookAt);
$("way").addEventListener("pointerleave", e => { if (e.pointerType === "touch") return; pointed = null; name(); drawDie(); });      // a tap stays until the next one
function name() {
  const b = pointed === null ? null : chip.blocks[pointed];
  const place = `The pins are at the top left, so the parts that place edges sit beside them, and the threads are in the middle. ${matchMedia("(pointer: coarse)").matches ? "Tap" : "Point at"} the layout to see what each part does.`, count = work.raw[state.corner] && show.on ? work.info.cells[state.corner][Math.max(0, Math.floor(work.clock + show.t))] : 0;
  $("block").textContent = b ? `${b[0].toUpperCase() + b.slice(1)}. ${SAYS[b]}` : count
    ? `Meanwhile the chip runs four protocols: ${count.toLocaleString("en")} of its ${(chip.cells - chip.macros.length).toLocaleString("en")} cells switch in this clock, each when it flashes. ${place}` : place;
}

// ---------------------------------------------------------------- the codec's map
const map = { mhz: [], rows: new Map(), at: [8, 0], seen: new Map(), count: 0, total: 0 };      // seen: the trials uncovered so far, by clock rate
async function loadMap() {
  const text = await (await fetch(new URL("codec.csv", base))).text(), behind = Number(text.match(/behind the clock pin, ns: (\S+)/)?.[1] ?? 0);
  for (const line of text.split("\n")) {
    const [f, s, n] = line.split(",").map(Number); if (!line || !Number.isFinite(f)) continue;
    if (!map.rows.has(f)) { map.rows.set(f, []); map.mhz.push(f); } map.rows.get(f).push([s + behind, n]); map.total++;
  }
  map.mhz.sort((a, b) => a - b); for (const [f, all] of map.rows) map.seen.set(f, new Uint8Array(all.length));
  uncover(8, 20); judge(8, 20);
}
const SPAN = 104, room = w => ({ l: w < 600 ? 44 : 74, r: 8, t: 8, b: 48 });
function drawMap() {
  if (!map.mhz.length) return;
  const c = $("map"), [w, h, d] = fit(c), pen = c.getContext("2d"), m = room(w), X = s => m.l + (s + SPAN) / (2 * SPAN) * (w - m.l - m.r), row = (h - m.t - m.b) / map.mhz.length;
  pen.setTransform(d, 0, 0, d, 0, 0); pen.clearRect(0, 0, w, h);
  const ink = css("--ink"), soft = css("--soft"), blue = css("--chip"), groove = css("--groove"), mark = css("--mark");
  map.mhz.forEach((f, k) => {
    const y = m.t + k * row, all = map.rows.get(f), half = 500 / f;
    pen.fillStyle = groove; pen.globalAlpha = .35; pen.fillRect(X(-half), y, X(half) - X(-half), row - 1.5); pen.globalAlpha = 1;
    const step = (all[1][0] - all[0][0]) / 2;
    for (let i = 0; i < all.length; i++) {                // neighbours with the same result in one bar
      const seen = map.seen.get(f); if (!seen[i]) continue;
      const from = i, n = all[i][1]; while (i + 1 < all.length && seen[i + 1] && (all[i + 1][1] === 4) === (n === 4) && !all[i + 1][1] === !n) i++;
      if (!n) { pen.fillStyle = soft; pen.globalAlpha = .55; pen.fillRect(X(all[from][0] - step), y + row / 2 - 1.5, X(all[i][0] + step) - X(all[from][0] - step), 1.5); pen.globalAlpha = 1; }
      else { pen.fillStyle = n === 4 ? blue : mark; pen.fillRect(X(all[from][0] - step), y, X(all[i][0] + step) - X(all[from][0] - step), row - 1.5); }
    }
  });
  pen.font = "15px Barlow, sans-serif"; pen.fillStyle = soft; pen.textBaseline = "middle"; pen.textAlign = "right";
  map.mhz.forEach((f, k) => { if (Number.isInteger(f)) pen.fillText(w < 600 ? String(f) : `${f} MHz`, m.l - 10, m.t + (k + .5) * row); });
  pen.textAlign = "center";
  for (let s = -100; s <= 100; s += w < 600 ? 50 : 25) pen.fillText(s > 0 ? `+${s}` : s < 0 ? `−${-s}` : "0", X(s), h - m.b + 16);
  pen.fillText("data shifted by, ns", X(0), h - 10);
  const [f, s] = map.at, k = map.mhz.indexOf(f), y = m.t + (k + .5) * row; pen.strokeStyle = ink; pen.lineWidth = 1.5;
  pen.beginPath(); pen.moveTo(X(s), m.t); pen.lineTo(X(s), h - m.b + 4); pen.stroke(); pen.beginPath(); pen.arc(X(s), y, 6, 0, 7); pen.fillStyle = css("--plate"); pen.fill(); pen.stroke();
}
function drawBit() {                                      // the clock and the data at the point that is looked at
  if (!map.mhz.length) return;
  const c = $("bit"), [w, h, d] = fit(c), pen = c.getContext("2d"), [f, s] = map.at, half = 500 / f, X = t => w / 2 + t / 210 * w;
  pen.setTransform(d, 0, 0, d, 0, 0); pen.clearRect(0, 0, w, h);
  const soft = css("--soft"), blue = css("--chip"), groove = css("--groove"), ok = map.verdict === 4;
  pen.font = "15px Barlow, sans-serif"; pen.textBaseline = "middle";
  pen.lineWidth = 2; pen.strokeStyle = soft; pen.beginPath(); pen.moveTo(0, 0);
  const lo = 52, hi = 22; let first = true;
  for (let k = -12; k <= 12; k++) { const x = X(k * half); const a = k & 1 ? hi : lo, b = k & 1 ? lo : hi; if (first) { pen.moveTo(x, a); first = false; } else pen.lineTo(x, a); pen.lineTo(x, b); }
  pen.stroke();
  pen.strokeStyle = groove; pen.lineWidth = 1; pen.setLineDash([3, 3]); pen.beginPath(); pen.moveTo(X(0), 8); pen.lineTo(X(0), h - 8); pen.stroke(); pen.setLineDash([]);
  const dl = 116, dh = 84; pen.lineWidth = 2.5;
  for (let k = -5; k <= 5; k++) {                        // bit k is on the wire from its falling edge, shifted by s, for one period
    const a = X((2 * k - 1) * half + s), b = X((2 * k + 1) * half + s), sl = 4; pen.strokeStyle = k === 0 ? (ok ? blue : css("--mark")) : groove; pen.globalAlpha = 1;
    pen.beginPath(); pen.moveTo(a, (dl + dh) / 2); pen.lineTo(a + sl, dh); pen.lineTo(b - sl, dh); pen.lineTo(b, (dl + dh) / 2); pen.lineTo(b - sl, dl); pen.lineTo(a + sl, dl); pen.closePath();
    if (k === 0) { pen.fillStyle = pen.strokeStyle; pen.globalAlpha = .16; pen.fill(); pen.globalAlpha = 1; }
    pen.stroke();
  }
  pen.fillStyle = soft; pen.textAlign = "left"; pen.fillText("clock", 4, 10); pen.fillText("data", 4, 132); pen.textAlign = "center"; pen.fillText("the codec looks here", X(0), h - 10);
}
/** Shows the trials around a point: two rows and 5 ns to every side. */
function uncover(f, s, rows = 2, ns = 5) {
  const k = map.mhz.indexOf(f);
  for (let r = Math.max(0, k - rows); r <= Math.min(map.mhz.length - 1, k + rows); r++) {
    const all = map.rows.get(map.mhz[r]), seen = map.seen.get(map.mhz[r]), reach = ns * Math.sqrt(1 - ((r - k) / (rows + 1)) ** 2);
    all.forEach(([x], i) => { if (!seen[i] && Math.abs(x - s) <= reach) { seen[i] = 1; map.count++; } });
  }
  $("count").textContent = map.count === map.total ? `All ${map.total.toLocaleString("en")} trials` : `${map.count.toLocaleString("en")} of ${map.total.toLocaleString("en")} trials`;
  $("runall").disabled = map.count === map.total;
}
function sweep() {
  const start = performance.now(), time = still.matches ? 1 : 2600, rows = map.mhz;
  const frame = now => {
    const t = Math.min(Math.max(now - start, 0) / time, 1);
    rows.forEach((f, k) => { const all = map.rows.get(f), seen = map.seen.get(f), upto = Math.min(1, Math.max(0, t * 1.6 - .6 * k / rows.length)) * all.length; for (let i = 0; i < upto; i++) if (!seen[i]) { seen[i] = 1; map.count++; } });
    uncover(map.at[0], map.at[1], 0, 0); drawMap(); if (t < 1) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}
$("runall").addEventListener("click", sweep);
function judge(f, s) {
  const all = map.rows.get(f), best = all.reduce((a, b) => Math.abs(b[0] - s) < Math.abs(a[0] - s) ? b : a), half = 500 / f; map.at = [f, best[0]]; map.verdict = best[1];
  const before = half - best[0], after = half + best[0], say = v => `${Math.abs(v).toFixed(1)} ns`;
  $("verdict").textContent = map.verdict === 4 ? "Read correctly, 4 times of 4." : map.verdict ? `Read correctly ${map.verdict} times of 4.` : "Misread every time.";
  $("verdict").classList.toggle("bad", map.verdict !== 4);
  $("why").textContent = `${f} MHz. The bit arrives ${say(before)} ${before < 0 ? "after" : "before"} the clock edge and ${after < 0 ? `is gone ${say(after)} before it` : `stays for ${say(after)} after it`}.`;
  drawMap(); drawBit();
}
{
  const c = $("map");
  const look = e => { if (!map.mhz.length) return; const w = c.clientWidth, h = c.clientHeight, m = room(w); const k = Math.floor((e.offsetY - m.t) / ((h - m.t - m.b) / map.mhz.length));
    const f = map.mhz[Math.min(Math.max(k, 0), map.mhz.length - 1)], s = (e.offsetX - m.l) / (w - m.l - m.r) * 2 * SPAN - SPAN; uncover(f, s); judge(f, s); };
  c.addEventListener("pointermove", look); c.addEventListener("pointerdown", look);
  c.addEventListener("keydown", e => {
    if (!map.mhz.length) return;
    const [f, s] = map.at, k = map.mhz.indexOf(f), all = map.rows.get(f), i = all.findIndex(a => a[0] === s), go = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] }[e.key];
    if (!go) return; e.preventDefault();
    const nf = map.mhz[Math.min(Math.max(k + go[0], 0), map.mhz.length - 1)]; const ns = go[0] ? s : all[Math.min(Math.max(i + go[1], 0), all.length - 1)][0]; uncover(nf, ns); judge(nf, ns);
  });
}

// ---------------------------------------------------------------- start
const redraw = () => { drawScale(); if (chip) { Object.assign(eye, aim()); show.flight = null; drawDie(); } drawMap(); drawBit(); };
new ResizeObserver(redraw).observe(document.querySelector("main"));
addEventListener("theme", redraw);
document.fonts.ready.then(redraw);
set(state.frac); loadMap();
Promise.all([fetch(new URL("data/chip.json", base)).then(r => r.json()), fetch(new URL("data/chip.bin", base)).then(r => r.arrayBuffer())]).then(([info, raw]) => {
  chip = unpack(info, raw); work.when = new Uint8Array(2 * chip.cells);
  if (gl) try { paint = prepare(); } catch (e) { console.warn("drawing without WebGL:", e.message); }
  const whole = state.whole; state.whole = true; Object.assign(eye, aim()); state.whole = whole; set(state.frac, true); name();
  if (still.matches) { grown = 2; fly(); return send(); }
  show.grow = performance.now(); wake(); setTimeout(() => { fly(true); setTimeout(send, 1100); }, 1300);
  return fetch(new URL("data/switching.json", base)).then(r => r.json()).then(info => { work.info = info; return work.load(state.corner); })
    .catch(e => console.warn("without the switching:", e.message));
}).catch(e => { $("how").textContent = `The layout did not load: ${e.message}`; });
}
