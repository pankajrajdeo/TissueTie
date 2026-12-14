import { describe, expect, it } from 'vitest';

import {
  bestLevel,
  levelScale,
  levelSize,
  tileGrid,
  tileUrl
} from './deepzoom';

const image = {
  width: 20000,
  height: 18000,
  um_per_px: 0.2125,
  tile_size: 256,
  levels: 8,
  tiles: '/api/histology/D1/S1/he/tiles/{z}/{x}/{y}',
  displayable: true
};

describe('DeepZoom level maths', () => {
  it('halves the size at every level down from the full resolution', () => {
    expect(levelScale(image, 7)).toBe(1);
    expect(levelScale(image, 6)).toBe(0.5);
    expect(levelScale(image, 0)).toBe(1 / 128);
    expect(levelSize(image, 7)).toEqual({ width: 20000, height: 18000 });
    expect(levelSize(image, 6)).toEqual({ width: 10000, height: 9000 });
  });

  it('keeps z = 0 as one tile', () => {
    expect(levelSize(image, 0)).toEqual({ width: 157, height: 141 });
    expect(tileGrid(image, 0)).toEqual({ cols: 1, rows: 1 });
  });

  it('counts the tiles of a level, rounding partial tiles up', () => {
    expect(tileGrid(image, 7)).toEqual({ cols: 79, rows: 71 });
    expect(
      tileGrid({ ...image, width: 1024, height: 768, levels: 3 }, 2)
    ).toEqual({ cols: 4, rows: 3 });
  });

  it('fills the tile address template', () => {
    expect(tileUrl(image.tiles, 3, 12, 7)).toBe(
      '/api/histology/D1/S1/he/tiles/3/12/7'
    );
    expect(tileUrl('/t/{z}/{x}/{y}.jpg', 0, 0, 0)).toBe('/t/0/0/0.jpg');
  });

  it('chooses the level whose tiles are at least as sharp as the screen needs', () => {
    expect(bestLevel(image, 1)).toBe(7);
    expect(bestLevel(image, 0.5)).toBe(6);
    expect(bestLevel(image, 0.001)).toBe(0);
    expect(bestLevel(image, 8)).toBe(7);
  });
});
