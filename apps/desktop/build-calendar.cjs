const path = require('node:path');
const { createRequire } = require('node:module');
const self = path.resolve(__dirname, '../../../../Codex/2026-06-11/files-mentioned-by-the-user-unrelenting/outputs/transcendence-os');
const { buildSync } = createRequire(path.join(self, 'package.json'))('esbuild');
buildSync({
  entryPoints: [path.join(self, 'src/main/holefm-calendar-worker.ts')],
  outfile: path.join(__dirname, 'calendar-worker.cjs'),
  bundle: true, platform: 'node', target: 'node22', format: 'cjs', external: ['electron', 'node:*'],
  logLevel: 'info'
});
