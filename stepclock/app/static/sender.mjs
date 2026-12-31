// Sends one video in parts, so that a phone with a weak Wi-Fi does not have to start again.
import { t } from "./words.mjs";

const PART = 4 * 1024 * 1024;
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

/** ask(path, options) is fetch with the code of the laptop. Returns the number of the transfer. */
export async function sendVideo(file, ask, tell = () => {}, { part = PART, tries = 12, wait = pause } = {}) {
  async function talk(path, options) {
    const r = await ask(path, options);
    const data = await r.json().catch(() => ({}));
    // 409 is an answer too: the laptop says where it really is.
    if (!r.ok && r.status !== 409) {
      throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : t("The laptop refused this")), { refused: true });
    }
    return data;
  }
  // Repeat what the network lost. What the laptop refused is not repeated.
  async function insist(path, options) {
    for (let failed = 0; ; ) {
      try { return await talk(path, options); } catch (e) {
        if (e.refused) throw e;
        failed += 1;
        if (failed >= tries) throw new Error(t("The laptop does not answer. Check that both are on the same Wi-Fi"), { cause: e });
        await wait(Math.min(500 * 2 ** failed, 10000));
      }
    }
  }

  const { id } = await insist("/begin", { method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ name: file.name, size: file.size }) });
  for (let at = 0; at < file.size; ) {
    ({ at } = await insist(`/part/${id}?at=${at}`, { method: "PUT", body: file.slice(at, at + part) }));
    tell(at);
  }
  await insist(`/done/${id}`, { method: "POST" });
  return id;
}
