// A second camera at the same workplace, shown next to the first. Only the first one is labelled and
// timed. The second helps the person where a hand or a part cannot be seen in the first.
import { $, S, ask, film, on, options, safely, say, who } from "./core.mjs";
import { player } from "./watch.mjs";
import { t } from "./words.mjs";

const second = $("beside-video");
let tie = null;             // { video, later } of the video that is open

/** The same moment of the other recording. Before it began, its first picture stands. */
const there = () => Math.max(0, player.currentTime - tie.later);

function follow() {
  if (!tie?.video || $("beside").hidden || $("beside-free").checked) return;
  second.playbackRate = player.playbackRate;
  // While both play, a tenth of a second apart is not seen, and each jump makes the picture stop.
  if (Math.abs(second.currentTime - there()) > (player.paused ? .001 : .1)) second.currentTime = there();
  if (player.paused !== second.paused) { if (player.paused) second.pause(); else second.play()?.catch?.(() => {}); }
}
for (const what of ["timeupdate", "seeked", "play", "pause", "ratechange"]) player.addEventListener(what, follow);

export function drawBeside() {
  const v = film(), now = v?.facts?.beside ?? null;
  const others = S.videos.filter((o) => o.id !== v?.id);
  options($("beside-which"), [["", t("none")], ...others.map((o) => [o.id, `${o.id} · ${o.worker} · ${o.facts?.called ?? o.path}`])]);
  $("beside-which").value = now ? String(now.video) : "";
  const known = now && others.some((o) => o.id === now.video);
  const same = tie && now && tie.video === now.video && !$("beside").hidden;
  tie = known ? now : null;
  $("beside").hidden = !known;
  if (!known) return second.removeAttribute("src");
  if (!same) second.src = `/videos/${now.video}/file`;
  follow();
}

async function keep(other, later) {
  await ask(`/videos/${film().id}/beside`, "PUT", { who: who(), other, later });
  const open = film().id;
  await on.videos();
  $("video").value = open;
  drawBeside();
}
$("beside-which").onchange = safely(async () => {
  const other = Number($("beside-which").value) || null;
  await keep(other, 0);
  if (!other) return;
  $("beside-free").checked = true;
  $("beside-free").onchange();
  say(t("Stop both videos at the same event, such as a clap of the hands. Then press: Both show the same moment."));
});
$("beside-free").onchange = () => { second.controls = $("beside-free").checked; follow(); };
$("beside-same").onclick = safely(async () => {
  await keep(tie.video, player.currentTime - second.currentTime);
  $("beside-free").checked = false;
  $("beside-free").onchange();
  say(t("From now on both videos move together."));
});
