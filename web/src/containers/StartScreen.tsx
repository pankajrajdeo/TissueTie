import { useCallback, useRef, useState } from 'react';

import { createProject, listProjects, openProject } from '../api/endpoints';
import type { Job } from '../api/types';
import JobBanner from '../components/JobBanner';
import PathField from '../components/PathField';
import RecentProjects from '../components/RecentProjects';
import SectionInputBlock from '../components/SectionInputBlock';
import Notice from '../components/ui/Notice';
import Panel from '../components/ui/Panel';
import { Spinner } from '../components/ui/Progress';
import { type SectionInput, emptySection } from '../hooks/useDetection';
import { useJob } from '../hooks/useJob';
import { useRequest } from '../hooks/useRequest';
import { nameFromPath } from '../utils/platform';
import type { Route } from '../utils/route';

const StartScreen = ({ go }: { go: (r: Route) => void }) => {
  const recent = useRequest(() => listProjects(), []);
  const [openPath, setOpenPath] = useState('');
  const [opening, setOpening] = useState(false);
  const [openError, setOpenError] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [folder, setFolder] = useState('');
  const [sections, setSections] = useState<SectionInput[]>([emptySection()]);
  const [ready, setReady] = useState<boolean[]>([false]);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const created = useRef<string | null>(null);

  const onFinished = useCallback(
    (job: Job) => {
      if (job.state === 'done' && created.current) go({ screen: 'queue', project: created.current });
    },
    [go]
  );
  const job = useJob(onFinished);

  const open = async () => {
    setOpening(true);
    setOpenError(null);
    try {
      const project = await openProject(openPath.trim());
      go({ screen: 'queue', project: project.id });
    } catch (e) {
      setOpenError((e as Error).message);
    } finally {
      setOpening(false);
    }
  };

  const suggestedName = name.trim() || nameFromPath(sections[0].tissue_image) || '';
  const allReady = sections.every((_, i) => ready[i]) && folder.trim() !== '' && suggestedName !== '';

  const start = async () => {
    setStarting(true);
    setStartError(null);
    try {
      const result = await createProject({
        name: suggestedName,
        folder: folder.trim(),
        sections: sections.map((s) => ({
          name: null,
          tissue_image: s.tissue_image.trim(),
          molecular: s.molecular.map((m) => m.trim()).filter(Boolean),
          reference_image: s.reference_image.trim() || undefined,
          alignment_file: s.alignment_file.trim() || undefined
        }))
      });
      created.current = result.project.id;
      job.watch(result.job);
    } catch (e) {
      setStartError((e as Error).message);
    } finally {
      setStarting(false);
    }
  };

  const running = job.job && (job.job.state === 'queued' || job.job.state === 'running');

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6">
      <div>
        <h1 className="text-lg">Line up tissue images with molecular data</h1>
        <p className="m-0 mt-1 max-w-2xl text-sm text-muted">
          TissueTie proposes how a tissue image and its spots, bins or cells fit together, measures the error on tissue
          it did not fit on, accepts the sections that pass, and brings the rest to you.
        </p>
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="flex flex-col gap-5">
          <Panel id="open" title="Open a project">
            <div className="flex flex-col gap-4">
              {recent.loading && !recent.data ? (
                <Spinner label="Looking for your projects" />
              ) : recent.error && !recent.data ? (
                <Notice tone="error" action={<button type="button" className="btn btn-sm" onClick={recent.reload}>Try again</button>}>
                  Could not reach the backend. {recent.error}
                </Notice>
              ) : recent.data && recent.data.projects.length ? (
                <RecentProjects projects={recent.data.projects} />
              ) : (
                <p className="m-0 text-sm text-muted">No project yet. Start one on the right, or open a folder.</p>
              )}
              <form
                className="flex flex-col gap-2 border-t border-border pt-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  void open();
                }}
              >
                <PathField
                  required
                  label="A project folder"
                  allow="folder"
                  value={openPath}
                  placeholder="/path/to/project"
                  hint="A folder TissueTie has written results to before."
                  onChange={setOpenPath}
                />
                <button type="submit" className="btn self-start" disabled={!openPath.trim() || opening}>
                  {opening ? 'Opening…' : 'Open it'}
                </button>
                {openError ? <p role="alert" className="m-0 text-sm text-danger">{openError}</p> : null}
              </form>
            </div>
          </Panel>
        </div>
        <Panel id="new" title="Start a new alignment">
          <form
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (allReady) void start();
            }}
          >
            {running ? (
              <JobBanner job={job.job!} error={job.error} onCancel={job.cancel} onDismiss={job.dismiss} />
            ) : job.job ? (
              <JobBanner job={job.job} error={job.error} onCancel={job.cancel} onDismiss={job.dismiss} />
            ) : null}
            <label className="flex flex-col gap-1">
              <span className="text-sm font-medium">Project name</span>
              <input
                className="field-input"
                value={name}
                placeholder={nameFromPath(sections[0].tissue_image) || 'for example, Lung IPF slides'}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <PathField
              required
              label="Save results in this folder"
              allow="folder"
              value={folder}
              placeholder="/path/to/new-project-folder"
              hint="TissueTie writes the alignments and a tissuetie.toml here. Your images and data are not changed."
              onChange={setFolder}
            />
            {sections.map((s, i) => (
              <SectionInputBlock
                key={i}
                index={i}
                total={sections.length}
                value={s}
                onChange={(v) => setSections((all) => all.map((x, j) => (j === i ? v : x)))}
                onRemove={() => {
                  setSections((all) => all.filter((_, j) => j !== i));
                  setReady((r) => r.filter((_, j) => j !== i));
                }}
                onDetected={(r) => setReady((all) => (all[i] === r ? all : all.map((x, j) => (j === i ? r : x)).concat(all.length <= i ? [r] : [])))}
              />
            ))}
            <button
              type="button"
              className="btn btn-quiet self-start"
              onClick={() => {
                setSections((all) => [...all, emptySection()]);
                setReady((r) => [...r, false]);
              }}
            >
              Add another section
            </button>
            {startError ? <Notice tone="error">{startError}</Notice> : null}
            <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
              <button type="submit" className="btn btn-primary" disabled={!allReady || starting || !!running}>
                {starting ? 'Starting…' : 'Align'}
              </button>
              <span className="text-xs text-muted">
                {allReady
                  ? 'Everything was read. Alignment runs on this computer; you can leave this page.'
                  : 'Available once every file is found and a folder and name are set.'}
              </span>
            </div>
          </form>
        </Panel>
      </div>
    </div>
  );
};

export default StartScreen;
