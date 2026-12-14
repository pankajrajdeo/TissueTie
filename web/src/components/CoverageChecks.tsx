import { AlertTriangle, Check } from 'lucide-react';

import type { Quality } from '../api/types';
import { coverageChecks, windowCounts } from '../utils/quality';

const CoverageChecks = ({ quality, part }: { quality: Quality; part: 'main' | 'extra' }) => {
  const all = coverageChecks(quality);
  const checks = all.filter((c) => (c.key === 'passed_nucleus') === (part === 'extra'));
  const counts = part === 'main' ? windowCounts(quality) : null;
  if (!checks.length && !counts) return null;
  return (
    <div className="flex flex-col gap-2">
      {part === 'main' ? (
        <h3 className="m-0 text-xs font-medium text-muted">How much of the section could be read</h3>
      ) : null}
      {counts ? <p className="num m-0 text-xs text-muted">{counts}.</p> : null}
      <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-sm">
        {checks.map((c) => (
          <div key={c.key} className="col-span-2 grid grid-cols-subgrid items-baseline">
            <dt className="text-xs text-muted">
              {c.label}
              {c.requirement ? <span className="text-subtle"> · needs {c.requirement}</span> : null}
            </dt>
            <dd className="num m-0 flex items-center justify-end gap-1.5 text-right font-semibold">
              {c.value}
              {c.met === true ? <Check className="size-3.5 text-tier-cell" aria-label="meets the requirement" /> : null}
              {c.met === false ? <AlertTriangle className="size-3.5 text-tier-pending" aria-label="does not meet the requirement" /> : null}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
};

export default CoverageChecks;
