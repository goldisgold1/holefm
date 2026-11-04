// Bring this computer's Transcendence OS data into the person's Self account (owner 2026-10-15: "add an option to migrate data
// from the PC to the new stuff; I have my old data locally on my laptop"). The app takes a consistent copy with SQLite's own
// backup (safe while Transcendence OS is open) and hands it to the Self page, which uploads it into the signed-in account through
// the server's normal restore. The data on this computer is never changed.
const { app } = require('electron');
const fs = require('fs');
const path = require('path');

/** Where the Transcendence OS desktop app keeps its database on this computer. */
function localSelfDatabase() {
  const candidates = [
    process.env.HOLEFM_SELF_DB,
    path.join(app.getPath('appData'), 'transcendence-os', 'transcendence-os.sqlite'),
    path.join(app.getPath('appData'), 'TranscendenceOS', 'transcendence-os.sqlite')
  ].filter(Boolean);
  return candidates.find(file => { try { return fs.statSync(file).isFile(); } catch { return false; } });
}

function info() {
  const file = localSelfDatabase();
  if (!file) return { found: false };
  const stat = fs.statSync(file);
  let modified = stat.mtime;
  try { const wal = fs.statSync(`${file}-wal`); if (wal.mtime > modified) modified = wal.mtime; } catch { /* no write-ahead log */ }
  return { found: true, size: stat.size, modified: modified.toISOString() };
}

async function snapshot() {
  const file = localSelfDatabase();
  if (!file) throw new Error('No Transcendence OS data was found on this computer.');
  const { DatabaseSync, backup } = require('node:sqlite');
  const copy = path.join(app.getPath('temp'), `holefm-self-${Date.now()}.sqlite`);
  const source = new DatabaseSync(file, { readOnly: true });
  try { await backup(source, copy); } finally { source.close(); }
  try {
    const check = new DatabaseSync(copy, { readOnly: true });
    const ok = check.prepare('PRAGMA quick_check').get();
    check.close();
    if (!ok || Object.values(ok)[0] !== 'ok') throw new Error('The copy of this computer\'s data did not pass its check. Nothing was moved.');
    return { name: 'transcendence-os.sqlite', bytes: new Uint8Array(fs.readFileSync(copy)) };
  } finally { fs.rmSync(copy, { force: true }); }
}

module.exports = { info, snapshot };
