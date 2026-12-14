export interface Sh<T> {
  readonly phantom?: T;
  readonly optional?: boolean;
  readonly check: (value: unknown, path: string, out: string[]) => void;
}

export type Infer<S> = S extends Sh<infer T> ? T : never;

const kind = (v: unknown) => (v === null ? 'null' : Array.isArray(v) ? 'array' : typeof v);

const leaf = <T>(name: string, ok: (v: unknown) => boolean): Sh<T> => ({
  check: (v, path, out) => {
    if (!ok(v)) out.push(`${path} should be ${name} and is ${kind(v)}${typeof v === 'number' ? ` ${v}` : ''}`);
  }
});

export const str = leaf<string>('a string', (v) => typeof v === 'string');
export const num = leaf<number>('a number', (v) => typeof v === 'number' && Number.isFinite(v));
export const int = leaf<number>('an integer', (v) => Number.isInteger(v));
export const bool = leaf<boolean>('a boolean', (v) => typeof v === 'boolean');
export const any: Sh<unknown> = { check: () => undefined };

export const lit = <T extends string | number>(...values: T[]): Sh<T> => ({
  check: (v, path, out) => {
    if (!values.includes(v as T)) out.push(`${path} should be one of ${values.join(', ')} and is ${JSON.stringify(v)}`);
  }
});

export const nullable = <T>(s: Sh<T>): Sh<T | null> => ({
  check: (v, path, out) => {
    if (v !== null) s.check(v, path, out);
  }
});

export const opt = <T>(s: Sh<T>): Sh<T> & { optional: true } => ({
  optional: true,
  check: (v, path, out) => {
    if (v !== undefined) s.check(v, path, out);
  }
});

export const arr = <T>(s: Sh<T>): Sh<T[]> => ({
  check: (v, path, out) => {
    if (!Array.isArray(v)) {
      out.push(`${path} should be an array and is ${kind(v)}`);
      return;
    }
    v.forEach((item, i) => s.check(item, `${path}[${i}]`, out));
  }
});

export const record = <T>(s: Sh<T>): Sh<Record<string, T>> => ({
  check: (v, path, out) => {
    if (v === null || typeof v !== 'object' || Array.isArray(v)) {
      out.push(`${path} should be an object and is ${kind(v)}`);
      return;
    }
    for (const [k, item] of Object.entries(v)) s.check(item, `${path}.${k}`, out);
  }
});

export const either = <A, B>(a: Sh<A>, b: Sh<B>): Sh<A | B> => ({
  check: (v, path, out) => {
    const first: string[] = [];
    a.check(v, path, first);
    if (!first.length) return;
    const second: string[] = [];
    b.check(v, path, second);
    if (second.length) out.push(`${path} should be a string or a number and is ${kind(v)}`);
  }
});

export const pair = <T>(s: Sh<T>): Sh<[T, T]> => ({
  check: (v, path, out) => {
    if (!Array.isArray(v) || v.length !== 2) {
      out.push(`${path} should be two values and is ${kind(v)}`);
      return;
    }
    s.check(v[0], `${path}[0]`, out);
    s.check(v[1], `${path}[1]`, out);
  }
});

type Optional<S> = S extends { optional: true } ? true : false;
type RequiredKeys<F> = { [K in keyof F]: Optional<F[K]> extends true ? never : K }[keyof F];
type OptionalKeys<F> = { [K in keyof F]: Optional<F[K]> extends true ? K : never }[keyof F];
type ObjectOf<F> = { [K in RequiredKeys<F>]: Infer<F[K]> } & { [K in OptionalKeys<F>]?: Infer<F[K]> };

export const obj = <F extends Record<string, Sh<any>>>(fields: F): Sh<ObjectOf<F>> & { fields: F } => ({
  fields,
  check: (v, path, out) => {
    if (v === null || typeof v !== 'object' || Array.isArray(v)) {
      out.push(`${path} should be an object and is ${kind(v)}`);
      return;
    }
    for (const [k, s] of Object.entries(fields)) {
      if (!(k in (v as object))) {
        if (!s.optional) out.push(`${path}.${k} is missing`);
        continue;
      }
      s.check((v as Record<string, unknown>)[k], `${path}.${k}`, out);
    }
  }
});

export const problems = (shape: Sh<unknown>, value: unknown, path = 'value'): string[] => {
  const out: string[] = [];
  shape.check(value, path, out);
  return out;
};

