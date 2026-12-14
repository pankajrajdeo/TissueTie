import { AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react';

import type { Detection } from '../api/types';
import { PLATFORM_LABEL } from '../utils/platform';

interface Props {
  detection: Detection | null;
  loading: boolean;
  error: string | null;
}

const DetectionCard = ({ detection, loading, error }: Props) => {
  if (error)
    return (
      <p role="alert" className="m-0 text-sm text-danger">
        Could not read these files. {error}
      </p>
    );
  if (!detection)
    return (
      <p className="m-0 text-sm text-muted">
        {loading ? 'Reading the files…' : 'Give the files and TissueTie reads what kind of data they are. You are never asked for the platform.'}
      </p>
    );
  return (
    <div className="flex flex-col gap-3 rounded-md border border-border bg-sunken p-3" aria-live="polite">
      <div className="flex flex-wrap items-center gap-2">
        {detection.ready ? (
          <CheckCircle2 className="size-5 text-tier-cell" aria-hidden />
        ) : (
          <AlertTriangle className="size-5 text-tier-pending" aria-hidden />
        )}
        <span className="text-sm">
          Detected: <strong className="font-semibold">{PLATFORM_LABEL[detection.platform]}</strong>
        </span>
        {loading ? <Loader2 className="size-4 animate-spin text-muted motion-reduce:animate-none" aria-label="Checking" /> : null}
        {detection.tissue_um_per_px ? (
          <span className="num ml-auto text-xs text-muted">
            Image scale {detection.tissue_um_per_px.value} µm per pixel ({detection.tissue_um_per_px.source})
          </span>
        ) : null}
      </div>
      <ul className="m-0 flex list-none flex-col gap-1 p-0 text-xs">
        {detection.files.map((f) => (
          <li key={f.path} className="flex items-start gap-2">
            {f.ok ? (
              <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-tier-cell" aria-label="Found" />
            ) : (
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-tier-pending" aria-label="Problem" />
            )}
            <span className="min-w-0">
              <span className="font-medium">{f.label}</span>
              <span className="ml-2 break-all font-mono text-muted">{f.path}</span>
              {f.note ? <span className="block text-muted">{f.note}</span> : null}
            </span>
          </li>
        ))}
      </ul>
      {detection.problems.length ? (
        <ul className="m-0 list-disc pl-5 text-sm text-foreground">
          {detection.problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
};

export default DetectionCard;
