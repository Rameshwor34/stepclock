// Small drawings of times. Each has a sentence for people who cannot see it.
import { num } from "./words.mjs";

const SVG = "http://www.w3.org/2000/svg";
function part(name, props, text) {
  const e = document.createElementNS(SVG, name);
  for (const [k, v] of Object.entries(props)) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  return e;
}

export function drawing(width, height, said, parts) {
  const svg = part("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": said, class: "chart" });
  svg.append(part("title", {}, said), ...parts);
  return svg;
}

/** The time of one step, repeat after repeat, from zero up. far: places that lie far from the rest. */
export function curve(values, said, far = []) {
  const known = values.map((v, i) => [i, v]).filter(([, v]) => v !== null);
  const top = 1.08 * Math.max(...known.map(([, v]) => v), 1e-9);
  const x = (i) => 4 + (i * 232) / Math.max(1, values.length - 1), y = (v) => 62 - (56 * v) / top;
  const mean = known.reduce((a, [, v]) => a + v, 0) / known.length;
  return drawing(240, 66, said, [
    part("line", { x1: 0, x2: 240, y1: 62, y2: 62, class: "axis" }),
    part("line", { x1: 0, x2: 240, y1: y(mean), y2: y(mean), class: "mean" }),
    part("polyline", { points: known.map(([i, v]) => `${x(i)},${y(v)}`).join(" "), class: "curve" }),
    ...far.map((i) => part("circle", { cx: x(i), cy: y(values[i]), r: 3.5, class: "far" }))]);
}

/** lanes: [{ name, bars: [{ name, at, long }] }] on one axis of seconds. */
export function lanesChart(lanes, long, said) {
  const x = (s) => 130 + (560 * s) / long, tall = 34;
  const parts = [];
  lanes.forEach((lane, i) => {
    parts.push(part("text", { x: 0, y: 22 + i * tall }, lane.name.slice(0, 18)));
    lane.bars.forEach((b, k) => {
      parts.push(part("rect", { x: x(b.at), y: 6 + i * tall, width: Math.max(1, x(b.long) - x(0)), height: 24, class: `bar${k % 2}` }));
      if (x(b.long) - x(0) > 40) parts.push(part("text", { x: x(b.at) + 4, y: 22 + i * tall, class: "inside" }, b.name.slice(0, Math.floor((x(b.long) - x(0)) / 7.5))));
    });
  });
  const end = lanes.length * tall + 6;
  for (let k = 0; k <= 4; k++) {
    const s = (long * k) / 4;
    parts.push(part("line", { x1: x(s), x2: x(s), y1: 0, y2: end, class: "axis" }),
      part("text", { x: x(s) - 8, y: end + 14 }, num(s, 1)));
  }
  return drawing(720, end + 20, said, parts);
}

/** stations: [{ name, pace, value: { kind: seconds }, people }] against the takt. */
export function lineChart(stations, takt, said) {
  const top = 1.1 * Math.max(takt ?? 0, ...stations.map((s) => s.pace)), each = 700 / stations.length;
  const y = (v) => 180 - (170 * v) / top;
  const parts = [part("line", { x1: 0, x2: 720, y1: 180, y2: 180, class: "axis" })];
  stations.forEach((s, i) => {
    let at = 0;
    for (const kind of ["adds value", "needed", "waste", "not said"]) {
      const long = (s.value[kind] ?? 0) / s.people;
      if (long) parts.push(part("rect", { x: 10 + (i + .15) * each, y: y(at + long), width: .7 * each, height: y(at) - y(at + long), class: kind.replace(" ", "-") }));
      at += long;
    }
    parts.push(part("text", { x: 10 + (i + .15) * each, y: 196 }, s.name.slice(0, Math.max(4, Math.floor(each / 8)))));
  });
  if (takt) parts.push(part("line", { x1: 0, x2: 720, y1: y(takt), y2: y(takt), class: "takt" }));
  return drawing(720, 204, said, parts);
}
