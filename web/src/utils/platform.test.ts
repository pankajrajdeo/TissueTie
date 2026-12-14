import { describe, expect, it } from 'vitest';

import { nameFromPath } from './platform';

describe('section name from a tissue image path', () => {
  it('drops the folder and the image extension', () => {
    expect(nameFromPath('/data/run1/slide_A1.ome.tif')).toBe('slide_A1');
    expect(nameFromPath('C:\\scans\\V10T03-279-B1.jpg')).toBe('V10T03-279-B1');
    expect(nameFromPath('/data/run1/')).toBe('run1');
    expect(nameFromPath('')).toBe('');
  });
});
