import type { SectionDetail } from '../api/types';
import { type Display, DEFAULT_DISPLAY, formatLength, formatLimit, plural } from './format';
import { TIER_LOOK } from './tiers';

export interface Narration {
  lines: string[];
}

const sourceWords: Record<string, string> = {
  supplied: 'the alignment that came with the data',
  proposed: 'the automatic step',
  manual: 'a correction made by hand'
};

export const narrate = (
  d: SectionDetail,
  display: Display = DEFAULT_DISPLAY
): string[] => {
  const len = (v: number | null) => formatLength(v, display);
  const lines: string[] = [];
  if (d.start) {
    const how = sourceWords[d.start.source] ?? d.start.source;
    lines.push(
      d.start.residual_um === null
        ? `It started from ${how}, which could not be measured.`
        : `It started from ${how}: error ${len(d.start.residual_um)} on tissue the fit did not see, which is "${TIER_LOOK[d.start.tier].label}".`
    );
  }
  const tried = d.candidates;
  if (!tried.length) {
    lines.push(
      d.source === 'manual'
        ? 'No automatic attempts are recorded for this section.'
        : 'The automatic step did not try any alternative for this section.'
    );
  } else {
    const chosen = tried.find((c) => c.chosen);
    lines.push(
      `The automatic step tried ${plural(tried.length, 'way')} of aligning it: ${tried.map((c) => c.label).join(', ')}.`
    );
    if (chosen) {
      const better = chosen.beat_start === true;
      lines.push(
        `It kept “${chosen.label}”: ${len(chosen.unseen_um)} on unseen tissue${chosen.fitted_um !== null ? `, ${len(chosen.fitted_um)} on the tissue it was fitted on` : ''}${better ? ', better than where it started' : ''}.`
      );
    } else {
      lines.push(
        'None of them did better than the starting position, so the section keeps it.'
      );
    }
  }
  if (d.residual.null_um !== null && d.residual.unseen_um !== null)
    lines.push(
      `For comparison, a copy of the points moved away by a spot-sized step would have an error of ${len(d.residual.null_um)}, so the match is not by chance.`
    );
  if (d.kind === 'warp')
    lines.push(
      'The image is bent (a non-rigid fit) as well as moved. A nudge, flip or turn keeps the bend; landmark pairs would replace it with a flat fit.'
    );
  for (const c of d.cross_checks)
    lines.push(
      c.value_um === null
        ? `${c.label}: not measured.${c.note ? ` ${c.note}` : ''}`
        : `${c.label}: ${len(c.value_um)}${c.limit_um !== null ? ` (limit ${formatLimit(c.limit_um, display)})` : ''}, ${c.flag ? 'a disagreement' : 'agrees'}.${c.note ? ` ${c.note}` : ''}`
    );
  return lines;
};
