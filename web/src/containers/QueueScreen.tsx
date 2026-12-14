import { useCallback, useMemo, useState } from 'react';

import { exportFiles, proposeAgain } from '../api/endpoints';
import type { ExportKind, Pair, SectionRow, Tier } from '../api/types';
import BatchBar from '../components/BatchBar';
import JobBanner from '../components/JobBanner';
import QueueRows from '../components/QueueRows';
import QueueToolbar from '../components/QueueToolbar';
import TierCounts from '../components/TierCounts';
import TierGuide from '../components/TierGuide';
import EmptyState from '../components/ui/EmptyState';
import Notice from '../components/ui/Notice';
import { Spinner } from '../components/ui/Progress';
import { useJob, useResumeJob } from '../hooks/useJob';
import { useDisplay, useSettings } from '../hooks/useSettings';
import { useProject } from '../hooks/useProject';
import { useQueue } from '../hooks/useQueue';
import { planExport } from '../utils/exportGate';
import { plainMessage } from '../utils/sentences';
import { saveBlob } from '../utils/download';
import { plural } from '../utils/format';
import {
  NO_FILTER,
  applyFilter,
  countRows,
  groupsOf,
  nextToReview,
  pairKey,
  reasonCounts,
  sortByNeed,
  sortRows,
  type QueueFilter,
  type SortKey
} from '../utils/queue';
import { buildHash } from '../utils/route';
import { TIERS, tierUse } from '../utils/tiers';

