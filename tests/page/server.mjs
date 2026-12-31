// The real server for the page tests, on a small made-up study in a temporary folder.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../../", import.meta.url));

const freePort = () => new Promise((done) => {
  const s = createServer().listen(0, "127.0.0.1", () => { const { port } = s.address(); s.close(() => done(port)); });
});

export async function start(python = [process.env.PYTHON ?? "python"], ...more) {
  const folder = mkdtempSync(join(tmpdir(), "stepclock-"));
  const [program, ...first] = python;
  const server = spawn(program, [...first, "tests/page/serve.py", join(folder, "study"), String(await freePort()), ...more],
    // The page shows the account beside the initials. Without this its name would differ on each computer.
    { cwd: ROOT, env: { ...process.env, LOGNAME: "CC" } });
  let said = "";
  server.stderr.on("data", (d) => { said += d; });
  const gone = new Promise((done) => { server.on("exit", done); });
  const address = await new Promise((done, failed) => {
    server.stdout.on("data", (d) => done(String(d).trim()));
    server.on("error", failed);
    gone.then(() => failed(new Error(`the server stopped: ${said}`)));
  });
  async function stop() {
    server.stdin.end();         // then the server ends by itself, and its launcher after it
    const late = setTimeout(() => server.kill(), 15_000);
    await gone;
    clearTimeout(late);
    // Windows lets go of a file a moment after the program that had it open.
    rmSync(folder, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  }
  const { origin: base, searchParams } = new URL(address);
  return { base, key: searchParams.get("key"), folder, stop };
}
