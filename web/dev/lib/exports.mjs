import zlib from 'node:zlib';
import { ApiError } from './http.mjs';
import { compose, inverse } from './geometry.mjs';

const XENIUM_UM_PER_PX = 0.2125;
const KINDS = ['transforms', 'explorer_csv', 'summary'];
const TIER_NAME = { nucleus_verified: 'Cell-accurate', tissue_verified: 'Tissue-accurate', region_level: 'Region only', pending: 'Not usable yet' };
const SUMMARY_COLUMNS = ['project', 'section', 'layer', 'subject', 'group', 'unit', 'platform', 'n_points', 'tier', 'residual_um', 'fitted_um', 'proposer', 'source', 'kind', 'status', 'reasons'];

export function zip(files) {
  const parts = [];
  const central = [];
  let offset = 0;
  const dosTime = (13 << 11) | (0 << 5) | 0;
  const dosDate = ((2026 - 1980) << 9) | (12 << 5) | 10;
  for (const f of files) {
    const name = Buffer.from(f.name, 'utf8');
    const raw = Buffer.from(f.data);
    const comp = zlib.deflateRawSync(raw);
    const crc = zlib.crc32(raw);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(8, 8);
    local.writeUInt16LE(dosTime, 10);
    local.writeUInt16LE(dosDate, 12);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(comp.length, 18);
    local.writeUInt32LE(raw.length, 22);
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);
    parts.push(local, name, comp);
    const c = Buffer.alloc(46);
    c.writeUInt32LE(0x02014b50, 0);
    c.writeUInt16LE(20, 4);
    c.writeUInt16LE(20, 6);
    c.writeUInt16LE(0x0800, 8);
    c.writeUInt16LE(8, 10);
    c.writeUInt16LE(dosTime, 12);
    c.writeUInt16LE(dosDate, 14);
    c.writeUInt32LE(crc, 16);
    c.writeUInt32LE(comp.length, 20);
    c.writeUInt32LE(raw.length, 24);
    c.writeUInt16LE(name.length, 28);
    c.writeUInt32LE(offset, 42);
    central.push(c, name);
    offset += local.length + name.length + comp.length;
  }
  const centralBuf = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(files.length, 8);
  end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(centralBuf.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...parts, centralBuf, end]);
}

