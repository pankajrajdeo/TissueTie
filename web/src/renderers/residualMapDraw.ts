import type { Limits, ResidualMap } from '../api/types';
import { type Display, DEFAULT_DISPLAY, formatLength, formatLimit, plural } from '../utils/format';
import {
  type Hsl,
  type MapScale,
  groupLoops,
  largestUnreadGroup,
  mapCounts,
  rampColour,
  windowKind,
  windowText
} from '../utils/residualMap';

export interface MapColours {
  stops: Hsl[];
  ground: string;
  edge: string;
  report: string;
  unread: string;
  hatch: string;
  text: string;
  muted: string;
  background: string;
}

const esc = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const FONT = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif";

export const drawMap = (
  map: ResidualMap,
  scale: MapScale,
  colours: MapColours,
  id: string,
  display: Display = DEFAULT_DISPLAY
): string => {
  const [w, h] = map.extent_um;
  const stroke = Math.max(w, h) / 320;
  const pattern = `<pattern id="${id}-hatch" width="${stroke * 4}" height="${stroke * 4}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="${stroke * 4}" height="${stroke * 4}" style="fill:${colours.ground}"/><line x1="0" y1="0" x2="0" y2="${stroke * 4}" style="stroke:${colours.hatch};stroke-width:${stroke * 1.2}"/></pattern>`;
  const cells = map.windows
    .map((win) => {
      const kind = windowKind(win);
      const x = (win.x * map.window_um).toFixed(1);
      const y = (win.y * map.window_um).toFixed(1);
      const size = map.window_um.toFixed(1);
      const title = `<title>${esc(windowText(map, win, (um) => formatLength(um, display)))}</title>`;
      if (kind === 'measured') {
        const fill = rampColour(win.length_um as number, scale, colours.stops);
        const edge = win.report ? `;stroke:${colours.report};stroke-width:${stroke * 0.6}` : '';
        const inset = win.report ? stroke * 0.3 : 0;
        const inner = (map.window_um - inset * 2).toFixed(1);
        return `<rect x="${(win.x * map.window_um + inset).toFixed(1)}" y="${(win.y * map.window_um + inset).toFixed(1)}" width="${inner}" height="${inner}" style="fill:${fill}${edge}">${title}</rect>`;
      }
      if (kind === 'inconclusive') {
        return `<rect x="${x}" y="${y}" width="${size}" height="${size}" style="fill:url(#${id}-hatch)">${title}</rect>`;
      }
      return `<rect x="${x}" y="${y}" width="${size}" height="${size}" style="fill:none;stroke:${colours.edge};stroke-width:${stroke * 0.5}">${title}</rect>`;
    })
    .join('');
  const boundary = groupLoops(largestUnreadGroup(map), map.window_um)
    .map(
      (loop) =>
        `<path d="M${loop.map((p) => `${p.x} ${p.y}`).join(' L')} Z" style="fill:none;stroke:${colours.unread};stroke-width:${stroke * 2.2};stroke-linejoin:miter"/>`
    )
    .join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" font-family="${FONT}" preserveAspectRatio="xMidYMid meet"><defs>${pattern}</defs><rect width="${w}" height="${h}" style="fill:${colours.ground}"/>${cells}${boundary}</svg>`;
};

export interface MapItem {
  title: string;
  map: ResidualMap;
}

export interface MapsFigure {
  svg: string;
  width: number;
  height: number;
}

const BAR_STEPS = 48;

