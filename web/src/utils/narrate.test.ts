import { describe, expect, it } from 'vitest';

import type { SectionDetail } from '../api/types';
import { narrate } from './narrate';
import { row } from './fixtures';

const plain = { lengthUnit: 'um', numberFormat: 'plain' } as const;

const detail = (over: Partial<SectionDetail> = {}): SectionDetail =>
  ({
    ...row('s', 'tissue_verified', 2.1),
    project: 'p',
    matrix: [[1, 0, 0], [0, 1, 0]],
    centre_um: [0, 0],
    residual: { unseen_um: 2.1, fitted_um: 1.8, n_unseen: 100, n_fitted: 100, windows_unseen: 10, null_um: 60, basis: 'x' },
    start: { matrix: null, tier: 'pending', residual_um: 612, source: 'supplied' },
    candidates: [
      { id: 'supplied', proposer: 'supplied', label: 'Supplied alignment', tier: 'pending', fitted_um: null, unseen_um: 612, n_unseen: 90, chosen: false, beat_start: null, note: null },
      { id: 'image_features', proposer: 'image_features', label: 'Matched image features', tier: 'tissue_verified', fitted_um: 1.8, unseen_um: 2.1, n_unseen: 90, chosen: true, beat_start: true, note: null }
    ],
    cross_checks: [{ id: 'loupe', label: 'Loupe file vs this placement', value_um: 2.1, limit_um: 28, flag: false, note: null }],
    decision: null, saved: null, image: null, reference: null,
    points: { url: '', count: 0, diameter_um: 55, unit: 'spot', legend: [] },
    picture: null, correctable: true, why_not: null, notes: [],
    limits: { nucleus_um: 3, tissue_um: 28, region_um: 100 },
    ...over
  }) as SectionDetail;

describe('what the automatic step tried, in plain words', () => {
  it('says where it started, what it tried and what it kept, with numbers and units', () => {
    const text = narrate(detail(), plain).join(' ');
    expect(text).toContain('started from the alignment that came with the data');
    expect(text).toContain('612 µm');
    expect(text).toContain('tried 2 ways');
    expect(text).toContain('kept “Matched image features”: 2.10 µm on unseen tissue');
    expect(text).toContain('better than where it started');
    expect(text).toContain('Loupe file vs this placement: 2.10 µm (limit 28 µm), agrees.');
  });

  it('says when nothing beat the starting position', () => {
    const d = detail({
      candidates: detail().candidates.map((c) => ({ ...c, chosen: false }))
    });
    expect(narrate(d, plain).join(' ')).toContain('None of them did better');
  });

  it('says when there was nothing to try, and never invents a number', () => {
    const d = detail({ candidates: [], start: null, cross_checks: [], residual: { ...detail().residual, null_um: null } });
    const lines = narrate(d, plain);
    expect(lines).toHaveLength(1);
    expect(lines[0]).toContain('did not try');
    expect(lines.join(' ')).not.toMatch(/\d/);
  });

  it('reports a check that was not measured as not measured, and a flagged one as a disagreement', () => {
    const d = detail({
      cross_checks: [
        { id: 'a', label: 'A', value_um: null, limit_um: null, flag: false, note: null },
        { id: 'b', label: 'B', value_um: 80, limit_um: 28, flag: true, note: null }
      ]
    });
    const text = narrate(d, plain).join(' ');
    expect(text).toContain('A: not measured.');
    expect(text).toContain('B: 80.0 µm (limit 28 µm), a disagreement.');
  });
});
