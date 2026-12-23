// The page with its real server, but without a real browser: jsdom stands in for one. It knows no
// video and no layout, so how the page looks still needs a look.
// Run with: npm ci --prefix tests/page && node --test tests/page/page.test.mjs
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const ROOT = fileURLToPath(new URL("../../", import.meta.url));
const STATIC = new URL("../../stepclock/app/static/", import.meta.url);
let server, folder, window, clock = 0, paused = true;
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

const freePort = () => new Promise((done) => {
  const s = createServer().listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => done(port)); });
});

before(async () => {
  folder = mkdtempSync(join(tmpdir(), "stepclock-"));
  const port = await freePort();
  server = spawn(process.env.PYTHON ?? "python", ["tests/page/serve.py", join(folder, "study"), String(port)], { cwd: ROOT });
  let said = "";
  server.stderr.on("data", (d) => { said += d; });
  const base = await new Promise((done, failed) => {
    server.stdout.on("data", (d) => done(String(d).trim()));
    server.on("exit", () => failed(new Error(`the server stopped: ${said}`)));
  });

  const dom = new JSDOM(readFileSync(new URL("index.html", STATIC), "utf8"), { url: `${base}/`, pretendToBeVisual: true });
  window = dom.window;
  const media = window.HTMLMediaElement.prototype;
  Object.defineProperty(media, "currentTime", { get: () => clock, set: (v) => { clock = v; } });
  Object.defineProperty(media, "paused", { get: () => paused });
  Object.assign(media, { play() { paused = false; }, pause() { paused = true; }, load() {} });
  Object.assign((window.HTMLDialogElement ?? window.HTMLElement).prototype, {
    showModal() { this.setAttribute("open", ""); }, close() { this.removeAttribute("open"); } });
  window.confirm = (q) => { questions.push(q); return answer; };
  const real = globalThis.fetch;
  const own = { window, document: window.document, localStorage: window.localStorage, FormData: window.FormData,
    requestAnimationFrame: (f) => window.requestAnimationFrame(f),
    fetch: (path, options) => { seen.push(path); return real(base + path, options); } };
  for (const [name, value] of Object.entries(own)) Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  await import(new URL("app.mjs", STATIC));
  await until("the plan", () => $("plan-rows").children.length > 0);
});

after(() => {
  server.removeAllListeners("exit");
  server.on("exit", () => rmSync(folder, { recursive: true, force: true }));
  server.kill();
  window.close();
  setTimeout(() => process.exit(), 500).unref();
});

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
  $("labels").querySelectorAll("tbody tr")[1].querySelector("button").click();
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
  assert.match($("progress").textContent, /learning 1 of 10/);
  const before = seen.length;
  answer = false;
  $("learn").click();
  await until("the question", () => questions.length === 1);
  assert.match(questions[0], /not blind/);
  assert.ok(!seen.slice(before).some((u) => u.endsWith("/learn")), "a no must not start anything");
});

test("a video from this computer is copied in and offered for adding", async () => {
  $("add").open = true;
  const film = new File([readFileSync(join(folder, "study", "raw", "box.mp4"))], "my film.mp4");
  Object.defineProperty($("pick"), "files", { value: [film], configurable: true });
  $("hide").checked = false;                // the drawn video shows nobody
  $("bring-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("the file", () => $("waiting").textContent.includes("my_film.mp4") && $("waiting").querySelector("button"));
  assert.equal($("waiting").querySelector("a").getAttribute("href"), "/files/my_film.mp4");
  $("waiting").querySelector("button").click();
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

test("changing a step saves a new version, and old labels stop counting", async () => {
  $("edit-job").click();
  assert.match($("job-note").textContent, /version 2/);
  $("job-steps").children[0].querySelector("[name=ends]").value = "the block stops in the middle";
  $("job-form").dispatchEvent(new window.Event("submit", { cancelable: true }));
  await until("version 2", () => /version 2/.test($("message").textContent));
  assert.match($("steps").textContent, /stops in the middle/);
  await until("the counts to start again", () => /learning 0 of 10/.test($("progress").textContent));
});
