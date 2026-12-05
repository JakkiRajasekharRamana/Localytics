import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { defineConfig } from 'vite';

const proxy = { '/api': 'http://127.0.0.1:8766' };

// Give every production build its own service-worker cache version, taken from the built files'
// names and sizes and the map data's, so a new build or a data rebuild retires the old caches
// (old hashed assets, and data files that belong together).
function stampServiceWorker() {
  let outDir;
  return {
    name: 'stamp-service-worker',
    apply: 'build',
    configResolved(config) { outDir = config.build.outDir; },
    closeBundle() {
      const hash = createHash('sha256');
      const walk = (dir) => {
        for (const name of readdirSync(dir).sort()) {
          const path = join(dir, name);
          const info = statSync(path);
          if (info.isDirectory()) walk(path);
          else if (name !== 'sw.js') hash.update(`${path.slice(outDir.length)}:${info.size}\n`);
        }
      };
      walk(outDir);
      const sw = join(outDir, 'sw.js');
      const source = readFileSync(sw, 'utf8');
      if (!source.includes("const VERSION = 'dev';")) throw new Error('sw.js: VERSION placeholder not found');
      writeFileSync(sw, source.replace("const VERSION = 'dev';", `const VERSION = '${hash.digest('hex').slice(0, 12)}';`));
    },
  };
}

export default defineConfig({ server: { proxy }, preview: { proxy }, plugins: [stampServiceWorker()] });
