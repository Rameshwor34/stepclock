import { Labeller, clock, nearest, reviewQueue, shown } from "./labels.mjs";
import { brief, language, num, remember, t, useLanguage } from "./words.mjs";

const $ = (id) => document.getElementById(id);
const PICTURE = 1 / 15;         // the program reads 15 pictures a second
const HALF = 30;                // seconds that the strip shows on each side
const player = $("player");
const languages = await useLanguage();          // before anything here writes a text
let mode = "label", jobs = [], job = null, repeats = [], queue = [], current = null;
let labeller = null, stopAt = null;

// ---- small helpers ----
function say(text) { $("message").textContent = text; }

async function ask(path, method = "GET", body) {
  const r = await fetch(path, { method, headers: { "content-type": "application/json" },
    body: body && JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : t("Some of this is not filled in"));
  }
  return data;
}

// Run something, and show what went wrong in words instead of losing it in the console.
// quiet: opening a part of the page must not wipe the message that sent you there.
const safely = (f, quiet = false) => async (...args) => {
  try { if (!quiet) say(""); await f(...args); } catch (e) { say(e.message); }
};

function make(tag, text, props = {}) {
  const e = Object.assign(document.createElement(tag), props);
  if (text !== undefined) e.textContent = text;
  return e;
}

function options(select, items) {
  const old = select.value;
  select.replaceChildren(...items.map(([value, text]) => make("option", text, { value })));
  if (items.some(([v]) => String(v) === old)) select.value = old;
}

const video = () => $("video").value;
const now = () => Math.round(player.currentTime * 1000) / 1000;

function who() {
  const w = $("who").value.trim();
  if (!w) { $("who").focus(); throw new Error(t("Type your initials first, so later you know who decided")); }
  localStorage.setItem("who", w);
  return w;
}

function jump(t) {
  player.pause();
  stopAt = null;
  player.currentTime = Math.max(0, t);
}

// ---- loading ----
async function loadVideos() {
  const list = await ask("/videos");
  options($("video"), list.map((v) => [v.id, `${v.id}  ${v.path}${v.state === "ready" ? "" : `  (${v.state === "failed" ? t("failed") : t("working")})`}`]));
  if (!list.length) await firstStart();
  return list;
}

async function firstStart() {
  const missing = (await ask("/computer")).filter((r) => !r.ok && (GET[r.id] || r.id === "ffmpeg"));
  if (missing.length) {
    $("computer").open = true;
    return say(t("Welcome. First get what is missing. It is listed under This computer."));
  }
  say(t("No video yet. Choose one below the player."));
  $("add").open = true;
}

async function loadJobs() {
  jobs = await ask("/jobs");
  options($("job"), jobs.map((j) => [j.job, j.job.replaceAll("_", " ")]));
  if (!jobs.length) say(t("Choose New job to define the steps and their end cues."));
}

function useVideo() {
  if (video()) player.src = `/videos/${video()}/file`;
  return refresh();
}

function useJob() {
  current = null;
  job = jobs.find((j) => j.job === $("job").value) ?? null;
  if (!job) return;
  labeller = new Labeller(job.steps);
  $("starts").textContent = t("A repeat starts: {cue}", { cue: job.repeat_starts });
  options($("reason"), [...job.odd_when.map((x) => [x, x]), ["something else", t("something else")]]);
  $("pdf").href = `/jobs/${job.job}/sheet.pdf`;
  $("sheet").href = `/jobs/${job.job}/sheet.xlsx`;
  drawSteps();
  return refresh();
}

let revision = 0;
async function refresh() {
  const request = ++revision;
  if (!job || !video()) return;
  const blind = mode === "label";
  const round = blind ? $("round").value : 1;
  // A second person must not see the first person's times, not even for a moment.
  const list = blind && !round ? [] : await ask(`/videos/${video()}/repeats?job=${job.job}&blind=${blind}&round=${round}`);
  if (request !== revision) return;
  repeats = list;
  queue = reviewQueue(repeats);
  if (current) current = queue.find((e) => e.step === current.step && e.repeat.id === current.repeat.id) ?? null;
  drawLabels();
  drawQueue();
  drawSteps();
  drawStrip();
  if (!blind) {
    const data = await ask(`/jobs/${job.job}/summary`);
    if (request === revision) drawSummary(data);
  }
  const state = await ask(`/jobs/${job.job}/ready`);
  if (request === revision) drawPlan(state);
  const second = blind && round && $("split").value === "exam"
    ? await ask(`/videos/${video()}/look-again?job=${job.job}&round=${round}`) : { places: [] };
  if (request === revision) drawPlaces(second.places);
}

