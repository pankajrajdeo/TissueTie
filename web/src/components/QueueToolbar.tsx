import { Search } from 'lucide-react';

import type { ReasonCode } from '../api/types';
import { REASON_ORDER, type QueueCounts, type QueueFilter, type SortKey, type StatusFilter } from '../utils/queue';
import { REASON_SHORT } from '../utils/tiers';
import Segmented from './ui/Segmented';

interface Props {
  filter: QueueFilter;
  counts: QueueCounts;
  groups: string[];
  reasons: Partial<Record<ReasonCode, number>>;
  sort: SortKey;
  onSort: (next: SortKey) => void;
  onChange: (next: QueueFilter) => void;
}

const QueueToolbar = ({ filter, counts, groups, reasons, sort, onSort, onChange }: Props) => (
  <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
    <Segmented<StatusFilter>
      label="Which sections to list"
      value={filter.status}
      onChange={(status) => onChange({ ...filter, status })}
      options={[
        { value: 'needs', label: 'Needs a person', count: counts.needsPerson },
        { value: 'done', label: 'Done', count: counts.total - counts.needsPerson },
        { value: 'all', label: 'All', count: counts.total }
      ]}
    />
    <label className="relative min-w-[12rem] flex-1 sm:max-w-xs">
      <span className="sr-only">Search sections</span>
      <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-subtle" aria-hidden />
      <input
        type="search"
        className="field-input w-full pl-8"
        placeholder="Search section, donor or set"
        value={filter.text}
        onChange={(e) => onChange({ ...filter, text: e.target.value })}
      />
    </label>
    <label className="flex items-center gap-2 text-xs text-muted">
      Reason
      <select
        className="field-input py-1"
        aria-label="Filter by reason"
        value={filter.reason}
        onChange={(e) => onChange({ ...filter, status: 'all', reason: e.target.value as QueueFilter['reason'] })}
      >
        <option value="">Any reason</option>
        {REASON_ORDER.filter((code) => reasons[code]).map((code) => (
          <option key={code} value={code}>
            {REASON_SHORT[code]} ({reasons[code]})
          </option>
        ))}
      </select>
    </label>
    <label className="flex items-center gap-2 text-xs text-muted">
      Sort by
      <select className="field-input py-1" aria-label="Sort the list" value={sort} onChange={(e) => onSort(e.target.value as SortKey)}>
        <option value="need">Needs a person first</option>
        <option value="tier">Tier, worst first</option>
        <option value="reason">Reason, most serious first</option>
        <option value="name">Section name</option>
      </select>
    </label>
    {groups.length > 1 ? (
      <label className="flex items-center gap-2 text-xs text-muted">
        Set
        <select
          className="field-input py-1"
          value={filter.group}
          onChange={(e) => onChange({ ...filter, group: e.target.value })}
        >
          <option value="">All sets</option>
          {groups.map((g) => (
            <option key={g} value={g}>
              {g}
            </option>
          ))}
        </select>
      </label>
    ) : null}
  </div>
);

export default QueueToolbar;
