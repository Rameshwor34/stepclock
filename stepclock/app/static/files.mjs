// Bringing a video in, the phone, what this computer lacks, and what is known about a video.
import { $, S, agree, ask, button, decide, film, make, on, options, safely, say, video, who } from "./core.mjs";
import { num, t } from "./words.mjs";

const minutes = (v) => t("{n} min", { n: Math.max(1, Math.round((v.seconds ?? 0) / 60)) });
const STATE = { failed: t("failed"), working: t("working") };

export async function loadVideos() {
  S.videos = await ask("/videos");
  listVideos();
  $("find-label").hidden = S.videos.length < 8 && S.jobs.length < 8;
  if (!S.videos.length) await firstStart();
  return S.videos;
}

/** The video that is open stays in the list, whatever somebody looks for. */
function listVideos(words = "") {
  const now = video(), fits = (v) => words.toLowerCase().split(/\s+/).every((w) =>
    [v.id, v.worker, v.factory, v.added.slice(0, 10), v.path, ...Object.values(v.facts ?? {})].join(" ").toLowerCase().includes(w));
  const shown = S.videos.filter((v) => !words || String(v.id) === now || fits(v));
  options($("video"), shown.map((v) => [v.id, [`${v.id}`, v.worker, v.added.slice(0, 10), minutes(v), STATE[v.state]].filter(Boolean).join(" · ")]));
  [...$("video").options].forEach((o, i) => { o.title = shown[i].path; });
}
$("find").oninput = () => {
  const words = $("find").value.trim();
  listVideos(words);
  const jobs = S.jobs.filter((j) => j.job === S.job?.job || !words || j.job.replaceAll("_", " ").includes(words.toLowerCase()));
  options($("job"), jobs.map((j) => [j.job, j.job.replaceAll("_", " ")]));
};

async function firstStart() {
  const missing = (await ask("/computer")).filter((r) => !r.ok && (GET[r.id] || r.id === "ffmpeg"));
  if (missing.length) {
    $("computer").open = true;
    return say(t("Welcome. First get what is missing. It is listed under This computer."));
  }
  say(t("No video yet. Choose one below the player."));
  $("add").open = true;
}

// ---- what the study says about this video ----
const ABOUT = ["consent", "factory", "worker", "camera", "delete_after"];
const CONDITIONS = ["day", "shift", "tool", "light", "batch", "experience"];
export function drawAbout() {
  const v = film(), form = $("about-form");
  $("about").hidden = !v;
  if (!v) return;
  for (const name of ABOUT) form.elements[name].value = v[name] ?? "";
  for (const name of CONDITIONS) form.elements[name].value = v.facts[name] ?? "";
  const holes = v.facts.gaps?.length ?? 0;
  $("about-facts").textContent = [v.facts.called ?? "", v.path, minutes(v), t("{n} pictures a second", { n: num(v.fps ?? 0, 1) }),
    v.facts.width ? `${v.facts.width} × ${v.facts.height}` : "",
    holes ? t("{n} holes in the recording. Repeats across a hole are left out", { n: holes }) : "",
    v.facts.agreed_by ? t("questions answered by {who}", { who: v.facts.agreed_by }) : ""].filter(Boolean).join(" · ");
}
$("about-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const v = film(), given = Object.fromEntries(new FormData(e.target)), id = v.id;
  const body = Object.fromEntries(ABOUT.filter((k) => given[k].trim() !== (v[k] ?? "")).map((k) => [k, given[k]]));
  if (CONDITIONS.some((k) => given[k].trim() !== (v.facts[k] ?? ""))) body.facts = Object.fromEntries(CONDITIONS.map((k) => [k, given[k].trim()]));
  if (!Object.keys(body).length) return say(t("Nothing was changed."));
  await ask(`/videos/${id}`, "PATCH", { ...body, who: who() });
  await loadVideos();
  $("video").value = id;
  drawAbout();
  await on.refresh();
  say(t("Saved. The earlier entry stays in the record."));
});
$("delete-video").onclick = safely(async () => {
  const id = Number(video()), name = who();
  if (!await agree(t("This deletes video {id} with its files, labels and times, also from the copies of the study. Nothing brings it back.", { id }), { word: id, yes: t("Delete this video") })) return;
  const r = await ask(`/videos/${id}?${new URLSearchParams({ who: name, number: id })}`, "DELETE");
  await loadVideos();
  await on.video();
  await drawStudy();
  say(t("Deleted video {id} and {files} files. Sheets that you saved elsewhere are still there.", { id, files: r.files }));
});

// ---- the study as a whole ----
export async function drawStudy() {
  const s = await ask("/study");
  document.title = `${s.name} · Stepclock`;
  $("version").textContent = [`Stepclock ${s.version}`, s.encoder, s.folder].join(" · ");
  const late = s.delete.filter((r) => r.days <= 0), soon = s.delete.filter((r) => r.days > 0);
  const name = (r) => t("video {id}", { id: r.video });
  $("due").hidden = !s.delete.length;
  $("due").replaceChildren([
    late.length ? t("To be deleted now: {videos}.", { videos: late.map(name).join(", ") }) : "",
    soon.length ? t("To be deleted within a week: {videos}.", { videos: soon.map((r) => `${name(r)} (${r.deadline})`).join(", ") }) : "",
  ].filter(Boolean).join(" "), " ", button(t("Show"), () => {
    $("video").value = s.delete[0].video;
    on.video();
    $("about").open = true;
    $("about").scrollIntoView?.();
  }));
}

