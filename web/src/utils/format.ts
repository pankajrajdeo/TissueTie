export interface Display {
  lengthUnit: 'um' | 'mm';
  numberFormat: 'locale' | 'plain';
}

export const DEFAULT_DISPLAY: Display = {
  lengthUnit: 'um',
  numberFormat: 'locale'
};

export const SIGNIFICANT_FIGURES = 3;

export const formatNumber = (
  value: number,
  decimals: number,
  numberFormat: Display['numberFormat']
) => {
  if (numberFormat === 'plain') return value.toFixed(decimals);
  return new Intl.NumberFormat(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals
  }).format(value);
};

export const significant = (value: number, figures = SIGNIFICANT_FIGURES) => {
  if (value === 0) return { value: 0, decimals: 0 };
  const rounded = Number(value.toPrecision(figures));
  const magnitude = Math.floor(Math.log10(Math.abs(rounded)));
  return { value: rounded, decimals: Math.max(0, figures - 1 - magnitude) };
};

export const formatSignificant = (value: number, numberFormat: Display['numberFormat'] = 'locale') => {
  const s = significant(value);
  return formatNumber(s.value, s.decimals, numberFormat);
};

export const formatLength = (
  um: number | null | undefined,
  display: Display = DEFAULT_DISPLAY,
  empty = 'not measured'
): string => {
  if (um === null || um === undefined || Number.isNaN(um)) return empty;
  if (display.lengthUnit === 'mm') return `${formatSignificant(um / 1000, display.numberFormat)} mm`;
  return `${formatSignificant(um, display.numberFormat)} µm`;
};

export const formatShare = (share: number | null | undefined, empty = 'not measured') =>
  share === null || share === undefined || Number.isNaN(share) ? empty : share.toFixed(2);

export const formatCount = (n: number, display: Display = DEFAULT_DISPLAY) =>
  display.numberFormat === 'plain'
    ? String(n)
    : new Intl.NumberFormat().format(n);

export const formatWhen = (iso: string | null | undefined) => {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short'
  });
};

export const plural = (n: number, one: string, many = `${one}s`) =>
  `${n} ${n === 1 ? one : many}`;

export const formatLimit = (um: number, display: Display = DEFAULT_DISPLAY): string => {
  if (display.lengthUnit === 'mm') return `${formatNumber(um / 1000, 3, display.numberFormat)} mm`;
  const text = Number.isInteger(um) ? String(um) : String(Number(um.toFixed(2)));
  return `${text} µm`;
};
