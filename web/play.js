// SPDX-License-Identifier: Apache-2.0
// The visitor against the chip, the dive into the layout, and the light strip.
"use strict";
{
const $ = id => document.getElementById(id);
const still = matchMedia("(prefers-reduced-motion: reduce)");
const css = name => {
  const probe = css.probe || (css.probe = document.querySelector(".night").appendChild(document.createElement("i")));
  probe.style.cssText = `position:absolute;color:var(${name})`;
  return getComputedStyle(probe).color;
};
const fit = canvas => {
  const w = canvas.clientWidth, h = canvas.clientHeight, d = Math.min(devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(w * d) || canvas.height !== Math.round(h * d)) { canvas.width = Math.round(w * d); canvas.height = Math.round(h * d); }
  return [w, h, d];
};

// ---------------------------------------------------------------- the visitor against the chip
const PERIOD = 1700, RANGE = 220, STEP_NS = 0.23;         // ms for one sweep, ms shown on either side of the mark, the chip's own delay step
const game = { on: false, start: 0, hits: [] };
function drawGame(now) {
  const c = $("aim"), [w, h, d] = fit(c), pen = c.getContext("2d"), X = ms => w / 2 + ms / RANGE * (w / 2 - 20), y = h - 34;
  pen.setTransform(d, 0, 0, d, 0, 0); pen.clearRect(0, 0, w, h);
  const ink = css("--ink"), soft = css("--soft"), blue = css("--chip"), mark = css("--mark");
  pen.font = "15px Barlow, sans-serif"; pen.textAlign = "center"; pen.textBaseline = "middle"; pen.lineWidth = 1; pen.strokeStyle = ink; pen.fillStyle = soft;
  pen.beginPath(); pen.moveTo(0, y + .5); pen.lineTo(w, y + .5);
  for (let ms = -200; ms <= 200; ms += 10) { pen.moveTo(X(ms), y); pen.lineTo(X(ms), y - (ms % 100 === 0 ? 14 : ms % 50 === 0 ? 10 : 5)); }
  pen.stroke();
  for (let ms = -200; ms <= 200; ms += 100) pen.fillText(ms ? `${ms > 0 ? "+" : "−"}${Math.abs(ms)} ms` : "0", X(ms), y + 18);
  pen.fillStyle = blue; pen.fillRect(X(0) - 1.5, 8, 3, y - 8);
  game.hits.forEach((ms, i) => { pen.fillStyle = mark; pen.globalAlpha = i === game.hits.length - 1 ? 1 : .35; pen.beginPath(); pen.arc(X(Math.max(-RANGE, Math.min(RANGE, ms))), y - 28, i === game.hits.length - 1 ? 7 : 5, 0, 7); pen.fill(); });
  pen.globalAlpha = 1;
  if (game.on) { const x = ((now - game.start) % PERIOD) / PERIOD * w; pen.fillStyle = ink; pen.fillRect(x - 1, 8, 2, y - 8); }
}
function sweepOn(now) { if (!game.on) return; drawGame(now); requestAnimationFrame(sweepOn); }
$("press").addEventListener("pointerdown", e => { if (game.on) { e.preventDefault(); hit(e.timeStamp); } });
$("press").addEventListener("click", e => {
  if (!game.on) { game.on = true; game.start = performance.now(); $("press").textContent = "Now"; $("score").textContent = "Press when the line meets the mark. The space bar works too."; requestAnimationFrame(sweepOn); }
  else if (e.detail === 0) hit(e.timeStamp);              // from the keyboard; the pointer has been counted when it went down
});
function hit(at) {
  const late = ((at - game.start) % PERIOD + PERIOD) % PERIOD - PERIOD / 2;
  game.hits.push(late); if (game.hits.length > 12) game.hits.shift();
  const off = Math.abs(late), times = off * 1e6 / STEP_NS, best = Math.min(...game.hits.map(Math.abs));
  $("score").textContent = off < .5 ? "Less than a millisecond. Do that again." :
    `You were ${off.toFixed(0)} ms ${late < 0 ? "early" : "late"}. Vernier places an edge to within one delay step, ${STEP_NS} ns: ${times >= 1e6 ? `${Math.round(times / 1e6)} million` : Math.round(times).toLocaleString("en")} times closer.${game.hits.length > 2 ? ` Your best is ${best.toFixed(0)} ms.` : ""}`;
}
new IntersectionObserver(seen => { if (!seen[0].isIntersecting && game.on) { game.on = false; $("press").textContent = "Try it"; } }).observe($("aim"));

// ---------------------------------------------------------------- the dive
const FRAMES = 96, WORDS = [
  [0, "Follow your edge into the chip", "Keep scrolling. This is the whole die, 1.7 mm long. The blue line runs from pin 3's delay line to its pad."],
  [.13, "Falling towards the delay line", "The two blocks at the edge are the memories. The bars on top bring the supply."],
  [.40, "63 steps in a row", "Every blue wire joins two steps. The bright spot is your edge, 0.23 ns later with each one."],
  [.56, "Metal 4 comes off", "Without the supply bars you see metal 3, which runs along the rows of cells."],
  [.655, "Metal 3 comes off", "Metal 2 runs across them, from one row to the next."],
  [.75, "Metal 2 comes off", "Metal 1 ties the transistors together inside each cell."],
  [.845, "Metal 1 comes off", "Only the transistors are left."],
  [.93, "These delayed your edge", "The gates in blue belong to its steps. Some are nearly twice as long as the others, because a longer gate switches more slowly."]];
const dive = { pictures: [], at: 0, to: 0, drawn: -1, running: false, words: -1 };
function drawDive() {
  const c = $("dive"), [cw, ch, d] = fit(c), tall = ch > cw * 1.2, w = tall ? ch : cw, h = tall ? cw : ch, pen = c.getContext("2d"), want = Math.round(dive.at * (FRAMES - 1));
  let near = null; for (let r = 0; r < FRAMES && !near; r++) for (const i of [want - r, want + r]) { const p = dive.pictures[i]; if (p && p.complete && p.naturalWidth) { near = p; break; } }
  if (!near) return;
  // on an upright screen the pictures lie on their side, so that the die fills it
  const s = Math.max(w / near.naturalWidth, h / near.naturalHeight), pw = near.naturalWidth * s, ph = near.naturalHeight * s;
  pen.setTransform(d, 0, 0, d, 0, 0); pen.imageSmoothingQuality = "high";
  if (tall) { pen.translate(h, 0); pen.rotate(Math.PI / 2); }
  const whole = w / near.naturalWidth / s, k = Math.max(0, 1 - dive.at / .16), z = 1 + (Math.min(1, whole > .6 ? 1 : whole * 1.15) - 1) * k * k;      // on a narrow screen the whole die has to fit first
  pen.fillStyle = "#0d141a"; pen.fillRect(0, 0, w, h); pen.drawImage(near, (w - pw * z) / 2, (h - ph * z) / 2, pw * z, ph * z);
}
function follow() {
  const box = $("divebox").getBoundingClientRect(), room = box.height - $("dive").clientHeight; dive.to = Math.min(1, Math.max(0, -box.top / room));
  const n = WORDS.findLastIndex(([t]) => dive.to >= t);
  if (n !== dive.words) { dive.words = n; $("divehead").textContent = WORDS[n][1]; $("divesays").textContent = WORDS[n][2]; }
  if (!dive.running && box.top < innerHeight && box.bottom > 0) { dive.running = true; requestAnimationFrame(glide); }
}
function glide() {
  dive.at += (dive.to - dive.at) * (still.matches ? 1 : .2); drawDive();
  if (Math.abs(dive.to - dive.at) > .0005) requestAnimationFrame(glide); else dive.running = false;
}
addEventListener("scroll", follow, { passive: true });
new IntersectionObserver((seen, watch) => {
  if (!seen.some(s => s.isIntersecting)) return;
  watch.disconnect();
  const every = innerWidth < 700 ? 2 : 1, order = [16, 8, 4, 2, 1].filter(s => s >= every).flatMap((s, k, all) => [...Array(FRAMES).keys()].filter(i => (i % s === 0 || i === FRAMES - 1) && !(k && (i % all[k - 1] === 0 || i === FRAMES - 1))));
  let next = 0; const load = () => {                      // coarse first, a few at a time
    if (next >= order.length) return; const i = order[next++], p = new Image(); p.onload = () => { dive.pictures[i] = p; if (!dive.running) drawDive(); load(); }; p.onerror = load; p.src = `img/dive_${String(i).padStart(3, "0")}.avif`; };
  for (let k = 0; k < 6; k++) load();
}, { rootMargin: "1200px" }).observe($("divebox"));

// ---------------------------------------------------------------- the light strip
const strip = { colours: ["#ff2a00", "#ff8c00", "#ffe000", "#3cff00", "#00ffc8", "#0080ff", "#5a00ff", "#ff00b4"], shown: Array(8).fill("#000000"), at: 0, wave: [], busy: false, again: false, source: null };
const THRESHOLD = .55;                                    // us: halfway between the lengths the data sheet gives for a 0 and a 1
$("lights").replaceChildren(...strip.colours.map((c, i) => {
  const label = document.createElement("label"), pick = document.createElement("input"), glow = document.createElement("i");
  pick.type = "color"; pick.value = c; pick.ariaLabel = `Light ${i + 1}`; label.append(pick, glow);
  pick.addEventListener("input", () => { strip.colours[i] = pick.value; strip.at = i; paint(); });
  label.addEventListener("pointerenter", () => { strip.at = i; drawBits(); });
  pick.addEventListener("focus", () => { strip.at = i; drawBits(); });
  return label;
}));
/** Pulse lengths in us from the pin's wave: a flat list of times in 1/256 clock and levels. */
function pulses(wave) {
  const out = []; for (let i = 0; i + 3 < wave.length; i += 2) if (wave[i + 1] === 1 && wave[i] > 0 && wave[i + 3] === 0) out.push((wave[i + 2] - wave[i]) / 256 / 60); return out;
}
async function paint() {
  if (strip.busy) { strip.again = true; return; }
  strip.busy = true; $("stripsays").textContent ||= "Loading Python, about 10 MB the first time";
  const ready = await Model.start(); if (ready.error) { strip.busy = false; $("stripsays").textContent = ready.error; return; }
  strip.source ||= (await Model.ask({ job: "source", file: "ws2812" })).source;
  const short = +$("short").value, words = strip.colours.map(c => { const v = parseInt(c.slice(1), 16); return (v >> 8 & 255) << 16 | (v >> 16 & 255) << 8 | v & 255; });   // the lights want green, red, blue
  const got = await Model.ask({ name: "ws2812", source: strip.source.replace(/high0, *[\d.]+us/, `high0, ${short}us`), words, seconds: 7e-4 });
  strip.busy = false;
  if (got.error) { $("stripsays").textContent = got.error; return; }
  strip.wave = pulses(got.waves[0]).slice(-8 * 24);
  const read = strip.colours.map((_, i) => { const v = strip.wave.slice(24 * i, 24 * i + 24).reduce((a, p) => a * 2 + (p > THRESHOLD ? 1 : 0), 0); return "#" + ((v >> 8 & 255) << 16 | (v >> 16 & 255) << 8 | v & 255).toString(16).padStart(6, "0"); });
  const wrong = read.filter((c, i) => c !== strip.colours[i].toLowerCase()).length;
  $("stripsays").textContent = wrong ? `At ${short.toFixed(2)} µs a 0 passes for a 1, and ${wrong === 8 ? "every light" : `${wrong} of 8 lights`} shows the wrong colour.` : `${strip.wave.length} pulses in ${(strip.wave.length * 1.25).toFixed(0)} µs, and every light shows what you picked.`;
  $("stripsays").classList.toggle("bad", !!wrong);
  [...$("lights").children].forEach((l, i) => setTimeout(() => { strip.shown[i] = read[i]; l.style.setProperty("--light", read[i]); l.classList.toggle("off", read[i] === "#000000"); }, still.matches ? 0 : 45 * i));
  drawBits(); if (strip.again) { strip.again = false; paint(); }
}
function drawBits() {
  const c = $("bits"), [w, h, d] = fit(c), pen = c.getContext("2d"), us = w / 30.2, wave = strip.wave.slice(24 * strip.at, 24 * strip.at + 24);
  pen.setTransform(d, 0, 0, d, 0, 0); pen.clearRect(0, 0, w, h); [...$("lights").children].forEach((l, i) => l.classList.toggle("at", i === strip.at));
  if (!wave.length) return;
  const lo = h - 34, hi = 14, tone = ["#5dd37a", "#ff7d6b", "#7db4ff"]; pen.lineWidth = 2; pen.lineJoin = "round"; pen.font = "15px Barlow, sans-serif"; pen.textAlign = "center"; pen.textBaseline = "middle";
  wave.forEach((p, k) => {
    const x = (.1 + k * 1.25) * us; pen.strokeStyle = tone[k >> 3]; pen.beginPath(); pen.moveTo(x, lo); pen.lineTo(x, hi); pen.lineTo(x + p * us, hi); pen.lineTo(x + p * us, lo); pen.lineTo(x + 1.25 * us, lo); pen.stroke();
    pen.fillStyle = tone[k >> 3]; pen.globalAlpha = .16; pen.fillRect(x, hi, p * us, lo - hi); pen.globalAlpha = 1; if (us * 1.25 > 13) pen.fillText(p > THRESHOLD ? "1" : "0", x + .62 * us, lo + 16);
  });
}
$("short").addEventListener("input", () => { $("shortsays").textContent = `${(+$("short").value).toFixed(2)} µs`; paint(); });
$("fix").addEventListener("click", () => { $("short").value = .35; $("short").dispatchEvent(new Event("input")); });
new IntersectionObserver((seen, watch) => { if (seen.some(s => s.isIntersecting)) { watch.disconnect(); paint(); } }, { rootMargin: "300px" }).observe($("lights"));

const redraw = () => { drawGame(performance.now()); follow(); drawDive(); drawBits(); };
new ResizeObserver(redraw).observe(document.querySelector("main"));
addEventListener("theme", redraw);
document.fonts.ready.then(redraw);
}
