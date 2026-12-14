import { describe, expect, it } from 'vitest';

import {
  boxPxToUm,
  boxUmToPx,
  fitBelow,
  fitBox,
  formatMagnification,
  magnification,
  pinPercent,
  pxToScreen,
  sameView,
  scaleBar,
  screenToPx,
  viewFromViewport,
  viewportFromView
} from './coords';

const container = { width: 800, height: 600 };

describe('slide coordinates', () => {
  it('converts micrometres to image pixels and back', () => {
    const box: [number, number, number, number] = [10, 20, 110, 220];
    expect(boxUmToPx(box, 0.5)).toEqual([20, 40, 220, 440]);
    expect(
      boxPxToUm(boxUmToPx(box, 0.2125), 0.2125).map(
        (n) => Math.round(n * 1e6) / 1e6
      )
    ).toEqual(box);
  });

  it('turns an OpenSeadragon viewport rectangle into a view and back', () => {
    const imageWidth = 20000;
    const bounds = { x: 0.1, y: 0.2, width: 0.25, height: 0.1875 };
    const view = viewFromViewport(bounds, imageWidth, container);
    expect(view.center).toEqual([
      0.225 * imageWidth,
      (0.2 + 0.09375) * imageWidth
    ]);
    expect(view.scale).toBeCloseTo(800 / (0.25 * imageWidth));
    const again = viewportFromView(view, imageWidth, container);
    expect(again.x).toBeCloseTo(bounds.x);
    expect(again.y).toBeCloseTo(bounds.y);
    expect(again.width).toBeCloseTo(bounds.width);
    expect(again.height).toBeCloseTo(bounds.height);
  });

  it('maps pixels to the screen and back', () => {
    const view = { center: [500, 400] as [number, number], scale: 2 };
    expect(pxToScreen([500, 400], view, container)).toEqual([400, 300]);
    const screen = pxToScreen([620, 380], view, container);
    expect(screenToPx(screen, view, container)).toEqual([620, 380]);
  });

  it('moves the camera to a box with room around it', () => {
    const view = fitBox([100, 100, 300, 200], container);
    expect(view.center).toEqual([200, 150]);
    const left = pxToScreen([100, 100], view, container);
    const right = pxToScreen([300, 200], view, container);
    expect(left[0]).toBeGreaterThan(0);
    expect(right[0]).toBeLessThan(container.width);
    expect(right[0] - left[0]).toBeCloseTo(container.width * 0.7);
  });

  it('keeps a degenerate box finite', () => {
    const view = fitBox([5, 5, 5, 5], container);
    expect(Number.isFinite(view.scale)).toBe(true);
  });

  it('reads magnification from scale and pixel size', () => {
    expect(magnification(1, 0.25)).toBeCloseTo(40);
    expect(magnification(2, 0.25)).toBeCloseTo(80);
    expect(magnification(1, 0.5)).toBeCloseTo(20);
    expect(magnification(0.05, 0.25)).toBeCloseTo(2);
    expect(formatMagnification(20.3)).toBe('20×');
    expect(formatMagnification(2.46)).toBe('2.5×');
  });

  it('picks a round scale-bar length that fits', () => {
    const bar = scaleBar(1, 0.5, 120);
    expect(bar.label).toBe('50 µm');
    expect(bar.px).toBeCloseTo(100);
    expect(scaleBar(0.01, 0.5, 120).label).toBe('5 mm');
    expect(scaleBar(8, 0.25, 120).label).toBe('2 µm');
    expect(scaleBar(1, 0.5, 120).px).toBeLessThanOrEqual(120);
  });

  it('treats views that differ by under half a pixel as the same', () => {
    const a = { center: [100, 100] as [number, number], scale: 2 };
    expect(sameView(a, { center: [100.1, 100], scale: 2 })).toBe(true);
    expect(sameView(a, { center: [105, 100], scale: 2 })).toBe(false);
    expect(sameView(a, { center: [100, 100], scale: 2.2 })).toBe(false);
  });

  it('places a pin as a percentage of the image', () => {
    const at = pinPercent([0, 0, 100, 100], {
      width: 1000,
      height: 500,
      um_per_px: 0.5
    });
    expect(at.left).toBeCloseTo(10);
    expect(at.top).toBeCloseTo(20);
  });
});

describe('fitBelow', () => {
  it('fits the box into the space under an inset and leaves the inset clear', () => {
    const view = fitBelow([0, 0, 100, 100], { width: 200, height: 240 }, 40, 0);
    expect(view.scale).toBeCloseTo(2);
    const top = 120 - (view.center[1] - 0) * view.scale;
    expect(top).toBeGreaterThanOrEqual(40 - 1e-6);
  });
});
