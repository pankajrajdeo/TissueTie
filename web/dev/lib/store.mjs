import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ApiError } from './http.mjs';
import { compose, applyPoint, parseMatrix, correctionAbout, fitAffine, round } from './geometry.mjs';
import { prepareMeasure, measureAgainstTruth, evaluate } from './measure.mjs';
import { assess, cautionFor, verifiedSentences } from './windows.mjs';
import { JobQueue, JobFailure } from './jobs.mjs';
import { SettingsStore, PROPOSERS } from './settings.mjs';
import { parseImport } from './importer.mjs';
import { emptyQuality, loadRealQuality, qualityOf, residualMapOf } from './quality.mjs';

export const DATA_DIR = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'data');
const USER = 'local user';
const BUILD_TIME = '2026-12-10T16:00:00Z';
const USER_CONFIG = '/home/demo/.config/tissuetie/tissuetie.toml';
const SYNTH_KEYS = ['synthetic-visium-ok', 'synthetic-visium-shifted', 'synthetic-xenium-cells', 'synthetic-xenium-flipped'];
const PROPOSER_LABEL = Object.fromEntries(PROPOSERS.map((p) => [p.id, p.label]));
PROPOSER_LABEL.supplied = 'Supplied files';
const ALIASES = [
  { key: 'synthetic-xenium-proposed', from: 'synthetic-xenium-cells', unread: { rate: 0.04, blocks: [[0, 9, 0, 7]] }, proposedUnverified: true },
  { key: 'synthetic-visium-caution', from: 'synthetic-visium-ok', unread: { rate: 0.2, blocks: [] }, proposedUnverified: false },
];
const INFORMATION_ONLY = new Set(['pending', 'region_level']);

export const needsPerson = (status, tier, reasons) => {
  if (status === 'flagged') return true;
  if (status !== 'needs_review') return false;
  if (tier === 'pending' || tier === 'region_level') return true;
  return reasons.some((r) => !INFORMATION_ONLY.has(r.code));
};

const clone = (v) => structuredClone(v);
const nowIso = () => new Date().toISOString();
const readJson = (p) => JSON.parse(fs.readFileSync(p, 'utf8'));

function slug(text) {
  const s = String(text).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return s || 'project';
}

function loadListed() {
  return readJson(path.join(DATA_DIR, 'listed_sections.json')).map((r) => ({
    kind: 'listed',
    key: r.key,
    section: r.section,
    layer: r.layer,
    layerLabel: r.layer_label,
    unit: r.unit,
    platform: r.platform,
    diameter: r.diameter_um,
    subject: r.subject,
    group: r.group,
    nPoints: r.n_points,
    rec: r,
    quality: loadRealQuality(DATA_DIR)[r.key] ?? null,
    hasThumb: r.thumbnail,
    imageFile: r.image ? path.join(DATA_DIR, 'images', r.key + '.jpg') : null,
    thumbFile: r.thumbnail ? path.join(DATA_DIR, 'thumbs', r.key + '.jpg') : null,
    correctable: false,
    whyNot: 'This listing holds the recorded numbers of the section only, not its molecular points, so it cannot be corrected here. A project built by `tissuetie align` serves the points.',
  }));
}

function loadSynthetic() {
  const specs = [...SYNTH_KEYS.map((key) => ({ key, from: key, unread: null, proposedUnverified: false })), ...ALIASES];
  return specs.map(({ key, from, unread, proposedUnverified }) => {
    const meta = readJson(path.join(DATA_DIR, 'synthetic', from + '.json'));
    const buf = fs.readFileSync(path.join(DATA_DIR, 'synthetic', from + '.points.bin'));
    const n = meta.n;
    const layerX = new Float32Array(n);
    const layerY = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      layerX[i] = buf.readFloatLE(i * 4);
      layerY[i] = buf.readFloatLE((n + i) * 4);
    }
    const visium = meta.kind === 'visium';
    const unit = visium ? 'spot' : 'cell';
    const pictureFile = path.join(DATA_DIR, 'synthetic', from + '.picture.png');
    return {
      kind: 'synthetic',
      key,
      dataKey: from,
      unread,
      proposedUnverified,
      section: key,
      layer: visium ? 'visium_spots' : 'xenium_cells',
      layerLabel: visium ? 'Visium spots' : 'Xenium cells',
      unit,
      platform: visium ? 'visium' : 'xenium',
      diameter: visium ? 55 : 0,
      subject: 'synthetic',
      group: 'synthetic',
      nPoints: n,
      meta,
      layerX,
      layerY,
      prep: prepareMeasure(key, unit, layerX, layerY, meta.truth),
      legend: [{ code: 0, label: visium ? 'In tissue' : 'cells' }],
      hasThumb: true,
      thumbFile: path.join(DATA_DIR, 'thumbs', from + '.jpg'),
      pictureFile: fs.existsSync(pictureFile) ? pictureFile : null,
      correctable: true,
      whyNot: null,
    };
  });
}

