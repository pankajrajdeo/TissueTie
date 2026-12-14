export function compose(a, b) {
  return [
    [
      a[0][0] * b[0][0] + a[0][1] * b[1][0],
      a[0][0] * b[0][1] + a[0][1] * b[1][1],
      a[0][0] * b[0][2] + a[0][1] * b[1][2] + a[0][2],
    ],
    [
      a[1][0] * b[0][0] + a[1][1] * b[1][0],
      a[1][0] * b[0][1] + a[1][1] * b[1][1],
      a[1][0] * b[0][2] + a[1][1] * b[1][2] + a[1][2],
    ],
  ];
}

export function inverse(m) {
  const det = m[0][0] * m[1][1] - m[0][1] * m[1][0];
  if (!Number.isFinite(det) || Math.abs(det) < 1e-12) return null;
  const a = m[1][1] / det;
  const b = -m[0][1] / det;
  const c = -m[1][0] / det;
  const d = m[0][0] / det;
  return [
    [a, b, -(a * m[0][2] + b * m[1][2])],
    [c, d, -(c * m[0][2] + d * m[1][2])],
  ];
}

export function applyPoint(m, x, y) {
  return [m[0][0] * x + m[0][1] * y + m[0][2], m[1][0] * x + m[1][1] * y + m[1][2]];
}

export function parseMatrix(value) {
  if (!Array.isArray(value) || (value.length !== 2 && value.length !== 3)) return null;
  const rows = value.slice(0, 2);
  for (const row of rows) {
    if (!Array.isArray(row) || row.length !== 3 || !row.every((v) => typeof v === 'number' && Number.isFinite(v))) return null;
  }
  if (value.length === 3) {
    const last = value[2];
    if (!Array.isArray(last) || last.length !== 3 || last[0] !== 0 || last[1] !== 0 || last[2] !== 1) return null;
  }
  const m = rows.map((r) => r.slice());
  return inverse(m) ? m : null;
}

export function parseFlatMatrix(text) {
  const parts = String(text).split(',').map(Number);
  if (parts.length !== 6 || !parts.every(Number.isFinite)) return null;
  return [
    [parts[0], parts[1], parts[2]],
    [parts[3], parts[4], parts[5]],
  ];
}

export function correctionAbout(correction, centre) {
  let m = [
    [1, 0, 0],
    [0, 1, 0],
  ];
  const [cx, cy] = centre;
  const toOrigin = [
    [1, 0, -cx],
    [0, 1, -cy],
  ];
  const back = [
    [1, 0, cx],
    [0, 1, cy],
  ];
  let local = [
    [1, 0, 0],
    [0, 1, 0],
  ];
  if (correction.flip === 'x') local = compose([[-1, 0, 0], [0, 1, 0]], local);
  if (correction.flip === 'y') local = compose([[1, 0, 0], [0, -1, 0]], local);
  if (correction.rotate_deg === 90) local = compose([[0, -1, 0], [1, 0, 0]], local);
  if (correction.rotate_deg === 180) local = compose([[-1, 0, 0], [0, -1, 0]], local);
  if (correction.rotate_deg === 270) local = compose([[0, 1, 0], [-1, 0, 0]], local);
  m = compose(back, compose(local, toOrigin));
  if (correction.nudge_um) {
    m = compose(
      [
        [1, 0, correction.nudge_um[0]],
        [0, 1, correction.nudge_um[1]],
      ],
      m,
    );
  }
  return m;
}

function solve3(a, b) {
  const m = a.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < 3; col++) {
    let piv = col;
    for (let r = col + 1; r < 3; r++) if (Math.abs(m[r][col]) > Math.abs(m[piv][col])) piv = r;
    if (Math.abs(m[piv][col]) < 1e-9) return null;
    [m[col], m[piv]] = [m[piv], m[col]];
    for (let r = 0; r < 3; r++) {
      if (r === col) continue;
      const f = m[r][col] / m[col][col];
      for (let c = col; c < 4; c++) m[r][c] -= f * m[col][c];
    }
  }
  return [m[0][3] / m[0][0], m[1][3] / m[1][1], m[2][3] / m[2][2]];
}

export function fitAffine(rows) {
  const ata = [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0],
  ];
  const bx = [0, 0, 0];
  const by = [0, 0, 0];
  for (const [lx, ly, tx, ty] of rows) {
    const v = [lx, ly, 1];
    for (let i = 0; i < 3; i++) {
      for (let j = 0; j < 3; j++) ata[i][j] += v[i] * v[j];
      bx[i] += v[i] * tx;
      by[i] += v[i] * ty;
    }
  }
  const sx = solve3(ata, bx);
  const sy = solve3(ata, by);
  if (!sx || !sy) return null;
  const matrix = [sx, sy];
  if (!inverse(matrix)) return null;
  let sum = 0;
  for (const [lx, ly, tx, ty] of rows) {
    const [px, py] = applyPoint(matrix, lx, ly);
    sum += (px - tx) ** 2 + (py - ty) ** 2;
  }
  return { matrix, rms: Math.sqrt(sum / rows.length) };
}

export function round(v, digits = 4) {
  if (v === null || v === undefined) return null;
  const k = 10 ** digits;
  return Math.round(v * k) / k;
}
