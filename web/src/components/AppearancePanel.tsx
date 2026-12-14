import { POINT_COLOURS, type OverlayDefaults, type PointColour } from '../utils/settingsMap';
import { cn } from './ui/cn';

export type Appearance = Pick<OverlayDefaults, 'pointScale' | 'opacity' | 'colour' | 'outline'>;

const SWATCH: Record<PointColour, string> = {
  magenta: 'bg-[hsl(var(--pt-magenta))]',
  green: 'bg-[hsl(var(--pt-green))]',
  cyan: 'bg-[hsl(var(--pt-cyan))]',
  yellow: 'bg-[hsl(var(--pt-yellow))]',
  white: 'bg-[hsl(var(--pt-white))]',
  black: 'bg-[hsl(var(--pt-black))]'
};

interface Props {
  value: Appearance;
  unitWord: string;
  onChange: (next: Appearance) => void;
  onReset: () => void;
}

const AppearancePanel = ({ value, unitWord, onChange, onReset }: Props) => (
  <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      <span className="flex justify-between">
        Size of the {unitWord}
        <span className="num text-foreground">{value.pointScale.toFixed(2)}× true size</span>
      </span>
      <input
        type="range"
        min={0.25}
        max={3}
        step={0.05}
        value={value.pointScale}
        onChange={(e) => onChange({ ...value, pointScale: Number(e.target.value) })}
        className="accent-[hsl(var(--accent))]"
      />
    </label>
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      <span className="flex justify-between">
        Opacity
        <span className="num text-foreground">{Math.round(value.opacity * 100)}%</span>
      </span>
      <input
        type="range"
        min={0.1}
        max={1}
        step={0.05}
        value={value.opacity}
        onChange={(e) => onChange({ ...value, opacity: Number(e.target.value) })}
        className="accent-[hsl(var(--accent))]"
      />
    </label>
    <fieldset className="m-0 border-0 p-0">
      <legend className="mb-1 text-xs font-medium text-muted">Colour</legend>
      <div className="flex flex-wrap gap-2">
        {POINT_COLOURS.map((c) => (
          <label key={c} className="relative cursor-pointer">
            <input
              type="radio"
              name="point-colour"
              className="peer sr-only"
              checked={value.colour === c}
              onChange={() => onChange({ ...value, colour: c })}
            />
            <span
              className={cn(
                'block size-7 rounded-full border border-strong peer-checked:ring-2 peer-checked:ring-accent peer-checked:ring-offset-2 peer-checked:ring-offset-surface peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-accent',
                SWATCH[c]
              )}
              title={c}
            />
            <span className="sr-only">{c}</span>
          </label>
        ))}
      </div>
    </fieldset>
    <div className="flex items-end justify-between gap-3">
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={value.outline}
          onChange={(e) => onChange({ ...value, outline: e.target.checked })}
        />
        Light outline
      </label>
      <button type="button" className="btn btn-sm" onClick={onReset}>
        Back to my defaults
      </button>
    </div>
  </div>
);

export default AppearancePanel;
