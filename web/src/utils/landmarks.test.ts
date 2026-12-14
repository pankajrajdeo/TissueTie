import { describe, expect, it } from 'vitest';

import { nearestPoint, nearestTransformed } from './landmarks';
import { translation } from './matrix';

describe('snapping a click to the nearest point', () => {
  const xs = [0, 100, 200];
  const ys = [0, 0, 0];

  it('finds the nearest point within reach and none beyond it', () => {
    expect(nearestPoint(xs, ys, [95, 4], 30)).toEqual([100, 0]);
    expect(nearestPoint(xs, ys, [150, 0], 30)).toBeNull();
  });

  it('snaps to where the point is drawn under the correction, not where it was stored', () => {
    const d = translation(10, 0);
    expect(nearestTransformed(xs, ys, d, [108, 2], 30)).toEqual([110, 0]);
    expect(nearestTransformed(xs, ys, d, [95, 0], 4)).toBeNull();
  });
});
