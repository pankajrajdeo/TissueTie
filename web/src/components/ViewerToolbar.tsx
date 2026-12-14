import { Eye, EyeOff, Maximize, ZoomIn, ZoomOut } from 'lucide-react';

import { type Against } from '../utils/sides';
import type { CompareMode } from '../utils/settingsMap';
import Segmented from './ui/Segmented';

const AGAINST_LABEL: Record<Against, string> = {
  reference: 'The reference image',
  saved: 'The saved alignment',
  start: 'Where it started'
};

interface Props {
  mode: CompareMode;
  against: Against;
  options: Against[];
  showPoints: boolean;
  appearanceOpen: boolean;
  shortcutPoints: string;
  onMode: (m: CompareMode) => void;
  onAgainst: (a: Against) => void;
  onPoints: () => void;
  onAppearance: () => void;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onFit: () => void;
}

const ViewerToolbar = (p: Props) => (
  <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
    <Segmented<CompareMode>
      label="How to look at the section"
      value={p.mode}
      onChange={p.onMode}
      options={[
        { value: 'overlay', label: 'Overlay' },
        { value: 'checkerboard', label: 'Checkerboard' },
        { value: 'swipe', label: 'Swipe' }
      ]}
    />
    {p.mode !== 'overlay' ? (
      <label className="flex items-center gap-2 text-xs text-muted">
        Compare with
        <select
          className="field-input py-1 text-foreground"
          value={p.against}
          onChange={(e) => p.onAgainst(e.target.value as Against)}
        >
          {p.options.map((o) => (
            <option key={o} value={o}>
              {AGAINST_LABEL[o]}
            </option>
          ))}
        </select>
      </label>
    ) : null}
    <div className="ml-auto flex items-center gap-1">
      <button
        type="button"
        className="btn btn-sm"
        aria-pressed={p.showPoints}
        onClick={p.onPoints}
        title={`Show or hide the points (${p.shortcutPoints})`}
      >
        {p.showPoints ? <Eye className="size-4" aria-hidden /> : <EyeOff className="size-4" aria-hidden />}
        Points
      </button>
      <button
        type="button"
        className="btn btn-sm"
        aria-expanded={p.appearanceOpen}
        aria-controls="appearance"
        onClick={p.onAppearance}
      >
        Appearance
      </button>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden />
      <button type="button" className="btn btn-sm btn-quiet" onClick={p.onZoomOut} aria-label="Zoom out">
        <ZoomOut className="size-4" />
      </button>
      <button type="button" className="btn btn-sm btn-quiet" onClick={p.onZoomIn} aria-label="Zoom in">
        <ZoomIn className="size-4" />
      </button>
      <button type="button" className="btn btn-sm btn-quiet" onClick={p.onFit} aria-label="Fit the whole section">
        <Maximize className="size-4" />
      </button>
    </div>
  </div>
);

export default ViewerToolbar;
