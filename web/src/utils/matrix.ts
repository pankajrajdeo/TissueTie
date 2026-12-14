export type Matrix = number[][];
export type Point = [number, number];

export const identity = (): Matrix => [
  [1, 0, 0],
  [0, 1, 0],
  [0, 0, 1]
];

export const toThree = (m: number[][]): Matrix =>
  m.length === 2
    ? [...m.map((row) => [...row]), [0, 0, 1]]
    : m.map((row) => [...row]);

export const multiply = (a: Matrix, b: Matrix): Matrix =>
  a.map((row) =>
    [0, 1, 2].map((j) => row[0] * b[0][j] + row[1] * b[1][j] + row[2] * b[2][j])
  );

export const apply = (m: Matrix, [x, y]: Point): Point => [
  m[0][0] * x + m[0][1] * y + m[0][2],
  m[1][0] * x + m[1][1] * y + m[1][2]
];

export const translation = (dx: number, dy: number): Matrix => [
  [1, 0, dx],
  [0, 1, dy],
  [0, 0, 1]
];

const about = (centre: Point, linear: number[][]): Matrix => {
  const [cx, cy] = centre;
  const [[a, b], [c, d]] = linear;
  return [
    [a, b, cx - (a * cx + b * cy)],
    [c, d, cy - (c * cx + d * cy)],
    [0, 0, 1]
  ];
};

export const flipHorizontal = (centre: Point): Matrix =>
  about(centre, [
    [-1, 0],
    [0, 1]
  ]);

export const flipVertical = (centre: Point): Matrix =>
  about(centre, [
    [1, 0],
    [0, -1]
  ]);

export const rotate90 = (centre: Point, clockwise = true): Matrix =>
  about(
    centre,
    clockwise
      ? [
          [0, -1],
          [1, 0]
        ]
      : [
          [0, 1],
          [-1, 0]
        ]
  );

export interface Pair {
  from: Point;
  to: Point;
}

const solve3 = (a: number[][], y: number[]): number[] | null => {
  const m = a.map((row, i) => [...row, y[i]]);
  for (let col = 0; col < 3; col++) {
    let pivot = col;
    for (let r = col + 1; r < 3; r++)
      if (Math.abs(m[r][col]) > Math.abs(m[pivot][col])) pivot = r;
    if (Math.abs(m[pivot][col]) < 1e-9) return null;
    [m[col], m[pivot]] = [m[pivot], m[col]];
    for (let r = 0; r < 3; r++) {
      if (r === col) continue;
      const f = m[r][col] / m[col][col];
      for (let c = col; c < 4; c++) m[r][c] -= f * m[col][c];
    }
  }
  return [0, 1, 2].map((i) => m[i][3] / m[i][i]);
};

export const fitAffine = (pairs: Pair[]): Matrix | null => {
  if (pairs.length < 3) return null;
  const normal = [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0]
  ];
  const rhsX = [0, 0, 0];
  const rhsY = [0, 0, 0];
  for (const { from, to } of pairs) {
    const row = [from[0], from[1], 1];
    for (let i = 0; i < 3; i++) {
      for (let j = 0; j < 3; j++) normal[i][j] += row[i] * row[j];
      rhsX[i] += row[i] * to[0];
      rhsY[i] += row[i] * to[1];
    }
  }
  const x = solve3(normal, rhsX);
  const y = solve3(normal, rhsY);
  if (!x || !y) return null;
  const fit: Matrix = [x, y, [0, 0, 1]];
  const det = fit[0][0] * fit[1][1] - fit[0][1] * fit[1][0];
  return Math.abs(det) < 1e-6 ? null : fit;
};

export const landmarkResidual = (fit: Matrix, pairs: Pair[]): number[] =>
  pairs.map(({ from, to }) => {
    const [x, y] = apply(fit, from);
    return Math.hypot(x - to[0], y - to[1]);
  });

export const compose = (base: Matrix, delta: Matrix): Matrix =>
  multiply(delta, base);

export const sameMatrix = (a: Matrix, b: Matrix, tol = 1e-9) =>
  a.every((row, i) => row.every((v, j) => Math.abs(v - b[i][j]) <= tol));

export const matrixParam = (m: Matrix): string =>
  [...m[0], ...m[1]].map((v) => v.toFixed(6)).join(',');

export const twoByThree = (m: Matrix): number[][] => [m[0], m[1]];

export const describeShift = (base: Matrix, next: Matrix): string => {
  const dx = next[0][2] - base[0][2];
  const dy = next[1][2] - base[1][2];
  return `${dx.toFixed(1)}, ${dy.toFixed(1)} um`;
};

export const centreOf = (points: Point[]): Point => {
  if (!points.length) return [0, 0];
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const [x, y] of points) {
    x0 = Math.min(x0, x);
    y0 = Math.min(y0, y);
    x1 = Math.max(x1, x);
    y1 = Math.max(y1, y);
  }
  return [(x0 + x1) / 2, (y0 + y1) / 2];
};

export const invert = (m: Matrix): Matrix | null => {
  const det = m[0][0] * m[1][1] - m[0][1] * m[1][0];
  if (Math.abs(det) < 1e-12) return null;
  const a = m[1][1] / det;
  const b = -m[0][1] / det;
  const c = -m[1][0] / det;
  const d = m[0][0] / det;
  return [
    [a, b, -(a * m[0][2] + b * m[1][2])],
    [c, d, -(c * m[0][2] + d * m[1][2])],
    [0, 0, 1]
  ];
};
