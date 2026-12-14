import { ApiError } from './http.mjs';

export const PROPOSERS = [
  { id: 'supplied', label: 'Supplied alignment file', installed: true, note: null },
  { id: 'image_features', label: 'Matched image features', installed: true, note: null },
  { id: 'footprint', label: 'Tissue outline', installed: true, note: null },
  { id: 'nucleus_density', label: 'Nucleus density', installed: true, note: null },
];

export const COMPONENTS = [
  { id: 'elastix', label: 'Non-rigid refinement (ITK-elastix)', installed: true, note: null },
  {
    id: 'learned_matcher',
    label: 'Learned image matcher',
    installed: false,
    note: 'Not installed on this computer.',
  },
];

const EXPORT_KINDS = ['transforms', 'explorer_csv', 'summary'];

function field(key, group, label, description, type, defaultValue, extra = {}) {
  return { key, group, label, description, type, unit: extra.unit ?? null, ...(extra.min !== undefined ? { min: extra.min } : {}), ...(extra.max !== undefined ? { max: extra.max } : {}), ...(extra.choices ? { choices: extra.choices } : {}), default: defaultValue };
}

const SHORTCUTS = [
  ['next', 'j', 'Next section', 'The key that moves to the next section in the queue.'],
  ['previous', 'k', 'Previous section', 'The key that moves to the previous section in the queue.'],
  ['accept', 'a', 'Accept', 'The key that accepts the section as it is.'],
  ['flag', 'f', 'Flag', 'The key that flags the section for a re-check.'],
  ['save', 's', 'Save correction', 'The key that saves the correction you have made.'],
  ['reset', 'r', 'Reset correction', 'The key that undoes the correction you have not saved.'],
  ['propose', 'p', 'Propose again', 'The key that asks the automatic step to try this section again.'],
  ['flip_x', 'x', 'Flip left to right', 'The key that mirrors the points from left to right.'],
  ['flip_y', 'y', 'Flip top to bottom', 'The key that mirrors the points from top to bottom.'],
  ['rotate_cw', 'e', 'Turn clockwise', 'The key that turns the points a quarter turn clockwise.'],
  ['rotate_ccw', 'q', 'Turn anticlockwise', 'The key that turns the points a quarter turn anticlockwise.'],
  ['compare', 'c', 'Change comparison', 'The key that switches between overlay, checkerboard and swipe.'],
  ['points', 'v', 'Show or hide points', 'The key that shows or hides the molecular points.'],
  ['landmarks', 'l', 'Landmark mode', 'The key that starts placing landmark pairs.'],
  ['help', '?', 'Show shortcuts', 'The key that opens the list of shortcuts.'],
];

