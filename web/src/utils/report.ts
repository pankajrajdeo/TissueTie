import type { Limits, SectionRow, Tier } from '../api/types';
import { countRows, methodLabel, needsPerson, sortByNeed } from './queue';

export interface Bin {
  lo: number;
  hi: number;
  n: number;
  label: string;
  group: 0 | 1 | 2 | 3;
}

export const histogramEdges = (limits: Limits): number[] => {
  const edges = [0, 1, 2, limits.nucleus_um, 5, 10, limits.tissue_um, 50, limits.region_um];
  return [...new Set(edges)].sort((a, b) => a - b);
};

const edgeText = (v: number) => (Number.isInteger(v) ? String(v) : v.toFixed(1));

export const histogram = (rows: SectionRow[], limits: Limits): Bin[] => {
  const edges = histogramEdges(limits);
  const groupOf = (hi: number): Bin['group'] =>
    hi <= limits.nucleus_um ? 0 : hi <= limits.tissue_um ? 1 : hi <= limits.region_um ? 2 : 3;
  const bins: Bin[] = edges.map((lo, i) => {
    const hi = i + 1 < edges.length ? edges[i + 1] : Number.POSITIVE_INFINITY;
    return {
      lo,
      hi,
      n: 0,
      group: groupOf(hi),
      label: Number.isFinite(hi) ? `${edgeText(lo)}–${edgeText(hi)}` : `${edgeText(lo)}+`
    };
  });
  for (const row of rows) {
    const v = row.residual_um;
    if (v === null) continue;
    const bin = bins.find((b) => (v > b.lo || (v === 0 && b.lo === 0)) && v <= b.hi);
    if (bin) bin.n += 1;
  }
  return bins;
};

export const quantile = (values: number[], q: number): number | null => {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const at = (sorted.length - 1) * q;
  const lo = Math.floor(at);
  const hi = Math.ceil(at);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (at - lo);
};

export interface MethodCount {
  method: string;
  n: number;
  byTier: Record<Tier, number>;
}

export const methodCounts = (rows: SectionRow[]): MethodCount[] => {
  const map = new Map<string, MethodCount>();
  for (const row of rows) {
    const method = methodLabel(row);
    const entry =
      map.get(method) ??
      {
        method,
        n: 0,
        byTier: { nucleus_verified: 0, tissue_verified: 0, region_level: 0, pending: 0 }
      };
    entry.n += 1;
    entry.byTier[row.tier] += 1;
    map.set(method, entry);
  }
  return [...map.values()].sort((a, b) => b.n - a.n || a.method.localeCompare(b.method));
};

export interface Report {
  counts: ReturnType<typeof countRows>;
  measured: number;
  unmeasured: number;
  median: number | null;
  p90: number | null;
  max: number | null;
  bins: Bin[];
  methods: MethodCount[];
  review: SectionRow[];
  proposed: number;
}

export const buildReport = (rows: SectionRow[], limits: Limits): Report => {
  const errors = rows.map((r) => r.residual_um).filter((v): v is number => v !== null);
  return {
    counts: countRows(rows),
    measured: errors.length,
    unmeasured: rows.length - errors.length,
    median: quantile(errors, 0.5),
    p90: quantile(errors, 0.9),
    max: errors.length ? Math.max(...errors) : null,
    bins: histogram(rows, limits),
    methods: methodCounts(rows),
    review: sortByNeed(rows).filter(needsPerson),
    proposed: rows.filter((r) => r.proposed_unverified).length
  };
};
