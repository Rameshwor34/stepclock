// The rules of labelling, without anything on the screen, so they can be tested alone.
import { num, t } from "./words.mjs";

export class Labeller {
  constructor(steps) {
    this.steps = steps;
    this.start = null;
    this.ends = {};
  }

  get last() {
    const t = Object.values(this.ends);
    return t.length ? Math.max(...t) : this.start;
  }

  get next() {
    return this.steps.find((s) => !(s.id in this.ends) && s.id > this.lastStep) ?? null;
  }

  get lastStep() {
    return Math.max(0, ...Object.keys(this.ends).map(Number));
  }

  begin(at) {
    this.start = at;
    this.ends = {};
  }

  // "This step ends now." Returns the whole repeat when it was the last step, otherwise null.
  mark(id, at) {
    if (this.start === null) throw new Error(t("Press S where the repeat starts"));
    if (id <= this.lastStep) throw new Error(t("Step {id} is marked already. Backspace takes it back", { id }));
    if (at <= this.last) throw new Error(t("This must be later than the edge before it"));
    const missing = this.steps.find((s) => s.id < id && !(s.id in this.ends) && !s.may_skip);
    if (missing) throw new Error(t("Step {id} has no end yet", { id: missing.id }));
    this.ends[id] = at;
    if (id !== this.steps.at(-1).id) return null;
    const done = { start: this.start, ends: this.ends, kind: "normal" };
    this.begin(at);
    return done;
  }

  // Something unusual happened: the repeat ends here, whatever steps are missing.
  closeOdd(at, reason) {
    if (this.start === null) throw new Error(t("Press S where the repeat starts"));
    if (at <= this.last) throw new Error(t("This must be later than the edge before it"));
    const id = Math.min(this.lastStep + 1, this.steps.at(-1).id);
    const done = { start: this.start, ends: { ...this.ends, [id]: at }, kind: "odd", reason };
    this.begin(at);
    return done;
  }

  undo() {
    if (this.lastStep) delete this.ends[this.lastStep];
    else this.start = null;
  }
}

// Every edge that still needs a look, the most doubtful one first.
export function reviewQueue(repeats) {
  return repeats
    .filter((r) => !r.approved)
    .flatMap((r) => r.edges.map((e) => ({ ...e, repeat: r })))
    .sort((a, b) => (b.doubt ?? -1) - (a.doubt ?? -1));
}

export const shown = (repeats, from, to) => repeats.filter((r) => r.end > from && r.start < to);

export function nearest(edges, t) {
  return edges.reduce((best, e) =>
    best === null || Math.abs(e.seconds - t) < Math.abs(best.seconds - t) ? e : best, null);
}

export const clock = (t) =>
  `${Math.floor(t / 60)}:${num(t % 60, 2).padStart(5, "0")}`;