export const FIELDS = [
  field('limits.nucleus_um', 'limits', 'Cell-accurate limit', 'The largest error on unseen tissue for a section to count as cell-accurate.', 'number', 3, { unit: 'um', min: 0.1, max: 1000 }),
  field('limits.tissue_um', 'limits', 'Tissue-accurate limit', 'The largest error for a section to count as tissue-accurate.', 'number', 28, { unit: 'um', min: 0.1, max: 1000 }),
  field('limits.region_um', 'limits', 'Region-level limit', 'The largest error for a section to count as region-level.', 'number', 100, { unit: 'um', min: 0.1, max: 5000 }),
  field('methods.components', 'methods', 'Optional components', 'Which optional components may be used, such as the non-rigid refinement.', 'list', ['elastix'], { choices: COMPONENTS.map((c) => c.id) }),
  field('methods.allow_warp', 'methods', 'Allow a warp', 'Whether a proposer may return a non-rigid warp. Off means only a rigid or affine placement is proposed.', 'boolean', true),
  field('overlay.point_scale', 'overlay', 'Point size', 'How large points are drawn, as a multiple of their true size.', 'number', 1, { min: 0.1, max: 10 }),
  field('overlay.opacity', 'overlay', 'Point opacity', 'How solid the points look over the tissue.', 'number', 0.8, { min: 0.1, max: 1 }),
  field('overlay.colour', 'overlay', 'Point colour', 'The colour of the points.', 'choice', 'yellow', { choices: ['magenta', 'green', 'cyan', 'yellow', 'white', 'black'] }),
  field('overlay.outline', 'overlay', 'Point outline', 'Whether each point gets a thin light outline so it stays visible on dark tissue.', 'boolean', true),
  field('overlay.compare', 'overlay', 'Comparison view', 'How the review screen opens.', 'choice', 'overlay', { choices: ['overlay', 'checkerboard', 'swipe'] }),
  field('overlay.checker_um', 'overlay', 'Checkerboard square', 'The size of one square of the checkerboard.', 'number', 160, { unit: 'um', min: 10, max: 5000 }),
  field('review.nudge_step_um', 'review', 'Nudge step', 'How far one arrow press moves the points.', 'choice', 5, { unit: 'um', choices: ['1', '5', '20', '50'] }),
  field('display.length_unit', 'display', 'Length unit', 'Whether lengths are shown in micrometres or millimetres.', 'choice', 'um', { choices: ['um', 'mm'] }),
  field('display.number_format', 'display', 'Number format', 'Whether numbers follow the browser language or use a plain point and no grouping.', 'choice', 'locale', { choices: ['locale', 'plain'] }),
  field('display.theme', 'display', 'Theme', 'Whether the app follows the system, or is always light or always dark.', 'choice', 'system', { choices: ['system', 'light', 'dark'] }),
  field('display.density', 'display', 'Spacing', 'How much space the tables and panels leave around their content.', 'choice', 'comfortable', { choices: ['comfortable', 'compact'] }),
  field('export.kinds', 'export', 'Batch export', 'What a batch export writes.', 'list', ['transforms', 'summary'], { choices: EXPORT_KINDS }),
  field('export.table_format', 'export', 'Table format', 'Whether the summary table is tab separated or comma separated.', 'choice', 'tsv', { choices: ['tsv', 'csv'] }),
  field('export.figure_format', 'export', 'Figure format', 'Whether the report figure is saved as SVG or PDF.', 'choice', 'svg', { choices: ['svg', 'pdf'] }),
  ...SHORTCUTS.map(([action, key, label, description]) => field(`shortcuts.${action}`, 'shortcuts', label, description, 'key', key)),
];

const BY_KEY = new Map(FIELDS.map((f) => [f.key, f]));

export function defaults() {
  const out = {};
  for (const f of FIELDS) out[f.key] = structuredClone(f.default);
  return out;
}

function checkValue(f, value) {
  if (f.type === 'number' || f.type === 'integer') {
    if (typeof value !== 'number' || !Number.isFinite(value)) return 'This must be a number.';
    if (f.type === 'integer' && !Number.isInteger(value)) return 'This must be a whole number.';
    if (f.min !== undefined && value < f.min) return `This must be at least ${f.min}.`;
    if (f.max !== undefined && value > f.max) return `This must be at most ${f.max}.`;
    return null;
  }
  if (f.type === 'boolean') return typeof value === 'boolean' ? null : 'This must be on or off.';
  if (f.type === 'choice') {
    if (!f.choices.includes(String(value))) return `This must be one of: ${f.choices.join(', ')}.`;
    return null;
  }
  if (f.type === 'list') {
    if (!Array.isArray(value) || !value.every((v) => typeof v === 'string')) return 'This must be a list of names.';
    if (new Set(value).size !== value.length) return 'A name appears more than once.';
    const bad = value.find((v) => !f.choices.includes(v));
    if (bad !== undefined) return `"${bad}" is not one of: ${f.choices.join(', ')}.`;
    if (f.key === 'methods.components') {
      const missing = value.find((v) => !COMPONENTS.find((c) => c.id === v)?.installed);
      if (missing !== undefined) return `"${missing}" is not installed.`;
    }
    return null;
  }
  if (f.type === 'key') {
    if (typeof value !== 'string' || [...value].length !== 1 || value === ' ') return 'This must be a single key.';
    return null;
  }
  return null;
}

