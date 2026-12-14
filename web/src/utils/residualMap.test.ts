import { describe, expect, it } from 'vitest';

import type { ResidualMap, ResidualWindow } from '../api/types';
import { groupBoundary, groupLoops, largestUnreadGroup, mapCounts, mapScale, rampColour, windowKind, windowText } from './residualMap';

const limits = { nucleus_um: 3, tissue_um: 28, region_um: 100 };

const win = (x: number, y: number, over: Partial<ResidualWindow> = {}): ResidualWindow => ({
  x,
  y,
  size_um: 200,
  state: 'measured',
  n: 40,
  offset_um: [1, 1],
  length_um: 1.41,
  report: false,
  passed_nucleus_level: true,
  passed_tissue_level: true,
  resolved_by_neighbours: false,
  reason: null,
  ...over
});

const inconclusive = (x: number, y: number, reason: string | null = 'The layer could not be read here.') =>
  win(x, y, { state: 'inconclusive', offset_um: null, length_um: null, passed_nucleus_level: false, passed_tissue_level: false, reason });
const unmeasurable = (x: number, y: number) =>
  win(x, y, { state: 'not_measurable', n: 3, offset_um: null, length_um: null, passed_nucleus_level: false, passed_tissue_level: false });

const map: ResidualMap = {
  window_um: 200,
  min_points: 6,
  extent_um: [1000, 800],
  windows: [win(0, 0, { report: true }), inconclusive(1, 0), win(2, 0, { length_um: 31, offset_um: [30, 8] }), unmeasurable(3, 0)]
};

describe('residual map', () => {
  it('keeps three states apart and never reads an inconclusive window as measured', () => {
    expect(windowKind(map.windows[0])).toBe('measured');
    expect(windowKind(map.windows[1])).toBe('inconclusive');
    expect(windowKind(map.windows[3])).toBe('not_measurable');
    expect(windowKind(win(0, 0, { length_um: null }))).toBe('not_measurable');
    expect(windowKind(win(0, 0, { length_um: 0, offset_um: [0, 0] }))).toBe('measured');
  });

  it('counts the three states and the report windows', () => {
    expect(mapCounts(map)).toEqual({ windows: 4, measured: 2, inconclusive: 1, notMeasurable: 1, report: 1 });
  });

  it('keeps the scale between the tissue and region limits, from the measured windows only, and puts ticks at the limits', () => {
    const s = mapScale([map], limits);
    expect(s.max).toBeGreaterThanOrEqual(28);
    expect(s.max).toBeLessThanOrEqual(100);
    expect(s.ticks[0]).toBe(0);
    expect(s.ticks).toContain(28);
    expect(s.ticks).not.toContain(3);
    expect(Number.isInteger(s.max)).toBe(true);
    const wild = mapScale([{ ...map, windows: [win(0, 0, { length_um: 5000 })] }], limits);
    expect(wild.max).toBe(100);
    expect(wild.clipped).toBe(true);
    expect(mapScale([{ ...map, windows: [inconclusive(0, 0), unmeasurable(1, 0)] }], limits).max).toBe(28);
  });

  it('uses one scale for several maps so they can be compared', () => {
    const big: ResidualMap = { ...map, windows: [win(0, 0, { length_um: 60 })] };
    expect(mapScale([map, big], limits).max).toBeGreaterThan(mapScale([map], limits).max);
  });

  it('runs through the stops from the low colour to the high colour as the offset grows', () => {
    const s = { max: 28, ticks: [0, 28], clipped: false };
    const stops: [number, number, number][] = [
      [50, 100, 60],
      [40, 50, 40],
      [30, 0, 20]
    ];
    expect(rampColour(0, s, stops)).toBe('hsl(50.0 100.0% 60.0%)');
    expect(rampColour(14, s, stops)).toBe('hsl(40.0 50.0% 40.0%)');
    expect(rampColour(21, s, stops)).toBe('hsl(35.0 25.0% 30.0%)');
    expect(rampColour(28, s, stops)).toBe('hsl(30.0 0.0% 20.0%)');
    expect(rampColour(999, s, stops)).toBe('hsl(30.0 0.0% 20.0%)');
  });

  it('describes a measured window with its offset and says when it decides the number', () => {
    const um = (v: number) => `${v} µm`;
    expect(windowText(map, map.windows[0], um)).toBe(
      'x 0–200 µm, y 0–200 µm: offset 1.41 µm (1 µm, 1 µm) over 40 points; counts toward the published number'
    );
    expect(windowText(map, map.windows[2], um)).not.toMatch(/published number/);
  });

  it('gives the reason of an unread window word for word, and never calls it good or bad', () => {
    const um = (v: number) => `${v} µm`;
    expect(windowText(map, map.windows[1], um)).toBe('x 200–400 µm, y 0–200 µm: inconclusive, not read. The layer could not be read here.');
    expect(windowText(map, map.windows[3], um)).toBe('x 600–800 µm, y 0–200 µm: not measurable. 3 points, fewer than the 6 needed');
  });
});

describe('largest unread group', () => {
  const cells = [inconclusive(0, 0), inconclusive(1, 1), inconclusive(2, 2), inconclusive(5, 0), inconclusive(5, 1), win(3, 3)];
  const m: ResidualMap = { ...map, windows: cells };

  it('joins windows that touch at a corner, as the measurement does', () => {
    const g = largestUnreadGroup(m);
    expect(g.map((w) => `${w.x},${w.y}`).sort()).toEqual(['0,0', '1,1', '2,2']);
  });

  it('is empty when every window was read', () => {
    expect(largestUnreadGroup({ ...m, windows: [win(0, 0)] })).toEqual([]);
  });

  it('outlines only the edges that face the outside of the group, as one straight run per side', () => {
    const pair = [inconclusive(0, 0), inconclusive(1, 0)];
    expect(groupBoundary(pair, 200)).toHaveLength(4);
    expect(groupLoops(pair, 200)).toHaveLength(1);
  });

  it('draws windows that touch only at a corner as two closed squares that share that corner, never one figure-eight', () => {
    const diagonal = [inconclusive(0, 0), inconclusive(1, 1)];
    const loops = groupLoops(diagonal, 200);
    expect(loops).toHaveLength(2);
    for (const loop of loops) expect(loop).toHaveLength(4);
    expect(groupBoundary(diagonal, 200)).toHaveLength(8);
    const [a, b] = loops.map((l) => new Set(l.map((p) => `${p.x},${p.y}`)));
    expect([...a].filter((v) => b.has(v))).toEqual(['200,200']);
  });

  it('keeps a window with a hole as an outer loop and an inner loop', () => {
    const ring = [0, 1, 2].flatMap((x) => [0, 1, 2].map((y) => inconclusive(x, y))).filter((w) => !(w.x === 1 && w.y === 1));
    expect(groupLoops(ring, 100)).toHaveLength(2);
  });
});
