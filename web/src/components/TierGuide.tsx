import type { Limits } from '../api/types';
import { formatLimit, type Display } from '../utils/format';
import { TIERS, tierUse } from '../utils/tiers';
import TierBadge from './TierBadge';

const TierGuide = ({ limits, display }: { limits: Limits; display: Display }) => (
  <details className="card group">
    <summary className="cursor-pointer select-none px-4 py-2.5 text-sm font-medium">
      What the tiers mean for your data
    </summary>
    <div className="border-t border-border px-4 py-3">
      <dl className="m-0 grid gap-x-4 gap-y-3 md:grid-cols-[auto_1fr]">
        {TIERS.map((tier) => (
          <div key={tier} className="contents">
            <dt className="md:pt-0.5">
              <TierBadge tier={tier} />
            </dt>
            <dd className="m-0 text-sm text-muted">{tierUse(tier, limits)}</dd>
          </div>
        ))}
      </dl>
      <p className="mb-0 mt-3 text-xs text-subtle">
        A tier comes only from an offset measured on tissue the fit did not see, and it says the layer agrees with the image where windows could be read, not everywhere. Limits now:
        cell {formatLimit(limits.nucleus_um, display)}, tissue {formatLimit(limits.tissue_um, display)}, region{' '}
        {formatLimit(limits.region_um, display)}. You can change them in Settings.
      </p>
    </div>
  </details>
);

export default TierGuide;
