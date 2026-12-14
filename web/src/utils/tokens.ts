export const tokenColour = (name: string, alpha?: number, root: Element = document.documentElement): string => {
  const raw = getComputedStyle(root).getPropertyValue(`--${name}`).trim();
  if (!raw) return 'transparent';
  return alpha === undefined ? `hsl(${raw})` : `hsl(${raw} / ${alpha})`;
};

export const tokenHsl = (name: string, root: Element = document.documentElement): [number, number, number] | null => {
  const raw = getComputedStyle(root).getPropertyValue(`--${name}`).trim();
  const m = /^([\d.]+)\s+([\d.]+)%\s+([\d.]+)%$/.exec(raw);
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
};
