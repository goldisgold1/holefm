// Stacked external API for core/stacked_links.py (owner 2026-10-22: each Facebook / Snapchat bonus bridge gets its own Stacked
// tracking link). Runs as root on the dashboard host only: it reads HoleAI's Stacked key the way HoleAI's server/keys.ts does
// (sealed in workspace.sqlite, AES-256-GCM under data/keys.secret; the server environment's STACKED_API_KEY is the fallback)
// and HoleAI's Stacked config (the creator the main page is linked to, the Dashboard actions switch). Read-only on HoleAI.
// stdin: {"op":"list"} | {"op":"create","name":"...","destinationUrl":"/@her/membership","idempotencyKey":"..."}
// stdout: {"ok":true,...} or {"ok":false,"status":<http>,"error":"..."}
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {createDecipheriv} from 'node:crypto';

const DATA = process.env.HOLEAI_DATA_DIR || '/opt/holeai/data';
const BASE = 'https://api.stacked.com/external-service/v1';
const out = x => {process.stdout.write(JSON.stringify(x)); process.exit(0);};

function holeai(page) {
  const db = new DatabaseSync(`${DATA}/workspace.sqlite`, {readOnly: true});
  try {
    const get = (kind, id) => {const r = db.prepare('SELECT data FROM records WHERE kind=? AND id=?').get(kind, id); return r ? JSON.parse(r.data) : undefined;};
    const cfg = get('meta', 'stacked') || {}, sealed = get('secret', 'key:stacked:workspace');
    let key;
    if (sealed) {
      try {
        const master = Buffer.from(readFileSync(`${DATA}/keys.secret`, 'utf8').trim(), 'base64');
        const d = createDecipheriv('aes-256-gcm', master, Buffer.from(sealed.iv, 'base64'));
        d.setAuthTag(Buffer.from(sealed.tag, 'base64'));
        key = Buffer.concat([d.update(Buffer.from(sealed.data, 'base64')), d.final()]).toString('utf8');
      } catch { /* sealed with another master key: fall back to the environment, as HoleAI does */ }
    }
    key = key || (process.env.STACKED_API_KEY || '').trim();
    const links = cfg.links || {};
    const uid = links[page] || (Object.values(links).length === 1 ? Object.values(links)[0] : undefined);
    const tg = get('meta', 'telegram') || {};   // model-sync-1111
    return {key, uid, writes: cfg.dashboardWrites === true, linked: Object.values(links), telegramPage: tg.creatorId || '',
            telegramPages: [tg.creatorId, ...Object.values(tg.accounts || {}).map(a => a.creatorId)].filter(Boolean)};   // model-sync-1111b
  } finally {db.close();}
}

async function call(method, path, key, body, idem) {
  const r = await fetch(BASE + path, {method, redirect: 'error', headers: {Authorization: `Bearer ${key}`, Accept: 'application/json',
    ...(body ? {'Content-Type': 'application/json'} : {}), ...(idem ? {'Idempotency-Key': idem} : {})},
    body: body ? JSON.stringify(body) : undefined});
  const text = await r.text();
  let data = {};
  try {data = text.trim() ? JSON.parse(text) : {};} catch {data = {raw: text.slice(0, 300)};}
  return {status: r.status, ok: r.ok, data};
}

const req = JSON.parse(readFileSync(0, 'utf8') || '{}');
const h = holeai(req.page || ''), {key, writes} = h;
// model-sync-1111: a caller that names the Stacked user id gets THAT page or nothing, never the one-link fallback
// (a second model must not get her links made on the first model's page).
const uid = Object.hasOwn(req, 'uid') ? String(req.uid || '') : h.uid;
if (!key) out({ok: false, status: 0, error: 'The Stacked API key is not set in HoleAI (Settings → Connections)'});
if (req.op === 'creators') {   // read-only: every page this key can see
  try {
    const r = await call('GET', '/creators', key), list = r.data.creators || (r.data.data || {}).creators || [];
    out(r.ok ? {ok: true, creators: list.map(c => ({userId: c.userId, username: c.username, displayName: c.displayName})), linked: h.linked, telegram_page: h.telegramPage, telegram_pages: h.telegramPages}
             : {ok: false, status: r.status, error: JSON.stringify(r.data).slice(0, 300)});
  } catch (e) {
    out({ok: false, status: -1, error: 'transport: ' + String(e && e.message || e).slice(0, 200)});
  }
}
if (!uid) out({ok: false, status: 0, error: 'HoleAI has no Stacked creator linked to this page'});
const q = `creatorUserId=${encodeURIComponent(uid)}`;
try {
  if (req.op === 'list') {
    const r = await call('GET', `/tracking-links?includeInactive=true&${q}`, key);
    out(r.ok ? {ok: true, creatorUserId: uid, writes, trackingLinks: r.data.trackingLinks || []}
             : {ok: false, status: r.status, error: JSON.stringify(r.data).slice(0, 400)});
  }
  if (req.op === 'create') {
    if (!writes) out({ok: false, status: 0, error: "HoleAI's Stacked Dashboard actions are off, so nothing is created"});
    const body = {name: String(req.name || '').trim(), ...(req.destinationUrl ? {destinationUrl: req.destinationUrl} : {})};
    const r = await call('POST', `/tracking-links?${q}`, key, body, req.idempotencyKey);
    out(r.ok ? {ok: true, creatorUserId: uid, trackingLink: r.data} : {ok: false, status: r.status, error: JSON.stringify(r.data).slice(0, 400)});
  }
  out({ok: false, status: 0, error: 'unknown op'});
} catch (e) {
  out({ok: false, status: -1, error: 'transport: ' + String(e && e.message || e).slice(0, 200)});
}
