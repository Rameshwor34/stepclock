// Checking what the program found, learning, and the totals of the study.
import { $, S, agree, ask, button, decide, make, on, row, safely, say, table, video, who } from "./core.mjs";
import { curve } from "./charts.mjs";
import { correct, edgeName, openRepeat, signed, stepName } from "./label.mjs";
import { clock, nearest, reviewQueue } from "./labels.mjs";
import { around as playAround, jump, now, player } from "./watch.mjs";
import { brief, num, t } from "./words.mjs";

const UNLIKE = "Does not look like your labelled repeats";          // the same words as in work.py
const LENGTH = "Much shorter or longer than your labelled repeats";
let shownRows = 200;

// The number behind it is two to four times too small on made-up jobs, so nobody should read it as
// an error in seconds. The order is what it is good for.
const DOUBT = [[.12, t("low")], [.35, t("middle")], [Infinity, t("high")]];
const doubt = (seconds) => DOUBT.find(([limit]) => seconds < limit)[1];

const questionOf = (r) => r.asks ? t("Check for step {id}: {step}", { id: r.asks, step: stepName(r.asks) })
  : r.reason === UNLIKE ? t("Does not look like your labelled repeats")
    : r.reason === LENGTH ? t("Much shorter or longer than your labelled repeats")
    : /^(Split|Joined) from /.test(r.reason ?? "") ? t("Made from other guesses. Check all edges") : r.reason ?? "";

export function fillQueue() {
  const waiting = S.sample ? S.repeats.filter((r) => S.sample.has(r.id)) : S.repeats;
  S.queue = reviewQueue(waiting);
  if (S.sample && !S.queue.length) S.sample = null;
  if (S.current) S.current = S.queue.find((e) => e.step === S.current.step && e.repeat.id === S.current.repeat.id) ?? null;
}

export function drawQueue() {
  if (!S.job) return;
  const { queue, current } = S;
  table($("queue"), [t("Edge"), t("At"), t("Doubt")], queue.slice(0, shownRows).map((e) => {
    const first = make("td"), note = e.repeat.asks || e.repeat.reason ? questionOf(e.repeat) : "";
    first.append(button(edgeName(e), () => choose(e)));
    if (note) first.append(make("small", note, { className: "question" }));
    const sure = e.doubt === null ? (e.source === "person" ? t("set by you") : "") : doubt(e.doubt);
    const tr = row([first, clock(e.seconds), make("td", sure, { className: "doubt" })]);
    tr.classList.toggle("current", e.id === current?.id);
    return tr;
  }));
  $("queue-more").hidden = queue.length <= shownRows;
  $("queue-more").textContent = t("{shown} of {n} edges are listed. Show more", { shown: Math.min(shownRows, queue.length), n: queue.length });
  const waiting = S.repeats.filter((r) => !r.approved), left = new Set(queue.map((e) => e.repeat.id)).size;
  const reason = current ? questionOf(current.repeat) : "";
  $("question").textContent = current?.repeat.asks
    ? t("{question}. Was it skipped? Review before accepting.", { question: reason })
    : current?.repeat.reason === UNLIKE ? t("Does not look like your labelled repeats. Is it this job at all?") : reason;
  for (const id of ["divide", "dismiss", "join", "accept", "strange", "around"]) $(id).disabled = !current;
  $("now").textContent = current ? t("{edge}, at {at}", { edge: edgeName(current), at: clock(current.seconds) })
    : S.sample ? t("{n} repeats of the sample are left.", { n: left })
      : left ? t("{n} repeats to check. The most doubtful edge comes first.", { n: left })
        : t("Nothing to check. Press Learn after you have labelled some repeats.");
  const found = S.repeats.filter((r) => r.source === "model"), checked = found.filter((r) => r.approved).length;
  $("checked").textContent = found.length ? t("In this video, {checked} of {n} found repeats are accepted.", { checked, n: found.length }) : "";
  $("sample").hidden = waiting.length < 30 || Boolean(S.sample);
  $("rest").hidden = !waiting.length || Boolean(S.sample) || waiting.length + checked < 30 || !checked;
}
$("queue-more").onclick = () => { shownRows += 200; drawQueue(); };

