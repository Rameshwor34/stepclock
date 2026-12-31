// What a study is good for: comparing two, work at the same time, a whole line, and the settings.
import { $, S, agree, ask, button, make, on, options, row, safely, say, secret, table, video, who } from "./core.mjs";
import { lanesChart, lineChart } from "./charts.mjs";
import { num, t } from "./words.mjs";

const plain = (job) => job.replaceAll("_", " ");
const seconds = (v, digits = 2) => v == null ? "–" : num(v, digits);

// ---- two studies side by side ----
async function loadCompare() {
  const items = [];
  for (const j of S.jobs) {
    items.push([j.job, plain(j.job)]);
    for (let v = j.version - 1; v > 0; v--) items.push([`${j.job}@${v}`, t("{job}, version {v}", { job: plain(j.job), v })]);
    for (const w of await ask(`/jobs/${j.job}/stopwatch`)) {
      items.push([`${j.job}~${w.name}`, t("{job}, stopwatch {name}", { job: plain(j.job), name: w.name })]);
    }
  }
  for (const key of ["shift", "tool", "light", "batch", "experience", "day"]) {
    const values = new Set(S.videos.map((v) => v.facts?.[key]).filter(Boolean));
    if (values.size > 1 && S.job) for (const v of values) items.push([`${S.job.job}#${key}=${v}`, `${plain(S.job.job)}, ${v}`]);
  }
  const form = $("compare-form").elements;
  for (const side of ["before", "after"]) options(form[side], items);
  if (S.job && !form.after.dataset.touched) form.after.value = S.job.job;
}
$("compare-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const { before, after } = Object.fromEntries(new FormData(e.target));
  const c = await ask(`/compare?${new URLSearchParams({ before, after })}`);
  const sign = (v) => v == null ? "–" : (v > 0 ? "+" : "") + num(v, 2);
  const line = (r, name) => row([name, seconds(r.before), seconds(r.after), sign(r.difference), r.range == null ? "–" : `±${num(r.range, 2)}`]);
  table($("compared"), [t("Step"), t("Before, s"), t("After, s"), t("Change, s"), t("Known within, ± s")],
    [...c.steps.map((r) => line(r, r.name)), line(c.whole, t("Whole repeat"))]);
  $("compare-said").textContent = c.whole.range == null ? t("One side has too few repeats to say how sure this is.")
    : c.certain ? t("The change of the whole repeat is larger than its uncertainty.")
      : t("The change of the whole repeat may be chance. More repeats would tell.");
});
$("watch-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const form = e.target.elements, [file] = form.file.files;
  if (!S.job || !file) return;
  await ask(`/jobs/${S.job.job}/stopwatch`, "POST", { name: form.name.value, text: await file.text(), who: who() });
  e.target.reset();
  await loadCompare();
  say(t("The stopwatch times stand in both lists now. They never mix with the ones from video."));
});

// ---- work at the same time ----
async function drawLanes() {
  $("lanes-chart").replaceChildren();
  if (!S.job) return;
  const c = await ask(`/jobs/${S.job.job}/lanes`);
  if (!c) {
    $("lanes-said").textContent = t("This job has one lane, or no repeats of its lanes at the same time yet. Add a machine, the other hand or a second person with New job, and label it in the same video.");
    return;
  }
  const lanes = c.lanes.map((l) => ({ ...l, name: l.lane || plain(l.job) }));
  $("lanes-said").textContent = [t("{n} cycles, {x} s on average.", { n: c.cycles, x: num(c.cycle, 1) }),
    ...lanes.map((l) => t("{name} is busy {share}% of the time.", { name: l.name, share: Math.round(100 * l.share) }))].join(" ");
  $("lanes-chart").replaceChildren(lanesChart(lanes, c.cycle, $("lanes-said").textContent));
}