function centroid(base, matrix) {
  let sx = 0;
  let sy = 0;
  const n = base.layerX.length;
  for (let i = 0; i < n; i++) {
    const [x, y] = applyPoint(matrix, base.layerX[i], base.layerY[i]);
    sx += x;
    sy += y;
  }
  return [round(sx / n, 3), round(sy / n, 3)];
}

function residualObject(meas, basis) {
  return {
    unseen_um: round(meas.unseen_um),
    fitted_um: round(meas.fitted_um),
    n_unseen: meas.n_unseen,
    n_fitted: meas.n_fitted,
    windows_unseen: meas.windows_unseen,
    null_um: round(meas.null_um),
    basis,
  };
}

const SYNTH_BASIS = 'points against the known true positions of this practice pair';
const SYNTH_NOTES = [];

function candidateRecord(base, spec, startResidual, limits, chosen) {
  const a = assess(base, spec.matrix, limits, measureAgainstTruth(base.prep, spec.matrix));
  const meas = a.meas;
  const tier = a.tier;
  return {
    id: spec.id,
    proposer: spec.proposer,
    label: PROPOSER_LABEL[spec.proposer],
    tier,
    fitted_um: round(meas.fitted_um),
    unseen_um: round(meas.unseen_um),
    n_unseen: meas.n_unseen,
    chosen,
    beat_start: spec.id === 'supplied' ? null : meas.unseen_um < startResidual,
    note: spec.note ?? null,
    matrix: spec.matrix,
  };
}

function initSynthetic(base, limits) {
  const meta = base.meta;
  const a = assess(base, meta.stored, limits, measureAgainstTruth(base.prep, meta.stored));
  const meas = a.meas;
  const tier = a.tier;
  const cautions = tier === 'tissue_verified' || tier === 'nucleus_verified' ? cautionFor(base, a.summary) : [];
  const proposed = base.proposedUnverified && tier === 'pending';
  const reason = proposed ? `${a.reason}; no candidate reached a tier` : a.reason;
  const ev = evaluate(tier, meas.unseen_um, limits, [], reason);
  const reasons = [...ev.reasons];
  if (proposed) reasons.push({ code: 'proposed_unverified', text: 'No candidate reached a tier, so the best-ranked placement is returned for review and has not been verified.' });
  for (const c of cautions) reasons.push({ code: 'caution', text: c });
  const startResidual = meas.unseen_um;
  const candidates = meta.candidates.map((c) => candidateRecord(base, c, startResidual, limits, c.chosen));
  return {
    matrix: clone(meta.stored),
    tier,
    residual_um: round(meas.unseen_um),
    fitted_um: round(meas.fitted_um),
    residual: residualObject(meas, SYNTH_BASIS),
    proposer: 'supplied',
    proposer_label: PROPOSER_LABEL.supplied,
    source: 'supplied',
    kind: 'affine',
    status: cautions.length || proposed ? 'needs_review' : ev.status,
    reasons,
    reason,
    proposed,
    cautions,
    decision: null,
    saved: null,
    candidates,
    cross_checks: [],
    start: { matrix: clone(meta.stored), tier, residual_um: round(meas.unseen_um), source: 'supplied' },
    notes: [...SYNTH_NOTES],
    changed_at: null,
    measured_at: BUILD_TIME,
    centre: centroid(base, meta.stored),
    improved: false,
    startResidual,
  };
}

