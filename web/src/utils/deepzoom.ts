export interface PyramidImage {
  width: number;
  height: number;
  tile_size: number;
  levels: number;
}

export const levelScale = (image: PyramidImage, z: number) =>
  1 / 2 ** (image.levels - 1 - z);

export const levelSize = (image: PyramidImage, z: number) => {
  const scale = levelScale(image, z);
  return {
    width: Math.max(1, Math.ceil(image.width * scale)),
    height: Math.max(1, Math.ceil(image.height * scale))
  };
};

export const tileGrid = (image: PyramidImage, z: number) => {
  const { width, height } = levelSize(image, z);
  return {
    cols: Math.ceil(width / image.tile_size),
    rows: Math.ceil(height / image.tile_size)
  };
};

export const tileUrl = (template: string, z: number, x: number, y: number) =>
  template
    .replace('{z}', String(z))
    .replace('{x}', String(x))
    .replace('{y}', String(y));

export const bestLevel = (image: PyramidImage, screenPxPerImagePx: number) => {
  const wanted = Math.ceil(Math.log2(Math.max(screenPxPerImagePx, 1e-9)));
  return Math.min(image.levels - 1, Math.max(0, image.levels - 1 + wanted));
};
