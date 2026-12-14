import { describe, expect, it } from 'vitest';

import {
  NO_FILTER,
  applyFilter,
  countRows,
  methodLabel,
  needsPerson,
  neighbour,
  nextToReview,
  reasonCounts,
  sortByNeed,
  sortRows
} from './queue';
import { row } from './fixtures';
import { REASON_CODES, reasonShape } from '../api/shapes';
import { REASON_PLAIN, REASON_SHORT } from './tiers';

const rows = [
  row('v-small', 'tissue_verified', 1.2),
  row('v-big', 'tissue_verified', 20),
  row('p-null', 'pending', null),
  row('p-big', 'pending', 2800),
  row('r-mid', 'region_level', 60),
  row('m-flag', 'tissue_verified', 26, { status: 'flagged' }),
  row('acc', 'region_level', 80, { status: 'accepted' })
];

describe('queue ordering', () => {
  it('puts sections that need a person first, lowest tier first, largest error first', () => {
    const order = sortByNeed(rows).map((r) => r.section);
    expect(order.slice(0, 4)).toEqual(['p-null', 'p-big', 'r-mid', 'm-flag']);
  });

  it('places a section with no measured error before a measured one in the same tier', () => {
    const order = sortByNeed(rows).map((r) => r.section);
    expect(order.indexOf('p-null')).toBeLessThan(order.indexOf('p-big'));
  });

  it('lists finished sections after every section that needs a person, largest error first', () => {
    const order = sortByNeed(rows).map((r) => r.section);
    expect(order.slice(4)).toEqual(['acc', 'v-big', 'v-small']);
  });

  it('does not reorder its input and is stable for equal rows', () => {
    const input = [row('b2', 'tissue_verified', 1), row('b10', 'tissue_verified', 1)];
    const copy = [...input];
    expect(sortByNeed(input).map((r) => r.section)).toEqual(['b2', 'b10']);
    expect(input).toEqual(copy);
  });
});

describe('queue filters and counts', () => {
  it('shows only sections that need a person by default', () => {
    expect(applyFilter(rows, NO_FILTER).map((r) => r.section).sort()).toEqual(
      ['m-flag', 'p-big', 'p-null', 'r-mid']
    );
  });

  it('filters by tier, text and set together', () => {
    const f = { ...NO_FILTER, status: 'all' as const, tiers: ['pending' as const], text: 'BIG' };
    expect(applyFilter(rows, f).map((r) => r.section)).toEqual(['p-big']);
    expect(applyFilter(rows, { ...NO_FILTER, status: 'all', group: 'other' })).toEqual([]);
  });

  it('counts by tier and by status', () => {
    const c = countRows(rows);
    expect(c.byTier).toEqual({
      nucleus_verified: 0,
      tissue_verified: 3,
      region_level: 2,
      pending: 2
    });
    expect(c.needsPerson).toBe(4);
    expect(c.byStatus.accepted).toBe(1);
  });
});

describe('moving through the queue', () => {
  const sorted = sortByNeed(rows);

  it('goes to the next section that needs a person and wraps round', () => {
    expect(nextToReview(sorted)?.section).toBe('p-null');
    expect(nextToReview(sorted, sorted[0])?.section).toBe('p-big');
    expect(nextToReview(sorted, sorted[3])?.section).toBe('p-null');
  });

  it('returns nothing when every section is done', () => {
    expect(nextToReview(sortByNeed([row('a', 'tissue_verified', 1)]))).toBeNull();
  });

  it('steps to the neighbour in the sorted list and stops at the ends', () => {
    expect(neighbour(sorted, sorted[0], -1)).toBeNull();
    expect(neighbour(sorted, sorted[0], 1)?.section).toBe('p-big');
    expect(neighbour(sorted, sorted[sorted.length - 1], 1)).toBeNull();
  });
});

