import { useEffect, useRef } from 'react';

import { type ShortcutAction, actionForKey } from '../utils/settingsMap';

export interface Handlers {
  actions: Partial<Record<ShortcutAction, () => void>>;
  nudge?: (dx: number, dy: number, big: boolean) => void;
}

const typing = (target: EventTarget | null) => {
  const el = target as HTMLElement | null;
  if (!el) return false;
  return (
    el.isContentEditable ||
    ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName) ||
    !!el.closest?.('dialog[open]')
  );
};

export const useShortcuts = (
  map: Record<ShortcutAction, string>,
  handlers: Handlers,
  enabled = true
) => {
  const ref = useRef({ map, handlers });
  ref.current = { map, handlers };
  useEffect(() => {
    if (!enabled) return;
    const on = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (typing(event.target)) return;
      const { map: current, handlers: h } = ref.current;
      const arrows: Record<string, [number, number]> = {
        ArrowLeft: [-1, 0],
        ArrowRight: [1, 0],
        ArrowUp: [0, -1],
        ArrowDown: [0, 1]
      };
      if (arrows[event.key] && h.nudge) {
        event.preventDefault();
        h.nudge(arrows[event.key][0], arrows[event.key][1], event.shiftKey);
        return;
      }
      const action = actionForKey(current, event.key);
      const run = action ? h.actions[action] : undefined;
      if (run) {
        event.preventDefault();
        run();
      }
    };
    window.addEventListener('keydown', on);
    return () => window.removeEventListener('keydown', on);
  }, [enabled]);
};