export const buildMapsFigure = (
  items: MapItem[],
  scale: MapScale,
  limits: Limits,
  colours: MapColours,
  info: { title: string; subtitle: string; stamp: string | null },
  display: Display = DEFAULT_DISPLAY
): MapsFigure => {
  const W = 960;
  const M = 32;
  const cols = items.length > 1 ? 2 : 1;
  const gap = 24;
  const cellW = (W - M * 2 - gap * (cols - 1)) / cols;
  const parts: string[] = [];
  const txt = (x: number, y: number, s: string, size: number, fill: string, weight = 400, anchor = 'start') =>
    `<text x="${x}" y="${y}" font-size="${size}" font-weight="${weight}" text-anchor="${anchor}" style="fill:${fill}">${esc(s)}</text>`;
  let y = M + 6;
  parts.push(txt(M, y, info.title, 20, colours.text, 600));
  y += 20;
  parts.push(txt(M, y, info.subtitle, 12, colours.muted));
  if (info.stamp) {
    y += 18;
    parts.push(txt(M, y, info.stamp, 12, colours.text));
  }
  y += 28;
  const rowsOf: number[] = [];
  items.forEach((item, i) => {
    const col = i % cols;
    const r = Math.floor(i / cols);
    const [ew, eh] = item.map.extent_um;
    const mapH = (cellW * eh) / ew;
    const x = M + col * (cellW + gap);
    const rowTop = y + (rowsOf.slice(0, r).reduce((a, b) => a + b, 0));
    rowsOf[r] = Math.max(rowsOf[r] ?? 0, mapH + 48);
    const c = mapCounts(item.map);
    parts.push(txt(x, rowTop, item.title, 13, colours.text, 600));
    parts.push(
      txt(x, rowTop + 15, `${plural(c.measured, 'window')} measured, ${c.inconclusive} inconclusive, ${c.notMeasurable} not measurable`, 11, colours.muted)
    );
    parts.push(
      `<svg x="${x}" y="${rowTop + 24}" width="${cellW}" height="${mapH}" viewBox="0 0 ${ew} ${eh}">${drawMap(item.map, scale, colours, `m${i}`, display).replace(/^<svg[^>]*>/, '').replace(/<\/svg>$/, '')}</svg>`
    );
  });
  y += rowsOf.reduce((a, b) => a + b, 0) + 8;
  const barW = 320;
  parts.push(txt(M, y, `Offset per ${items[0]?.map.window_um ?? 200} µm window`, 12, colours.text, 600));
  y += 10;
  for (let k = 0; k < BAR_STEPS; k++) {
    const v = ((k + 0.5) / BAR_STEPS) * scale.max;
    parts.push(`<rect x="${(M + (barW / BAR_STEPS) * k).toFixed(2)}" y="${y}" width="${(barW / BAR_STEPS + 0.6).toFixed(2)}" height="12" style="fill:${rampColour(v, scale, colours.stops)}"/>`);
  }
  scale.ticks.forEach((t) => {
    const tx = M + (t / scale.max) * barW;
    parts.push(`<line x1="${tx}" y1="${y + 12}" x2="${tx}" y2="${y + 17}" style="stroke:${colours.muted};stroke-width:1"/>`);
    parts.push(txt(tx, y + 29, `${formatLimit(t, display).replace(' µm', '')}${t === scale.max && scale.clipped ? '+' : ''}`, 11, colours.muted, 400, 'middle'));
  });
  parts.push(txt(M + barW + 12, y + 10, `µm. Cell limit ${formatLimit(limits.nucleus_um, display)}, tissue limit ${formatLimit(limits.tissue_um, display)}.`, 11, colours.muted));
  y += 48;
  const sw = 14;
  const key = (draw: string, label: string) => {
    parts.push(`<svg x="${M}" y="${y - 11}" width="${sw}" height="${sw}">${draw}</svg>`);
    parts.push(txt(M + sw + 8, y, label, 11, colours.text));
    y += 22;
  };
  key(
    `<rect width="${sw}" height="${sw}" style="fill:${rampColour(scale.max * 0.3, scale, colours.stops)};stroke:${colours.report};stroke-width:1"/>`,
    'Thin outline: a report window, which decides the published number'
  );
  key(
    `<defs><pattern id="lg-hatch" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="4" height="4" style="fill:${colours.ground}"/><line x1="0" y1="0" x2="0" y2="4" style="stroke:${colours.hatch};stroke-width:1.2"/></pattern></defs><rect width="${sw}" height="${sw}" style="fill:url(#lg-hatch);stroke:${colours.edge};stroke-width:1"/>`,
    'Hatched: inconclusive, the layer could not be read here; neither good nor bad'
  );
  key(
    `<rect width="${sw}" height="${sw}" style="fill:${colours.ground};stroke:${colours.edge};stroke-width:1"/>`,
    `Empty: not measurable, fewer than ${items[0]?.map.min_points ?? 6} points or no tissue`
  );
  key(
    `<rect width="${sw}" height="${sw}" style="fill:${colours.ground}"/><line x1="0" y1="0" x2="${sw}" y2="0" style="stroke:${colours.unread};stroke-width:3"/>`,
    'Heavy line: edge of the largest connected unread area'
  );
  y -= 22;
  y += M;
  return {
    svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${y}" viewBox="0 0 ${W} ${y}" font-family="${FONT}"><rect width="${W}" height="${y}" style="fill:${colours.background}"/>${parts.join('')}</svg>`,
    width: W,
    height: y
  };
};
