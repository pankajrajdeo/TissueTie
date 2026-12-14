import { X } from 'lucide-react';
import { useId, useState } from 'react';

import FileBrowser from './FileBrowser';

interface Props {
  label: string;
  hint?: string;
  value: string;
  placeholder?: string;
  allow: 'file' | 'folder' | 'both';
  required?: boolean;
  onChange: (v: string) => void;
  onRemove?: () => void;
  removeLabel?: string;
}

const PathField = ({ label, hint, value, placeholder, allow, required, onChange, onRemove, removeLabel }: Props) => {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
        {required ? null : <span className="ml-1.5 text-xs font-normal text-subtle">optional</span>}
      </label>
      <div className="flex gap-2">
        <input
          id={id}
          className="field-input min-w-0 flex-1 font-mono text-xs"
          value={value}
          placeholder={placeholder}
          spellCheck={false}
          autoComplete="off"
          onChange={(e) => onChange(e.target.value)}
        />
        <button type="button" className="btn" onClick={() => setOpen(true)}>
          Browse
        </button>
        {onRemove ? (
          <button type="button" className="btn btn-quiet" onClick={onRemove} aria-label={removeLabel ?? 'Remove'}>
            <X className="size-4" />
          </button>
        ) : null}
      </div>
      {hint ? <p className="m-0 text-xs text-muted">{hint}</p> : null}
      <FileBrowser
        open={open}
        title={label}
        start={value}
        allow={allow}
        onClose={() => setOpen(false)}
        onPick={(p) => {
          onChange(p);
          setOpen(false);
        }}
      />
    </div>
  );
};

export default PathField;
