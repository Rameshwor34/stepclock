// The page in a made-up language in which every letter is a dot, with the real server behind it.
// What still shows a letter of the English alphabet was never offered for translation.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { JSDOM } from "jsdom";
import { start } from "./server.mjs";

const STATIC = new URL("../../stepclock/app/static/", import.meta.url);
// Names, codes and units. Everything a person typed is in Greek letters, or made up in serve.py.
const SAME = /{mean_1}|NVIDIA .+|\bcu\d+|\+cpu\b|raw\/\S+|\b(Stepclock|box|mp4|blurred|made|up|tiny|GB|AA|CC|English|none|w1|http\S*|pack_shirt|fixed|python|torch|gpu|ffmpeg|root|PDF|Excel)\b/g;
let server, window, clock = 0;
const questions = [], asked = [];
let answer = false;                 // what the person says to a question
const $ = (id) => window.document.getElementById(id);

// Learning is real here, and a small computer takes its time.
async function until(what, ready) {
  for (let i = 0; i < 2400; i++) {
    if (await ready()) return;
    await new Promise((r) => setTimeout(r, 25));
  }
  assert.fail(`waited too long for: ${what}. The page says: ${$("message").textContent}`);
}

function left(text) {
  // The server writes a day in the language of the page. tests/test_words.py looks at that.
  return text.replace(/\b\d+ [A-Z][a-z]+ 20\d\d\b/g, "").replace(SAME, "").match(/[A-Za-z]{2,}/g) ?? [];
}

/** All words on the page, also in parts that are closed, and in what a screen reader says. */
function english() {
  const found = [];
  for (const e of window.document.querySelectorAll("*")) {
    if (["SCRIPT", "STYLE"].includes(e.tagName)) continue;
    for (const n of e.childNodes) if (n.nodeType === 3) found.push(...left(n.data));
    for (const a of ["placeholder", "title", "aria-label", "alt"]) found.push(...left(e.getAttribute(a) ?? ""));
  }
  return found;
}

before(async () => {
  server = await start(undefined, "dots");
  window = new JSDOM(readFileSync(new URL("index.html", STATIC), "utf8"), { url: `${server.base}/`, pretendToBeVisual: true }).window;
  Object.defineProperty(window.HTMLMediaElement.prototype, "currentTime", { get: () => clock, set: (v) => { clock = v; } });
  Object.assign(window.HTMLMediaElement.prototype, { load() {}, play() {}, pause() {} });
  Object.assign((window.HTMLDialogElement ?? window.HTMLElement).prototype, {
    showModal() { this.setAttribute("open", ""); }, close() { this.removeAttribute("open"); } });
  Object.defineProperty(window.document.getElementById("ask-dialog"), "showModal", { value() {
    questions.push($("ask-text").textContent);
    $(answer ? "ask-yes" : "ask-no").onclick();
  } });
  window.document.cookie = "language=xx";
  const real = globalThis.fetch;
  // A browser sends the cookie by itself. Node does not.
  const fetch = (path, options) => {
    asked.push(path);
    return real(server.base + path, { ...options, headers: { ...options?.headers, cookie: window.document.cookie, "x-key": server.key } });
  };
  const own = { window, document: window.document, localStorage: window.localStorage, FormData: window.FormData, location: window.location, history: window.history,
    addEventListener: window.addEventListener.bind(window),
    requestAnimationFrame: (f) => window.requestAnimationFrame(f), fetch };
  for (const [name, value] of Object.entries(own)) Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  await import(new URL("app.mjs", STATIC));
  await until("the plan", () => $("plan-rows").children.length > 0);
});

after(async () => {
  window.close();
  await server.stop();
  setTimeout(() => process.exit(), 500).unref();
});

test("the page is in the language that was chosen, and says that a machine translated it", () => {
  assert.equal(window.document.documentElement.lang, "xx");
  assert.equal($("language").value, "xx");
  assert.equal($("translated").hidden, false);
  // The English version of this one line stands next to it on purpose.
  assert.match($("translated").textContent, /•.*\(Machine translation, not yet checked by a native speaker\)/);
  $("translated").textContent = "";
  $("version").textContent = window.document.title = "";       // the program and a folder
});

test("parts inside a sentence keep their place and still work", () => {
  assert.equal($("play").querySelector("kbd").textContent, "•••••");
  assert.equal(typeof $("play").onclick, "function");
  assert.ok($("video").closest("label").textContent.includes("•"));
  assert.equal($("phone-host").closest("li").textContent.trim().at(-1), ".");
});

