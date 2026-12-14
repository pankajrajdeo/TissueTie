import {
  type Matrix,
  type Pair,
  type Point,
  apply,
  fitAffine,
  identity,
  invert,
  landmarkResidual
} from './matrix';

export interface Landmark {
  id: number;
  heUm: Point;
  baseUm: Point;
}

export const nearestPoint = (
  xs: ArrayLike<number>,
  ys: ArrayLike<number>,
  at: Point,
  within: number
): Point | null => {
  let best = within * within;
  let found: Point | null = null;
  for (let i = 0; i < xs.length; i++) {
    const d = (xs[i] - at[0]) ** 2 + (ys[i] - at[1]) ** 2;
    if (d < best) {
      best = d;
      found = [xs[i], ys[i]];
    }
  }
  return found;
};

export const toBaseFrame = (delta: Matrix, shown: Point): Point => {
  const back = invert(delta) ?? identity();
  return apply(back, shown);
};

export const pairsOf = (marks: Landmark[]): Pair[] =>
  marks.map((m) => ({ from: m.baseUm, to: m.heUm }));

export const fitMarks = (marks: Landmark[]): Matrix | null =>
  fitAffine(pairsOf(marks));

export const marksResidual = (delta: Matrix, marks: Landmark[]): number[] =>
  landmarkResidual(delta, pairsOf(marks));

export const bufferCentre = (
  xs: ArrayLike<number>,
  ys: ArrayLike<number>
): Point => {
  if (!xs.length) return [0, 0];
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (let i = 0; i < xs.length; i++) {
    x0 = Math.min(x0, xs[i]);
    x1 = Math.max(x1, xs[i]);
    y0 = Math.min(y0, ys[i]);
    y1 = Math.max(y1, ys[i]);
  }
  return [(x0 + x1) / 2, (y0 + y1) / 2];
};

export const nearestTransformed = (
  xs: ArrayLike<number>,
  ys: ArrayLike<number>,
  delta: Matrix,
  at: Point,
  within: number
): Point | null => {
  let best = within * within;
  let found: Point | null = null;
  for (let i = 0; i < xs.length; i++) {
    const [x, y] = apply(delta, [xs[i], ys[i]]);
    const d = (x - at[0]) ** 2 + (y - at[1]) ** 2;
    if (d < best) {
      best = d;
      found = [x, y];
    }
  }
  return found;
};
