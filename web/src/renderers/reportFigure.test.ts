import { describe, expect, it } from 'vitest';

import { row } from '../utils/fixtures';
import { buildReport } from '../utils/report';
import { buildFigure, type FigurePalette } from './reportFigure';

const palette: FigurePalette = {
  background: '#fff',
  text: '#111',
  muted: '#555',
  grid: '#999',
  bar: '#066',
  limit: '#a50',
  tiers: { nucleus_verified: '#063', tissue_verified: '#036', region_level: '#536', pending: '#a40' }
};
const limits = { nucleus_um: 3, tissue_um: 28, region_um: 100 };
const rows = [
  row('a', 'tissue_verified', 1),
  row('b', 'tissue_verified', 5),
  row('c', 'pending', 2800, { proposer_label: 'Tissue outline & more' })
];

describe('report figure', () => {
  const fig = buildFigure(buildReport(rows, limits), { title: 'Lung <set> & friends', subtitle: '3 sections', limits }, palette);

  it('is vector with real text and no embedded picture', () => {
    expect(fig.svg).toMatch(/^<svg /);
    expect(fig.svg).not.toContain('<image');
    expect(fig.svg).toContain('<text');
    expect(fig.svg).toContain('Tissue-accurate');
    expect(fig.svg).toContain('Error, µm (90th percentile)');
  });

  it('draws error bands as counts under the tier limits, not as an axis', () => {
    expect(fig.svg).toContain('B  Sections per error band');
    expect(fig.svg).toContain('≤ 3 µm');
    expect(fig.svg).toContain('≤ 28 µm');
    expect(fig.svg).toContain('≤ 100 µm');
    expect(fig.svg).toContain('&gt; 100 µm');
    expect(fig.svg).not.toContain('stroke-dasharray');
  });

  it('escapes text that came from the data', () => {
    expect(fig.svg).toContain('Lung &lt;set&gt; &amp; friends');
    expect(fig.svg).toContain('Tissue outline &amp; more');
  });

  it('carries the numbers that are on screen: counts per tier and the limits', () => {
    expect(fig.svg).toContain('>2 (67%)<');
    expect(fig.svg).toContain('>1 (33%)<');
    expect(fig.svg).toContain('tissue-accurate up to 28 µm');
  });

  it('keeps colours out of the markup except through the palette', () => {
    expect(fig.svg).toContain('fill:#036');
    expect(fig.svg).not.toMatch(/fill="#/);
  });

  it('says how many sections were not measured', () => {
    const f = buildFigure(buildReport([...rows, row('d', 'pending', null)], limits), { title: 't', subtitle: 's', limits }, palette);
    expect(f.svg).toContain('1 not measured');
  });
});

describe('limits stamp in the figure', () => {
  const report = buildReport(rows, limits);
  const info = { title: 'Set', subtitle: '3 sections', limits };

  it('is written as text when a limit was changed and absent when none was', () => {
    const stamped = buildFigure(report, { ...info, stamp: 'Limits changed from the defaults: tissue-accurate limit 20 µm (default 28 µm).' }, palette);
    expect(stamped.svg).toContain('Limits changed from the defaults');
    expect(buildFigure(report, info, palette).svg).not.toContain('Limits changed');
    expect(stamped.height).toBeGreaterThan(buildFigure(report, info, palette).height);
  });
});