const QueueScreen = ({ project }: { project: string }) => {
  const queue = useQueue(project);
  const info = useProject(project);
  const display = useDisplay();
  const { values } = useSettings();
  const [filter, setFilter] = useState<QueueFilter>(NO_FILTER);
  const [sort, setSort] = useState<SortKey>('need');
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const { reload } = queue;
  const job = useJob(
    useCallback(() => {
      reload();
    }, [reload])
  );
  useResumeJob(project, job.watch);

  const rows = queue.data?.rows ?? [];
  const limits = queue.data?.limits ?? info.data?.limits ?? { nucleus_um: 3, tissue_um: 28, region_um: 100 };
  const needSorted = useMemo(() => sortByNeed(rows), [rows]);
  const sorted = useMemo(() => sortRows(rows, sort), [rows, sort]);
  const reasons = useMemo(() => reasonCounts(rows), [rows]);
  const counts = useMemo(() => countRows(rows), [rows]);
  const shown = useMemo(() => applyFilter(sorted, filter), [sorted, filter]);
  const groups = useMemo(() => groupsOf(rows), [rows]);
  const multiLayer = new Set(rows.map((r) => r.layer)).size > 1;
  const next = nextToReview(needSorted);
  const kinds = ((values['export.kinds'] as ExportKind[] | undefined) ?? ['transforms', 'summary']);
  const tableFormat = (values['export.table_format'] as 'tsv' | 'csv') ?? 'tsv';

  const toggleTier = (tier: Tier) =>
    setFilter((f) => ({
      ...f,
      status: 'all',
      tiers: f.tiers.includes(tier) ? f.tiers.filter((t) => t !== tier) : [...f.tiers, tier]
    }));

  const toggle = (row: SectionRow) =>
    setSelected((s) => {
      const copy = new Set(s);
      const key = pairKey(row);
      if (copy.has(key)) copy.delete(key);
      else copy.add(key);
      return copy;
    });
  const toggleAll = (on: boolean) =>
    setSelected(on ? new Set(shown.map(pairKey)) : new Set());

  const picked = rows.filter((r) => selected.has(pairKey(r)));
  const chosen: Pair[] = picked.map((r) => ({ section: r.section, layer: r.layer }));
  const plan = planExport(picked);

  const runExport = async () => {
    setBusy(true);
    setFailure(null);
    try {
      const names: string[] = [];
      const forPairing: Pair[] = plan.send.map((r) => ({ section: r.section, layer: r.layer }));
      for (const kind of kinds) {
        if (kind !== 'summary' && !forPairing.length) continue;
        const file = await exportFiles(
          project,
          kind,
          kind === 'summary' ? tableFormat : undefined,
          kind === 'summary' ? chosen : forPairing
        );
        saveBlob(file.blob, file.name);
        names.push(file.name);
      }
      if (!names.length) throw new Error(`${plan.left[0]?.section ?? 'These sections'} is Not usable yet, so nothing was exported for pairing. Open it from the list and fix its placement first.`);
      setMessage(`Saved ${names.join(', ')} to your downloads for ${plural(chosen.length, 'section')}.${plan.sentence ? ` ${plan.sentence}` : ''}`);
    } catch (e) {
      setFailure(plainMessage((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  const runPropose = async () => {
    setBusy(true);
    setFailure(null);
    try {
      job.watch(await proposeAgain(project, chosen));
      setSelected(new Set());
    } catch (e) {
      setFailure(plainMessage((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  const hint = Object.fromEntries(TIERS.map((t) => [t, tierUse(t, limits)])) as Record<Tier, string>;
  const hrefFor = (r: SectionRow) =>
    buildHash({ screen: 'review', project, section: r.section, layer: r.layer });

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg">Sections</h1>
          <p className="m-0 mt-0.5 text-sm text-muted">
            {queue.data
              ? `${plural(counts.total, 'section')}. ${counts.needsPerson ? `${counts.needsPerson} need${counts.needsPerson === 1 ? 's' : ''} a person; the rest passed on measured error and need no click.` : 'Every section passed or has been reviewed.'}`
              : 'Loading the sections of this project.'}
          </p>
        </div>
        <div className="flex gap-2">
          <button type="button" className="btn btn-sm" onClick={reload} aria-label="Reload the list">
            Reload
          </button>
          {next ? (
            <a className="btn btn-primary" href={hrefFor(next)}>
              Review the next one             </a>
          ) : null}
        </div>
      </div>

      {job.job ? (
        <JobBanner job={job.job} error={job.error} onCancel={job.cancel} onDismiss={job.dismiss} />
      ) : null}
      {failure ? <Notice tone="error">{failure}</Notice> : null}
      {message ? (
        <Notice tone="info" action={<button type="button" className="btn btn-sm" onClick={() => setMessage(null)}>Dismiss</button>}>
          {message}
        </Notice>
      ) : null}

      {queue.loading && !queue.data ? (
        <div className="card flex justify-center p-12">
          <Spinner label="Loading sections" />
        </div>
      ) : queue.error && !queue.data ? (
        <Notice tone="error" action={<button type="button" className="btn btn-sm" onClick={reload}>Try again</button>}>
          Could not load the sections. {queue.error}
        </Notice>
      ) : rows.length === 0 ? (
        <div className="card">
          <EmptyState title="This project has no sections yet">
            Start an alignment from the Start page by giving a tissue image and its molecular files, or open a project
            folder that already has results.
          </EmptyState>
        </div>
      ) : (
        <>
          <TierCounts counts={counts} selected={filter.tiers} onToggle={toggleTier} hint={hint} />
          <TierGuide limits={limits} display={display} />
          <QueueToolbar filter={filter} counts={counts} groups={groups} reasons={reasons} sort={sort} onSort={setSort} onChange={setFilter} />
          {shown.length === 0 ? (
            <div className="card">
              <EmptyState
                title={filter.status === 'needs' && !filter.text && !filter.tiers.length && !filter.reason ? 'Nothing needs a person' : 'No section matches'}
                action={
                  <button type="button" className="btn" onClick={() => setFilter({ ...NO_FILTER, status: 'all' })}>
                    Show all {counts.total} sections
                  </button>
                }
              >
                {filter.status === 'needs' && !filter.text && !filter.tiers.length && !filter.reason
                  ? 'Every section either passed on measured error or has already been reviewed. You can still open any of them from the full list.'
                  : 'Try removing a filter or clearing the search.'}
              </EmptyState>
            </div>
          ) : (
            <QueueRows
              rows={shown}
              selected={selected}
              multiLayer={multiLayer}
              display={display}
              onToggle={toggle}
              onToggleAll={toggleAll}
              hrefFor={hrefFor}
            />
          )}
          {selected.size ? (
            <BatchBar
              count={selected.size}
              kinds={kinds}
              busy={busy}
              onExport={runExport}
              onPropose={runPropose}
              onClear={() => setSelected(new Set())}
              note={plan.sentence}
            />
          ) : null}
        </>
      )}
    </div>
  );
};

export default QueueScreen;
