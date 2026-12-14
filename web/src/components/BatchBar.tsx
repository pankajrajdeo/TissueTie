import { X } from 'lucide-react';

import type { ExportKind } from '../api/types';
import { plural } from '../utils/format';

export const KIND_LABEL: Record<ExportKind, string> = {
  transforms: 'TissueTie record (JSON)',
  explorer_csv: 'Xenium Explorer alignment (CSV)',
  space_ranger_json: 'Space Ranger or Loupe alignment (JSON)',
  summary: 'Summary table'
};

interface Props {
  count: number;
  kinds: ExportKind[];
  busy: boolean;
  onExport: () => void;
  onPropose: () => void;
  onClear: () => void;
  note?: string | null;
}

const BatchBar = ({ count, kinds, busy, onExport, onPropose, onClear, note }: Props) => (
  <div
    role="region"
    aria-label="Actions for the selected sections"
    className="sticky bottom-3 z-10 mx-auto flex w-full max-w-3xl flex-wrap items-center gap-2 rounded-lg border border-strong bg-surface px-3 py-2 shadow-float"
  >
    <span className="num mr-auto text-sm font-medium">
      {plural(count, 'section')} selected
      {note ? <span className="block text-xs font-normal text-muted">{note}</span> : null}
    </span>
    <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={onExport}>
            Export
      <span className="hidden font-normal sm:inline">
        ({kinds.map((k) => KIND_LABEL[k].split(' (')[0]).join(', ') || 'nothing chosen'})
      </span>
    </button>
    <button type="button" className="btn btn-sm" disabled={busy} onClick={onPropose}>
      Propose again
    </button>
    <button type="button" className="btn btn-quiet btn-sm" onClick={onClear} aria-label="Clear the selection">
      <X className="size-4" aria-hidden />
    </button>
  </div>
);

export default BatchBar;
