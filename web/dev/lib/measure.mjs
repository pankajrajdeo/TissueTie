import { applyPoint } from './geometry.mjs';

const WINDOW_UM = 400;

export function quantile(values, q) {
  if (!values.length) return null;
  const s = Float64Array.from(values).sort();
  const pos = (s.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return s[lo] + (s[hi] - s[lo]) * (pos - lo);
}

export function hashUnit(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return ((h >>> 0) % 10000) / 10000;
}

export function prepareMeasure(key, unit, layerX, layerY, truth) {
  const n = layerX.length;
  const tx = new Float64Array(n);
  const ty = new Float64Array(n);
  const unseen = [];
  const fitted = [];
  const windows = new Set();
  for (let i = 0; i < n; i++) {
    const [x, y] = applyPoint(truth, layerX[i], layerY[i]);
    tx[i] = x;
    ty[i] = y;
    const wx = Math.floor(x / WINDOW_UM);
    const wy = Math.floor(y / WINDOW_UM);
    if (Math.abs(wx + wy) % 2 === 1) {
      unseen.push(i);
      windows.add(`${wx}:${wy}`);
    } else fitted.push(i);
  }
  const isCell = unit === 'cell';
  return {
    layerX,
    layerY,
    tx,
    ty,
    unseen,
    fitted,
    windowsUnseen: windows.size,
    pitch: isCell ? 40 : 100,
    noise: (isCell ? 0.4 : 1.2) * (0.85 + 0.3 * hashUnit(key)),
    unit,
  };
}

function distances(prep, matrix, indices, dx = 0) {
  const out = new Float64Array(indices.length);
  for (let k = 0; k < indices.length; k++) {
    const i = indices[k];
    const [x, y] = applyPoint(matrix, prep.layerX[i], prep.layerY[i]);
    out[k] = Math.hypot(x + dx - prep.tx[i], y - prep.ty[i]);
  }
  return out;
}

export function measureAgainstTruth(prep, matrix) {
  const du = distances(prep, matrix, prep.unseen);
  const df = distances(prep, matrix, prep.fitted);
  const dn = distances(prep, matrix, prep.unseen, prep.pitch);
  const unseenUm = quantile(du, 0.9) + prep.noise;
  const fittedUm = 0.9 * quantile(df, 0.9) + 0.8 * prep.noise;
  const nullUm = quantile(dn, 0.9) + prep.noise;
  return {
    unseen_um: unseenUm,
    fitted_um: fittedUm,
    null_um: nullUm,
    n_unseen: prep.unseen.length,
    n_fitted: prep.fitted.length,
    windows_unseen: prep.windowsUnseen,
  };
}

export function tierFor(unit, residual, limits, nUnseen) {
  if (residual === null || residual === undefined || nUnseen < 20) return 'pending';
  if (unit === 'cell' && residual <= limits.nucleus_um) return 'nucleus_verified';
  if (residual <= limits.tissue_um) return 'tissue_verified';
  return 'pending';
}

const fmt = (v) => (v < 100 ? v.toFixed(1) : String(Math.round(v)));

export function evaluate(tier, residual, limits, crossChecks = [], pending = null) {
  const reasons = [];
  const flagged = crossChecks.filter((c) => c.flag);
  if (tier === 'pending')
    reasons.push({
      code: 'pending',
      text:
        pending ??
        (residual === null || residual === undefined
          ? 'No error could be measured on unseen tissue, so it has no tier. Fit at least 3 landmark pairs or run Propose again.'
          : `The best placement is off by ${fmt(residual)} µm on unseen tissue, above the ${limits.tissue_um} µm tissue limit, so no tier is earned. Run Propose again or fit landmark pairs.`),
    });
  if (tier === 'region_level')
    reasons.push({
      code: 'region_level',
      text: 'This layer is a set of regions, so it can say which tissue piece a point is in but not which spot or cell.',
    });
  if (tier === 'tissue_verified' && residual !== null && residual > 0.8 * limits.tissue_um)
    reasons.push({
      code: 'marginal',
      text: `The error on unseen tissue is ${fmt(residual)} µm, within 20% of the ${limits.tissue_um} µm tissue limit. Check the overlay before you rely on it.`,
    });
  for (const c of flagged)
    reasons.push({
      code: 'checks_disagree',
      text: `${c.label} is ${fmt(c.value_um)} µm${c.limit_um ? `, above its ${c.limit_um} µm limit` : ''}. Look at the overlay and flag the section if the placement looks wrong.`,
    });
  const verified = (tier === 'tissue_verified' || tier === 'nucleus_verified') && reasons.length === 0;
  return { reasons, status: verified ? 'verified' : 'needs_review' };
}
