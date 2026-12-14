import { useId } from 'react';

import { cn } from './cn';

interface Option<T extends string> {
  value: T;
  label: string;
  count?: number;
  disabled?: boolean;
}

interface Props<T extends string> {
  label: string;
  value: T;
  options: Option<T>[];
  onChange: (value: T) => void;
  className?: string;
}

const Segmented = <T extends string>({ label, value, options, onChange, className }: Props<T>) => {
  const name = useId();
  return (
    <fieldset className={cn('m-0 min-w-0 border-0 p-0', className)}>
      <legend className="sr-only">{label}</legend>
      <div className="inline-flex max-w-full flex-wrap rounded-md border border-strong bg-sunken p-0.5">
        {options.map((o) => (
          <label
            key={o.value}
            className={cn(
              'relative cursor-pointer rounded px-3 py-1 text-xs font-medium transition-colors has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent',
              value === o.value
                ? 'bg-surface text-foreground ring-1 ring-border-strong'
                : 'text-muted hover:text-foreground',
              o.disabled && 'cursor-not-allowed opacity-50'
            )}
          >
            <input
              type="radio"
              name={name}
              className="sr-only"
              checked={value === o.value}
              disabled={o.disabled}
              onChange={() => onChange(o.value)}
            />
            {o.label}
            {o.count !== undefined ? (
              <span className="num ml-1.5 text-subtle">{o.count}</span>
            ) : null}
          </label>
        ))}
      </div>
    </fieldset>
  );
};

export default Segmented;