// Two people label the exam. Both see where they are far apart, and neither sees the other answer.
function drawPlaces(places) {
  $("look").hidden = !places.length;
  $("places").replaceChildren(...places.map((p) => {
    const step = job.steps.find((s) => s.id === p.step);
    const what = p.step === 0 ? t("start of the repeat") : step ? t("end of {step}", { step: step.name }) : t("a repeat");
    const li = make("li", `${t("About {at}, {what}: {why}", { at: clock(p.at).slice(0, -3), what, why: p.why })} `);
    const go = make("button", t("Go there"), { type: "button" });
    go.onclick = () => jump(p.at - 2);
    li.append(go);
    if (p.edge) {
      const here = make("button", t("My edge is here"), { type: "button" });
      here.onclick = safely(async () => {
        await ask(`/edges/${p.edge}`, "PATCH", { seconds: now(), who: who() });
        const { places } = await ask(`/videos/${video()}/look-again?job=${job.job}&round=${$("round").value}`);
        await refresh();
        if (places.some((q) => q.at === p.at && q.step === p.step)) {
          throw new Error(t("Only the person who made this labelling can answer here. Check your initials"));
        }
      });
      li.append(here);
    }
    return li;
  }));
}

// What the first test still needs, so nobody has to count or remember the order.
let plan = null;
function drawPlan(state) {
  plan = state;
  $("progress").textContent = state.opened ? t("First test: the exam was opened")
    : `${t("First test")}: ${state.rows.slice(0, 4).map((r) => t("{name} {have} of {need}", r)).join(" · ")}`;
  $("plan-rows").replaceChildren(...state.rows.map((r) =>
    make("li", `${r.name}: ${r.tell}`, { className: r.ok ? "ok" : "" })));
  $("again").textContent = state.again.map(([v, a, b]) =>
    t("Label again in video {v}, from {a} to {b}.", { v, a: clock(a).slice(0, -3), b: clock(b).slice(0, -3) })).join(" ");
  $("open-exam").disabled = !state.ready;
}

const VALUES = [["adds value", t("Adds value")], ["needed", t("Needed, adds no value")], ["waste", t("Waste")],
  ["", t("Not said")]];

function drawSummary({ approved_by, normal, excluded, steps, total, error_unknown, practice }) {
  const status = approved_by ? t("Approved by {who}", { who: approved_by }) : t("Draft");
  $("totals").textContent = [status, t("{n} normal repeats", { n: normal }), t("{n} excluded", { n: excluded })].join(" · ");
  const seconds = (v) => v == null ? "–" : num(v, 2);
  const range = (v) => v == null ? "–" : `±${num(v, 2)}`;
  const rows = steps.map((s) => {
    const tr = make("tr");
    tr.classList.toggle("short", s.needed === null || s.n < s.needed);
    const values = [s.name, seconds(s.standard), range(s.range), range(s.anyone), s.n, s.needed ?? "–", seconds(s.mean), seconds(s.median),
      s.spread_pct == null ? "–" : num(s.spread_pct, 1), s.n && s.per < 1 ? num(s.per, 2) : "1",
      s.by === "machine" ? t("machine") : num(s.rating, 2), `${brief(100 * s.allowance, 1)}%`];
    tr.append(...values.map((v) => make("td", v)));
    return tr;
  });
  const sum = make("tr");
  sum.append(...[t("Whole repeat"), seconds(total.standard), range(total.range), range(total.anyone), "", "", "", "", "", "", "", ""].map((v) => make("td", v)));
  rows.push(sum);
  $("untested").hidden = !error_unknown;
  $("untested").textContent = error_unknown ? t("How sure these times are is unknown: {why}.", { why: error_unknown }) : "";
  table($("stats"), [t("Step"), t("Standard, s"), t("Within, ± s"), t("Any worker, ± s"), t("Have"), t("Need"), t("Mean, s"), t("Median, s"), t("Spread, %"), t("Per repeat"),
    t("Rating"), t("Allowance")], rows);
  $("rated").textContent = t("Rating and allowance: {said}.", practice);
  $("rated").classList.toggle("question", !practice.who);
  const split = VALUES.map(([key, name]) => [name, total.value[key || "not said"]]).filter(([, share]) => share);
  $("planning").textContent = total.pieces_per_hour ? [
    t("{n} standard minutes per piece", { n: num(total.minutes_per_piece, 3) }),
    t("{n} pieces per hour", { n: num(total.pieces_per_hour, 0) }),
    ...split.map(([name, share]) => `${name} ${Math.round(100 * share)}%`)].join(" · ") : "";
}