// ---- a line ----
let moves = [], worked = null;
const stationRows = () => [...$("line-stations").querySelectorAll("tbody tr")];
function station(given = {}) {
  const field = (name, value, words, props = {}) => {
    const e = make("input", undefined, { name, value, ...props });
    e.setAttribute("aria-label", words);
    return e;
  };
  const jobs = make("div");
  const addJob = (one = {}) => {
    const line = make("div", undefined, { className: "bar one-job" }), select = make("select", undefined, { name: "job" });
    options(select, S.jobs.map((j) => [j.job, plain(j.job)]));
    select.setAttribute("aria-label", t("Job"));
    if (one.job) select.value = one.job;
    line.append(select, field("share", Math.round(1000 * (one.share ?? 1)) / 10, t("Share of the pieces, %"), { type: "number", min: 0.1, max: 100, step: "any" }), "%");
    if (jobs.childElementCount) line.append(button("−", () => line.remove(), { title: t("Take this job out") }));
    jobs.append(line);
  };
  (given.jobs ?? [{}]).forEach(addJob);
  const tr = row([field("label", given.label ?? "", t("Name of the station"), { maxLength: 60 }), jobs,
    field("people", given.people ?? 1, t("People"), { type: "number", min: 0.1, step: "any" }),
    button("+", () => addJob({ share: 0.5 }), { title: t("One more job at this station") }),
    button(t("Remove"), () => { tr.remove(); moves = []; })]);
  return tr;
}
const fields = ["takt", "demand", "shift", "breaks", "available", "good"];
function content() {
  const form = $("line-form").elements;
  const number = (name) => form[name].value === "" ? null : Number(form[name].value);
  return { stations: stationRows().map((tr) => ({ label: tr.querySelector("[name=label]").value,
    people: Number(tr.querySelector("[name=people]").value),
    jobs: [...tr.querySelectorAll(".one-job")].map((l) => ({ job: l.querySelector("select").value, share: Number(l.querySelector("input").value) / 100 })) })),
  moves, takt: number("takt"), demand: number("demand"), shift: number("shift"), breaks: number("breaks"),
  available: (number("available") ?? 100) / 100, good: (number("good") ?? 100) / 100 };
}
function fill(given) {
  table($("line-stations"), [t("Station"), t("Jobs"), t("People"), "", ""], (given?.stations ?? [{}, {}]).map(station));
  const form = $("line-form").elements;
  for (const name of fields) {
    const v = given?.[name];
    form[name].value = ["available", "good"].includes(name) ? 100 * (v ?? 1) : v ?? "";
  }
  moves = given?.moves ?? [];
}
function drawLine(b) {
  const name = (s) => s.label || plain(s.job);
  $("line-said").textContent = [
    t("The slowest station is {name}. The line makes {n} pieces per hour at most.", { name: plain(b.slowest), n: num(b.pieces_per_hour, 0) }),
    b.pieces_range ? t("With 95% confidence between {low} and {high}.", { low: num(b.pieces_range[0], 0), high: num(b.pieces_range[1], 0) }) : "",
    t("Balance {n}%.", { n: Math.round(100 * b.balance) }),
    b.takt ? t("Takt {takt} s. The work needs {n} people at least.", { takt: num(b.takt, 1), n: b.least_people }) : "",
    b.drafts.length ? t("Not approved: {jobs}.", { jobs: b.drafts.map(plain).join(", ") }) : ""].filter(Boolean).join(" ");
  const chart = lineChart(b.stations.map((s) => ({ ...s, name: name(s) })), b.takt, $("line-said").textContent);
  const fits = { yes: t("yes"), no: t("no"), "cannot say": t("cannot say") };
  const one = make("table"), box = make("div", undefined, { className: "scroll", tabIndex: 0, role: "region", ariaLabel: t("Table") });
  table(one, [t("Station"), t("Seconds between pieces"), t("Load, %"), t("Fits the takt"), t("Steps")], b.stations.map((s, i) => {
    const steps = make("div", undefined, { className: "steps-here" });
    for (const x of s.steps) {
      const select = make("select", undefined, {});
      options(select, [["", `${x.name} ${num(x.seconds, 1)} s`], ...b.stations.map((o, k) => [String(k), `→ ${name(o)}`]).filter((_, k) => k !== i)]);
      select.setAttribute("aria-label", t("Move {step} to another station", { step: x.name }));
      select.onchange = safely(async () => {
        const before = moves;
        moves = [...moves.filter((m) => m.job !== x.job || m.step !== x.step), { job: x.job, step: x.step, to: Number(select.value) }];
        try { await workOut(); } catch (e) { moves = before; select.value = ""; throw e; }
      });
      steps.append(select);
    }
    return row([name(s), num(s.pace, 2), Math.round(100 * s.load), s.fits ? fits[s.fits] : "–", steps]);
  }));
  box.append(one);
  $("line-chart").replaceChildren(chart, box, ...(moves.length ? [button(t("Put all steps back"), safely(async () => { moves = []; await workOut(); }))] : []));
}
async function workOut() { worked = await ask("/lines/try", "POST", content()); drawLine(worked); }

async function loadLines(choose) {
  const lines = await ask("/lines");
  options($("line-saved"), [["", t("a new line")], ...lines.map((l) => [l.name, `${l.name}, ${l.approved_by ? t("approved by {who}", { who: l.approved_by }) : t("draft")}`])]);
  if (choose !== undefined) $("line-saved").value = choose;
  const now = lines.find((l) => l.name === $("line-saved").value);
  $("line-form").elements.name.value = now?.name ?? "";
  for (const kind of ["xlsx", "pdf"]) {
    $(`line-${kind}`).hidden = !now;
    if (now) $(`line-${kind}`).href = `/lines/${encodeURIComponent(now.name)}.${kind}`;
  }
  $("approve-line").disabled = !now;
  return now;
}
$("line-saved").onchange = safely(async () => {
  const now = await loadLines($("line-saved").value);
  fill(now?.content);
  $("line-chart").replaceChildren();
  $("line-said").textContent = "";
  if (now) await workOut();
});
$("add-station").onclick = () => $("line-stations").querySelector("tbody").append(station());
$("line-form").onsubmit = safely(async (e) => { e.preventDefault(); await workOut(); });
$("save-line").onclick = safely(async () => {
  const name = $("line-form").elements.name.value.trim();
  if (!name) { $("line-form").elements.name.focus(); throw new Error(t("Give the line a name")); }
  await ask(`/lines/${encodeURIComponent(name)}`, "PUT", { content: content(), who: who() });
  await loadLines(name);
  await workOut();
  say(t("Saved. An earlier version of this line stays in the study."));
});
$("approve-line").onclick = safely(async () => {
  const name = $("line-saved").value;
  if (worked?.drafts.length && !await agree(t("Some jobs of this line are not approved. Approve the line all the same?"))) return;
  await ask(`/lines/${encodeURIComponent(name)}/approve`, "POST", { who: who() });
  await loadLines(name);
});

