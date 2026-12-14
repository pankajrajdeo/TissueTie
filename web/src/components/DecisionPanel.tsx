import { Flag, RefreshCw, Save } from 'lucide-react';

import type { SectionDetail } from '../api/types';
import type { Outcome } from '../hooks/useReview';
import { formatWhen } from '../utils/format';
import Notice from './ui/Notice';

interface Props {
  detail: SectionDetail;
  canSave: boolean;
  saveHint: string | null;
  busy: boolean;
  proposing: boolean;
  outcome: Outcome | null;
  keys: { save: string; accept: string; flag: string; propose: string };
  onSave: () => void;
  onAccept: () => void;
  onFlag: () => void;
  onPropose: () => void;
}

const Key = ({ k }: { k: string }) => <span className="kbd ml-1">{k.toUpperCase()}</span>;

const DecisionPanel = (p: Props) => {
  const { detail } = p;
  const done = detail.decision?.at
    ? `${detail.status === 'flagged' ? 'Flagged' : 'Accepted'} by ${detail.decision.by ?? 'someone'} on ${formatWhen(detail.decision.at)}.`
    : detail.status === 'verified'
      ? 'Verified by measurement; no person was needed.'
      : 'Not reviewed yet.';
  return (
    <div className="flex flex-col gap-3">
      <button type="button" className="btn btn-primary" disabled={!p.canSave || p.busy} onClick={p.onSave}>
        Save this correction <Key k={p.keys.save} />
      </button>
      {p.saveHint ? <p className="m-0 text-xs text-muted">{p.saveHint}</p> : null}
      <div className="grid grid-cols-2 gap-2">
        <button type="button" className="btn btn-sm" disabled={p.busy} onClick={p.onAccept}>
          Accept <Key k={p.keys.accept} />
        </button>
        <button type="button" className="btn btn-sm" disabled={p.busy} onClick={p.onFlag}>
          Flag <Key k={p.keys.flag} />
        </button>
      </div>
      <button type="button" className="btn btn-sm" disabled={p.busy || p.proposing} onClick={p.onPropose}>
        {p.proposing ? <RefreshCw className="size-4 animate-spin motion-reduce:animate-none" aria-hidden /> : null}
        {p.proposing ? 'Proposing again' : 'Propose again'} <Key k={p.keys.propose} />
      </button>
      <p className="m-0 text-xs text-muted">
        Save stores your correction and measures it; the tier follows the measurement. Accept says you looked and kept
        it; flag asks for a re-check. Neither changes the tier. Propose again re-runs the automatic step with your
        method settings.
      </p>
      <p className="m-0 border-t border-border pt-3 text-xs text-muted">
        {done}
        {detail.saved ? ` A correction by ${detail.saved.by} was saved on ${formatWhen(detail.saved.at)}.` : ''}
      </p>
      {p.outcome ? (
        <Notice tone="info">{p.outcome.message}</Notice>
      ) : null}
    </div>
  );
};

export default DecisionPanel;
