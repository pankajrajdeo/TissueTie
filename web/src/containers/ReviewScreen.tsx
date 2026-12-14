import { Keyboard } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';

import { proposeAgain } from '../api/endpoints';
import type { SectionRow } from '../api/types';
import { type Appearance } from '../components/AppearancePanel';
import DecisionPanel from '../components/DecisionPanel';
import JobBanner from '../components/JobBanner';
import ImportControl from '../components/ImportControl';
import LandmarkPanel from '../components/LandmarkPanel';
import MeasureCard from '../components/MeasureCard';
import ResidualMapPanel from '../components/ResidualMapPanel';
import SectionExport from '../components/SectionExport';
import ShortcutSheet from '../components/ShortcutSheet';
import TierBadge, { ProposedTag, StatusText } from '../components/TierBadge';
import TransformTools from '../components/TransformTools';
import TriedPanel from '../components/TriedPanel';
import Notice from '../components/ui/Notice';
import Panel from '../components/ui/Panel';
import { Spinner } from '../components/ui/Progress';
import { plainMessage } from '../utils/sentences';
import { useJob } from '../hooks/useJob';
import { usePoints } from '../hooks/usePoints';
import { useQueue } from '../hooks/useQueue';
import { useReview } from '../hooks/useReview';
import { useDisplay, useSettings } from '../hooks/useSettings';
import { useShortcuts } from '../hooks/useShortcuts';
import {
  describeShift,
  flipHorizontal,
  flipVertical,
  rotate90,
  translation
} from '../utils/matrix';
import { neighbour, sortByNeed } from '../utils/queue';
import { buildHash } from '../utils/route';
import {
  type CompareMode,
  nudgeStepOf,
  overlayOf,
  shortcutsOf
} from '../utils/settingsMap';
import { availableAgainst } from '../utils/sides';
import ReviewViewer, { type Compare } from './ReviewViewer';

interface Props {
  project: string;
  section: string;
  layer: string;
  onNavigate: (hash: string) => void;
}

const COMPARE_ORDER: CompareMode[] = ['overlay', 'checkerboard', 'swipe'];

