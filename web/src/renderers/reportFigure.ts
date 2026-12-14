import type { Limits, Tier } from '../api/types';
import { type Display, DEFAULT_DISPLAY, formatLength, formatLimit, plural } from '../utils/format';
import type { Report } from '../utils/report';
import { TIERS, TIER_LOOK } from '../utils/tiers';

export interface FigurePalette {
  background: string;
  text: string;
  muted: string;
  grid: string;
  bar: string;
  limit: string;
  tiers: Record<Tier, string>;
}

export interface FigureInfo {
  title: string;
  subtitle: string;
  limits: Limits;
  stamp?: string | null;
}

const esc = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const W = 960;
const M = 32;
const FONT = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";

interface Text {
  x: number;
  y: number;
  s: string;
  size?: number;
  weight?: number;
  fill: string;
  anchor?: 'start' | 'middle' | 'end';
}

const text = (t: Text) =>
  `<text x="${t.x}" y="${t.y}" font-size="${t.size ?? 12}" font-weight="${t.weight ?? 400}" text-anchor="${t.anchor ?? 'start'}" style="fill:${t.fill}">${esc(t.s)}</text>`;

const rect = (x: number, y: number, w: number, h: number, fill: string, extra = '') =>
  `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${Math.max(0, w).toFixed(1)}" height="${Math.max(0, h).toFixed(1)}" style="fill:${fill}" ${extra}/>`;

export interface Figure {
  svg: string;
  width: number;
  height: number;
}