function normalise(f, value) {
  if (f.type === 'choice' && typeof f.default === 'number') return Number(value);
  return value;
}

export class SettingsStore {
  constructor() {
    this.user = {};
    this.projects = new Map();
  }

  scopeValues(project) {
    if (!project) return this.user;
    if (!this.projects.has(project)) this.projects.set(project, {});
    return this.projects.get(project);
  }

  effective(project) {
    return { ...defaults(), ...this.user, ...(project ? this.projects.get(project) ?? {} : {}) };
  }

  limits(project) {
    const v = this.effective(project);
    return { nucleus_um: v['limits.nucleus_um'], tissue_um: v['limits.tissue_um'], region_um: v['limits.region_um'] };
  }

  put(project, changes) {
    if (typeof changes !== 'object' || changes === null || Array.isArray(changes)) {
      throw new ApiError('invalid', 'The values must be an object of settings.', { values: 'This must be an object.' });
    }
    const fields = {};
    for (const [key, value] of Object.entries(changes)) {
      const f = BY_KEY.get(key);
      if (!f) {
        fields[key] = 'This is not a setting.';
        continue;
      }
      const problem = checkValue(f, value);
      if (problem) fields[key] = problem;
    }
    if (Object.keys(fields).length) throw new ApiError('invalid', 'One or more settings are not valid.', fields);
    const merged = { ...this.effective(project) };
    for (const [key, value] of Object.entries(changes)) merged[key] = normalise(BY_KEY.get(key), value);
    if (!(merged['limits.nucleus_um'] <= merged['limits.tissue_um'] && merged['limits.tissue_um'] <= merged['limits.region_um'])) {
      const touched = Object.keys(changes).filter((k) => k.startsWith('limits.'));
      const out = {};
      for (const k of touched) out[k] = 'The limits must grow from cell to tissue to region.';
      throw new ApiError('invalid', 'The limits must grow from cell to tissue to region.', out);
    }
    const shortcuts = Object.keys(merged).filter((k) => k.startsWith('shortcuts.'));
    const seen = new Map();
    const clash = {};
    for (const k of shortcuts) {
      const v = merged[k];
      if (seen.has(v)) {
        if (k in changes) clash[k] = `The key "${v}" is already used by ${seen.get(v)}.`;
        else clash[seen.get(v)] = `The key "${v}" is already used by ${k}.`;
      } else seen.set(v, k);
    }
    if (Object.keys(clash).length) throw new ApiError('invalid', 'Two actions cannot share a key.', clash);
    const scope = this.scopeValues(project);
    for (const [key, value] of Object.entries(changes)) scope[key] = normalise(BY_KEY.get(key), value);
  }

  reset(project, keys) {
    const scope = this.scopeValues(project);
    if (keys === undefined || keys === null) {
      for (const k of Object.keys(scope)) delete scope[k];
      return;
    }
    if (!Array.isArray(keys) || !keys.every((k) => typeof k === 'string')) {
      throw new ApiError('invalid', 'The keys must be a list of setting names.', { keys: 'This must be a list of names.' });
    }
    const fields = {};
    for (const k of keys) if (!BY_KEY.has(k)) fields[k] = 'This is not a setting.';
    if (Object.keys(fields).length) throw new ApiError('invalid', 'One or more settings are not valid.', fields);
    for (const k of keys) delete scope[k];
  }

  view(project, filePath) {
    return {
      scope: project ? 'project' : 'user',
      file: filePath,
      values: this.effective(project),
      defaults: defaults(),
      fields: FIELDS,
      available: { components: COMPONENTS },
    };
  }
}