export function choose(e) {
  S.current = e ?? null;
  if (S.current) jump(S.current.seconds);
  drawQueue();
}
export const next = () => {
  const i = S.queue.findIndex((e) => e.id === S.current?.id);
  choose(S.queue[i + 1] ?? S.queue[0]);
};
export const around = () => { if (S.current) playAround(S.current.seconds); };
export const here = safely(async () => {
  // Without a chosen edge, take the one next to the picture.
  const e = S.current ?? nearest(S.queue, now());
  if (!e) return;
  S.current = e;
  await correct(e.id, now());
});
const settle = (body) => safely(async () => {
  if (!S.current) return;
  await ask(`/repeats/${S.current.repeat.id}`, "PATCH", { ...body, who: who() });
  S.current = null;
  await on.refresh("work");
  next();
});
export const accept = settle({ approved: true });
export const strange = settle({ approved: true, kind: "odd", reason: "marked in review" });
const revise = (what) => safely(async () => {
  if (!S.current) return;
  const at = what === "split" ? now() : null, id = S.current.repeat.id;
  player.pause();
  const question = { split: t("Split this guess at {at}? Check both new sets of edges.", { at: clock(at ?? 0) }),
    dismiss: t("Remove this false detection from the review queue?"),
    join: t("Join this guess with the next one? Check the edges of the new one.") }[what];
  if (!await agree(question)) return;
  const { proposals } = await ask(`/repeats/${id}/${what === "join" ? "join" : "revise"}`, "POST", { who: who(), at });
  S.current = null;
  await on.refresh("work");
  choose(S.queue.find((edge) => edge.repeat.id === proposals[0]) ?? S.queue[0]);
});
export const divide = revise("split"), dismiss = revise("dismiss"), join = revise("join");

// ---- a shift of repeats ----
$("sample").onclick = safely(async () => {
  const waiting = S.repeats.filter((r) => !r.approved).map((r) => r.id);
  for (let i = waiting.length - 1; i > 0; i--) {                 // drawn by chance, so not only the easy ones
    const j = Math.floor(Math.random() * (i + 1));
    [waiting[i], waiting[j]] = [waiting[j], waiting[i]];
  }
  S.sample = new Set(waiting.slice(0, 20));
  fillQueue();
  choose(S.queue[0]);
  say(t("These {n} repeats were drawn by chance. Check each of them as usual.", { n: S.sample.size }));
});
$("rest").onclick = safely(async () => {
  const r = await decide(`/videos/${video()}/accept-rest`, "POST", { job: S.job.job, who: who() });
  if (!r) return;
  await on.refresh("work");
  say(t("Accepted {n} repeats that nobody looked at. The sheet says so.", { n: r.accepted }));
});

// ---- learning ----
export const learn = safely(async () => {
  const plan = S.plan;
  const blind = plan && !plan.opened && plan.rows.some((r) => r.id === "Exam" && !r.ok);
  if (blind && !await agree(
    t("The exam repeats are not all labelled yet. Exam labels that you make after learning do not count, because they are not blind. Learn anyway?"))) return;
  const body = {}, films = await ask(`/jobs/${S.job.job}/videos`);
  if (films.length > 1) {
    const list = make("div", undefined, { className: "checklist" });
    const boxes = films.map((v) => {
      const box = make("input", undefined, { type: "checkbox", checked: v.yes, value: v.id }), line = make("label");
      line.append(box, ` ${v.id}  ${v.path.split("/").at(-1)}  ${v.worker}`);
      list.append(line);
      return box;
    });
    if (!await agree(t("Which videos show this job? Only these are timed."), { more: list, yes: t("Learn") })) return;
    body.videos = boxes.filter((b) => b.checked).map((b) => Number(b.value));
  }
  $("learn").disabled = true;
  say(t("Learning from your labels. This can take a minute."), { label: t("Stop"), press: stopLearning });
  const far = setInterval(async () => {
    const { running, share } = await ask(`/jobs/${S.job.job}/learn`).catch(() => ({}));
    if (running && share && $("learn").disabled) say(t("Learning from your labels: {n}% is done.", { n: Math.round(100 * share) }), { label: t("Stop"), press: stopLearning });
  }, 3000);
  try {
    const r = await ask(`/jobs/${S.job.job}/learn`, "POST", body);
    S.current = null;
    await on.refresh("work");
    say([t("Learned from {learned_from} repeats and found {repeats_found} more. Check them below.", r),
      r.method === "matching" ? t("The method was matching, which only moves your best example along the video.") : "",
      r.one_step ? t("A job with one step is always timed by matching. With two steps or more, the step model can learn it.") : "",
      r.known_model ? t("Your labels have not changed, so the model from the last time was used again.") : "",
      r.moved ? t("{n} guesses that you had not checked moved by more than 0.2 s.", { n: r.moved }) : "",
      r.not_this_job.length ? t("Nothing was added to video {videos}, which seems to show another job.", { videos: r.not_this_job.join(", ") }) : "",
    ].filter(Boolean).join(" "));
  } finally { clearInterval(far); $("learn").disabled = false; }
});
const stopLearning = safely(async () => { await ask(`/jobs/${S.job.job}/learn`, "DELETE"); });
export const approve = safely(async () => {
  const r = await decide(`/jobs/${S.job.job}/approve`, "POST", { who: who() });
  if (!r) return;
  await on.refresh();
  say(t("The sheet now says: approved by {approved_by}.", r));
});

