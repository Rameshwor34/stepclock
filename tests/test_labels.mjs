// Run with: node --test tests/
import assert from "node:assert/strict";
import { test } from "node:test";
import { Labeller, nearest, reviewQueue, shown } from "../stepclock/app/static/labels.mjs";

const steps = [{ id: 1 }, { id: 2, may_skip: true }, { id: 3 }];

test("a full repeat is handed over, and the next one starts where it ended", () => {
  const l = new Labeller(steps);
  l.begin(10);
  assert.equal(l.mark(1, 12), null);
  assert.equal(l.mark(2, 14), null);
  assert.deepEqual(l.mark(3, 17), { start: 10, ends: { 1: 12, 2: 14, 3: 17 }, kind: "normal" });
  assert.equal(l.start, 17);
  assert.deepEqual(l.ends, {});
});

test("a step cannot end before it started", () => {
  const l = new Labeller(steps);
  l.begin(10);
  assert.throws(() => l.mark(1, 9), /later/);
  assert.throws(() => l.mark(1, 10), /later/);
});

test("a step needs a start first", () => {
  assert.throws(() => new Labeller(steps).mark(1, 3), /start/);
});

test("a step that may be skipped can be left out, another one cannot", () => {
  const l = new Labeller(steps);
  l.begin(0);
  l.mark(1, 2);
  assert.deepEqual(l.mark(3, 5).ends, { 1: 2, 3: 5 });
  l.begin(6);
  assert.throws(() => l.mark(2, 8), /step 1/i);
});

test("undo takes back one key at a time", () => {
  const l = new Labeller(steps);
  l.begin(0);
  l.mark(1, 2);
  l.undo();
  assert.deepEqual(l.ends, {});
  assert.equal(l.start, 0);
  l.undo();
  assert.equal(l.start, null);
});

test("an odd repeat can be closed early", () => {
  const l = new Labeller(steps);
  l.begin(0);
  l.mark(1, 2);
  assert.deepEqual(l.closeOdd(9, "drops an item"),
    { start: 0, ends: { 1: 2, 2: 9 }, kind: "odd", reason: "drops an item" });
});

test("the most doubtful edges come first, and approved repeats are left out", () => {
  const edge = (id, doubt) => ({ id, doubt, step: 1, seconds: id });
  const q = reviewQueue([
    { id: 1, approved: false, edges: [edge(1, 0.1), edge(2, 0.9)] },
    { id: 2, approved: true, edges: [edge(3, 5)] },
    { id: 3, approved: false, edges: [edge(4, null), edge(5, 0.4)] }]);
  assert.deepEqual(q.map((e) => e.id), [2, 5, 1, 4]);
});

test("the strip shows only what touches its window", () => {
  const r = [{ start: 0, end: 5 }, { start: 5, end: 12 }, { start: 40, end: 45 }];
  assert.deepEqual(shown(r, 10, 30), [r[1]]);
});

test("the edge next to the picture is found", () => {
  const e = [{ seconds: 1 }, { seconds: 4 }, { seconds: 9 }];
  assert.equal(nearest(e, 5).seconds, 4);
  assert.equal(nearest([], 5), null);
});