const PROVENANCE = /fixture|research repo|stand-in/i;

function tierByError(residual, limits) {
  if (residual === null || residual === undefined) return 'pending';
  if (residual <= limits.tissue_um) return 'tissue_verified';
  return 'pending';
}

function listedReasons(r, tier, limits) {
  const residual = r.residual_um;
  if (residual === null || residual === undefined) return evaluate('pending', null, limits, []).reasons.map((x) => ({ ...x, code: 'not_measured' }));
  const base = evaluate(tier, residual, limits, r.cross_checks).reasons;
  if (tier !== 'pending' && r.research_tier === 'approximate')
    base.splice(base.findIndex((x) => x.code === 'checks_disagree') >= 0 ? base.findIndex((x) => x.code === 'checks_disagree') : base.length, 0, {
      code: 'marginal',
      text: `The nucleus check could not test cell-level accuracy on this section, so it cannot reach the ${limits.nucleus_um} µm cell-accurate tier. Accept it as tissue-accurate if the overlay looks right.`,
    });
  return base;
}

function initListed(base, limits) {
  const r = clone(base.rec);
  const tier = tierByError(r.residual_um, limits);
  const reasons = listedReasons(r, tier, limits);
  const decided = r.status === 'accepted' || r.status === 'flagged';
  const status = decided ? r.status : (tier === 'tissue_verified' || tier === 'nucleus_verified') && reasons.length === 0 ? 'verified' : 'needs_review';
  const candidates = r.candidates.map((c) => ({
    ...c,
    tier: c.chosen ? tier : c.unseen_um === null || c.unseen_um === undefined ? 'pending' : tierByError(c.unseen_um, limits),
  }));
  const start = r.start ? { ...r.start, tier: tierByError(r.start.residual_um, limits) } : r.start;
  return {
    matrix: r.matrix,
    tier,
    residual_um: r.residual_um,
    fitted_um: r.fitted_um,
    residual: r.residual,
    proposer: r.proposer,
    proposer_label: r.proposer_label,
    source: r.source,
    kind: r.kind,
    status,
    reasons,
    reason: reasons.find((x) => x.code === 'pending' || x.code === 'not_measured')?.text ?? null,
    proposed: false,
    cautions: [],
    decision: r.decision ? { ...r.decision, by: USER } : null,
    saved: null,
    candidates,
    cross_checks: r.cross_checks,
    start,
    notes: r.notes.filter((n) => !PROVENANCE.test(n)),
    changed_at: r.changed_at,
    measured_at: r.measured_at,
    centre: r.image ? [round((r.image.width * r.image.um_per_px) / 2, 3), round((r.image.height * r.image.um_per_px) / 2, 3)] : [0, 0],
    improved: false,
    startResidual: null,
  };
}

export class Store {
  constructor() {
    this.listed = loadListed();
    this.synthetic = loadSynthetic();
    this.settings = new SettingsStore();
    this.queue = new JobQueue();
    this.projects = [];
    const limits = this.settings.limits(null);
    this.addProject('listed-practice', 'Listed results', '/home/demo/projects/listed-practice', this.listed, limits);
    this.addProject('synthetic-practice', 'Synthetic practice', '/home/demo/projects/synthetic-practice', this.synthetic, limits);
  }

  addProject(id, name, projectPath, bases, limits) {
    const project = { id, name, path: projectPath, updatedAt: BUILD_TIME, sections: [] };
    for (const base of bases) project.sections.push(this.makeSection(base, limits));
    this.projects.push(project);
    return project;
  }

  makeSection(base, limits) {
    return { id: base.section, layer: base.layer, base, state: base.kind === 'listed' ? initListed(base, limits) : initSynthetic(base, limits) };
  }

  tick() {
    this.queue.tick();
  }

  project(id) {
    const p = this.projects.find((x) => x.id === id);
    if (!p) throw new ApiError('not_found', 'That project was not found.');
    return p;
  }

  section(project, s, l) {
    const sec = project.sections.find((x) => x.id === s && x.layer === l);
    if (!sec) throw new ApiError('not_found', 'That section was not found in this project.');
    return sec;
  }

