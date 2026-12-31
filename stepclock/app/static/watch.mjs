// The video, the strip under it, and every way to get to a moment.
import { $, S, film, make, say } from "./core.mjs";
import { clock, shown } from "./labels.mjs";
import { t } from "./words.mjs";

export const player = $("player");
export const now = () => Math.round(player.currentTime * 1000) / 1000;
const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
let stopAt = null, half = 30, built = null, drawn = 0;

/** How long one picture stays, so that an arrow key reaches each of them. */
export const picture = () => 1 / Math.min(240, Math.max(5, film()?.fps || 15));
export const long = () => (Number.isFinite(player.duration) && player.duration) || film()?.seconds || 0;

export function jump(to) {
  player.pause();
  stopAt = null;
  player.currentTime = Math.max(0, long() ? Math.min(to, long()) : to);
  drawStrip();
}
export const move = (by) => jump(player.currentTime + by);
export const play = () => { stopAt = null; if (player.paused) player.play(); else player.pause(); };
export function around(at) {
  jump(at - 1);
  stopAt = at + 1;
  player.play();
}

// ---- the strip: the time around the picture ----
/** The strip shows about four usual repeats, unless the person chose another width. */
let chosen = false;
export function fit() {
  if (chosen) return;
  const times = S.repeats.filter((r) => r.kind === "normal").map((r) => r.end - r.start).sort((a, b) => a - b);
  half = times.length ? Math.min(600, Math.max(4, 2 * times[times.length >> 1])) : 30;
}
const zoomStrip = (by) => { chosen = true; half = Math.min(1800, Math.max(2, half * by)); built = null; drawStrip(); };

function buildStrip(at) {
  const from = at - 5 * half, to = at + 5 * half;
  const place = (s) => `${(100 * (s - from)) / (2 * half)}%`, wide = (s) => `${(100 * s) / (2 * half)}%`;
  const bits = shown(S.repeats, from, to).flatMap((r) => r.edges.flatMap((e, i) => {
    const out = [];
    if (i) {
      const before = r.edges[i - 1].seconds, s = make("span", e.step);
      s.style.left = place(before);
      s.style.width = wide(e.seconds - before);
      s.style.setProperty("--deep", `${15 + 45 * (e.step % 2)}%`);
      s.classList.toggle("guess", r.source === "model" && !r.approved);
      s.classList.toggle("odd", r.kind !== "normal");
      out.push(s);
    }
    const handle = make("b");
    handle.dataset.edge = e.id;
    handle.style.left = place(e.seconds);
    out.push(handle);
    return out;
  }));
  const holes = (film()?.facts?.gaps ?? []).map(([a, b]) => {
    const s = make("span", "", { className: "hole", title: t("The recording has a hole here") });
    s.style.left = place(a);
    s.style.width = wide(b - a);
    return s;
  });
  $("strip-inside").replaceChildren(...bits, ...holes);
  built = { at, half };
}

/** changed: labels are new, so everything is built again. Otherwise the strip only moves. */
export function drawStrip(changed = false) {
  const at = player.currentTime;
  if (changed || !built || built.half !== half || Math.abs(at - built.at) > 3 * half) buildStrip(at);
  $("strip-inside").style.transform = `translateX(${(-100 * (at - built.at)) / (2 * half) - 200}%)`;
  $("time").textContent = long() ? `${clock(at)} / ${clock(long()).slice(0, -3)}` : clock(at);
  if (document.activeElement !== $("seek") || !seeking) $("seek").value = at;
  $("seek").max = Math.max(1, long());
  $("whole-now").style.left = `${long() ? (100 * at) / long() : 0}%`;
  if (changed) drawWhole();
  const here = S.repeats.filter((r) => r.start <= at && at <= r.end).length;
  if (changed) {
    $("strip").setAttribute("aria-label", t("{n} repeats in this video. The strip shows {seconds} seconds around the picture", { n: S.repeats.length, seconds: Math.round(2 * half) }));
  }
  $("strip").classList.toggle("inside", here > 0);
}

