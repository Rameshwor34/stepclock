// Marking repeats by hand, the plan of the first test, and changing what is labelled already.
import { $, S, agree, ask, button, decide, make, on, row, safely, say, table, video, who } from "./core.mjs";
import { Labeller, clock } from "./labels.mjs";
import { jump, now, onPull } from "./watch.mjs";
import { num, t } from "./words.mjs";

export let labeller = null;
let last = null;                // the repeat that was saved last, so that Backspace can open it again

const kept = () => `open:${video()}:${S.job?.job}:${S.job?.version}:${$("round").value}`;
function keep() {
  if (!labeller || !$("round").value) return;
  if (Object.keys(labeller.ends).length) localStorage.setItem(kept(), JSON.stringify({ start: labeller.start, ends: labeller.ends }));
  else localStorage.removeItem(kept());
}

export function newLabeller() {
  labeller = S.job ? new Labeller(S.job.steps) : null;
  last = null;
  if (!labeller || !$("round").value) return;
  const open = localStorage.getItem(kept());
  if (!open) return;
  Object.assign(labeller, JSON.parse(open));
  say(t("The repeat that was open when the page closed is back. It starts at {at}.", { at: clock(labeller.start) }));
}

export function drawSteps() {
  if (!S.job) return;
  const next = labeller.start === null ? null : labeller.next;
  $("steps").replaceChildren(...S.job.steps.map((s) => {
    const b = make("button", undefined, { type: "button" });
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
export const KIND = { odd: t("odd"), unfinished: t("unfinished") };
const times = (r) => r.edges.slice(1).map((e, i) => num(e.seconds - r.edges[i].seconds, 2));

export function removing(r) {
  return safely(async () => {
    await ask(`/repeats/${r.id}?${new URLSearchParams({ who: who() })}`, "DELETE");
    if (S.open === r.id) S.open = null;
    await on.refresh(r.split);
    say(t("Removed the repeat at {at}.", { at: clock(r.start) }), { label: t("Undo"), press: safely(async () => {
      await ask(`/repeats/${r.id}/restore`, "POST", { who: who() });
      await on.refresh(r.split);
    }) });
  });
}

export function drawLabels() {
  if (!S.job) return;
  const rows = S.repeats.filter((r) => r.approved).map((r) => {
    const byStep = Object.fromEntries(r.edges.slice(1).map((e, i) => [e.step, times(r)[i]]));
    const kind = r.kind === "normal" ? SPLIT[r.split] : KIND[r.kind];
    const tr = row([button(clock(r.start), () => jump(r.start), { title: t("Go there") }), kind,
      ...S.job.steps.map((s) => byStep[s.id] ?? ""),
      button(t("Edges"), () => openRepeat(r.id), { title: t("Change the edges, or add a remark") }),
      button(t("Remove"), removing(r))]);
    tr.classList.toggle("current", r.id === S.open);
    return tr;
  });
  const head = [t("Start"), t("For"), ...S.job.steps.map((s) => `${s.id}, s`), "", ""];
  table(S.mode === "label" ? $("labels") : $("accepted"), head, rows);
}

// ---- one repeat with all its edges ----
export const stepName = (id) => S.job.steps.find((s) => s.id === id)?.name ?? id;
export const edgeName = (e) => e.step === 0 ? t("Start of the repeat") : t("End of {step}", { step: stepName(e.step) });

export function openRepeat(id) {
  S.open = id;
  const r = S.repeats.find((x) => x.id === id);
  if (r) jump(r.start);
  drawOpen();
  drawLabels();
  $("open-repeat").scrollIntoView?.({ block: "nearest" });
}

export const correct = safely(async (edge, seconds) => {
  const { history } = await ask(`/edges/${edge}`, "PATCH", { seconds, who: who() });
  await on.refresh(S.repeats.find((r) => r.edges.some((e) => e.id === edge))?.split);
  return history;
});
onPull(async (edge, seconds) => { await correct(edge, seconds); await on.refresh(); });

/** The account of the computer stands beside the initials, because anybody can type those. */
export const signed = (h) => (h.who || "?") + (h.account ? ` (${h.account})` : "");
const showHistory = (e, cell) => safely(async () => {
  const old = await ask(`/edges/${e.id}/history`);
  cell.replaceChildren(...old.map((h) => make("div", t("{at} by {who} on {day}", { at: clock(h.seconds),
    who: h.source === "person" ? signed(h) : t("the program"), day: h.day }), { className: "hint" })));
});

export function drawOpen() {
  const r = S.repeats.find((x) => x.id === S.open);
  $("open-repeat").hidden = !r;
  if (!r) return;
  $("open-title").textContent = t("Repeat from {a} to {b}", { a: clock(r.start), b: clock(r.end) });
  const rows = r.edges.map((e) => {
    const old = make("td");
    old.append(button(t("Earlier values"), () => showHistory(e, old)()));
    return row([button(edgeName(e), () => jump(e.seconds), { title: t("Go there") }), clock(e.seconds),
      button(t("The edge is here"), () => correct(e.id, now())), old]);
  });
  const missing = S.job.steps.filter((s) => !r.edges.some((e) => e.step === s.id));
  rows.push(...missing.map((s) => row([edgeName({ step: s.id }), "–",
    button(t("Add it here"), safely(async () => {
      await ask(`/repeats/${r.id}/edges`, "POST", { step: s.id, seconds: now(), who: who() });
      await on.refresh(r.split);
    })), ""])));
  table($("open-edges"), [t("Edge"), t("At"), "", ""], rows);
  if (document.activeElement !== $("open-note")) $("open-note").value = r.note ?? "";
  $("open-setup").checked = Boolean(r.setup);
  $("pause-to").disabled = pausing === null;
  $("open-pauses").replaceChildren(...(r.pauses ?? []).map(([a, b]) => button(t("Pause {a} to {b}. Take it out", { a: clock(a), b: clock(b) }),
    () => setPauses(r, r.pauses.filter(([x]) => x !== a)))));
}
let pausing = null;             // where a pause began that has no end yet
const setPauses = safely(async (r, pauses) => {
  pausing = null;
  await ask(`/repeats/${r.id}/pauses`, "PUT", { pauses, who: who() });
  await on.refresh(r.split);
});
$("pause-from").onclick = () => {
  pausing = now();
  $("pause-to").disabled = false;
  say(t("The pause begins at {at}. Go to its end, then press Work goes on here.", { at: clock(pausing) }));
};
$("pause-to").onclick = () => {
  const r = S.repeats.find((x) => x.id === S.open);
  if (r && pausing !== null) setPauses(r, [...(r.pauses ?? []), [pausing, now()]]);
};
$("open-setup").onchange = safely(async () => {
  await ask(`/repeats/${S.open}`, "PATCH", { setup: $("open-setup").checked, who: who() });
  await on.refresh(S.repeats.find((x) => x.id === S.open)?.split);
});
$("open-close").onclick = () => { S.open = null; drawOpen(); drawLabels(); };
$("open-note").onchange = safely(async () => {
  await ask(`/repeats/${S.open}`, "PATCH", { note: $("open-note").value.trim(), who: who() });
  await on.refresh();
});

// ---- marking ----
async function send(done) {
  const { id } = (await decide(`/videos/${video()}/repeats`, "POST", { ...done, job: S.job.job, who: who(),
    split: $("split").value, round: Number($("round").value) })) ?? {};
  if (id) last = { id, ...done };
  await on.refresh($("split").value);
  return id;
}

// The server may refuse a repeat. Then the marks come back, so no work is lost.
async function closing(f) {
  const before = { start: labeller.start, ends: { ...labeller.ends } };
  try {
    const done = f();
    if (done && !await send(done)) Object.assign(labeller, before);
  } catch (e) {
    Object.assign(labeller, before);
    throw e;
  } finally {
    keep();
    drawSteps();
  }
}

const ready = () => { if (!labeller) throw new Error(t("Choose New job first.")); };
export const mark = safely(async (id) => {
  ready();
  if (!S.job.steps.some((s) => s.id === id)) return;
  who();
  await closing(() => labeller.mark(id, now()));
});
/** The step that comes next ends here, for jobs with more steps than there are digits. */
export const markNext = safely(async () => {
  ready();
  who();
  if (labeller.start === null) throw new Error(t("Press S where the repeat starts"));
  await closing(() => labeller.mark(labeller.next.id, now()));
});
export const begin = safely(async () => {
  ready();
  if (!$("round").value) {
    $("round").focus();
    throw new Error(t("Choose first or second labelling. A second labelling hides the first one"));
  }
  labeller.begin(now());
  drawSteps();
});
export const undo = safely(async () => {
  ready();
  if (!Object.keys(labeller.ends).length && last && labeller.start === Math.max(...Object.values(last.ends))) {
    await ask(`/repeats/${last.id}?${new URLSearchParams({ who: who() })}`, "DELETE");
    const { [Math.max(...Object.keys(last.ends).map(Number))]: _, ...ends } = last.ends;
    Object.assign(labeller, { start: last.start, ends });
    last = null;
    await on.refresh($("split").value);
    say(t("The repeat that was saved last is open again."));
  } else labeller.undo();
  keep();
  drawSteps();
});
export const odd = safely(async () => {
  ready();
  who();
  await closing(() => labeller.closeOdd(now(), $("reason").value));
});
export const likely = safely(async () => {
  if (!S.job || !video()) return;
  const { at } = await ask(`/videos/${video()}/likely?${new URLSearchParams({ job: S.job.job, after: now() })}`);
  if (at === null) return say(t("No further start was found in this video."));
  jump(at);
  say(t("A repeat may start here. Look a little before and after."));
});

// ---- the second look ----
// Two people label the exam. Both see where they are far apart, and neither sees the other answer.
export function drawPlaces(places) {
  $("look").hidden = !places.length;
  $("places").replaceChildren(...places.map((p) => {
    const step = S.job.steps.find((s) => s.id === p.step);
    const what = p.step === 0 ? t("start of the repeat") : step ? t("end of {step}", { step: step.name }) : t("a repeat");
    const li = make("li", `${t("About {at}, {what}: {why}", { at: clock(p.at).slice(0, -3), what, why: p.why })} `);
    li.append(button(t("Go there"), () => jump(p.at - 2)));
    if (p.edge) {
      li.append(button(t("My edge is here"), safely(async () => {
        await ask(`/edges/${p.edge}`, "PATCH", { seconds: now(), who: who() });
        const { places } = await ask(`/videos/${video()}/look-again?job=${S.job.job}&round=${$("round").value}`);
        await on.refresh("exam");
        if (places.some((q) => q.at === p.at && q.step === p.step)) {
          throw new Error(t("Only the person who made this labelling can answer here. Check your initials"));
        }
      })));
    }
    return li;
  }));
}

// ---- what the first test still needs, so nobody has to count or remember the order ----
export function drawPlan(state) {
  S.plan = state;
  $("progress").textContent = state.opened ? t("First test: the exam was opened")
    : `${t("First test")}: ${state.rows.slice(0, 4).map((r) => t("{name} {have} of {need}", r)).join(" · ")}`;
  $("plan-rows").replaceChildren(...state.rows.map((r) =>
    make("li", `${r.name}: ${r.tell}`, { className: r.ok ? "ok" : "" })));
  $("again").textContent = state.again.map(([v, a, b]) =>
    t("Label again in video {v}, from {a} to {b}.", { v, a: clock(a).slice(0, -3), b: clock(b).slice(0, -3) })).join(" ");
  $("open-exam").disabled = !state.ready;
  $("fewer").hidden = !state.fewer;
  $("change-needs").disabled = state.opened;
}

const PARTS = [["learn", t("Learning")], ["tune", t("Tuning")], ["exam", t("Exam")], ["second", t("Exam, second labelling")]];
export const changeNeeds = safely(async () => {
  const list = make("div", undefined, { className: "checklist" });
  const fields = PARTS.map(([key, name]) => {
    const line = make("label", `${name} `), field = make("input", undefined, { type: "number", min: 1, max: 500, value: S.plan.needs[key] });
    line.append(field);
    list.append(line);
    return [key, field];
  });
  if (!await agree(t("How many repeats can you film and label? With fewer, the exam says less about this job."), { more: list, yes: t("Save") })) return;
  await ask(`/jobs/${S.job.job}/needs`, "PUT", { ...Object.fromEntries(fields.map(([key, f]) => [key, Number(f.value)])), who: who() });
  await on.refresh("exam");
  say(t("Saved."));
});

/** The report of the exam as headings, sentences and tables. */
export function drawReport(text) {
  const out = [], lines = (text ?? "").split("\n");
  const plain = (s) => s.replaceAll("**", "").replaceAll("`", "");
  const cells = (s) => s.split("|").slice(1, -1).map((c) => plain(c.trim()));
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue;
    if (line.startsWith("|")) {
      const rows = [];
      while (lines[i]?.trim().startsWith("|")) rows.push(lines[i++]);
      i--;
      const box = make("div", undefined, { className: "scroll", tabIndex: 0, role: "region", ariaLabel: t("Table") }), one = make("table");
      table(one, cells(rows[0]), rows.slice(2).map((r) => row(cells(r))));
      box.append(one);
      out.push(box);
    } else if (/^#+ /.test(line)) out.push(make(line.startsWith("## ") ? "h4" : "h3", plain(line.replace(/^#+ /, ""))));
    else out.push(make("p", plain(line.replace(/^- /, "• "))));
  }
  $("report").replaceChildren(...out);
  $("report").hidden = !out.length;
}

export const openExam = safely(async () => {
  if (!await agree(t("The exam opens once for these repeats, and nobody can take it back."), { word: S.job.job, yes: t("Open the exam") })) return;
  $("open-exam").disabled = true;
  say(t("The exam is running. This can take a few minutes."));
  const { report } = await ask(`/jobs/${S.job.job}/exam`, "POST");
  await on.refresh("exam");
  drawReport(report);
  say(report.split("\n")[0].replace("# ", ""));
});
