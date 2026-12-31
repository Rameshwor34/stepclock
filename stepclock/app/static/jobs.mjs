// The form for the steps of a job, and the one for rating and allowance.
import { $, S, agree, ask, button, make, on, options, safely, say, table, who } from "./core.mjs";
import { VALUES } from "./review.mjs";
import { player } from "./watch.mjs";
import { t } from "./words.mjs";

export async function loadJobs() {
  S.jobs = await ask("/jobs");
  options($("job"), S.jobs.map((j) => [j.job, j.job.replaceAll("_", " ")]));
  if (!S.jobs.length) say(t("Choose New job to define the steps and their end cues."));
}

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
  const allowance = input("allowance", share(rule.allowance), { required: true });
  const by = select("by", [["hand", t("by hand")], ["machine", t("machine")]], rule.by);
  const fits = () => {
    rating.disabled = by.value === "machine";
    if (rating.disabled) rating.value = "100"; else if (rule.rating == null) rating.value = "";
  };
  by.onchange = () => {
    fits();
    allowance.value = "";           // nobody gets tired in the place of a machine, so ask again
  };
  fits();
  const every = step.may_skip ? input("every", rule.every ?? "", { min: 1, placeholder: t("as in the video") }) : "";
  const cells = [step.name, by, rating, allowance, every, select("value", VALUES, rule.value)];
  const tr = make("tr");
  tr.append(...cells.map((c) => { const td = make("td"); td.append(c); return td; }));
  tr.querySelectorAll("[name]").forEach((e) => {
    e.setAttribute("aria-label", `${step.name}: ${RATE[[...tr.children].indexOf(e.parentElement)]}`);
  });
  return tr;
}

export const rate = safely(async () => {
  who();
  const now = await ask(`/jobs/${S.job.job}/practice`);
  const form = $("rate-form");
  // Empty until a person has decided. A value that was there already would look like a judgement.
  const rule = { rating: null, allowance: null, by: "hand", every: null, value: "" };
  table($("rate-steps"), RATE,
    S.job.steps.map((s) => rateRow(s, now.who ? now.steps[s.id] ?? rule : rule)));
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
    steps[S.job.steps[i].id] = { by: of("by"), rating: share(of("rating")), allowance: share(of("allowance")),
      every: of("every") ? Number(of("every")) : null, value: of("value") };
  });
  try {
    await ask(`/jobs/${S.job.job}/practice`, "PUT", { who: who(), entered: { steps, pieces: Number(form.elements.pieces.value),
      facts: Object.fromEntries(FACTS.map((f) => [f, form.elements[f].value.trim()]).filter(([, v]) => v)) } });
    $("rate-dialog").close();
    await on.refresh();
    say(t("Saved. The sheet is a draft until someone approves it."));
  } catch (error) { $("rate-error").textContent = error.message; }
};

// ---- the steps of a job ----
const dialog = $("job-dialog"), stepList = $("job-steps");
function appendStep(before = null) {
  const line = make("div", undefined, { className: "job-step" });
  const field = (name, placeholder, maxLength) => {
    const input = make("input", undefined, { name, placeholder, maxLength, required: true });
    input.setAttribute("aria-label", placeholder);
    return input;
  };
  const optional = make("label");
  optional.append(make("input", undefined, { type: "checkbox", name: "optional" }), ` ${t("Optional")}`);
  const tools = make("span", undefined, { className: "tools" });
  tools.append(
    button("↑", () => line.previousElementSibling?.before(line), { title: t("Move up") }),
    button("↓", () => line.nextElementSibling?.after(line), { title: t("Move down") }),
    button("+", () => appendStep(line).focus(), { title: t("Insert a step above") }),
    button(t("Remove"), () => { if (stepList.childElementCount > 1) line.remove(); }));
  tools.querySelectorAll("[title]").forEach((b) => b.setAttribute("aria-label", b.title));
  line.append(field("name", t("Step name"), 80), field("ends", t("Visible end cue"), 300), optional, tools);
  stepList.insertBefore(line, before);
  return line.querySelector("input");
}

let changing = null;            // the sheet that is being changed, or null for a new job
/** copy: start a new job from this sheet. */
function openSheet(sheet, copy = false) {
  changing = copy ? null : sheet;
  const form = $("job-form");
  player.pause();
  form.reset();
  $("job-error").textContent = "";
  $("job-title").textContent = changing ? t("Change the steps") : t("Create a step sheet");
  $("job-note").textContent = changing
    ? t("This becomes version {next}. Labels of version {now} are kept but no longer count, so you label again.",
      { next: sheet.version + 1, now: sheet.version }) : "";
  $("only-words").hidden = !changing;
  for (const id of ["copy-job", "hide-job"]) $(id).hidden = !changing;
  form.elements.code.readOnly = Boolean(changing);
  stepList.replaceChildren();
  if (sheet) {
    form.elements.code.value = copy ? "" : sheet.job;
    form.elements.starts.value = sheet.repeat_starts;
    form.elements.reasons.value = sheet.odd_when.join("\n");
  }
  for (const s of sheet?.steps ?? [null, null]) {
    appendStep();
    if (!s) continue;
    const line = stepList.lastElementChild;
    line.querySelector("[name=name]").value = s.name;
    line.querySelector("[name=ends]").value = s.ends;
    line.querySelector("[name=optional]").checked = s.may_skip;
  }
  if (!dialog.open) dialog.showModal();
}
$("new-job").onclick = () => openSheet(null);
$("edit-job").onclick = () => { if (S.job) openSheet(S.job); else say(t("Choose New job first.")); };
$("copy-job").onclick = () => openSheet(S.job, true);
$("hide-job").onclick = safely(async () => {
  dialog.close();
  if (!await agree(t("Take this job off the list? Its labels stay in the study."))) return;
  await ask(`/jobs/${S.job.job}?${new URLSearchParams({ who: who() })}`, "DELETE");
  await loadJobs();
  await on.job();
});
$("append-step").onclick = () => appendStep().focus();
$("cancel-job").onclick = () => dialog.close();
$("job-form").onsubmit = async (e) => {
  e.preventDefault();
  const data = new FormData(e.target), code = data.get("code");
  const steps = [...stepList.children].map((line, i) => ({
    id: i + 1, name: line.querySelector("[name=name]").value.trim(),
    ends: line.querySelector("[name=ends]").value.trim(),
    may_skip: line.querySelector("[name=optional]").checked,
  }));
  const words = changing && $("same-steps").checked;
  $("save-job").disabled = true;
  try {
    if (!changing && S.jobs.some((j) => j.job === code)) throw new Error(t("That job code is already in use."));
    if (steps.at(-1).may_skip) throw new Error(t("The last step must mark the end of the repeat."));
    const sheet = { job: code, version: changing ? changing.version + (words ? 0 : 1) : 1, repeat_starts: data.get("starts").trim(), steps,
      odd_when: data.get("reasons").split(/\r?\n/).map((s) => s.trim()).filter(Boolean) };
    if (words) await ask(`/jobs/${code}?${new URLSearchParams({ who: who() })}`, "PATCH", sheet);
    else await ask(`/jobs/${code}`, "PUT", sheet);
    await loadJobs();
    $("job").value = code;
    dialog.close();
    await on.job();
    await on.mode("label");
    if (!S.videos.length) say(t("Add a reviewed video below the player to start labelling."));
    else if (words) say(t("Saved. All labels stay."));
    else if (changing) say(t("Saved as version {n}. Label the repeats again.", { n: changing.version + 1 }));
  } catch (error) { $("job-error").textContent = error.message; }
  finally { $("save-job").disabled = false; }
};