export const check = safely(async () => {
  const r = await ask(`/jobs/${S.job.job}/check`, "POST", { who: who() });
  await on.refresh();
  say(t("The sheet now says: checked by {checked_by}.", r));
});
export const lookAt = safely(async () => {
  $("preview").src = `/jobs/${S.job.job}/preview.pdf?${Date.now()}`;
  $("preview-dialog").showModal();
});
$("preview-close").onclick = () => $("preview-dialog").close();
$("preview-dialog").onclose = () => $("preview").removeAttribute("src");

export function drawFiles(job) {
  const files = [["sheet.html", t("Sheet for a screen reader")], ["times.csv", t("Times as CSV")], ["times.json", t("Times as JSON")], ["form.xlsx", t("Your own Excel form")]];
  $("other-files").replaceChildren(...files.map(([name, words]) =>
    make("a", words, { className: "button", href: `/jobs/${job}/${name}`, download: "" })));
  $("other-files").querySelector("[href$='/form.xlsx']").onclick = safely(saveForm);
}
/** A link saves nothing and says nothing when the program refuses: no form yet, or a mark in it that nobody knows. */
async function saveForm(e) {
  e.preventDefault();
  const r = await fetch(e.target.href);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? t("Something went wrong (code {status})", { status: r.status }));
  const name = /filename="([^"]+)"/.exec(r.headers.get("content-disposition") ?? "")?.[1] ?? "form.xlsx";
  const file = URL.createObjectURL(await r.blob());
  make("a", "", { href: file, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(file), 60_000);
}
$("cue-pictures").onchange = safely(async (e) => {
  await ask(`/jobs/${S.job.job}/pictures`, "PUT", { value: e.target.checked, who: who() });
  say(t("Saved."));
});

// ---- totals ----
export const VALUES = [["adds value", t("Adds value")], ["needed", t("Needed, adds no value")], ["waste", t("Waste")],
  ["", t("Not said")]];

function drawCurves({ steps, times, unusual, hints }) {
  $("curves").replaceChildren(...steps.filter((s) => s.n > 2).map((s) => {
    const box = make("figure"), far = unusual.filter((u) => u.step === s.name);
    const said = t("{step}: {low} to {high} s", { step: s.name, low: num(s.low, 2), high: num(s.high, 2) });
    box.append(curve(times[s.id], said, s.unusual), make("figcaption", said));
    if (far.length) box.append(make("small", t("Far from the rest:"), { className: "question" }), ...far.map((u) =>
      button(t("repeat {id}", { id: u.repeat }), safely(async () => {
        if (String(u.video) !== video()) { $("video").value = u.video; await on.video(); }
        openRepeat(u.repeat);
      }))));
    return box;
  }));
  $("hints").replaceChildren(...hints.map((h) => make("li", `${h}.`, { className: "question" })));
}

