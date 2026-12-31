import { sendVideo } from "./sender.mjs";
import { t, useLanguage } from "./words.mjs";

await useLanguage();

const $ = (id) => document.getElementById(id);
// The code stands behind the # of the address. A browser never sends that part to anyone.
const code = location.hash.slice(1);
const ask = (path, options = {}) => fetch(path, { ...options, headers: { ...options.headers, "x-code": code } });

if (!code) $("say").textContent = t("Scan the picture on the laptop again. This address has no code.");

$("pick").onchange = async () => {
  const file = $("pick").files[0];
  if (!file) return;
  $("pick").disabled = true;
  $("bar").hidden = false;
  $("bar").max = file.size;
  $("bar").value = 0;
  let awake = null;
  try {
    // Without this the screen goes dark after a minute, and many phones then stop sending.
    awake = await navigator.wakeLock?.request("screen").catch(() => null);
    $("say").textContent = t("Sending. Keep this page open.");
    const id = await sendVideo(file, ask, (at) => { $("bar").value = at; });
    $("say").textContent = t("The laptop has the video. It is blurring faces now.");
    for (;;) {
      await new Promise((r) => setTimeout(r, 2000));
      const r = await ask(`/state/${id}`).catch(() => null);
      if (!r?.ok) { $("say").textContent = t("The laptop has the video. Look there for the result."); break; }
      const state = await r.json();
      if (state.state === "blurring") continue;
      $("say").textContent = state.state === "ready"
        ? t("Done. Watch the blurred copy on the laptop before you delete the video here.")
        : t("The laptop could not use this video: {why}", { why: state.tell });
      break;
    }
  } catch (e) {
    $("say").textContent = e.message;
  } finally {
    awake?.release();
    $("pick").disabled = false;
    $("pick").value = "";
  }
};
