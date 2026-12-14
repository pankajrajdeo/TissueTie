import type { Status, Tier } from '../api/types';
import { PROPOSED_LABEL, STATUS_LABEL, TIER_LOOK } from '../utils/tiers';
import { cn } from './ui/cn';

const TONE: Record<Tier, string> = {
  nucleus_verified: 'border-tier-cell text-tier-cell',
  tissue_verified: 'border-tier-spot text-tier-spot',
  region_level: 'border-tier-region text-tier-region',
  pending: 'border-tier-pending text-tier-pending'
};

export const TierBadge = ({ tier, className }: { tier: Tier; className?: string }) => (
  <span
    className={cn(
      'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-semibold',
      TONE[tier],
      className
    )}
  >
    <span aria-hidden className="text-[8px] tracking-[0.15em]">
      {TIER_LOOK[tier].mark}
    </span>
    {TIER_LOOK[tier].label}
  </span>
);

export const ProposedTag = ({ className }: { className?: string }) => (
  <span
    className={cn(
      'inline-flex items-center whitespace-nowrap rounded-full border border-dashed border-border-strong px-2 py-0.5 text-xs font-medium text-muted',
      className
    )}
  >
    {PROPOSED_LABEL}
  </span>
);

const STATUS_TONE: Record<Status, string> = {
  verified: 'text-tier-cell',
  needs_review: 'text-foreground',
  accepted: 'text-muted',
  flagged: 'text-danger'
};

export const StatusText = ({ status, className }: { status: Status; className?: string }) => (
  <span className={cn('text-xs font-medium', STATUS_TONE[status], className)}>
    {STATUS_LABEL[status]}
  </span>
);

export default TierBadge;
