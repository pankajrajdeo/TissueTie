import { describe, expect, it } from 'vitest';

import { buildReport, histogram, histogramEdges, methodCounts, quantile } from './report';
import { row } from './fixtures';

const limits = { nucleus_um: 3, tissue_um: 28, region_um: 100 };

describe('project report', () => {
  const rows = [
    row('a', 'tissue_verified', 0.5),
    row('b', 'tissue_verified', 2.5),
    row('c', 'tissue_verified', 27),
    row('d', 'region_level', 60),
    row('e', 'pending', 2800),
    row('f', 'pending', null, { proposer_label: null, proposer: null })
  ];

  it('has bin edges at the three limits', () => {
    const edges = histogramEdges(limits);
    expect(edges).toContain(3);
    expect(edges).toContain(28);
    expect(edges).toContain(100);
    expect([...edges].sort((a, b) => a - b)).toEqual(edges);
  });

  it('puts each measured section in exactly one bin and leaves the unmeasured out', () => {
    const bins = histogram(rows, limits);
    expect(bins.reduce((s, b) => s + b.n, 0)).toBe(5);
    expect(bins.find((b) => b.lo === 100)?.n).toBe(1);
    expect(bins.find((b) => b.lo === 0)?.n).toBe(1);
  });

  it('puts an error exactly on a limit in the band that ends at that limit, as the tier does', () => {
    const on = [row('x', 'tissue_verified', 28), row('y', 'tissue_verified', 3), row('z', 'region_level', 100), row('w', 'pending', 100.01)];
    const bins = histogram(on, limits);
    expect(bins.find((b) => b.hi === 28)?.n).toBe(1);
    expect(bins.find((b) => b.hi === 3)?.n).toBe(1);
    expect(bins.find((b) => b.hi === 100)?.n).toBe(1);
    expect(bins.find((b) => b.lo === 100)?.n).toBe(1);
  });

  it('ties every band to the tier limit it sits under', () => {
    const bins = histogram([], limits);
    expect(bins.map((b) => b.group)).toEqual([0, 0, 0, 1, 1, 1, 2, 2, 3]);
  });

  it('counts the unmeasured and summarises the errors', () => {
    const r = buildReport(rows, limits);
    expect(r.measured).toBe(5);
    expect(r.unmeasured).toBe(1);
    expect(r.median).toBe(27);
    expect(r.max).toBe(2800);
    expect(r.review.map((x) => x.section)).toEqual(['f', 'e', 'd']);
  });

  it('groups sections by method and names the ones without one', () => {
    const m = methodCounts(rows);
    expect(m[0]).toMatchObject({ method: 'Matched image features', n: 5 });
    expect(m[1].method).toBe('No alignment found');
  });

  it('interpolates quantiles', () => {
    expect(quantile([1, 2, 3, 4], 0.5)).toBe(2.5);
    expect(quantile([], 0.5)).toBeNull();
  });
});
