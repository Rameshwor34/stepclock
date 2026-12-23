// The moving parts of the website. Plain JavaScript, no library and no build step.
"use strict";
{
const $ = (id) => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const s2 = (v) => `${v.toFixed(2)} s`;
const median = (list) => {
  const a = [...list].sort((x, y) => x - y), m = a.length >> 1;
  return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
};

// ---- a Copy button under every block of commands ----
for (const box of document.querySelectorAll(".code")) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = "Copy";
  b.setAttribute("aria-live", "polite");
  b.onclick = async () => {
    try {
      await navigator.clipboard.writeText(box.querySelector("code").textContent);
      b.textContent = "Copied";
    } catch {
      getSelection().selectAllChildren(box.querySelector("code"));
      b.textContent = "Selected. Press Ctrl+C to copy";
    }
    setTimeout(() => { b.textContent = "Copy"; }, 2500);
  };
  box.append(b);
}

if (typeof STUDY !== "undefined" && $("scene")) {
// Every repeat is [start, end of step 1, ... end of step 5]. Counted from its own start:
const from0 = (r) => r.map((t) => t - r[0]);
const truth = STUDY.truth.map(from0), names = STUDY.steps.map((s) => s.name);
const LONG = Math.ceil(Math.max(...truth.map((r) => r[5])) + .3);

// The same picture as stepclock/demo.py draws: where the block is, a share of the way into a step.
function block(step, share) {
  return [[20 + 120 * share, 140, 0], [140, 140 - 90 * share, 0], [140, 50, share],
    [140, 50 + 90 * share, 1], [140 + 150 * share, 140, 1]][step];
}
const paint = (red) => `rgb(${60 + 170 * red} 60 ${230 - 170 * red})`;

function scene(target, label) {
  target.innerHTML = `<svg viewBox="0 0 320 180" role="img" aria-label="${label}">
    <rect width="320" height="180" fill="#d6d9d0"/>
    <rect y="160" width="320" height="20" fill="#8d9389"/><rect y="160" width="320" height="2.5" fill="#6d7369"/>
    <path d="M35 140H155V50V140H305" fill="none" stroke="#6d7369" stroke-width="1.2" stroke-dasharray="1 5" stroke-linecap="round"/>
    <ellipse class="shade" cy="161.5" rx="17" ry="2.2" fill="#4c524a" opacity=".5"/>
    <g class="block"><rect width="30" height="40"/><path d="M30 0V40H24V6H0V0Z" fill="#000" opacity=".16"/></g></svg>`;
  const g = target.querySelector(".block"), body = g.firstElementChild;
  const shade = target.querySelector(".shade");
  return (r, t) => {
    let k = r.findIndex((end, i) => i && t < end) - 1;
    if (k < 0) k = 4;
    const share = Math.min(1, (t - r[k]) / (r[k + 1] - r[k]));
    const [x, y, red] = block(k, share);
    g.setAttribute("transform", `translate(${x} ${y - 20})`);
    body.setAttribute("fill", paint(red));
    shade.setAttribute("cx", x + 15);
    shade.setAttribute("rx", 17 - (140 - y) / 9);
    return k;
  };
}

function pieces(r, long, words) {
  return r.slice(1).map((end, i) => {
    const text = words ? `${i + 1} <em>${names[i]}</em><small>${s2(end - r[i])}</small>` : "";
    return `<span class="k${i + 1}" style="left:${100 * r[i] / long}%;width:${100 * (end - r[i]) / long}%">${text}</span>`;
  }).join("");
}

// ---- first screen: the video and its strip ----
const ruler = $("ruler"), lane = $("lane"), play = $("play"), seek = $("seek");
ruler.innerHTML = Array.from({ length: 2 * LONG }, (_, i) =>
  `<i class="${i % 2 ? "half" : ""}" style="left:${50 * i / LONG}%"></i>${
    i % 2 ? "" : `<b style="left:${50 * i / LONG}%">${i / 2}</b>`}`).join("");
const show = scene($("scene"), "A drawn block slides in, is lifted, turns red, is lowered and slides out");
let at = 0, t = 0, running = !calm, last = 0, seen = true;

function newRepeat() {
  const bits = pieces(truth[at], LONG, true);
  lane.innerHTML = `<div class="strip ghost">${bits}</div><div class="strip done">${bits}</div><div class="needle"></div>`;
}
function draw() {
  const r = truth[at], k = show(r, t), p = 100 * t / LONG;
  lane.querySelector(".done").style.clipPath = `inset(0 ${100 - p}% 0 0)`;
  lane.querySelector(".needle").style.left = `${p}%`;
  $("step-now").textContent = `Step ${k + 1}: ${names[k]}`;
  $("step-time").textContent = `${s2(t - r[k])}, repeat ${at + 1} of ${truth.length}`;
  seek.value = Math.round(1000 * t / r[5]);
  seek.setAttribute("aria-valuetext", `${s2(t)}, step ${k + 1}, ${names[k]}`);
}
function tick(now) {
  if (!running || !seen) return;
  t += Math.min(.1, (now - last) / 1000);
  last = now;
  if (t >= truth[at][5]) { t = 0; at = (at + 1) % truth.length; newRepeat(); }
  draw();
  requestAnimationFrame(tick);
}
function go() { last = performance.now(); requestAnimationFrame(tick); }
function set(on) { running = on; play.textContent = on ? "Pause" : "Play"; if (on) go(); }
play.onclick = () => set(!running);
seek.oninput = () => { const v = seek.value; set(false); t = v / 1000 * truth[at][5] * .9999; draw(); };
const watcher = new IntersectionObserver(([e]) => {
  const before = seen;
  seen = e.isIntersecting;
  if (seen && !before && running) go();
});
watcher.observe($("scene"));
newRepeat();
if (calm) t = truth[0][2] + .8;
draw();
set(running);

// ---- step 1: mark one repeat yourself ----
const ONE = truth[7], button = $("mark"), result = $("marks");
const pose = scene($("mark-scene"), "The same drawn block. Press the button each time a step ends");
let began = null, mine = [], skip = false;
pose(ONE, 0);
function ask() {
  button.textContent = `Press when: ${STUDY.steps[mine.length].ends}`;
  $("mark-now").textContent = `Step ${mine.length + 1}: ${names[mine.length]}`;
}
function finish(text) {
  began = null;
  button.textContent = "Try again";
  $("mark-now").textContent = "Done";
  if (text) { result.innerHTML = `<p>${text}</p>`; return; }
  const off = mine.map((m, i) => m - ONE[i + 1]), long = Math.max(ONE[5], mine[4]) + .1;
  const words = off.map((v, i) => `<li>${names[i]}: ${Math.abs(v) < .005 ? "spot on"
    : `${Math.abs(v).toFixed(2)} s ${v < 0 ? "early" : "late"}`}</li>`);
  result.innerHTML = `<p>Your typical mark was ${s2(median(off.map(Math.abs)))} off. For matching it was ${
    s2(STUDY.scores[3].edge)}, on this easy, drawn video.</p>
    <div class="pair"><span>You</span><div class="lane"><div class="strip">${pieces([0, ...mine], long)}</div></div></div>
    <div class="pair"><span>True</span><div class="lane"><div class="strip">${pieces(ONE, long)}</div></div></div>
    <ul>${words.join("")}</ul>`;
}
function follow(now) {
  if (began === null) return;
  const time = Math.max(0, (now - began) / 1000);
  pose(ONE, Math.min(time, ONE[5]));
  $("mark-time").textContent = s2(time);
  if (time > ONE[5] + 2.5) return finish(`The repeat ended before step ${mine.length + 1} was marked.`);
  requestAnimationFrame(follow);
}
function press() {
  if (began === null) {
    began = performance.now();
    mine = [];
    result.innerHTML = "";
    ask();
    requestAnimationFrame(follow);
    return;
  }
  mine.push(Math.max((performance.now() - began) / 1000, (mine.at(-1) ?? 0) + .01));
  if (mine.length === 5) finish(); else ask();
}
// A finger or mouse counts when it goes down, not when it comes up. Keys arrive as clicks.
button.onpointerdown = (e) => { if (e.button === 0) { skip = true; press(); } };
button.onclick = (e) => { if (skip) skip = false; else press(); };

// ---- step 2: all forty repeats ----
const hands = document.querySelectorAll("[data-hand]");
function rows(n) {
  const found = STUDY.found[n], s = STUDY.scores[n];
  $("rows").innerHTML = STUDY.truth.map((r, i) => {
    const mid = (r[0] + r[5]) / 2;
    const it = i < n ? STUDY.labels[i] : found.find((f) => f[0] < mid && mid < f[5]);
    return `<div class="${i < n ? "hand" : it ? "" : "miss"}"><b>${i + 1}</b><div class="bar">${
      it ? pieces(from0(it), LONG) : ""}</div></div>`;
  }).join("");
  $("find-text").textContent = n === 1
    ? `With one repeat marked, matching found only ${s.found} of the ${s.of} others. The dashed rows were missed.`
    : `With three repeats marked, matching found all ${s.found} others in this drawn video.`;
  for (const b of hands) b.setAttribute("aria-pressed", Number(b.dataset.hand) === n);
}
for (const b of hands) b.onclick = () => rows(Number(b.dataset.hand));
rows(3);

// ---- step 4: the sheet ----
const rating = $("rating"), allowance = $("allowance");
function sheet() {
  const f = Math.max(0, Number(rating.value) || 0) * (1 + Math.max(0, Number(allowance.value) || 0) / 100);
  $("sheet").innerHTML = STUDY.sheet.map((r) => `<tr><td>${r.id}. ${r.name}</td><td>${r.mean.toFixed(2)}</td>
    <td>${r.n} / ${r.needed}</td><td>${(r.mean * f).toFixed(2)}</td></tr>`).join("");
  const sum = STUDY.sheet.reduce((a, r) => a + r.mean, 0);
  $("sum-mean").textContent = sum.toFixed(2);
  $("sum-standard").textContent = (sum * f).toFixed(2);
}
rating.oninput = allowance.oninput = sheet;
sheet();

// ---- chart: how far off each found edge is ----
const EDGES = ["Start", ...names.map((n) => `End of ${n}`)];
const off = STUDY.found[3].map((f, i) => f.map((v, k) => v - STUDY.truth[i + 3][k]));
const line = (x1, y1, x2, y2, c = "var(--line)", w = 1) =>
  `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${c}" stroke-width="${w}"/>`;
function drawEdges() {
  const svg = $("edges"), W = svg.clientWidth, left = 124, right = W - 8, top = 26, H = 320;
  const lo = Math.min(...off.flat()) - .03, hi = Math.max(...off.flat()) + .03;
  const x = (v) => left + (right - left) * (v - lo) / (hi - lo), y = (k) => top + 24 + k * 43;
  const marks = [-.4, -.2, 0, .2, .4].filter((v) => v > lo && v < hi);
  svg.innerHTML = marks.map((v) => line(x(v), top, x(v), H - 34, v ? "var(--line)" : "var(--soft)", v ? 1 : 2)
      + `<text x="${x(v)}" y="${H - 14}" text-anchor="middle">${v ? Math.abs(v).toFixed(1) : 0}</text>`).join("")
    + `<text x="${x(0) - 10}" y="14" text-anchor="end">seconds early</text><text x="${x(0) + 10}" y="14">late</text>`
    + EDGES.map((n, k) => `<text class="${k === 3 ? "strong" : ""}" x="${left - 14}" y="${y(k) + 5}" text-anchor="end">${n.replace("End of ", "")}${k ? " ends" : ""}</text>`
      + off.map((r, i) => `<circle cx="${x(r[k]).toFixed(1)}" cy="${y(k) + (i * 7 % 5 - 2) * 4}" r="4" fill="${
        k === 3 ? "var(--doubt)" : "var(--link)"}" fill-opacity=".62"><title>Repeat ${i + 4}, ${n}: ${
        Math.abs(r[k]).toFixed(2)} s ${r[k] < 0 ? "early" : "late"}</title></circle>`).join("")).join("");
}

// ---- chart: what each label buys ----
const COUNTS = [1, 3, 5, 10], LINES = [["plain average", "var(--soft)"], ["matching", "var(--c-blue)"], ["step model", "var(--link)"]];
document.documentElement.style.setProperty("--c-blue", "light-dark(#2b35d8, #8d99ff)");
function drawCurve() {
  const svg = $("curve"), W = svg.clientWidth, left = 40, right = W - 112, top = 16, base = 272;
  const x = (c) => left + 10 + (right - left - 10) * (c - 1) / 9, y = (v) => base - (base - top) * v / .35;
  svg.innerHTML = [0, .1, .2, .3].map((v) => line(left, y(v), right, y(v)) + `<text x="${left - 8}" y="${y(v) + 5}" text-anchor="end">${v || 0}</text>`).join("")
    + COUNTS.map((c) => `<text x="${x(c)}" y="${base + 22}" text-anchor="middle">${c}</text>`).join("")
    + `<text x="${(left + right) / 2}" y="${base + 44}" text-anchor="middle">repeats marked by hand</text>`
    + LINES.map(([n, c]) => {
      const p = STUDY.curve[n].map((v, i) => [x(COUNTS[i]), y(v)]);
      return `<polyline points="${p.join(" ")}" fill="none" stroke="${c}" stroke-width="2.5" ${n === "plain average" ? 'stroke-dasharray="6 5"' : ""}/>`
        + p.map(([a, b]) => `<circle cx="${a}" cy="${b}" r="5" fill="${c}" stroke="var(--tint)" stroke-width="2"/>`).join("")
        + `<text class="strong" x="${right + 12}" y="${p[3][1] + 5}">${n}</text>`;
    }).join("") + `<g id="cross"></g>`;
  svg.onpointermove = svg.onpointerdown = (e) => {
    const px = e.clientX - svg.getBoundingClientRect().left;
    const i = COUNTS.reduce((b, c, j) => Math.abs(x(c) - px) < Math.abs(x(COUNTS[b]) - px) ? j : b, 0);
    svg.querySelector("#cross").innerHTML = line(x(COUNTS[i]), top, x(COUNTS[i]), base, "var(--ink)", 1.5);
    tell(i);
  };
}
function tell(i) {
  $("curve-tip").textContent = `With ${COUNTS[i]} marked: ` + LINES.map(([n]) => `${n} ${STUDY.curve[n][i].toFixed(2)} s`).join(", ");
}
tell(3);
$("curve-table").innerHTML = Object.entries(STUDY.curve).map(([n, v]) =>
  `<tr><td>${n}</td>${v.map((e) => `<td>${e.toFixed(2)}</td>`).join("")}</tr>`).join("");
const resizer = new ResizeObserver(() => { drawEdges(); drawCurve(); });
resizer.observe($("edges"));
}
}
