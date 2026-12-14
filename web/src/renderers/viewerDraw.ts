import type { ImageInfo } from '../api/types';
import { type Size, type ViewState, viewBox } from '../utils/coords';
import { bestLevel, levelScale, tileGrid, tileUrl } from '../utils/deepzoom';
import { type Matrix, apply } from '../utils/matrix';
import type { TileCache } from './tileCache';

export interface PointSet {
  count: number;
  x: Float32Array;
  y: Float32Array;
}

export type SideImage = 'tissue' | 'reference' | 'none';

export interface Side {
  image: SideImage;
  points: PointSet | null;
  delta: Matrix | null;
}

export interface PointStyle {
  colour: string;
  opacity: number;
  scale: number;
  outline: boolean;
  outlineColour: string;
  diameterUm: number;
}

export interface Pin {
  at: [number, number];
  label: string;
  filled: boolean;
}

export interface Palette {
  stage: string;
  frame: string;
  divider: string;
  pinHe: string;
  pinCell: string;
  pinText: string;
}

export type CompareMode = 'overlay' | 'checkerboard' | 'swipe';

export interface Scene {
  size: Size;
  dpr: number;
  view: ViewState;
  image: ImageInfo | null;
  referenceTiles: string | null;
  a: Side;
  b: Side | null;
  mode: CompareMode;
  swipe: number;
  checkerUm: number;
  style: PointStyle;
  pins: Pin[];
  palette: Palette;
  tiles: TileCache;
}

const NOMINAL_CELL_UM = 6;
const MAX_TILES = 90;

const identityDelta = (m: Matrix | null) => m === null;

const worldTransform = (ctx: CanvasRenderingContext2D, s: Scene) => {
  const { view, size, dpr } = s;
  const k = view.scale * dpr;
  ctx.setTransform(
    k,
    0,
    0,
    k,
    (size.width / 2 - view.center[0] * view.scale) * dpr,
    (size.height / 2 - view.center[1] * view.scale) * dpr
  );
};

const applyDelta = (ctx: CanvasRenderingContext2D, delta: Matrix | null) => {
  if (identityDelta(delta)) return;
  const m = delta as Matrix;
  ctx.transform(m[0][0], m[1][0], m[0][1], m[1][1], m[0][2], m[1][2]);
};

export const drawTiles = (
  ctx: CanvasRenderingContext2D,
  s: Scene,
  template: string
) => {
  const image = s.image;
  if (!image) return;
  const ts = image.tile_size;
  const umpp = image.um_per_px;
  let z = bestLevel(image, s.view.scale * umpp);
  const box = viewBox(s.view, s.size);
  const pxBox = [box[0] / umpp, box[1] / umpp, box[2] / umpp, box[3] / umpp];
  const range = (zz: number) => {
    const scale = levelScale(image, zz);
    const grid = tileGrid(image, zz);
    const x0 = Math.max(0, Math.floor((pxBox[0] * scale) / ts));
    const y0 = Math.max(0, Math.floor((pxBox[1] * scale) / ts));
    const x1 = Math.min(grid.cols - 1, Math.floor((pxBox[2] * scale) / ts));
    const y1 = Math.min(grid.rows - 1, Math.floor((pxBox[3] * scale) / ts));
    return { x0, y0, x1, y1, count: Math.max(0, x1 - x0 + 1) * Math.max(0, y1 - y0 + 1) };
  };
  while (z > 0 && range(z).count > MAX_TILES) z -= 1;
  const { x0, y0, x1, y1 } = range(z);
  const pad = 0.5 / s.view.scale;
  for (let ty = y0; ty <= y1; ty++) {
    for (let tx = x0; tx <= x1; tx++) {
      let drawn = false;
      for (let dz = 0; dz <= z && !drawn; dz++) {
        const zz = z - dz;
        const f = 2 ** dz;
        const px = Math.floor(tx / f);
        const py = Math.floor(ty / f);
        const img = s.tiles.get(tileUrl(template, zz, px, py));
        if (!img) continue;
        const sc = levelScale(image, zz);
        const subW = ts / f;
        const sx = (tx % f) * subW;
        const sy = (ty % f) * subW;
        const w = Math.min(subW, img.naturalWidth - sx);
        const h = Math.min(subW, img.naturalHeight - sy);
        if (w <= 0 || h <= 0) continue;
        const destX = ((px * ts + sx) / sc) * umpp;
        const destY = ((py * ts + sy) / sc) * umpp;
        ctx.drawImage(
          img,
          sx,
          sy,
          w,
          h,
          destX - pad,
          destY - pad,
          (w / sc) * umpp + 2 * pad,
          (h / sc) * umpp + 2 * pad
        );
        drawn = true;
      }
    }
  }
};