test("no text is left out while labelling", async () => {
  assert.deepEqual(english(), []);
  const key = async (k, code) => {
    window.document.body.dispatchEvent(new window.KeyboardEvent("keydown", { key: k, code, bubbles: true }));
    await new Promise((r) => setTimeout(r, 60));
    assert.deepEqual(english(), [], k);
  };
  await key("s");                                   // choose the labelling first
  $("round").value = "1";
  $("round").onchange();
  await until("the repeat", () => $("labels").querySelectorAll("tbody tr").length === 1);
  await key("1");                                   // no initials
  $("who").value = "CC";
  await key("1");                                   // no start
  clock = 30;
  await key("ড", "KeyS");                           // the same place on a Bengali keyboard
  assert.ok(!$("begin").classList.contains("next"), "the repeat has started");
  await key("১", "Digit1");                         // not later than the start
  clock = 31;
  await key("১", "Digit1");
  await key("1");                                   // marked already
  clock = 32;
  await key("4");                                   // step 3 has no end
  await key("o");
  await until("the odd repeat", () => $("labels").querySelectorAll("tbody tr").length === 2);
  assert.deepEqual(english(), []);
});

test("no text is left out of the windows for steps and for rating", async () => {
  $("new-job").onclick();
  assert.deepEqual(english(), []);
  $("job-form").elements.code.value = "made_up_box";
  $("job-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the refusal", () => $("job-error").textContent);
  assert.ok($("job-error").textContent.includes("•"));
  $("cancel-job").onclick();
  $("edit-job").onclick();
  assert.deepEqual(english(), []);
  $("cancel-job").onclick();
  await $("rate").onclick();
  assert.equal($("rate-dialog").hasAttribute("open"), true);
  assert.deepEqual(english(), []);
  $("rate-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the open steps", () => $("rate-error").textContent);
  assert.ok($("rate-error").textContent.includes("•"));
  assert.deepEqual(english(), []);
  $("rate-error").textContent = "";
  for (const e of $("rate-form").querySelectorAll("[name=rating], [name=allowance]")) e.value = "12";
  $("rate-form").querySelector("[name=rating]").value = "900";
  $("rate-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the refusal", () => $("rate-error").textContent);
  assert.ok($("rate-error").textContent.includes("•"));
  assert.deepEqual(english(), []);
  for (const e of $("rate-form").querySelectorAll("[name=rating]")) e.value = "110";
  $("rate-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the end", () => !$("rate-dialog").hasAttribute("open"));
  assert.deepEqual(english(), []);
});

test("no text is left out of the review, the learning and the list of this computer", async () => {
  $("mode-review").onclick();
  await until("the times", () => $("stats").querySelectorAll("tbody tr").length === 6);
  assert.match($("stats").textContent, /\d,\d\d/);
  assert.deepEqual(english(), []);
  $("learn").onclick();
  await until("the question", () => questions.length === 1);
  answer = true;
  $("learn").onclick();
  await until("the answer", () => asked.some((u) => u.endsWith("/learn")) && !$("learn").disabled);
  await until("the message", () => $("message").textContent.includes("•"));
  assert.deepEqual([...english(), ...left(questions.join(" "))], []);
  await $("approve").onclick();
  await until("the approval", () => $("totals").textContent.includes("CC"));
  assert.deepEqual(english(), []);
  $("computer").open = true;
  await $("computer").ontoggle();
  await until("the list", () => $("computer-rows").children.length > 3);
  // Versions, and the name of a graphics card.
  const rows = [...$("computer-rows").children].filter((li) => !/^\S+: ([\d.+a-z]+|NVIDIA .+)$/.test(li.textContent));
  assert.deepEqual(left(rows.map((li) => li.textContent).join(" ")), []);
});

test("no text is left out of the results, the help and the first steps", async () => {
  $("mode-results").onclick();
  for (const id of ["compare", "lanes", "line", "settings"]) {
    $(id).open = true;
    await $(id).ontoggle();
  }
  await until("the stations", () => $("line-stations").querySelectorAll("tbody tr").length === 2);
  assert.deepEqual(english(), []);
  $("compare-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the comparison", () => $("compared").querySelectorAll("tbody tr").length === 6);
  $("line-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the line", () => $("line-chart").querySelector("svg"));
  assert.match($("line-said").textContent, /•/);
  assert.deepEqual(english(), []);
  await $("save-line").onclick();                        // no name yet
  assert.match($("message").textContent, /•/);
  assert.deepEqual(english(), []);
});

test("the page and the phone page have the same texts as the list for translators", async () => {
  const { translatePage } = await import(new URL("words.mjs", STATIC));
  const { window: w } = new JSDOM(readFileSync(new URL("phone.html", STATIC), "utf8"));
  translatePage(w.document.documentElement);
  assert.deepEqual(left(w.document.body.textContent), []);
  assert.ok(w.document.getElementById("pick"));
});
