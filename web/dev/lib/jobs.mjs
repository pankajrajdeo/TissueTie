export class JobFailure extends Error {}

export class JobQueue {
  constructor() {
    this.jobs = [];
    this.counter = 0;
  }

  create({ kind, project, items, durationMs, stepIds, onDone }) {
    this.counter += 1;
    const job = {
      id: `job-${this.counter}`,
      kind,
      project,
      items,
      durationMs,
      stepIds,
      onDone,
      startedAt: Date.now(),
      state: 'queued',
      finishedAt: null,
      error: null,
    };
    this.jobs.unshift(job);
    return job;
  }

  tick() {
    const now = Date.now();
    for (const job of this.jobs) {
      if (job.state !== 'queued' && job.state !== 'running') continue;
      const elapsed = now - job.startedAt;
      if (elapsed >= job.durationMs) {
        try {
          job.onDone(job);
          job.state = 'done';
        } catch (e) {
          job.state = 'failed';
          job.error = e instanceof JobFailure ? e.message : `${job.items[0]?.section ?? 'This job'}: the ${job.stepIds[0] ?? 'first'} step stopped before it finished, with no number to report. Run it again; if it stops again, open the section and correct it by hand.`;
        }
        job.finishedAt = new Date().toISOString();
      } else job.state = elapsed < 300 ? 'queued' : 'running';
    }
  }

  find(id) {
    this.tick();
    return this.jobs.find((j) => j.id === id) ?? null;
  }

  forProject(project) {
    this.tick();
    return this.jobs.filter((j) => j.project === project);
  }

  cancel(job) {
    this.tick();
    if (job.state === 'queued' || job.state === 'running') {
      job.state = 'cancelled';
      job.finishedAt = new Date().toISOString();
    }
    return job;
  }

  view(job) {
    const total = job.items.length;
    let done = 0;
    let step = null;
    let message = null;
    if (job.state === 'done') {
      done = total;
      message = job.kind === 'align_new' ? 'The first alignment is finished.' : 'Proposing again is finished.';
    } else if (job.state === 'cancelled' || job.state === 'failed') {
      done = Math.min(total, Math.floor(((job.finishedAt ? Date.parse(job.finishedAt) : Date.now()) - job.startedAt) / job.durationMs * total));
      message = job.state === 'cancelled' ? 'This job was cancelled.' : job.error;
    } else {
      const frac = Math.min(0.999, (Date.now() - job.startedAt) / job.durationMs);
      done = Math.min(total - 1, Math.floor(frac * total));
      const idx = Math.min(job.stepIds.length - 1, Math.floor(frac * job.stepIds.length));
      step = job.stepIds[idx];
      message = `${STEP_TEXT[step] ?? 'Working'} on section ${done + 1} of ${total}`;
    }
    return {
      id: job.id,
      kind: job.kind,
      project: job.project,
      state: job.state,
      progress: { done, total, step, message },
      started_at: new Date(job.startedAt).toISOString(),
      finished_at: job.finishedAt,
      items: job.items,
      error: job.error,
    };
  }
}

const STEP_TEXT = {
  supplied: 'Measuring the supplied alignment',
  image_features: 'Matching image features',
  footprint: 'Fitting the tissue outline',
  nucleus_density: 'Searching nucleus density',
};