// ---- bring a video in ----
// Here and not in a new window: that one opens in the normal browser, which does not have the key.
function watchCopy(name) {
  $("copy-name").textContent = name;
  $("copy-video").src = `/files/${encodeURIComponent(name)}`;
  $("copy-dialog").showModal();
}
$("copy-close").onclick = () => $("copy-dialog").close();
$("copy-dialog").onclose = () => { $("copy-video").removeAttribute("src"); $("copy-video").load(); };

async function drawWaiting() {
  const files = await ask("/files");
  const ready = files.filter((f) => f.state === "ready");
  options($("add-form").elements.path, [["", t("choose a copy")], ...ready.map((f) => [f.path, f.name])]);
  $("waiting").replaceChildren(...files.map((f) => {
    const li = make("li");
    li.append(make("strong", f.name));
    if (f.state === "ready") {
      li.append(button(t("Watch"), () => watchCopy(f.name)),
        button(t("Use this one"), () => { $("add-form").elements.path.value = f.path; $("add-form").elements.consent.focus(); }));
    }
    if (f.state !== "arriving" && f.state !== "blurring") {
      li.append(button(t("Delete this copy"), safely(async () => {
        if (!await agree(t("Delete the copy {name}? Your original stays.", { name: f.name }))) return;
        await ask(`/files/${encodeURIComponent(f.name)}`, "DELETE");
        await drawWaiting();
      })));
    }
    if (f.total) li.append(make("progress", "", { max: f.total, value: f.done }));
    const tell = f.state === "arriving" ? t("Arriving.") : f.state === "blurring" ? t("Blurring. This can take several minutes.") : f.tell;
    if (tell) li.append(make("small", tell, { className: f.state === "failed" ? "question" : "hint" }));
    return li;
  }));
  return files.some((f) => ["arriving", "blurring"].includes(f.state));
}

export async function followWaiting() {
  while (await drawWaiting()) await new Promise((r) => setTimeout(r, 1500));
}

/** Send one file and show how far it is. fetch() cannot tell, so this uses the older way. */
function sendFile(file, line) {
  const where = `/files?${new URLSearchParams({ name: file.name, blur: $("hide").checked })}`;
  const began = Date.now();
  if (!globalThis.XMLHttpRequest) {
    return fetch(where, { method: "POST", body: file }).then(async (r) => {
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : t("The video could not be copied"));
    });
  }
  return new Promise((done, failed) => {
    const r = new XMLHttpRequest();
    r.open("POST", where);
    r.upload.onprogress = (e) => {
      const left = Math.round(((Date.now() - began) / 1000 / e.loaded) * (e.total - e.loaded));
      line.replaceChildren(make("progress", "", { max: e.total, value: e.loaded }),
        ` ${t("{done} of {total} GB", { done: num(e.loaded / 1e9, 2), total: num(e.total / 1e9, 2) })}`,
        left > 5 ? `, ${t("about {n} s left", { n: left })}` : "");
    };
    r.onload = () => {
      if (r.status < 300) return done();
      let why = null;
      try { why = JSON.parse(r.responseText).detail; } catch { /* no words from the server */ }
      failed(new Error(typeof why === "string" ? why : t("The video could not be copied")));
    };
    r.onerror = () => failed(new Error(t("The video could not be copied")));
    r.send(file);
  });
}

async function bringIn(files) {
  $("bring").disabled = true;
  const line = $("bring-far");
  try {
    for (const [i, file] of files.entries()) {
      say(files.length > 1 ? t("Copying video {i} of {n}. Keep this page open.", { i: i + 1, n: files.length }) : t("Copying the video. Keep this page open."));
      await sendFile(file, line);
    }
    say("");
    $("bring-form").reset();
    await followWaiting();
  } finally { $("bring").disabled = false; line.replaceChildren(); }
}
$("bring-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const files = [...$("pick").files];
  if (files.length) await bringIn(files);
});
$("add").ondragover = (e) => { e.preventDefault(); $("add").classList.add("over"); };
$("add").ondragleave = () => $("add").classList.remove("over");
$("add").ondrop = safely(async (e) => {
  e.preventDefault();
  $("add").classList.remove("over");
  $("add").open = true;
  const files = [...e.dataTransfer.files];
  if (files.length) await bringIn(files);
});
$("add").ontoggle = safely(async () => {
  if (!$("add").open) return;
  const last = S.videos.at(-1), form = $("add-form").elements;     // a shift is often many files of one worker
  if (last) for (const name of ["consent", "factory", "worker", "camera"]) form[name].value ||= last[name] ?? "";
  if (last) form.camera.value = last.camera;
  await followWaiting();
}, true);

