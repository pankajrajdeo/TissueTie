import { AlertTriangle, Check } from 'lucide-react';

import type { Quality } from '../api/types';
import { orientationNote, pixelSizeNote } from '../utils/quality';

const Row = ({ label, value, sentence, state, flag }: { label: string; value: string; sentence: string; state: 'doubt' | 'clear' | 'unknown'; flag: string }) => (
  <div className="flex flex-col gap-0.5">
    <dt className="flex items-center gap-1.5 text-xs text-muted">
      {label}
      {state === 'doubt' ? (
        <span className="inline-flex items-center gap-1 font-medium text-tier-pending">
          <AlertTriangle className="size-3.5" aria-hidden /> {flag}
        </span>
      ) : state === 'clear' ? (
        <span className="inline-flex items-center gap-1 font-medium text-tier-cell">
          <Check className="size-3.5" aria-hidden /> Clear
        </span>
      ) : null}
    </dt>
    <dd className="num m-0 text-sm font-medium">{value}</dd>
    <dd className="m-0 text-xs text-muted">{sentence}</dd>
  </div>
);

const PlacementChecks = ({ quality }: { quality: Quality }) => {
  const o = quality.orientation ? orientationNote(quality.orientation) : null;
  const p = quality.pixel_size ? pixelSizeNote(quality.pixel_size) : null;
  if (!o && !p) return null;
  return (
    <dl className="m-0 flex flex-col gap-3">
      {o ? (
        <Row
          label="Orientation chosen"
          value={`${o.name}${o.ratio ? ` · ratio ${o.ratio}` : ''}`}
          sentence={o.sentence}
          state={o.doubt ? 'doubt' : o.ratio === null ? 'unknown' : 'clear'}
          flag="Low ratio"
        />
      ) : null}
      {p ? (
        <Row
          label="Pixel size"
          value={`declared ${p.declared} · implied ${p.implied}`}
          sentence={p.sentence}
          state={p.disagree ? 'doubt' : p.differencePct === null ? 'unknown' : 'clear'}
          flag="Disagree"
        />
      ) : null}
    </dl>
  );
};

export default PlacementChecks;
