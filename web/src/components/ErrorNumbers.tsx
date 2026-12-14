import type { Quality } from '../api/types';
import { type Display } from '../utils/format';
import { errorNumbers } from '../utils/quality';

interface Props {
  quality: Quality;
  display: Display;
  mode: 'headline' | 'detail';
}

const ErrorNumbers = ({ quality, display, mode }: Props) => {
  const numbers = errorNumbers(quality, display);
  if (mode === 'headline') {
    const n = numbers.find((x) => x.decides);
    if (!n) return null;
    return (
      <dl className="m-0 flex flex-col gap-0.5">
        <dt className="text-xs text-muted">{n.label} · decides the tier</dt>
        <dd className="num m-0 text-sm font-semibold">{n.value}</dd>
        {n.short ? <dd className="num m-0 text-xs text-muted">{n.short}</dd> : null}
      </dl>
    );
  }
  if (!numbers.length) return null;
  return (
    <dl className="m-0 flex flex-col gap-3">
      {numbers.map((n) => (
        <div key={n.key} className="flex flex-col gap-0.5">
          <dt className="text-xs text-muted">{n.label}</dt>
          {n.decides ? null : <dd className="num m-0 text-sm font-semibold">{n.value}</dd>}
          <dd className="m-0 text-xs text-muted">{n.what}</dd>
        </div>
      ))}
    </dl>
  );
};

export default ErrorNumbers;