const ReviewScreen = ({ project, section, layer, onNavigate }: Props) => {
  const { values } = useSettings();
  const display = useDisplay();
  const overlay = useMemo(() => overlayOf(values), [values]);
  const keys = useMemo(() => shortcutsOf(values), [values]);
  const queue = useQueue(project);
  const [row, setRow] = useState<SectionRow | null>(null);
  const review = useReview(project, section, layer, setRow);
  const { detail } = review;
  const [appearance, setAppearance] = useState<Appearance>({
    pointScale: overlay.pointScale,
    opacity: overlay.opacity,
    colour: overlay.colour,
    outline: overlay.outline
  });
  const [compare, setCompare] = useState<Compare>({
    mode: overlay.compare,
    against: 'reference',
    showPoints: true
  });
  const [picking, setPicking] = useState(false);
  const [help, setHelp] = useState(false);
  const [proposeFailure, setProposeFailure] = useState<string | null>(null);
  const [step, setStep] = useState(nudgeStepOf(values));
  const job = useJob(useCallback(() => review.reload(), [review.reload]));
  const wantStart = compare.mode !== 'overlay' && compare.against === 'start';
  const stored = usePoints(detail, 'stored');
  const start = usePoints(detail, 'start', wantStart);

  useEffect(() => {
    setAppearance({
      pointScale: overlay.pointScale,
      opacity: overlay.opacity,
      colour: overlay.colour,
      outline: overlay.outline
    });
  }, [overlay]);
  useEffect(() => setStep(nudgeStepOf(values)), [values]);
  useEffect(() => {
    setPicking(false);
    setRow(null);
    setProposeFailure(null);
  }, [section, layer]);
  useEffect(() => {
    if (!detail) return;
    const ok = availableAgainst(!!detail.reference, !!detail.start?.matrix);
    setCompare((c) => (ok.includes(c.against) ? c : { ...c, against: ok[0] }));
  }, [detail?.section, detail?.layer]);

  const rows = queue.data?.rows;
  const sorted = useMemo(() => sortByNeed(rows ?? []), [rows]);
  const me = { section, layer };
  const prev = neighbour(sorted, me, -1);
  const next = neighbour(sorted, me, 1);
  const position = sorted.findIndex((r) => r.section === section && r.layer === layer);
  const hrefFor = (r: SectionRow) => buildHash({ screen: 'review', project, section: r.section, layer: r.layer });

  const usable = detail?.correctable === true;
  const canSave = usable && review.changed && review.measure?.measured === true && !review.measuring;
  const saveHint = !detail
    ? null
    : !usable
      ? detail.why_not
      : !review.changed
        ? 'Move, flip or turn the points, or pick landmark pairs, to make a correction.'
        : review.measure && !review.measure.measured
          ? (review.measure.reason ?? 'This correction could not be measured, so it cannot be saved.')
          : null;

  const propose = useCallback(async () => {
    setProposeFailure(null);
    try {
      job.watch(await proposeAgain(project, [{ section, layer }]));
    } catch (e) {
      setProposeFailure(plainMessage((e as Error).message));
    }
  }, [project, section, layer, job.watch]);

  const centre = review.centre;
  const nudge = (dx: number, dy: number) => review.apply(translation(dx, dy));
  const cycleCompare = () =>
    setCompare((c) => ({ ...c, mode: COMPARE_ORDER[(COMPARE_ORDER.indexOf(c.mode) + 1) % COMPARE_ORDER.length] }));
  const go = (r: SectionRow | null) => r && onNavigate(hrefFor(r));

  useShortcuts(keys, {
    nudge: (dx, dy, big) => usable && nudge(dx * step * (big ? 5 : 1), dy * step * (big ? 5 : 1)),
    actions: {
      flip_x: () => usable && review.apply(flipHorizontal(centre)),
      flip_y: () => usable && review.apply(flipVertical(centre)),
      rotate_cw: () => usable && review.apply(rotate90(centre, true)),
      rotate_ccw: () => usable && review.apply(rotate90(centre, false)),
      reset: () => {
        review.reset();
        setPicking(false);
      },
      save: () => canSave && void review.save(),
      accept: () => void review.decide('accepted'),
      flag: () => void review.decide('flagged'),
      propose: () => void propose(),
      compare: cycleCompare,
      points: () => setCompare((c) => ({ ...c, showPoints: !c.showPoints })),
      landmarks: () => usable && detail?.kind !== 'warp' && setPicking((p) => !p),
      next: () => go(next),
      previous: () => go(prev),
      help: () => setHelp(true)
    }
  });

  const shown: SectionRow | null = row ?? detail;
  const shift = review.base && review.current ? describeShift(review.base, review.current) : '';

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
          <a className="btn btn-quiet btn-sm -ml-2" href={buildHash({ screen: 'queue', project })}>
            Sections
          </a>
          <h1 className="min-w-0 truncate text-lg">{section}</h1>
          {shown ? <TierBadge tier={shown.tier} /> : null}
          {shown?.proposed_unverified && !review.changed ? <ProposedTag /> : null}
          {shown ? <StatusText status={shown.status} /> : null}
          {detail && queue.data && new Set(queue.data.rows.map((r) => r.layer)).size > 1 ? (
            <span className="text-xs text-muted">{layer}</span>
          ) : null}
        </div>
        <div className="flex items-center gap-1.5">
          {position >= 0 ? (
            <span className="num mr-1 whitespace-nowrap text-xs text-muted">
              {position + 1} of {sorted.length}
            </span>
          ) : null}
          <a
            className="btn btn-sm"
            aria-disabled={!prev}
            href={prev ? hrefFor(prev) : undefined}
            style={prev ? undefined : { opacity: 0.5, pointerEvents: 'none' }}
          >
            Previous <span className="kbd">{keys.previous.toUpperCase()}</span>
          </a>
          <a
            className="btn btn-sm"
            aria-disabled={!next}
            href={next ? hrefFor(next) : undefined}
            style={next ? undefined : { opacity: 0.5, pointerEvents: 'none' }}
          >
            Next <span className="kbd">{keys.next.toUpperCase()}</span>           </a>
          <button type="button" className="btn btn-sm" onClick={() => setHelp(true)} aria-label="Keyboard shortcuts">
            <Keyboard className="size-4" aria-hidden />
            <span className="kbd">{keys.help}</span>
          </button>
        </div>
      </div>

      {review.error ? <Notice tone="error">{plainMessage(review.error)}</Notice> : null}
      {proposeFailure ? (
        <Notice tone="error" action={<button type="button" className="btn btn-sm" onClick={() => setProposeFailure(null)}>Dismiss</button>}>
          {proposeFailure}
        </Notice>
      ) : null}
      {job.job ? <JobBanner job={job.job} error={job.error} onCancel={job.cancel} onDismiss={job.dismiss} /> : null}
      {review.loading && !detail ? (
        <div className="card flex h-[50vh] items-center justify-center">
          <Spinner label="Opening the section" />
        </div>
      ) : !detail ? (
        <Notice
          tone="error"
          action={
            <a className="btn btn-sm" href={buildHash({ screen: 'queue', project })}>
              Back to the list
            </a>
          }
        >
          This section could not be opened.
        </Notice>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem] lg:grid-rows-[auto_1fr]">
          <div className="min-w-0 lg:col-start-1 lg:row-start-1">
            <ReviewViewer
              detail={detail}
              stored={stored.points}
              start={start.points}
              loadingPoints={stored.loading}
              pointsError={stored.error ?? start.error}
              delta={review.delta}
              marks={review.marks}
              waiting={review.waiting}
              picking={picking}
              compare={compare}
              appearance={appearance}
              checkerUm={overlay.checkerUm}
              display={display}
              shortcutPoints={keys.points}
              onCompare={setCompare}
              onAppearance={setAppearance}
              onAppearanceReset={() =>
                setAppearance({
                  pointScale: overlay.pointScale,
                  opacity: overlay.opacity,
                  colour: overlay.colour,
                  outline: overlay.outline
                })
              }
              onPick={review.pick}
            />
          </div>
          <div className="flex min-w-0 flex-col gap-4 lg:col-start-2 lg:row-span-2 lg:row-start-1">
            <Panel id="decide" title="Decide" className="lg:sticky lg:top-3 lg:z-10">
              <DecisionPanel
                detail={{ ...detail, status: shown?.status ?? detail.status }}
                canSave={canSave}
                saveHint={saveHint}
                busy={review.busy}
                proposing={!!job.job && (job.job.state === 'running' || job.job.state === 'queued')}
                outcome={review.outcome}
                keys={keys}
                onSave={() => void review.save()}
                onAccept={() => void review.decide('accepted')}
                onFlag={() => void review.decide('flagged')}
                onPropose={() => void propose()}
              />
            </Panel>
            <Panel id="measure" title="How good is it">
              <MeasureCard
                detail={detail}
                measure={review.measure}
                measuring={review.measuring}
                changed={review.changed}
                display={display}
              />
            </Panel>
            <SectionExport detail={{ ...detail, tier: shown?.tier ?? detail.tier, reasons: shown?.reasons ?? detail.reasons }} />
            <Panel
              id="correct"
              title={
                <span className="flex items-center gap-2">
                  Correct it
                </span>
              }
            >
              <div className="flex flex-col gap-5">
                {!usable ? <Notice tone="info">{detail.why_not ?? 'This section cannot be corrected.'}</Notice> : null}
                <TransformTools
                  step={step}
                  steps={[1, 5, 20, 50]}
                  disabled={!usable}
                  changed={review.changed}
                  shift={shift}
                  keys={keys}
                  onStep={setStep}
                  onNudge={nudge}
                  onFlip={(axis) => review.apply(axis === 'x' ? flipHorizontal(centre) : flipVertical(centre))}
                  onRotate={(cw) => review.apply(rotate90(centre, cw))}
                  onReset={() => {
                    review.reset();
                    setPicking(false);
                  }}
                />
                <div className="border-t border-border pt-4">
                  <ImportControl
                    project={project}
                    section={section}
                    layer={layer}
                    disabled={!usable}
                    onMatrix={review.startFromMatrix}
                  />
                </div>
                <div className="border-t border-border pt-4">
                  <LandmarkPanel
                    picking={picking}
                    waiting={review.waiting !== null}
                    marks={review.marks}
                    residuals={review.residuals}
                    canFit={review.canFit && usable}
                    disabled={!usable}
                    display={display}
                    shortcut={keys.landmarks}
                    disabledReason={
                      detail.kind === 'warp'
                        ? 'A landmark fit would replace this section’s bend with a flat fit, so it is not offered here. Nudge, flip and turn still work.'
                        : null
                    }
                    onToggle={() => setPicking((p) => !p)}
                    onRemove={review.removeMark}
                    onFit={review.fit}
                  />
                </div>
              </div>
            </Panel>
          </div>
          <div className="flex min-w-0 flex-col gap-4 lg:col-start-1 lg:row-start-2">
            <ResidualMapPanel detail={detail} limits={detail.limits} display={display} />
            <Panel id="tried" title="What the automatic step tried">
              <TriedPanel detail={detail} display={display} />
            </Panel>
          </div>
        </div>
      )}
      <ShortcutSheet open={help} map={keys} onClose={() => setHelp(false)} />
    </div>
  );
};

export default ReviewScreen;