// ---- drawing ----
function drawSteps() {
  if (!job) return;
  const next = labeller.start === null ? null : labeller.next;
  $("steps").replaceChildren(...job.steps.map((s) => {
    const b = make("button");
    b.append(make("kbd", s.id), make("span", s.name),
      make("span", s.id in labeller.ends ? clock(labeller.ends[s.id]) : ""),
      make("small", t("ends: {cue}", { cue: s.ends })));
    b.classList.toggle("next", next?.id === s.id);
    b.onclick = () => mark(s.id);
    const li = make("li");
    li.append(b);
    return li;
  }));
  $("begin").classList.toggle("next", labeller.start === null);
}

const SPLIT = { learn: t("learning"), tune: t("tuning"), exam: t("the exam"), work: "" };
const KIND = { odd: t("odd"), unfinished: t("unfinished") };
const times = (r) => r.edges.slice(1).map((e, i) => num(e.seconds - r.edges[i].seconds, 2));

function table(target, head, rows) {
  const tr = make("tr");
  tr.append(...head.map((h) => make("th", h)));
  const thead = make("thead"), tbody = make("tbody");
  thead.append(tr);
  tbody.append(...rows);
  target.replaceChildren(thead, tbody);
}

function drawLabels() {
  if (!job) return;
  const rows = repeats.map((r) => {
    const tr = make("tr");
    const remove = make("button", t("Remove"));
    remove.onclick = safely(async (e) => {
      e.stopPropagation();
      await ask(`/repeats/${r.id}`, "DELETE");
      await refresh();
    });
    const last = make("td");
    last.append(remove);
    const byStep = Object.fromEntries(r.edges.slice(1).map((e, i) => [e.step, times(r)[i]]));
    tr.append(make("td", clock(r.start)), make("td", r.kind === "normal" ? SPLIT[r.split] : KIND[r.kind]),
      ...job.steps.map((s) => make("td", byStep[s.id] ?? "")), last);
    tr.onclick = () => jump(r.start);
    return tr;
  });
  table($("labels"), [t("Start"), t("For"), ...job.steps.map((s) => `${s.id}, s`), ""], rows);
}

const stepName = (id) => job.steps.find((s) => s.id === id)?.name ?? id;
const edgeName = (e) => e.step === 0 ? t("Start of the repeat") : t("End of {step}", { step: stepName(e.step) });
// The program keeps this one in English, because it lies in the study and not only on the page.
const doubted = (reason) => Number(reason?.match(/^Check for step (\d+): /)?.[1]) || null;
const question = (id) => t("Check for step {id}: {step}", { id, step: stepName(id) });
const UNLIKE = "Does not look like your labelled repeats";          // the same words as in work.py

function drawQueue() {
  if (!job) return;
  table($("queue"), [t("Edge"), t("At"), t("Doubt, s")], queue.slice(0, 200).map((e) => {
    const tr = make("tr");
    const step = doubted(e.repeat.reason), note = step ? question(step) : e.repeat.reason === UNLIKE ? t("Does not look like your labelled repeats") : "";
    const label = make("td", edgeName(e));
    if (note) label.append(make("small", note, { className: "question" }));
    tr.append(label, make("td", clock(e.seconds)),
      make("td", e.doubt === null ? (e.source === "person" ? t("set by you") : "") : num(e.doubt, 2),
        { className: "doubt" }));
    tr.classList.toggle("current", e.id === current?.id);
    tr.onclick = () => choose(e);
    return tr;
  }));
  const left = new Set(queue.map((e) => e.repeat.id)).size;
  const reason = current?.repeat.reason ?? "", step = doubted(reason);
  $("question").textContent = step
    ? t("{question}. Was it skipped? Review before accepting.", { question: question(step) })
    : reason === UNLIKE ? t("Does not look like your labelled repeats. Is it this job at all?") : reason;
  $("divide").disabled = $("dismiss").disabled = !current;
  $("now").textContent = current ? t("{edge}, at {at}", { edge: edgeName(current), at: clock(current.seconds) })
    : left ? t("{n} repeats to check. The most doubtful edge comes first.", { n: left })
      : t("Nothing to check. Press Learn after you have labelled some repeats.");
}

