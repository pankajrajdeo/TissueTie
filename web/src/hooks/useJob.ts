import { useCallback, useEffect, useRef, useState } from 'react';

import { cancelJob, getJob, listProjectJobs } from '../api/endpoints';
import type { Job } from '../api/types';

const LIVE = ['queued', 'running'];
export const isLive = (job: Job | null) => !!job && LIVE.includes(job.state);

export const useJob = (onFinished?: (job: Job) => void) => {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const finished = useRef(onFinished);
  finished.current = onFinished;

  const watch = useCallback((next: Job) => {
    setError(null);
    setJob(next);
  }, []);

  useEffect(() => {
    if (!job || !isLive(job)) return;
    const id = job.id;
    const timer = setTimeout(async () => {
      try {
        const fresh = await getJob(id);
        setJob(fresh);
        if (!isLive(fresh)) finished.current?.(fresh);
      } catch (e) {
        setError((e as Error).message);
      }
    }, 1000);
    return () => clearTimeout(timer);
  }, [job]);

  const cancel = useCallback(async () => {
    if (!job) return;
    try {
      setJob(await cancelJob(job.id));
    } catch (e) {
      setError((e as Error).message);
    }
  }, [job]);

  const dismiss = useCallback(() => setJob(null), []);
  return { job, error, watch, cancel, dismiss };
};

export const useResumeJob = (
  project: string | null,
  watch: (job: Job) => void
) => {
  useEffect(() => {
    if (!project) return;
    let alive = true;
    listProjectJobs(project)
      .then(({ jobs }) => {
        const live = jobs.find((j) => isLive(j));
        if (alive && live) watch(live);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [project, watch]);
};
