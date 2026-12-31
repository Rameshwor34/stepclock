// The page with its real server, but without a real browser: jsdom stands in for one. It knows no
// video and no layout, so how the page looks still needs a look.
// Run with: npm ci --prefix tests/page && node --test tests/page/page.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { JSDOM } from "jsdom";
import { start } from "./server.mjs";

const STATIC = new URL("../../stepclock/app/static/", import.meta.url);
let server, window, clock = 0, paused = true;
const seen = [], questions = [];
let answer = false;                         // what the person says to a question

const $ = (id) => window.document.getElementById(id);
const rows = (id) => $(id).querySelectorAll("tbody tr").length;

async function until(what, ready) {
  for (let i = 0; i < 400; i++) {
    if (await ready()) return;
    await new Promise((r) => setTimeout(r, 25));
  }
  assert.fail(`waited too long for: ${what}. The page says: ${$("message").textContent}`);
}

async function key(k) {
  window.document.body.dispatchEvent(new window.KeyboardEvent("keydown", { key: k, bubbles: true }));
  await new Promise((r) => setTimeout(r, 60));
}

before(async () => {
  server = await start();
  const { base, key: secret } = server;

  const dom = new JSDOM(readFileSync(new URL("index.html", STATIC), "utf8"), { url: `${base}/`, pretendToBeVisual: true });
  window = dom.window;
  const media = window.HTMLMediaElement.prototype;
  Object.defineProperty(media, "currentTime", { get: () => clock, set: (v) => { clock = v; } });
  Object.defineProperty(media, "paused", { get: () => paused });
  Object.assign(media, { play() { paused = false; }, pause() { paused = true; }, load() {} });
  Object.assign((window.HTMLDialogElement ?? window.HTMLElement).prototype, {
    showModal() { this.setAttribute("open", ""); }, close() { this.removeAttribute("open"); } });
  // The questions of the page are its own windows. The person here answers at once.
  Object.defineProperty(window.document.getElementById("ask-dialog"), "showModal", { value() {
    questions.push($("ask-text").textContent);
    $("ask-word").value = $("ask-hint").textContent.match(/Type (.+) to go on/)?.[1] ?? "";
    $("ask-word").oninput();
    $(answer ? "ask-yes" : "ask-no").onclick();
  } });
  const real = globalThis.fetch;
  const own = { window, document: window.document, localStorage: window.localStorage, FormData: window.FormData, location: window.location, history: window.history,
    addEventListener: window.addEventListener.bind(window),
    requestAnimationFrame: (f) => window.requestAnimationFrame(f),
    fetch: (path, options) => { seen.push(path); return real(base + path, { ...options, headers: { ...options?.headers, "x-key": secret } }); } };
  for (const [name, value] of Object.entries(own)) Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  await import(new URL("app.mjs", STATIC));
  await until("the plan", () => $("plan-rows").children.length > 0);
});

after(async () => {
  window.close();
  await server.stop();
  setTimeout(() => process.exit(), 500).unref();
}, { timeout: 30000 });

test("nobody's times are loaded before first or second labelling is chosen", async () => {
  assert.equal(seen.filter((u) => u.includes("/repeats")).length, 0);
  assert.equal(rows("labels"), 0);
  await key("s");
  assert.match($("message").textContent, /first or second labelling/);
  $("round").value = "1";
  $("round").onchange();
  await until("the first labelling", () => rows("labels") === 1);
});

test("a repeat is labelled with the keyboard, and only with initials", async () => {
  clock = 30;
  await key("s");
  clock = 31;
  await key("1");
  assert.match($("message").textContent, /initials/);
  $("who").value = "RP";
  for (const [k, at] of [["1", 32], ["2", 34], ["3", 36], ["4", 38]]) { clock = at; await key(k); }
  clock = 37;
  await key("5");
  assert.notEqual($("message").textContent, "", "a step cannot end before it starts");
  clock = 40;
  await key("5");
  await until("the new repeat", () => rows("labels") === 2);
  assert.equal($("message").textContent, "");
  [...$("labels").querySelectorAll("tbody tr")[1].querySelectorAll("button")].at(-1).click();
  await until("the repeat to go", () => rows("labels") === 1);
});