function drawStrip() {
  const t = player.currentTime, at = (s) => 50 + (50 * (s - t)) / HALF;
  const bits = shown(repeats, t - HALF, t + HALF).flatMap((r) => r.edges.slice(1).map((e, i) => {
    const a = at(r.edges[i].seconds), s = make("span", e.step);
    s.style.left = `${a}%`;
    s.style.width = `${at(e.seconds) - a}%`;
    s.style.setProperty("--deep", `${15 + 45 * (e.step % 2)}%`);
    s.classList.toggle("guess", r.source === "model" && !r.approved);
    s.classList.toggle("odd", r.kind !== "normal");
    return s;
  }));
  $("strip").replaceChildren(...bits, make("i"));
  $("time").textContent = clock(t);
}

// ---- labelling ----
async function send(done) {
  await ask(`/videos/${video()}/repeats`, "POST", { ...done, job: job.job, who: who(),
    split: $("split").value, round: Number($("round").value) });
  await refresh();
}

// The server may refuse a repeat. Then the marks come back, so no work is lost.
async function closing(f) {
  const before = { start: labeller.start, ends: { ...labeller.ends } };
  try {
    const done = f();
    if (done) await send(done);
  } catch (e) {
    Object.assign(labeller, before);
    throw e;
  } finally {
    drawSteps();
  }
}

const mark = safely(async (id) => {
  if (!job.steps.some((s) => s.id === id)) return;
  who();
  await closing(() => labeller.mark(id, now()));
});
const begin = safely(async () => {
  if (!$("round").value) {
    $("round").focus();
    throw new Error(t("Choose first or second labelling. A second labelling hides the first one"));
  }
  labeller.begin(now());
  drawSteps();
});
const undo = safely(async () => { labeller.undo(); drawSteps(); });
const odd = safely(async () => {
  who();
  await closing(() => labeller.closeOdd(now(), $("reason").value));
});

// ---- reviewing ----
function choose(e) {
  current = e ?? null;
  if (current) jump(current.seconds);
  drawQueue();
}
const next = () => {
  const i = queue.findIndex((e) => e.id === current?.id);
  choose(queue[i + 1] ?? queue[0]);
};
const around = () => {
  if (!current) return;
  jump(current.seconds - 1);
  stopAt = current.seconds + 1;
  player.play();
};
const here = safely(async () => {
  // Without a chosen edge, take the one next to the picture.
  const e = current ?? nearest(queue, now());
  if (!e) return;
  await ask(`/edges/${e.id}`, "PATCH", { seconds: now(), who: who() });
  current = e;
  await refresh();
});
const settle = (body) => safely(async () => {
  if (!current) return;
  await ask(`/repeats/${current.repeat.id}`, "PATCH", body);
  current = null;
  await refresh();
  next();
});
const accept = settle({ approved: true });
const strange = settle({ approved: true, kind: "odd", reason: "marked in review" });
const revise = (split) => safely(async () => {
  if (!current) return;
  const at = split ? now() : null;
  const id = current.repeat.id;
  player.pause();
  const prompt = split ? t("Split this guess at {at}? Check both new sets of edges.", { at: clock(at) })
    : t("Remove this false detection from the review queue?");
  if (!window.confirm(prompt)) return;
  const { proposals } = await ask(`/repeats/${id}/revise`, "POST", { who: who(), at });
  current = null;
  await refresh();
  choose(queue.find((edge) => edge.repeat.id === proposals[0]) ?? queue[0]);
});
const divide = revise(true), dismiss = revise(false);

const openExam = safely(async () => {
  if (!window.confirm(t("The exam opens once for these repeats. Open it now?"))) return;
  $("open-exam").disabled = true;
  say(t("The exam is running. This can take a few minutes."));
  const { report } = await ask(`/jobs/${job.job}/exam`, "POST");
  $("report").textContent = report;
  $("report").hidden = false;
  await refresh();
  say(report.split("\n")[0].replace("# ", ""));
});

