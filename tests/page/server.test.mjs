// The python.exe of a Windows .venv only starts the real Python. Whoever stops that one leaves the
// server running, and Windows then refuses to delete its folder. launcher.py acts like it here.
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { test } from "node:test";
import { start } from "./server.mjs";

test("nothing goes on and nothing stays behind when the server is stopped", async () => {
  const python = process.env.PYTHON ?? "python";
  const { base, folder, stop } = await start([python, "tests/page/launcher.py"]);
  assert.equal((await fetch(`${base}/about`)).status, 200);
  await stop();
  await assert.rejects(fetch(`${base}/about`), "the server still answers");
  assert.equal(existsSync(folder), false);
});
