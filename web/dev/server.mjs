import http from 'node:http';
import fs from 'node:fs';
import { ApiError, sendJson, sendError, sendRaw, readBody } from './lib/http.mjs';
import { Store } from './lib/store.mjs';
import { parseFlatMatrix } from './lib/geometry.mjs';
import { inspect, listFolder } from './lib/detect.mjs';
import { runExport } from './lib/exports.mjs';
import { IMPORT_FORMATS } from './lib/importer.mjs';

const args = process.argv.slice(2);
const portIndex = args.indexOf('--port');
const PORT = portIndex >= 0 ? Number(args[portIndex + 1]) : 8787;
if (!Number.isInteger(PORT) || PORT < 1 || PORT > 65535) {
  console.error('Usage: node web/dev/server.mjs [--port 8787]');
  process.exit(2);
}

const store = new Store();
const ORIGIN = /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/;
const seg = '([^/]+)';
const dec = decodeURIComponent;

function cors(req) {
  const origin = req.headers.origin;
  if (!origin || !ORIGIN.test(origin)) return {};
  return {
    'Access-Control-Allow-Origin': origin,
    Vary: 'Origin',
    'Access-Control-Allow-Methods': 'GET, POST, PUT, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type',
    'Access-Control-Expose-Headers': 'X-Point-Count, X-Point-Total, X-Point-Diameter-Um, X-Legend, Content-Disposition',
  };
}

function file(res, filePath, type) {
  if (!filePath || !fs.existsSync(filePath)) throw new ApiError('not_found', 'That picture was not found.');
  return { raw: { status: 200, body: fs.readFileSync(filePath), headers: { 'Content-Type': type, 'Cache-Control': 'no-cache' } } };
}

function imageGate(sec, project) {
  const info = store.imageInfo(project, sec);
  if (info && !info.displayable) throw new ApiError('not_displayable', 'The data-use terms for this project do not allow showing its images.');
}

const sec3 = (m) => {
  const project = store.project(dec(m[1]));
  return { project, sec: store.section(project, dec(m[2]), dec(m[3])) };
};
const prefix = `^/api/projects/${seg}/sections/${seg}/${seg}`;

