import type { Tier } from '../api/types';
import type { QueueCounts } from '../utils/queue';
import { TIERS, TIER_LOOK } from '../utils/tiers';
import { cn } from './ui/cn';

const TONE: Record<Tier, string> = {
  nucleus_verified: 'text-tier-cell',
  tissue_verified: 'text-tier-spot',
  region_level: 'text-tier-region',
  pending: 'text-tier-pending'
};

interface Props {
  counts: QueueCounts;
  selected: Tier[];
  onToggle: (tier: Tier) => void;
  hint: Record<Tier, string>;
}

const TierCounts = ({ counts, selected, onToggle, hint }: Props) => (
  <ul
    className="m-0 grid list-none grid-cols-2 divide-border overflow-hidden rounded-lg border border-border bg-surface p-0 max-md:divide-y md:grid-cols-4 md:divide-x"
    aria-label="Sections by tier"
  >
    {TIERS.map((tier) => {
      const on = selected.includes(tier);
      return (
        <li key={tier} className="max-md:[&:nth-child(odd)]:border-r max-md:[&:nth-child(odd)]:border-border">
          <button
            type="button"
            aria-pressed={on}
            title={hint[tier]}
            onClick={() => onToggle(tier)}
            className={cn(
              'flex w-full items-baseline justify-between gap-3 px-3 py-2 text-left hover:bg-sunken',
              on && 'bg-accent-soft'
            )}
          >
            <span className={cn('flex items-center gap-1.5 text-xs font-semibold', TONE[tier])}>
              <span aria-hidden className="text-[8px] tracking-[0.15em]">
                {TIER_LOOK[tier].mark}
              </span>
              {TIER_LOOK[tier].label}
            </span>
            <span className="num text-lg font-semibold leading-tight">{counts.byTier[tier]}</span>
          </button>
        </li>
      );
    })}
  </ul>
);

export default TierCounts;
