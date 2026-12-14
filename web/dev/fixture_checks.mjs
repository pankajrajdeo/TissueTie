const base = (process.argv[2] ?? 'http://127.0.0.1:8787').replace(/\/+$/, '');

const ROW = ['section', 'layer', 'subject', 'group', 'unit', 'platform', 'n_points', 'tier', 'residual_um', 'fitted_um', 'proposer', 'proposer_label', 'source', 'kind', 'status', 'reasons', 'reason', 'next_steps', 'proposed_unverified', 'thumbnail', 'changed_at', 'has_residual_map'];
const DETAIL = [...ROW, 'project', 'matrix', 'centre_um', 'residual', 'start', 'candidates', 'cross_checks', 'decision', 'saved', 'image', 'reference', 'points', 'picture', 'correctable', 'why_not', 'notes', 'limits', 'quality', 'residual_map'];
const PROJECT = ['id', 'name', 'path', 'platform', 'layers', 'n_sections', 'counts', 'display_images', 'limits', 'updated_at'];
const JOB = ['id', 'kind', 'project', 'state', 'progress', 'started_at', 'finished_at', 'items', 'error'];
const MEASUREMENT = ['measured', 'reason', 'tier', 'residual_um', 'fitted_um', 'n_unseen', 'n_pairs', 'landmark_fit_um', 'matrix', 'current'];
const CANDIDATE = ['id', 'proposer', 'label', 'tier', 'fitted_um', 'unseen_um', 'n_unseen', 'chosen', 'beat_start', 'note'];
const FIELD = ['key', 'group', 'label', 'description', 'type', 'unit', 'default'];
const SETTINGS = ['scope', 'file', 'values', 'defaults', 'fields', 'available'];
const DETECTION = ['platform', 'unit', 'ready', 'files', 'tissue_um_per_px', 'problems'];
const TIERS = ['nucleus_verified', 'tissue_verified', 'region_level', 'pending'];
const SETTING_KEYS = ['limits.nucleus_um', 'limits.tissue_um', 'limits.region_um', 'methods.components', 'overlay.point_scale', 'overlay.opacity', 'overlay.colour', 'overlay.outline', 'overlay.compare', 'overlay.checker_um', 'review.nudge_step_um', 'display.length_unit', 'display.number_format', 'display.theme', 'display.density', 'export.kinds', 'export.table_format', 'export.figure_format', 'methods.allow_warp'];
const SHORTCUT_ACTIONS = ['next', 'previous', 'accept', 'flag', 'save', 'reset', 'propose', 'flip_x', 'flip_y', 'rotate_cw', 'rotate_ccw', 'compare', 'points', 'landmarks', 'help'];

let failures = 0;
const results = [];

