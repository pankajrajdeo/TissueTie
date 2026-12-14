import { useState } from 'react';

import { exportFiles } from '../api/endpoints';
import type { ExportKind, SectionDetail } from '../api/types';
import { useCapabilities } from '../hooks/useCapabilities';
import { saveBlob } from '../utils/download';
import { pairingGate } from '../utils/exportGate';
import { plainMessage } from '../utils/sentences';
import { KIND_LABEL } from './BatchBar';
import Notice from './ui/Notice';
import Panel from './ui/Panel';

const PAIRING: ExportKind[] = ['transforms', 'explorer_csv', 'space_ranger_json'];

const SectionExport = ({ detail }: { detail: SectionDetail }) => {
  const caps = useCapabilities();
  const [busy, setBusy] = useState<ExportKind | null>(null);
  const [message, setMessage] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);
  const kinds = PAIRING.filter(
    (k) => (caps.export_kinds ?? []).includes(k) && (k !== 'explorer_csv' || detail.unit === 'cell')
  );
  if (!kinds.length) return null;
  const gate = pairingGate(detail);

  const run = async (kind: ExportKind) => {
    setBusy(kind);
    setMessage(null);
    try {
      const file = await exportFiles(detail.project, kind, undefined, [{ section: detail.section, layer: detail.layer }]);
      saveBlob(file.blob, file.name);
      setMessage({ tone: 'info', text: `Saved ${file.name} to your downloads.` });
    } catch (e) {
      setMessage({ tone: 'error', text: plainMessage((e as Error).message) });
    } finally {
      setBusy(null);
    }
  };

  return (
    <Panel id="pairing" title="Export for pairing">
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        {kinds.map((k) => (
          <button key={k} type="button" className="btn btn-sm" disabled={!gate.allowed || busy !== null} onClick={() => void run(k)}>
            {KIND_LABEL[k]}
          </button>
        ))}
      </div>
      {!gate.allowed ? (
        <p className="m-0 text-xs text-foreground">
          <strong className="font-medium">Not exported: </strong>
          {gate.reason}
        </p>
      ) : gate.note ? (
        <p className="m-0 text-xs text-muted">{gate.note}</p>
      ) : (
        <p className="m-0 text-xs text-muted">Writes this section's placement for the program that will pair it with its image.</p>
      )}
      {message ? <Notice tone={message.tone}>{message.text}</Notice> : null}
    </div>
    </Panel>
  );
};

export default SectionExport;