  limits(project) {
    return this.settings.limits(project.id);
  }

  configFile(project) {
    return project ? `${project.path}/tissuetie.toml` : USER_CONFIG;
  }

  projectView(p) {
    const counts = { nucleus_verified: 0, tissue_verified: 0, region_level: 0, pending: 0, needs_review: 0 };
    const layers = [];
    const platforms = new Set();
    for (const sec of p.sections) {
      counts[sec.state.tier] += 1;
      if (needsPerson(sec.state.status, sec.state.tier, sec.state.reasons)) counts.needs_review += 1;
      platforms.add(sec.base.platform);
      if (!layers.find((x) => x.id === sec.layer)) layers.push({ id: sec.layer, unit: sec.base.unit, platform: sec.base.platform, label: sec.base.layerLabel });
    }
    return {
      id: p.id,
      name: p.name,
      path: p.path,
      platform: platforms.size === 1 ? [...platforms][0] : 'unknown',
      layers,
      n_sections: p.sections.length,
      counts,
      display_images: true,
      limits: this.limits(p),
      updated_at: p.updatedAt,
    };
  }

  projectList() {
    return this.projects.map((p) => this.projectView(p));
  }

  openProject(rawPath) {
    const wanted = String(rawPath ?? '').replace(/\/+$/, '');
    const p = this.projects.find((x) => x.path === wanted);
    if (!p) throw new ApiError('invalid', 'That folder does not hold a TissueTie project.');
    return this.projectView(p);
  }

  base(project, sec) {
    return `/api/projects/${encodeURIComponent(project.id)}/sections/${encodeURIComponent(sec.id)}/${encodeURIComponent(sec.layer)}`;
  }

  row(project, sec) {
    const s = sec.state;
    const b = sec.base;
    return {
      section: sec.id,
      layer: sec.layer,
      subject: b.subject,
      group: b.group,
      unit: b.unit,
      platform: b.platform,
      n_points: b.nPoints,
      tier: s.tier,
      residual_um: s.residual_um,
      fitted_um: s.fitted_um,
      proposer: s.proposer,
      proposer_label: s.proposer_label,
      source: s.source,
      kind: s.kind,
      status: s.status,
      reasons: s.reasons,
      reason: s.reason,
      next_steps: [],
      proposed_unverified: s.proposed,
      thumbnail: b.hasThumb ? `${this.base(project, sec)}/thumbnail.jpg` : null,
      changed_at: s.changed_at,
      has_residual_map: b.kind === 'synthetic',
    };
  }

  rows(project) {
    return { project: project.id, rows: project.sections.map((s) => this.row(project, s)), limits: this.limits(project) };
  }

  imageInfo(project, sec) {
    const b = sec.base;
    const info = b.kind === 'listed' ? b.rec.image : b.meta.image;
    if (!info) return null;
    return {
      width: info.width,
      height: info.height,
      um_per_px: info.um_per_px,
      tile_size: info.tile_size,
      levels: info.levels,
      tiles: `${this.base(project, sec)}/tiles/tissue/{z}/{x}/{y}.jpg`,
      displayable: info.displayable,
    };
  }

  assessment(project, sec) {
    const b = sec.base;
    return assess(b, sec.state.matrix, this.limits(project), measureAgainstTruth(b.prep, sec.state.matrix));
  }

  quality(project, sec) {
    const b = sec.base;
    if (b.kind === 'listed') return b.quality ? { ...emptyQuality(b.quality), orientation: b.quality.orientation, pixel_size: b.quality.pixel_size } : null;
    const a = this.assessment(project, sec);
    return qualityOf(b, sec.state.matrix, a, sec.state.cautions, verifiedSentences(b, sec.state.tier));
  }

  residualMap(project, sec) {
    const b = sec.base;
    if (b.kind !== 'synthetic') throw new ApiError('not_found', `${sec.id}: there is no residual map, because the molecular points of this listing are not loaded here.`);
    const info = b.meta.image;
    return residualMapOf(this.assessment(project, sec), [round(info.width * info.um_per_px, 3), round(info.height * info.um_per_px, 3)]);
  }

