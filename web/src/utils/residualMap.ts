import type { Limits, ResidualMap, ResidualWindow } from '../api/types';
import { quantile } from './report';

export type Hsl = [number, number, number];

export interface MapScale {
  max: number;
  ticks: number[];
  clipped: boolean;
}

export type WindowKind = 'measured' | 'inconclusive' | 'not_measurable';

export const windowKind = (w: ResidualWindow): WindowKind =>
  w.state === 'measured' && w.length_um !== null ? 'measured' : w.state === 'inconclusive' ? 'inconclusive' : 'not_measurable';

export const mapScale = (maps: ResidualMap[], limits: Limits): MapScale => {
  const values = maps.flatMap((m) =>
    m.windows.filter((w) => windowKind(w) === 'measured').map((w) => w.length_um as number)
  );
  const high = quantile(values, 0.95) ?? limits.tissue_um;
  const raw = Math.min(Math.max(high, limits.tissue_um), limits.region_um);
  const max = raw <= limits.tissue_um * 1.05 ? limits.tissue_um : Math.ceil(raw);
  const ticks: number[] = [0];
  for (const t of [limits.nucleus_um, limits.tissue_um, max]) {
    if (t > max || t <= ticks[ticks.length - 1]) continue;
    if (t - ticks[ticks.length - 1] >= max * 0.12) ticks.push(t);
    else if (t === limits.tissue_um && ticks.length > 1) ticks[ticks.length - 1] = t;
  }
  return { max, ticks, clipped: values.some((v) => v > max) };
};

export const rampColour = (value: number, scale: MapScale, stops: Hsl[]): string => {
  const t = Math.min(1, Math.max(0, value / scale.max)) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(t));
  const f = t - i;
  const mix = (k: 0 | 1 | 2) => stops[i][k] + (stops[i + 1][k] - stops[i][k]) * f;
  return `hsl(${mix(0).toFixed(1)} ${mix(1).toFixed(1)}% ${mix(2).toFixed(1)}%)`;
};

export interface MapCounts {
  windows: number;
  measured: number;
  inconclusive: number;
  notMeasurable: number;
  report: number;
}

export const mapCounts = (map: ResidualMap): MapCounts => {
  const out: MapCounts = { windows: map.windows.length, measured: 0, inconclusive: 0, notMeasurable: 0, report: 0 };
  for (const w of map.windows) {
    const kind = windowKind(w);
    if (kind === 'measured') {
      out.measured += 1;
      if (w.report) out.report += 1;
    } else if (kind === 'inconclusive') out.inconclusive += 1;
    else out.notMeasurable += 1;
  }
  return out;
};

export const largestUnreadGroup = (map: ResidualMap): ResidualWindow[] => {
  const cells = map.windows.filter((w) => windowKind(w) === 'inconclusive');
  const key = (x: number, y: number) => `${x},${y}`;
  const open = new Map(cells.map((w) => [key(w.x, w.y), w]));
  let best: ResidualWindow[] = [];
  for (const start of cells) {
    if (!open.has(key(start.x, start.y))) continue;
    const group: ResidualWindow[] = [];
    const stack = [start];
    open.delete(key(start.x, start.y));
    while (stack.length) {
      const cur = stack.pop() as ResidualWindow;
      group.push(cur);
      for (let dx = -1; dx <= 1; dx++) {
        for (let dy = -1; dy <= 1; dy++) {
          const k = key(cur.x + dx, cur.y + dy);
          const next = open.get(k);
          if (next) {
            open.delete(k);
            stack.push(next);
          }
        }
      }
    }
    if (group.length > best.length) best = group;
  }
  return best;
};

export interface Edge {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface Point {
  x: number;
  y: number;
}

export const groupLoops = (group: ResidualWindow[], size: number): Point[][] => {
  const has = new Set(group.map((w) => `${w.x},${w.y}`));
  const out = new Map<string, Point[]>();
  const add = (a: Point, b: Point) => {
    const k = `${a.x},${a.y}`;
    out.set(k, [...(out.get(k) ?? []), a, b]);
  };
  for (const w of group) {
    const x0 = w.x * size;
    const y0 = w.y * size;
    const x1 = x0 + size;
    const y1 = y0 + size;
    if (!has.has(`${w.x},${w.y - 1}`)) add({ x: x0, y: y0 }, { x: x1, y: y0 });
    if (!has.has(`${w.x + 1},${w.y}`)) add({ x: x1, y: y0 }, { x: x1, y: y1 });
    if (!has.has(`${w.x},${w.y + 1}`)) add({ x: x1, y: y1 }, { x: x0, y: y1 });
    if (!has.has(`${w.x - 1},${w.y}`)) add({ x: x0, y: y1 }, { x: x0, y: y0 });
  }
  const used = new Set<string>();
  const edgeKey = (a: Point, b: Point) => `${a.x},${a.y}>${b.x},${b.y}`;
  const loops: Point[][] = [];
  for (const flat of out.values()) {
    for (let i = 0; i < flat.length; i += 2) {
      if (used.has(edgeKey(flat[i], flat[i + 1]))) continue;
      const loop: Point[] = [];
      let a = flat[i];
      let b = flat[i + 1];
      while (!used.has(edgeKey(a, b))) {
        used.add(edgeKey(a, b));
        loop.push(a);
        const next = out.get(`${b.x},${b.y}`) ?? [];
        let best: Point | null = null;
        let bestTurn = -Infinity;
        for (let j = 0; j < next.length; j += 2) {
          if (used.has(edgeKey(next[j], next[j + 1]))) continue;
          const turn = (b.x - a.x) * (next[j + 1].y - next[j].y) - (b.y - a.y) * (next[j + 1].x - next[j].x);
          if (turn > bestTurn) {
            bestTurn = turn;
            best = next[j + 1];
          }
        }
        if (!best) break;
        a = b;
        b = best;
      }
      const corners = loop.filter((p, j) => {
        const prev = loop[(j + loop.length - 1) % loop.length];
        const nxt = loop[(j + 1) % loop.length];
        return (p.x - prev.x) * (nxt.y - p.y) !== (p.y - prev.y) * (nxt.x - p.x);
      });
      if (corners.length) loops.push(corners);
    }
  }
  return loops;
};

export const groupBoundary = (group: ResidualWindow[], size: number): Edge[] =>
  groupLoops(group, size).flatMap((loop) =>
    loop.map((p, i) => {
      const q = loop[(i + 1) % loop.length];
      return { x1: p.x, y1: p.y, x2: q.x, y2: q.y };
    })
  );

export const windowText = (map: ResidualMap, w: ResidualWindow, lengthText: (um: number) => string): string => {
  const x0 = w.x * map.window_um;
  const y0 = w.y * map.window_um;
  const where = `x ${x0}–${x0 + map.window_um} µm, y ${y0}–${y0 + map.window_um} µm`;
  const kind = windowKind(w);
  if (kind === 'measured') {
    const [dx, dy] = w.offset_um as [number, number];
    const base = `offset ${lengthText(w.length_um as number)} (${lengthText(dx)}, ${lengthText(dy)}) over ${w.n} ${w.n === 1 ? 'point' : 'points'}`;
    return `${where}: ${base}${w.report ? '; counts toward the published number' : ''}`;
  }
  const label = kind === 'inconclusive' ? 'inconclusive, not read' : 'not measurable';
  const why = w.reason ?? `${w.n} ${w.n === 1 ? 'point' : 'points'}, fewer than the ${map.min_points} needed`;
  return `${where}: ${label}. ${why}`;
};