const drawImageFor = (
  ctx: CanvasRenderingContext2D,
  s: Scene,
  side: Side
) => {
  if (side.image === 'none' || !s.image) return;
  ctx.save();
  worldTransform(ctx, s);
  if (side.image === 'reference') {
    applyDelta(ctx, side.delta);
    if (s.referenceTiles) drawTiles(ctx, s, s.referenceTiles);
  } else drawTiles(ctx, s, s.image.tiles);
  ctx.restore();
};

export const pointRadiusPx = (s: Scene) => {
  const um = s.style.diameterUm > 0 ? s.style.diameterUm / 2 : NOMINAL_CELL_UM / 2;
  return Math.min(60, Math.max(1.4, um * s.style.scale * s.view.scale));
};

const drawPoints = (
  ctx: CanvasRenderingContext2D,
  s: Scene,
  side: Side
) => {
  const pts = side.points;
  if (!pts || !pts.count) return;
  const r = pointRadiusPx(s);
  const { view, size, dpr } = s;
  const k = view.scale * dpr;
  const ox = (size.width / 2 - view.center[0] * view.scale) * dpr;
  const oy = (size.height / 2 - view.center[1] * view.scale) * dpr;
  const m = side.delta;
  const a = m ? m[0][0] : 1;
  const b = m ? m[0][1] : 0;
  const tx = m ? m[0][2] : 0;
  const c = m ? m[1][0] : 0;
  const d = m ? m[1][1] : 1;
  const ty = m ? m[1][2] : 0;
  const left = -r * 2;
  const right = size.width * dpr + r * 2;
  const bottom = size.height * dpr + r * 2;
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = s.style.opacity;
  ctx.beginPath();
  const rr = r * dpr;
  const ringed = s.style.diameterUm > 0 && r >= 3;
  for (let i = 0; i < pts.count; i++) {
    const x = pts.x[i];
    const y = pts.y[i];
    const sx = (a * x + b * y + tx) * k + ox;
    const sy = (c * x + d * y + ty) * k + oy;
    if (sx < left || sx > right || sy < left || sy > bottom) continue;
    ctx.moveTo(sx + rr, sy);
    ctx.arc(sx, sy, rr, 0, Math.PI * 2);
  }
  ctx.fillStyle = s.style.colour;
  if (ringed) {
    ctx.globalAlpha = s.style.opacity * 0.22;
    ctx.fill();
    ctx.globalAlpha = s.style.opacity;
    ctx.strokeStyle = s.style.colour;
    ctx.lineWidth = Math.min(2, Math.max(1, r * 0.18)) * dpr;
    ctx.stroke();
  } else {
    ctx.fill();
    if (s.style.outline && r >= 2.2) {
      ctx.strokeStyle = s.style.outlineColour;
      ctx.lineWidth = 0.9 * dpr;
      ctx.stroke();
    }
  }
  ctx.restore();
};

const drawSide = (ctx: CanvasRenderingContext2D, s: Scene, side: Side) => {
  drawImageFor(ctx, s, side);
  drawPoints(ctx, s, side);
};

const checkerPath = (ctx: CanvasRenderingContext2D, s: Scene) => {
  const box = viewBox(s.view, s.size);
  let q = s.checkerUm;
  while (((box[2] - box[0]) / q) * ((box[3] - box[1]) / q) > 20000) q *= 2;
  const i0 = Math.floor(box[0] / q);
  const i1 = Math.floor(box[2] / q);
  const j0 = Math.floor(box[1] / q);
  const j1 = Math.floor(box[3] / q);
  ctx.beginPath();
  for (let j = j0; j <= j1; j++)
    for (let i = i0; i <= i1; i++)
      if ((((i + j) % 2) + 2) % 2 === 1) ctx.rect(i * q, j * q, q, q);
};