export const buildFigure = (
  report: Report,
  info: FigureInfo,
  palette: FigurePalette,
  display: Display = DEFAULT_DISPLAY
): Figure => {
  const parts: string[] = [];
  const total = report.counts.total;
  let y = M + 6;
  parts.push(text({ x: M, y, s: info.title, size: 20, weight: 600, fill: palette.text }));
  y += 22;
  parts.push(text({ x: M, y, s: info.subtitle, size: 12, fill: palette.muted }));
  if (info.stamp) {
    y += 18;
    parts.push(text({ x: M, y, s: info.stamp, size: 12, fill: palette.text }));
  }
  y += 30;

  const colW = (W - 2 * M - 40) / 2;
  const topY = y;
  parts.push(text({ x: M, y, s: 'A  Sections by tier', size: 13, weight: 600, fill: palette.text }));
  const barsY = y + 16;
  const maxCount = Math.max(1, ...TIERS.map((t) => report.counts.byTier[t]));
  const labelW = 120;
  TIERS.forEach((tier, i) => {
    const by = barsY + i * 30;
    const n = report.counts.byTier[tier];
    const w = ((colW - labelW - 60) * n) / maxCount;
    parts.push(text({ x: M, y: by + 15, s: TIER_LOOK[tier].label, fill: palette.text }));
    parts.push(rect(M + labelW, by, w, 20, palette.tiers[tier]));
    parts.push(
      text({
        x: M + labelW + w + 6,
        y: by + 15,
        s: `${n}${total ? ` (${Math.round((n / total) * 100)}%)` : ''}`,
        fill: palette.text
      })
    );
  });

  const hx = M + colW + 40;
  parts.push(text({ x: hx, y: topY, s: 'B  Sections per error band', size: 13, weight: 600, fill: palette.text }));
  const hTop = topY + 26;
  const hH = 108;
  const maxBin = Math.max(1, ...report.bins.map((b) => b.n));
  const bw = colW / report.bins.length;
  report.bins.forEach((b, i) => {
    const h = (hH * b.n) / maxBin;
    const bx = hx + i * bw;
    parts.push(rect(bx + 2, hTop + hH - h, bw - 4, h, palette.bar));
    if (b.n) parts.push(text({ x: bx + bw / 2, y: hTop + hH - h - 4, s: String(b.n), size: 10, fill: palette.text, anchor: 'middle' }));
    parts.push(text({ x: bx + bw / 2, y: hTop + hH + 14, s: b.label, size: 9, fill: palette.muted, anchor: 'middle' }));
  });
  parts.push(`<line x1="${hx}" y1="${hTop + hH}" x2="${hx + colW}" y2="${hTop + hH}" style="stroke:${palette.grid}" stroke-width="1"/>`);
  const um = (v: number) => formatLimit(v, display);
  const groupTexts: [string, string][] = [
    ['Cell', `≤ ${um(info.limits.nucleus_um)}`],
    ['Tissue', `≤ ${um(info.limits.tissue_um)}`],
    ['Region', `≤ ${um(info.limits.region_um)}`],
    ['Beyond', `> ${um(info.limits.region_um)}`]
  ];
  const groupTiers: Tier[] = ['nucleus_verified', 'tissue_verified', 'region_level', 'pending'];
  groupTexts.forEach(([name, range], g) => {
    const at = report.bins.map((b, i) => (b.group === g ? i : -1)).filter((i) => i >= 0);
    if (!at.length) return;
    const x0 = hx + at[0] * bw + 2;
    const x1 = hx + (at[at.length - 1] + 1) * bw - 2;
    parts.push(rect(x0, hTop + hH + 22, x1 - x0, 3, palette.tiers[groupTiers[g]]));
    parts.push(text({ x: (x0 + x1) / 2, y: hTop + hH + 37, s: name, size: 9.5, weight: 600, fill: palette.text, anchor: 'middle' }));
    parts.push(text({ x: (x0 + x1) / 2, y: hTop + hH + 49, s: range, size: 9.5, fill: palette.muted, anchor: 'middle' }));
  });
  parts.push(text({ x: hx + colW / 2, y: hTop + hH + 68, s: 'Error, µm (90th percentile), in bands of unequal width', size: 10, fill: palette.muted, anchor: 'middle' }));
  parts.push(
    text({
      x: hx,
      y: hTop + hH + 86,
      s: `${plural(report.measured, 'section')} measured${report.unmeasured ? `, ${report.unmeasured} not measured` : ''}. Median ${formatLength(report.median, display, 'none')}, 90th percentile ${formatLength(report.p90, display, 'none')}.`,
      size: 10,
      fill: palette.muted
    })
  );

  y = Math.max(barsY + 4 * 30 + 10, hTop + hH + 100) + 16;
  parts.push(text({ x: M, y, s: 'C  Method behind each alignment, by tier', size: 13, weight: 600, fill: palette.text }));
  y += 12;
  const methods = report.methods.slice(0, 9);
  const mLabel = 230;
  const mMax = Math.max(1, ...methods.map((m) => m.n));
  const mW = W - 2 * M - mLabel - 60;
  methods.forEach((m, i) => {
    const my = y + i * 26;
    parts.push(text({ x: M, y: my + 15, s: m.method, fill: palette.text }));
    let cx = M + mLabel;
    TIERS.forEach((tier) => {
      const w = (mW * m.byTier[tier]) / mMax;
      if (w > 0) parts.push(rect(cx, my, w, 18, palette.tiers[tier]));
      cx += w;
    });
    parts.push(text({ x: cx + 6, y: my + 14, s: String(m.n), fill: palette.text }));
  });
  y += methods.length * 26 + 6;
  let lx = M;
  TIERS.forEach((tier) => {
    parts.push(rect(lx, y, 12, 12, palette.tiers[tier]));
    parts.push(text({ x: lx + 18, y: y + 11, s: TIER_LOOK[tier].label, size: 11, fill: palette.text }));
    lx += 150;
  });
  y += 34;
  const notes = [
    `Tiers: cell-accurate up to ${formatLimit(info.limits.nucleus_um, display)}, tissue-accurate up to ${formatLimit(info.limits.tissue_um, display)}, region only up to ${formatLimit(info.limits.region_um, display)}; otherwise not usable yet.`,
    'Error is the 90th percentile of the distance between matched positions, measured on tissue the fit did not use.',
    'A figure of this kind says how well each section lines up, not how good the molecular data are.'
  ];
  notes.forEach((n, i) => parts.push(text({ x: M, y: y + i * 16, s: n, size: 10.5, fill: palette.muted })));
  const H = y + notes.length * 16 + M - 8;

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="${esc(FONT)}" role="img" aria-label="${esc(info.title)}">${rect(0, 0, W, H, palette.background)}${parts.join('')}</svg>`;
  return { svg, width: W, height: H };
};
