// Run with: node --test tests/test_sender.mjs
import assert from "node:assert/strict";
import { test } from "node:test";
import { sendVideo } from "../stepclock/app/static/sender.mjs";

const film = new Blob([new Uint8Array(1000).map((_, i) => i % 251)]);
film.name = "shop.mp4";

// A laptop that keeps what arrives. `trouble` may break a call or lose its answer.
function laptop(trouble = () => null) {
  const got = [];
  let calls = 0;
  const reply = (status, body) => ({ ok: status < 400, status, json: async () => body });
  return { got, async ask(path, options) {
    if (path === "/begin") return reply(200, { id: "7" });
    if (path === "/done/7") return got.length === 1000 ? reply(200, {}) : reply(400, { detail: "not complete" });
    const at = Number(new URL(path, "https://x").searchParams.get("at"));
    const bad = trouble(++calls);
    if (bad === "before") throw new TypeError("network");
    if (at !== got.length) return reply(409, { at: got.length });
    got.push(...new Uint8Array(await options.body.arrayBuffer()));
    if (bad === "after") throw new TypeError("network");
    return reply(200, { at: got.length });
  } };
}
const quick = { part: 300, wait: async () => {} };

test("a video arrives whole and says how far it is", async () => {
  const l = laptop(), told = [];
  assert.equal(await sendVideo(film, l.ask, (at) => told.push(at), quick), "7");
  assert.deepEqual(new Uint8Array(l.got), new Uint8Array(await film.arrayBuffer()));
  assert.deepEqual(told, [300, 600, 900, 1000]);
});

test("it goes on after lost parts and lost answers", async () => {
  const l = laptop((n) => ({ 2: "before", 4: "after", 5: "before" })[n]);
  await sendVideo(film, l.ask, () => {}, quick);
  assert.deepEqual(new Uint8Array(l.got), new Uint8Array(await film.arrayBuffer()));
});

test("it stops with words when the laptop stays away", async () => {
  const l = laptop(() => "before");
  await assert.rejects(sendVideo(film, l.ask, () => {}, { ...quick, tries: 3 }), /Wi-Fi/);
});

test("a refusal is shown and not repeated", async () => {
  let asked = 0;
  const ask = async () => { asked++; return { ok: false, status: 403, json: async () => ({ detail: "scan the code again" }) }; };
  await assert.rejects(sendVideo(film, ask, () => {}, quick), /scan the code again/);
  assert.equal(asked, 1);
});