function cell(value, sep) {
  if (value === null || value === undefined) return '';
  const s = String(value);
  if (sep === ',' && /[",\n]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
  return s;
}

function safe(text) {
  return String(text).replace(/[^A-Za-z0-9._-]+/g, '_');
}

function transformRecord(store, project, sec) {
  const s = sec.state;
  return {
    section: sec.id,
    layer: sec.layer,
    unit: sec.base.unit,
    tier: s.tier,
    residual_um: s.residual_um,
    fitted_um: s.fitted_um,
    matrix: s.matrix,
    proposer: s.proposer,
    source: s.source,
    status: s.status,
    measurement_kind: s.residual.basis,
    limits: store.limits(project),
    tier_label: TIER_NAME[s.tier],
    measured_at: s.measured_at,
    tissuetie_version: '0.0.0',
  };
}

function tierSuffix(sec) {
  return sec.state.tier === 'region_level' ? '__region_only' : '';
}

function gate(store, project, secs, explicit) {
  const blocked = secs.filter((sec) => sec.state.tier === 'pending');
  if (blocked.length && explicit) {
    const sec = blocked[0];
    const why = sec.state.reasons[0]?.text ?? `${sec.id}: no error was measured.`;
    throw new ApiError('conflict', `${sec.id} is Not usable yet, so it cannot be exported for pairing${blocked.length > 1 ? `, and ${blocked.length - 1} more of the chosen sections are in the same state` : ''}. ${why}`);
  }
  const usable = secs.filter((sec) => sec.state.tier !== 'pending');
  if (!usable.length) throw new ApiError('conflict', 'Every section here is Not usable yet, so there is nothing to export for pairing. Open the first one in the queue and fix its placement.');
  return { usable, skipped: blocked };
}

function skippedNote(skipped) {
  return `These sections are Not usable yet and were left out:\n${skipped.map((s) => `${s.id}\t${s.layer}`).join('\n')}\n`;
}

function explorerCsv(sec, store, project) {
  const info = store.imageInfo(project, sec);
  const ump = info ? info.um_per_px : 1;
  const m = sec.state.matrix;
  const inv = inverse(m);
  const a = compose([[1 / XENIUM_UM_PER_PX, 0, 0], [0, 1 / XENIUM_UM_PER_PX, 0]], compose(inv, [[ump, 0, 0], [0, ump, 0]]));
  const rows = [a[0], a[1], [0, 0, 1]];
  return rows.map((r) => r.join(',')).join('\n') + '\n';
}

function summaryRows(store, project, secs) {
  return secs.map((sec) => {
    const row = store.row(project, sec);
    return {
      project: project.id,
      section: row.section,
      layer: row.layer,
      subject: row.subject,
      group: row.group,
      unit: row.unit,
      platform: row.platform,
      n_points: row.n_points,
      tier: row.tier,
      residual_um: row.residual_um,
      fitted_um: row.fitted_um,
      proposer: row.proposer,
      source: row.source,
      kind: row.kind,
      status: row.status,
      reasons: row.reasons.map((r) => r.code).join(';'),
    };
  });
}

export function runExport(store, project, body) {
  if (!body || typeof body !== 'object') throw new ApiError('invalid', 'The request must say what to export.');
  const kind = body.kind;
  if (!KINDS.includes(kind)) throw new ApiError('invalid', `The export kind must be ${KINDS.join(', ')}.`, { kind: `This must be one of: ${KINDS.join(', ')}.` });
  if (body.format !== undefined && !['json', 'csv', 'tsv'].includes(body.format)) throw new ApiError('invalid', 'The format must be json, csv or tsv.', { format: 'This must be json, csv or tsv.' });
  let secs = project.sections;
  if (body.items !== undefined) {
    if (!Array.isArray(body.items)) throw new ApiError('invalid', 'The items must be a list of sections.', { items: 'This must be a list.' });
    secs = body.items.map((it) => {
      if (!it || typeof it.section !== 'string' || typeof it.layer !== 'string') throw new ApiError('invalid', 'Each item needs a section and a layer.', { items: 'Each item needs a section and a layer.' });
      return store.section(project, it.section, it.layer);
    });
  }
  const attach = (name, type, data) => ({ type, name, data });
  if (kind === 'summary') {
    const format = body.format ?? 'tsv';
    const rows = summaryRows(store, project, secs);
    if (format === 'json') return attach(`${safe(project.id)}_summary.json`, 'application/json', JSON.stringify(rows, null, 2) + '\n');
    const sep = format === 'csv' ? ',' : '\t';
    const lines = [SUMMARY_COLUMNS.join(sep), ...rows.map((r) => SUMMARY_COLUMNS.map((c) => cell(r[c], sep)).join(sep))];
    return attach(`${safe(project.id)}_summary.${format}`, format === 'csv' ? 'text/csv; charset=utf-8' : 'text/tab-separated-values; charset=utf-8', lines.join('\n') + '\n');
  }
  const { usable, skipped } = gate(store, project, secs, body.items !== undefined);
  const zipped = (name, files) => {
    if (skipped.length) files.push({ name: 'NOT_EXPORTED.txt', data: skippedNote(skipped) });
    return attach(name, 'application/zip', zip(files));
  };
  if (kind === 'transforms') {
    const files = usable.map((sec) => ({ name: `${safe(sec.id)}__${safe(sec.layer)}${tierSuffix(sec)}.json`, data: JSON.stringify(transformRecord(store, project, sec), null, 2) + '\n' }));
    if (files.length === 1 && !skipped.length) return attach(files[0].name, 'application/json', files[0].data);
    return zipped(`${safe(project.id)}_transforms.zip`, files);
  }
  const cells = usable.filter((s) => s.base.unit === 'cell');
  if (!cells.length) throw new ApiError('invalid', 'None of these sections holds cells, so there is no Xenium Explorer alignment file to write.');
  const files = cells.map((sec) => ({ name: `${safe(sec.id)}__${safe(sec.layer)}_alignment${tierSuffix(sec)}.csv`, data: explorerCsv(sec, store, project) }));
  if (files.length === 1 && !skipped.length) return attach(files[0].name, 'text/csv; charset=utf-8', files[0].data);
  return zipped(`${safe(project.id)}_explorer_csv.zip`, files);
}
