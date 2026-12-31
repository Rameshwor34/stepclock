// What every part of the page needs: talking to the server, small pieces of HTML, and questions.
import { t } from "./words.mjs";

export const $ = (id) => document.getElementById(id);

// What is on the screen now. Every part reads it, and refresh() draws it again.
export const S = { mode: "label", jobs: [], job: null, videos: [], repeats: [], queue: [], current: null, open: null,
  plan: null, sample: null };
export const on = { refresh: async () => {} };          // set by app.mjs, so that no part needs app.mjs

const ME = Math.random().toString(36).slice(2);         // this window, so that the server can tell two apart
let others = null;

// ---- messages ----
const said = [];
/** button: { label, press } for something that can be taken back. */
export function say(text, button) {
  const line = $("message");
  line.replaceChildren(text);
  if (button) {
    const b = make("button", button.label, { type: "button" });
    b.onclick = () => { line.replaceChildren(); button.press(); };
    line.append(" ", b);
  }
  if (!text) return;
  if (said[0]?.slice(7) === text) return;             // the same again, such as how far something is
  said.unshift(`${new Date().toTimeString().slice(0, 5)}  ${text}`);
  said.length = Math.min(said.length, 5);
  $("messages").hidden = false;
  $("messages-list").replaceChildren(...said.map((s) => make("li", s)));
}

function failure(data, status) {
  const text = typeof data.detail === "string" ? data.detail : t("Something went wrong (code {status})", { status });
  return Object.assign(new Error(text), { questions: data.ask, pin: data.pin });
}

/** pin: only for the steps that need it. This function asks the person for it, and keeps it nowhere. */
export async function ask(path, method = "GET", body, pin) {
  try {
    return await send(path, method, body, pin);
  } catch (e) {
    if (!e.pin) throw e;
    const typed = await secret(e.message);
    if (typed === null) throw new Error(t("Nothing was done."), { cause: e });
    return ask(path, method, body, typed);
  }
}

async function send(path, method, body, pin) {
  const headers = { "content-type": "application/json", "x-page": ME, ...(pin === undefined ? {} : { "x-pin": pin }) };
  const r = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  const count = Number(r.headers?.get("x-others") ?? 0);
  if (others !== null && count > others) {
    $("changed").hidden = false;
  }
  others = count;
  if (!r.ok) throw failure(data, r.status);
  return data;
}

// Run something, and show what went wrong in words instead of losing it in the console.
// quiet: opening a part of the page must not wipe the message that sent you there.
export const safely = (f, quiet = false) => async (...args) => {
  try { if (!quiet) say(""); await f(...args); } catch (e) { say(e.message); }
};

// ---- pieces ----
export function make(tag, text, props = {}) {
  const e = Object.assign(document.createElement(tag), props);
  if (text !== undefined) e.textContent = text;
  return e;
}

export function button(text, press, props = {}) {
  return Object.assign(make("button", text, { type: "button" }), { onclick: press }, props);
}

export function options(select, items) {
  const old = select.value;
  select.replaceChildren(...items.map(([value, text]) => make("option", text, { value })));
  if (items.some(([v]) => String(v) === old)) select.value = old;
}

export function table(target, head, rows) {
  const tr = make("tr");
  tr.append(...head.map((h) => { const th = make("th", h); th.setAttribute("scope", "col"); return th; }));
  const thead = make("thead"), tbody = make("tbody");
  thead.append(tr);
  tbody.append(...rows);
  target.replaceChildren(thead, tbody);
}

export function row(cells) {
  const tr = make("tr");
  tr.append(...cells.map((c) => {
    if (c?.tagName === "TD" || c?.tagName === "TH") return c;
    const td = make("td");
    td.append(c ?? "");
    return td;
  }));
  return tr;
}

export const video = () => $("video").value;
export const film = () => S.videos.find((v) => String(v.id) === video()) ?? null;

export function who() {
  const w = $("who").value.trim();
  if (!w) { $("who").focus(); throw new Error(t("Type your initials first, so later you know who decided")); }
  localStorage.setItem("who", w);
  return w;
}

// ---- questions ----
/** A question in a window of the page. word: what has to be typed before Yes works. */
export function agree(text, { word = null, yes = t("Yes"), no = t("No"), more = null } = {}) {
  const box = $("ask-dialog"), typed = $("ask-word");
  $("ask-text").textContent = text;
  $("ask-more").replaceChildren(...(more ? [more] : []));
  $("ask-typed").hidden = word === null;
  $("ask-hint").textContent = word === null ? "" : t("Type {word} to go on", { word });
  typed.value = "";
  $("ask-yes").textContent = yes;
  $("ask-no").textContent = no;
  const check = () => { $("ask-yes").disabled = word !== null && typed.value.trim() !== String(word); };
  typed.oninput = check;
  check();
  return new Promise((done) => {
    const end = (answer) => { box.onclose = null; if (box.open || box.hasAttribute("open")) box.close(); done(answer); };
    $("ask-yes").onclick = () => end(true);
    $("ask-no").onclick = () => end(false);
    box.onclose = () => end(false);                 // Escape
    box.showModal();
  });
}

/** A PIN, typed into a field that hides it. null: the person did not want to. */
export async function secret(text) {
  const label = make("label", `${t("PIN")} `), field = make("input", undefined, { type: "password", autocomplete: "off", maxLength: 64 });
  label.append(field);
  return await agree(text, { more: label, yes: t("Go on"), no: t("Cancel") }) ? field.value : null;
}

/** Send a decision. The server may have questions first, and then it comes back with the answers.
    Returns null when the person said no. */
export async function decide(path, method, body = {}) {
  try {
    return await ask(path, method, body);
  } catch (e) {
    if (!e.questions) throw e;
    if (!await agree(e.message)) return null;
    return ask(path, method, { ...body, who: body.who || who(), sure: [...(body.sure ?? []), ...e.questions.map((q) => q.id)] });
  }
}