const drawFrame = (ctx: CanvasRenderingContext2D, s: Scene) => {
  if (!s.image) return;
  ctx.save();
  worldTransform(ctx, s);
  ctx.strokeStyle = s.palette.frame;
  ctx.lineWidth = 1 / s.view.scale;
  ctx.strokeRect(0, 0, s.image.width * s.image.um_per_px, s.image.height * s.image.um_per_px);
  ctx.restore();
};

const drawPins = (ctx: CanvasRenderingContext2D, s: Scene) => {
  if (!s.pins.length) return;
  ctx.save();
  ctx.setTransform(s.dpr, 0, 0, s.dpr, 0, 0);
  ctx.font = '600 11px ui-sans-serif, system-ui, sans-serif';
  ctx.textBaseline = 'middle';
  for (const pin of s.pins) {
    const x = (pin.at[0] - s.view.center[0]) * s.view.scale + s.size.width / 2;
    const y = (pin.at[1] - s.view.center[1]) * s.view.scale + s.size.height / 2;
    if (x < -20 || y < -20 || x > s.size.width + 20 || y > s.size.height + 20) continue;
    const colour = pin.label.startsWith('H') ? s.palette.pinHe : s.palette.pinCell;
    ctx.beginPath();
    ctx.arc(x, y, 6, 0, Math.PI * 2);
    ctx.fillStyle = pin.filled ? colour : 'transparent';
    ctx.strokeStyle = colour;
    ctx.lineWidth = 2;
    ctx.fill();
    ctx.stroke();
    const w = ctx.measureText(pin.label).width;
    ctx.fillStyle = colour;
    ctx.fillRect(x + 8, y - 17, w + 8, 14);
    ctx.fillStyle = s.palette.pinText;
    ctx.fillText(pin.label, x + 12, y - 10);
  }
  ctx.restore();
};

export const swipeX = (s: Pick<Scene, 'swipe' | 'size'>) => s.swipe * s.size.width;

export const drawScene = (ctx: CanvasRenderingContext2D, s: Scene) => {
  const { width, height } = s.size;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = s.palette.stage;
  ctx.fillRect(0, 0, width * s.dpr, height * s.dpr);
  if (!s.b || s.mode === 'overlay') {
    drawSide(ctx, s, s.a);
  } else if (s.mode === 'swipe') {
    const x = swipeX(s);
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, x * s.dpr, height * s.dpr);
    ctx.clip();
    drawSide(ctx, s, s.a);
    ctx.restore();
    ctx.save();
    ctx.beginPath();
    ctx.rect(x * s.dpr, 0, (width - x) * s.dpr, height * s.dpr);
    ctx.clip();
    drawSide(ctx, s, s.b);
    ctx.restore();
    ctx.save();
    ctx.setTransform(s.dpr, 0, 0, s.dpr, 0, 0);
    ctx.strokeStyle = s.palette.divider;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
    ctx.stroke();
    ctx.fillStyle = s.palette.divider;
    ctx.beginPath();
    ctx.arc(x, height / 2, 11, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = s.palette.stage;
    ctx.font = '700 12px ui-sans-serif, system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('↔', x, height / 2 + 0.5);
    ctx.restore();
  } else {
    drawSide(ctx, s, s.a);
    ctx.save();
    worldTransform(ctx, s);
    checkerPath(ctx, s);
    ctx.clip();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    drawSide(ctx, s, s.b);
    ctx.restore();
  }
  drawFrame(ctx, s);
  drawPins(ctx, s);
};

export const pointsUnder = (
  points: PointSet,
  delta: Matrix | null
): PointSet => {
  if (!delta) return points;
  const x = new Float32Array(points.count);
  const y = new Float32Array(points.count);
  for (let i = 0; i < points.count; i++) {
    const [px, py] = apply(delta, [points.x[i], points.y[i]]);
    x[i] = px;
    y[i] = py;
  }
  return { count: points.count, x, y };
};
