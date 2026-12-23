// api.js — fetch wrapper: same-origin session cookie, in-flight GET de-dup,
// AbortSignal support, normalised errors (v2 `error` body or v1 `detail`).
// A successful write clears the screen cache, so no screen shows numbers from before it.
import { forget } from './screen-cache.js';

export class ApiError extends Error {
  constructor(status, message, { code = null, traceId = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.traceId = traceId;
  }
}

const inflight = new Map();
let onUnauthorized = () => location.assign('/app/login');

export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

async function parseError(res) {
  let body = null;
  try { body = await res.json(); } catch { /* not JSON (proxy page) */ }
  const e = body?.error;
  if (e?.message) return new ApiError(res.status, e.message, { code: e.code, traceId: e.trace_id });
  const d = body?.detail;
  if (typeof d === 'string') return new ApiError(res.status, d);
  if (d?.message) return new ApiError(res.status, d.message, { code: d.code });
  if (res.status >= 500) return new ApiError(res.status, 'Máy chủ tạm thời không phản hồi. Thử lại sau ít phút.');
  return new ApiError(res.status, `Yêu cầu không thành công (mã ${res.status}).`);
}

export async function request(path, { method = 'GET', body, signal, fetchImpl = fetch } = {}) {
  const isGet = method === 'GET' && body === undefined;
  const key = `${method} ${path}`;
  if (isGet && !signal && inflight.has(key)) return inflight.get(key);

  const p = (async () => {
    const res = await fetchImpl(path, {
      method,
      signal,
      credentials: 'same-origin',
      cache: isGet ? 'no-store' : 'default',
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (res.status === 401) {
      onUnauthorized();
      throw new ApiError(401, 'Cần đăng nhập lại.', { code: 'AUTH_REQUIRED' });
    }
    if (!res.ok) throw await parseError(res);
    if (!isGet) forget();
    if (res.status === 204) return null;
    return res.json();
  })();

  if (isGet && !signal) {
    inflight.set(key, p);
    p.finally(() => inflight.delete(key)).catch(() => {});
  }
  return p;
}

export const get = (path, opts) => request(path, { ...opts, method: 'GET' });
export const post = (path, body, opts) => request(path, { ...opts, method: 'POST', body });
export const put = (path, body, opts) => request(path, { ...opts, method: 'PUT', body });
