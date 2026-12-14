export const STATUS = {
  not_found: 404,
  invalid: 400,
  refused: 403,
  not_displayable: 403,
  busy: 409,
  conflict: 409,
  failed: 500,
};

export class ApiError extends Error {
  constructor(code, message, fields) {
    super(message);
    this.code = code;
    this.fields = fields;
  }
}

export function sendJson(res, status, body, extra = {}) {
  const text = JSON.stringify(body);
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(text), ...extra });
  res.end(text);
}

export function sendError(res, err, extra = {}) {
  if (err instanceof ApiError) {
    const error = { code: err.code, message: err.message };
    if (err.fields) error.fields = err.fields;
    sendJson(res, STATUS[err.code] ?? 500, { error }, extra);
    return;
  }
  sendJson(res, 500, { error: { code: 'failed', message: 'The server hit an unexpected problem.' } }, extra);
}

export function sendRaw(res, status, body, headers, extra = {}) {
  res.writeHead(status, { 'Content-Length': body.length, ...headers, ...extra });
  res.end(body);
}

export function readBody(req, limit = 2_000_000) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (c) => {
      size += c.length;
      if (size > limit) {
        reject(new ApiError('invalid', 'The request is too large.'));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on('end', () => {
      if (!chunks.length) return resolve(undefined);
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8')));
      } catch {
        reject(new ApiError('invalid', 'The request body is not valid JSON.'));
      }
    });
    req.on('error', reject);
  });
}