test("a second person sees none of the first person's times", async () => {
  $("round").value = "2";
  $("round").onchange();
  await until("an empty table", () => rows("labels") === 0);
  assert.ok($("mode-review").disabled);
  $("round").value = "1";
  $("round").onchange();
  await until("the first labelling again", () => rows("labels") === 1);
});

test("the exam stays locked, and Learn warns while exam labels are missing", async () => {
  assert.ok($("open-exam").disabled);
  // The table comes first and this line after it, with the next answer of the server.
  await until("the progress", () => /Learning 1 of 10/.test($("progress").textContent));
  const before = seen.length;
  answer = false;
  $("learn").click();
  await until("the question", () => questions.length === 1);
  assert.match(questions[0], /not blind/);
  assert.ok(!seen.slice(before).some((u) => u.endsWith("/learn")), "a no must not start anything");
});

test("a video from this computer is copied in and offered for adding", async () => {
  $("add").open = true;
  const film = new File([readFileSync(join(server.folder, "study", "raw", "box.mp4"))], "my film.mp4");
  Object.defineProperty($("pick"), "files", { value: [film], configurable: true });
  $("hide").checked = false;                // the drawn video shows nobody
  $("bring-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the file", () => $("waiting").textContent.includes("my_film.mp4") && $("waiting").querySelector("button"));
  assert.equal($("waiting").querySelector("a"), null, "a new window has no key on Windows");
  [...$("waiting").querySelectorAll("button")].find((b) => b.textContent === "Use this one").click();
  assert.equal($("add-form").elements.path.value, "raw/my_film.mp4");
  Object.defineProperty($("pick"), "files", { value: [new File(["x"], "notes.txt")], configurable: true });
  $("bring-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the reason", () => /choose a video file/.test($("message").textContent));
});

test("the picture for a phone shows only after the owner allows it", async () => {
  $("phone").open = true;
  await until("the button", () => !$("phone-on").hidden && $("phone-open").hidden);
  $("phone-on").click();
  await until("the picture or a reason", () => !$("phone-open").hidden || $("message").textContent !== "");
  if ($("phone-open").hidden) return assert.match($("message").textContent, /network/);     // a computer without one
  assert.match($("phone-host").textContent, /^https:\/\/\d+\.\d+\.\d+\.\d+:\d+$/);
  assert.match($("phone-qr").getAttribute("src"), /qr\.svg/);
  $("phone-off").click();
  await until("it to be off", () => $("phone-open").hidden);
});

test("the page says what this computer lacks", async () => {
  $("computer").open = true;
  await until("the list", () => $("computer-rows").textContent.includes("ffmpeg"));
  assert.ok($("computer-rows").querySelector("li.ok"));
  const missing = [...$("computer-rows").children].find((li) => li.textContent.startsWith("face detector"));
  assert.match(missing.querySelector("button").textContent, /0\.2 MB/);
});

test("where two people are far apart, each looks again without seeing the other answer", async () => {
  const add = (who, round, by) => fetch(`/videos/${$("video").value}/repeats`, { method: "POST",
    headers: { "content-type": "application/json" }, body: JSON.stringify({ job: "made_up_box", split: "exam", who, round,
      start: 40, ends: { 1: 42 + by, 2: 44, 3: 46, 4: 48, 5: 50 } }) });
  await add("AA", 1, 0);
  await add("BB", 2, 1);
  $("split").value = "exam";
  $("round").value = "2";
  $("who").value = "BB";
  $("round").onchange();
  await until("the place", () => $("places").children.length === 1);
  assert.equal($("look").hidden, false);
  assert.match($("places").textContent, /0:42.*more than 0.5 s apart/);
  assert.doesNotMatch($("places").textContent, /42\.\d*[1-9]|43|AA/);
  const [go, here] = $("places").querySelectorAll("button");
  go.onclick();
  assert.equal(clock, 40);
  clock = 42.2;
  here.onclick();
  await until("one place less", () => $("look").hidden);
  $("split").value = "learn";
});