export const TIER_VALUES = ['nucleus_verified', 'tissue_verified', 'region_level', 'pending'] as const;
export const UNIT_VALUES = ['spot', 'bin', 'cell'] as const;
export const PLATFORM_VALUES = ['visium', 'visium_hd', 'xenium', 'cell_table', 'unknown'] as const;
export const STATUS_VALUES = ['verified', 'needs_review', 'accepted', 'flagged'] as const;
export const REASON_CODES = [
  'pending',
  'region_level',
  'marginal',
  'large_warp',
  'checks_disagree',
  'not_measured',
  'footprint_conflict',
  'scale_conflict',
  'caution',
  'proposed_unverified'
] as const;
export const WINDOW_STATES = ['measured', 'inconclusive', 'not_measurable'] as const;

const matrix = arr(arr(num));
const tier = lit(...TIER_VALUES);
const unit = lit(...UNIT_VALUES);
const platform = lit(...PLATFORM_VALUES);

export const limitsShape = obj({ nucleus_um: num, tissue_um: num, region_um: num });

export const reasonShape = obj({ code: lit(...REASON_CODES), text: str });

export const rowShape = obj({
  section: str,
  layer: str,
  subject: nullable(str),
  group: nullable(str),
  unit,
  platform,
  n_points: int,
  tier,
  residual_um: nullable(num),
  fitted_um: nullable(num),
  proposer: nullable(str),
  proposer_label: nullable(str),
  source: lit('proposed', 'supplied', 'manual'),
  kind: lit('affine', 'warp'),
  status: lit(...STATUS_VALUES),
  reasons: arr(reasonShape),
  reason: nullable(str),
  next_steps: arr(str),
  proposed_unverified: bool,
  thumbnail: nullable(str),
  changed_at: nullable(str),
  has_residual_map: bool
});

export const candidateShape = obj({
  id: str,
  proposer: str,
  label: str,
  tier,
  fitted_um: nullable(num),
  unseen_um: nullable(num),
  n_unseen: int,
  chosen: bool,
  beat_start: nullable(bool),
  note: nullable(str)
});

export const crossCheckShape = obj({
  id: str,
  label: str,
  value_um: nullable(num),
  limit_um: nullable(num),
  flag: bool,
  note: nullable(str)
});

export const residualShape = obj({
  unseen_um: nullable(num),
  fitted_um: nullable(num),
  n_unseen: int,
  n_fitted: int,
  windows_unseen: int,
  null_um: nullable(num),
  basis: str
});

export const imageShape = obj({
  width: int,
  height: int,
  um_per_px: num,
  tile_size: int,
  levels: int,
  tiles: str,
  displayable: bool
});

export const pointsShape = obj({
  url: str,
  count: int,
  diameter_um: num,
  unit,
  legend: arr(obj({ code: int, label: str }))
});

export const orientationShape = obj({
  rotation_deg: lit(0, 90, 180, 270),
  mirrored: bool,
  basis: str,
  best: nullable(num),
  second_best: nullable(num),
  second_best_orientation: nullable(obj({ rotation_deg: int, mirrored: bool })),
  ratio: nullable(num),
  ambiguous: nullable(bool)
});

export const pixelSizeShape = obj({
  declared_um_per_px: nullable(num),
  implied_um_per_px: nullable(num),
  implied_by: str,
  flag: opt(bool),
  refused: opt(bool)
});

export const errorStatsShape = obj({
  per_point: obj({
    noun: lit('spot', 'nucleus', 'cell', 'bin'),
    median_um: nullable(num),
    p90_um: nullable(num),
    n: int,
    includes: opt(nullable(str))
  }),
  systematic_offset: nullable(obj({ median_um: num, window_um: num, n_windows: int }))
});

export const crossCheckResultShape = obj({
  measured: bool,
  agrees: opt(nullable(bool)),
  peak_offset_um: opt(nullable(pair(num))),
  gap_um: opt(nullable(num)),
  tolerance_um: opt(nullable(num))
});

export const qualityShape = obj({
  orientation: nullable(orientationShape),
  pixel_size: nullable(pixelSizeShape),
  error_stats: nullable(errorStatsShape),
  route: nullable(str),
  covered_share: nullable(num),
  passed_share: nullable(obj({ nucleus_level: nullable(num), tissue_level: nullable(num) })),
  inconclusive_share: nullable(num),
  largest_unread_share: nullable(num),
  n_windows: nullable(int),
  n_measurable: nullable(int),
  n_measured: nullable(int),
  n_inconclusive: nullable(int),
  needs: nullable(obj({ covered_share: nullable(num), passed_share: nullable(num), largest_unread_share_max: nullable(num) })),
  registration_error: nullable(
    obj({
      median_um: nullable(num),
      p90_um: nullable(num),
      p90_interval_um: nullable(pair(num)),
      median_interval_um: nullable(pair(num))
    })
  ),
  cautions: arr(str),
  cross_check: nullable(crossCheckResultShape),
  reason: nullable(str),
  verified: nullable(str),
  not_verified: nullable(str)
});

