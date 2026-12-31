// The very first start: no video, no job, and not everything is on this computer yet.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { JSDOM } from "jsdom";
import { start } from "./server.mjs";

const STATIC = new URL("../../stepclock/app/static/", import.meta.url);
let server, window, state = { state: "idle" };
const $ = (id) => window.document.getElementById(id);

async function until(what, ready) {
  for (let i = 0; i < 400; i++) {
    if (ready()) return;
    await new Promise((r) => setTimeout(r, 25));
  }
  assert.fail(`waited too long for: ${what}. The page says: ${$("message").textContent}`);
}

before(async () => {
  server = await start(undefined, "empty");
  window = new JSDOM(readFileSync(new URL("index.html", STATIC), "utf8"), { url: `${server.base}/`, pretendToBeVisual: true }).window;
  Object.assign(window.HTMLMediaElement.prototype, { load() {}, play() {}, pause() {} });
  const real = globalThis.fetch;
  // The download itself is played, so that the test needs no internet.
  const fetch = async (path, options) => {
    if (!path.startsWith("/computer/")) return real(server.base + path, { ...options, headers: { ...options?.headers, "x-key": server.key } });
    if (options?.method === "POST") state = { state: "working", done: 1e9, total: 4e9 };
    return new Response(JSON.stringify(state), { headers: { "content-type": "application/json" } });
  };
  const own = { window, document: window.document, localStorage: window.localStorage, FormData: window.FormData, location: window.location, history: window.history,
    addEventListener: window.addEventListener.bind(window),
    requestAnimationFrame: (f) => window.requestAnimationFrame(f), fetch };
  for (const [name, value] of Object.entries(own)) Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  await import(new URL("app.mjs", STATIC));
});

after(async () => {
  window.close();
  await server.stop();
  setTimeout(() => process.exit(), 500).unref();
});

test("the first start opens the list of what is missing", async () => {
  await until("the list", () => $("computer").open && $("computer-rows").textContent.includes("face detector"));
  assert.match($("message").textContent, /This computer/);
});

test("a download shows how far it is", async () => {
  const line = [...$("computer-rows").children].find((li) => li.textContent.startsWith("face detector"));
  line.querySelector("button").click();
  await until("the bar", () => line.querySelector("progress")?.value === .25);
  assert.match(line.textContent, /1\.00 of 4\.00 GB/);
  state = { state: "ready", done: 4e9, total: 4e9 };
  await until("the end", () => !$("computer-rows").querySelector("progress"));
});
