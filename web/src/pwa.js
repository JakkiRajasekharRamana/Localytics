// Register the service worker in production builds only; the dev server must always serve fresh code.
export function registerServiceWorker(env = import.meta.env, nav = globalThis.navigator) {
  if (!env.PROD || !nav || !('serviceWorker' in nav)) return false;
  globalThis.addEventListener('load', () => {
    nav.serviceWorker.register('/sw.js').catch((error) => console.warn('Service worker not registered', error));
  });
  return true;
}
