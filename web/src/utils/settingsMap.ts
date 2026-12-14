import type { Settings, SettingValue } from '../api/types';
import type { Display } from './format';

export const FALLBACK: Settings = {
  'limits.nucleus_um': 3,
  'limits.tissue_um': 28,
  'limits.region_um': 100,
  'methods.components': ['elastix'],
  'overlay.point_scale': 1,
  'overlay.opacity': 0.8,
  'overlay.colour': 'yellow',
  'overlay.outline': true,
  'overlay.compare': 'overlay',
  'overlay.checker_um': 160,
  'review.nudge_step_um': 5,
  'display.length_unit': 'um',
  'display.number_format': 'locale',
  'display.theme': 'system',
  'display.density': 'comfortable',
  'export.kinds': ['transforms', 'summary'],
  'export.table_format': 'tsv',
  'export.figure_format': 'svg',
  'shortcuts.next': 'j',
  'shortcuts.previous': 'k',
  'shortcuts.accept': 'a',
  'shortcuts.flag': 'f',
  'shortcuts.save': 's',
  'shortcuts.reset': 'r',
  'shortcuts.propose': 'p',
  'shortcuts.flip_x': 'x',
  'shortcuts.flip_y': 'y',
  'shortcuts.rotate_cw': 'e',
  'shortcuts.rotate_ccw': 'q',
  'shortcuts.compare': 'c',
  'shortcuts.points': 'v',
  'shortcuts.landmarks': 'l',
  'shortcuts.help': '?'
};

export const withFallback = (values: Settings | null | undefined): Settings => ({
  ...FALLBACK,
  ...(values ?? {})
});

const num = (v: SettingValue | undefined, fallback: number) =>
  typeof v === 'number' && Number.isFinite(v) ? v : fallback;
const text = <T extends string>(
  v: SettingValue | undefined,
  allowed: readonly T[],
  fallback: T
): T => (allowed.includes(v as T) ? (v as T) : fallback);

export const displayOf = (values: Settings): Display => ({
  lengthUnit: text(values['display.length_unit'], ['um', 'mm'], 'um'),
  numberFormat: text(values['display.number_format'], ['locale', 'plain'], 'locale')
});

export const POINT_COLOURS = [
  'magenta',
  'green',
  'cyan',
  'yellow',
  'white',
  'black'
] as const;
export type PointColour = (typeof POINT_COLOURS)[number];
export type CompareMode = 'overlay' | 'checkerboard' | 'swipe';

export interface OverlayDefaults {
  pointScale: number;
  opacity: number;
  colour: PointColour;
  outline: boolean;
  compare: CompareMode;
  checkerUm: number;
}

export const overlayOf = (values: Settings): OverlayDefaults => ({
  pointScale: Math.min(3, Math.max(0.25, num(values['overlay.point_scale'], 1))),
  opacity: Math.min(1, Math.max(0.1, num(values['overlay.opacity'], 0.8))),
  colour: text(values['overlay.colour'], POINT_COLOURS, 'yellow'),
  outline: values['overlay.outline'] !== false,
  compare: text(
    values['overlay.compare'],
    ['overlay', 'checkerboard', 'swipe'] as const,
    'overlay'
  ),
  checkerUm: Math.max(10, num(values['overlay.checker_um'], 160))
});

export const nudgeStepOf = (values: Settings): number => {
  const step = num(values['review.nudge_step_um'], 5);
  return [1, 5, 20, 50].includes(step) ? step : 5;
};

export type ThemeChoice = 'system' | 'light' | 'dark';
export type Density = 'comfortable' | 'compact';

export const themeOf = (values: Settings): ThemeChoice =>
  text(values['display.theme'], ['system', 'light', 'dark'] as const, 'system');
export const densityOf = (values: Settings): Density =>
  text(values['display.density'], ['comfortable', 'compact'] as const, 'comfortable');

export const resolveTheme = (
  choice: ThemeChoice,
  systemDark: boolean
): 'light' | 'dark' =>
  choice === 'system' ? (systemDark ? 'dark' : 'light') : choice;

export const SHORTCUT_ACTIONS = [
  'next',
  'previous',
  'accept',
  'flag',
  'save',
  'reset',
  'propose',
  'flip_x',
  'flip_y',
  'rotate_cw',
  'rotate_ccw',
  'compare',
  'points',
  'landmarks',
  'help'
] as const;
export type ShortcutAction = (typeof SHORTCUT_ACTIONS)[number];

export const shortcutsOf = (values: Settings): Record<ShortcutAction, string> => {
  const out = {} as Record<ShortcutAction, string>;
  for (const action of SHORTCUT_ACTIONS) {
    const v = values[`shortcuts.${action}`];
    out[action] =
      typeof v === 'string' && v.length ? v : (FALLBACK[`shortcuts.${action}`] as string);
  }
  return out;
};

export const actionForKey = (
  map: Record<ShortcutAction, string>,
  key: string
): ShortcutAction | null => {
  const wanted = key.length === 1 ? key.toLowerCase() : key;
  for (const action of SHORTCUT_ACTIONS)
    if (map[action].toLowerCase() === wanted.toLowerCase()) return action;
  return null;
};

export const changedKeys = (
  before: Settings,
  after: Settings
): Settings => {
  const out: Settings = {};
  for (const key of Object.keys(after))
    if (JSON.stringify(before[key]) !== JSON.stringify(after[key]))
      out[key] = after[key];
  return out;
};
