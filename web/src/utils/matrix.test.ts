import { describe, expect, it } from 'vitest';

import {
  type Landmark,
  fitMarks,
  marksResidual,
  nearestPoint,
  toBaseFrame
} from './landmarks';
import {
  apply,
  centreOf,
  compose,
  fitAffine,
  flipHorizontal,
  flipVertical,
  identity,
  invert,
  matrixParam,
  multiply,
  rotate90,
  sameMatrix,
  toThree,
  translation,
  twoByThree
} from './matrix';

const near = (a: number[], b: number[]) =>
  a.forEach((v, i) => expect(v).toBeCloseTo(b[i], 5));

describe('nudge', () => {
  it('moves a point by dx and dy in the image frame', () => {
    near(apply(translation(5, -3), [10, 10]), [15, 7]);
  });

  it('composes with the saved transform after it', () => {
    const base = [
      [1, 0, 37],
      [0, 1, -21],
      [0, 0, 1]
    ];
    const next = compose(base, translation(-10, -6));
    near(apply(next, [0, 0]), [27, -27]);
  });
});

describe('flip and rotate', () => {
  const centre: [number, number] = [100, 50];

  it('flips left-right about the centre and keeps the centre fixed', () => {
    const m = flipHorizontal(centre);
    near(apply(m, centre), centre);
    near(apply(m, [90, 20]), [110, 20]);
  });

  it('flips up-down about the centre', () => {
    near(apply(flipVertical(centre), [90, 20]), [90, 80]);
  });

  it('rotates a quarter turn clockwise on screen about the centre', () => {
    const m = rotate90(centre, true);
    near(apply(m, centre), centre);
    near(apply(m, [110, 50]), [100, 60]);
  });

  it('four quarter turns return to the start and two opposite turns cancel', () => {
    let m = identity();
    for (let i = 0; i < 4; i++) m = multiply(rotate90(centre, true), m);
    expect(sameMatrix(m, identity())).toBe(true);
    expect(
      sameMatrix(
        multiply(rotate90(centre, false), rotate90(centre, true)),
        identity()
      )
    ).toBe(true);
  });
});

describe('affine from landmark pairs', () => {
  const truth = [
    [0.98, -0.17, 40],
    [0.17, 0.98, -25],
    [0, 0, 1]
  ];
  const sources: [number, number][] = [
    [10, 10],
    [400, 30],
    [60, 380],
    [300, 300],
    [200, 120]
  ];
  const pairs = sources.map((from) => ({ from, to: apply(truth, from) }));

  it('needs three pairs', () => {
    expect(fitAffine(pairs.slice(0, 2))).toBeNull();
  });

  it('recovers the transform exactly from three pairs', () => {
    const fit = fitAffine(pairs.slice(0, 3))!;
    near(fit[0], truth[0]);
    near(fit[1], truth[1]);
  });

  it('is a least-squares fit from more pairs', () => {
    const noisy = pairs.map((p, i) => ({
      from: p.from,
      to: [p.to[0] + (i % 2 ? 0.3 : -0.3), p.to[1]] as [number, number]
    }));
    const fit = fitAffine(noisy)!;
    expect(
      Math.max(
        ...noisy.map((p) =>
          Math.hypot(
            ...(apply(fit, p.from).map((v, i) => v - p.to[i]) as [
              number,
              number
            ])
          )
        )
      )
    ).toBeLessThan(1);
  });

  it('refuses collinear points that fix no transform', () => {
    expect(
      fitAffine(
        [
          [0, 0],
          [1, 1],
          [2, 2]
        ].map((p) => ({
          from: p as [number, number],
          to: p as [number, number]
        }))
      )
    ).toBeNull();
  });
});

describe('landmarks picked on a moved overlay', () => {
  it('are stored in the saved frame, so moving the overlay does not change the fit', () => {
    const delta = translation(12, 7);
    const shownCell: [number, number] = [112, 107];
    const base = toBaseFrame(delta, shownCell);
    near(base, [100, 100]);
    const marks: Landmark[] = [
      { id: 1, heUm: [150, 140], baseUm: [100, 100] },
      { id: 2, heUm: [450, 150], baseUm: [400, 110] },
      { id: 3, heUm: [160, 440], baseUm: [110, 400] }
    ];
    const fit = fitMarks(marks)!;
    near(apply(fit, [100, 100]), [150, 140]);
    expect(Math.max(...marksResidual(fit, marks))).toBeLessThan(1e-6);
  });

  it('snaps a click to the nearest drawn cell within reach', () => {
    const xs = new Float32Array([10, 50, 90]);
    const ys = new Float32Array([10, 50, 90]);
    expect(nearestPoint(xs, ys, [52, 47], 10)).toEqual([50, 50]);
    expect(nearestPoint(xs, ys, [300, 300], 10)).toBeNull();
  });
});

describe('matrix helpers', () => {
  it('inverts an affine and round-trips a point', () => {
    const m = [
      [0.9, -0.3, 12],
      [0.3, 0.9, -4],
      [0, 0, 1]
    ];
    near(apply(invert(m)!, apply(m, [33, 21])), [33, 21]);
    expect(
      invert([
        [0, 0, 1],
        [0, 0, 2],
        [0, 0, 1]
      ])
    ).toBeNull();
  });

  it('serialises a matrix as the six numbers the server reads', () => {
    expect(matrixParam(translation(1.5, -2))).toBe(
      '1.000000,0.000000,1.500000,0.000000,1.000000,-2.000000'
    );
    expect(
      twoByThree(
        toThree([
          [1, 0, 2],
          [0, 1, 3]
        ])
      )
    ).toEqual([
      [1, 0, 2],
      [0, 1, 3]
    ]);
  });

  it('finds the centre of a layer from its extent', () => {
    expect(
      centreOf([
        [0, 10],
        [100, 50],
        [40, 90]
      ])
    ).toEqual([50, 50]);
  });
});