export const detailShape = obj({
  ...rowShape.fields,
  project: str,
  matrix: nullable(matrix),
  centre_um: pair(num),
  residual: residualShape,
  start: nullable(obj({ matrix: nullable(matrix), tier, residual_um: nullable(num), source: str })),
  candidates: arr(candidateShape),
  cross_checks: arr(crossCheckShape),
  decision: nullable(obj({ by: nullable(str), at: nullable(str), note: nullable(str) })),
  saved: nullable(obj({ by: str, at: str })),
  image: nullable(imageShape),
  reference: nullable(obj({ label: str, tiles: str })),
  points: pointsShape,
  picture: nullable(str),
  correctable: bool,
  why_not: nullable(str),
  notes: arr(str),
  limits: limitsShape,
  quality: nullable(qualityShape),
  residual_map: nullable(str)
});

export const windowShape = obj({
  x: int,
  y: int,
  size_um: num,
  state: lit(...WINDOW_STATES),
  n: int,
  offset_um: nullable(pair(num)),
  length_um: nullable(num),
  report: bool,
  passed_nucleus_level: bool,
  passed_tissue_level: bool,
  resolved_by_neighbours: bool,
  reason: nullable(str)
});

export const residualMapShape = obj({
  window_um: num,
  min_points: int,
  extent_um: pair(num),
  windows: arr(windowShape)
});

export const measurementShape = obj({
  measured: bool,
  reason: nullable(str),
  tier,
  residual_um: nullable(num),
  fitted_um: nullable(num),
  n_unseen: int,
  n_pairs: nullable(int),
  landmark_fit_um: nullable(num),
  matrix: nullable(matrix),
  current: obj({ tier, residual_um: nullable(num) })
});

export const projectShape = obj({
  id: str,
  name: str,
  path: str,
  platform,
  layers: arr(obj({ id: str, unit, platform, label: str })),
  n_sections: int,
  counts: obj({
    nucleus_verified: int,
    tissue_verified: int,
    region_level: int,
    pending: int,
    needs_review: int
  }),
  display_images: bool,
  limits: limitsShape,
  updated_at: str
});

export const jobShape = obj({
  id: str,
  kind: lit('propose', 'align_new'),
  project: nullable(str),
  state: lit('queued', 'running', 'done', 'failed', 'cancelled'),
  progress: obj({ done: int, total: int, step: nullable(str), message: nullable(str) }),
  started_at: nullable(str),
  finished_at: nullable(str),
  items: arr(obj({ section: str, layer: str })),
  error: nullable(str)
});

export const serverShape = obj({
  name: str,
  version: str,
  config_file: str,
  user_config_file: str,
  capabilities: opt(
    nullable(
      obj({
        residual_map: opt(bool),
        import_formats: opt(arr(str)),
        export_kinds: opt(arr(str))
      })
    )
  ),
  development: opt(nullable(obj({ title: str, notes: arr(str) })))
});

export const detectionShape = obj({
  platform,
  unit: nullable(unit),
  ready: bool,
  files: arr(
    obj({
      path: str,
      role: lit(
        'tissue_image',
        'positions',
        'counts',
        'cells',
        'scale_factors',
        'reference_image',
        'alignment_file',
        'other'
      ),
      label: str,
      ok: bool,
      note: nullable(str)
    })
  ),
  tissue_um_per_px: nullable(obj({ value: num, source: str })),
  problems: arr(str)
});

export const folderShape = obj({
  path: str,
  parent: nullable(str),
  entries: arr(obj({ name: str, kind: lit('dir', 'file'), size: nullable(num), role: nullable(str) }))
});

export const settingFieldShape = obj({
  key: str,
  group: lit('limits', 'methods', 'overlay', 'display', 'export', 'review', 'shortcuts'),
  label: str,
  description: str,
  type: lit('number', 'integer', 'boolean', 'choice', 'list', 'key'),
  unit: nullable(str),
  min: opt(num),
  max: opt(num),
  choices: opt(arr(either(str, num))),
  default: any
});

export const choiceShape = obj({ id: str, label: str, installed: bool, note: nullable(str) });

export const settingsShape = obj({
  scope: lit('project', 'user'),
  file: str,
  values: record(any),
  defaults: record(any),
  fields: arr(settingFieldShape),
  available: obj({ components: arr(choiceShape) })
});

export const queueShape = obj({ project: str, rows: arr(rowShape), limits: limitsShape });

export const importShape = obj({
  format: str,
  matrix: matrix,
  measurement: measurementShape
});
