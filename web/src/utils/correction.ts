import type { Correction } from '../api/types';
import type { Landmark } from './landmarks';
import {
  type Matrix,
  type Point,
  apply,
  invert,
  multiply,
  sameMatrix,
  twoByThree
} from './matrix';

const TOL = 1e-6;
const FLIPS: { flip: 'x' | undefined; lin: number[][] }[] = [
  {
    flip: undefined,
    lin: [
      [1, 0],
      [0, 1]
    ]
  },
  {
    flip: 'x',
    lin: [
      [-1, 0],
      [0, 1]
    ]
  }
];
const QUARTER = [
  [0, -1],
  [1, 0]
];

const times = (a: number[][], b: number[][]) =>
  a.map((row) => [0, 1].map((j) => row[0] * b[0][j] + row[1] * b[1][j]));

const turns = (k: number) => {
  let m = [
    [1, 0],
    [0, 1]
  ];
  for (let i = 0; i < k; i++) m = times(QUARTER, m);
  return m;
};

const quarterTurns = (linear: number[][]) => {
  for (const { flip, lin } of FLIPS)
    for (let k = 0; k < 4; k++) {
      const m = times(turns(k), lin);
      if (
        m.every((row, i) =>
          row.every((v, j) => Math.abs(v - linear[i][j]) < TOL)
        )
      )
        return { flip, rotate_deg: (k * 90) as 0 | 90 | 180 | 270 };
    }
  return null;
};

export const libraryMatrix = (
  current: Matrix,
  correction: {
    nudge_um?: [number, number];
    flip?: 'x' | 'y';
    rotate_deg?: number;
  },
  centre: Point
): Matrix => {
  const flip =
    correction.flip === 'x'
      ? [
          [-1, 0],
          [0, 1]
        ]
      : correction.flip === 'y'
        ? [
            [1, 0],
            [0, -1]
          ]
        : [
            [1, 0],
            [0, 1]
          ];
  const lin = times(turns((correction.rotate_deg ?? 0) / 90), flip);
  const [cx, cy] = centre;
  const m: Matrix = [
    [lin[0][0], lin[0][1], cx - (lin[0][0] * cx + lin[0][1] * cy)],
    [lin[1][0], lin[1][1], cy - (lin[1][0] * cx + lin[1][1] * cy)],
    [0, 0, 1]
  ];
  if (correction.nudge_um) {
    m[0][2] += correction.nudge_um[0];
    m[1][2] += correction.nudge_um[1];
  }
  return multiply(m, current);
};

const round = (v: number) => Math.round(v * 1000) / 1000;

export const landmarkRows = (base: Matrix, marks: Landmark[]): number[][] => {
  const back = invert(base);
  if (!back) return [];
  return marks.map((m) => [...apply(back, m.baseUm), ...m.heUm]);
};

export const toCorrection = (
  base: Matrix,
  delta: Matrix,
  centre: Point,
  fitted: { matrix: Matrix; marks: Landmark[] } | null
): Correction | null => {
  if (fitted && sameMatrix(delta, fitted.matrix, 1e-9))
    return { landmarks: landmarkRows(base, fitted.marks) };
  const linear = quarterTurns([delta[0].slice(0, 2), delta[1].slice(0, 2)]);
  if (linear) {
    const k = linear.rotate_deg / 90;
    const lin = times(
      turns(k),
      linear.flip
        ? [
            [-1, 0],
            [0, 1]
          ]
        : [
            [1, 0],
            [0, 1]
          ]
    );
    const nudge: [number, number] = [
      round(
        delta[0][2] -
          (centre[0] - (lin[0][0] * centre[0] + lin[0][1] * centre[1]))
      ),
      round(
        delta[1][2] -
          (centre[1] - (lin[1][0] * centre[0] + lin[1][1] * centre[1]))
      )
    ];
    const out: Extract<Correction, { nudge_um?: unknown }> = {};
    if (nudge[0] !== 0 || nudge[1] !== 0) out.nudge_um = nudge;
    if (linear.flip) out.flip = linear.flip;
    if (linear.rotate_deg) out.rotate_deg = linear.rotate_deg as 90 | 180 | 270;
    return out;
  }
  return { matrix: twoByThree(multiply(delta, base)) };
};
