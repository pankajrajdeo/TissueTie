
import type { Project } from '../api/types';
import { formatWhen, plural } from '../utils/format';
import { TIERS, TIER_LOOK } from '../utils/tiers';
import { buildHash } from '../utils/route';

const RecentProjects = ({ projects }: { projects: Project[] }) => (
  <ul className="m-0 flex list-none flex-col gap-2 p-0">
    {projects.map((p) => (
      <li key={p.id}>
        <a
          href={buildHash({ screen: 'queue', project: p.id })}
          className="card flex flex-col gap-1.5 px-4 py-3 transition-colors hover:bg-sunken"
        >
          <span className="flex items-center gap-2 font-medium">
            {p.name}
          </span>
          <span className="truncate font-mono text-xs text-muted" title={p.path}>{p.path}</span>
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            <span className="num">{plural(p.n_sections, 'section')}</span>
            {TIERS.filter((t) => p.counts[t] > 0).map((t) => (
              <span key={t} className="num">
                {p.counts[t]} {TIER_LOOK[t].short.toLowerCase()}
              </span>
            ))}
            {p.counts.needs_review ? <span className="num font-medium text-tier-pending">{p.counts.needs_review} need a person</span> : null}
            <span className="ml-auto">{formatWhen(p.updated_at)}</span>
          </span>
        </a>
      </li>
    ))}
  </ul>
);

export default RecentProjects;
