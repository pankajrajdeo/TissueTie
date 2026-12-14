import type { Side } from '../renderers/viewerDraw';
import type { PointSet } from '../renderers/viewerDraw';
import type { Matrix } from './matrix';
import type { CompareMode } from './settingsMap';

export type Against = 'reference' | 'saved' | 'start';

export interface SideInput {
  mode: CompareMode;
  against: Against;
  stored: PointSet | null;
  start: PointSet | null;
  delta: Matrix | null;
  hasReference: boolean;
  showPoints: boolean;
}

export interface Sides {
  a: Side;
  b: Side | null;
  labels: { a: string; b: string } | null;
}

export const availableAgainst = (hasReference: boolean, hasStart: boolean): Against[] => [
  ...(hasReference ? (['reference'] as const) : []),
  'saved',
  ...(hasStart ? (['start'] as const) : [])
];

export const buildSides = (i: SideInput): Sides => {
  const points = (p: PointSet | null) => (i.showPoints ? p : null);
  if (i.mode === 'overlay')
    return {
      a: { image: 'tissue', points: points(i.stored), delta: i.delta },
      b: null,
      labels: null
    };
  if (i.against === 'reference' && i.hasReference)
    return {
      a: { image: 'tissue', points: points(i.stored), delta: i.delta },
      b: { image: 'reference', points: points(i.stored), delta: i.delta },
      labels: { a: 'Tissue image', b: 'Reference image' }
    };
  if (i.against === 'start')
    return {
      a: { image: 'tissue', points: points(i.start), delta: null },
      b: { image: 'tissue', points: points(i.stored), delta: i.delta },
      labels: { a: 'Before the automatic step', b: i.delta ? 'With your change' : 'Now' }
    };
  return {
    a: { image: 'tissue', points: points(i.stored), delta: null },
    b: { image: 'tissue', points: points(i.stored), delta: i.delta },
    labels: { a: 'Saved alignment', b: 'With your change' }
  };
};
