import { useMemo } from 'react';

import type { Limits, ResidualMap } from '../api/types';
import { mapColours } from '../renderers/figureExport';
import { drawMap } from '../renderers/residualMapDraw';
import { useThemeKey } from '../hooks/useThemeKey';
import { type Display } from '../utils/format';
import { type MapScale, mapCounts } from '../utils/residualMap';
import MapLegend from './MapLegend';

interface Props {
  map: ResidualMap;
  scale: MapScale;
  limits: Limits;
  display: Display;
  label: string;
  id: string;
  legend?: boolean;
}

const ResidualMapView = ({ map, scale, limits, display, label, id, legend = true }: Props) => {
  const theme = useThemeKey();
  const colours = useMemo(() => mapColours(), [theme]);
  const svg = useMemo(() => drawMap(map, scale, colours, id, display), [map, scale, colours, id, display]);
  const c = mapCounts(map);
  return (
    <div className="flex flex-col gap-3">
      <div
        className="overflow-hidden rounded-sm border border-border [&>svg]:block [&>svg]:h-auto [&>svg]:w-full"
        role="img"
        aria-label={`${label}: ${c.measured} windows measured, ${c.inconclusive} inconclusive, ${c.notMeasurable} not measurable`}
        dangerouslySetInnerHTML={{ __html: svg }}
      />
      {legend ? (
        <MapLegend scale={scale} colours={colours} limits={limits} minPoints={map.min_points} windowUm={map.window_um} display={display} />
      ) : null}
    </div>
  );
};

export default ResidualMapView;
