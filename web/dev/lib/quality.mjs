import fs from 'node:fs';
import path from 'node:path';
import { applyPoint } from './geometry.mjs';
import { quantile } from './measure.mjs';
import { WINDOW_UM } from './windows.mjs';


let realQuality = null;
export function loadRealQuality(dataDir) {
  if (realQuality) return realQuality;
  const file = path.join(dataDir, 'quality.json');
  realQuality = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {};
  return realQuality;
}

export function orientationOfMatrix(m) {
  const det = m[0][0] * m[1][1] - m[0][1] * m[1][0];
  const mirrored = det < 0;
  const a = mirrored ? -m[0][0] : m[0][0];
  const c = mirrored ? -m[1][0] : m[1][0];
  const turn = ((Math.round(((Math.atan2(c, a) * 180) / Math.PI) / 90) * 90) % 360 + 360) % 360;
  return {
    rotation_deg: turn,
    mirrored,
    basis: 'the stored transform',
    best: null,
    second_best: null,
    second_best_orientation: null,
    ratio: null,
    ambiguous: null,
  };
}

export function residualMapOf(assessment, extent) {
  return { window_um: WINDOW_UM, min_points: assessment.minPoints, extent_um: extent, windows: assessment.records };
}

export function qualityOf(base, matrix, assessment, cautions, sentences) {
  const s = assessment.summary;
  const noun = base.unit === 'cell' ? 'nucleus' : base.unit;
  const meas = assessment.meas;
  const du = [];
  const prep = base.prep;
  for (const i of prep.unseen) {
    const [px, py] = applyPoint(matrix, prep.layerX[i], prep.layerY[i]);
    du.push(Math.hypot(px - prep.tx[i], py - prep.ty[i]));
  }
  const offsets = assessment.records.filter((w) => w.state === 'measured' && w.report).map((w) => w.length_um);
  return {
    orientation: orientationOfMatrix(matrix),
    pixel_size: null,
    error_stats: {
      per_point: {
        noun,
        median_um: Math.round((quantile(du, 0.5) + prep.noise) * 1000) / 1000,
        p90_um: Math.round((quantile(du, 0.9) + prep.noise) * 1000) / 1000,
        n: du.length,
      },
      systematic_offset: offsets.length ? { median_um: Math.round(quantile(offsets, 0.5) * 1000) / 1000, window_um: WINDOW_UM, n_windows: offsets.length } : null,
    },
    route: s.route,
    covered_share: s.covered_share,
    passed_share: s.passed_share,
    inconclusive_share: s.inconclusive_share,
    largest_unread_share: s.largest_unread_share,
    n_windows: s.n_windows,
    n_measurable: s.n_measurable,
    n_measured: s.n_measured,
    n_inconclusive: s.n_inconclusive,
    needs: s.needs,
    registration_error: s.registration_error,
    cautions,
    cross_check: null,
    reason: assessment.reason,
    verified: sentences.verified,
    not_verified: sentences.not_verified,
  };
}

export function emptyQuality(real) {
  return {
    orientation: real?.orientation ?? null,
    pixel_size: real?.pixel_size ?? null,
    error_stats: null,
    route: null,
    covered_share: null,
    passed_share: null,
    inconclusive_share: null,
    largest_unread_share: null,
    n_windows: null,
    n_measurable: null,
    n_measured: null,
    n_inconclusive: null,
    needs: null,
    registration_error: null,
    cautions: [],
    cross_check: null,
    reason: null,
    verified: null,
    not_verified: null,
  };
}
