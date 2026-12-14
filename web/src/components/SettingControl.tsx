import type { SettingField, SettingValue } from '../api/types';
import Segmented from './ui/Segmented';

interface Props {
  field: SettingField;
  value: SettingValue;
  invalid: string | null;
  onChange: (v: SettingValue) => void;
  onReset?: () => void;
  custom?: boolean;
}

const SettingControl = ({ field, value, invalid, onChange, onReset, custom }: Props) => {
  const id = `s-${field.key}`;
  const invalidProps = invalid ? { 'aria-invalid': true, 'aria-describedby': `${id}-err` } : {};
  let control;
  switch (field.type) {
    case 'number':
    case 'integer':
      control = (
        <div className="flex items-center gap-2">
          <input
            id={id}
            type="number"
            className="field-input num w-28"
            min={field.min}
            max={field.max}
            step={field.type === 'integer' ? 1 : 'any'}
            value={Number.isFinite(value as number) ? (value as number) : ''}
            onChange={(e) => e.target.value !== '' && onChange(Number(e.target.value))}
            {...invalidProps}
          />
          {field.unit ? <span className="text-sm text-muted">{field.unit === 'um' ? 'µm' : field.unit}</span> : null}
        </div>
      );
      break;
    case 'boolean':
      control = (
        <label className="flex items-center gap-2 text-sm">
          <input id={id} type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
          {value ? 'On' : 'Off'}
        </label>
      );
      break;
    case 'choice': {
      const options = (field.choices ?? []).map((c) => ({ value: String(c), label: c === 'um' ? 'µm' : String(c).replace(/_/g, ' ') }));
      control =
        options.length <= 4 ? (
          <Segmented label={field.label} value={String(value)} options={options} onChange={(v) => onChange(typeof field.default === 'number' ? Number(v) : v)} />
        ) : (
          <select id={id} className="field-input" value={String(value)} onChange={(e) => onChange(typeof field.default === 'number' ? Number(e.target.value) : e.target.value)}>
            {options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        );
      break;
    }
  }
  return (
    <div className="grid gap-x-6 gap-y-1 border-b border-border py-3 last:border-b-0 md:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
      <div>
        <label htmlFor={field.type === 'choice' ? undefined : id} className="text-sm font-medium">
          {field.label}
        </label>
        <p className="m-0 mt-0.5 text-sm text-muted">{field.description}</p>
      </div>
      <div className="flex flex-col gap-1">
        {control}
        <p className="m-0 flex flex-wrap items-center gap-x-3 text-xs text-muted">
          <span>Default: {Array.isArray(field.default) ? field.default.join(', ') : String(field.default)}{field.unit ? ` ${field.unit === 'um' ? 'µm' : field.unit}` : ''}</span>
          {custom && onReset ? (
            <button type="button" className="btn btn-quiet btn-sm" onClick={onReset}>
              Reset to default
            </button>
          ) : null}
        </p>
        {invalid ? (
          <span id={`${id}-err`} role="alert" className="text-xs text-danger">
            {invalid}
          </span>
        ) : null}
      </div>
    </div>
  );
};

export default SettingControl;