describe('sort and filter by reason', () => {
  const reasoned = [
    row('a', 'tissue_verified', 27, { status: 'needs_review', reasons: [{ code: 'marginal', text: 'a: close to the limit.' }] }),
    row('b', 'tissue_verified', 9, { status: 'needs_review', reasons: [{ code: 'checks_disagree', text: 'b: two checks disagree.' }] }),
    row('c', 'pending', 500, { reasons: [{ code: 'pending', text: 'c: off by 500 µm.' }] }),
    row('d', 'tissue_verified', 1),
    row('e', 'region_level', 60, { reasons: [{ code: 'region_level', text: 'e: above the tissue limit.' }] })
  ];

  it('filters to one reason and leaves sections without it out', () => {
    const out = applyFilter(reasoned, { ...NO_FILTER, status: 'all', reason: 'checks_disagree' });
    expect(out.map((r) => r.section)).toEqual(['b']);
    expect(applyFilter(reasoned, { ...NO_FILTER, status: 'all', reason: '' })).toHaveLength(5);
  });

  it('sorts by tier with the worst first, and by reason with the most serious first and no reason last', () => {
    expect(sortRows(reasoned, 'tier').map((r) => r.section)).toEqual(['c', 'e', 'a', 'b', 'd']);
    expect(sortRows(reasoned, 'reason').map((r) => r.section)).toEqual(['c', 'b', 'e', 'a', 'd']);
    expect(sortRows(reasoned, 'name').map((r) => r.section)).toEqual(['a', 'b', 'c', 'd', 'e']);
  });

  it('counts how many sections carry each reason', () => {
    expect(reasonCounts(reasoned)).toEqual({ marginal: 1, checks_disagree: 1, pending: 1, region_level: 1 });
  });
});

describe('the needs-a-person rule', () => {
  const reason = (code: 'pending' | 'region_level' | 'caution' | 'marginal') => ({ code, text: code });

  it('asks a person for a pending or region-level section the automatic step did not settle', () => {
    expect(needsPerson(row('a', 'pending', null, { reasons: [reason('pending')] }))).toBe(true);
    expect(needsPerson(row('b', 'region_level', 60, { reasons: [reason('region_level')] }))).toBe(true);
  });

  it('asks for a verified section only when the record gives a reason that is more than information', () => {
    expect(needsPerson(row('c', 'tissue_verified', 9, { status: 'needs_review', reasons: [reason('caution')] }))).toBe(true);
    expect(needsPerson(row('d', 'tissue_verified', 9, { status: 'needs_review', reasons: [reason('region_level')] }))).toBe(false);
    expect(needsPerson(row('e', 'tissue_verified', 9, { status: 'needs_review', reasons: [] }))).toBe(false);
  });

  it('never asks for a section that is verified or already accepted, whatever its reasons', () => {
    expect(needsPerson(row('f', 'tissue_verified', 9, { status: 'verified', reasons: [reason('caution')] }))).toBe(false);
    expect(needsPerson(row('g', 'pending', null, { status: 'accepted', reasons: [reason('pending')] }))).toBe(false);
  });

  it('always asks for a section a person flagged', () => {
    expect(needsPerson(row('h', 'tissue_verified', 9, { status: 'flagged' }))).toBe(true);
  });

  it('counts the same sections the list shows', () => {
    const list = [
      row('a', 'pending', null, { reasons: [reason('pending')] }),
      row('c', 'tissue_verified', 9, { status: 'needs_review', reasons: [reason('region_level')] }),
      row('f', 'tissue_verified', 9)
    ];
    expect(countRows(list).needsPerson).toBe(1);
    expect(applyFilter(list, { ...NO_FILTER, status: 'needs' })).toHaveLength(1);
  });
});

describe('method label', () => {
  it('drops the word measured when the error reads not measured', () => {
    expect(methodLabel({ proposer_label: 'Supplied alignment, measured', residual_um: null })).toBe('Supplied alignment');
    expect(methodLabel({ proposer_label: 'Supplied alignment, measured', residual_um: 4 })).toBe('Supplied alignment, measured');
    expect(methodLabel({ proposer_label: null, residual_um: null })).toBe('No alignment found');
  });
});

describe('reason codes', () => {
  it('accepts a footprint or scale conflict from the server and gives every code a sentence', () => {
    for (const code of ['footprint_conflict', 'scale_conflict']) {
      const out: string[] = [];
      reasonShape.check({ code, text: 'x' }, 'reason', out);
      expect(out).toEqual([]);
    }
    for (const code of REASON_CODES) {
      expect(REASON_PLAIN[code]).toBeTruthy();
      expect(REASON_SHORT[code]).toBeTruthy();
    }
  });
});
