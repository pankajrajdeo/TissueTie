import { ApiError } from './http.mjs';
import { compose, inverse, parseMatrix } from './geometry.mjs';

const XENIUM_UM_PER_PX = 0.2125;
export const IMPORT_FORMATS = ['explorer_csv', 'tissuetie_record'];

function bad(message, field = 'text') {
  return new ApiError('invalid', message, { [field]: message });
}

function fromExplorer(text, ump) {
  const values = (String(text).match(/[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g) ?? []).map(Number);
  if (values.length !== 9) throw bad(`The Explorer alignment file must hold a 3 by 3 matrix (nine numbers); this one holds ${values.length}.`);
  if (values[6] !== 0 || values[7] !== 0 || values[8] !== 1) throw bad(`The Explorer alignment file has a last row of ${values.slice(6).join(', ')}; it must be 0, 0, 1.`);
  const rows = [values.slice(0, 3), values.slice(3, 6)];
  return inverse(compose([[XENIUM_UM_PER_PX, 0, 0], [0, XENIUM_UM_PER_PX, 0]], compose(rows, [[1 / ump, 0, 0], [0, 1 / ump, 0]])));
}

function fromRecord(text) {
  let record;
  try {
    record = JSON.parse(text);
  } catch {
    throw bad('This file is not a TissueTie record: it is not valid JSON.');
  }
  if (!record || typeof record !== 'object' || !('matrix' in record)) throw bad('This file is not a TissueTie record: it has no matrix.');
  return record.matrix;
}

export function parseImport(body, imageUmPerPx) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw new ApiError('invalid', 'The request must say which format and give the text of the transform.');
  if (!IMPORT_FORMATS.includes(body.format)) throw new ApiError('invalid', `The format must be ${IMPORT_FORMATS.join(' or ')}.`, { format: `This must be ${IMPORT_FORMATS.join(' or ')}.` });
  if (typeof body.text !== 'string' || !body.text.trim()) throw bad('The file is empty.');
  if (body.text.length > 200000) throw bad('The file is too large to be a single transform.');
  const matrix = body.format === 'explorer_csv' ? fromExplorer(body.text, imageUmPerPx ?? 1) : fromRecord(body.text);
  const parsed = matrix && parseMatrix(matrix);
  if (!parsed) throw bad('The matrix in this file collapses the points to a line or a point, so it cannot be a placement.');
  return { matrix: parsed, format: body.format };
}
