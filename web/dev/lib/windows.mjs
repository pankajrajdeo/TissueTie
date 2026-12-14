import { applyPoint } from './geometry.mjs';
import { hashUnit, quantile } from './measure.mjs';

export const WINDOW_UM = 200;
const REPORT_BLOCK_UM = 400;
const MIN_POINTS = { cell: 6, spot: 3, bin: 6 };
const MIN_MEASURED = 3;
const ROUTES = {
  windows: { covered_share: 0.75, passed_share: 0.9, largest_unread_share_max: 0.15 },
  keypoints: { covered_share: 0.5, passed_share: 0.9, largest_unread_share_max: null },
};
export const CAUTION_COVERED = 0.86;
const REASONS = {
  inconclusive: ['ambiguous: a second separated peak is nearly as high', 'no clear agreement with the nuclei beyond the displaced copies'],
  not_measurable: 'too few landmarks',
};

export const routeOf = (base) => (base.unit === 'cell' ? 'windows' : 'keypoints');
export const minPoints = (base) => MIN_POINTS[base.unit] ?? 6;

const unread = (base, x, y) => {
  const spec = base.unread ?? {};
  if ((spec.blocks ?? []).some((b) => x >= b[0] && x <= b[1] && y >= b[2] && y <= b[3])) return true;
  return hashUnit(`${base.key}:unread:${x}:${y}`) < (spec.rate ?? 0.04);
};

export function windowRecords(base, matrix, limits) {
  const prep = base.prep;
  const cells = new Map();
  for (let i = 0; i < prep.layerX.length; i++) {
    const x = Math.floor(prep.tx[i] / WINDOW_UM);
    const y = Math.floor(prep.ty[i] / WINDOW_UM);
    const key = `${x}:${y}`;
    let cell = cells.get(key);
    if (!cell) cells.set(key, (cell = { x, y, dx: [], dy: [] }));
    const [px, py] = applyPoint(matrix, prep.layerX[i], prep.layerY[i]);
    cell.dx.push(px - prep.tx[i]);
    cell.dy.push(py - prep.ty[i]);
  }
  const min = minPoints(base);
  return [...cells.values()]
    .map((c) => {
      const n = c.dx.length;
      const common = { x: c.x, y: c.y, size_um: WINDOW_UM, n, resolved_by_neighbours: false };
      if (n < min)
        return { ...common, state: 'not_measurable', offset_um: null, length_um: null, report: false, passed_nucleus_level: false, passed_tissue_level: false, reason: REASONS.not_measurable };
      if (unread(base, c.x, c.y)) {
        const reason = REASONS.inconclusive[Math.floor(hashUnit(`${base.key}:why:${c.x}:${c.y}`) * REASONS.inconclusive.length)];
        return { ...common, state: 'inconclusive', offset_um: null, length_um: null, report: false, passed_nucleus_level: false, passed_tissue_level: false, reason };
      }
      const jx = (hashUnit(`${base.key}:jx:${c.x}:${c.y}`) - 0.5) * prep.noise * 2;
      const jy = (hashUnit(`${base.key}:jy:${c.x}:${c.y}`) - 0.5) * prep.noise * 2;
      const ox = quantile(c.dx, 0.5) + jx;
      const oy = quantile(c.dy, 0.5) + jy;
      const length = Math.hypot(ox, oy);
      const bx = Math.floor((c.x * WINDOW_UM) / REPORT_BLOCK_UM);
      const by = Math.floor((c.y * WINDOW_UM) / REPORT_BLOCK_UM);
      return {
        ...common,
        state: 'measured',
        offset_um: [Math.round(ox * 1000) / 1000, Math.round(oy * 1000) / 1000],
        length_um: Math.round(length * 1000) / 1000,
        report: Math.abs(bx + by) % 2 === 1,
        passed_nucleus_level: length <= limits.nucleus_um,
        passed_tissue_level: length <= limits.tissue_um,
        reason: null,
      };
    })
    .sort((a, b) => a.y - b.y || a.x - b.x);
}

export function largestUnread(records) {
  const open = new Map(records.filter((w) => w.state === 'inconclusive').map((w) => [`${w.x}:${w.y}`, w]));
  let best = 0;
  for (const start of [...open.values()]) {
    if (!open.has(`${start.x}:${start.y}`)) continue;
    open.delete(`${start.x}:${start.y}`);
    const stack = [start];
    let size = 0;
    while (stack.length) {
      const cur = stack.pop();
      size += 1;
      for (let dx = -1; dx <= 1; dx++)
        for (let dy = -1; dy <= 1; dy++) {
          const k = `${cur.x + dx}:${cur.y + dy}`;
          const next = open.get(k);
          if (next) {
            open.delete(k);
            stack.push(next);
          }
        }
    }
    best = Math.max(best, size);
  }
  return best;
}

function seeded(seed) {
  let s = Math.floor(seed * 2 ** 31) || 1;
  return () => {
    s = (Math.imul(s, 1103515245) + 12345) & 0x7fffffff;
    return s / 0x7fffffff;
  };
}

