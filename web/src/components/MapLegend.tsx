import type { Limits } from '../api/types';
import type { MapColours } from '../renderers/residualMapDraw';
import { type Display, formatLimit } from '../utils/format';
import { type MapScale, rampColour } from '../utils/residualMap';

interface Props {
  scale: MapScale;
  colours: MapColours;
  limits: Limits;
  minPoints: number;
  windowUm: number;
  display: Display;
}

const MapLegend = ({ scale, colours, limits, minPoints, windowUm, display }: Props) => {
  const gradient = Array.from({ length: 12 }, (_, k) => rampColour((k / 11) * scale.max, scale, colours.stops)).join(', ');
  return (
    <div className="flex flex-col gap-2 text-xs text-muted">
      <div>
        <div className="mb-1 font-medium text-foreground">Offset length per {windowUm} µm window</div>
        <div className="relative h-3 max-w-xs rounded-sm border border-border-strong" style={{ background: `linear-gradient(to right, ${gradient})` }} role="img" aria-label={`Colour bar from 0 to ${formatLimit(scale.max, display)}`} />
        <div className="relative mt-0.5 h-4 max-w-xs">
          {scale.ticks.map((t) => (
            <span
              key={t}
              className="num absolute -translate-x-1/2 whitespace-nowrap"
              style={{ left: `${(t / scale.max) * 100}%`, ...(t === 0 ? { transform: 'none' } : {}), ...(t === scale.max ? { transform: 'translateX(-100%)' } : {}) }}
            >
              {formatLimit(t, display)}
              {t === scale.max && scale.clipped ? ' +' : ''}
            </span>
          ))}
        </div>
        <div className="mt-1">
          Yellow is a small offset and dark blue a large one. The cell limit is {formatLimit(limits.nucleus_um, display)} and the tissue limit {formatLimit(limits.tissue_um, display)}.
          {scale.clipped ? ' Windows above the top of the scale are drawn in the top colour.' : ''}
        </div>
      </div>
      <ul className="m-0 flex list-none flex-col gap-1 p-0">
        <li className="flex items-center gap-2">
          <span aria-hidden className="inline-block size-3.5 rounded-sm" style={{ background: rampColour(scale.max * 0.3, scale, colours.stops), outline: `1px solid ${colours.report}`, outlineOffset: '-1px' }} />
          Measured. A thin outline marks a report window, which decides the published number.
        </li>
        <li className="flex items-center gap-2">
          <span
            aria-hidden
            className="inline-block size-3.5 rounded-sm border"
            style={{ borderColor: colours.edge, background: `repeating-linear-gradient(45deg, ${colours.hatch} 0 1px, ${colours.ground} 1px 4px)` }}
          />
          Hatched: inconclusive, the layer could not be read here. Neither good nor bad.
        </li>
        <li className="flex items-center gap-2">
          <span aria-hidden className="inline-block size-3.5 rounded-sm border" style={{ borderColor: colours.edge, background: colours.ground }} />
          Empty: not measurable, fewer than {minPoints} points or no tissue.
        </li>
        <li className="flex items-center gap-2">
          <span aria-hidden className="inline-block size-3.5 rounded-sm" style={{ background: colours.ground, borderTop: `3px solid ${colours.unread}` }} />
          Heavy line: the edge of the largest connected unread area.
        </li>
      </ul>
    </div>
  );
};

export default MapLegend;
