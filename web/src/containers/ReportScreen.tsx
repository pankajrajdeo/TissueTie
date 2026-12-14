import { useMemo, useState } from 'react';

import { exportFiles } from '../api/endpoints';
import type { SectionRow } from '../api/types';
import MethodsParagraph from '../components/MethodsParagraph';
import ReportMaps from '../components/ReportMaps';
import { MethodTable, ReviewTable } from '../components/ReportTables';
import StatTiles from '../components/StatTiles';
import EmptyState from '../components/ui/EmptyState';
import Notice from '../components/ui/Notice';
import Panel from '../components/ui/Panel';
import { Spinner } from '../components/ui/Progress';
import { useDisplay, useSettings } from '../hooks/useSettings';
import { useProject } from '../hooks/useProject';
import { useQueue } from '../hooks/useQueue';
import { buildFigure } from '../renderers/reportFigure';
import { figurePalette, pdfBlob, screenPalette, svgBlob } from '../renderers/figureExport';
import { saveBlob } from '../utils/download';
import { formatWhen, plural } from '../utils/format';
import { DEFAULT_LIMITS, limitsStamp, methodsParagraph } from '../utils/methods';
import { buildReport } from '../utils/report';
import { plainMessage } from '../utils/sentences';
import { buildHash } from '../utils/route';

const slug = (s: string) => s.replace(/[^A-Za-z0-9._-]+/g, '_') || 'project';

const ReportScreen = ({ project }: { project: string }) => {
  const queue = useQueue(project);
  const info = useProject(project);
  const display = useDisplay();
  const { values, response } = useSettings();
  const [busy, setBusy] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const figureFormat = (values['export.figure_format'] as 'svg' | 'pdf') ?? 'svg';
  const tableFormat = (values['export.table_format'] as 'tsv' | 'csv') ?? 'tsv';

  const rows = queue.data?.rows ?? [];
  const limits = queue.data?.limits ?? { nucleus_um: 3, tissue_um: 28, region_um: 100 };
  const report = useMemo(() => buildReport(rows, limits), [rows, limits.nucleus_um, limits.tissue_um, limits.region_um]);
  const defaults = useMemo(
    () => ({
      nucleus_um: Number(response?.defaults['limits.nucleus_um'] ?? DEFAULT_LIMITS.nucleus_um),
      tissue_um: Number(response?.defaults['limits.tissue_um'] ?? DEFAULT_LIMITS.tissue_um),
      region_um: Number(response?.defaults['limits.region_um'] ?? DEFAULT_LIMITS.region_um)
    }),
    [response]
  );
  const stamp = limitsStamp(limits, defaults, display);
  const methods = useMemo(() => {
    const units = [...new Set(rows.map((r) => r.unit))].map((u) => (u === 'cell' ? 'nucleus' : u));
    return methodsParagraph(
      report,
      limits,
      {
        unitNoun: units.length ? units.join(' or ') : 'point',
        allowWarp: values['methods.allow_warp'] !== false,
        warps: rows.filter((r) => r.kind === 'warp').length,
        defaults
      },
      display
    );
  }, [report, rows, values, defaults, display, limits.nucleus_um, limits.tissue_um, limits.region_um]);
  const title = info.data?.name ?? project;
  const subtitle = `${plural(report.counts.total, 'section')}${info.data ? ` · ${formatWhen(info.data.updated_at)}` : ''}`;
  const screen = useMemo(
    () => buildFigure(report, { title, subtitle, limits, stamp }, screenPalette(), display),
    [report, title, subtitle, stamp, limits.nucleus_um, limits.tissue_um, limits.region_um, display]
  );

  const run = async (name: string, job: () => Promise<void>) => {
    setBusy(name);
    setFailure(null);
    try {
      await job();
    } catch (e) {
      setFailure(plainMessage((e as Error).message));
    } finally {
      setBusy(null);
    }
  };

  const saveFigure = (format: 'svg' | 'pdf') =>
    run(`fig-${format}`, async () => {
      const fig = buildFigure(report, { title, subtitle, limits, stamp }, figurePalette('light'), display);
      const blob = format === 'svg' ? svgBlob(fig.svg) : await pdfBlob(fig.svg, fig.width, fig.height);
      saveBlob(blob, `${slug(title)}_alignment_report.${format}`);
    });

  const saveTable = () =>
    run('table', async () => {
      const file = await exportFiles(project, 'summary', tableFormat);
      saveBlob(file.blob, file.name);
    });

  const hrefFor = (r: SectionRow) => buildHash({ screen: 'review', project, section: r.section, layer: r.layer });
  const other = figureFormat === 'svg' ? 'pdf' : 'svg';

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg">Report</h1>
          <p className="m-0 mt-0.5 text-sm text-muted">
            How well every section of this project lines up, ready to put in a methods section or a supplement.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn btn-primary" disabled={!rows.length || busy !== null} onClick={() => void saveFigure(figureFormat)}>
            Figure ({figureFormat.toUpperCase()})
          </button>
          <button type="button" className="btn" disabled={!rows.length || busy !== null} onClick={() => void saveFigure(other)}>
            {other.toUpperCase()}
          </button>
          <button type="button" className="btn" disabled={!rows.length || busy !== null} onClick={() => void saveTable()}>
            Table ({tableFormat.toUpperCase()})
          </button>
        </div>
      </div>
      {failure ? <Notice tone="error">{failure}</Notice> : null}
      {queue.loading && !queue.data ? (
        <div className="card flex justify-center p-12"><Spinner label="Loading the report" /></div>
      ) : queue.error && !queue.data ? (
        <Notice tone="error" action={<button type="button" className="btn btn-sm" onClick={queue.reload}>Try again</button>}>
          Could not load the report. {queue.error}
        </Notice>
      ) : rows.length === 0 ? (
        <div className="card">
          <EmptyState title="Nothing to report yet">A report needs at least one aligned section.</EmptyState>
        </div>
      ) : (
        <>
          <StatTiles report={report} display={display} />
          {stamp ? <Notice tone="warn">{stamp}</Notice> : null}
          <Panel id="figure" title="Figure">
            <div
              className="overflow-x-auto rounded-md border border-border [&>svg]:block [&>svg]:h-auto [&>svg]:w-full"
              role="img"
              aria-label={`Report figure for ${title}: sections by tier, error distribution and methods`}
              dangerouslySetInnerHTML={{ __html: screen.svg }}
            />
            <p className="m-0 mt-2 text-xs text-muted">
              The exported file is vector with real text, drawn in the light colours so it prints well. The numbers
              are the ones shown here.
            </p>
          </Panel>
          <ReportMaps project={project} rows={rows} limits={limits} display={display} stamp={stamp} title={title} />
          <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
            <Panel id="review-list" title={`Sections that need a person (${report.review.length})`}>
              {report.review.length ? (
                <ReviewTable rows={report.review} display={display} hrefFor={hrefFor} />
              ) : (
                <p className="m-0 text-sm text-muted">None. Every section passed on measured error or has been reviewed.</p>
              )}
            </Panel>
            <Panel id="methods-text" title="Methods paragraph">
              <MethodsParagraph text={methods} />
            </Panel>
            <Panel id="methods" title="Method behind each alignment">
              <MethodTable methods={report.methods} />
            </Panel>
          </div>
        </>
      )}
    </div>
  );
};

export default ReportScreen;
