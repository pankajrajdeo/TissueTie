import { describe, expect, it } from 'vitest';

import { landmarkRows, libraryMatrix, toCorrection } from './correction';
import { fitMarks } from './landmarks';
import {
  type Matrix,
  apply,
  compose,
  flipHorizontal,
  flipVertical,
  identity,
  multiply,
  rotate90,
  sameMatrix,
  translation
} from './matrix';

const base: Matrix = [
  [0.9998, -0.0175, 37],
  [0.0175, 0.9998, -21],
  [0, 0, 1]
];
const centre: [number, number] = [420, 310];

describe('the editor state as one correction the library accepts', () => {
  it('turns a nudge into nudge_um', () => {
    const c = toCorrection(base, translation(-70, -45), centre, null);
    expect(c).toEqual({ nudge_um: [-70, -45] });
  });

  it('turns a flip about the layer centre into flip x with no nudge', () => {
    expect(toCorrection(base, flipHorizontal(centre), centre, null)).toEqual({
      flip: 'x'
    });
  });

  it('writes a mirror up-down as a flip and a half turn', () => {
    expect(toCorrection(base, flipVertical(centre), centre, null)).toEqual({
      flip: 'x',
      rotate_deg: 180
    });
  });

  it('reproduces any mix of nudges, flips and quarter turns through the library formula', () => {
    const ops = [
      translation(12, -7),
      rotate90(centre, true),
      translation(-3, 9),
      flipHorizontal(centre),
      rotate90(centre, false),
      translation(5, 5)
    ];
    for (let n = 1; n <= ops.length; n++) {
      let delta = identity();
      for (const op of ops.slice(0, n)) delta = multiply(op, delta);
      const c = toCorrection(base, delta, centre, null) as Parameters<
        typeof libraryMatrix
      >[1];
      expect('matrix' in c).toBe(false);
      expect(
        sameMatrix(libraryMatrix(base, c, centre), compose(base, delta), 1e-2)
      ).toBe(true);
    }
  });

  it('sends a matrix when the change is not a nudge, flip or quarter turn', () => {
    const skew: Matrix = [
      [1, 0.1, 0],
      [0, 1, 0],
      [0, 0, 1]
    ];
    const c = toCorrection(base, skew, centre, null) as { matrix: number[][] };
    expect(c.matrix).toHaveLength(2);
  });

  it('sends landmarks in the layer frame when the change is a landmark fit', () => {
    const truth: Matrix = [
      [1, 0, 25],
      [0, 1, 40],
      [0, 0, 1]
    ];
    const layer: [number, number][] = [
      [10, 10],
      [300, 40],
      [80, 260]
    ];
    const marks = layer.map((p, i) => ({
      id: i,
      baseUm: apply(base, p),
      heUm: apply(multiply(truth, base), p)
    }));
    const fit = fitMarks(marks)!;
    const c = toCorrection(base, fit, centre, { matrix: fit, marks }) as {
      landmarks: number[][];
    };
    expect(c.landmarks).toHaveLength(3);
    c.landmarks.forEach((row, i) => {
      expect(row[0]).toBeCloseTo(layer[i][0], 4);
      expect(row[1]).toBeCloseTo(layer[i][1], 4);
      expect(row[2]).toBeCloseTo(apply(multiply(truth, base), layer[i])[0], 4);
    });
    expect(landmarkRows(base, marks)).toHaveLength(3);
  });
});