$("add-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  $("add-video").disabled = true;
  try {
    say(t("Making the small copy for the player. This can take a minute."));
    const made = await decide("/videos", "POST", { ...Object.fromEntries(new FormData(e.target)), who: $("who").value.trim() });
    say("");
    if (!made) return;
    await loadVideos();
    await drawWaiting();
    $("video").value = made.id;
    await on.video();
    followFeatures(made.id);
  } finally { $("add-video").disabled = false; }
});

function followFeatures(id) {
  const wait = setInterval(safely(async () => {
    const v = await ask(`/videos/${id}`);
    if (v.state === "working") return say([t("You can label now. The features are still being made."), v.expect].filter(Boolean).join(" "));
    clearInterval(wait);
    await loadVideos();
    say(v.state === "ready" ? t("The features are ready.") : v.error);
  }), 2000);
}

// ---- a phone on the same Wi-Fi ----
function drawPhone(info) {
  $("phone-on").hidden = info.on;
  $("phone-open").hidden = !info.on;
  $("phone-why").textContent = info.why ?? "";
  if (!info.on) return;
  $("phone-host").textContent = info.address.split("/#")[0];
  $("phone-print").textContent = info.fingerprint;
  $("phone-qr").src = `/phone/qr.svg?${Date.now()}`;           // each time it is turned on, a new code
}
const followPhone = safely(async () => {
  // What the phone sends shows up below without a click, as long as this is allowed.
  for (;;) {
    const info = await ask("/phone");
    if (!info.on) return drawPhone(info);
    await drawWaiting();
    await new Promise((r) => setTimeout(r, 3000));
  }
});
$("phone-on").onclick = safely(async () => { drawPhone(await ask("/phone", "POST")); followPhone(); });
$("phone-off").onclick = safely(async () => { drawPhone(await ask("/phone", "DELETE")); });
$("phone").ontoggle = safely(async () => {
  const info = await ask("/phone");
  drawPhone(info);
  if ($("phone").open && info.on) followPhone();
});

// ---- what the program can download by itself, with one click of the person at the page ----
const GET = { weights: ["weights", t("Get the video model")],
  "face detector": ["detector", t("Get the face detector (0.2 MB)")],
  "blurred copies": ["copies", t("Blur them again (all labels stay)")],
  ffmpeg: ["ffmpeg", t("Install ffmpeg")] };

async function followDownload(what, line) {
  for (;;) {
    const d = await ask(`/computer/${what}`);
    if (d.state === "failed") throw new Error(t("{why}. Click again to go on where it stopped", { why: d.tell }));
    if (d.state !== "working") return;
    const far = what === "copies" ? t("{done} of {total} videos", d)
      : t("{done} of {total} GB", { done: num(d.done / 1e9, 2), total: num(d.total / 1e9, 2) });
    line.replaceChildren(d.total ? make("progress", "", { max: 1, value: d.done / d.total }) : "", ` ${d.total ? far : t("Starting")}`);
    await new Promise((r) => setTimeout(r, 1000));
  }
}

const drawComputer = safely(async () => {
  if (!$("computer").open) return;
  $("computer-rows").replaceChildren(make("li", t("Looking. This can take a moment.")));
  const rows = await ask("/computer");
  $("computer-rows").replaceChildren(...rows.map((r) => {
    const li = make("li", `${r.name}: ${r.tell}`, { className: r.ok ? "ok" : "" });
    if (r.ok || !GET[r.id]) return li;
    const [what, words] = GET[r.id];
    const go = make("button", words, { type: "button" }), line = make("small", "");
    const get = (order) => safely(async () => {
      go.disabled = true;
      try {
        if (order) await ask(`/computer/${what}`, "POST");
        await followDownload(what, line);
        await drawComputer();
      } finally { go.disabled = false; }
    });
    go.onclick = get(true);
    li.append(make("br"), go, line);
    // The page may have been reloaded while a download was running.
    ask(`/computer/${what}`).then((d) => { if (d.state === "working") get(false)(); });
    return li;
  }));
}, true);
$("computer").ontoggle = drawComputer;
$("look-newer").onclick = safely(async () => {
  const r = await ask("/newer", "POST"), line = $("newer-said");
  line.replaceChildren(r.tell);
  if (r.page) line.append(" ", make("a", t("Open the page with the versions"), { href: r.page, target: "_blank", rel: "noreferrer" }));
});
$("other-folder").onclick = safely(async () => {
  const list = make("label", `${t("New folder")} `), field = make("input", undefined, { size: 40, placeholder: "D:\\Stepclock" });
  list.append(field);
  if (!await agree(t("The whole study is copied there, and the program opens it from the next start on. The old folder stays until you delete it."),
    { more: list, yes: t("Copy it") })) return;
  await ask("/folder", "PUT", { value: field.value.trim(), who: who() });
  await followDownload("folder", $("newer-said"));
  $("newer-said").textContent = t("Copied. Close Stepclock and open it again. When everything is there, delete the old folder.");
});
