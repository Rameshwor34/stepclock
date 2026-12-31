// The first steps for somebody who sees Stepclock for the first time, and the help.
import { $, S, ask, make, on, safely, say } from "./core.mjs";
import { t } from "./words.mjs";

const done = () => localStorage.getItem("tour") === "done";
let running = false;

/** What there is already, so that the list ticks itself off. */
export function drawTour() {
  if (!S.videos.length && !done()) running = true;
  if (!running) return;
  const mine = S.repeats.filter((r) => r.source === "person").length;
  const steps = [
    [S.videos.length, t("Bring in a video, or take the made-up one.")],
    [S.jobs.length, t("Write down the steps of the job under New job.")],
    [mine > 0, t("Choose first labelling. Play the video, press S where a repeat starts, and the number of each step where it ends.")],
    [mine > 2, t("Label two more repeats.")],
    [S.repeats.some((r) => r.source === "model"), t("Open Review and press Learn. The program finds the other repeats.")]];
  $("tour").hidden = false;
  $("tour-try").hidden = Boolean(S.videos.length);
  $("tour-steps").replaceChildren(...steps.map(([ok, text]) => make("li", text, { className: ok ? "ok" : "" })));
  if (steps.every(([ok]) => ok)) end();
}
function end() {
  running = false;
  localStorage.setItem("tour", "done");
  $("tour").hidden = true;
}
$("tour-close").onclick = end;
$("tour-try").onclick = safely(async () => {
  $("tour-try").disabled = true;
  try {
    say(t("Drawing a short video of a box that moves. This takes a few seconds."));
    const { video } = await ask("/tour", "POST");
    say("");
    await on.start(video);
  } finally { $("tour-try").disabled = false; }
});

$("help").onclick = () => $("help-dialog").showModal();
$("help-close").onclick = () => $("help-dialog").close();
