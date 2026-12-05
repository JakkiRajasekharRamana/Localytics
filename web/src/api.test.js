import { describe, expect, it, vi } from 'vitest';
import { ApiError, OFFLINE_MESSAGE, errorMessage, queryString, requestJson } from './api.js';
import { distanceText, esc } from './html.js';

const json = (status, body) => ({ ok: status >= 200 && status < 300, status, headers: new Headers({ 'content-type': 'application/json' }), json: async () => body });

describe('esc', () => {
  it('escapes every HTML-significant character', () => {
    expect(esc(`<img src=x onerror="a('b')">&`)).toBe('&lt;img src=x onerror=&quot;a(&#39;b&#39;)&quot;&gt;&amp;');
  });
  it('turns null and undefined into an empty string and numbers into text', () => {
    expect(esc(null)).toBe('');
    expect(esc(undefined)).toBe('');
    expect(esc(12.5)).toBe('12.5');
  });
});

describe('distanceText', () => {
  it('uses metres under 1 km and km above', () => {
    expect(distanceText(0.31)).toBe('310 m');
    expect(distanceText(0.001)).toBe('10 m');
    expect(distanceText(1.234)).toBe('1.23 km');
    expect(distanceText(42.06)).toBe('42.1 km');
    expect(distanceText(null)).toBe('');
  });
});

describe('errorMessage', () => {
  it('prefers FastAPI detail, then message, then error', () => {
    expect(errorMessage(400, { detail: 'Bad state.' })).toBe('Bad state.');
    expect(errorMessage(503, { error: 'no_key', message: 'No key.' })).toBe('No key.');
    expect(errorMessage(404, { error: 'Area unavailable.' })).toBe('Area unavailable.');
    expect(errorMessage(422, { detail: [{ msg: 'x' }] })).toBe('The request was not valid.');
    expect(errorMessage(500, null)).toMatch(/HTTP 500/);
  });
});

describe('queryString', () => {
  it('drops empty values and encodes the rest', () => {
    expect(queryString({ state: 'tamil nadu', city: '', x: null })).toBe('?state=tamil+nadu');
    expect(queryString({})).toBe('');
  });
});

describe('requestJson', () => {
  it('returns the parsed body on success and sends JSON bodies', async () => {
    const fetchImpl = vi.fn(async () => json(200, { ok: 1 }));
    await expect(requestJson('/api/x', { method: 'POST', body: { a: 1 }, fetchImpl })).resolves.toEqual({ ok: 1 });
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe('/api/x');
    expect(init.method).toBe('POST');
    expect(init.headers['Content-Type']).toBe('application/json');
    expect(JSON.parse(init.body)).toEqual({ a: 1 });
  });
  it('throws ApiError with the status and the API detail', async () => {
    const fetchImpl = async () => json(503, { detail: 'Air-quality refresh is not configured.' });
    const err = await requestJson('/api/air/refresh', { method: 'POST', body: {}, fetchImpl }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(503);
    expect(err.message).toBe('Air-quality refresh is not configured.');
    expect(err.body.detail).toBe('Air-quality refresh is not configured.');
  });
  it('reports a stopped API when fetch fails or the proxy answers without JSON', async () => {
    const down = await requestJson('/api/x', { fetchImpl: async () => { throw new TypeError('Failed to fetch'); } }).catch((e) => e);
    expect(down.message).toBe(OFFLINE_MESSAGE);
    expect(down.status).toBe(0);
    const proxy = await requestJson('/api/x', { fetchImpl: async () => ({ ok: false, status: 502, headers: new Headers({ 'content-type': 'text/plain' }) }) }).catch((e) => e);
    expect(proxy.message).toBe(OFFLINE_MESSAGE);
  });
});
