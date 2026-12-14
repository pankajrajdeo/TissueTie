import type { ReasonCode, SectionRow, Status, Tier } from '../api/types';
import { tierRank } from './tiers';

const INFORMATION_ONLY: ReasonCode[] = ['pending', 'region_level'];

export const needsPerson = (row: Pick<SectionRow, 'status' | 'tier' | 'reasons'>) => {
  if (row.status === 'flagged') return true;
  if (row.status !== 'needs_review') return false;
  if (row.tier === 'pending' || row.tier === 'region_level') return true;
  return row.reasons.some((r) => !INFORMATION_ONLY.includes(r.code));
};

export const methodLabel = (row: Pick<SectionRow, 'proposer_label' | 'residual_um'>) => {
  const label = row.proposer_label ?? 'No alignment found';
  return row.residual_um === null ? label.replace(/,\s*measured$/i, '') : label;
};

const errorKey = (row: SectionRow) =>
  row.residual_um === null ? Number.POSITIVE_INFINITY : row.residual_um;

export const compareByNeed = (a: SectionRow, b: SectionRow): number => {
  const group = Number(!needsPerson(a)) - Number(!needsPerson(b));
  if (group !== 0) return group;
  if (needsPerson(a)) {
    const tier = tierRank(b.tier) - tierRank(a.tier);
    if (tier !== 0) return tier;
  }
  const error = errorKey(b) - errorKey(a);
  if (error !== 0 && !Number.isNaN(error)) return error;
  return (
    a.section.localeCompare(b.section, undefined, { numeric: true }) ||
    a.layer.localeCompare(b.layer)
  );
};

export const sortByNeed = (rows: SectionRow[]): SectionRow[] =>
  [...rows].sort(compareByNeed);

export type SortKey = 'need' | 'tier' | 'reason' | 'name';

export const REASON_ORDER: ReasonCode[] = [
  'proposed_unverified',
  'pending',
  'not_measured',
  'footprint_conflict',
  'scale_conflict',
  'checks_disagree',
  'large_warp',
  'region_level',
  'caution',
  'marginal'
];

const reasonRank = (row: SectionRow) => {
  const ranks = row.reasons.map((r) => REASON_ORDER.indexOf(r.code)).filter((i) => i >= 0);
  return ranks.length ? Math.min(...ranks) : REASON_ORDER.length;
};

const byName = (a: SectionRow, b: SectionRow) =>
  a.section.localeCompare(b.section, undefined, { numeric: true }) || a.layer.localeCompare(b.layer);

export const sortRows = (rows: SectionRow[], key: SortKey): SectionRow[] => {
  if (key === 'need') return sortByNeed(rows);
  const compare =
    key === 'tier'
      ? (a: SectionRow, b: SectionRow) => tierRank(b.tier) - tierRank(a.tier) || errorKey(b) - errorKey(a) || byName(a, b)
      : key === 'reason'
        ? (a: SectionRow, b: SectionRow) => reasonRank(a) - reasonRank(b) || tierRank(b.tier) - tierRank(a.tier) || byName(a, b)
        : byName;
  return [...rows].sort((a, b) => {
    const r = compare(a, b);
    return Number.isNaN(r) ? 0 : r;
  });
};

export const reasonCounts = (rows: SectionRow[]): Partial<Record<ReasonCode, number>> => {
  const out: Partial<Record<ReasonCode, number>> = {};
  for (const row of rows) for (const code of new Set(row.reasons.map((r) => r.code))) out[code] = (out[code] ?? 0) + 1;
  return out;
};

export type StatusFilter = 'needs' | 'done' | 'all';

export interface QueueFilter {
  status: StatusFilter;
  tiers: Tier[];
  reason: ReasonCode | '';
  text: string;
  group: string;
}

export const NO_FILTER: QueueFilter = {
  status: 'needs',
  tiers: [],
  reason: '',
  text: '',
  group: ''
};

export const applyFilter = (
  rows: SectionRow[],
  filter: QueueFilter
): SectionRow[] => {
  const text = filter.text.trim().toLowerCase();
  return rows.filter((row) => {
    if (filter.status === 'needs' && !needsPerson(row)) return false;
    if (filter.status === 'done' && needsPerson(row)) return false;
    if (filter.tiers.length && !filter.tiers.includes(row.tier)) return false;
    if (filter.group && row.group !== filter.group) return false;
    if (filter.reason && !row.reasons.some((r) => r.code === filter.reason)) return false;
    if (!text) return true;
    return [row.section, row.subject, row.group, row.proposer_label]
      .filter(Boolean)
      .some((v) => String(v).toLowerCase().includes(text));
  });
};

export interface QueueCounts {
  total: number;
  byTier: Record<Tier, number>;
  byStatus: Record<Status, number>;
  needsPerson: number;
}

export const countRows = (rows: SectionRow[]): QueueCounts => {
  const byTier: Record<Tier, number> = {
    nucleus_verified: 0,
    tissue_verified: 0,
    region_level: 0,
    pending: 0
  };
  const byStatus: Record<Status, number> = {
    verified: 0,
    needs_review: 0,
    accepted: 0,
    flagged: 0
  };
  let needs = 0;
  for (const row of rows) {
    byTier[row.tier] += 1;
    byStatus[row.status] += 1;
    if (needsPerson(row)) needs += 1;
  }
  return {
    total: rows.length,
    byTier,
    byStatus,
    needsPerson: needs
  };
};

export const groupsOf = (rows: SectionRow[]): string[] =>
  [...new Set(rows.map((r) => r.group).filter((g): g is string => !!g))].sort();

export const pairKey = (row: Pick<SectionRow, 'section' | 'layer'>) =>
  `${row.section}\u0000${row.layer}`;

export const nextToReview = (
  sorted: SectionRow[],
  current?: Pick<SectionRow, 'section' | 'layer'>
): SectionRow | null => {
  const waiting = sorted.filter(needsPerson);
  if (!waiting.length) return null;
  if (!current) return waiting[0];
  const at = waiting.findIndex((r) => pairKey(r) === pairKey(current));
  return waiting[(at + 1) % waiting.length];
};

export const neighbour = (
  sorted: SectionRow[],
  current: Pick<SectionRow, 'section' | 'layer'>,
  step: 1 | -1
): SectionRow | null => {
  const at = sorted.findIndex((r) => pairKey(r) === pairKey(current));
  if (at < 0) return null;
  return sorted[at + step] ?? null;
};
