import { useMemo } from 'react';

import { getResidualMap } from '../api/endpoints';
import type { Limits, SectionDetail } from '../api/types';
import { useCapabilities } from '../hooks/useCapabilities';
import { useRequest } from '../hooks/useRequest';
import { type Display } from '../utils/format';
import { mapCounts, mapScale } from '../utils/residualMap';
import { mapColours } from '../renderers/figureExport';
import { useThemeKey } from '../hooks/useThemeKey';
import MapLegend from './MapLegend';
import ResidualMapView from './ResidualMapView';
import Notice from './ui/Notice';
import Panel from './ui/Panel';
import { Spinner } from './ui/Progress';

const ResidualMapPanel = ({ detail, limits, display }: { detail: SectionDetail; limits: Limits; display: Display }) => {
  const caps = useCapabilities();
  const theme = useThemeKey();
  const colours = useMemo(() => mapColours(), [theme]);
  const url = caps.residual_map && detail.residual_map ? detail.residual_map : null;
  const map = useRequest(url ? () => getResidualMap(url) : null, [url, JSON.stringify(detail.matrix)]);
  const scale = useMemo(() => (map.data ? mapScale([map.data], limits) : null), [map.data, limits.nucleus_um, limits.tissue_um, limits.region_um]);
  if (!url) return null;
  const c = map.data ? mapCounts(map.data) : null;
  return (
    <Panel id="residual-map" title="Where the error is">
      {map.loading && !map.data ? (
        <Spinner label="Drawing the error map" />
      ) : map.error || !map.data || !scale ? (
        <Notice tone="error">{map.error ?? `${detail.section}: the error map could not be drawn. Reload the section.`}</Notice>
      ) : (
        <div className="flex flex-col gap-3">
          <p className="m-0 text-xs text-muted">
            {c!.measured} of {c!.windows} windows are measured, {c!.inconclusive} are inconclusive (hatched) and {c!.notMeasurable} are not
            measurable (empty). A hatched window is unread, not good and not bad. A patch of large offset in one corner says the
            placement is off there, not everywhere.
          </p>
          <div className="grid items-start gap-4 md:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
            <ResidualMapView map={map.data} scale={scale} limits={limits} display={display} label={`Residual map of ${detail.section}`} id={`rm-${detail.section}`} legend={false} />
            <MapLegend scale={scale} colours={colours} limits={limits} minPoints={map.data.min_points} windowUm={map.data.window_um} display={display} />
          </div>
        </div>
      )}
    </Panel>
  );
};

export default ResidualMapPanel;