const learn = safely(async () => {
  const blind = plan && !plan.opened && plan.rows.some((r) => r.id === "Exam" && !r.ok);
  if (blind && !window.confirm(
    t("The exam repeats are not all labelled yet. Exam labels that you make after learning do not count, because they are not blind. Learn anyway?"))) return;
  $("learn").disabled = true;
  say(t("Learning from your labels. This can take a minute."));
  try {
    const r = await ask(`/jobs/${job.job}/learn`, "POST", {});
    current = null;
    await refresh();
    say([t("Learned from {learned_from} repeats and found {repeats_found} more. Check them below.", r),
      r.not_this_job.length ? t("Nothing was added to video {videos}, which seems to show another job.", { videos: r.not_this_job.join(", ") }) : "",
    ].filter(Boolean).join(" "));
  } finally { $("learn").disabled = false; }
});
const approve = safely(async () => {
  const r = await ask(`/jobs/${job.job}/approve`, "POST", { who: who() });
  await refresh();
  say(t("The sheet now says: approved by {approved_by}.", r));
});

// ---- rating and allowance ----
const FACTS = ["operation", "workplace", "conditions", "filmed", "allowance_from"];
const RATE = [t("Step"), t("Done"), t("Rating, %"), t("Allowance, %"), t("Once in … repeats"), t("Value")];
const percent = (share) => String(+(100 * share).toFixed(2));

function rateRow(step, rule) {
  const input = (name, value, props) => make("input", undefined, { name, value, type: "number", step: "any", ...props });
  const select = (name, items, value) => {
    const e = make("select", undefined, { name });
    options(e, items);
    e.value = value;
    return e;
  };
  const share = (value) => value == null ? "" : percent(value);
  const rating = input("rating", share(rule.rating), { required: true, placeholder: "100 = " + t("normal pace") });
  const by = select("by", [["hand", t("by hand")], ["machine", t("machine")]], rule.by);
  by.onchange = () => { rating.disabled = by.value === "machine"; if (rating.disabled) rating.value = "100"; else if (rule.rating == null) rating.value = ""; };
  by.onchange();
  const every = step.may_skip ? input("every", rule.every ?? "", { min: 1, placeholder: t("as in the video") }) : "";
  const cells = [step.name, by, rating, input("allowance", share(rule.allowance), { required: true }), every,
    select("value", VALUES, rule.value)];
  const tr = make("tr");
  tr.append(...cells.map((c) => { const td = make("td"); td.append(c); return td; }));
  tr.querySelectorAll("[name]").forEach((e) => {
    e.setAttribute("aria-label", `${step.name}: ${RATE[[...tr.children].indexOf(e.parentElement)]}`);
  });
  return tr;
}

const rate = safely(async () => {
  who();
  const now = await ask(`/jobs/${job.job}/practice`);
  const form = $("rate-form");
  // Empty until a person has decided. A value that was there already would look like a judgement.
  const rule = { rating: null, allowance: null, by: "hand", every: null, value: "" };
  table($("rate-steps"), RATE,
    job.steps.map((s) => rateRow(s, now.who ? now.steps[s.id] ?? rule : rule)));
  form.elements.pieces.value = now.pieces;
  for (const f of FACTS) form.elements[f].value = now.facts[f] ?? "";
  $("rate-error").textContent = "";
  $("rate-dialog").showModal();
});
$("cancel-rate").onclick = () => $("rate-dialog").close();
$("rate-form").onsubmit = async (e) => {
  e.preventDefault();
  const form = $("rate-form"), steps = {};
  const share = (text) => text === "" ? null : Math.round(Number(text) * 100) / 1e4;
  [...$("rate-steps").querySelectorAll("tbody tr")].forEach((tr, i) => {
    const of = (name) => tr.querySelector(`[name=${name}]`)?.value;
    steps[job.steps[i].id] = { by: of("by"), rating: share(of("rating")), allowance: share(of("allowance")),
      every: of("every") ? Number(of("every")) : null, value: of("value") };
  });
  try {
    await ask(`/jobs/${job.job}/practice`, "PUT", { who: who(), entered: { steps, pieces: Number(form.elements.pieces.value),
      facts: Object.fromEntries(FACTS.map((f) => [f, form.elements[f].value.trim()]).filter(([, v]) => v)) } });
    $("rate-dialog").close();
    await refresh();
    say(t("Saved. The sheet is a draft until someone approves it."));
  } catch (error) { $("rate-error").textContent = error.message; }
};

