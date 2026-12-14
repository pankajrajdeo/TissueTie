import { useRef, useState } from 'react';

import { importTransform } from '../api/endpoints';
import type { ImportFormat } from '../api/types';
import { useCapabilities } from '../hooks/useCapabilities';
import { plainMessage } from '../utils/sentences';
import Notice from './ui/Notice';

export const IMPORT_LABEL: Record<string, { label: string; accept: string }> = {
  explorer_csv: { label: 'Xenium Explorer alignment (CSV)', accept: '.csv,text/csv' },
  space_ranger_json: { label: 'Space Ranger or Loupe alignment (JSON)', accept: '.json,application/json' },
  tissuetie_record: { label: 'TissueTie record (JSON)', accept: '.json,application/json' }
};

interface Props {
  project: string;
  section: string;
  layer: string;
  disabled: boolean;
  onMatrix: (matrix: number[][]) => boolean;
}

const ImportControl = ({ project, section, layer, disabled, onMatrix }: Props) => {
  const caps = useCapabilities();
  const formats = (caps.import_formats ?? []).filter((f) => f in IMPORT_LABEL);
  const [format, setFormat] = useState<string>(formats[0] ?? '');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  if (!formats.length) return null;
  const chosen = formats.includes(format) ? format : formats[0];

  const read = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setNote(null);
    try {
      const result = await importTransform(project, section, layer, chosen as ImportFormat, await file.text());
      const ok = onMatrix(result.matrix);
      setNote(
        ok
          ? { tone: 'info', text: `${file.name} was read as a starting placement. Its measurement is shown above; it is only saved if you press Save.` }
          : { tone: 'error', text: `${section}: ${file.name} could not be applied because this section has no stored transform to start from.` }
      );
    } catch (e) {
      setNote({ tone: 'error', text: plainMessage((e as Error).message) });
    } finally {
      setBusy(false);
      if (input.current) input.current.value = '';
    }
  };

  return (
    <div className="flex flex-col gap-2">
      <h3 className="m-0 text-sm font-medium">Start from a file</h3>
      <p className="m-0 text-xs text-muted">
        Bring a placement made elsewhere. It is measured like any correction and never trusted: it earns a tier only by
        its error on unseen tissue.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {formats.length > 1 ? (
          <label className="flex items-center gap-2 text-xs text-muted">
            Format
            <select className="field-input py-1" value={chosen} onChange={(e) => setFormat(e.target.value)} disabled={disabled || busy}>
              {formats.map((f) => (
                <option key={f} value={f}>
                  {IMPORT_LABEL[f].label}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <span className="text-xs text-muted">{IMPORT_LABEL[chosen].label}</span>
        )}
        <button type="button" className="btn btn-sm" disabled={disabled || busy} onClick={() => input.current?.click()}>
          Choose file
        </button>
        <input ref={input} type="file" className="sr-only" tabIndex={-1} accept={IMPORT_LABEL[chosen].accept} onChange={(e) => void read(e.target.files?.[0])} aria-label={`Choose a ${IMPORT_LABEL[chosen].label} file`} />
      </div>
      {note ? <Notice tone={note.tone}>{note.text}</Notice> : null}
    </div>
  );
};

export default ImportControl;
