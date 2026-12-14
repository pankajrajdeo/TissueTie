export type Point = [number, number];
export type Box = [number, number, number, number];

export interface ViewState {
  center: Point;
  scale: number;
}

export interface Size {
  width: number;
  height: number;
}

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export const MIN_SCALE = 1 / 4096;
export const FIT_PADDING = 0.15;
const UM_PER_PX_AT_40X = 0.25;

export const umToPx = (um: number, umPerPx: number) => um / umPerPx;
export const pxToUm = (px: number, umPerPx: number) => px * umPerPx;

export const boxUmToPx = (box: Box, umPerPx: number): Box => [
  box[0] / umPerPx,
  box[1] / umPerPx,
  box[2] / umPerPx,
  box[3] / umPerPx
];

export const boxPxToUm = (box: Box, umPerPx: number): Box => [
  box[0] * umPerPx,
  box[1] * umPerPx,
  box[2] * umPerPx,
  box[3] * umPerPx
];

export const normaliseBox = (a: Point, b: Point): Box => [
  Math.min(a[0], b[0]),
  Math.min(a[1], b[1]),
  Math.max(a[0], b[0]),
  Math.max(a[1], b[1])
];

export const viewFromViewport = (
  bounds: Rect,
  imageWidth: number,
  container: Size
): ViewState => ({
  center: [
    (bounds.x + bounds.width / 2) * imageWidth,
    (bounds.y + bounds.height / 2) * imageWidth
  ],
  scale: container.width / (bounds.width * imageWidth)
});

export const viewportFromView = (
  view: ViewState,
  imageWidth: number,
  container: Size
): Rect => {
  const width = container.width / view.scale / imageWidth;
  const height = container.height / view.scale / imageWidth;
  return {
    x: view.center[0] / imageWidth - width / 2,
    y: view.center[1] / imageWidth - height / 2,
    width,
    height
  };
};

export const pxToScreen = (
  point: Point,
  view: ViewState,
  container: Size
): Point => [
  (point[0] - view.center[0]) * view.scale + container.width / 2,
  (point[1] - view.center[1]) * view.scale + container.height / 2
];

export const screenToPx = (
  point: Point,
  view: ViewState,
  container: Size
): Point => [
  (point[0] - container.width / 2) / view.scale + view.center[0],
  (point[1] - container.height / 2) / view.scale + view.center[1]
];

export const boxToScreen = (
  box: Box,
  view: ViewState,
  container: Size
): Box => {
  const [x0, y0] = pxToScreen([box[0], box[1]], view, container);
  const [x1, y1] = pxToScreen([box[2], box[3]], view, container);
  return [x0, y0, x1, y1];
};

export const fitBox = (
  boxPx: Box,
  container: Size,
  padding = FIT_PADDING
): ViewState => {
  const width = Math.max(boxPx[2] - boxPx[0], 1);
  const height = Math.max(boxPx[3] - boxPx[1], 1);
  const room = 1 - 2 * padding;
  return {
    center: [(boxPx[0] + boxPx[2]) / 2, (boxPx[1] + boxPx[3]) / 2],
    scale: Math.max(
      MIN_SCALE,
      Math.min(
        (container.width * room) / width,
        (container.height * room) / height
      )
    )
  };
};

export const fitBelow = (
  boxPx: Box,
  container: Size,
  topInset: number,
  padding = FIT_PADDING
): ViewState => {
  const view = fitBox(
    boxPx,
    {
      width: container.width,
      height: Math.max(container.height - topInset, 1)
    },
    padding
  );
  return {
    ...view,
    center: [view.center[0], view.center[1] - topInset / 2 / view.scale]
  };
};

export const fitImage = (
  image: { width: number; height: number },
  container: Size
): ViewState => fitBox([0, 0, image.width, image.height], container, 0.02);

export const boxContains = (box: Box, point: Point) =>
  point[0] >= box[0] &&
  point[0] <= box[2] &&
  point[1] >= box[1] &&
  point[1] <= box[3];

export const boxesOverlap = (a: Box, b: Box) =>
  a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];

export const viewBox = (view: ViewState, container: Size): Box => [
  view.center[0] - container.width / 2 / view.scale,
  view.center[1] - container.height / 2 / view.scale,
  view.center[0] + container.width / 2 / view.scale,
  view.center[1] + container.height / 2 / view.scale
];

export const magnification = (scale: number, umPerPx: number) =>
  (40 * UM_PER_PX_AT_40X * scale) / umPerPx;

export const formatMagnification = (value: number) =>
  value >= 10 ? `${Math.round(value)}×` : `${Number(value.toFixed(1))}×`;

const NICE = [1, 2, 5];

export const scaleBar = (
  scale: number,
  umPerPx: number,
  maxPx = 120
): { px: number; label: string } => {
  const umPerScreenPx = umPerPx / scale;
  const target = umPerScreenPx * maxPx;
  const exponent = Math.floor(Math.log10(target));
  const length =
    NICE.map((n) => n * 10 ** exponent)
      .filter((um) => um <= target)
      .pop() ?? 10 ** exponent;
  const label =
    length >= 1000
      ? `${Number((length / 1000).toFixed(3))} mm`
      : length >= 1
        ? `${Number(length.toFixed(3))} µm`
        : `${Number((length * 1000).toFixed(3))} nm`;
  return { px: length / umPerScreenPx, label };
};

export const sameView = (a: ViewState, b: ViewState, tolerance = 1e-4) =>
  Math.abs(a.scale - b.scale) <= tolerance * Math.max(a.scale, b.scale) &&
  Math.abs(a.center[0] - b.center[0]) * a.scale <= 0.5 &&
  Math.abs(a.center[1] - b.center[1]) * a.scale <= 0.5;

export const pinPercent = (
  boxUm: Box,
  image: { width: number; height: number; um_per_px: number }
) => ({
  left: ((boxUm[0] + boxUm[2]) / 2 / image.um_per_px / image.width) * 100,
  top: ((boxUm[1] + boxUm[3]) / 2 / image.um_per_px / image.height) * 100
});
