import { describe, expect, it } from 'vitest';

import { changedLimits, limitsStamp, methodsParagraph } from './methods';
import { row } from './fixtures';
import { buildReport } from './report';

const limits = { nucleus_um: 3, tissue_um: 28, region_um: 100 };
const rows = [
  row('a', 'tissue_verified', 5),
  row('b', 'tissue_verified', 12, { proposer_label: 'Tissue outline' }),
  row('c', 'pending', 400),
  row('d', 'region_level', 60, { status: 'accepted' })
];

describe('limits stamp', () => {
  it('is empty when every limit is the default', () => {
    expect(limitsStamp(limits)).toBeNull();
    expect(changedLimits(limits)).toEqual([]);
  });

  it('names each changed limit with its default', () => {
    const stamp = limitsStamp({ ...limits, tissue_um: 20 });
    expect(stamp).toBe('Limits changed from the defaults: tissue-accurate limit 20 µm (default 28 µm).');
    expect(changedLimits({ nucleus_um: 2, tissue_um: 28, region_um: 150 })).toHaveLength(2);
  });
});

describe('methods paragraph for cells and proposals', () => {
  it('says what a tier means for cells and counts proposals that reached no tier', () => {
    const withProposal = [...rows, row('e', 'pending', 90, { proposed_unverified: true })];
    const text = methodsParagraph(buildReport(withProposal, limits), limits, { unitNoun: 'nucleus', allowWarp: true, warps: 0 });
    expect(text).toMatch(/where windows could be read, not everywhere/);
    expect(text).not.toMatch(/not where each/);
    expect(text).toMatch(/1 section has a placement proposed for review that reached no tier and has not been verified/);
  });
});

describe('methods paragraph', () => {
  const report = buildReport(rows, limits);
  const text = methodsParagraph(report, limits, { unitNoun: 'spot', allowWarp: true, warps: 0 });

  it('uses this project’s own limits and counts', () => {
    expect(text).toMatch(/4 tissue sections/);
    expect(text).toMatch(/cell-accurate up to 3 µm, tissue-accurate up to 28 µm, region only up to 100 µm/);
    expect(text).toMatch(/0 were cell-accurate, 2 tissue-accurate, 1 region only and 1 not usable/);
    expect(text).toMatch(/matched image features \(3 sections\) and tissue outline \(1 section\)/);
    expect(text).toMatch(/90th percentile of those offsets together with how much of the section could be read/);
    expect(text).toMatch(/inconclusive and counts neither for nor against/);
    expect(text).toMatch(/not where each spot sits/);
  });

  it('changes when the limits change and says so', () => {
    const tight = { ...limits, tissue_um: 10 };
    const changed = methodsParagraph(buildReport(rows, tight), tight, { unitNoun: 'spot', allowWarp: true, warps: 0 });
    expect(changed).toMatch(/tissue-accurate up to 10 µm/);
    expect(changed).toMatch(/Limits changed from the defaults: tissue-accurate limit 10 µm \(default 28 µm\)/);
    expect(text).not.toMatch(/Limits changed/);
  });

  it('mentions warps only when they were used or forbidden', () => {
    expect(text).not.toMatch(/warp/);
    expect(methodsParagraph(report, limits, { unitNoun: 'spot', allowWarp: false, warps: 0 })).toMatch(/warps were not allowed/);
    expect(methodsParagraph(report, limits, { unitNoun: 'spot', allowWarp: true, warps: 2 })).toMatch(/2 sections were placed with a non-rigid warp/);
  });
});
