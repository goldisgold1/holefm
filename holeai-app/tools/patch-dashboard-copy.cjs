// Dashboard wording that has to match what the engine does. Idempotent: text already patched is left alone.
// Usage: node tools/patch-dashboard-copy.cjs [bundle.js]   (a copy of the bundle goes to output/source-backups first)
const fs = require('fs'), path = require('path');
const dir = path.join(__dirname, '..', 'public', 'demo-app', 'assets');
const file = process.argv[2] ?? path.join(dir, fs.readdirSync(dir).find(f => /^index-.*\.js$/.test(f)));
let s = fs.readFileSync(file, 'utf8');
const patches = [
  // Selling → Aggressiveness: what "how hard" means (server/ledger.ts nudgeTurns, pushShare, patience, secondTry).
  ['hint:"How hard the AI pushes toward the next sale."',
   'hint:"How hard the AI pushes toward the next sale: how often and how boldly she nudges a waiting PPV, how long a fan who isn\'t heated waits past the pacing (twice the pacing at 1.0×, none at 2.5×), and from 2.0× one more try after an ignored PPV."'],
];
let changed = 0;
for (const [from, to] of patches) {
  if (s.includes(to)) continue;
  if (!s.includes(from)) { console.error('not found:', from.slice(0, 80)); process.exit(1); }
  s = s.replace(from, () => to); changed++;
}
if (!changed) { console.log('already up to date:', path.basename(file)); process.exit(0); }
const backups = path.join(__dirname, '..', 'output', 'source-backups');
fs.mkdirSync(backups, { recursive: true });
fs.copyFileSync(file, path.join(backups, `${path.basename(file)}.${Date.now()}.bak`));
fs.writeFileSync(file, s);
console.log(`patched ${changed} text${changed === 1 ? '' : 's'} in`, path.basename(file));
