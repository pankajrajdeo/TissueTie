import type { Limits, ReasonCode, Tier } from '../api/types';
import { formatLimit } from './format';

export const TIERS: Tier[] = [
  'nucleus_verified',
  'tissue_verified',
  'region_level',
  'pending'
];

export interface TierLook {
  label: string;
  short: string;
  mark: string;
  colour: string;
}

export const TIER_LOOK: Record<Tier, TierLook> = {
  nucleus_verified: {
    label: 'Cell-accurate',
    short: 'Cell',
    mark: '●●●',
    colour: 'tier-cell'
  },
  tissue_verified: {
    label: 'Tissue-accurate',
    short: 'Tissue',
    mark: '●●○',
    colour: 'tier-spot'
  },
  region_level: {
    label: 'Region only',
    short: 'Region',
    mark: '●○○',
    colour: 'tier-region'
  },
  pending: {
    label: 'Not usable yet',
    short: 'Not usable',
    mark: '○○○',
    colour: 'tier-pending'
  }
};

export const tierRank = (tier: Tier): number => TIERS.indexOf(tier);

const limitText = (um: number) => formatLimit(um);

export const tierUse = (tier: Tier, limits: Limits): string => {
  switch (tier) {
    case 'nucleus_verified':
      return `Each cell sits on its own nucleus (error up to ${limitText(limits.nucleus_um)}). Safe for pairing single cells with the image around them.`;
    case 'tissue_verified':
      return `Positions sit on the right tissue structures (error up to ${limitText(limits.tissue_um)}). Safe for pairing a spot or bin with its image tile and the tiles around it, not for single cells.`;
    case 'region_level':
      return `The right piece of tissue (error up to ${limitText(limits.region_um)}). Safe for asking which region a spot is in, not for single spots.`;
    case 'pending':
      return 'Not measured well enough. Do not pair this section’s molecules with its image until it is fixed.';
  }
};

export const REASON_PLAIN: Record<ReasonCode, string> = {
  pending: 'No placement reached a tier, so the pair cannot be used yet.',
  region_level:
    'The error is above the tissue limit: it shows the right piece of tissue, not the right spot.',
  marginal: 'The error is close to a limit, so a person should look.',
  large_warp:
    'The automatic step bent the image a lot to make it fit. Check that it did not bend it wrongly.',
  checks_disagree:
    'Two independent checks disagree by more than the tissue limit.',
  not_measured: 'The error could not be measured for this section.',
  footprint_conflict:
    'The layer’s footprint does not match the tissue in the image, so the section has no tier however small its measured error.',
  scale_conflict:
    'The scale the placement implies disagrees with the declared pixel size, so the section has no tier however small its measured error.',
  caution: 'A check did not separate a right placement from a wrong one, so a person should look.',
  proposed_unverified:
    'No placement reached a tier. The best one is shown for review and has not been verified.'
};

export const REASON_SHORT: Record<ReasonCode, string> = {
  pending: 'Nothing passed the limits',
  region_level: 'Above the tissue limit',
  marginal: 'Close to a limit',
  large_warp: 'Large warp',
  checks_disagree: 'Checks disagree',
  not_measured: 'Not measured',
  footprint_conflict: 'Footprint does not match',
  scale_conflict: 'Scale does not match',
  caution: 'A check gave a caution',
  proposed_unverified: 'Proposed, not verified'
};

export const PROPOSED_LABEL = 'Proposed, not verified';

export const STATUS_LABEL = {
  verified: 'Verified, no action needed',
  needs_review: 'Needs a person',
  accepted: 'Accepted by a person',
  flagged: 'Flagged for a re-check'
} as const;
