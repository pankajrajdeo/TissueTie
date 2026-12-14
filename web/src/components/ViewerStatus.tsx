import type { Unit } from '../api/types';
import { scaleBar } from '../utils/coords';
import { type Display, formatCount, formatLimit } from '../utils/format';
import { cn } from './ui/cn';
import type { PointColour } from '../utils/settingsMap';

const SWATCH: Record<PointColour, string> = {
  magenta: 'bg-[hsl(var(--pt-magenta))]',
  green: 'bg-[hsl(var(--pt-green))]',
  cyan: 'bg-[hsl(var(--pt-cyan))]',
  yellow: 'bg-[hsl(var(--pt-yellow))]',
  white: 'bg-[hsl(var(--pt-white))]',
  black: 'bg-[hsl(var(--pt-black))]'
};

const NAME: Record<Unit, string> = { spot: 'Spots', bin: 'Bins', cell: 'Cells' };

interface Props {
  unit: Unit;
  diameterUm: number;
  colour: PointColour;
  shown: number;
  total: number;
  scale: number;
  display: Display;
  labels: { a: string; b: string } | null;
  mode: string;
  thinned: boolean;
}

const ViewerStatus = ({ unit, diameterUm, colour, shown, total, scale, display, labels, mode, thinned }: Props) => {
  const bar = scaleBar(scale, 1, 110);
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-t border-border px-3 py-2 text-xs text-muted">
      <span className="flex items-center gap-1.5">
        <span aria-hidden className={cn('size-3 rounded-full border border-strong', SWATCH[colour])} />
        {NAME[unit]}
        {diameterUm > 0 ? `, ${formatLimit(diameterUm, display)} across` : ''}
        <span className="num text-subtle">
          ({formatCount(shown, display)}
          {thinned ? ` of ${formatCount(total, display)}, thinned for speed` : ''})
        </span>
      </span>
      {labels ? (
        <span>
          {mode === 'swipe' ? (
            <>
              Left: <strong className="font-medium text-foreground">{labels.a}</strong>
              {' · '}
              Right: <strong className="font-medium text-foreground">{labels.b}</strong>
            </>
          ) : (
            <>
              Squares alternate between <strong className="font-medium text-foreground">{labels.a}</strong> and{' '}
              <strong className="font-medium text-foreground">{labels.b}</strong>
            </>
          )}
        </span>
      ) : null}
      <span className="ml-auto flex items-center gap-2" aria-label={`Scale bar ${bar.label}`}>
        <span className="h-1.5 border-x-2 border-b-2 border-foreground" style={{ width: bar.px }} aria-hidden />
        <span className="num text-foreground">{bar.label}</span>
      </span>
    </div>
  );
};

export default ViewerStatus;
