import type { ReasonCode, SectionRow } from '../api/types';
import { plural } from './format';
import { TIER_LOOK } from './tiers';

type Pair = Pick<SectionRow, 'section' | 'layer' | 'tier'> & Partial<Pick<SectionRow, 'reasons'>>;

const CONFLICTS: ReasonCode[] = ['footprint_conflict', 'scale_conflict'];

const conflicted = (row: Pair) => (row.reasons ?? []).some((r) => CONFLICTS.includes(r.code));

export interface PairingGate {
  allowed: boolean;
  reason: string | null;
  note: string | null;
}

export const pairingGate = (row: Pair): PairingGate => {
  if (row.tier === 'pending' || (row.tier === 'region_level' && conflicted(row))) {
    return {
      allowed: false,
      reason: `It has no tier (${TIER_LOOK.pending.label}), so there is no placement to pair yet. The reason is under How good is it.`,
      note: null
    };
  }
  if (row.tier === 'region_level') {
    return {
      allowed: true,
      reason: null,
      note: 'Region only: the file name ends in __region_only and the file says so inside.'
    };
  }
  return { allowed: true, reason: null, note: null };
};

export interface ExportPlan {
  send: Pair[];
  left: Pair[];
  sentence: string | null;
}

export const planExport = (rows: Pair[]): ExportPlan => {
  const send = rows.filter((r) => pairingGate(r).allowed);
  const left = rows.filter((r) => !pairingGate(r).allowed);
  return {
    send,
    left,
    sentence: left.length
      ? `${plural(left.length, 'section')} left out because ${left.length === 1 ? 'it is' : 'they are'} Not usable yet: ${left
          .slice(0, 3)
          .map((r) => r.section)
          .join(', ')}${left.length > 3 ? ` and ${left.length - 3} more` : ''}.`
      : null
  };
};
