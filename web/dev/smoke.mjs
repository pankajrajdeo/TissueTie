import fs from 'node:fs';

import * as S from '../src/api/shapes.ts';

const args = process.argv.slice(2);
const flag = (name) => {
  const i = args.indexOf(name);
  if (i < 0) return null;
  const v = args[i + 1];
  args.splice(i, 2);
  return v;
};
const token = flag('--token') ?? process.env.TISSUETIE_TOKEN ?? null;
const inputsFile = flag('--inputs');
const base = (args[0] ?? 'http://127.0.0.1:8787').replace(/\/+$/, '');
const inputs = inputsFile ? JSON.parse(fs.readFileSync(inputsFile, 'utf8')) : null;

let failures = 0;
const results = [];
const enc = encodeURIComponent;

async function call(method, path, body) {
  const headers = {};
  if (token) headers['x-tissuetie-token'] = token;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const res = await fetch(base + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const buf = Buffer.from(await res.arrayBuffer());
  const type = res.headers.get('content-type') ?? '';
  const json = type.includes('application/json') ? JSON.parse(buf.toString('utf8')) : null;
  return { status: res.status, headers: res.headers, buf, json };
}

function expect(cond, message) {
  if (!cond) throw new Error(message);
}

function shaped(shape, value, label) {
  const found = S.problems(shape, value, label);
  if (found.length) throw new Error(`${found.slice(0, 4).join('; ')}${found.length > 4 ? `; and ${found.length - 4} more` : ''}`);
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

const errorBody = S.obj({ error: S.obj({ code: S.str, message: S.str }) });

function errorShape(r, status, code) {
  expect(r.status === status, `status ${r.status}, wanted ${status}`);
  shaped(errorBody, r.json, 'body');
  expect(r.json.error.code === code, `code ${r.json.error.code}, wanted ${code}`);
}

async function waitJob(id, limitMs = 120000) {
  const t0 = Date.now();
  for (;;) {
    const r = await call('GET', `/api/jobs/${id}`);
    shaped(S.jobShape, r.json, 'job');
    if (r.json.state !== 'queued' && r.json.state !== 'running') return r.json;
    if (Date.now() - t0 > limitMs) throw new Error('the job did not finish in time');
    await new Promise((res) => setTimeout(res, 500));
  }
}

const sectionPath = (p, s, l) => `/api/projects/${enc(p)}/sections/${enc(s)}/${enc(l)}`;
const INFORMATION_ONLY = ['pending', 'region_level'];
const needsPerson = (r) =>
  r.status === 'flagged' || (r.status === 'needs_review' && (r.tier === 'pending' || r.tier === 'region_level' || r.reasons.some((x) => !INFORMATION_ONLY.includes(x.code))));
const ok = (r, what) => expect(r.status === 200, `${what} answered ${r.status}${r.json?.error ? `: ${r.json.error.message}` : ''}`);

const state = { server: null, projects: [], rows: new Map(), details: new Map() };

await step('GET /api/server', async () => {
  const r = await call('GET', '/api/server');
  ok(r, 'server');
  shaped(S.serverShape, r.json, 'server');
  expect(r.json.name === 'tissuetie', 'name');
  state.server = r.json;
  return `${r.json.version}; capabilities ${JSON.stringify(r.json.capabilities ?? null)}`;
});

await step('GET /api/projects and every project', async () => {
  const r = await call('GET', '/api/projects');
  ok(r, 'projects');
  shaped(S.obj({ projects: S.arr(S.projectShape) }), r.json, 'projects');
  expect(r.json.projects.length >= 1, 'no project is open');
  state.projects = r.json.projects;
  for (const p of state.projects) {
    const one = await call('GET', `/api/projects/${enc(p.id)}`);
    ok(one, 'project');
    shaped(S.projectShape, one.json, 'project');
    const sum = S.TIER_VALUES.reduce((n, t) => n + one.json.counts[t], 0);
    expect(sum === one.json.n_sections, `${p.name}: tier counts add up to ${sum}, not ${one.json.n_sections}`);
  }
  errorShape(await call('GET', '/api/projects/no-such-project'), 404, 'not_found');
  return state.projects.map((p) => `${p.name}: ${p.n_sections} pairs`).join('; ');
});

await step('GET /api/projects/{p}/sections: every row has the fields the app reads and the rules hold', async () => {
  const notes = [];
  for (const p of state.projects) {
    const r = await call('GET', `/api/projects/${enc(p.id)}/sections`);
    ok(r, 'sections');
    shaped(S.queueShape, r.json, 'queue');
    expect(r.json.rows.length === p.n_sections, `${p.name}: ${r.json.rows.length} rows for ${p.n_sections} pairs`);
    state.rows.set(p.id, r.json.rows);
    let waiting = 0;
    for (const row of r.json.rows) {
      const who = `${p.name}/${row.section}`;
      if (row.tier !== 'pending') expect(row.residual_um !== null, `${who}: a tier without a residual`);
      if (row.tier === 'pending') expect(row.reason || row.reasons.some((x) => x.text), `${who}: pending with no reason`);
      if (row.tier === 'nucleus_verified' || row.tier === 'tissue_verified')
        expect(!row.reasons.some((x) => x.code === 'pending' || x.code === 'proposed_unverified') && !row.proposed_unverified, `${who}: a tier together with a pending reason`);
      if (row.proposed_unverified) expect(row.tier === 'pending', `${who}: a placement that is not verified must show as not usable yet`);
      for (const x of row.reasons) expect(typeof x.text === 'string' && x.text.length > 0, `${who}: a reason without text`);
      if (needsPerson(row)) waiting += 1;
    }
    expect(p.counts.needs_review === waiting, `${p.name}: the project says ${p.counts.needs_review} need a person, the rows say ${waiting}`);
    notes.push(`${p.name}: ${r.json.rows.length} rows, ${waiting} need a person`);
  }
  return notes.join('; ');
});

const PICK = 10;
await step('GET .../sections/{s}/{l}: detail, quality, residual map and window states', async () => {
  const seen = [];
  for (const p of state.projects) {
    const first = new Map();
    for (const row of state.rows.get(p.id)) {
      const key = `${row.tier}|${row.status}|${row.proposed_unverified}|${row.reasons.map((x) => x.code).sort().join('+')}|${row.has_residual_map}`;
      if (!first.has(key)) first.set(key, row);
    }
    for (const row of [...first.values()].slice(0, PICK)) {
      const r = await call('GET', sectionPath(p.id, row.section, row.layer));
      ok(r, `${row.section} detail`);
      const d = r.json;
      shaped(S.detailShape, d, row.section);
      expect(d.tier === row.tier && d.status === row.status && d.proposed_unverified === row.proposed_unverified, `${row.section}: the detail and the row disagree`);
      state.details.set(`${p.id}|${row.section}|${row.layer}`, d);
      const q = d.quality;
      if (q && q.n_measured !== null && q.n_inconclusive !== null && q.n_measurable !== null)
        expect(q.n_measured + q.n_inconclusive === q.n_measurable, `${row.section}: ${q.n_measured} measured and ${q.n_inconclusive} inconclusive are not ${q.n_measurable} measurable`);
      if (d.residual_map) {
        const m = await call('GET', d.residual_map);
        ok(m, `${row.section} residual map`);
        shaped(S.residualMapShape, m.json, 'map');
        const count = { measured: 0, inconclusive: 0, not_measurable: 0 };
        for (const w of m.json.windows) {
          count[w.state] += 1;
          if (w.state === 'measured') expect(w.length_um !== null && w.offset_um !== null, `${row.section}: a measured window with no offset`);
          else expect(w.length_um === null && w.offset_um === null, `${row.section}: a ${w.state} window with an offset`);
        }
        if (q && q.n_measured !== null)
          expect(count.measured === q.n_measured && count.inconclusive === q.n_inconclusive, `${row.section}: the map holds ${count.measured} measured and ${count.inconclusive} inconclusive windows, the quality block ${q.n_measured} and ${q.n_inconclusive}`);
        expect(row.has_residual_map === true, `${row.section}: a map is served but has_residual_map is false`);
      } else {
        expect(row.has_residual_map === false, `${row.section}: has_residual_map is true and no map is named`);
      }
      seen.push(`${row.section} ${row.tier}${row.proposed_unverified ? ' proposed' : ''}`);
    }
  }
  return seen.join('; ');
});

const correctable = () => {
  for (const [key, d] of state.details) if (d.correctable && d.points.count > 0) return { p: key.split('|')[0], d };
  return null;
};

await step('points, tiles, thumbnail', async () => {
  const c = correctable();
  expect(c, 'no correctable section with points was picked');
  const sp = sectionPath(c.p, c.d.section, c.d.layer);
  const r = await call('GET', `${sp}/points`);
  ok(r, 'points');
  const n = Number(r.headers.get('x-point-count'));
  expect(r.headers.get('content-type') === 'application/octet-stream', 'content type');
  expect(n > 0 && Number(r.headers.get('x-point-total')) >= n, `headers: ${n} points`);
  expect(Number.isFinite(Number(r.headers.get('x-point-diameter-um'))) && Array.isArray(JSON.parse(r.headers.get('x-legend'))), 'diameter and legend headers');
  expect(r.buf.length === n * 10, `${r.buf.length} bytes for ${n} points`);
  const x0 = r.buf.readFloatLE(0);
  const m = await call('GET', `${sp}/points?frame=stored&m=1,0,10,0,1,-5`);
  expect(Math.abs(m.buf.readFloatLE(0) - (x0 + 10)) < 0.05, 'm shifts x by 10');
  errorShape(await call('GET', `${sp}/points?m=1,2`), 400, 'invalid');
  expect(c.d.points.count === Number(r.headers.get('x-point-total')), `the detail counts ${c.d.points.count} points, the route holds ${r.headers.get('x-point-total')}`);
  if (c.d.image) {
    const z = c.d.image.levels - 1;
    const t = await call('GET', c.d.image.tiles.replace('{z}', String(z)).replace('{x}', '0').replace('{y}', '0'));
    expect(t.status === 200 && t.buf[0] === 0xff && t.buf[1] === 0xd8, `tissue tile ${t.status}`);
  }
  if (c.d.reference) {
    const z = c.d.image.levels - 1;
    const t = await call('GET', c.d.reference.tiles.replace('{z}', String(z)).replace('{x}', '0').replace('{y}', '0'));
    expect(t.status === 200 && t.buf[0] === 0xff, `reference tile ${t.status}`);
  }
  if (c.d.thumbnail) {
    const t = await call('GET', c.d.thumbnail);
    expect(t.status === 200 && t.buf[0] === 0xff, 'thumbnail');
  }
  return `${n} points of ${c.d.section}`;
});

await step('preview: an identity correction reproduces the stored tier; a wrong one is measured; bad ones are refused', async () => {
  const seen = [];
  for (const [key, d] of state.details) {
    if (!d.correctable) continue;
    const sp = sectionPath(key.split('|')[0], d.section, d.layer);
    const r = await call('POST', `${sp}/preview`, { correction: { nudge_um: [0, 0] } });
    ok(r, `${d.section} preview`);
    shaped(S.measurementShape, r.json, 'measurement');
    if (!d.proposed_unverified) expect(r.json.tier === d.tier, `${d.section}: preview ${r.json.tier}, stored ${d.tier}`);
    expect(r.json.current.tier === d.tier, `${d.section}: current ${r.json.current.tier}`);
    seen.push(`${d.section} ${r.json.tier}`);
  }
  const c = correctable();
  const sp = sectionPath(c.p, c.d.section, c.d.layer);
  const far = await call('POST', `${sp}/preview`, { correction: { nudge_um: [900, 0] } });
  ok(far, 'far preview');
  shaped(S.measurementShape, far.json, 'measurement');
  expect(far.json.tier === 'pending' || far.json.tier === 'region_level' || far.json.measured === false, `a nudge of 900 um still reached ${far.json.tier}`);
  ok(await call('POST', `${sp}/preview`, { correction: { matrix: c.d.matrix } }), 'matrix preview');
  errorShape(await call('POST', `${sp}/preview`, { correction: { landmarks: [[0, 0, 0, 0]] } }), 400, 'invalid');
  errorShape(await call('POST', `${sp}/preview`, { correction: { flip: 'z' } }), 400, 'invalid');
  return seen.join('; ');
});

await step('decision and save change what they should and nothing else', async () => {
  const c = correctable();
  const sp = sectionPath(c.p, c.d.section, c.d.layer);
  const before = (await call('GET', sp)).json;
  const d1 = await call('POST', `${sp}/decision`, { decision: 'accepted', note: 'checked by the contract check' });
  ok(d1, 'decision');
  shaped(S.obj({ row: S.rowShape }), d1.json, 'decision');
  expect(d1.json.row.status === 'accepted' && d1.json.row.tier === before.tier, 'accepted must keep the tier');
  const d2 = await call('POST', `${sp}/decision`, { decision: 'flagged' });
  expect(d2.json.row.status === 'flagged', 'flagged');
  errorShape(await call('POST', `${sp}/decision`, { decision: 'maybe' }), 400, 'invalid');
  const s = await call('POST', `${sp}/save`, { correction: { nudge_um: [0, 0] } });
  ok(s, 'save');
  shaped(S.obj({ row: S.rowShape, measurement: S.measurementShape }), s.json, 'save');
  expect(s.json.row.source === 'manual', `a saved correction is manual, not ${s.json.row.source}`);
  const after = (await call('GET', sp)).json;
  shaped(S.detailShape, after, 'detail after save');
  expect(after.saved && after.saved.by && after.saved.at, 'a saved record names who and when');
  errorShape(await call('POST', `${sp}/save`, { correction: { nudge_um: ['a', 1] } }), 400, 'invalid');
  return `${c.d.section}: ${before.tier} to ${after.tier}`;
});

await step('propose runs as a job and ends in a sentence', async () => {
  const c = correctable();
  const r = await call('POST', `/api/projects/${enc(c.p)}/propose`, { items: [{ section: c.d.section, layer: c.d.layer }] });
  ok(r, 'propose');
  shaped(S.jobShape, r.json, 'job');
  const list = await call('GET', `/api/projects/${enc(c.p)}/jobs`);
  shaped(S.obj({ jobs: S.arr(S.jobShape) }), list.json, 'jobs');
  const done = await waitJob(r.json.id);
  expect(done.state === 'done' || done.state === 'failed', `job ${done.state}`);
  if (done.state === 'failed') expect(typeof done.error === 'string' && /[.]$/.test(done.error), `a failed job must end in a sentence: ${done.error}`);
  const after = await call('GET', sectionPath(c.p, c.d.section, c.d.layer));
  shaped(S.detailShape, after.json, 'detail after propose');
  errorShape(await call('GET', '/api/jobs/job-9999'), 404, 'not_found');
  errorShape(await call('POST', `/api/projects/${enc(c.p)}/propose`, { items: [] }), 400, 'invalid');
  return `${done.state}${done.error ? `: ${done.error.slice(0, 80)}` : ''}`;
});

await step('settings: read, change, read back, reset', async () => {
  const p = state.projects[0];
  const g = await call('GET', `/api/settings?project=${enc(p.id)}`);
  ok(g, 'settings');
  shaped(S.settingsShape, g.json, 'settings');
  for (const k of ['limits.nucleus_um', 'limits.tissue_um', 'limits.region_um', 'overlay.colour', 'overlay.opacity', 'overlay.point_scale', 'overlay.compare', 'methods.allow_warp'])
    expect(k in g.json.values && k in g.json.defaults && g.json.fields.some((f) => f.key === k), `missing setting ${k}`);
  const was = g.json.values['limits.tissue_um'];
  const put = await call('PUT', '/api/settings', { project: p.id, values: { 'limits.tissue_um': was + 2 } });
  ok(put, 'put');
  expect(put.json.values['limits.tissue_um'] === was + 2, 'the changed value is read back');
  const proj = await call('GET', `/api/projects/${enc(p.id)}`);
  expect(proj.json.limits.tissue_um === was + 2, 'the project limits follow the setting');
  const rs = await call('POST', '/api/settings/reset', { project: p.id, keys: ['limits.tissue_um'] });
  expect(rs.json.values['limits.tissue_um'] === g.json.defaults['limits.tissue_um'], 'reset returns the default');
  errorShape(await call('PUT', '/api/settings', { values: { 'overlay.opacity': 5 } }), 400, 'invalid');
});

await step('export: summary, transforms, and the gate on sections with no tier', async () => {
  const caps = state.server.capabilities?.export_kinds ?? ['transforms', 'summary'];
  const p = state.projects[0];
  const tsv = await call('POST', `/api/projects/${enc(p.id)}/export`, { kind: 'summary' });
  ok(tsv, 'summary');
  const lines = tsv.buf.toString().trim().split('\n');
  const header = lines[0].split('\t');
  for (const col of ['section', 'layer', 'tier', 'residual_um', 'status', 'reasons']) expect(header.includes(col), `the summary has no ${col} column`);
  expect(lines.length - 1 === state.rows.get(p.id).length, `${lines.length - 1} summary rows for ${state.rows.get(p.id).length} pairs`);
  const fresh = (await call('GET', `/api/projects/${enc(p.id)}/sections`)).json.rows;
  const usable = fresh.find((r) => r.tier !== 'pending');
  if (usable && caps.includes('transforms')) {
    const one = await call('POST', `/api/projects/${enc(p.id)}/export`, { kind: 'transforms', items: [{ section: usable.section, layer: usable.layer }] });
    ok(one, 'transforms');
    const doc = JSON.parse(one.buf.toString());
    for (const k of ['section', 'layer', 'unit', 'tier', 'residual_um', 'matrix', 'limits', 'measurement_kind', 'tissuetie_version']) expect(k in doc, `the transform file lacks ${k}`);
  }
  const unusable = fresh.find((r) => r.tier === 'pending');
  if (unusable && caps.includes('transforms'))
    errorShape(await call('POST', `/api/projects/${enc(p.id)}/export`, { kind: 'transforms', items: [{ section: unusable.section, layer: unusable.layer }] }), 409, 'conflict');
  errorShape(await call('POST', `/api/projects/${enc(p.id)}/export`, { kind: 'figure' }), 400, 'invalid');
  return `${caps.join(', ')}; ${unusable ? 'gate checked on a section with no tier' : 'no section without a tier to gate'}`;
});

await step('import: a record and an Explorer file are measured, never stored', async () => {
  const formats = state.server.capabilities?.import_formats ?? [];
  const c = correctable();
  expect(c, 'no correctable section');
  const sp = sectionPath(c.p, c.d.section, c.d.layer);
  const before = JSON.stringify((await call('GET', sp)).json.matrix);
  const notes = [];
  if (formats.includes('tissuetie_record')) {
    const r = await call('POST', `${sp}/import`, { format: 'tissuetie_record', text: JSON.stringify({ matrix: c.d.matrix }) });
    ok(r, 'import record');
    shaped(S.importShape, r.json, 'import');
    notes.push('record');
    errorShape(await call('POST', `${sp}/import`, { format: 'tissuetie_record', text: 'not json' }), 400, 'invalid');
  }
  if (formats.includes('explorer_csv') && c.d.unit === 'cell') {
    const csv = await call('POST', `/api/projects/${enc(c.p)}/export`, { kind: 'explorer_csv', items: [{ section: c.d.section, layer: c.d.layer }] });
    if (csv.status === 200) {
      const r = await call('POST', `${sp}/import`, { format: 'explorer_csv', text: csv.buf.toString() });
      ok(r, 'import explorer');
      shaped(S.importShape, r.json, 'import');
      notes.push('explorer');
    }
  }
  expect(JSON.stringify((await call('GET', sp)).json.matrix) === before, 'an import changed the stored transform');
  return notes.join(', ') || 'no import format offered';
});

await step('inspect and the file browser', async () => {
  const p = state.projects[0];
  const f = await call('GET', `/api/files?path=${enc(inputs?.browse ?? p.path)}`);
  ok(f, 'files');
  shaped(S.folderShape, f.json, 'files');
  const home = await call('GET', '/api/files?path=');
  ok(home, 'files home');
  shaped(S.folderShape, home.json, 'files');
  if (inputs?.inspect) {
    const v = await call('POST', '/api/projects/inspect', inputs.inspect);
    ok(v, 'inspect');
    shaped(S.detectionShape, v.json, 'detection');
    expect(v.json.ready === true, `inspect of the project's own inputs is not ready: ${JSON.stringify(v.json.problems)}`);
  }
  const miss = await call('POST', '/api/projects/inspect', { tissue_image: '/nowhere/missing/tissue.tif', molecular: ['/nowhere/missing/cells.csv'] });
  ok(miss, 'inspect missing');
  shaped(S.detectionShape, miss.json, 'detection');
  expect(miss.json.ready === false && miss.json.problems.length > 0, 'a missing file must not be ready');
  errorShape(await call('POST', '/api/projects/inspect', { molecular: 'x' }), 400, 'invalid');
});

await step('unknown routes answer with the error shape', async () => {
  errorShape(await call('GET', '/api/nothing'), 404, 'not_found');
});

const passed = results.filter(Boolean).length;
console.log(`\n${passed} of ${results.length} steps passed`);
process.exit(failures ? 1 : 0);