// ---- create a job without leaving the video ----
const dialog = $("job-dialog");
const stepList = $("job-steps");
function appendStep() {
  const row = make("div", undefined, { className: "job-step" });
  const field = (name, placeholder, maxLength) => {
    const input = make("input", undefined, { name, placeholder, maxLength, required: true });
    input.setAttribute("aria-label", placeholder);
    return input;
  };
  const remove = make("button", t("Remove"), { type: "button" });
  remove.onclick = () => { if (stepList.childElementCount > 1) row.remove(); };
  const optional = make("label");
  optional.append(make("input", undefined, { type: "checkbox", name: "optional" }), ` ${t("Optional")}`);
  row.append(field("name", t("Step name"), 80), field("ends", t("Visible end cue"), 300), optional, remove);
  stepList.append(row);
  return row.querySelector("input");
}
let changing = null;            // the sheet that is being changed, or null for a new job
function openSheet(sheet) {
  changing = sheet;
  const form = $("job-form");
  player.pause();
  form.reset();
  $("job-error").textContent = "";
  $("job-title").textContent = sheet ? t("Change the steps") : t("Create a step sheet");
  $("job-note").textContent = sheet
    ? t("This becomes version {next}. Labels of version {now} are kept but no longer count, so you label again.",
      { next: sheet.version + 1, now: sheet.version }) : "";
  form.elements.code.readOnly = Boolean(sheet);
  stepList.replaceChildren();
  if (sheet) {
    form.elements.code.value = sheet.job;
    form.elements.starts.value = sheet.repeat_starts;
    form.elements.reasons.value = sheet.odd_when.join("\n");
  }
  for (const s of sheet?.steps ?? [null, null]) {
    appendStep();
    if (!s) continue;
    const row = stepList.lastElementChild;
    row.querySelector("[name=name]").value = s.name;
    row.querySelector("[name=ends]").value = s.ends;
    row.querySelector("[name=optional]").checked = s.may_skip;
  }
  dialog.showModal();
}
$("new-job").onclick = () => openSheet(null);
$("edit-job").onclick = () => { if (job) openSheet(job); else say(t("Choose New job first.")); };
$("append-step").onclick = () => appendStep().focus();
$("cancel-job").onclick = () => dialog.close();
$("job-form").onsubmit = async (e) => {
  e.preventDefault();
  const data = new FormData(e.target);
  const code = data.get("code");
  const steps = [...stepList.children].map((row, i) => ({
    id: i + 1, name: row.querySelector("[name=name]").value.trim(),
    ends: row.querySelector("[name=ends]").value.trim(),
    may_skip: row.querySelector("[name=optional]").checked,
  }));
  $("save-job").disabled = true;
  try {
    if (!changing && jobs.some((j) => j.job === code)) throw new Error(t("That job code is already in use."));
    if (steps.at(-1).may_skip) throw new Error(t("The last step must mark the end of the repeat."));
    await ask(`/jobs/${code}`, "PUT", {
      job: code, version: changing ? changing.version + 1 : 1, repeat_starts: data.get("starts").trim(), steps,
      odd_when: data.get("reasons").split(/\r?\n/).map((s) => s.trim()).filter(Boolean),
    });
    await loadJobs();
    $("job").value = code;
    dialog.close();
    mode = "label";
    await useJob();
    await setMode(mode);
    if (!video()) say(t("Add a reviewed video below the player to start labelling."));
    else if (changing) say(t("Saved as version {n}. Label the repeats again.", { n: changing.version + 1 }));
  } catch (error) { $("job-error").textContent = error.message; }
  finally { $("save-job").disabled = false; }
};

// ---- buttons and keys ----
const setMode = safely(async (m) => {
  mode = m;
  for (const k of ["label", "review"]) {
    $(`mode-${k}`).setAttribute("aria-pressed", k === m);
    $(`${k}-side`).hidden = k !== m;
  }
  await refresh();
});
const play = () => { stopAt = null; if (player.paused) player.play(); else player.pause(); };
const move = (by) => jump(player.currentTime + by);

const clicks = { play, begin, odd, undo, learn, rate, approve, around, here, accept, next, strange, divide, dismiss,
  "open-exam": openExam };
