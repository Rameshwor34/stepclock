// The website in docs/, pressed as a visitor would. jsdom stands in for a browser: it has no layout,
// so how the site looks still needs a look.
// Run with: npm ci --prefix tests/page && node --test tests/page/site.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { JSDOM } from "jsdom";

const DOCS = new URL("../../docs/", import.meta.url);
const text = (file) => readFileSync(new URL(file, DOCS), "utf8");

/** Open a page with a clock that only moves when the test says so. */
function open(name) {
  const { window } = new JSDOM(text(name), { url: "https://example.test/", runScripts: "outside-only" });
  let clock = 0, frames = [];
  const copied = [], errors = [];
  window.performance.now = () => clock;
  window.requestAnimationFrame = (f) => frames.push(f);
  window.matchMedia = () => ({ matches: true });           // this visitor asked for less motion
  window.IntersectionObserver = class { observe() {} };
  window.ResizeObserver = class { constructor(f) { this.f = f; } observe() { this.f(); } };
  Object.defineProperty(window.Element.prototype, "clientWidth", { get: () => 600 });
  window.navigator.clipboard = { writeText: async (t) => { copied.push(t); } };
  window.addEventListener("error", (e) => errors.push(e.message));
  const files = [...window.document.querySelectorAll("script[src]")].map((s) => text(s.getAttribute("src")));
  window.eval(files.join("\n"));
  return {
    window, copied, errors,
    $: (id) => window.document.getElementById(id),
    wait(seconds) {
      for (let i = 0; i < seconds * 20; i++) {
        clock += 50;
        const now = frames;
        frames = [];
        for (const f of now) f(clock);
      }
    },
  };
}
const study = JSON.parse(text("assets/data.js").match(/STUDY = (\{[^]*\});/)[1]);

test("the video waits for Play when the visitor wants less motion", () => {
  const { $, wait, errors } = open("index.html");
  const before = $("step-time").textContent;
  wait(1);
  assert.equal($("play").textContent, "Play");
  assert.equal($("step-time").textContent, before);
  $("play").click();
  wait(1);
  assert.equal($("play").textContent, "Pause");
  assert.notEqual($("step-time").textContent, before);
  assert.deepEqual(errors, []);
});

test("the slider names the step for a screen reader", () => {
  const { $ } = open("index.html");
  $("seek").value = 0;
  $("seek").oninput();
  assert.match($("seek").getAttribute("aria-valuetext"), /^0\.00 s, step 1, /);
});

test("marks at the true times count as right, and late ones as late", () => {
  const { $, wait } = open("index.html");
  const r = study.truth[7], ends = r.slice(1).map((v) => v - r[0]);
  for (const late of [0, .3]) {
    $("mark").click();
    let at = 0;
    for (const end of ends) {
      const steps = Math.round((end + late - at) * 20) / 20;
      wait(steps);
      at += steps;
      $("mark").click();
    }
    const off = Number($("marks").textContent.match(/typical mark was ([\d.]+) s off/)[1]);
    assert.ok(Math.abs(off - late) <= .03, `${off} in place of ${late}`);
    assert.equal($("marks").querySelectorAll("li").length, 5);
  }
});

test("one marked repeat shows the repeats that matching missed", () => {
  const { window, $ } = open("index.html");
  const missed = () => $("rows").querySelectorAll(".miss").length;
  assert.equal($("rows").children.length, 40);
  assert.equal(missed(), 0);
  window.document.querySelector('[data-hand="1"]').click();
  assert.equal(missed(), study.scores[1].of - study.scores[1].found);
});

test("the standard time follows the rating and the allowance", () => {
  const { $ } = open("index.html");
  const mean = study.sheet.reduce((a, s) => a + s.mean, 0);
  $("rating").value = "1.1";
  $("allowance").value = "10";
  $("rating").oninput();
  assert.equal($("sum-standard").textContent, (mean * 1.1 * 1.1).toFixed(2));
});

test("every block of commands can be copied, on both pages", async () => {
  for (const name of ["index.html", "guide.html"]) {
    const { window, copied, errors } = open(name);
    const boxes = [...window.document.querySelectorAll(".code")];
    assert.ok(boxes.length);
    for (const box of boxes) await box.querySelector("button").onclick();
    assert.deepEqual(copied, boxes.map((b) => b.querySelector("code").textContent));
    assert.deepEqual(errors, []);
    window.close();
  }
});
