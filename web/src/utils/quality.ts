import type { Orientation, PixelSize, Quality, SectionDetail } from '../api/types';
import { type Display, DEFAULT_DISPLAY, formatLength, formatShare, plural } from './format';
import { REASON_PLAIN } from './tiers';

export const PIXEL_SIZE_TOLERANCE = 0.01;

const turn = (deg: number) => (deg === 0 ? 'not turned' : `turned ${deg}° clockwise`);

export const orientationName = (o: { rotation_deg: number; mirrored: boolean }) =>
  `${o.mirrored ? 'mirrored left to right' : 'not mirrored'}, ${turn(o.rotation_deg)}`;

export interface OrientationNote {
  name: string;
  sentence: string;
  doubt: boolean;
  ratio: string | null;
}

export const nounPlural = (n: number, noun: string) =>
  plural(n, noun, noun === 'nucleus' ? 'nuclei' : `${noun}s`);

const two = (v: number) => v.toFixed(2);

export const orientationNote = (o: Orientation): OrientationNote => {
  const name = orientationName(o);
  const cap = name.charAt(0).toUpperCase() + name.slice(1);
  if (o.ratio === null || o.second_best === null || o.best === null) {
    return {
      name: cap,
      doubt: false,
      ratio: null,
      sentence: `Chosen from ${o.basis}. No second orientation was scored, so there is no ratio to show.`
    };
  }
  const next = o.second_best_orientation
    ? `the next best (${orientationName(o.second_best_orientation)})`
    : 'the next best orientation';
  const scores = `${o.best} against ${o.second_best} for ${next}`;
  if (o.ambiguous) {
    return {
      name: cap,
      doubt: true,
      ratio: two(o.ratio),
      sentence: `The orientation is not clearly the best: it scored ${scores}, a ratio of ${two(o.ratio)}. Look at the overlay and use Flip or Turn if the tissue is wrong.`
    };
  }
  return {
    name: cap,
    doubt: false,
    ratio: two(o.ratio),
    sentence: `It scored ${scores}, a ratio of ${two(o.ratio)}, so the choice is clear.`
  };
};

export interface PixelSizeNote {
  declared: string;
  implied: string;
  differencePct: number | null;
  disagree: boolean;
  sentence: string;
}

const um = (v: number) => `${Number(v.toPrecision(4))} µm per pixel`;

export const pixelSizeNote = (p: PixelSize): PixelSizeNote | null => {
  const { declared_um_per_px: d, implied_um_per_px: i } = p;
  if (d === null && i === null) return null;
  if (d === null || i === null) {
    const known = d ?? i;
    return {
      declared: d === null ? 'not declared' : um(d),
      implied: i === null ? 'not found' : um(i),
      differencePct: null,
      disagree: false,
      sentence: `Only one pixel size is known (${um(known as number)}), so it could not be checked against the other.`
    };
  }
  const pct = (Math.abs(i - d) / d) * 100;
  const disagree = p.refused === true || p.flag === true || (p.flag === undefined && Number(pct.toFixed(6)) > PIXEL_SIZE_TOLERANCE * 100);
  return {
    declared: um(d),
    implied: um(i),
    differencePct: pct,
    disagree,
    sentence: p.refused
      ? `The image declares ${um(d)}, but the registration implies ${um(i)}, ${pct.toFixed(1)}% apart. The scale was refused for a tier; check it before you trust a distance.`
      : disagree
      ? `The image declares ${um(d)}, but ${p.implied_by} implies ${um(i)}, ${pct.toFixed(1)}% apart. One of them is wrong; check the scale before you trust a distance.`
      : `The declared ${um(d)} agrees with the ${um(i)} implied by ${p.implied_by} (${pct.toFixed(1)}% apart).`
  };
};

export interface ErrorNumber {
  key: 'registration' | 'per_point' | 'offset';
  label: string;
  value: string;
  what: string;
  short: string | null;
  decides: boolean;
}

const interval = (range: [number, number] | null | undefined, display: Display) =>
  range ? ` The 95% interval is ${formatLength(range[0], display)} to ${formatLength(range[1], display)}.` : '';