// ---- the whole video in one line ----
function drawWhole() {
  const all = long() || 1;
  const bits = S.repeats.map((r) => {
    const s = make("span");
    s.style.left = `${(100 * r.start) / all}%`;
    s.style.width = `${(100 * (r.end - r.start)) / all}%`;
    s.className = r.kind !== "normal" ? "odd" : r.approved ? "" : "guess";
    return s;
  });
  const holes = (film()?.facts?.gaps ?? []).map(([a, b]) => {
    const s = make("span", "", { className: "hole" });
    s.style.left = `${(100 * a) / all}%`;
    s.style.width = `max(2px, ${(100 * (b - a)) / all}%)`;
    return s;
  });
  $("whole-inside").replaceChildren(...bits, ...holes);
}

let seeking = false;
$("seek").oninput = () => { seeking = true; jump(Number($("seek").value)); };
$("seek").onchange = () => { seeking = false; };
$("whole").onclick = (e) => {
  const box = $("whole").getBoundingClientRect();
  if (box.width) jump(((e.clientX - box.left) / box.width) * long());
};

// ---- borders that can be pulled ----
const pull = { edge: null, moved: false, then: null };
/** then(edge number, second): what to do with a border that was pulled to another moment. */
export function onPull(then) { pull.then = then; }
const at = (e) => {
  const box = $("strip").getBoundingClientRect();
  return player.currentTime + ((e.clientX - box.left) / box.width - .5) * 2 * half;
};
$("strip").onpointerdown = (e) => {
  player.pause();
  pull.edge = e.target.dataset?.edge ?? null;
  pull.moved = false;
  pull.from = player.currentTime;
  pull.x = e.clientX;
  $("strip").setPointerCapture?.(e.pointerId);
};
$("strip").onpointermove = (e) => {
  if (!pull.edge || (!pull.moved && Math.abs(e.clientX - pull.x) < 4)) return;
  pull.moved = true;
  const box = $("strip").getBoundingClientRect();
  const to = pull.from + ((e.clientX - box.left) / box.width - .5) * 2 * half;
  const b = $("strip-inside").querySelector(`b[data-edge="${pull.edge}"]`);
  b.style.left = `${(100 * (to - built.at + 5 * half)) / (2 * half)}%`;
  b.classList.add("pulled");
  pull.to = Math.max(0, Math.round(to * 1000) / 1000);
};
$("strip").onpointerup = (e) => {
  const { edge, moved, to } = pull;
  pull.edge = null;
  if (moved) { jump(to); pull.then?.(Number(edge), to); } else jump(at(e));
};

// ---- a closer look ----
let near = 1;
function closer(by, x = .5, y = .5) {
  near = Math.min(8, Math.max(1, near * by));
  if (near > 1 && by > 1) player.style.transformOrigin = `${100 * x}% ${100 * y}%`;
  player.style.transform = near === 1 ? "" : `scale(${near})`;
}
$("frame").addEventListener("wheel", (e) => {
  if (!e.ctrlKey && near === 1 && !e.altKey) return;            // the page still scrolls over the video
  e.preventDefault();
  const box = $("frame").getBoundingClientRect();
  closer(e.deltaY < 0 ? 1.25 : .8, (e.clientX - box.left) / box.width, (e.clientY - box.top) / box.height);
}, { passive: false });
$("closer").onclick = () => closer(1.5);
$("farther").onclick = () => closer(1 / 1.5);
$("full").onclick = () => (document.fullscreenElement ? document.exitFullscreen() : $("watch").requestFullscreen?.());
$("strip-in").onclick = () => zoomStrip(.5);
$("strip-out").onclick = () => zoomStrip(2);
$("speed").onchange = () => { player.playbackRate = Number($("speed").value); };

player.onseeked = () => drawStrip();
player.ontimeupdate = () => drawStrip();
player.onloadeddata = () => { player.playbackRate = Number($("speed").value); built = null; drawStrip(true); };
player.onerror = () => { if (player.getAttribute("src")) say(t("The video cannot be shown. Is its file still in the data folder?")); };

// Between two time updates of the player, about four a second, the strip would jump. Who asked the
// computer for less motion gets just those four.
(function tick(when = 0) {
  if (!player.paused) {
    if (stopAt !== null && player.currentTime >= stopAt) { player.pause(); stopAt = null; }
    if (!still && when - drawn > 15) { drawn = when; drawStrip(); }
  }
  requestAnimationFrame(tick);
})();