  detail(project, sec) {
    const s = sec.state;
    const b = sec.base;
    const synthetic = b.kind === 'synthetic';
    const candidates = s.candidates
      .map(({ matrix, ...c }) => c)
      .sort((x, y) => Number(y.tier !== 'pending') - Number(x.tier !== 'pending') || (x.unseen_um ?? 1e9) - (y.unseen_um ?? 1e9));
    const notes = [...s.notes];
    if (synthetic && b.meta.reference && s.source === 'manual')
      notes.push('The reference picture was made for the placement before this correction.');
    return {
      ...this.row(project, sec),
      project: project.id,
      matrix: s.matrix,
      centre_um: s.centre,
      residual: s.residual,
      start: s.start,
      candidates,
      cross_checks: s.cross_checks,
      decision: s.decision,
      saved: s.saved,
      image: this.imageInfo(project, sec),
      reference: synthetic && b.meta.reference ? { label: b.meta.reference.label, tiles: `${this.base(project, sec)}/tiles/reference/{z}/{x}/{y}.jpg` } : null,
      points: {
        url: `${this.base(project, sec)}/points`,
        count: synthetic ? b.nPoints : 0,
        diameter_um: b.diameter,
        unit: b.unit,
        legend: synthetic ? b.legend : [],
      },
      picture: synthetic && b.pictureFile ? `${this.base(project, sec)}/picture.png` : null,
      quality: this.quality(project, sec),
      residual_map: synthetic ? `${this.base(project, sec)}/residual_map` : null,
      correctable: b.correctable,
      why_not: b.whyNot,
      notes,
      limits: this.limits(project),
    };
  }

  pointsBuffer(sec, frame, m) {
    const b = sec.base;
    if (b.kind !== 'synthetic') return { buffer: Buffer.alloc(0), n: 0 };
    const s = sec.state;
    let matrix = frame === 'start' && s.start?.matrix ? s.start.matrix : s.matrix;
    if (m) matrix = compose(m, matrix);
    const n = b.layerX.length;
    const buffer = Buffer.alloc(n * 10);
    for (let i = 0; i < n; i++) {
      const [x, y] = applyPoint(matrix, b.layerX[i], b.layerY[i]);
      buffer.writeFloatLE(x, i * 4);
      buffer.writeFloatLE(y, (n + i) * 4);
      buffer.writeUInt16LE(0, n * 8 + i * 2);
    }
    return { buffer, n };
  }

  tileFile(project, sec, kind, z, x, y) {
    const b = sec.base;
    if (kind === 'tissue') {
      if (b.kind === 'listed') {
        if (!b.imageFile) return null;
        return z === 0 && x === 0 && y === 0 ? b.imageFile : null;
      }
      return path.join(DATA_DIR, 'tiles', b.dataKey, 'tissue', String(z), String(x), `${y}.jpg`);
    }
    if (b.kind !== 'synthetic' || !b.meta.reference) return null;
    const dirs = b.meta.reference.dirs;
    const dir = sec.state.improved && dirs.improved ? dirs.improved : dirs.initial;
    return path.join(DATA_DIR, 'tiles', b.dataKey, dir, String(z), String(x), `${y}.jpg`);
  }

