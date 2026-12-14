import { Crosshair, Trash2 } from 'lucide-react';

import type { Landmark } from '../utils/landmarks';
import { type Display, formatLength } from '../utils/format';

interface Props {
  picking: boolean;
  waiting: boolean;
  marks: Landmark[];
  residuals: number[];
  canFit: boolean;
  disabled: boolean;
  disabledReason?: string | null;
  display: Display;
  shortcut: string;
  onToggle: () => void;
  onRemove: (id: number) => void;
  onFit: () => void;
}

const LandmarkPanel = (p: Props) => (
  <div className="flex flex-col gap-3">
    {p.disabledReason ? <p className="m-0 text-xs text-muted">{p.disabledReason}</p> : null}
    <button
      type="button"
      className={`btn btn-sm ${p.picking ? 'btn-primary' : ''}`}
      aria-pressed={p.picking}
      disabled={p.disabled || Boolean(p.disabledReason)}
      onClick={p.onToggle}
    >
      <Crosshair className="size-4" aria-hidden />
      {p.picking ? 'Picking: click the image' : 'Pick landmark pairs'}
      <span className="kbd ml-1">{p.shortcut.toUpperCase()}</span>
    </button>
    {p.picking ? (
      <p className="m-0 text-xs text-muted" aria-live="polite">
        {p.waiting
          ? 'Now click the point that belongs to it.'
          : 'Click a recognisable spot in the tissue image, then the molecular point that belongs to it.'}{' '}
        Three pairs are enough for a fit.
      </p>
    ) : null}
    {p.marks.length ? (
      <ol className="m-0 flex list-none flex-col divide-y divide-border rounded-md border border-border p-0 text-sm">
        {p.marks.map((m, i) => (
          <li key={m.id} className="flex items-center gap-2 px-3 py-1">
            <span className="w-14 font-mono text-xs">
              H{i + 1} / C{i + 1}
            </span>
            <span className="num flex-1 text-xs text-muted">
              {p.residuals[i] !== undefined ? `${formatLength(p.residuals[i], p.display)} apart` : ''}
            </span>
            <button
              type="button"
              className="btn btn-quiet btn-sm size-8 p-0"
              aria-label={`Remove pair ${i + 1}`}
              onClick={() => p.onRemove(m.id)}
            >
              <Trash2 className="size-4" />
            </button>
          </li>
        ))}
      </ol>
    ) : null}
    <button type="button" className="btn btn-sm" disabled={!p.canFit} onClick={p.onFit}>
      Fit to {p.marks.length} {p.marks.length === 1 ? 'pair' : 'pairs'}
    </button>
  </div>
);

export default LandmarkPanel;
