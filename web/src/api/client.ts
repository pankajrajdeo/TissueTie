import { plainMessage } from '../utils/sentences';

export class ApiError extends Error {
  code: string;
  fields?: Record<string, string>;
  status: number;
  constructor(
    status: number,
    code: string,
    message: string,
    fields?: Record<string, string>
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

export const apiRoot = () =>
  (import.meta.env?.VITE_API_ROOT as string | undefined) ?? '';

const fail = async (res: Response): Promise<never> => {
  let body: any = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  const e = body?.error;
  throw new ApiError(
    res.status,
    e?.code ?? 'failed',
    plainMessage(e?.message ?? `The server answered ${res.status}, with nothing to say about it.`),
    e?.fields
  );
};

const send = async (path: string, init?: RequestInit): Promise<Response> => {
  let res: Response;
  try {
    res = await fetch(`${apiRoot()}/api${path}`, init);
  } catch {
    throw new ApiError(
      0,
      'unreachable',
      'The TissueTie backend did not answer. Check that `tissuetie serve` is running.'
    );
  }
  if (!res.ok) await fail(res);
  return res;
};

export const request = async <T>(
  path: string,
  init?: RequestInit
): Promise<T> => (await send(path, init)).json() as Promise<T>;

export const post = <T>(path: string, body?: unknown, signal?: AbortSignal) =>
  request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal
  });

export const put = <T>(path: string, body: unknown) =>
  request<T>(path, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });

export const download = async (path: string, body: unknown) => {
  const res = await send(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });
  const disposition = res.headers.get('Content-Disposition') ?? '';
  const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? 'tissuetie';
  return { blob: await res.blob(), name };
};

export const bytes = async (path: string, signal?: AbortSignal) => {
  const res = await send(path, { signal });
  return { buffer: await res.arrayBuffer(), headers: res.headers };
};

export const url = (path: string) => `${apiRoot()}${path}`;

export const enc = encodeURIComponent;
