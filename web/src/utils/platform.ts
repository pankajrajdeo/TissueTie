import type { Platform, Unit } from '../api/types';

export const PLATFORM_LABEL: Record<Platform, string> = {
  visium: 'Visium (spots)',
  visium_hd: 'Visium HD (bins)',
  xenium: 'Xenium (cells)',
  cell_table: 'A table of cells with positions',
  unknown: 'Not recognised'
};

export const UNIT_WORD: Record<Unit, { one: string; many: string }> = {
  spot: { one: 'spot', many: 'spots' },
  bin: { one: 'bin', many: 'bins' },
  cell: { one: 'cell', many: 'cells' }
};

export const nameFromPath = (path: string): string => {
  const last = path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() ?? '';
  return last.replace(/\.(ome\.)?(tiff?|svs|ndpi|jpe?g|png)$/i, '');
};
