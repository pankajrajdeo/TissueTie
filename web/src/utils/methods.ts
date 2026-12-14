import type { Limits } from '../api/types';
import { formatLimit, plural, type Display, DEFAULT_DISPLAY } from './format';
import type { Report } from './report';

export const DEFAULT_LIMITS: Limits = { nucleus_um: 3, tissue_um: 28, region_um: 100 };

export interface LimitChange {
  key: keyof Limits;
  name: string;
  now: number;
  was: number;
}

const NAMES: Record<keyof Limits, string> = {
  nucleus_um: 'Cell-accurate limit',
  tissue_um: 'Tissue-accurate limit',
  region_um: 'Region-level limit'
};

export const changedLimits = (limits: Limits, defaults: Limits = DEFAULT_LIMITS): LimitChange[] =>
  (Object.keys(NAMES) as (keyof Limits)[])
    .filter((key) => limits[key] !== defaults[key])
    .map((key) => ({ key, name: NAMES[key], now: limits[key], was: defaults[key] }));

export const limitsStamp = (
  limits: Limits,
  defaults: Limits = DEFAULT_LIMITS,
  display: Display = DEFAULT_DISPLAY
): string | null => {
  const changes = changedLimits(limits, defaults);
  if (!changes.length) return null;
  return `Limits changed from the defaults: ${changes
    .map((c) => `${c.name.toLowerCase()} ${formatLimit(c.now, display)} (default ${formatLimit(c.was, display)})`)
    .join('; ')}.`;
};

const list = (items: string[]) =>
  items.length <= 1 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`;

export const methodsParagraph = (
  report: Report,
  limits: Limits,
  info: { unitNoun: string; allowWarp: boolean; warps: number; defaults?: Limits },
  display: Display = DEFAULT_DISPLAY
): string => {
  const total = report.counts.total;
  const f = (v: number) => formatLimit(v, display);
  const methods = report.methods
    .filter((m) => m.method !== 'No alignment found')
    .map((m) => `${m.method.charAt(0).toLowerCase()}${m.method.slice(1)} (${plural(m.n, 'section')})`);
  const parts: string[] = [];
  parts.push(
    `Each of ${plural(total, 'tissue section')} was aligned to its molecular layer by ${methods.length ? list(methods) : 'no method that produced an alignment'}, and the placement was checked by TissueTie.`
  );
  parts.push(
    `Agreement was measured on windows of tissue withheld from the fit: in each window the layer could be read in, the offset between the layer and the image was taken, and each section was placed in a tier by the 90th percentile of those offsets together with how much of the section could be read. The tiers are cell-accurate up to ${f(limits.nucleus_um)}, tissue-accurate up to ${f(limits.tissue_um)}, region only up to ${f(limits.region_um)}, and not usable above that or when too little of the section could be read. A window that could not be read is reported as inconclusive and counts neither for nor against the section.`
  );
  parts.push(
    /spot|bin/.test(info.unitNoun)
      ? `For spots and bins the tier verifies the registration of the image to the layer’s own image, not where each ${info.unitNoun} sits on the tissue.`
      : `A tier says the layer agrees with the image where windows could be read, not everywhere.`
  );
  const c = report.counts.byTier;
  parts.push(
    `Of ${plural(total, 'section')}, ${c.nucleus_verified} were cell-accurate, ${c.tissue_verified} tissue-accurate, ${c.region_level} region only and ${c.pending} not usable${
      report.measured
        ? `; the median error was ${formatLimit(Number(report.median!.toFixed(2)), display)} and the largest ${formatLimit(Number(report.max!.toFixed(2)), display)}`
        : ''
    }${report.unmeasured ? `, and ${plural(report.unmeasured, 'section')} could not be measured` : ''}.`
  );
  if (report.proposed)
    parts.push(
      `${plural(report.proposed, 'section')} ${report.proposed === 1 ? 'has' : 'have'} a placement proposed for review that reached no tier and has not been verified.`
    );
  const reviewed = report.counts.byStatus.accepted + report.counts.byStatus.flagged;
  parts.push(
    `${plural(report.counts.byStatus.verified, 'section')} passed on measured error alone; ${plural(reviewed, 'section')} ${reviewed === 1 ? 'was' : 'were'} judged by a person${report.counts.needsPerson ? ` and ${report.counts.needsPerson} still need${report.counts.needsPerson === 1 ? 's' : ''} one` : ''}.`
  );
  if (info.warps) parts.push(`${plural(info.warps, 'section')} ${info.warps === 1 ? 'was' : 'were'} placed with a non-rigid warp.`);
  else if (!info.allowWarp) parts.push('Non-rigid warps were not allowed.');
  const stamp = limitsStamp(limits, info.defaults, display);
  if (stamp) parts.push(stamp);
  return parts.join(' ');
};
