import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  FlipHorizontal2,
  FlipVertical2,
  RotateCcw,
  RotateCw,
  Undo2
} from 'lucide-react';

interface Props {
  step: number;
  steps: number[];
  disabled?: boolean;
  changed: boolean;
  shift: string;
  keys: { flip_x: string; flip_y: string; rotate_cw: string; rotate_ccw: string; reset: string };
  onStep: (um: number) => void;
  onNudge: (dx: number, dy: number) => void;
  onFlip: (axis: 'x' | 'y') => void;
  onRotate: (clockwise: boolean) => void;
  onReset: () => void;
}

const Key = ({ k }: { k: string }) => <span className="kbd ml-1">{k.toUpperCase()}</span>;

const TransformTools = (p: Props) => {
  const arrow = (label: string, Icon: typeof ArrowUp, dx: number, dy: number) => (
    <button
      type="button"
      className="btn size-10 p-0"
      disabled={p.disabled}
      aria-label={`Move the points ${label} by ${p.step} µm`}
      onClick={() => p.onNudge(dx * p.step, dy * p.step)}
    >
      <Icon className="size-4" />
    </button>
  );
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-end gap-4">
        <div className="grid grid-cols-3 gap-1" role="group" aria-label="Nudge the points">
          <span />
          {arrow('up', ArrowUp, 0, -1)}
          <span />
          {arrow('left', ArrowLeft, -1, 0)}
          <span className="flex items-center justify-center text-[10px] text-subtle">µm</span>
          {arrow('right', ArrowRight, 1, 0)}
          <span />
          {arrow('down', ArrowDown, 0, 1)}
          <span />
        </div>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">
          Step
          <select
            className="field-input py-1 text-foreground"
            value={p.step}
            onChange={(e) => p.onStep(Number(e.target.value))}
          >
            {p.steps.map((s) => (
              <option key={s} value={s}>
                {s} µm
              </option>
            ))}
          </select>
          <span className="text-xs font-normal text-subtle">Arrow keys move; Shift moves 5×.</span>
        </label>
      </div>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Flip and turn">
        <button type="button" className="btn btn-sm" disabled={p.disabled} onClick={() => p.onFlip('x')}>
          <FlipHorizontal2 className="size-4" aria-hidden /> Flip left-right
          <Key k={p.keys.flip_x} />
        </button>
        <button type="button" className="btn btn-sm" disabled={p.disabled} onClick={() => p.onFlip('y')}>
          <FlipVertical2 className="size-4" aria-hidden /> Flip up-down
          <Key k={p.keys.flip_y} />
        </button>
        <button type="button" className="btn btn-sm" disabled={p.disabled} onClick={() => p.onRotate(true)}>
          <RotateCw className="size-4" aria-hidden /> Turn 90° right
          <Key k={p.keys.rotate_cw} />
        </button>
        <button type="button" className="btn btn-sm" disabled={p.disabled} onClick={() => p.onRotate(false)}>
          <RotateCcw className="size-4" aria-hidden /> Turn 90° left
          <Key k={p.keys.rotate_ccw} />
        </button>
      </div>
      <div className="flex items-center justify-between gap-2 text-xs text-muted">
        <span>{p.changed ? `Moved by ${p.shift} so far` : 'No change yet'}</span>
        <button type="button" className="btn btn-quiet btn-sm" disabled={!p.changed} onClick={p.onReset}>
          <Undo2 className="size-4" aria-hidden /> Reset
          <Key k={p.keys.reset} />
        </button>
      </div>
    </div>
  );
};

export default TransformTools;
