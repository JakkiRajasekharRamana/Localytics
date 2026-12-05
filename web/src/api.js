// Small JSON client for the Localytics API (FastAPI, `python -m api`). Errors become ApiError with the API's own message.

export const OFFLINE_MESSAGE = 'The Localytics API is not running. Start it with "python -m api" and try again.';

export class ApiError extends Error {
  constructor(message, status = 0, body = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
  }
}

// The text to show for an error body. FastAPI endpoints answer {"detail": "..."}; the /api/localytics ones {"error"} or {"error", "message"}.
export function errorMessage(status, body) {
  if (body && typeof body.detail === 'string' && body.detail) return body.detail;
  if (body && typeof body.message === 'string' && body.message) return body.message;
  if (body && typeof body.error === 'string' && body.error) return body.error;
  if (Array.isArray(body?.detail)) return 'The request was not valid.';
  return `The Localytics API answered with an error (HTTP ${status}).`;
}

export function queryString(params) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v != null && v !== '') q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : '';
}

export async function requestJson(url, { method = 'GET', body, fetchImpl = globalThis.fetch, signal } = {}) {
  let response;
  try {
    response = await fetchImpl(url, {
      method,
      signal,
      headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if (e?.name === 'AbortError') throw e;
    throw new ApiError(OFFLINE_MESSAGE, 0);
  }
  const type = response.headers?.get?.('content-type') || '';
  if (!type.includes('application/json')) {
    // The Vite proxy answers 500/502/504 with an empty or HTML body when nothing listens on 8766.
    throw new ApiError(response.ok ? 'The Localytics API sent an unexpected response.' : OFFLINE_MESSAGE, response.ok ? response.status : 0);
  }
  let data;
  try {
    data = await response.json();
  } catch {
    throw new ApiError('The Localytics API sent an unexpected response.', response.status);
  }
  if (!response.ok) throw new ApiError(errorMessage(response.status, data), response.status, data);
  return data;
}
