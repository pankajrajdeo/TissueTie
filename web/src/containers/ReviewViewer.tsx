import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { PointBuffer } from '../api/endpoints';
import { url } from '../api/client';
import type { SectionDetail } from '../api/types';
import AppearancePanel, { type Appearance } from '../components/AppearancePanel';
import ViewerCanvas from '../components/ViewerCanvas';
import ViewerStatus from '../components/ViewerStatus';
import ViewerToolbar from '../components/ViewerToolbar';
import Notice from '../components/ui/Notice';
import { useElementSize } from '../hooks/useElementSize';
import { useThemeKey } from '../hooks/useThemeKey';
import { useViewer } from '../hooks/useViewer';
import { TileCache } from '../renderers/tileCache';
import type { Palette, Pin, Scene } from '../renderers/viewerDraw';
import { type Display } from '../utils/format';
import { type Landmark, nearestTransformed } from '../utils/landmarks';
import { type Matrix, type Point, apply, identity, sameMatrix } from '../utils/matrix';
import type { CompareMode, PointColour } from '../utils/settingsMap';
import { type Against, availableAgainst, buildSides } from '../utils/sides';
import { tokenColour } from '../utils/tokens';

const SNAP_UM = 30;

export interface Compare {
  mode: CompareMode;
  against: Against;
  showPoints: boolean;
}

interface Props {
  detail: SectionDetail;
  stored: PointBuffer | null;
  start: PointBuffer | null;
  loadingPoints: boolean;
  pointsError: string | null;
  delta: Matrix;
  marks: Landmark[];
  waiting: Point | null;
  picking: boolean;
  compare: Compare;
  appearance: Appearance;
  checkerUm: number;
  display: Display;
  shortcutPoints: string;
  onCompare: (c: Compare) => void;
  onAppearance: (a: Appearance) => void;
  onAppearanceReset: () => void;
  onPick: (um: Point, snapped: Point | null) => void;
}

const palette = (): Palette => ({
  stage: tokenColour('stage'),
  frame: tokenColour('border-strong'),
  divider: tokenColour('accent'),
  pinHe: tokenColour('accent'),
  pinCell: tokenColour('danger'),
  pinText: tokenColour('background')
});

const pointsBounds = (p: PointBuffer | null): [number, number, number, number] | null => {
  if (!p || !p.count) return null;
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (let i = 0; i < p.count; i++) {
    x0 = Math.min(x0, p.x[i]);
    x1 = Math.max(x1, p.x[i]);
    y0 = Math.min(y0, p.y[i]);
    y1 = Math.max(y1, p.y[i]);
  }
  return [x0, y0, x1, y1];
};