  parseCorrection(sec, correction) {
    const bad = (message) => new ApiError('invalid', message, { correction: message });
    if (!correction || typeof correction !== 'object' || Array.isArray(correction)) throw bad('The correction must be an object.');
    const keys = Object.keys(correction);
    if ('matrix' in correction) {
      if (keys.length !== 1) throw bad('A matrix correction cannot be combined with another correction.');
      const m = parseMatrix(correction.matrix);
      if (!m) throw bad('The matrix must be two rows of three numbers and must not collapse the points.');
      return { matrix: m, replacement: true, nPairs: null, landmarkFit: null };
    }
    if ('landmarks' in correction) {
      if (keys.length !== 1) throw bad('A landmark correction cannot be combined with another correction.');
      const rows = correction.landmarks;
      const ok = Array.isArray(rows) && rows.every((r) => Array.isArray(r) && r.length === 4 && r.every((v) => typeof v === 'number' && Number.isFinite(v)));
      if (!ok) throw bad('Each landmark must be four numbers: layer x, layer y, tissue x, tissue y.');
      if (rows.length < 3) throw bad('At least three landmark pairs are needed.');
      const fit = fitAffine(rows);
      if (!fit) throw bad('The landmarks lie on one line or are too close together to fit a placement.');
      return { matrix: fit.matrix, replacement: true, nPairs: rows.length, landmarkFit: fit.rms };
    }
    for (const k of keys) if (!['nudge_um', 'flip', 'rotate_deg'].includes(k)) throw bad(`"${k}" is not a correction.`);
    if ('nudge_um' in correction) {
      const v = correction.nudge_um;
      if (!Array.isArray(v) || v.length !== 2 || !v.every((n) => typeof n === 'number' && Number.isFinite(n))) throw bad('The nudge must be two numbers in micrometres.');
    }
    if ('flip' in correction && correction.flip !== 'x' && correction.flip !== 'y') throw bad('The flip must be "x" or "y".');
    if ('rotate_deg' in correction && ![90, 180, 270].includes(correction.rotate_deg)) throw bad('The rotation must be 90, 180 or 270 degrees.');
    const matrix = compose(correctionAbout(correction, sec.state.centre), sec.state.matrix);
    return { matrix, replacement: false, nPairs: null, landmarkFit: null };
  }

  measurement(project, sec, parsed) {
    const limits = this.limits(project);
    const a = assess(sec.base, parsed.matrix, limits, measureAgainstTruth(sec.base.prep, parsed.matrix));
    const meas = a.meas;
    const tier = a.tier;
    return {
      meas,
      tier,
      assessed: a,
      view: {
        measured: true,
        reason: a.reason,
        tier,
        residual_um: round(meas.unseen_um),
        fitted_um: round(meas.fitted_um),
        n_unseen: meas.n_unseen,
        n_pairs: parsed.nPairs,
        landmark_fit_um: round(parsed.landmarkFit),
        matrix: parsed.matrix.map((r) => r.map((v) => round(v, 8))),
        current: { tier: sec.state.tier, residual_um: sec.state.residual_um },
      },
    };
  }

  requireCorrectable(sec) {
    if (!sec.base.correctable) throw new ApiError('refused', sec.base.whyNot);
  }

  preview(project, sec, body) {
    this.requireCorrectable(sec);
    const parsed = this.parseCorrection(sec, body?.correction);
    return this.measurement(project, sec, parsed).view;
  }

  importTransform(project, sec, body) {
    this.requireCorrectable(sec);
    const info = this.imageInfo(project, sec);
    const { matrix, format } = parseImport(body, info?.um_per_px);
    const parsed = { matrix, replacement: true, nPairs: null, landmarkFit: null };
    const { view } = this.measurement(project, sec, parsed);
    return { format, matrix: view.matrix, measurement: view };
  }

  applyStored(project, sec, matrix, meas, tier, patch, assessed) {
    const s = sec.state;
    const limits = this.limits(project);
    const ev = evaluate(tier, round(meas.unseen_um), limits, s.cross_checks, assessed?.reason ?? null);
    const cautions = tier === 'tissue_verified' || tier === 'nucleus_verified' ? cautionFor(sec.base, assessed.summary) : [];
    Object.assign(s, {
      matrix: matrix.map((r) => r.map((v) => round(v, 8))),
      tier,
      residual_um: round(meas.unseen_um),
      fitted_um: round(meas.fitted_um),
      residual: residualObject(meas, SYNTH_BASIS),
      status: cautions.length ? 'needs_review' : ev.status,
      reasons: [...ev.reasons, ...cautions.map((text) => ({ code: 'caution', text }))],
      reason: assessed?.reason ?? null,
      proposed: false,
      cautions,
      centre: centroid(sec.base, matrix),
      changed_at: nowIso(),
      measured_at: nowIso(),
      ...patch,
    });
    project.updatedAt = s.changed_at;
  }

