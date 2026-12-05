import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { registerServiceWorker } from './pwa.js';

// Load the worker's routing file the way sw.js does (a classic script that sets self.swRoute).
const fakeSelf = {};
new Function('self', 'module', readFileSync(new URL('../public/sw-routes.js', import.meta.url), 'utf8'))(fakeSelf, undefined);
const route = fakeSelf.swRoute;
const O = 'http://localhost:5173';

describe('service worker routing', () => {
  it('never caches the API or other methods', () => {
    expect(route('GET', `${O}/api/localytics/rank?x=1`, O, 'cors')).toBe('network');
    expect(route('POST', `${O}/api/air/refresh`, O, 'cors')).toBe('network');
    expect(route('GET', `${O}/assets/x.js`, O, 'no-cors').length).toBeGreaterThan(0);
  });
  it('leaves other origins (tiles, fonts) to the browser', () => {
    expect(route('GET', 'https://tiles.openfreemap.org/planet', O, 'cors')).toBe('network');
  });
  it('serves pages network-first, hashed assets cache-first and data stale-while-revalidate', () => {
    expect(route('GET', `${O}/`, O, 'navigate')).toBe('network-first');
    expect(route('GET', `${O}/?city=delhi`, O, 'navigate')).toBe('network-first');
    expect(route('GET', `${O}/assets/index-abc123.js`, O, 'no-cors')).toBe('cache-first');
    expect(route('GET', `${O}/data/ncr.json`, O, 'cors')).toBe('stale-while-revalidate');
  });
});

describe('registerServiceWorker', () => {
  it('does nothing in development', () => {
    expect(registerServiceWorker({ PROD: false }, { serviceWorker: {} })).toBe(false);
  });
  it('does nothing without service worker support', () => {
    expect(registerServiceWorker({ PROD: true }, {})).toBe(false);
  });
});
