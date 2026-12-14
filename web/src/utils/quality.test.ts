import { describe, expect, it } from 'vitest';

import type { Orientation, Quality } from '../api/types';
import { coverageChecks, errorNumbers, orientationNote, pixelSizeNote, reasonLines, windowCounts } from './quality';

const orient = (over: Partial<Orientation> = {}): Orientation => ({
  rotation_deg: 0,
  mirrored: false,
  basis: 'the inliers of the independent registration',
  best: 818,
  second_best: 789,
  second_best_orientation: { rotation_deg: 270, mirrored: false },
  ratio: 1.037,
  ambiguous: true,
  ...over
});

describe('orientation', () => {
  it('says plainly when the choice is not clearly the best', () => {
    const n = orientationNote(orient());
    expect(n.doubt).toBe(true);
    expect(n.sentence).toMatch(/not clearly the best/);
    expect(n.sentence).toMatch(/818 against 789/);
    expect(n.ratio).toBe('1.04');
  });

  it('does not raise a doubt that the server did not raise', () => {
    const n = orientationNote(orient({ ambiguous: false, ratio: 2.4, best: 900, second_best: 375 }));
    expect(n.doubt).toBe(false);
    expect(n.sentence).toMatch(/choice is clear/);
  });

  it('names the mirror and the turn', () => {
    expect(orientationNote(orient({ mirrored: true, rotation_deg: 90 })).name).toBe('Mirrored left to right, turned 90° clockwise');
    expect(orientationNote(orient()).name).toBe('Not mirrored, not turned');
  });

  it('shows no ratio when only one orientation was scored', () => {
    const n = orientationNote(orient({ ratio: null, best: null, second_best: null, ambiguous: null }));
    expect(n.ratio).toBeNull();
    expect(n.doubt).toBe(false);
    expect(n.sentence).toMatch(/No second orientation was scored/);
  });
});

describe('declared against implied pixel size', () => {
  const p = (d: number | null, i: number | null) => pixelSizeNote({ declared_um_per_px: d, implied_um_per_px: i, implied_by: 'the scale of the registration' });

  it('flags a disagreement over one percent with both numbers in the sentence', () => {
    const n = p(0.795, 0.7797)!;
    expect(n.disagree).toBe(true);
    expect(n.sentence).toMatch(/0\.795 µm per pixel/);
    expect(n.sentence).toMatch(/0\.7797 µm per pixel/);
    expect(n.sentence).toMatch(/1\.9% apart/);
  });

  it('does not flag a disagreement of one percent or less', () => {
    expect(p(1, 1.01)!.disagree).toBe(false);
    expect(p(0.795, 0.7952)!.disagree).toBe(false);
    expect(p(1, 1.0101)!.disagree).toBe(true);
  });

  it('says so when only one of the two is known and compares nothing', () => {
    const n = p(0.795, null)!;
    expect(n.disagree).toBe(false);
    expect(n.differencePct).toBeNull();
    expect(n.sentence).toMatch(/Only one pixel size is known/);
    expect(p(null, null)).toBeNull();
  });
});

const quality = (over: Partial<Quality> = {}): Quality => ({
  orientation: null,
  pixel_size: null,
  error_stats: {
    per_point: { noun: 'nucleus', median_um: 2.1, p90_um: 5.35, n: 2327 },
    systematic_offset: { median_um: 1.2, window_um: 200, n_windows: 71 }
  },
  route: 'windows',
  covered_share: 0.91,
  passed_share: { nucleus_level: 0.8, tissue_level: 0.97 },
  inconclusive_share: 0.09,
  largest_unread_share: 0.2,
  n_windows: 80,
  n_measurable: 78,
  n_measured: 71,
  n_inconclusive: 7,
  needs: { covered_share: 0.75, passed_share: 0.9, largest_unread_share_max: 0.15 },
  registration_error: { median_um: 4.21, p90_um: 12.64, p90_interval_um: [10.1, 15.2], median_interval_um: null },
  cautions: [],
  cross_check: null,
  reason: null,
  verified: null,
  not_verified: null,
  ...over
});

describe('the error numbers', () => {
  it('puts the window offset first as the number that decides, and the scatter second as secondary', () => {
    const [a, b, c] = errorNumbers(quality());
    expect(a.key).toBe('registration');
    expect(a.decides).toBe(true);
    expect(a.value).toBe('12.6 µm');
    expect(a.what).toMatch(/median is 4\.21 µm/);
    expect(a.what).toMatch(/95% interval is 10\.1 µm to 15\.2 µm/);
    expect(b.key).toBe('per_point');
    expect(b.decides).toBe(false);
    expect(b.what).toMatch(/never used for the tier/);
    expect(b.what).toMatch(/over 2327 nuclei/);
    expect(c.key).toBe('offset');
    expect(c.decides).toBe(false);
  });

  it('leaves out what was not measured and never writes zero for it', () => {
    const out = errorNumbers(quality({ registration_error: null, error_stats: null }));
    expect(out).toHaveLength(0);
    const some = errorNumbers(quality({ error_stats: { per_point: { noun: 'spot', median_um: 3, p90_um: 9, n: 1 }, systematic_offset: null } }));
    expect(some.map((n) => n.key)).toEqual(['registration', 'per_point']);
    expect(some[1].what).toMatch(/over 1 spot\./);
  });
});

describe('the coverage checks', () => {
  it('compares each share with what the tier needs and marks a failed one', () => {
    const out = coverageChecks(quality());
    const by = Object.fromEntries(out.map((c) => [c.key, c]));
    expect(by.covered).toMatchObject({ value: '0.91', requirement: 'at least 0.75', met: true });
    expect(by.passed_tissue).toMatchObject({ value: '0.97', met: true });
    expect(by.passed_nucleus).toMatchObject({ value: '0.80', requirement: null, met: null });
    expect(by.largest_unread).toMatchObject({ value: '0.20', requirement: 'at most 0.15', met: false });
    expect(by.inconclusive.met).toBeNull();
  });

  it('shows nothing for a share the record does not have', () => {
    expect(coverageChecks(quality({ covered_share: null, passed_share: null, largest_unread_share: null, inconclusive_share: null }))).toEqual([]);
  });

  it('counts the windows read and the ones that were not', () => {
    expect(windowCounts(quality())).toBe('71 of 80 windows measured, 7 inconclusive');
    expect(windowCounts(quality({ n_windows: null }))).toBeNull();
  });
});

describe('the reason lines', () => {
  const base = {
    reason: 'Covered share 0.41 is under 0.75; the largest unread area is 0.31 and the limit is 0.15.',
    reasons: [
      { code: 'pending' as const, text: 'Covered share 0.41 is under 0.75; the largest unread area is 0.31 and the limit is 0.15.' },
      { code: 'proposed_unverified' as const, text: 'A generic sentence.' }
    ]
  };

  it('shows the sentence from the record once, word for word', () => {
    expect(reasonLines(base, null)).toEqual([base.reason]);
  });

  it('adds a caution from the record and never repeats a sentence', () => {
    const lines = reasonLines({ ...base, reasons: [...base.reasons, { code: 'caution' as const, text: 'Few spots sit on tissue.' }] }, quality({ cautions: ['Few spots sit on tissue.'] }));
    expect(lines).toEqual([base.reason, 'Few spots sit on tissue.']);
  });

  it('falls back to the reason codes when the record has no sentence', () => {
    expect(reasonLines({ reason: null, reasons: [{ code: 'pending' as const, text: 'Not usable yet.' }] }, null)).toEqual(['Not usable yet.']);
  });
});