  save(project, sec, body) {
    this.requireCorrectable(sec);
    if (body?.replace_warp !== undefined && typeof body.replace_warp !== 'boolean')
      throw new ApiError('invalid', 'replace_warp must be true or false.', { replace_warp: 'This must be true or false.' });
    const parsed = this.parseCorrection(sec, body?.correction);
    if (sec.state.kind === 'warp' && parsed.replacement && !body?.replace_warp)
      throw new ApiError('conflict', 'This section has a warp, and this correction would replace it with a rigid one.');
    const { meas, tier, view, assessed } = this.measurement(project, sec, parsed);
    for (const c of sec.state.candidates) c.chosen = false;
    this.applyStored(project, sec, parsed.matrix, meas, tier, {
      source: 'manual',
      proposer: null,
      proposer_label: null,
      decision: null,
      saved: { by: USER, at: nowIso() },
    }, assessed);
    view.current = { tier: sec.state.tier, residual_um: sec.state.residual_um };
    return { row: this.row(project, sec), measurement: view };
  }

  decide(project, sec, body) {
    const d = body?.decision;
    if (d !== 'accepted' && d !== 'flagged') throw new ApiError('invalid', 'The decision must be "accepted" or "flagged".', { decision: 'This must be "accepted" or "flagged".' });
    if (body.note !== undefined && body.note !== null && typeof body.note !== 'string') throw new ApiError('invalid', 'The note must be text.', { note: 'This must be text.' });
    const at = nowIso();
    sec.state.status = d;
    sec.state.decision = { by: USER, at, note: body.note ?? null };
    sec.state.changed_at = at;
    project.updatedAt = at;
    return { row: this.row(project, sec) };
  }

  startPropose(project, body) {
    const items = body?.items;
    if (!Array.isArray(items) || !items.length) throw new ApiError('invalid', 'Choose at least one section to propose again.', { items: 'This must be a list of sections.' });
    const picked = items.map((it) => {
      if (!it || typeof it.section !== 'string' || typeof it.layer !== 'string') throw new ApiError('invalid', 'Each item needs a section and a layer.', { items: 'Each item needs a section and a layer.' });
      return this.section(project, it.section, it.layer);
    });
    if (body.proposers !== undefined) throw new ApiError('invalid', 'Proposing again takes sections only; the ways of finding an alignment are not chosen per run.', { proposers: 'This is not taken.' });
    const order = PROPOSERS.map((p) => p.id);
    for (const job of this.queue.forProject(project.id)) {
      if (job.kind === 'propose' && (job.state === 'queued' || job.state === 'running') && job.items.some((j) => items.some((i) => i.section === j.section && i.layer === j.layer)))
        throw new ApiError('busy', 'One of these sections is already being proposed again.');
    }
    const limits = this.limits(project);
    const job = this.queue.create({
      kind: 'propose',
      project: project.id,
      items: items.map((i) => ({ section: i.section, layer: i.layer })),
      durationMs: 5000,
      stepIds: order,
      onDone: () => {
        if (picked.every((sec) => sec.base.kind === 'listed')) {
          const sec = picked[0];
          const s = sec.state;
          const number = s.residual_um === null ? 'no error was measured' : `its recorded error is ${s.residual_um < 100 ? s.residual_um.toFixed(1) : Math.round(s.residual_um)} µm on unseen tissue`;
          throw new JobFailure(`${sec.id}: the ${PROPOSER_LABEL[order[0]] ?? 'first'} step could not run, because this section's molecular points are not loaded on this computer and ${number}, against a ${limits.tissue_um} µm tissue limit. Add the points to the project folder and propose again, or open the section and correct it by hand.`);
        }
        for (const sec of picked) this.finishPropose(project, sec);
      },
    });
    return this.queue.view(job);
  }