test("review shows how sure each standard time is, or that nobody tested it", async () => {
  $("mode-review").disabled = false;
  $("round").value = "1";
  $("mode-review").onclick();
  await until("the totals", () => rows("stats") > 0);
  const heads = [...$("stats").querySelectorAll("th")].map((h) => h.textContent);
  assert.deepEqual(heads.slice(0, 3), ["Step", "Standard, s", "Within, ± s"], "on a small screen the rest needs scrolling");
  assert.match($("stats").querySelector("tbody tr:last-child").textContent, /^Whole repeat/);
  assert.equal($("untested").hidden, true);         // all of these were labelled by hand
  $("mode-label").onclick();
  await until("labelling again", () => $("review-side").hidden);
});

test("nobody can approve before someone has entered the rating and the allowance", async () => {
  $("mode-review").onclick();
  await until("review", () => !$("review-side").hidden && /placeholders/.test($("rated").textContent));
  $("who").value = "RP";
  $("approve").click();
  await until("the refusal", () => /rating and the allowance first/.test($("message").textContent));

  $("rate").click();
  await until("the form", () => $("rate-dialog").hasAttribute("open"));
  const row = $("rate-steps").querySelectorAll("tbody tr");
  assert.equal(row.length, 5);
  const field = (i, name) => row[i].querySelector(`[name=${name}]`);
  assert.equal(field(0, "rating").value, "", "a value that nobody typed would look like a judgement");
  assert.equal(field(0, "allowance").value, "");
  for (let i = 0; i < 5; i++) { field(i, "rating").value = "100"; field(i, "allowance").value = "12"; }
  field(0, "rating").value = "110";
  field(0, "allowance").value = "15";
  field(0, "value").value = "adds value";
  field(1, "by").value = "machine";
  field(1, "by").onchange();
  assert.equal(field(1, "rating").disabled, true);
  assert.equal(field(1, "allowance").value, "", "a machine has another allowance, or none");
  field(1, "allowance").value = "0";
  $("rate-form").elements.pieces.value = "2";
  $("rate-form").elements.operation.value = "Paint a block";
  $("rate-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the name of the person", () => /RP on \d+ \w+ 20/.test($("rated").textContent));
  assert.match($("planning").textContent, /minutes per piece.*pieces per hour.*Adds value/s);
  assert.match($("stats").querySelector("tbody tr").textContent, /1\.10/);
  $("approve").click();
  await until("the approval", () => /Approved by RP/.test($("totals").textContent));

  $("rate").click();
  await until("the form again", () => $("rate-dialog").hasAttribute("open"));
  assert.equal($("rate-steps").querySelector("tbody tr [name=rating]").value, "110");
  assert.equal($("rate-form").elements.operation.value, "Paint a block");
  $("rate-steps").querySelector("tbody tr [name=rating]").value = "900";
  $("rate-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("what is wrong", () => /between 0.30 and 2.00/.test($("rate-error").textContent));
  $("cancel-rate").click();
  $("mode-label").onclick();
  await until("labelling again", () => $("review-side").hidden);
});

test("changing a step saves a new version, and old labels stop counting", async () => {
  $("edit-job").click();
  assert.match($("job-note").textContent, /version 2/);
  $("job-steps").children[0].querySelector("[name=ends]").value = "the block stops in the middle";
  $("job-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("version 2", () => /version 2/.test($("message").textContent));
  assert.match($("steps").textContent, /stops in the middle/);
  await until("the counts to start again", () => /Learning 0 of 10/.test($("progress").textContent));
});
