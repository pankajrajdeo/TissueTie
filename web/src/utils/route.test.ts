import { describe, expect, it } from 'vitest';

import { buildHash, parseHash } from './route';

describe('hash routes', () => {
  it('round-trips every screen, including ids that need escaping', () => {
    const routes = [
      { screen: 'start' as const },
      { screen: 'queue' as const, project: 'lung public' },
      { screen: 'report' as const, project: 'p' },
      { screen: 'settings' as const, project: null },
      { screen: 'settings' as const, project: 'p' },
      { screen: 'review' as const, project: 'p', section: 'WSA/Lng 1', layer: 'visium spots' }
    ];
    for (const r of routes) expect(parseHash(buildHash(r))).toEqual(r);
  });

  it('opens the start screen for an empty or unknown hash', () => {
    expect(parseHash('')).toEqual({ screen: 'start' });
    expect(parseHash('#/nonsense')).toEqual({ screen: 'start' });
  });

  it('opens the queue for a bare project path', () => {
    expect(parseHash('#/p/abc')).toEqual({ screen: 'queue', project: 'abc' });
  });
});