  finishPropose(project, sec) {
    const s = sec.state;
    const b = sec.base;
    const limits = this.limits(project);
    if (b.kind === 'listed') {
      const text = 'Proposed again: nothing changed, because this section has no molecular points to re-measure.';
      if (!s.notes.includes(text)) s.notes.push(text);
      return;
    }
    const startResidual = s.startResidual;
    for (const spec of b.meta.extra) {
      const cand = candidateRecord(b, spec, startResidual, limits, false);
      const idx = s.candidates.findIndex((c) => c.id === cand.id);
      if (idx >= 0) s.candidates[idx] = cand;
      else s.candidates.push(cand);
    }
    const allPending = s.candidates.every((c) => c.tier === 'pending');
    for (const c of s.candidates) {
      if (c.id === 'supplied') continue;
      if (c.chosen) continue;
      c.note = allPending ? `Tried ${s.candidates.length} ways of aligning; none passed the limits.` : c.beat_start ? c.note : 'Dropped: it did not beat the starting placement.';
    }
    if (allPending) {
      const sup = s.candidates.find((c) => c.id === 'supplied');
      if (sup) sup.note = `Tried ${s.candidates.length} ways of aligning; none passed the limits.`;
      const text = `Tried ${s.candidates.length} ways of aligning; none passed the limits.`;
      if (!s.notes.includes(text)) s.notes.push(text);
    }
    const better = b.meta.extra.find((e) => e.improves);
    if (better && s.source !== 'manual') {
      const cand = s.candidates.find((c) => c.id === better.id);
      if (cand && cand.unseen_um < s.residual_um && cand.tier !== 'pending') {
        for (const c of s.candidates) c.chosen = false;
        cand.chosen = true;
        cand.note = 'Kept: it beat the starting placement on unseen tissue.';
        const assessed = assess(b, better.matrix, limits, measureAgainstTruth(b.prep, better.matrix));
        const meas = assessed.meas;
        this.applyStored(project, sec, better.matrix, meas, cand.tier, {
          source: 'proposed',
          proposer: better.proposer,
          proposer_label: PROPOSER_LABEL[better.proposer],
          decision: null,
          improved: true,
        }, assessed);
        return;
      }
    }
    s.changed_at = nowIso();
    project.updatedAt = s.changed_at;
  }

  createProject(body) {
    const fields = {};
    if (!body || typeof body !== 'object' || Array.isArray(body)) throw new ApiError('invalid', 'The request must be a new project.');
    if (typeof body.name !== 'string' || !body.name.trim()) fields.name = 'Give the project a name.';
    if (typeof body.folder !== 'string' || !body.folder.trim().startsWith('/')) fields.folder = 'Give the full path of the project folder.';
    if (!Array.isArray(body.sections) || !body.sections.length) fields.sections = 'Add at least one section.';
    else
      body.sections.forEach((s, i) => {
        if (!s || typeof s.tissue_image !== 'string' || !s.tissue_image) fields[`sections.${i}.tissue_image`] = 'Choose the tissue image.';
        if (!s || !Array.isArray(s.molecular) || !s.molecular.length || !s.molecular.every((m) => typeof m === 'string')) fields[`sections.${i}.molecular`] = 'Choose the molecular files.';
      });
    if (Object.keys(fields).length) throw new ApiError('invalid', 'The new project is not complete.', fields);
    const folder = body.folder.trim().replace(/\/+$/, '');
    if (this.projects.some((p) => p.path === folder)) throw new ApiError('conflict', 'A project already exists in that folder.');
    let id = slug(body.name);
    for (let n = 2; this.projects.some((p) => p.id === id); n++) id = `${slug(body.name)}-${n}`;
    const project = { id, name: body.name.trim(), path: folder, updatedAt: nowIso(), sections: [] };
    this.projects.push(project);
    const items = this.synthetic.map((b) => ({ section: b.section, layer: b.layer }));
    const job = this.queue.create({
      kind: 'align_new',
      project: id,
      items,
      durationMs: 6000,
      stepIds: ['supplied', 'image_features', 'footprint', 'nucleus_density'],
      onDone: () => {
        const limits = this.limits(project);
        project.sections = this.synthetic.map((b) => this.makeSection(b, limits));
        project.updatedAt = nowIso();
      },
    });
    return { project: this.projectView(project), job: this.queue.view(job) };
  }

  jobView(id) {
    const job = this.queue.find(id);
    if (!job) throw new ApiError('not_found', 'That job was not found.');
    return this.queue.view(job);
  }

  cancelJob(id) {
    const job = this.queue.find(id);
    if (!job) throw new ApiError('not_found', 'That job was not found.');
    return this.queue.view(this.queue.cancel(job));
  }

  projectJobs(project) {
    return { jobs: this.queue.forProject(project.id).map((j) => this.queue.view(j)) };
  }
}