async function call(method, path, body, headers = {}) {
  const res = await fetch(base + path, {
    method,
    headers: body === undefined ? headers : { 'Content-Type': 'application/json', ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const buf = Buffer.from(await res.arrayBuffer());
  const type = res.headers.get('content-type') ?? '';
  let json = null;
  if (type.includes('application/json')) json = JSON.parse(buf.toString('utf8'));
  return { status: res.status, headers: res.headers, buf, json };
}

function need(obj, keys, label = 'object') {
  if (obj === null || typeof obj !== 'object') throw new Error(`${label} is not an object`);
  const missing = keys.filter((k) => !(k in obj));
  if (missing.length) throw new Error(`${label} lacks ${missing.join(', ')}`);
}

function expect(cond, message) {
  if (!cond) throw new Error(message);
}

async function step(name, fn) {
  try {
    const note = await fn();
    results.push(true);
    console.log(`PASS  ${name}${note ? `  (${note})` : ''}`);
  } catch (e) {
    failures += 1;
    results.push(false);
    console.log(`FAIL  ${name}: ${e.message}`);
  }
}

function errorShape(r, status, code) {
  expect(r.status === status, `status ${r.status}, wanted ${status}`);
  need(r.json, ['error'], 'body');
  need(r.json.error, ['code', 'message'], 'error');
  expect(r.json.error.code === code, `code ${r.json.error.code}, wanted ${code}`);
}

async function waitJob(id, limitMs = 15000) {
  const t0 = Date.now();
  for (;;) {
    const r = await call('GET', `/api/jobs/${id}`);
    if (r.json.state !== 'queued' && r.json.state !== 'running') return r.json;
    if (Date.now() - t0 > limitMs) throw new Error('the job did not finish in time');
    await new Promise((res) => setTimeout(res, 500));
  }
}

const enc = encodeURIComponent;
const smokeFolder = `/home/demo/projects/smoke-test-${Date.now()}`;
const A = 'listed-practice';
const B = 'synthetic-practice';
const sectionPath = (p, s, l) => `/api/projects/${enc(p)}/sections/${enc(s)}/${enc(l)}`;
const SYN = [
  ['synthetic-visium-ok', 'visium_spots'],
  ['synthetic-visium-shifted', 'visium_spots'],
  ['synthetic-xenium-cells', 'xenium_cells'],
  ['synthetic-xenium-flipped', 'xenium_cells'],
];

await step('GET /api/server', async () => {
  const r = await call('GET', '/api/server');
  expect(r.status === 200, `status ${r.status}`);
  need(r.json, ['name', 'version', 'config_file', 'user_config_file']);
  expect(r.json.name === 'tissuetie', 'name');
  expect(r.json.development && r.json.development.title && r.json.development.notes.length > 0, 'the fixture says it is a fixture here');
});

await step('GET /api/projects', async () => {
  const r = await call('GET', '/api/projects');
  need(r.json, ['projects']);
  expect(r.json.projects.length >= 2, 'fewer than two projects');
  for (const p of r.json.projects) need(p, PROJECT, 'project');
  const a = r.json.projects.find((p) => p.id === A);
  const sum = TIERS.reduce((n, t) => n + a.counts[t], 0);
  expect(a.n_sections === 12 && sum === 12, `project A has ${a.n_sections} pairs, tier sum ${sum}`);
  return `A tiers ${TIERS.map((t) => `${t} ${a.counts[t]}`).join(', ')}; needs_review ${a.counts.needs_review}`;
});

await step('GET /api/projects/{p}', async () => {
  const r = await call('GET', `/api/projects/${B}`);
  need(r.json, PROJECT, 'project');
  expect(r.json.n_sections === 6, 'B should have 6 pairs');
  const m = await call('GET', '/api/projects/nope');
  errorShape(m, 404, 'not_found');
});

await step('POST /api/projects/open', async () => {
  const ok = await call('POST', '/api/projects/open', { path: '/home/demo/projects/listed-practice' });
  need(ok.json, PROJECT, 'project');
  expect(ok.json.id === A, 'wrong project');
  const bad = await call('POST', '/api/projects/open', { path: '/home/demo/elsewhere' });
  errorShape(bad, 400, 'invalid');
});

await step('POST /api/projects/inspect', async () => {
  const v = await call('POST', '/api/projects/inspect', {
    tissue_image: '/home/demo/images/lung_a_he.tif',
    molecular: ['/home/demo/sections/visium_run1/spatial/tissue_positions.csv', '/home/demo/sections/visium_run1/spatial/scalefactors_json.json', '/home/demo/sections/visium_run1/filtered_feature_bc_matrix.h5'],
  });
  need(v.json, DETECTION, 'detection');
  expect(v.json.platform === 'visium' && v.json.unit === 'spot' && v.json.ready === true, `visium ${JSON.stringify(v.json.problems)}`);
  const x = await call('POST', '/api/projects/inspect', { tissue_image: '/home/demo/images/lung_b_he.tif', molecular: ['/home/demo/xenium_run3/cells.parquet', '/home/demo/xenium_run3/experiment.xenium'], alignment_file: '/home/demo/xenium_run3/run3_imagealignment.csv' });
  expect(x.json.platform === 'xenium' && x.json.unit === 'cell', 'xenium');
  const hd = await call('POST', '/api/projects/inspect', { tissue_image: '/home/demo/images/lung_c_he.svs', molecular: ['/home/demo/sections/visium_hd_run2/binned_outputs/square_002um'] });
  expect(hd.json.platform === 'visium_hd' && hd.json.unit === 'bin', 'visium_hd');
  const miss = await call('POST', '/api/projects/inspect', { tissue_image: '/home/demo/missing/lung.tif', molecular: ['/home/demo/xenium_run3/cells.parquet'] });
  expect(miss.status === 200 && miss.json.ready === false && miss.json.problems.length > 0 && miss.json.files.some((f) => f.ok === false), 'missing file');
  const bad = await call('POST', '/api/projects/inspect', { molecular: 'x' });
  errorShape(bad, 400, 'invalid');
});

await step('GET /api/files', async () => {
  const home = await call('GET', '/api/files?path=');
  need(home.json, ['path', 'parent', 'entries']);
  expect(home.json.path === '/home/demo' && home.json.parent === '/home', 'home path');
  const sub = await call('GET', '/api/files?path=' + enc('/home/demo/sections/visium_run1/spatial'));
  need(sub.json.entries[0], ['name', 'kind', 'size', 'role'], 'entry');
  expect(sub.json.entries.some((e) => e.role === 'positions'), 'positions role');
  errorShape(await call('GET', '/api/files?path=' + enc('/private/secret')), 404, 'not_found');
});

await step('GET /api/projects/{p}/sections', async () => {
  const a = await call('GET', `/api/projects/${A}/sections`);
  need(a.json, ['project', 'rows', 'limits']);
  need(a.json.limits, ['nucleus_um', 'tissue_um', 'region_um'], 'limits');
  expect(a.json.rows.length === 12, `${a.json.rows.length} rows`);
  for (const row of a.json.rows) {
    need(row, ROW, `row ${row.section}`);
    expect(TIERS.includes(row.tier), 'tier');
    if (row.tier !== 'pending') expect(row.residual_um !== null, `${row.section} has a tier without a residual`);
  }
  const real = a.json.rows.filter((r) => r.group !== 'synthetic');
  expect(real.length === 12 && a.json.rows.length === 12, `${real.length} real pairs of ${a.json.rows.length}`);
  const limits = a.json.limits;
  for (const row of a.json.rows) {
    if (row.residual_um === null) continue;
    const want = row.residual_um <= limits.tissue_um ? 'tissue_verified' : 'pending';
    expect(row.tier === want, `${row.section}: ${row.residual_um} um is shown as ${row.tier}, the limits give ${want}`);
  }
  const text = JSON.stringify(a.json.rows);
  expect(!/fixture|research repository|stand-in/i.test(text), 'product text mentions the fixture or the research repository');
  const statuses = new Set(a.json.rows.map((r) => r.status));
  expect(['verified', 'needs_review', 'accepted', 'flagged'].every((s) => statuses.has(s)), 'not every status is present');
  return `${real.length} real; statuses ${[...statuses].join(', ')}`;
});

await step('GET .../sections/{s}/{l} (real and synthetic)', async () => {
  const real = await call('GET', sectionPath(A, 'listed-03', 'visium_spots'));
  need(real.json, DETAIL, 'real detail');
  need(real.json.residual, ['unseen_um', 'fitted_um', 'n_unseen', 'n_fitted', 'windows_unseen', 'null_um', 'basis'], 'residual');
  for (const c of real.json.candidates) need(c, CANDIDATE, 'candidate');
  need(real.json.cross_checks[0], ['id', 'label', 'value_um', 'limit_um', 'flag', 'note'], 'cross check');
  need(real.json.image, ['width', 'height', 'um_per_px', 'tile_size', 'levels', 'tiles', 'displayable'], 'image');
  expect(real.json.points.count === 0 && real.json.correctable === false && real.json.reference === null, 'real section points');
  const syn = await call('GET', sectionPath(B, 'synthetic-visium-shifted', 'visium_spots'));
  need(syn.json, DETAIL, 'synthetic detail');
  need(syn.json.points, ['url', 'count', 'diameter_um', 'unit', 'legend'], 'points');
  need(syn.json.reference, ['label', 'tiles'], 'reference');
  expect(syn.json.correctable === true && syn.json.candidates.length === 3, 'synthetic detail');
  errorShape(await call('GET', sectionPath(B, 'nope', 'visium_spots')), 404, 'not_found');
});

await step('preview: identity reproduces the stored tier (four synthetic pairs)', async () => {
  const seen = [];
  for (const [s, l] of SYN) {
    const d = (await call('GET', sectionPath(B, s, l))).json;
    const r = await call('POST', `${sectionPath(B, s, l)}/preview`, { correction: { nudge_um: [0, 0] } });
    need(r.json, MEASUREMENT, 'measurement');
    expect(r.json.tier === d.tier && r.json.residual_um === d.residual.unseen_um, `${s}: preview ${r.json.tier} ${r.json.residual_um}, stored ${d.tier} ${d.residual.unseen_um}`);
    expect(r.json.current.tier === d.tier, 'current');
    seen.push(`${s} ${d.tier}`);
  }
  return seen.join('; ');
});

await step('preview: nudge, flip, rotate, landmarks, matrix, errors, refused', async () => {
  const p = `${sectionPath(B, 'synthetic-xenium-cells', 'xenium_cells')}/preview`;
  const nudge = await call('POST', p, { correction: { nudge_um: [-3, -4] } });
  expect(nudge.json.tier === 'nucleus_verified', `nudge reached ${nudge.json.tier}`);
  const f = `${sectionPath(B, 'synthetic-xenium-flipped', 'xenium_cells')}/preview`;
  const flip = await call('POST', f, { correction: { flip: 'x' } });
  expect(flip.json.tier === 'nucleus_verified', `flip reached ${flip.json.tier}`);
  const rot = await call('POST', f, { correction: { rotate_deg: 180 } });
  need(rot.json, MEASUREMENT, 'rotate');
  const mat = await call('POST', p, { correction: { matrix: nudge.json.matrix } });
  expect(mat.json.tier === 'nucleus_verified' && mat.json.n_pairs === null, 'matrix replacement');
  const truthRows = [[0, 0], [1000, 0], [0, 1000], [1000, 1000]].map(([x, y]) => [x, y, x + 10, y + 10]);
  const lm = await call('POST', p, { correction: { landmarks: truthRows } });
  expect(lm.json.n_pairs === 4 && lm.json.landmark_fit_um !== null && lm.json.landmark_fit_um < 1e-6, 'landmarks');
  errorShape(await call('POST', p, { correction: { landmarks: truthRows.slice(0, 2) } }), 400, 'invalid');
  errorShape(await call('POST', p, { correction: { flip: 'z' } }), 400, 'invalid');
  errorShape(await call('POST', `${sectionPath(A, 'listed-03', 'visium_spots')}/preview`, { correction: {} }), 403, 'refused');
});

await step('POST /api/projects (align_new) and job', async () => {
  const bad = await call('POST', '/api/projects', { name: '', folder: 'x', sections: [] });
  errorShape(bad, 400, 'invalid');
  expect(bad.json.error.fields && Object.keys(bad.json.error.fields).length >= 2, 'fields');
  const r = await call('POST', '/api/projects', {
    name: 'Smoke test project',
    folder: smokeFolder,
    sections: [{ name: null, tissue_image: '/home/demo/images/lung_a_he.tif', molecular: ['/home/demo/xenium_run3/cells.parquet'] }],
  });
  expect(r.status === 200, `status ${r.status}`);
  need(r.json, ['project', 'job']);
  need(r.json.project, PROJECT, 'project');
  need(r.json.job, JOB, 'job');
  need(r.json.job.progress, ['done', 'total', 'step', 'message'], 'progress');
  expect(r.json.project.name === 'Smoke test project' && r.json.project.path === smokeFolder, 'name and folder');
  const done = await waitJob(r.json.job.id);
  expect(done.state === 'done' && done.finished_at, `job ${done.state}`);
  const p = await call('GET', `/api/projects/${r.json.project.id}`);
  expect(p.json.n_sections === 6, `${p.json.n_sections} pairs after the job`);
  globalThis.newProject = r.json.project.id;
  const again = await call('POST', '/api/projects', { name: 'Another', folder: smokeFolder, sections: [{ name: null, tissue_image: 'a.tif', molecular: ['b'] }] });
  errorShape(again, 409, 'conflict');
});

await step('save, decision (on the new project)', async () => {
  const P = globalThis.newProject;
  const sp = sectionPath(P, 'synthetic-xenium-cells', 'xenium_cells');
  const before = (await call('GET', sp)).json;
  expect(before.tier === 'tissue_verified' && before.source === 'supplied', 'xenium-cells starts tissue_verified');
  const r = await call('POST', `${sp}/save`, { correction: { nudge_um: [-3, -4] } });
  need(r.json, ['row', 'measurement']);
  need(r.json.row, ROW, 'row');
  need(r.json.measurement, MEASUREMENT, 'measurement');
  expect(r.json.row.source === 'manual' && r.json.row.tier === 'nucleus_verified' && r.json.row.status === 'verified', `saved row ${JSON.stringify(r.json.row)}`);
  const after = (await call('GET', sp)).json;
  expect(after.saved && after.saved.by && after.saved.at && after.proposer === null, 'saved record');
  const idem = await call('POST', `${sp}/preview`, { correction: {} });
  expect(idem.json.tier === 'nucleus_verified' && idem.json.residual_um === after.residual.unseen_um, 'identity after save');
  errorShape(await call('POST', `${sp}/save`, { correction: { nudge_um: ['a', 1] } }), 400, 'invalid');
  const d = await call('POST', `${sp}/decision`, { decision: 'accepted', note: 'checked by smoke test' });
  need(d.json, ['row']);
  need(d.json.row, ROW, 'row');
  expect(d.json.row.status === 'accepted', 'accepted');
  const d2 = await call('POST', `${sp}/decision`, { decision: 'flagged' });
  expect(d2.json.row.status === 'flagged', 'flagged');
  errorShape(await call('POST', `${sp}/decision`, { decision: 'maybe' }), 400, 'invalid');
  const det = (await call('GET', sp)).json;
  expect(det.decision && det.decision.by && det.decision.at, 'decision record');
  expect(det.tier === 'nucleus_verified', 'a decision never changes the tier');
});

await step('POST .../propose, GET /api/jobs/{id}, GET /api/projects/{p}/jobs, cancel', async () => {
  const P = globalThis.newProject;
  const r = await call('POST', `/api/projects/${P}/propose`, { items: [{ section: 'synthetic-visium-shifted', layer: 'visium_spots' }, { section: 'synthetic-xenium-flipped', layer: 'xenium_cells' }] });
  expect(r.status === 200, `status ${r.status}`);
  need(r.json, JOB, 'job');
  expect(r.json.kind === 'propose' && r.json.items.length === 2, 'job shape');
  const busy = await call('POST', `/api/projects/${P}/propose`, { items: [{ section: 'synthetic-visium-shifted', layer: 'visium_spots' }] });
  errorShape(busy, 409, 'busy');
  const mid = await call('GET', `/api/jobs/${r.json.id}`);
  need(mid.json, JOB, 'job');
  need(mid.json.progress, ['done', 'total', 'step', 'message'], 'progress');
  const list = await call('GET', `/api/projects/${P}/jobs`);
  need(list.json, ['jobs']);
  expect(list.json.jobs[0].id === r.json.id, 'newest first');
  const done = await waitJob(r.json.id);
  expect(done.state === 'done', `job ${done.state}`);
  const shifted = (await call('GET', sectionPath(P, 'synthetic-visium-shifted', 'visium_spots'))).json;
  expect(shifted.candidates.length === 4 && shifted.proposer === 'nucleus_density' && shifted.residual.unseen_um < 5, `shifted after propose: ${shifted.proposer} ${shifted.residual.unseen_um}`);
  const flipped = (await call('GET', sectionPath(P, 'synthetic-xenium-flipped', 'xenium_cells'))).json;
  expect(flipped.candidates.length === 4 && flipped.tier === 'pending', 'flipped stays pending after tried 4');
  const real = await call('POST', `/api/projects/${A}/propose`, { items: [{ section: 'listed-04', layer: 'visium_spots' }] });
  const realDone = await waitJob(real.json.id);
  expect(realDone.state === 'failed' && /listed-04/.test(realDone.error) && /[.]$/.test(realDone.error), `a propose that cannot run must fail with a sentence: ${realDone.state} ${realDone.error}`);
  const second = await call('POST', `/api/projects/${P}/propose`, { items: [{ section: 'synthetic-visium-ok', layer: 'visium_spots' }] });
  const cancelled = await call('POST', `/api/jobs/${second.json.id}/cancel`);
  need(cancelled.json, JOB, 'job');
  expect(cancelled.json.state === 'cancelled', `cancel gave ${cancelled.json.state}`);
  errorShape(await call('GET', '/api/jobs/job-9999'), 404, 'not_found');
  errorShape(await call('POST', `/api/projects/${P}/propose`, { items: [] }), 400, 'invalid');
});

await step('tiles, thumbnail, picture', async () => {
  const sp = sectionPath(B, 'synthetic-visium-shifted', 'visium_spots');
  for (const t of [`${sp}/tiles/tissue/3/7/5.jpg`, `${sp}/tiles/tissue/0/0/0.jpg`, `${sp}/tiles/reference/2/1/1.jpg`, `${sp}/thumbnail.jpg`]) {
    const r = await call('GET', t);
    expect(r.status === 200 && r.headers.get('content-type') === 'image/jpeg' && r.buf[0] === 0xff && r.buf[1] === 0xd8, `${t} gave ${r.status}`);
  }
  const pic = await call('GET', `${sp}/picture.png`);
  expect(pic.status === 200 && pic.buf.subarray(1, 4).toString() === 'PNG', 'picture');
  errorShape(await call('GET', `${sp}/tiles/tissue/9/0/0.jpg`), 404, 'not_found');
  const real = (await call('GET', sectionPath(A, 'listed-03', 'visium_spots'))).json;
  expect(real.thumbnail !== null && real.picture === null, 'real picture fields');
  const rt = await call('GET', real.image.tiles.replace('{z}', '0').replace('{x}', '0').replace('{y}', '0'));
  expect(rt.status === 200 && rt.buf[0] === 0xff, 'real tile');
  errorShape(await call('GET', `${sectionPath(A, 'listed-03', 'visium_spots')}/tiles/reference/0/0/0.jpg`), 404, 'not_found');
  errorShape(await call('GET', `${sectionPath(A, 'listed-03', 'visium_spots')}/picture.png`), 404, 'not_found');
  const noimg = (await call('GET', sectionPath(A, 'listed-02', 'visium_spots'))).json;
  expect(noimg.image === null && noimg.thumbnail === null, 'section without a picture');
});

await step('GET .../points (stored, start, m, real)', async () => {
  const sp = `${sectionPath(B, 'synthetic-visium-ok', 'visium_spots')}/points`;
  const r = await call('GET', sp);
  const n = Number(r.headers.get('x-point-count'));
  expect(r.status === 200 && r.headers.get('content-type') === 'application/octet-stream', 'status or type');
  expect(n > 100 && Number(r.headers.get('x-point-total')) === n && r.headers.get('x-point-diameter-um') === '55', 'headers');
  expect(JSON.parse(r.headers.get('x-legend'))[0].code === 0, 'legend');
  expect(r.buf.length === n * 10, `${r.buf.length} bytes for ${n} points`);
  const x0 = r.buf.readFloatLE(0);
  const m = await call('GET', `${sp}?frame=stored&m=1,0,10,0,1,-5`);
  expect(Math.abs(m.buf.readFloatLE(0) - (x0 + 10)) < 1e-2, 'm shifts x by 10');
  const st = await call('GET', `${sp}?frame=start`);
  expect(st.status === 200 && st.buf.length === r.buf.length, 'start frame');
  errorShape(await call('GET', `${sp}?frame=other`), 400, 'invalid');
  errorShape(await call('GET', `${sp}?m=1,2`), 400, 'invalid');
  const cells = await call('GET', `${sectionPath(B, 'synthetic-xenium-cells', 'xenium_cells')}/points`);
  expect(cells.headers.get('x-point-diameter-um') === '0' && cells.buf.length === Number(cells.headers.get('x-point-count')) * 10, 'cell points');
  const real = await call('GET', `${sectionPath(A, 'listed-03', 'visium_spots')}/points`);
  expect(real.status === 200 && real.headers.get('x-point-count') === '0' && real.buf.length === 0, 'real points n=0');
  return `${n} spots, ${cells.headers.get('x-point-count')} cells`;
});

await step('settings: GET, PUT, invalid PUT, reset', async () => {
  const g = await call('GET', '/api/settings');
  need(g.json, SETTINGS, 'settings');
  expect(g.json.scope === 'user', 'scope');
  for (const k of [...SETTING_KEYS, ...SHORTCUT_ACTIONS.map((a) => `shortcuts.${a}`)]) {
    expect(k in g.json.values && k in g.json.defaults && g.json.fields.some((f) => f.key === k), `missing key ${k}`);
  }
  for (const f of g.json.fields) need(f, FIELD, `field ${f.key}`);
  expect(!('proposers' in g.json.available), 'no proposers list');
  expect(g.json.available.components.some((c) => c.installed === false && c.note), 'a missing component');
  const gp = await call('GET', `/api/settings?project=${A}`);
  expect(gp.json.scope === 'project' && gp.json.file.endsWith('/tissuetie.toml'), 'project scope');
  const put = await call('PUT', '/api/settings', { project: B, values: { 'limits.tissue_um': 30, 'overlay.colour': 'cyan' } });
  expect(put.status === 200 && put.json.values['limits.tissue_um'] === 30 && put.json.values['overlay.colour'] === 'cyan', 'put');
  const proj = await call('GET', `/api/projects/${B}`);
  expect(proj.json.limits.tissue_um === 30, 'project limits follow settings');
  const user = await call('GET', '/api/settings');
  expect(user.json.values['limits.tissue_um'] === 28, 'project scope does not leak into the user file');
  const bad = await call('PUT', '/api/settings', { values: { 'overlay.opacity': 5, 'overlay.colour': 'pink', 'nope.key': 1, 'display.decimals': 1.5 } });
  errorShape(bad, 400, 'invalid');
  expect(Object.keys(bad.json.error.fields).length === 4, 'fields');
  const rs = await call('POST', '/api/settings/reset', { project: B, keys: ['limits.tissue_um'] });
  expect(rs.json.values['limits.tissue_um'] === 28 && rs.json.values['overlay.colour'] === 'cyan', 'reset keys');
  const rsAll = await call('POST', '/api/settings/reset', { project: B });
  expect(rsAll.json.values['overlay.colour'] === 'yellow', 'reset all');
});

await step('POST .../export (transforms, explorer_csv, summary)', async () => {
  const items = [{ section: 'synthetic-xenium-cells', layer: 'xenium_cells' }];
  const one = await call('POST', `/api/projects/${B}/export`, { kind: 'transforms', items });
  expect(one.status === 200 && one.headers.get('content-disposition').includes('attachment; filename="'), 'disposition');
  need(JSON.parse(one.buf.toString()), ['section', 'layer', 'unit', 'tier', 'residual_um', 'fitted_um', 'matrix', 'proposer', 'source', 'status', 'limits', 'measured_at', 'tissuetie_version', 'measurement_kind'], 'transform');
  const many = await call('POST', `/api/projects/${B}/export`, { kind: 'transforms' });
  expect(many.headers.get('content-type') === 'application/zip' && many.buf.subarray(0, 2).toString() === 'PK', 'zip');
  const csv = await call('POST', `/api/projects/${B}/export`, { kind: 'explorer_csv', items });
  const lines = csv.buf.toString().trim().split('\n');
  expect(lines.length === 3 && lines.every((l) => l.split(',').length === 3 && l.split(',').every((v) => Number.isFinite(Number(v)))), 'explorer csv');
  errorShape(await call('POST', `/api/projects/${B}/export`, { kind: 'explorer_csv', items: [{ section: 'synthetic-visium-ok', layer: 'visium_spots' }] }), 400, 'invalid');
  const tsv = await call('POST', `/api/projects/${A}/export`, { kind: 'summary' });
  const rows = tsv.buf.toString().trim().split('\n');
  expect(rows[0] === ['project', 'section', 'layer', 'subject', 'group', 'unit', 'platform', 'n_points', 'tier', 'residual_um', 'fitted_um', 'proposer', 'source', 'kind', 'status', 'reasons'].join('\t'), 'summary header');
  expect(rows.length === 13, `${rows.length - 1} summary rows`);
  const c = await call('POST', `/api/projects/${B}/export`, { kind: 'summary', format: 'csv' });
  expect(c.headers.get('content-type').startsWith('text/csv') && c.buf.toString().split('\n')[0].includes(','), 'csv summary');
  const j = await call('POST', `/api/projects/${B}/export`, { kind: 'summary', format: 'json' });
  expect(Array.isArray(JSON.parse(j.buf.toString())) && JSON.parse(j.buf.toString()).length === 6, 'json summary');
  errorShape(await call('POST', `/api/projects/${B}/export`, { kind: 'figure' }), 400, 'invalid');
});

await step('quality, residual map, import and export gates', async () => {
  const server = await call('GET', '/api/server');
  need(server.json, ['capabilities'], 'server');
  need(server.json.capabilities, ['residual_map', 'import_formats', 'export_kinds'], 'capabilities');
  const P = 'synthetic-practice';
  const rows = (await call('GET', `/api/projects/${P}/sections`)).json.rows;
  const cells = rows.find((r) => r.section === 'synthetic-xenium-cells');
  const flipped = rows.find((r) => r.section === 'synthetic-xenium-flipped');
  expect(flipped.tier === 'pending', 'the flipped pair must be Not usable yet');
  const d = (await call('GET', `/api/projects/${P}/sections/${cells.section}/${cells.layer}`)).json;
  need(d.quality, ['orientation', 'pixel_size', 'error_stats', 'route', 'covered_share', 'passed_share', 'inconclusive_share', 'largest_unread_share', 'n_windows', 'n_measurable', 'n_measured', 'n_inconclusive', 'needs', 'registration_error', 'cautions', 'cross_check', 'reason', 'verified', 'not_verified'], 'quality');
  need(d.quality.orientation, ['rotation_deg', 'mirrored', 'basis', 'ratio', 'ambiguous'], 'orientation');
  need(d.quality.error_stats.per_point, ['noun', 'median_um', 'p90_um', 'n'], 'per_point');
  expect(Math.abs(d.quality.registration_error.p90_um - d.residual_um) < 0.001, 'the tier number must be the 90th percentile of the report windows');
  expect(d.quality.n_measured + d.quality.n_inconclusive === d.quality.n_measurable, 'measured and inconclusive windows add up to the measurable ones');
  const map = await call('GET', d.residual_map);
  need(map.json, ['window_um', 'min_points', 'extent_um', 'windows'], 'map');
  need(map.json.windows[0], ['x', 'y', 'size_um', 'state', 'n', 'offset_um', 'length_um', 'report', 'passed_nucleus_level', 'passed_tissue_level', 'resolved_by_neighbours', 'reason'], 'window');
  expect(map.json.windows.every((w) => ['measured', 'inconclusive', 'not_measurable'].includes(w.state)), 'a window is measured, inconclusive or not measurable');
  expect(map.json.windows.some((w) => w.state === 'not_measurable' && w.n < map.json.min_points && w.length_um === null && w.reason), 'a window with too few points has no number and a reason');
  expect(map.json.windows.some((w) => w.state === 'inconclusive' && w.length_um === null && w.offset_um === null && w.reason), 'an inconclusive window has no number and a reason');
  expect(map.json.windows.some((w) => w.state === 'measured' && w.report) && map.json.windows.some((w) => w.state === 'measured' && !w.report), 'report and other measured windows');
  const proposed = rows.find((r) => r.section === 'synthetic-xenium-proposed');
  expect(proposed.proposed_unverified === true && proposed.tier === 'pending' && proposed.status === 'needs_review' && proposed.reason, 'a proposed, unverified section is pending, needs a person and says why');
  const pd = (await call('GET', `/api/projects/${P}/sections/${proposed.section}/${proposed.layer}`)).json;
  expect(pd.quality.largest_unread_share > pd.quality.needs.largest_unread_share_max, 'the proposed section fails the unread-area rule');
  const caution = rows.find((r) => r.section === 'synthetic-visium-caution');
  expect(caution.tier === 'tissue_verified' && caution.status === 'needs_review' && caution.reasons.some((x) => x.code === 'caution'), 'a caution is a reason and sets no tier');
  const cd = (await call('GET', `/api/projects/${P}/sections/${caution.section}/${caution.layer}`)).json;
  expect(cd.quality.cautions.length === 1 && cd.quality.verified && cd.quality.not_verified, 'the caution and what the tier verifies are on the record');
  expect(rows.filter((r) => r.reason).every((r) => !r.reason.includes(r.section) && r.tier === 'pending'), 'a reason belongs to a pending section and never names it');
  const real = (await call('GET', `/api/projects/listed-practice/sections`)).json.rows[0];
  const rd = (await call('GET', `/api/projects/listed-practice/sections/${real.section}/${real.layer}`)).json;
  expect(rd.residual_map === null && (rd.quality === null || rd.quality.error_stats === null), 'a section without points has no residual map or error statistics');
  errorShape(await call('GET', `/api/projects/listed-practice/sections/${real.section}/${real.layer}/residual_map`), 404, 'not_found');
  const at = `/api/projects/${P}/sections/${cells.section}/${cells.layer}`;
  const ident = await call('POST', `${at}/import`, { format: 'tissuetie_record', text: JSON.stringify({ matrix: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] }) });
  need(ident.json, ['format', 'matrix', 'measurement'], 'import');
  expect(ident.json.measurement.tier === 'pending', 'an identity matrix must be measured, and fail');
  const same = await call('GET', at);
  expect(JSON.stringify(same.json.matrix) === JSON.stringify(d.matrix), 'an import must not change the stored transform');
  const csv = (await call('POST', `/api/projects/${P}/export`, { kind: 'explorer_csv', items: [{ section: cells.section, layer: cells.layer }] })).buf.toString();
  const back = await call('POST', `${at}/import`, { format: 'explorer_csv', text: csv });
  expect(Math.abs(back.json.measurement.residual_um - d.residual_um) < 0.01, 'the exported Explorer file must import back to the same error');
  errorShape(await call('POST', `${at}/import`, { format: 'explorer_csv', text: '1 2 3' }), 400, 'invalid');
  errorShape(await call('POST', `${at}/import`, { format: 'tissuetie_record', text: 'not json' }), 400, 'invalid');
  errorShape(await call('POST', `${at}/import`, { format: 'loupe_json', text: '{}' }), 400, 'invalid');
  const refused = await call('POST', `/api/projects/${P}/export`, { kind: 'transforms', items: [{ section: flipped.section, layer: flipped.layer }] });
  errorShape(refused, 409, 'conflict');
  expect(/Not usable yet/.test(refused.json.error.message) && refused.json.error.message.includes(flipped.section), 'the refusal must name the section and the tier');
  const all = await call('POST', `/api/projects/${P}/export`, { kind: 'transforms' });
  expect(all.buf.toString('latin1').includes('NOT_EXPORTED.txt'), 'a batch export must list what it left out');
  const saved = await call('POST', `/api/projects/${P}/sections/synthetic-visium-ok/visium_spots/save`, { correction: { nudge_um: [60, 0] } });
  expect(saved.json.row.tier === 'pending', `a 60 um nudge must give pending, got ${saved.json.row.tier}`);
  const unsaved = await call('POST', `/api/projects/${P}/export`, { kind: 'transforms', items: [{ section: 'synthetic-visium-ok', layer: 'visium_spots' }] });
  errorShape(unsaved, 409, 'conflict');
  const real2 = (await call('GET', '/api/projects/listed-practice/sections')).json.rows.find((r) => r.reasons.length);
  expect(real2.reasons.every((r) => !r.text.includes(real2.section) && /[.]$/.test(r.text)), 'reasons must be whole sentences that do not repeat the section name');
});

await step('unknown route, CORS', async () => {
  errorShape(await call('GET', '/api/nothing'), 404, 'not_found');
  errorShape(await call('GET', '/index.html'), 404, 'not_found');
  const pre = await fetch(base + '/api/projects', { method: 'OPTIONS', headers: { Origin: 'http://localhost:5173', 'Access-Control-Request-Method': 'POST' } });
  expect(pre.status === 204 && pre.headers.get('access-control-allow-origin') === 'http://localhost:5173', 'preflight');
  const evil = await fetch(base + '/api/projects', { headers: { Origin: 'http://example.org' } });
  expect(evil.headers.get('access-control-allow-origin') === null, 'foreign origin must not be allowed');
});

const passed = results.filter(Boolean).length;
console.log(`\n${passed} of ${results.length} steps passed`);
process.exit(failures ? 1 : 0);