export const errorNumbers = (quality: Quality, display: Display = DEFAULT_DISPLAY): ErrorNumber[] => {
  const out: ErrorNumber[] = [];
  const reg = quality.registration_error;
  if (reg && reg.p90_um !== null) {
    out.push({
      key: 'registration',
      label: 'Offset between layer and image, 90th percentile',
      value: formatLength(reg.p90_um, display),
      short: [reg.median_um !== null ? `median ${formatLength(reg.median_um, display)}` : null, reg.p90_interval_um ? `95% interval ${formatLength(reg.p90_interval_um[0], display)} to ${formatLength(reg.p90_interval_um[1], display)}` : null].filter(Boolean).join(' · ') || null,
      what: `Nine in ten of the measured windows are closer than this. The tier comes from this number together with how much of the section could be read.${reg.median_um !== null ? ` The median is ${formatLength(reg.median_um, display)}.` : ''}${interval(reg.p90_interval_um, display)}`,
      decides: true
    });
  }
  const stats = quality.error_stats;
  if (stats && stats.per_point.p90_um !== null) {
    const noun = stats.per_point.noun;
    out.push({
      key: 'per_point',
      label: `Distance per ${noun}, 90th percentile`,
      value: formatLength(stats.per_point.p90_um, display),
      short: null,
      what: `Reported beside the offset and never used for the tier: it includes the noise of locating each ${noun}. The median is ${formatLength(stats.per_point.median_um, display)} over ${nounPlural(stats.per_point.n, noun)}.`,
      decides: false
    });
  }
  if (stats?.systematic_offset) {
    out.push({
      key: 'offset',
      label: 'Systematic offset, median',
      value: formatLength(stats.systematic_offset.median_um, display),
      short: null,
      what: `How far the whole layer is shifted in one direction, taken over ${plural(stats.systematic_offset.n_windows, 'square')} of ${stats.systematic_offset.window_um} µm. It does not decide the tier.`,
      decides: false
    });
  }
  return out;
};

export interface CoverageCheck {
  key: string;
  label: string;
  value: string;
  requirement: string | null;
  met: boolean | null;
}

const share = (v: number | null | undefined) => (v === null || v === undefined ? null : formatShare(v));

export const coverageChecks = (q: Quality): CoverageCheck[] => {
  const out: CoverageCheck[] = [];
  const needs = q.needs;
  const add = (
    key: string,
    label: string,
    v: number | null | undefined,
    requirement: string | null,
    met: boolean | null
  ) => {
    const value = share(v);
    if (value !== null) out.push({ key, label, value, requirement, met });
  };
  const cover = q.covered_share;
  const needCover = needs?.covered_share ?? null;
  add('covered', 'Covered share', cover, needCover === null ? null : `at least ${formatShare(needCover)}`, cover != null && needCover !== null ? cover >= needCover : null);
  const passed = q.passed_share;
  if (passed) {
    add('passed_nucleus', 'Passed at cell level', passed.nucleus_level, null, null);
    const needPass = needs?.passed_share ?? null;
    add('passed_tissue', 'Passed at tissue level', passed.tissue_level, needPass === null ? null : `at least ${formatShare(needPass)}`, passed.tissue_level != null && needPass !== null ? passed.tissue_level >= needPass : null);
  }
  const unread = q.largest_unread_share;
  const maxUnread = needs?.largest_unread_share_max ?? null;
  add('largest_unread', 'Largest unread area', unread, maxUnread === null ? null : `at most ${formatShare(maxUnread)}`, unread != null && maxUnread !== null ? unread <= maxUnread : null);
  add('inconclusive', 'Inconclusive share', q.inconclusive_share, null, null);
  return out;
};

export const windowCounts = (q: Quality): string | null =>
  q.n_windows === null || q.n_measured === null
    ? null
    : `${q.n_measured} of ${plural(q.n_windows, 'window')} measured${q.n_inconclusive ? `, ${q.n_inconclusive} inconclusive` : ''}`;

export const reasonLines = (d: Pick<SectionDetail, 'reason' | 'reasons'>, quality: Quality | null): string[] => {
  const out: string[] = [];
  const add = (t: string | null | undefined) => {
    const text = t?.trim();
    if (text && !out.includes(text)) out.push(text);
  };
  add(d.reason);
  for (const r of d.reasons) {
    if (d.reason && (r.code === 'pending' || r.code === 'proposed_unverified')) continue;
    add(r.text || REASON_PLAIN[r.code]);
  }
  for (const c of quality?.cautions ?? []) add(c);
  return out;
};
