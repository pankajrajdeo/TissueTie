import { describe, expect, it } from 'vitest';

import { formatLength, formatNumber, formatShare, plural, significant } from './format';

describe('numbers with units', () => {
  const plain = { lengthUnit: 'um', numberFormat: 'plain' } as const;

  it('writes errors to three significant figures', () => {
    expect(formatLength(2843.84, plain)).toBe('2844 µm'.replace('2844', '2840'));
    expect(formatLength(16.17, plain)).toBe('16.2 µm');
    expect(formatLength(1998.79, plain)).toBe('2000 µm');
    expect(formatLength(0.7371, plain)).toBe('0.737 µm');
    expect(formatLength(27, plain)).toBe('27.0 µm');
    expect(formatLength(99.96, plain)).toBe('100 µm');
  });

  it('groups thousands in the browser language', () => {
    expect(formatLength(2843.84, { lengthUnit: 'um', numberFormat: 'locale' })).toMatch(/^2[,.\s\u202f\u00a0]?840 µm$/);
  });

  it('writes millimetres to three significant figures', () => {
    expect(formatLength(2844, { ...plain, lengthUnit: 'mm' })).toBe('2.84 mm');
  });

  it('says so when there is no number', () => {
    expect(formatLength(null, plain)).toBe('not measured');
    expect(formatLength(undefined, plain, 'none')).toBe('none');
  });

  it('keeps zero as a number', () => {
    expect(formatLength(0, plain)).toBe('0 µm');
    expect(formatNumber(3, 1, 'plain')).toBe('3.0');
    expect(significant(0)).toEqual({ value: 0, decimals: 0 });
  });

  it('writes a share to two decimals and says so when there is none', () => {
    expect(formatShare(0.9123)).toBe('0.91');
    expect(formatShare(null)).toBe('not measured');
  });

  it('pluralises', () => {
    expect(plural(1, 'section')).toBe('1 section');
    expect(plural(3, 'section')).toBe('3 sections');
  });
});