export function drawSummary(all) {
  const { approved_by, checked_by, normal, excluded, setup, steps, total, error_unknown, practice, pictures } = all;
  drawCurves(all);
  $("relearn").hidden = !(all.corrected >= 10);
  $("relearn").textContent = all.corrected >= 10
    ? t("You moved {n} edges since the program learned. Learn again, and the guesses that are left get better.", { n: all.corrected }) : "";
  $("cue-pictures").checked = Boolean(pictures);
  $("check").disabled = !approved_by;
  $("advice").textContent = !total.needed ? "" : total.needed <= normal
    ? t("For the whole job, {n} repeats are enough.", { n: normal })
    : t("For the whole job, {need} repeats are needed. There are {n}.", { need: total.needed, n: normal });
  const status = [approved_by ? t("Approved by {who}", { who: approved_by }) : t("Draft"),
    checked_by ? t("Checked by {who}", { who: checked_by }) : "", setup ? t("{n} setup", { n: setup }) : ""].filter(Boolean).join(" · ");
  $("totals").textContent = [status, t("{n} normal repeats", { n: normal }), t("{n} excluded", { n: excluded })].join(" · ");
  const seconds = (v) => v == null ? "–" : num(v, 2);
  const range = (v) => v == null ? "–" : `±${num(v, 2)}`;
  const heading = (text) => { const th = make("th", text); th.setAttribute("scope", "row"); return th; };
  const rows = steps.map((s) => {
    const short = s.needed === null || s.n < s.needed;
    const tr = row([heading(s.name), seconds(s.standard), range(s.range), range(s.anyone),
      short ? t("{n}, too few", { n: s.n }) : s.n, s.needed ?? "–", seconds(s.mean), seconds(s.median),
      s.spread_pct == null ? "–" : num(s.spread_pct, 1), s.n && s.per < 1 ? num(s.per, 2) : "1",
      BY[s.by] ?? num(s.rating, 2), `${brief(100 * s.allowance, 1)}%`].map((c) => typeof c === "number" ? String(c) : c));
    tr.classList.toggle("short", short);
    return tr;
  });
  rows.push(row([heading(t("Whole repeat")), seconds(total.standard), range(total.range), range(total.anyone), "", "", "", "", "", "", "", ""]));
  $("untested").hidden = !error_unknown;
  $("untested").textContent = error_unknown ? t("How sure these times are is unknown: {why}.", { why: error_unknown }) : "";
  table($("stats"), [t("Step"), t("Standard, s"), t("Known within, ± s"), t("Any worker, ± s"), t("Repeats"), t("Repeats needed"), t("Mean, s"), t("Median, s"), t("Spread, %"), t("Per repeat"),
    t("Rating"), t("Allowance")], rows);
  $("rated").textContent = t("Rating and allowance: {said}.", practice);
  $("rated").classList.toggle("question", !practice.who);
  const split = VALUES.map(([key, name]) => [name, total.value[key || "not said"]]).filter(([, share]) => share);
  $("planning").textContent = total.pieces_per_hour ? [
    ...(total.unit ? [t("{n} standard minutes for one, in {unit}", { n: num(total.minutes_per_piece, 3), unit: total.unit }),
      t("{n} in one hour, in {unit}", { n: num(total.pieces_per_hour, 1), unit: total.unit })]
      : [t("{n} standard minutes per piece", { n: num(total.minutes_per_piece, 3) }),
        t("{n} pieces per hour", { n: num(total.pieces_per_hour, 0) })]),
    total.added ? t("with {n} s of added work", { n: num(total.added, 2) }) : "",
    ...split.map(([name, share]) => `${name} ${Math.round(100 * share)}%`)].filter(Boolean).join(" · ") : "";
}

const BY = { machine: t("machine"), waiting: t("waiting") };          // nobody rates these

export function drawApprovals(list) {
  $("approvals").replaceChildren(...list.map((a) => {
    const seconds = a.numbers?.standard;
    const li = make("li", a.who
      ? t("{day}: approved by {who}, version {version}", { day: a.day || "?", who: signed(a), version: a.version }) + (seconds ? `, ${num(seconds, 2)} s` : "")
      : t("{day}: ended, because {why}", { day: a.day, why: a.why }));
    if (a.kept) for (const [kind, name] of [["pdf", "PDF"], ["xlsx", "Excel"]]) {
      li.append(" ", make("a", name, { href: `/jobs/${a.job}/approvals/${a.id}.${kind}` }));
    }
    return li;
  }));
  $("history").hidden = !list.length;
}
