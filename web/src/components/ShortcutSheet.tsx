import type { ShortcutAction } from '../utils/settingsMap';
import Dialog from './ui/Dialog';

const ROWS: { action?: ShortcutAction; keys?: string[]; label: string }[] = [
  { keys: ['←', '↑', '→', '↓'], label: 'Move the points by the chosen step (Shift: five times as far)' },
  { action: 'flip_x', label: 'Flip left-right' },
  { action: 'flip_y', label: 'Flip up-down' },
  { action: 'rotate_cw', label: 'Turn 90° to the right' },
  { action: 'rotate_ccw', label: 'Turn 90° to the left' },
  { action: 'landmarks', label: 'Pick landmark pairs' },
  { action: 'reset', label: 'Undo all changes' },
  { action: 'save', label: 'Save the correction' },
  { action: 'accept', label: 'Accept the section as it is' },
  { action: 'flag', label: 'Flag the section for a re-check' },
  { action: 'propose', label: 'Propose again' },
  { action: 'compare', label: 'Change how the section is compared' },
  { action: 'points', label: 'Show or hide the points' },
  { action: 'next', label: 'Next section in the list' },
  { action: 'previous', label: 'Previous section in the list' },
  { action: 'help', label: 'Show this list' }
];

const ShortcutSheet = ({
  open,
  map,
  onClose
}: {
  open: boolean;
  map: Record<ShortcutAction, string>;
  onClose: () => void;
}) => (
  <Dialog open={open} onClose={onClose} title="Keyboard shortcuts">
    <table className="w-full border-collapse text-sm">
      <caption className="sr-only">Keyboard shortcuts of the review screen</caption>
      <tbody>
        {ROWS.map((r) => (
          <tr key={r.label} className="border-b border-border last:border-b-0">
            <th scope="row" className="w-40 py-2 pr-4 text-left font-normal">
              <span className="flex flex-wrap gap-1">
                {(r.keys ?? [map[r.action!]]).map((k) => (
                  <span key={k} className="kbd">
                    {k.length === 1 ? k.toUpperCase() : k}
                  </span>
                ))}
              </span>
            </th>
            <td className="py-2 text-muted">{r.label}</td>
          </tr>
        ))}
      </tbody>
    </table>
    <p className="mb-0 mt-3 text-xs text-subtle">
      Letters can be changed in Settings. Shortcuts are off while you type in a box.
    </p>
  </Dialog>
);

export default ShortcutSheet;