for (const [id, f] of Object.entries(clicks)) $(id).onclick = () => f();
$("mode-label").onclick = () => setMode("label");
$("mode-review").onclick = () => setMode("review");
$("speed").onchange = () => { player.playbackRate = Number($("speed").value); };
$("video").onchange = safely(async () => { useJob(); await useVideo(); });
$("job").onchange = safely(async () => useJob());
$("split").onchange = safely(async () => refresh());
$("round").onchange = safely(async () => {
  const second = $("round").value === "2";
  if (job) labeller = new Labeller(job.steps);
  $("mode-review").disabled = second;
  $("mode-review").title = second ? t("Review shows the first labelling") : "";
  await refresh();
});
player.ontimeupdate = player.onseeked = drawStrip;
player.onloadeddata = () => { player.playbackRate = Number($("speed").value); };

// ---- bring a video in ----
// Here and not in a new window: that one opens in the normal browser, which does not have the key.
function watch(name) {
  $("copy-name").textContent = name;
  $("copy-video").src = `/files/${encodeURIComponent(name)}`;
  $("copy-dialog").showModal();
}
$("copy-close").onclick = () => $("copy-dialog").close();
$("copy-dialog").onclose = () => { $("copy-video").removeAttribute("src"); $("copy-video").load(); };

async function drawWaiting() {
  const files = await ask("/files");
  $("waiting").replaceChildren(...files.map((f) => {
    const li = make("li");
    li.append(make("strong", f.name));
    if (f.state === "ready") {
      const use = make("button", t("Use this one"), { type: "button" });
      use.onclick = () => { $("add-form").elements.path.value = f.path; $("add-form").elements.consent.focus(); };
      const look = make("button", t("Watch"), { type: "button" });
      look.onclick = () => watch(f.name);
      li.append(look, use);
    }
    const tell = f.state === "arriving" ? t("Arriving.") : f.state === "blurring" ? t("Blurring. This can take several minutes.") : f.tell;
    if (tell) li.append(make("small", tell, { className: f.state === "failed" ? "question" : "hint" }));
    return li;
  }));
  return files.some((f) => ["arriving", "blurring"].includes(f.state));
}

async function followWaiting() {
  while (await drawWaiting()) await new Promise((r) => setTimeout(r, 1500));
}

$("bring-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const file = $("pick").files[0];
  if (!file) return;
  $("bring").disabled = true;
  say(t("Copying the video. Keep this page open."));
  try {
    const where = new URLSearchParams({ name: file.name, blur: $("hide").checked });
    const r = await fetch(`/files?${where}`, { method: "POST", body: file });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : t("The video could not be copied"));
    say("");
    $("bring-form").reset();
    await followWaiting();
  } finally { $("bring").disabled = false; }
});
$("add").ontoggle = safely(async () => { if ($("add").open) await followWaiting(); }, true);
// ---- a phone on the same Wi-Fi ----
function drawPhone(info) {
  $("phone-on").hidden = info.on;
  $("phone-open").hidden = !info.on;
  $("phone-why").textContent = info.why ?? "";
  if (!info.on) return;
  $("phone-host").textContent = info.address.split("/#")[0];
  $("phone-print").textContent = info.fingerprint;
  $("phone-qr").src = `/phone/qr.svg?${Date.now()}`;           // each time it is turned on, a new code
}
const followPhone = safely(async () => {
  // What the phone sends shows up below without a click, as long as this is allowed.
  for (;;) {
    const info = await ask("/phone");
    if (!info.on) return drawPhone(info);
    await drawWaiting();
    await new Promise((r) => setTimeout(r, 3000));
  }
});
$("phone-on").onclick = safely(async () => { drawPhone(await ask("/phone", "POST")); followPhone(); });
$("phone-off").onclick = safely(async () => { drawPhone(await ask("/phone", "DELETE")); });
$("phone").ontoggle = safely(async () => {
  const info = await ask("/phone");
  drawPhone(info);
  if ($("phone").open && info.on) followPhone();
});

// What the program can download by itself, with one click of the person at the page.
const GET = { weights: ["weights", t("Get the video model")],
  "face detector": ["detector", t("Get the face detector (0.2 MB)")],
  "blurred copies": ["copies", t("Blur them again (all labels stay)")] };

