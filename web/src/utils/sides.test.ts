import { describe, expect, it } from 'vitest';

import { identity, translation } from './matrix';
import { availableAgainst, buildSides } from './sides';

const pts = (n: number) => ({ count: n, x: new Float32Array(n), y: new Float32Array(n) });
const stored = pts(3);
const start = pts(2);
const base = { stored, start, hasReference: true, showPoints: true, against: 'saved' as const };

describe('what each side of a comparison shows', () => {
  it('shows one side in overlay mode, with the correction applied to the points', () => {
    const d = translation(5, 0);
    const s = buildSides({ ...base, mode: 'overlay', delta: d });
    expect(s.b).toBeNull();
    expect(s.a).toEqual({ image: 'tissue', points: stored, delta: d });
  });

  it('puts the reference image on the second side and moves it with the correction', () => {
    const d = translation(5, 0);
    const s = buildSides({ ...base, mode: 'swipe', against: 'reference', delta: d });
    expect(s.a.image).toBe('tissue');
    expect(s.b?.image).toBe('reference');
    expect(s.b?.delta).toBe(d);
  });

  it('compares the saved alignment with the changed one on the same tissue image', () => {
    const d = translation(5, 0);
    const s = buildSides({ ...base, mode: 'checkerboard', against: 'saved', delta: d });
    expect(s.a.delta).toBeNull();
    expect(s.b?.delta).toBe(d);
    expect(s.labels).toEqual({ a: 'Saved alignment', b: 'With your change' });
  });

  it('compares the starting frame with the present one', () => {
    const s = buildSides({ ...base, mode: 'swipe', against: 'start', delta: null });
    expect(s.a.points).toBe(start);
    expect(s.b?.points).toBe(stored);
    expect(s.labels?.b).toBe('Now');
  });

  it('falls back to the saved comparison when a reference image is asked for but there is none', () => {
    const s = buildSides({ ...base, mode: 'swipe', against: 'reference', hasReference: false, delta: identity() });
    expect(s.b?.image).toBe('tissue');
  });

  it('hides the points on every side when they are switched off', () => {
    const s = buildSides({ ...base, mode: 'swipe', against: 'saved', delta: null, showPoints: false });
    expect(s.a.points).toBeNull();
    expect(s.b?.points).toBeNull();
  });

  it('offers only the comparisons the section can support', () => {
    expect(availableAgainst(true, true)).toEqual(['reference', 'saved', 'start']);
    expect(availableAgainst(false, false)).toEqual(['saved']);
  });
});
