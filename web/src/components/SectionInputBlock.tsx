import { useEffect } from 'react';

import type { SectionInput } from '../hooks/useDetection';
import { useDetection } from '../hooks/useDetection';
import DetectionCard from './DetectionCard';
import PathField from './PathField';

interface Props {
  index: number;
  total: number;
  value: SectionInput;
  onChange: (v: SectionInput) => void;
  onRemove: () => void;
  onDetected: (ready: boolean) => void;
}

const SectionInputBlock = ({ index, total, value, onChange, onRemove, onDetected }: Props) => {
  const { detection, loading, error } = useDetection(value);
  const ready = !!detection?.ready && !loading;
  useEffect(() => onDetected(ready), [ready]);
  return (
    <fieldset className="m-0 flex flex-col gap-3 rounded-lg border border-border p-4">
      <legend className="px-1 text-sm font-semibold">
        {total > 1 ? `Section ${index + 1}` : 'Section'}
      </legend>
      <PathField
        required
        label="Tissue image"
        allow="file"
        value={value.tissue_image}
        placeholder="/path/to/slide.tif"
        hint="The H&E or other stained image of the section."
        onChange={(tissue_image) => onChange({ ...value, tissue_image })}
      />
      <div className="flex flex-col gap-2">
        {value.molecular.map((m, i) => (
          <PathField
            key={i}
            required
            label={i === 0 ? 'Molecular files' : `Molecular file ${i + 1}`}
            allow="both"
            value={m}
            placeholder="/path/to/spaceranger/outs or xenium/outs"
            hint={i === 0 ? 'A Visium, Visium HD or Xenium output folder, or the files inside it.' : undefined}
            onChange={(v) => onChange({ ...value, molecular: value.molecular.map((x, j) => (j === i ? v : x)) })}
            onRemove={value.molecular.length > 1 ? () => onChange({ ...value, molecular: value.molecular.filter((_, j) => j !== i) }) : undefined}
            removeLabel={`Remove molecular file ${i + 1}`}
          />
        ))}
        <button
          type="button"
          className="btn btn-quiet btn-sm self-start"
          onClick={() => onChange({ ...value, molecular: [...value.molecular, ''] })}
        >
          Add another molecular file
        </button>
      </div>
      <details className="group">
        <summary className="cursor-pointer text-sm font-medium">Files you already have (optional)</summary>
        <div className="mt-3 flex flex-col gap-3">
          <PathField
            label="Reference image"
            allow="file"
            value={value.reference_image}
            hint="The picture the molecular platform used, for example the Space Ranger image. It lets TissueTie match the two images."
            onChange={(reference_image) => onChange({ ...value, reference_image })}
          />
          <PathField
            label="An alignment someone already made"
            allow="file"
            value={value.alignment_file}
            hint="A Loupe or Xenium Explorer alignment file. It is measured, not trusted."
            onChange={(alignment_file) => onChange({ ...value, alignment_file })}
          />
        </div>
      </details>
      <DetectionCard detection={detection} loading={loading} error={error} />
      {total > 1 ? (
        <button type="button" className="btn btn-quiet btn-sm self-start" onClick={onRemove}>
          Remove this section
        </button>
      ) : null}
    </fieldset>
  );
};

export default SectionInputBlock;
