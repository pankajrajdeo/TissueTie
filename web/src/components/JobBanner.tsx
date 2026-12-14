import { Loader2 } from 'lucide-react';

import type { Job } from '../api/types';
import { isLive } from '../hooks/useJob';
import { plainMessage } from '../utils/sentences';
import Notice from './ui/Notice';
import Progress from './ui/Progress';

interface Props {
  job: Job;
  error: string | null;
  onCancel: () => void;
  onDismiss: () => void;
}

const JobBanner = ({ job, error, onCancel, onDismiss }: Props) => {
  const { progress } = job;
  if (isLive(job))
    return (
      <div className="card flex flex-col gap-2 px-4 py-3" role="status" aria-live="polite">
        <div className="flex items-center gap-2 text-sm">
          <Loader2 className="size-4 animate-spin text-accent motion-reduce:animate-none" aria-hidden />
          <span className="font-medium">
            {job.kind === 'align_new' ? 'Aligning your sections' : 'Proposing again'}
          </span>
          <span className="num ml-auto text-xs text-muted">
            {progress.total ? `${progress.done} of ${progress.total}` : 'starting'}
          </span>
          <button type="button" className="btn btn-sm" onClick={onCancel}>
            Cancel
          </button>
        </div>
        <Progress done={progress.done} total={progress.total} label="Progress of the alignment job" />
        <p className="m-0 text-xs text-muted">
          {progress.message ?? 'Waiting for the backend to start.'}
        </p>
        {error ? <p className="m-0 text-xs text-danger">{error}</p> : null}
      </div>
    );
  if (job.state === 'failed')
    return (
      <Notice
        tone="error"
        action={
          <button type="button" className="btn btn-sm" onClick={onDismiss}>
            Dismiss
          </button>
        }
      >
        {plainMessage(job.error)}
      </Notice>
    );
  return (
    <Notice
      tone="info"
      action={
        <button type="button" className="btn btn-sm" onClick={onDismiss}>
          Dismiss
        </button>
      }
    >
      {job.state === 'cancelled'
        ? 'The job was cancelled. Sections it had not reached keep their earlier alignment.'
        : 'Finished. The list below is up to date.'}
    </Notice>
  );
};

export default JobBanner;
