// Puts the parts of the page together: loading, the two views, the keys, and what the page remembers.
import { language, remember, t, useLanguage } from "./words.mjs";

const languages = await useLanguage();          // before any other part writes a text
const { $, S, ask, film, on, options, safely, say, video } = await import("./core.mjs");
const watch = await import("./watch.mjs");
const label = await import("./label.mjs");
const review = await import("./review.mjs");
const { loadJobs, rate } = await import("./jobs.mjs");
const { drawAbout, drawStudy, loadVideos } = await import("./files.mjs");
const { drawBeside } = await import("./beside.mjs");
const { showResults } = await import("./results.mjs");
const { drawTour } = await import("./start.mjs");
await import("./spent.mjs");
const { player } = watch;

// ---- loading ----
let revision = 0;
/** changed: which kind of label changed. Only those for learning, tuning and the exam count for the
    plan of the first test, and the plan is the slow question. */
on.refresh = async (changed) => {
  const request = ++revision;
  drawTour();
  if (!S.job || !video()) { drawAll(); return; }
  const { job } = S.job, blind = S.mode === "label", round = blind ? $("round").value : 1;
  // A second person must not see the first person's times, not even for a moment.
  const list = blind && !round ? [] : await ask(`/videos/${video()}/repeats?job=${job}&blind=${blind}&round=${round}`);
  if (request !== revision) return;
  S.repeats = list;
  drawTour();
  if (S.mode === "results") return showResults();
  review.fillQueue();
  drawAll();
  const needed = [];
  if (!blind) {
    needed.push(ask(`/jobs/${job}/summary`).then((d) => request === revision && review.drawSummary(d)));
    needed.push(ask(`/jobs/${job}/approvals`).then((d) => request === revision && review.drawApprovals(d)));
  }
  if (!S.plan || S.plan.job !== job || S.plan.version !== S.job.version || changed !== "work") {
    needed.push(ask(`/jobs/${job}/ready`).then((d) => request === revision && label.drawPlan(d)));
  }
  await Promise.all(needed);
  const second = blind && round && $("split").value === "exam"
    ? await ask(`/videos/${video()}/look-again?job=${job}&round=${round}`) : { places: [] };
  if (request === revision) label.drawPlaces(second.places);
};

function drawAll() {
  watch.fit();
  label.drawLabels();
  label.drawOpen();
  review.drawQueue();
  if (S.job) label.drawSteps();
  watch.drawStrip(true);
  drawAbout();
  drawBeside();
}

on.video = async () => {
  S.open = S.sample = S.current = null;
  const v = film();
  if (v) player.src = `/videos/${v.id}/file`; else { player.removeAttribute("src"); player.load(); }
  $("likely").hidden = v?.state !== "ready";
  label.newLabeller();
  await on.refresh();
};

on.job = async () => {
  S.open = S.sample = S.current = null;
  S.job = S.jobs.find((j) => j.job === $("job").value) ?? null;
  label.newLabeller();
  for (const id of ["learn", "rate", "approve", "check", "look-at"]) $(id).disabled = !S.job;
  if (!S.job) return;
  const { job } = S.job;
  $("starts").textContent = t("A repeat starts: {cue}", { cue: S.job.repeat_starts });
  options($("reason"), [...S.job.odd_when.map((x) => [x, x]), ["setup", t("setup or first piece")], ["something else", t("something else")]]);
  $("pdf").href = `/jobs/${job}/sheet.pdf`;
  $("sheet").href = `/jobs/${job}/sheet.xlsx`;
  review.drawFiles(job);
  await on.refresh();
  const { report } = await ask(`/jobs/${job}/exam`);
  label.drawReport(report);
};

on.mode = safely(async (mode) => {
  S.mode = mode;
  S.open = S.sample = null;
  for (const k of ["label", "review", "results"]) {
    $(`mode-${k}`).setAttribute("aria-pressed", k === mode);
    $(`${k}-side`).hidden = k !== mode;
  }
  $("watch").hidden = mode === "results";          // these are about the study and not about one video
  await on.refresh();
}, true);

// ---- buttons ----
const clicks = { play: watch.play, begin: label.begin, odd: label.odd, undo: label.undo, likely: label.likely,
  learn: review.learn, rate, approve: review.approve, check: review.check, "look-at": review.lookAt, around: review.around, here: review.here, accept: review.accept,
  next: review.next, strange: review.strange, divide: review.divide, dismiss: review.dismiss, join: review.join,
  "open-exam": label.openExam, "change-needs": label.changeNeeds };