async function followDownload(what, line) {
  for (;;) {
    const d = await ask(`/computer/${what}`);
    if (d.state === "failed") throw new Error(t("{why}. Click again to go on where it stopped", { why: d.tell }));
    if (d.state !== "working") return;
    const far = what === "copies" ? t("{done} of {total} videos", d)
      : t("{done} of {total} GB", { done: num(d.done / 1e9, 2), total: num(d.total / 1e9, 2) });
    line.replaceChildren(d.total ? make("progress", "", { max: 1, value: d.done / d.total }) : "", ` ${d.total ? far : t("Starting")}`);
    await new Promise((r) => setTimeout(r, 1000));
  }
}

const drawComputer = safely(async () => {
  if (!$("computer").open) return;
  $("computer-rows").replaceChildren(make("li", t("Looking. This can take a moment.")));
  const rows = await ask("/computer");
  $("computer-rows").replaceChildren(...rows.map((r) => {
    const li = make("li", `${r.name}: ${r.tell}`, { className: r.ok ? "ok" : "" });
    if (r.ok || !GET[r.id]) return li;
    const [what, words] = GET[r.id];
    const button = make("button", words, { type: "button" }), line = make("small", "");
    const get = (order) => safely(async () => {
      button.disabled = true;
      try {
        if (order) await ask(`/computer/${what}`, "POST");
        await followDownload(what, line);
        await drawComputer();
      } finally { button.disabled = false; }
    });
    button.onclick = get(true);
    li.append(make("br"), button, line);
    // The page may have been reloaded while a download was running.
    ask(`/computer/${what}`).then((d) => { if (d.state === "working") get(false)(); });
    return li;
  }));
}, true);
$("computer").ontoggle = drawComputer;

$("add-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const { id } = await ask("/videos", "POST", Object.fromEntries(new FormData(e.target)));
  await loadVideos();
  await drawWaiting();
  $("video").value = id;
  await useVideo();
  const wait = setInterval(safely(async () => {
    const v = await ask(`/videos/${id}`);
    if (v.state === "working") return say(t("You can label now. The features are still being made."));
    clearInterval(wait);
    await loadVideos();
    say(v.state === "ready" ? t("The features are ready.") : v.error);
  }), 2000);
});

const keys = {
  label: { s: begin, o: odd, Backspace: undo },
  review: { p: around, e: here, Enter: accept, n: next, x: strange, s: divide, d: dismiss },
};
let clicked = null;
document.addEventListener("focusin", () => { clicked = null; });
document.addEventListener("click", (e) => { clicked = e.detail ? e.target.closest("button, a, summary") : null; });
document.addEventListener("keydown", (e) => {
  if (document.querySelector("dialog[open]") || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target.matches("input, select, textarea")) return;
  // Whoever walks through the page with Tab presses a button with Space or Enter, as everywhere.
  // Whoever clicked it with the mouse goes on with the keys of the video.
  const on = e.target.closest?.("button, a, summary");
  if (on && on !== clicked && (e.key === " " || e.key === "Enter")) return;
  // On a keyboard with other letters, such as a Bengali one, the place of the key counts.
  const other = /^(?:Key|Digit)(.)$/.exec(e.code ?? "")?.[1].toLowerCase();
  const key = e.key.length === 1 && e.key > "~" && other ? other : e.key;
  let f = keys[mode][key] ?? keys[mode][key.toLowerCase()];
  if (e.key === " ") f = play;
  if (e.key === "ArrowLeft") f = () => move(e.shiftKey ? -1 : -PICTURE);
  if (e.key === "ArrowRight") f = () => move(e.shiftKey ? 1 : PICTURE);
  if (mode === "label" && /^[1-9]$/.test(key)) f = () => mark(Number(key));
  if (!f) return;
  e.preventDefault();
  f();
});

// Between two time updates of the player, about four a second, the strip would jump.
(function tick() {
  if (!player.paused) {
    if (stopAt !== null && player.currentTime >= stopAt) { player.pause(); stopAt = null; }
    drawStrip();
  }
  requestAnimationFrame(tick);
})();

options($("language"), languages.map((l) => [l.code, l.name]));
$("language").value = language;
$("language").onchange = () => { remember($("language").value); location.reload(); };
const { note } = languages.find((l) => l.code === language) ?? {};
$("translated").textContent = note ?? "";
$("translated").hidden = !note;
$("who").value = localStorage.getItem("who") ?? "";
await safely(async () => {
  await loadJobs();
  await loadVideos();                       // on the very first start, its message counts
  useJob();
  await useVideo();
})();
