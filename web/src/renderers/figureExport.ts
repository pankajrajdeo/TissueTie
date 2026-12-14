import type { Tier } from '../api/types';
import { tokenColour, tokenHsl } from '../utils/tokens';
import type { Hsl } from '../utils/residualMap';
import type { MapColours } from './residualMapDraw';
import type { FigurePalette } from './reportFigure';

export const figurePalette = (theme: 'light' | 'dark'): FigurePalette => {
  const probe = document.createElement('div');
  probe.dataset.theme = theme;
  probe.style.display = 'none';
  document.body.appendChild(probe);
  const c = (name: string) => tokenColour(name, undefined, probe);
  const palette: FigurePalette = {
    background: c('surface'),
    text: c('foreground'),
    muted: c('muted'),
    grid: c('border-strong'),
    bar: c('accent'),
    limit: c('tier-pending'),
    tiers: {
      nucleus_verified: c('tier-cell'),
      tissue_verified: c('tier-spot'),
      region_level: c('tier-region'),
      pending: c('tier-pending')
    } as Record<Tier, string>
  };
  probe.remove();
  return palette;
};

export const screenPalette = (): FigurePalette => ({
  background: 'hsl(var(--surface))',
  text: 'hsl(var(--foreground))',
  muted: 'hsl(var(--muted))',
  grid: 'hsl(var(--border-strong))',
  bar: 'hsl(var(--accent))',
  limit: 'hsl(var(--tier-pending))',
  tiers: {
    nucleus_verified: 'hsl(var(--tier-cell))',
    tissue_verified: 'hsl(var(--tier-spot))',
    region_level: 'hsl(var(--tier-region))',
    pending: 'hsl(var(--tier-pending))'
  }
});

export const svgBlob = (svg: string) => new Blob([svg], { type: 'image/svg+xml' });

export const pdfBlob = async (svg: string, width: number, height: number): Promise<Blob> => {
  const [{ jsPDF }, svg2pdf] = await Promise.all([import('jspdf'), import('svg2pdf.js')]);
  const doc = new jsPDF({ orientation: width > height ? 'landscape' : 'portrait', unit: 'pt', format: [width, height] });
  const element = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement;
  await (svg2pdf as unknown as { svg2pdf: (e: Element, d: unknown, o: unknown) => Promise<void> }).svg2pdf(element, doc, {
    x: 0,
    y: 0,
    width,
    height
  });
  return doc.output('blob');
};

export const mapColours = (theme?: 'light' | 'dark'): MapColours => {
  const probe = theme ? document.createElement('div') : null;
  if (probe) {
    probe.dataset.theme = theme;
    probe.style.display = 'none';
    document.body.appendChild(probe);
  }
  const root = probe ?? document.documentElement;
  const c = (name: string) => tokenColour(name, undefined, root);
  const stops = [0, 1, 2, 3, 4, 5].map((i) => tokenHsl(`seq-${i}`, root) ?? ([0, 0, 50] as Hsl));
  const out: MapColours = {
    stops,
    ground: c('map-ground'),
    edge: c('map-edge'),
    report: c('map-report'),
    unread: c('map-unread'),
    hatch: c('map-hatch'),
    text: c('foreground'),
    muted: c('muted'),
    background: c('surface')
  };
  probe?.remove();
  return out;
};