for (const [id, f] of Object.entries(clicks)) $(id).onclick = () => f();
$("mode-label").onclick = () => { say(""); on.mode("label"); };
$("mode-review").onclick = () => { say(""); on.mode("review"); };
$("mode-results").onclick = () => { say(""); on.mode("results"); };
$("video").onchange = safely(on.video);
$("job").onchange = safely(on.job);
$("split").onchange = safely(() => on.refresh());
$("round").onchange = safely(async () => {
  const second = $("round").value === "2";
  label.newLabeller();
  $("mode-review").disabled = second;
  $("mode-review").title = second ? t("Review shows the first labelling") : "";
  await on.refresh();
});
$("load-again").onclick = () => location.reload();

// ---- keys ----
const keys = {
  label: { s: label.begin, o: label.odd, Backspace: label.undo, Enter: label.markNext },
  review: { p: review.around, e: review.here, Enter: review.accept, n: review.next, x: review.strange,
    s: review.divide, d: review.dismiss, j: review.join },
};
let clicked = null;
document.addEventListener("focusin", () => { clicked = null; });
document.addEventListener("click", (e) => { clicked = e.detail ? e.target.closest("button, a, summary") : null; });
document.addEventListener("keydown", (e) => {
  if (document.querySelector("dialog[open]") || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target.matches("input, select, textarea")) return;
  // Whoever walks through the page with Tab presses a button with Space or Enter, as everywhere.
  // Whoever clicked it with the mouse goes on with the keys of the video.
  const focused = e.target.closest?.("button, a, summary");
  if (focused && focused !== clicked && (e.key === " " || e.key === "Enter")) return;
  // On a keyboard with other letters, such as a Bengali one, the place of the key counts.
  const other = /^(?:Key|Digit)(.)$/.exec(e.code ?? "")?.[1].toLowerCase();
  const key = e.key.length === 1 && e.key > "~" && other ? other : e.key;
  let f = keys[S.mode]?.[key] ?? keys[S.mode]?.[key.toLowerCase()];
  if (S.mode === "label" && /^[1-9]$/.test(key)) f = () => label.mark(Number(key));
  // Speech input types letters. Whoever uses it can switch those keys off.
  if (key.length === 1 && !$("keys").checked) f = undefined;
  if (e.key === " ") f = watch.play;
  if (e.key === "ArrowLeft") f = () => watch.move(e.shiftKey ? -1 : -watch.picture());
  if (e.key === "ArrowRight") f = () => watch.move(e.shiftKey ? 1 : watch.picture());
  if (!f) return;
  e.preventDefault();
  f();
});

// ---- what the page remembers ----
options($("language"), languages.map((l) => [l.code, l.name]));
$("language").value = language;
$("language").onchange = () => { remember($("language").value); location.reload(); };
const { note } = languages.find((l) => l.code === language) ?? {};
$("translated").textContent = note ?? "";
$("translated").hidden = !note;
$("who").value = localStorage.getItem("who") ?? "";
$("keys").checked = localStorage.getItem("keys") !== "off";
$("keys").onchange = () => localStorage.setItem("keys", $("keys").checked ? "on" : "off");
const light = () => { document.documentElement.style.colorScheme = $("theme").value || "light dark"; };
$("theme").value = localStorage.getItem("theme") ?? "";
$("theme").onchange = () => { localStorage.setItem("theme", $("theme").value); light(); };
light();

// The address holds video, job, view and second, so a reload comes back to the same moment, and
// somebody at this computer can keep a link to it.
const place = () => new URLSearchParams(location.hash.slice(1));
function keepPlace() {
  if (!video() || !S.job) return;
  const at = Math.round(player.currentTime * 10) / 10;
  const next = `#${new URLSearchParams({ video: video(), job: S.job.job, view: S.mode, at })}`;
  if (next !== location.hash) history.replaceState(null, "", next);
}
setInterval(keepPlace, 1000).unref?.();
async function goTo(where) {
  if (S.jobs.some((j) => j.job === where.get("job"))) $("job").value = where.get("job");
  if (S.videos.some((v) => String(v.id) === where.get("video"))) $("video").value = where.get("video");
  if (["review", "results"].includes(where.get("view"))) await on.mode(where.get("view"));
  await on.job();
  await on.video();
  const at = Number(where.get("at"));
  if (at > 0) watch.jump(at);
}
on.start = async (id) => {                  // after the made-up video was drawn
  await loadJobs();
  await loadVideos();
  await drawStudy();
  await goTo(new URLSearchParams({ video: id, job: "made_up_box", view: "label" }));
};
addEventListener("hashchange", safely(async () => goTo(place())));

await safely(async () => {
  const where = place();
  await loadJobs();
  await loadVideos();                       // on the very first start, its message counts
  await goTo(where);
  await drawStudy();
}, true)();