const routes = [
  ['GET', '^/api/server$', () => ({
    name: 'tissuetie',
    version: '0.0.0',
    config_file: '/home/demo/tissuetie.toml',
    user_config_file: store.configFile(null),
    capabilities: {
      residual_map: true,
      import_formats: IMPORT_FORMATS,
      export_kinds: ['transforms', 'explorer_csv', 'summary'],
    },
    development: {
      title: 'Development fixture',
      notes: [
        'This is the fixture server for building the app, not the TissueTie backend. It reads static files and never looks at pixels.',
        'Listed results: 12 generated listings with a recorded error and method that were not measured here; each tier is derived from that error with the limits shown. The pictures are generated tissue pictures, and the molecular points are not loaded, so these sections cannot be corrected.',
        'Synthetic practice: generated pictures and points with a planted true placement. Its errors are measured against that planted truth, which a real backend cannot do. Corrections, saves, decisions and settings last until the server restarts.',
      ],
    },
  })],
  ['GET', '^/api/projects$', () => ({ projects: store.projectList() })],
  ['POST', '^/api/projects/open$', (m, q, body) => store.openProject(body?.path)],
  ['POST', '^/api/projects/inspect$', (m, q, body) => inspect(body)],
  ['POST', '^/api/projects$', (m, q, body) => store.createProject(body)],
  ['GET', '^/api/files$', (m, q) => listFolder(q.get('path'))],
  ['GET', `^/api/projects/${seg}$`, (m) => store.projectView(store.project(dec(m[1])))],
  ['GET', `^/api/projects/${seg}/sections$`, (m) => store.rows(store.project(dec(m[1])))],
  ['GET', `${prefix}$`, (m) => {
    const { project, sec } = sec3(m);
    return store.detail(project, sec);
  }],
  ['POST', `${prefix}/preview$`, (m, q, body) => {
    const { project, sec } = sec3(m);
    return store.preview(project, sec, body);
  }],
  ['POST', `${prefix}/save$`, (m, q, body) => {
    const { project, sec } = sec3(m);
    return store.save(project, sec, body);
  }],
  ['GET', `${prefix}/residual_map$`, (m) => {
    const { project, sec } = sec3(m);
    return store.residualMap(project, sec);
  }],
  ['POST', `${prefix}/import$`, (m, q, body) => {
    const { project, sec } = sec3(m);
    return store.importTransform(project, sec, body);
  }],
  ['POST', `${prefix}/decision$`, (m, q, body) => {
    const { project, sec } = sec3(m);
    return store.decide(project, sec, body);
  }],
  ['POST', `^/api/projects/${seg}/propose$`, (m, q, body) => store.startPropose(store.project(dec(m[1])), body)],
  ['GET', `${prefix}/tiles/(tissue|reference)/(\\d+)/(\\d+)/(\\d+)\\.jpg$`, (m) => {
    const { project, sec } = sec3(m);
    if (m[4] === 'tissue') imageGate(sec, project);
    return file(null, store.tileFile(project, sec, m[4], Number(m[5]), Number(m[6]), Number(m[7])), 'image/jpeg');
  }],
  ['GET', `${prefix}/thumbnail\\.jpg$`, (m) => {
    const { project, sec } = sec3(m);
    imageGate(sec, project);
    return file(null, sec.base.thumbFile, 'image/jpeg');
  }],
  ['GET', `${prefix}/picture\\.png$`, (m) => {
    const { sec } = sec3(m);
    return file(null, sec.base.pictureFile, 'image/png');
  }],
  ['GET', `${prefix}/points$`, (m, q) => {
    const { sec } = sec3(m);
    const frame = q.get('frame') ?? 'stored';
    if (frame !== 'stored' && frame !== 'start') throw new ApiError('invalid', 'The frame must be stored or start.', { frame: 'This must be stored or start.' });
    let mm = null;
    if (q.get('m') !== null) {
      mm = parseFlatMatrix(q.get('m'));
      if (!mm) throw new ApiError('invalid', 'The matrix must be six comma-separated numbers: a,b,tx,c,d,ty.', { m: 'This must be six numbers.' });
    }
    const { buffer, n } = store.pointsBuffer(sec, frame, mm);
    return {
      raw: {
        status: 200,
        body: buffer,
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Point-Count': String(n),
          'X-Point-Total': String(n),
          'X-Point-Diameter-Um': String(sec.base.diameter),
          'X-Legend': JSON.stringify(sec.base.kind === 'synthetic' ? sec.base.legend : []),
        },
      },
    };
  }],
  ['GET', '^/api/jobs/([^/]+)$', (m) => store.jobView(dec(m[1]))],
  ['GET', `^/api/projects/${seg}/jobs$`, (m) => store.projectJobs(store.project(dec(m[1])))],
  ['POST', '^/api/jobs/([^/]+)/cancel$', (m) => store.cancelJob(dec(m[1]))],
  ['GET', '^/api/settings$', (m, q) => settingsView(q.get('project'))],
  ['PUT', '^/api/settings$', (m, q, body) => {
    if (!body || typeof body !== 'object' || Array.isArray(body)) throw new ApiError('invalid', 'The request must hold the values to change.');
    const project = projectOf(body.project);
    store.settings.put(project?.id ?? null, body.values);
    return settingsView(project?.id ?? null);
  }],
  ['POST', '^/api/settings/reset$', (m, q, body) => {
    const project = projectOf(body?.project);
    store.settings.reset(project?.id ?? null, body?.keys);
    return settingsView(project?.id ?? null);
  }],
  ['POST', `^/api/projects/${seg}/export$`, (m, q, body) => {
    const out = runExport(store, store.project(dec(m[1])), body);
    const buf = Buffer.isBuffer(out.data) ? out.data : Buffer.from(out.data, 'utf8');
    return { raw: { status: 200, body: buf, headers: { 'Content-Type': out.type, 'Content-Disposition': `attachment; filename="${out.name}"` } } };
  }],
];

function projectOf(id) {
  if (id === undefined || id === null || id === '') return null;
  if (typeof id !== 'string') throw new ApiError('invalid', 'The project must be a project id.', { project: 'This must be a project id.' });
  return store.project(id);
}

function settingsView(id) {
  const project = projectOf(id);
  return store.settings.view(project?.id ?? null, store.configFile(project));
}

const compiled = routes.map(([method, pattern, handler]) => ({ method, re: new RegExp(pattern), handler }));

const server = http.createServer(async (req, res) => {
  const extra = cors(req);
  try {
    if (req.method === 'OPTIONS') {
      res.writeHead(204, extra);
      res.end();
      return;
    }
    const url = new URL(req.url, 'http://127.0.0.1');
    if (!url.pathname.startsWith('/api/') && url.pathname !== '/api') throw new ApiError('not_found', 'There is nothing at this address.');
    store.tick();
    let matchedPath = false;
    for (const r of compiled) {
      const m = r.re.exec(url.pathname);
      if (!m) continue;
      matchedPath = true;
      if (r.method !== req.method) continue;
      const body = req.method === 'POST' || req.method === 'PUT' ? await readBody(req) : undefined;
      const out = r.handler(m, url.searchParams, body);
      if (out && out.raw) sendRaw(res, out.raw.status, out.raw.body, out.raw.headers, extra);
      else sendJson(res, 200, out, extra);
      return;
    }
    if (matchedPath) {
      res.setHeader('Allow', 'GET, POST, PUT');
      throw new ApiError('not_found', 'This address does not take that kind of request.');
    }
    throw new ApiError('not_found', 'There is nothing at this address.');
  } catch (err) {
    if (!(err instanceof ApiError)) console.error(err);
    sendError(res, err, extra);
  }
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`TissueTie fixture server on http://127.0.0.1:${PORT} (a development fixture, not the product backend)`);
});
