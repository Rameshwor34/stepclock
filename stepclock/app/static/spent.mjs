// Counts the minutes in which a person works on a job. The number stays in the study on this computer.
import { S, ask, video } from "./core.mjs";

const EVERY = 15, QUIET = 60;           // seconds
let last = -Infinity;
const seconds = () => performance.now() / 1000;
for (const what of ["pointerdown", "keydown", "wheel"]) document.addEventListener(what, () => { last = seconds(); }, { passive: true, capture: true });

/** Somebody who watches a video for a minute without a key is at work too, longer than that is a break. */
export const atWork = () => !document.hidden && seconds() - last < QUIET;

setInterval(() => {
  if (atWork() && S.job && video()) ask(`/videos/${video()}/spent?job=${S.job.job}&seconds=${EVERY}`, "POST").catch(() => {});
}, EVERY * 1000).unref?.();
