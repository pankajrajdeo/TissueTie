import { useEffect, useMemo, useState } from 'react';

import { getResidualMap, pairPath } from '../api/endpoints';
import type { Limits, ResidualMap, SectionRow } from '../api/types';
import { useThemeKey } from '../hooks/useThemeKey';
import { useCapabilities } from '../hooks/useCapabilities';
import { mapColours, svgBlob } from '../renderers/figureExport';
import { buildMapsFigure } from '../renderers/residualMapDraw';
import { saveBlob } from '../utils/download';
import { type Display, plural } from '../utils/format';
import { mapScale } from '../utils/residualMap';
import { plainMessage } from '../utils/sentences';
import { sortByNeed } from '../utils/queue';
import MapLegend from './MapLegend';
import ResidualMapView from './ResidualMapView';
import Notice from './ui/Notice';
import Panel from './ui/Panel';
import { Spinner } from './ui/Progress';

const MOST = 12;

interface Props {
  project: string;
  rows: SectionRow[];
  limits: Limits;
  display: Display;
  stamp: string | null;
  title: string;
}

const slug = (s: string) => s.replace(/[^A-Za-z0-9._-]+/g, '_') || 'project';

const ReportMaps = ({ project, rows, limits, display, stamp, title }: Props) => {
  const caps = useCapabilities();
  const theme = useThemeKey();
  const colours = useMemo(() => mapColours(), [theme]);
  const mapped = useMemo(() => sortByNeed(rows.filter((r) => r.has_residual_map)), [rows]);
  const shown = mapped.slice(0, MOST);
  const ids = shown.map((r) => `${r.section}/${r.layer}/${r.changed_at ?? ''}/${r.tier}/${r.residual_um}`).join('|');
  const [maps, setMaps] = useState<{ row: SectionRow; map: ResidualMap }[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    if (!caps.residual_map || !shown.length) {
      setMaps(null);
      return;
    }
    let alive = true;
    setMaps(null);
    setFailure(null);
    Promise.all(shown.map(async (row) => ({ row, map: await getResidualMap(`${pairPath(project, row.section, row.layer)}/residual_map`) })))
      .then((m) => alive && setMaps(m))
      .catch((e: Error) => alive && setFailure(plainMessage(e.message)));
    return () => {
      alive = false;
    };
  }, [project, ids, caps.residual_map]);

  const scale = useMemo(() => (maps ? mapScale(maps.map((m) => m.map), limits) : null), [maps, limits.nucleus_um, limits.tissue_um, limits.region_um]);
  if (!caps.residual_map || !mapped.length) return null;

  const save = () => {
    if (!maps || !scale) return;
    const fig = buildMapsFigure(
      maps.map((m) => ({ title: `${m.row.section}${new Set(maps.map((x) => x.row.layer)).size > 1 ? ` · ${m.row.layer}` : ''}`, map: m.map })),
      scale,
      limits,
      mapColours('light'),
      { title: `${title}: where the error is`, subtitle: `${plural(maps.length, 'section')} with a residual map, drawn on one colour scale`, stamp },
      display
    );
    saveBlob(svgBlob(fig.svg), `${slug(title)}_residual_maps.svg`);
  };

  return (
    <Panel
      id="maps"
      title="Where the error is"
      action={
        <button type="button" className="btn btn-sm" disabled={!maps} onClick={save}>
          Maps (SVG)
        </button>
      }
    >
      {failure ? (
        <Notice tone="error">{failure}</Notice>
      ) : !maps || !scale ? (
        <Spinner label="Drawing the error maps" />
      ) : (
        <div className="flex flex-col gap-4">
          <p className="m-0 text-xs text-muted">
            One colour scale for every map, so they can be compared. Hatched windows are unread. {mapped.length > MOST ? `The ${MOST} sections that need a person most are shown of ${mapped.length} with a map.` : `${plural(mapped.length, 'section')} with a map.`}
          </p>
          <ul className="m-0 grid list-none grid-cols-[minmax(0,1fr)] gap-4 p-0 sm:grid-cols-2 lg:grid-cols-3">
            {maps.map((m, i) => (
              <li key={`${m.row.section}/${m.row.layer}`} className="min-w-0">
                <div className="mb-1 text-sm font-medium">{m.row.section}</div>
                <ResidualMapView map={m.map} scale={scale} limits={limits} display={display} label={`Residual map of ${m.row.section}`} id={`rp-${i}`} legend={false} />
              </li>
            ))}
          </ul>
          <MapLegend scale={scale} colours={colours} limits={limits} minPoints={maps[0].map.min_points} windowUm={maps[0].map.window_um} display={display} />
        </div>
      )}
    </Panel>
  );
};

export default ReportMaps;
