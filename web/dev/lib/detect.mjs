import fs from 'node:fs';
import path from 'node:path';
import { ApiError } from './http.mjs';
import { DATA_DIR } from './store.mjs';

const IMAGE_EXT = new Set(['.tif', '.tiff', '.svs', '.ndpi', '.jpg', '.jpeg', '.png']);
const PIXEL_SIZE_EXT = new Set(['.tif', '.tiff', '.svs', '.ndpi']);

export function classify(filePath) {
  const parts = filePath.split('/').filter(Boolean);
  const name = (parts[parts.length - 1] ?? '').toLowerCase();
  const ext = path.extname(name);
  if (/^tissue_positions.*\.(csv|parquet)$/.test(name)) return { role: 'positions', label: 'Spot positions', platform: 'visium' };
  if (name === 'scalefactors_json.json') return { role: 'scale_factors', label: 'Scale factors', platform: 'visium' };
  if (name === 'tissue_hires_image.png' || name === 'tissue_lowres_image.png') return { role: 'reference_image', label: 'Space Ranger picture', platform: 'visium' };
  if (name === 'filtered_feature_bc_matrix.h5' || name === 'raw_feature_bc_matrix.h5') return { role: 'counts', label: 'Gene counts', platform: 'visium' };
  if (name === 'binned_outputs' || name === 'square_002um' || name === 'square_008um' || name === 'square_016um') return { role: 'counts', label: 'Visium HD binned output', platform: 'visium_hd' };
  if (parts.includes('binned_outputs') || parts.some((p) => p.startsWith('square_00'))) {
    if (/\.(h5|parquet)$/.test(name)) return { role: name.endsWith('.h5') ? 'counts' : 'positions', label: name.endsWith('.h5') ? 'Gene counts (binned)' : 'Bin positions', platform: 'visium_hd' };
  }
  if (/^cells\.(parquet|csv|csv\.gz)$/.test(name)) return { role: 'cells', label: 'Xenium cell table', platform: 'xenium' };
  if (name === 'experiment.xenium') return { role: 'other', label: 'Xenium run description', platform: 'xenium' };
  if (/_imagealignment\.csv$/.test(name)) return { role: 'alignment_file', label: 'Xenium Explorer alignment file', platform: null };
  if (name.endsWith('.json') && /(loupe|align)/.test(name)) return { role: 'alignment_file', label: 'Loupe alignment file', platform: null };
  if (name.endsWith('.h5ad')) return { role: 'counts', label: 'Cell table with counts', platform: 'cell_table' };
  if (IMAGE_EXT.has(ext)) return { role: 'tissue_image', label: 'Tissue image', platform: null };
  return { role: 'other', label: 'Other file', platform: null };
}

function entry(filePath, slotRole, slotLabel) {
  const c = classify(filePath);
  const missing = filePath.split('/').includes('missing');
  let role = slotRole ?? c.role;
  let ok = !missing;
  let note = null;
  if (missing) note = 'This file was not found.';
  else if (slotRole === 'tissue_image' && c.role !== 'tissue_image' && c.role !== 'reference_image') {
    ok = false;
    note = 'This does not look like an image file.';
  } else if (slotRole === 'alignment_file' && c.role !== 'alignment_file') {
    ok = false;
    note = 'This does not look like an alignment file.';
  } else if (!slotRole && c.role === 'other') note = 'This is not a kind of file TissueTie recognises.';
  return { path: filePath, role, label: slotLabel ?? c.label, ok, note, platform: c.platform };
}

export function inspect(body) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw new ApiError('invalid', 'The request must name the files to inspect.');
  const fields = {};
  if (body.tissue_image !== null && body.tissue_image !== undefined && typeof body.tissue_image !== 'string') fields.tissue_image = 'This must be a path or null.';
  if (!Array.isArray(body.molecular) || !body.molecular.every((m) => typeof m === 'string')) fields.molecular = 'This must be a list of paths.';
  for (const k of ['reference_image', 'alignment_file'])
    if (body[k] !== undefined && typeof body[k] !== 'string') fields[k] = 'This must be a path.';
  if (Object.keys(fields).length) throw new ApiError('invalid', 'The files to inspect are not in the expected form.', fields);

  const files = [];
  const problems = [];
  if (body.tissue_image) files.push(entry(body.tissue_image, 'tissue_image', 'Tissue image'));
  else problems.push('No tissue image was chosen.');
  const molecular = body.molecular.map((p) => entry(p, null, null));
  files.push(...molecular);
  if (!molecular.length) problems.push('No molecular files were chosen.');
  if (body.reference_image) files.push(entry(body.reference_image, 'reference_image', 'Reference picture'));
  if (body.alignment_file) files.push(entry(body.alignment_file, 'alignment_file', null));
  for (const f of files) if (!f.ok) problems.push(`${path.basename(f.path)}: ${f.note}`);

  const platforms = molecular.map((f) => f.platform).filter(Boolean);
  const platform = ['visium_hd', 'xenium', 'cell_table', 'visium'].find((p) => platforms.includes(p)) ?? 'unknown';
  const roles = new Set(molecular.map((f) => f.role));
  if (molecular.length && platform === 'unknown') problems.push('The molecular files are not a layout TissueTie recognises.');
  if (platform === 'visium' && !roles.has('positions')) problems.push('The Visium spot positions file (tissue_positions) is missing.');
  if (platform === 'visium' && !roles.has('scale_factors') && !body.alignment_file) problems.push('The Visium scale factors file (scalefactors_json.json) is missing.');
  if (platform === 'xenium' && !roles.has('cells')) problems.push('The Xenium cell table (cells.parquet or cells.csv.gz) is missing.');
  if (platform === 'visium_hd' && !roles.has('counts')) problems.push('The Visium HD binned output folder is missing.');

  let perPx = null;
  if (body.tissue_image && files[0]?.ok) {
    const ext = path.extname(body.tissue_image).toLowerCase();
    if (PIXEL_SIZE_EXT.has(ext)) perPx = { value: 0.5, source: 'The image file header.' };
    else if (platform === 'visium' && roles.has('scale_factors')) perPx = { value: 0.5, source: 'The scale factors file.' };
    else problems.push('The tissue picture has no pixel size in its header, so the pixel size would have to be entered by hand.');
  }
  const unit = { visium: 'spot', visium_hd: 'bin', xenium: 'cell', cell_table: 'cell' }[platform] ?? null;
  return {
    platform,
    unit,
    ready: problems.length === 0,
    files: files.map(({ platform: _p, ...f }) => f),
    tissue_um_per_px: perPx,
    problems,
  };
}

export function listFolder(rawPath) {
  const tree = JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'files.json'), 'utf8'));
  const want = (rawPath ?? '').trim().replace(/(.)\/+$/, '$1') || tree.home;
  const entries = tree.dirs[want];
  if (!entries) throw new ApiError('not_found', 'That folder was not found.');
  const parent = want === '/' ? null : want.slice(0, want.lastIndexOf('/')) || '/';
  return { path: want, parent, entries };
}