const ReviewViewer = (props: Props) => {
  const { detail, stored, start, delta, marks, waiting, picking, compare, appearance } = props;
  const [host, size] = useElementSize();
  const themeKey = useThemeKey();
  const [tick, setTick] = useState(0);
  const [failures, setFailures] = useState(0);
  const [swipe, setSwipe] = useState(0.5);
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const tiles = useRef<TileCache | null>(null);
  if (!tiles.current)
    tiles.current = new TileCache(
      () => setTick((t) => t + 1),
      () => setFailures((n) => n + 1)
    );
  useEffect(() => {
    tiles.current?.clear();
    setFailures(0);
  }, [detail.project, detail.section, detail.layer]);

  const image = detail.image && detail.image.displayable ? detail.image : null;
  const bounds = useMemo<[number, number, number, number] | null>(() => {
    if (image) return [0, 0, image.width * image.um_per_px, image.height * image.um_per_px];
    return pointsBounds(stored);
  }, [image, stored]);

  const boxHeight = useMemo(() => {
    if (!size.width) return null;
    if (!bounds) return 240;
    const aspect = (bounds[3] - bounds[1]) / Math.max(1e-9, bounds[2] - bounds[0]);
    const tall = typeof window === 'undefined' ? 600 : window.innerHeight * 0.62;
    return Math.round(Math.min(Math.max(size.width * aspect * 1.08, 170), Math.max(tall, 240)));
  }, [bounds, size.width]);

  const changed = !sameMatrix(delta, identity());
  const deltaOrNull = changed ? delta : null;
  const hasReference = !!detail.reference && !!image;
  const hasStart = !!detail.start && detail.start.matrix !== null;
  const options = availableAgainst(hasReference, hasStart);
  const against = options.includes(compare.against) ? compare.against : options[0];

  const sides = useMemo(
    () =>
      buildSides({
        mode: compare.mode,
        against,
        stored,
        start,
        delta: deltaOrNull,
        hasReference,
        showPoints: compare.showPoints
      }),
    [compare.mode, against, stored, start, deltaOrNull, hasReference, compare.showPoints]
  );

  const pins = useMemo<Pin[]>(
    () => [
      ...(waiting ? [{ at: waiting, label: 'H', filled: false }] : []),
      ...marks.flatMap((m, i) => [
        { at: m.heUm, label: `H${i + 1}`, filled: true },
        { at: apply(delta, m.baseUm), label: `C${i + 1}`, filled: true }
      ])
    ],
    [marks, waiting, delta]
  );

  const onPoint = useCallback(
    (um: Point) => {
      if (!picking) return;
      const snapped =
        waiting && stored ? nearestTransformed(stored.x, stored.y, delta, um, SNAP_UM) : null;
      props.onPick(um, waiting ? snapped : null);
    },
    [picking, waiting, stored, delta, props.onPick]
  );

  const swipeRef = useRef(swipe);
  swipeRef.current = swipe;
  const sizeRef = useRef(size);
  sizeRef.current = size;
  const gesture = useMemo(
    () => ({
      onPoint,
      swipe: {
        active: compare.mode === 'swipe' && sides.b !== null,
        x: () => swipeRef.current * sizeRef.current.width,
        set: setSwipe
      }
    }),
    [onPoint, compare.mode, sides.b]
  );
  const viewer = useViewer(bounds, size, gesture);

  const dpr = typeof window === 'undefined' ? 1 : Math.min(2, window.devicePixelRatio || 1);
  const colour = appearance.colour;
  const scene = useMemo<Scene | null>(() => {
    if (!size.width || !size.height) return null;
    const outlineLight = colour !== 'white' && colour !== 'yellow';
    return {
      size,
      dpr,
      view: viewer.view,
      image,
      referenceTiles: detail.reference ? url(detail.reference.tiles) : null,
      a: sides.a,
      b: sides.b,
      mode: compare.mode,
      swipe,
      checkerUm: props.checkerUm,
      style: {
        colour: tokenColour(`pt-${colour}`),
        opacity: appearance.opacity,
        scale: appearance.pointScale,
        outline: appearance.outline,
        outlineColour: outlineLight ? 'rgba(255,255,255,0.9)' : tokenColour('pt-black', 0.8),
        diameterUm: detail.points.diameter_um
      },
      pins,
      palette: palette(),
      tiles: tiles.current as TileCache
    };
  }, [size, dpr, viewer.view, image, detail.reference, sides, compare.mode, swipe, props.checkerUm, appearance, colour, pins, themeKey, tick, detail.points.diameter_um]);

  const sceneImage = useMemo(
    () => (scene && image ? { ...scene, image: { ...image, tiles: url(image.tiles) } } : scene),
    [scene, image]
  );

  const noImage = detail.image && !detail.image.displayable;
  const thinned = stored ? stored.total > stored.count : false;
  const label = `${detail.section}: tissue image${detail.points.count ? ` with ${detail.points.count} ${detail.unit}s drawn over it` : ''}`;

  return (
    <div className="card flex min-w-0 flex-col overflow-hidden">
      <div className="border-b border-border px-3 py-2">
        <ViewerToolbar
          mode={compare.mode}
          against={against}
          options={options}
          showPoints={compare.showPoints}
          appearanceOpen={appearanceOpen}
          shortcutPoints={props.shortcutPoints}
          onMode={(mode) => props.onCompare({ ...compare, mode })}
          onAgainst={(a) => props.onCompare({ ...compare, against: a })}
          onPoints={() => props.onCompare({ ...compare, showPoints: !compare.showPoints })}
          onAppearance={() => setAppearanceOpen((o) => !o)}
          onZoomIn={viewer.zoomIn}
          onZoomOut={viewer.zoomOut}
          onFit={viewer.fit}
        />
        {appearanceOpen ? (
          <div id="appearance" className="mt-3 border-t border-border pt-3">
            <AppearancePanel
              value={appearance}
              unitWord={detail.unit === 'cell' ? 'cells' : detail.unit === 'bin' ? 'bins' : 'spots'}
              onChange={props.onAppearance}
              onReset={props.onAppearanceReset}
            />
          </div>
        ) : null}
      </div>
      {noImage ? (
        <Notice tone="warn" className="m-3">
          This project’s data-use terms do not allow showing its images, so only the points are drawn.
        </Notice>
      ) : null}
      {failures > 0 && !noImage ? (
        <Notice tone="warn" className="m-3">
          Some image tiles did not load. The picture may have gaps.
        </Notice>
      ) : null}
      {props.pointsError ? (
        <Notice tone="error" className="m-3">
          Could not load the points. {props.pointsError}
        </Notice>
      ) : null}
      <div
        ref={host}
        className="relative h-[62vh] min-h-[160px] w-full bg-[hsl(var(--stage))]"
        style={boxHeight ? { height: boxHeight } : undefined}
      >
        <ViewerCanvas
          scene={sceneImage}
          label={label}
          cursor={picking ? 'crosshair' : 'grab'}
          attach={viewer.bind}
        />
        {!bounds ? (
          <p className="absolute inset-0 m-0 flex items-center justify-center px-6 text-center text-sm text-muted">
            There is no picture or point set to show for this section.
          </p>
        ) : null}
        {props.loadingPoints ? (
          <p role="status" className="absolute left-3 top-3 m-0 rounded-md bg-surface/90 px-2 py-1 text-xs text-muted">
            Loading points
          </p>
        ) : null}
      </div>
      {!props.loadingPoints && detail.points.count === 0 ? (
        <p role="status" className="m-0 border-t border-border bg-surface px-3 py-2 text-xs text-muted">
          This section has no molecular points to draw, so there is nothing to correct here.
        </p>
      ) : null}
      <ViewerStatus
        unit={detail.unit}
        diameterUm={detail.points.diameter_um}
        colour={colour as PointColour}
        shown={stored?.count ?? 0}
        total={stored?.total ?? detail.points.count}
        scale={viewer.view.scale}
        display={props.display}
        labels={sides.labels}
        mode={compare.mode}
        thinned={thinned}
      />
    </div>
  );
};

export default ReviewViewer;
