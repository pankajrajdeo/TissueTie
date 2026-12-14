export interface ParsedPoints {
  count: number;
  x: Float32Array;
  y: Float32Array;
  code: Uint16Array;
}

const BYTES_PER_POINT = 4 + 4 + 2;

export class SizeError extends Error {}

export const parsePointBuffer = (buffer: ArrayBuffer): ParsedPoints => {
  const n = Math.floor(buffer.byteLength / BYTES_PER_POINT);
  if (buffer.byteLength !== n * BYTES_PER_POINT)
    throw new SizeError('The point file is not a whole number of points.');
  const view = new DataView(buffer);
  const x = new Float32Array(n);
  const y = new Float32Array(n);
  const code = new Uint16Array(n);
  for (let i = 0; i < n; i++) {
    x[i] = view.getFloat32(i * 4, true);
    y[i] = view.getFloat32((n + i) * 4, true);
    code[i] = view.getUint16(2 * n * 4 + i * 2, true);
  }
  return { count: n, x, y, code };
};

export const encodePointBuffer = (points: ParsedPoints): ArrayBuffer => {
  const n = points.count;
  const buffer = new ArrayBuffer(n * BYTES_PER_POINT);
  const view = new DataView(buffer);
  for (let i = 0; i < n; i++) {
    view.setFloat32(i * 4, points.x[i], true);
    view.setFloat32((n + i) * 4, points.y[i], true);
    view.setUint16(2 * n * 4 + i * 2, points.code[i], true);
  }
  return buffer;
};