function bootstrap(values, q, seed) {
  if (values.length < 2) return null;
  const rand = seeded(seed);
  const stats = [];
  for (let b = 0; b < 200; b++) {
    const draw = Array.from({ length: values.length }, () => values[Math.floor(rand() * values.length)]);
    stats.push(quantile(draw, q));
  }
  return [Math.round(quantile(stats, 0.025) * 1000) / 1000, Math.round(quantile(stats, 0.975) * 1000) / 1000];
}

const share = (v) => Math.round(v * 10000) / 10000;

export function summarise(base, records) {
  const route = routeOf(base);
  const measurable = records.filter((w) => w.state !== 'not_measurable');
  const measured = records.filter((w) => w.state === 'measured');
  const inconclusive = records.filter((w) => w.state === 'inconclusive');
  const report = measured.filter((w) => w.report);
  const pool = (report.length >= MIN_MEASURED ? report : measured).map((w) => w.length_um);
  const covered = measurable.length ? measured.length / measurable.length : 0;
  const passed = (key) => (measured.length ? measured.filter((w) => w[key]).length / measured.length : null);
  const group = largestUnread(records);
  const p90 = pool.length ? quantile(pool, 0.9) : null;
  const median = pool.length ? quantile(pool, 0.5) : null;
  return {
    route,
    n_windows: records.length,
    n_measurable: measurable.length,
    n_measured: measured.length,
    n_inconclusive: inconclusive.length,
    covered_share: share(covered),
    inconclusive_share: share(measurable.length ? inconclusive.length / measurable.length : 0),
    largest_unread_share: route === 'windows' ? share(measured.length ? group / measured.length : 0) : null,
    passed_share: { nucleus_level: base.unit === 'cell' ? passed('passed_nucleus_level') : null, tissue_level: passed('passed_tissue_level') },
    needs: ROUTES[route],
    p90,
    registration_error: {
      median_um: median === null ? null : Math.round(median * 1000) / 1000,
      p90_um: p90 === null ? null : Math.round(p90 * 1000) / 1000,
      p90_interval_um: bootstrap(pool, 0.9, hashUnit(`${base.key}:p90`)),
      median_interval_um: bootstrap(pool, 0.5, hashUnit(`${base.key}:med`)),
    },
  };
}

const two = (v) => v.toFixed(2);
const three = (v) => v.toFixed(3);

export function pendingReason(s) {
  const need = s.needs;
  const fails = [];
  if (!s.n_measurable) return `the covered share is 0.00 and the tier needs ${two(need.covered_share)}: no window of the layer holds enough landmarks to be measured`;
  if (s.covered_share < need.covered_share)
    fails.push([(need.covered_share - s.covered_share) / need.covered_share, `the covered share is ${two(s.covered_share)} and the tier needs ${two(need.covered_share)}`]);
  if (need.largest_unread_share_max !== null && s.largest_unread_share > need.largest_unread_share_max)
    fails.push([
      (s.largest_unread_share - need.largest_unread_share_max) / need.largest_unread_share_max,
      `the largest connected region of unread windows is ${three(s.largest_unread_share)} of the section and the tier allows ${three(need.largest_unread_share_max)}`,
    ]);
  if (s.n_measured < MIN_MEASURED) fails.push([1, `${s.n_measured} windows were measured and the tier needs ${MIN_MEASURED}`]);
  else if (s.passed_share.tissue_level < need.passed_share)
    fails.push([(need.passed_share - s.passed_share.tissue_level) / need.passed_share, `the passed share is ${two(s.passed_share.tissue_level)} and the tissue level needs ${two(need.passed_share)}`]);
  if (!fails.length) return null;
  return fails.sort((a, b) => b[0] - a[0]).map((f) => f[1]).join('; ');
}

export function assess(base, matrix, limits, meas) {
  const records = windowRecords(base, matrix, limits);
  const s = summarise(base, records);
  const reason = pendingReason(s);
  let tier = 'pending';
  if (!reason) {
    tier = base.unit === 'cell' && s.passed_share.nucleus_level >= s.needs.passed_share ? 'nucleus_verified' : 'tissue_verified';
  }
  const unseen = s.p90 === null ? null : s.p90;
  return {
    records,
    minPoints: minPoints(base),
    summary: s,
    tier,
    reason: tier === 'pending' ? reason : null,
    meas: { ...meas, unseen_um: unseen },
  };
}

export function cautionFor(base, summary) {
  if (summary.route !== 'keypoints' || summary.covered_share >= CAUTION_COVERED) return [];
  return [`the covered share is ${two(summary.covered_share)} and this route cautions below ${two(CAUTION_COVERED)}, where a displaced layer could not be told from a placed one`];
}

export function verifiedSentences(base, tier) {
  if (tier === 'pending') return { verified: null, not_verified: 'No placement reached a tier, so nothing about where the layer sits in the image is verified.' };
  if (base.unit === 'cell')
    return {
      verified: 'The layer agrees with the image in the windows where it could be read.',
      not_verified: 'That the layer agrees with the image in the windows that could not be read.',
    };
  return {
    verified: 'The registration of the image to the layer’s own image.',
    not_verified: 'Where the layer’s points sit in the image: only the image-to-image registration was measured.',
  };
}
