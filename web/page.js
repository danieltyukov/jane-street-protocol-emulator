// SPDX-License-Identifier: Apache-2.0
// The edge on the scale and its way through the layout, and the codec's map.
"use strict";
{
const $ = id => document.getElementById(id), CLOCK_NS = 1000 / 60;
const still = matchMedia("(prefers-reduced-motion: reduce)");
const css = name => {                                   // light-dark() has to be resolved by the browser
  const probe = css.probe || (css.probe = document.body.appendChild(document.createElement("i")));
  probe.style.cssText = `position:absolute;color:var(${name})`;
  return getComputedStyle(probe).color;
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
let paint = null;
const eye = { x: 28736, y: 11844, w: 60000 };            // middle and width of what is seen, in units of the layout file
let flight = 0;

function prepare() {
  const shader = (type, text) => { const s = gl.createShader(type); gl.shaderSource(s, text); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  const p = gl.createProgram();
  gl.attachShader(p, shader(gl.VERTEX_SHADER, `#version 300 es
    in vec2 corner; in vec2 at; in float wide; in float block; uniform vec2 eye, size; uniform float lit, gap, tall; out float on, kind;
    void main() { vec2 box = vec2(wide * 16.0, tall); vec2 p = at + mix(vec2(gap), box - gap, corner);
      gl_Position = vec4((p - eye) / size * 2.0, 0, 1); on = abs(block - lit) < .5 ? 1.0 : 0.0; kind = block; }`));
  gl.attachShader(p, shader(gl.FRAGMENT_SHADER, `#version 300 es
    precision mediump float; in float on, kind; uniform vec3 cell, high; uniform float fade; out vec4 c;
    void main() { float a = mix(.34 + .07 * mod(kind * 3.0, 5.0), .95, on); a *= fade; c = vec4(mix(cell, high, on) * a, a); }`));
  gl.linkProgram(p); gl.useProgram(p);
  const at = name => gl.getAttribLocation(p, name), data = (values, name, size, type, each) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, values, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(at(name)); gl.vertexAttribPointer(at(name), size, type, false, 0, 0); gl.vertexAttribDivisor(at(name), each); };
  const places = new Float32Array(2 * chip.cells);
  for (let i = 0; i < chip.cells; i++) { places[2 * i] = chip.x[i]; places[2 * i + 1] = chip.y[i]; }
  data(new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), "corner", 2, gl.FLOAT, 0);
  data(places, "at", 2, gl.FLOAT, 1); data(chip.w, "wide", 1, gl.UNSIGNED_BYTE, 1); data(chip.block, "block", 1, gl.UNSIGNED_BYTE, 1);
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  const u = name => gl.getUniformLocation(p, name), at_ = { eye: u("eye"), size: u("size"), lit: u("lit"), gap: u("gap"), tall: u("tall"), cell: u("cell"), high: u("high"), fade: u("fade") };
  return (w, h) => {
    gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(at_.eye, eye.x, eye.y); gl.uniform2f(at_.size, eye.w, eye.w * h / w);
    gl.uniform1f(at_.lit, pointed ?? -1); gl.uniform1f(at_.gap, Math.min(4, eye.w / w * .35)); gl.uniform1f(at_.tall, 126);
    gl.uniform3fv(at_.cell, rgb("--cell")); gl.uniform3fv(at_.high, rgb("--soft")); gl.uniform1f(at_.fade, .55 + .45 * Math.min(1, eye.w / 40000));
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

let pointed = null, pulse = null, path = null;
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
    const [x, y] = chip.pins[`uio_out[${p}]`]; pen.fillStyle = p === state.pin ? blue : soft; pen.fillRect(X(x) - 2, Y(y) - 1, 4, 7);
  }
  if (!path) return;

  // the line that is used: all of it faintly, then the part the edge runs through
  const wires = ([i, first, n]) => { for (let k = 5 * first; k < 5 * (first + n); k += 5) { pen.moveTo(X(chip.wire[k + 1]), Y(chip.wire[k + 2])); pen.lineTo(X(chip.wire[k + 3]), Y(chip.wire[k + 4])); } };
  const near = eye.w < 20000, thick = Math.max(near ? 2.2 : 1.6, 7 * s);
  pen.lineCap = "round"; pen.strokeStyle = blue; pen.fillStyle = blue;
  pen.globalAlpha = .2; pen.lineWidth = thick * .8; pen.beginPath();
  for (const [a, b, f1, n1, f2, n2] of path.line.steps) { cell(a); cell(b); wires([a, f1, n1]); wires([b, f2, n2]); }
  pen.stroke();
  const upto = pulse === null ? path.pieces.length : pulse * path.pieces.length;
  pen.globalAlpha = 1; pen.lineWidth = thick; pen.beginPath();
  path.pieces.forEach((piece, i) => { if (i < upto) for (const p of piece) { cell(p[0]); wires(p); } });
  pen.stroke();
  if (pulse !== null && pulse < 1) {                    // the edge itself
    const p = path.pieces[Math.min(Math.floor(upto), path.pieces.length - 1)][0]; pen.fillStyle = css("--mark");
    pen.beginPath(); pen.arc(X(chip.x[p[0]] + chip.w[p[0]] * 8), Y(chip.y[p[0]] + 63), 6, 0, 7); pen.fill();
  }
  if (near) {
    const mark = (i, text) => { const x = X(chip.x[i] + chip.w[i] * 8), y = Y(chip.y[i] + 126) - 13, tw = pen.measureText(text).width / 2 + 6;
      pen.fillStyle = css("--steel"); pen.globalAlpha = .86; pen.fillRect(x - tw, y - 11, 2 * tw, 21); pen.globalAlpha = 1; pen.fillStyle = ink; pen.fillText(text, x, y); };
    const last = path.pieces[path.done - 1][0][0];
    mark(path.pieces[0][0][0], "in"); if (path.done > 1) mark(last, `step ${path.done - 1}`);
  }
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
function fly(slowly) {
  const to = aim(), from = { ...eye }, start = performance.now(), time = still.matches || !slowly ? 1 : 1500, id = ++flight;
  const frame = now => {
    if (id !== flight) return;
    const t = Math.min(Math.max(now - start, 0) / time, 1), e = t < .5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2;
    eye.w = from.w * (to.w / from.w) ** e;               // equal zoom in equal time; the middle follows the zoom
    const k = Math.abs(to.w - from.w) < 1 ? e : (eye.w - from.w) / (to.w - from.w);
    eye.x = from.x + (to.x - from.x) * k; eye.y = from.y + (to.y - from.y) * k;
    drawDie(); if (t < 1) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}
let running = 0;
function send() {                                         // the edge runs, about 200 million times slower than on the chip
  if (still.matches) { pulse = null; return drawDie(); }
  const id = ++running, start = performance.now(), time = 500 + 26 * path.pieces.length;
  const frame = now => {
    if (id !== running) return;
    pulse = Math.min(Math.max(now - start, 0) / time, 1); drawDie();   // a frame can carry a time before the start
    if (pulse < 1) requestAnimationFrame(frame); else pulse = null;
  };
  requestAnimationFrame(frame);
}

// -- the scale: sixteenths of a clock, and a sliding scale whose sixteen divisions are as long as fifteen of them
const LEFT = -.1, RIGHT = 2.06;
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
  square(clockY, [0, .5, 1, 1.5, 2], soft, 1.5); square(edgeY, [t], blue, 3);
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
    path = way(state.pin, state.line, tap);
    $("how").textContent = `On ${CORNERS[state.corner]}, the ${fall ? "falling" : "rising"} clock edge starts it, then ${tap === 1 ? "1 step" : `${tap} steps`} of ${number(step * 1000, 0)} ps delay it. Line ${state.line + 1} of 2: they take turns.`;
    if (!quiet) { running++; pulse = null; drawDie(); }
  }
  drawScale();
}
{
  const scale = $("scale"); let grip = null;
  const at = e => { const b = scale.getBoundingClientRect(); return (LEFT + (e.clientX - b.left) / b.width * (RIGHT - LEFT)) * 256; };
  scale.addEventListener("pointerdown", e => {
    const t = at(e), on = t > state.frac - 12 && t < state.frac + 256;      // on the slide: hold it there; beside it: bring it here
    grip = on ? t - state.frac : 0; scale.setPointerCapture(e.pointerId); state.line ^= 1; set(t - grip);
  });
  scale.addEventListener("pointermove", e => { if (grip !== null) set(at(e) - grip); });
  const drop = () => { if (grip !== null) { grip = null; if (path) send(); } };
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
choice("corners", v => { state.corner = v; set(state.frac); send(); });

// -- naming the blocks
const SAYS = {
  "threads": "Four programs take turns here, each with its own registers.", "storage": "Registers and queues of the four programs.",
  "pin stage": "Holds each pin's next moves until their time has come.", "edge placers": "Turn a fraction of a clock into a delay step.",
  "delay lines": "Sixteen lines of 63 steps, two for each pin.", "receivers": "Take in and send out whole words, with clock recovery.",
  "edge timers": "Four longer lines that time arriving edges.", "host port": "Where the host computer loads programs and exchanges words.",
  "memories": "Programs, 512 words of 32 bits, and data, 256 words.", "clock tree": "Brings the clock to every register at the same moment." };
$("way").addEventListener("pointermove", e => {
  if (!chip) return;
  const over = $("way"), s = eye.w / over.clientWidth, x = eye.x + (e.offsetX - over.clientWidth / 2) * s, y = eye.y - (e.offsetY - over.clientHeight / 2) * s;
  let best = null, dist = Math.max(200, 9 * s) ** 2;
  if (chip.macros.some(m => x > m.x && x < m.x + m.box[0] && y > m.y && y < m.y + m.box[1])) best = 8;
  else for (let i = 0; i < chip.cells; i++) { const dx = chip.x[i] + chip.w[i] * 8 - x, dy = chip.y[i] + 63 - y, r = dx * dx + dy * dy; if (r < dist) { dist = r; best = chip.block[i]; } }
  if (best !== pointed) { pointed = best; name(); drawDie(); }
});
$("way").addEventListener("pointerleave", () => { pointed = null; name(); drawDie(); });
function name() {
  const b = pointed === null ? null : chip.blocks[pointed];
  $("block").textContent = b ? `${b[0].toUpperCase() + b.slice(1)}. ${SAYS[b]}` : "Point at the layout to see what each part does.";
}

// ---------------------------------------------------------------- the codec's map
const map = { mhz: [], rows: new Map(), at: [8, 0], seen: new Map(), count: 0, total: 0 };      // seen: the trials uncovered so far, by clock rate
async function loadMap() {
  const text = await (await fetch(new URL("codec.csv", base))).text();
  for (const line of text.split("\n")) {
    const [f, s, n] = line.split(",").map(Number); if (!line || !Number.isFinite(f)) continue;
    if (!map.rows.has(f)) { map.rows.set(f, []); map.mhz.push(f); } map.rows.get(f).push([s, n]); map.total++;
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
const redraw = () => { drawScale(); if (chip) { Object.assign(eye, aim()); flight++; drawDie(); } drawMap(); drawBit(); };
new ResizeObserver(redraw).observe(document.querySelector("main"));
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", redraw);
document.fonts.ready.then(redraw);
set(state.frac); loadMap();
Promise.all([fetch(new URL("data/chip.json", base)).then(r => r.json()), fetch(new URL("data/chip.bin", base)).then(r => r.arrayBuffer())]).then(([info, raw]) => {
  chip = unpack(info, raw);
  if (gl) try { paint = prepare(); } catch (e) { console.warn("drawing without WebGL:", e.message); }
  state.whole = true; Object.assign(eye, aim()); set(state.frac, true); state.whole = false; name(); drawDie();
  setTimeout(() => { fly(true); setTimeout(send, still.matches ? 0 : 1500); }, still.matches ? 0 : 700);
}).catch(e => { $("how").textContent = `The layout did not load: ${e.message}`; });
}