// ---- take along and work with others ----
function drawShare() {
  const job = S.job?.job, there = job && video();
  $("task").toggleAttribute("href", false);
  if (there) $("task").href = `/jobs/${job}/task.zip?video=${video()}`;
  if (job) $("answers").href = `/jobs/${job}/answers.json`;
}
$("pack").onclick = safely(async () => {
  const line = $("pack-far");
  $("pack").disabled = true;
  try {
    await ask(`/study/pack?videos=${$("pack-videos").checked}`, "POST");
    for (;;) {
      const d = await ask("/computer/pack");
      if (d.state === "failed") throw new Error(d.tell);
      if (d.state === "ready") break;
      line.replaceChildren(make("progress", "", { max: d.total || 1, value: d.done }));
      await new Promise((r) => setTimeout(r, 500));
    }
    line.replaceChildren(make("a", t("Save the file"), { href: "/study.zip", download: "", className: "button" }), " ",
      t("It is offered once, because it is a second copy of everything."));
  } catch (e) { line.replaceChildren(); throw e; } finally { $("pack").disabled = false; }
});
$("take-answers").onchange = safely(async (e) => {
  const [file] = e.target.files;
  if (!file) return;
  let given;
  try { given = JSON.parse(await file.text()); } catch { throw new Error(t("this is no file with the answers of a second person")); }
  e.target.value = "";
  const r = await ask("/answers", "POST", given);
  await on.refresh();
  say(t("Video {video}: {new} new repeats, {moved} moved edges.", r));
});
$("unpack-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const form = e.target.elements;
  say(t("Copying and checking. Keep this page open."));
  const r = await fetch(`/study/unpack?${new URLSearchParams({ folder: form.folder.value.trim() })}`, { method: "POST", body: form.file.files[0] });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? t("Something went wrong (code {status})", { status: r.status }));
  say(t("Everything arrived whole. Close Stepclock and open it again, and it opens this folder. Your study of now stays where it is."));
});

// ---- settings ----
async function loadSettings() {
  const s = await ask("/settings"), form = $("settings-form").elements;
  form.company.value = s.company;
  form.paper.value = s.paper;
  form.lines.value = s.lines;
  $("set-pin").textContent = s.pin ? t("Change the PIN") : t("Ask for a PIN before approving");
  $("drop-pin").hidden = !s.pin;
  $("own-said").textContent = [s.logo ? t("A logo is there.") : "", s.form ? t("A form is there. Review offers it filled in, under Other files.") : ""].filter(Boolean).join(" ");
}
$("settings-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const given = Object.fromEntries(new FormData(e.target));
  await ask("/settings", "PUT", { ...given, lines: Number(given.lines), who: who() });
  say(t("Saved."));
});
$("set-pin").onclick = safely(async () => {
  const fresh = await secret(t("Choose a PIN with 4 signs or more. Write it down somewhere safe, because nobody can read it from the study."));
  if (fresh === null) return;
  const r = await ask("/pin", "PUT", { new: fresh, who: who() });
  await loadSettings();
  say(r.tell);
});
$("drop-pin").onclick = safely(async () => {
  const r = await ask("/pin", "PUT", { new: "", who: who() });
  await loadSettings();
  say(r.tell);
});
for (const what of ["logo", "form"]) {
  $(`own-${what}`).onchange = safely(async (e) => {
    const [file] = e.target.files;
    if (!file) return;
    const r = await fetch(`/settings/${what}?${new URLSearchParams({ who: who() })}`, { method: "PUT", body: file });
    e.target.value = "";
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? t("Something went wrong (code {status})", { status: r.status }));
    await loadSettings();
  });
}

const parts = { compare: loadCompare, lanes: drawLanes, line: async () => { if (!stationRows().length) { fill((await loadLines())?.content); } }, settings: loadSettings, share: async () => drawShare() };
for (const [id, load] of Object.entries(parts)) $(id).ontoggle = safely(async () => { if ($(id).open) await load(); }, true);
/** Only what is open is loaded, because most people come for one of these. */
export async function showResults() {
  const s = await ask(`/jobs/${S.job.job}/spent`);
  $("spent").textContent = s.minutes ? t("You worked {minutes} minutes on this job here. Its {repeats} counted repeats last {watched} minutes, so a stopwatch takes that long or longer.",
    { minutes: num(s.minutes, 0), repeats: s.repeats, watched: num(s.watched, 0) }) : "";
  for (const [id, load] of Object.entries(parts)) if ($(id).open) await load();
}
on.results = showResults;
