import { describe, expect, it } from 'vitest';

import { pairingGate, planExport } from './exportGate';
import { row } from './fixtures';

describe('export for pairing', () => {
  it('refuses a section that is Not usable yet and points to the reason instead of repeating it', () => {
    const r = row('S1', 'pending', 2800, { reasons: [{ code: 'pending', text: 'the passed share is 0.01 and the tissue level needs 0.90' }] });
    const gate = pairingGate(r);
    expect(gate.allowed).toBe(false);
    expect(gate.reason).toMatch(/no tier \(Not usable yet\)/);
    expect(gate.reason).not.toMatch(/passed share/);
  });

  it('never lets a footprint or scale conflict through as Region only, whatever the error says', () => {
    for (const code of ['footprint_conflict', 'scale_conflict'] as const) {
      const gate = pairingGate(row('a', 'region_level', 2, { reasons: [{ code, text: 'conflict' }] }));
      expect(gate.allowed).toBe(false);
    }
    expect(pairingGate(row('b', 'pending', 2, { reasons: [{ code: 'footprint_conflict', text: 'conflict' }] })).allowed).toBe(false);
    expect(pairingGate(row('c', 'region_level', 2, { reasons: [{ code: 'caution', text: 'a caution' }] })).allowed).toBe(true);
  });

  it('allows the other tiers and says what a Region only file looks like', () => {
    expect(pairingGate(row('a', 'nucleus_verified', 1)).allowed).toBe(true);
    expect(pairingGate(row('b', 'tissue_verified', 9)).note).toBeNull();
    const region = pairingGate(row('c', 'region_level', 60));
    expect(region.allowed).toBe(true);
    expect(region.note).toMatch(/__region_only/);
  });

  it('leaves the unusable ones out of a batch and says which', () => {
    const plan = planExport([row('a', 'tissue_verified', 9), row('b', 'pending', null), row('c', 'region_level', 60), row('d', 'pending', 500)]);
    expect(plan.send.map((r) => r.section)).toEqual(['a', 'c']);
    expect(plan.left.map((r) => r.section)).toEqual(['b', 'd']);
    expect(plan.sentence).toBe('2 sections left out because they are Not usable yet: b, d.');
    expect(planExport([row('a', 'tissue_verified', 9)]).sentence).toBeNull();
  });
});
