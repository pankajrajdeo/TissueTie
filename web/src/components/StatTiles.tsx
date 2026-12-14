import type { Display } from '../utils/format';
import { formatCount, formatLength } from '../utils/format';
import type { Report } from '../utils/report';

const Stat = ({ label, value, note }: { label: string; value: string; note?: string }) => (
  <div className="px-3 py-2">
    <dt className="text-xs text-muted">{label}</dt>
    <dd className="num m-0 text-lg font-semibold leading-tight">{value}</dd>
    <dd className="m-0 text-xs text-muted">{note ?? '\u00a0'}</dd>
  </div>
);

const StatTiles = ({ report, display }: { report: Report; display: Display }) => (
  <dl className="m-0 grid grid-cols-2 divide-border overflow-hidden rounded-lg border border-border bg-surface md:grid-cols-5 md:divide-x">
    <Stat label="Sections" value={formatCount(report.counts.total, display)} />
    <Stat
      label="Need a person"
      value={formatCount(report.counts.needsPerson, display)}
      note={report.counts.needsPerson ? 'listed below' : 'none'}
    />
    <Stat label="Median error" value={formatLength(report.median, display, 'none')} note={`${report.measured} measured`} />
    <Stat label="90th percentile" value={formatLength(report.p90, display, 'none')} note="across sections" />
    <Stat
      label="Largest error"
      value={formatLength(report.max, display, 'none')}
      note={report.unmeasured ? `${report.unmeasured} not measured` : undefined}
    />
  </dl>
);

export default StatTiles;
