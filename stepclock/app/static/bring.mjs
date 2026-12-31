// Bringing a video in: choose or record it, cut it, look through the blurred copy, add it.
import { $, S, agree, ask, button, decide, make, on, options, safely, say, who } from "./core.mjs";
import { num, t } from "./words.mjs";

const pause = (ms) => new Promise((r) => setTimeout(r, ms));

// ---- which part of it, which area, which clock ----
const cut = $("bring-form").elements, AREA = ["left", "top", "wide", "high"];
const area = () => AREA.map((k) => Number(cut[k].value));
const whole = ([x, y, w, h]) => x === 0 && y === 0 && w === 100 && h === 100;

function drawArea() {
  const [x, y, w, h] = area(), box = $("cut-area");
  Object.assign(box.style, { left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%` });
  box.hidden = whole(area());
}
for (const k of AREA) cut[k].oninput = drawArea;

/** Pull a rectangle over the picture with the mouse or a finger. */
let from = null;
const spot = (e) => {
  const box = $("cut-picture").getBoundingClientRect();
  return [(e.clientX - box.left) / box.width, (e.clientY - box.top) / box.height].map((n) => Math.round(100 * Math.min(1, Math.max(0, n))));
};
$("cut-picture").onpointerdown = (e) => { from = spot(e); $("cut-picture").setPointerCapture?.(e.pointerId); };
$("cut-picture").onpointermove = (e) => {
  if (!from) return;
  const to = spot(e), at = [0, 1].map((i) => Math.min(from[i], to[i])), size = [0, 1].map((i) => Math.abs(from[i] - to[i]));
  const all = size[0] < 5 || size[1] < 5 ? [0, 0, 100, 100] : [...at, ...size];      // a click takes the whole picture again
  AREA.forEach((k, i) => { cut[k].value = all[i]; });
  drawArea();
};
$("cut-picture").onpointerup = () => { from = null; };
$("cut-from").onclick = () => { cut.start.value = $("cut-video").currentTime.toFixed(1); };
$("cut-to").onclick = () => { cut.end.value = $("cut-video").currentTime.toFixed(1); };

let chosen = [];
function choose(files) {
  chosen = files;
  const old = $("cut-video").getAttribute("src");
  if (old) URL.revokeObjectURL(old);
  $("cut-video").removeAttribute("src");
  if (files.length && globalThis.URL?.createObjectURL) $("cut-video").src = URL.createObjectURL(files[0]);
  $("cut-part").disabled = files.length > 1;                   // the seconds of one file mean nothing in another
}
$("pick").onchange = () => choose([...$("pick").files]);
$("cut-video").onerror = () => { $("cut-picture").hidden = true; $("cut-blind").hidden = false; };
$("cut-video").onloadeddata = () => {
  $("cut-picture").hidden = false;
  $("cut-blind").hidden = true;
  const long = $("cut-video").duration;
  $("cut-seek").max = Number.isFinite(long) ? long : 0;        // a recording of the browser does not know its length
};
$("cut-seek").oninput = () => { $("cut-video").currentTime = Number($("cut-seek").value); };
$("normal-speed").onchange = () => { $("speed-field").hidden = $("normal-speed").checked; };

function plan() {
  const p = { blur: $("hide").checked };
  if ($("more-faces").checked) p.more = true;
  for (const k of ["start", "end"]) if (!$("cut-part").disabled && cut[k].value !== "") p[k] = cut[k].value;
  if (!whole(area())) p.area = area().join(",");
  if (!$("normal-speed").checked && cut.clock.value) p.clock = cut.clock.value;
  if (cut.clock_day.value) p.clock_day = cut.clock_day.value;
  return p;
}

// ---- sending it ----
let request = null;
/** Send one file and show how far it is. fetch() cannot tell, so this uses the older way. */
function sendFile(file, line) {
  const where = `/files?${new URLSearchParams({ name: file.name, ...plan() })}`;
  const began = Date.now();
  if (!globalThis.XMLHttpRequest) {
    return fetch(where, { method: "POST", body: file }).then(async (r) => {
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : t("The video could not be copied"));
    });
  }
  return new Promise((done, failed) => {
    const r = request = new XMLHttpRequest();
    r.open("POST", where);
    r.upload.onprogress = (e) => {
      const left = Math.round(((Date.now() - began) / 1000 / e.loaded) * (e.total - e.loaded));
      line.replaceChildren(make("progress", "", { max: e.total, value: e.loaded }),
        ` ${t("{done} of {total} GB", { done: num(e.loaded / 1e9, 2), total: num(e.total / 1e9, 2) })}`,
        left > 5 ? `, ${t("about {n} s left", { n: left })}` : "", " ", button(t("Stop"), () => r.abort()));
    };
    r.onload = () => {
      if (r.status < 300) return done();
      let why = null;
      try { why = JSON.parse(r.responseText).detail; } catch { /* no words from the server */ }
      failed(new Error(typeof why === "string" ? why : t("The video could not be copied")));
    };
    r.onerror = () => failed(new Error(t("The video could not be copied")));
    r.onabort = () => failed(new Error(t("You stopped this.")));
    r.send(file);
  }).finally(() => { request = null; });
}
addEventListener("beforeunload", (e) => { if (request || recorder) e.preventDefault(); });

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
    $("normal-speed").onchange();
    choose([]);
    drawArea();
    await followWaiting();
  } finally { $("bring").disabled = false; line.replaceChildren(); }
}
$("bring-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  const files = chosen.length ? chosen : [...$("pick").files];
  if (files.length) await bringIn(files); else throw new Error(t("Choose a video first"));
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

// ---- record with a camera of this computer ----
let recorder = null, stream = null;
function closeCamera() {
  stream?.getTracks().forEach((track) => track.stop());
  stream = null;
  $("camera-video").srcObject = null;
  $("camera-start").disabled = true;
}
$("camera-open").onclick = safely(async () => {
  if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder) throw new Error(t("This browser cannot record. Film with a phone or a camera and bring the file in"));
  closeCamera();
  const which = $("camera-which").value;
  try {
    // Pictures only. A microphone at a workplace would record what people say.
    stream = await navigator.mediaDevices.getUserMedia({ audio: false,
      video: { ...(which ? { deviceId: { exact: which } } : {}), width: { ideal: 1280 }, frameRate: { ideal: 30 } } });
  } catch (e) {
    throw new Error(e.name === "NotAllowedError" ? t("The browser was not allowed to use the camera") : t("No camera answers. Is it plugged in, and is no other program using it?"), { cause: e });
  }
  $("camera-video").srcObject = stream;
  const all = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
  options($("camera-which"), all.map((d, i) => [d.deviceId, d.label || t("Camera {n}", { n: i + 1 })]));
  $("camera-which").value = stream.getVideoTracks()[0].getSettings().deviceId ?? "";
  $("camera-start").disabled = false;
});
$("camera-which").onchange = () => $("camera-open").click();
$("camera-start").onclick = safely(async () => {
  if (recorder) return recorder.stop();
  const pieces = [], began = new Date();
  recorder = new globalThis.MediaRecorder(stream, { videoBitsPerSecond: 6e6 });
  recorder.ondataavailable = (e) => { if (e.data.size) pieces.push(e.data); };
  const clock = setInterval(() => {
    const s = Math.round((Date.now() - began) / 1000);
    $("camera-far").textContent = t("Recording for {minutes}:{seconds}", { minutes: Math.floor(s / 60), seconds: String(s % 60).padStart(2, "0") });
  }, 500);
  recorder.onstop = () => {
    clearInterval(clock);
    recorder = null;
    $("camera-start").textContent = t("Start recording");
    closeCamera();
    const day = new Date(began - began.getTimezoneOffset() * 6e4).toISOString().slice(0, 19).replace("T", "-").replaceAll(":", "");
    const file = new File(pieces, `recorded-${day}.webm`, { type: "video/webm" });
    choose([file]);
    $("camera-far").textContent = t("Recorded {name}. Cut it above if you like, then press Copy it in.", { name: file.name });
    $("pick").required = false;
    $("bring").scrollIntoView?.();
  };
  recorder.start(1000);                 // in pieces, so that a crash of the tab is the only thing that loses it
  $("camera-start").textContent = t("Stop recording");
});

// ---- look through a copy ----
// Here and not in a new window: that one opens in the normal browser, which does not have the key.
let look = null;
async function lookThrough(name) {
  const d = await ask(`/files/${encodeURIComponent(name)}/seen`);
  look = { name, at: 0, seen: new Set(), seconds: d.seconds, timer: null };
  $("copy-name").textContent = name;
  $("copy-video").src = `/files/${encodeURIComponent(name)}`;
  $("copy-steps").hidden = !d.seconds.length;
  $("copy-video").controls = !d.seconds.length;         // they would lie over the picture that has to be looked at
  $("copy-look").replaceChildren(...d.look_for.map((x) => {
    const label = make("label", "", { className: "check" }), box = make("input", undefined, { type: "checkbox", value: x.id });
    label.append(box, ` ${x.text}`);
    return label;
  }));
  $("copy-said").textContent = [d.checked ? t("looked through by {who} on {day}", { who: d.checked.by, day: d.checked.day }) : "",
    d.compressed > 1 ? t("This copy was made again {n} times. Each time loses a little detail.", { n: d.compressed - 1 }) : ""].filter(Boolean).join(". ");
  $("copy-dialog").showModal();
  showSecond(0);
}
function showSecond(i) {
  if (!look?.seconds.length) return;
  look.at = Math.min(look.seconds.length - 1, Math.max(0, i));
  const [second, boxes] = look.seconds[look.at];
  $("copy-video").pause();
  $("copy-video").currentTime = second;
  look.seen.add(look.at);
  $("copy-boxes").replaceChildren(...boxes.map(([x, y, w, h]) => {
    const box = make("i");
    Object.assign(box.style, { left: `${100 * x}%`, top: `${100 * y}%`, width: `${100 * w}%`, height: `${100 * h}%` });
    return box;
  }));
  $("copy-far").textContent = t("Second {n} of {all}. Seen: {seen}. Hidden here: {faces}.", { n: look.at + 1, all: look.seconds.length, seen: look.seen.size, faces: boxes.length });
}
function run(on_) {
  clearInterval(look?.timer);
  if (look) look.timer = on_ ? setInterval(() => (look.at < look.seconds.length - 1 ? showSecond(look.at + 1) : run(false)), 350) : null;
  $("copy-run").textContent = on_ ? t("Stop") : t("Show them all, three a second");
}
$("copy-run").onclick = () => run(!look.timer);
$("copy-play").onclick = $("copy-video").onclick = () => {
  run(false);
  if ($("copy-video").paused) $("copy-video").play(); else $("copy-video").pause();
};
$("copy-back").onclick = () => { run(false); showSecond(look.at - 1); };
$("copy-next").onclick = () => { run(false); showSecond(look.at + 1); };
$("copy-bare").onclick = () => {
  run(false);
  const next = look.seconds.findIndex(([, boxes], i) => i > look.at && !boxes.length);
  if (next < 0) $("copy-far").textContent = t("After this second, a face is hidden in every one."); else showSecond(next);
};
$("copy-video").onplay = () => $("copy-boxes").replaceChildren();
$("copy-close").onclick = () => $("copy-dialog").close();
$("copy-dialog").onclose = () => { run(false); look = null; $("copy-video").removeAttribute("src"); $("copy-video").load(); };
$("copy-checked").onclick = safely(async () => {
  const ticked = [...$("copy-look").querySelectorAll("input:checked")].map((x) => x.value);
  try {
    const name = who(), done = await ask(`/files/${encodeURIComponent(look.name)}/checked`, "POST", { who: name, looked_for: ticked });
    $("add-form").elements.path.value = `raw/${look.name}`;
    $("copy-dialog").close();
    say(t("looked through by {who} on {day}", { who: done.by, day: done.day }));
  } catch (e) { $("copy-said").textContent = e.message; }       // the line of the page is behind this window
});

// ---- what waits ----
const together = new Set();
export async function drawWaiting() {
  const files = await ask("/files");
  const ready = files.filter((f) => f.state === "ready");
  for (const n of together) if (!ready.some((f) => f.name === n)) together.delete(n);
  options($("add-form").elements.path, [["", t("choose a copy")], ...ready.map((f) => [f.path, f.name])]);
  $("join-parts").hidden = ready.length < 2;
  $("waiting").replaceChildren(...files.map((f) => {
    const li = make("li");
    if (f.state === "ready" && ready.length > 1) {
      const box = make("input", undefined, { type: "checkbox", checked: together.has(f.name) });
      box.setAttribute("aria-label", t("Join {name} with others", { name: f.name }));
      box.onchange = () => { if (box.checked) together.add(f.name); else together.delete(f.name); };
      li.append(box, " ");
    }
    li.append(make("strong", f.name));
    if (f.state === "ready") {
      li.append(button(t("Look through it"), safely(() => lookThrough(f.name))),
        button(t("Use this one"), () => { $("add-form").elements.path.value = f.path; $("add-form").elements.consent.focus(); }));
    }
    if (f.state === "blurring") {
      li.append(button(t("Stop"), safely(async () => { await ask(`/files/${encodeURIComponent(f.name)}`, "DELETE"); await drawWaiting(); })));
    } else if (f.state !== "arriving") {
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
$("join-parts").onclick = safely(async () => {
  const names = [...together].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  if (names.length < 2) throw new Error(t("Tick the files of one recording first"));
  if (!await agree(t("Join these in this order? {names}. The single copies go, and your originals stay.", { names: names.join(", ") }))) return;
  const made = await ask("/files/join", "POST", { names });
  together.clear();
  await drawWaiting();
  $("add-form").elements.path.value = `raw/${made.name}`;
});

export async function followWaiting() {
  while (await drawWaiting()) await pause(1500);
}
$("add").ontoggle = safely(async () => {
  if (!$("add").open) return;
  const last = S.videos.at(-1), form = $("add-form").elements;     // a shift is often many files of one worker
  if (last) for (const name of ["consent", "factory", "worker", "camera"]) form[name].value ||= last[name] ?? "";
  if (last) form.camera.value = last.camera;
  if (last) for (const name of ["ground", "noticed"]) form[name].value ||= last.facts[name] ?? "";
  await followWaiting();
}, true);

$("add-form").onsubmit = safely(async (e) => {
  e.preventDefault();
  $("add-video").disabled = true;
  try {
    const { ground, noticed, ...given } = Object.fromEntries(new FormData(e.target));
    const made = await decide("/videos", "POST", { ...given, facts: { ground, noticed }, who: $("who").value.trim() });
    if (!made) return;
    await on.videos();
    await drawWaiting();
    $("video").value = made.id;
    await on.video();
    on.features(made.id);
  } finally { $("add-video").disabled = false; }
});

/** Tell how far the long work on a video is, until it is done. */
on.features = (id) => {
  let copied = S.videos.find((v) => v.id === id)?.state !== "copying";
  const wait = setInterval(safely(async () => {
    const v = await ask(`/videos/${id}`);
    if (v.state === "copying") return say(t("Making the small copy for the player. This can take a minute."));
    if (!copied) {
      copied = true;
      await on.videos();
      if ($("video").value === String(id)) await on.video();
    }
    if (v.state === "waiting") return say(t("You can label now. The features wait for those of another video."));
    if (v.state === "working") return say([t("You can label now. The features are still being made."), v.expect].filter(Boolean).join(" "));
    clearInterval(wait);
    await on.videos();
    await on.refresh();
    say(v.state === "ready" ? t("The features are ready.") : v.error);
  }), 2000);
};
