// How the service worker treats each request. Shared by sw.js (importScripts) and the tests.
(function (root) {
  function route(method, href, origin, mode) {
    if (method !== 'GET') return 'network';
    const url = new URL(href);
    if (url.origin !== origin) return 'network';       // map tiles, fonts: let the browser cache them
    if (url.pathname.startsWith('/api/')) return 'network'; // live answers, never stale
    if (mode === 'navigate' || url.pathname === '/' || url.pathname.endsWith('.html')) return 'network-first';
    if (url.pathname.startsWith('/assets/')) return 'cache-first';   // file names carry a content hash
    if (url.pathname.startsWith('/data/')) return 'stale-while-revalidate';
    return 'stale-while-revalidate';
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = { route };
  else root.swRoute = route;
})(typeof self !== 'undefined' ? self : globalThis);
