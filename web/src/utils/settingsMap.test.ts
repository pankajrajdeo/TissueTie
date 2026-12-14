import { describe, expect, it } from 'vitest';

import {
  FALLBACK,
  actionForKey,
  changedKeys,
  displayOf,
  nudgeStepOf,
  overlayOf,
  resolveTheme,
  shortcutsOf,
  withFallback
} from './settingsMap';

describe('settings map to the keys of the configuration file', () => {
  it('reads display options from their dotted keys', () => {
    expect(
      displayOf({ 'display.length_unit': 'mm', 'display.number_format': 'plain' })
    ).toEqual({ lengthUnit: 'mm', numberFormat: 'plain' });
  });

  it('falls back to the defaults for a missing or invalid value', () => {
    expect(displayOf({})).toEqual({ lengthUnit: 'um', numberFormat: 'locale' });
    expect(displayOf({ 'display.length_unit': 'inch' })).toMatchObject({ lengthUnit: 'um' });
    expect(overlayOf({ 'overlay.colour': 'purple' }).colour).toBe('yellow');
    expect(nudgeStepOf({ 'review.nudge_step_um': 7 })).toBe(5);
  });

  it('clamps overlay values to what the screen can show', () => {
    const o = overlayOf({ 'overlay.opacity': 4, 'overlay.point_scale': 0, 'overlay.outline': false });
    expect(o.opacity).toBe(1);
    expect(o.pointScale).toBe(0.25);
    expect(o.outline).toBe(false);
  });

  it('lists no key the server does not have', () => {
    expect(Object.keys(FALLBACK)).not.toContain('display.decimals');
    expect(Object.keys(FALLBACK)).not.toContain('methods.proposers');
  });

  it('merges server values over the built-in defaults', () => {
    const merged = withFallback({ 'limits.tissue_um': 20 });
    expect(merged['limits.tissue_um']).toBe(20);
    expect(merged['limits.nucleus_um']).toBe(FALLBACK['limits.nucleus_um']);
  });

  it('resolves the theme choice against the system', () => {
    expect(resolveTheme('system', true)).toBe('dark');
    expect(resolveTheme('light', true)).toBe('light');
  });

  it('finds the action a key is bound to, ignoring case, using the user’s bindings', () => {
    const map = shortcutsOf({ 'shortcuts.accept': 'g' });
    expect(actionForKey(map, 'G')).toBe('accept');
    expect(actionForKey(map, 'a')).toBeNull();
    expect(actionForKey(map, '?')).toBe('help');
  });

  it('lists only the keys a person changed', () => {
    expect(
      changedKeys(
        { 'a.b': 1, 'c.d': ['x', 'y'], 'e.f': true },
        { 'a.b': 1, 'c.d': ['y', 'x'], 'e.f': true }
      )
    ).toEqual({ 'c.d': ['y', 'x'] });
  });
});
