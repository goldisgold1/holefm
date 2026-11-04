// Hole AI tools host, web version (HoleAI Generate → Tools). The Hole AI desktop app's main process (main.js) runs here with
// electron-shim.cjs, but the page may call only the handlers that talk to AI APIs (WEB_CHANNELS) and only those APIs go
// through the proxy (API_HOSTS). Tools that work on files with ffmpeg, Python or exiftool stay in the desktop app (owner
// 2026-10-12): there is no file system or program access from the page. Listens on 127.0.0.1; answers only the HoleAI server.
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('crypto');
const dns = require('dns').promises;
const net = require('net');
const Module = require('module');

const APP_DIR = path.resolve(__dirname, '..');
const WORKSPACE = path.resolve(process.env.TOOLS_WORKSPACE || path.join(APP_DIR, 'workspace'));
const TOKEN = process.env.TOOLS_TOKEN || '';
const PORT = Number(process.env.TOOLS_PORT || 0);
if (!TOKEN) { console.error('TOOLS_TOKEN is required'); process.exit(1); }
for (const dir of ['uploads', 'outputs', 'temp', 'downloads', 'home']) fs.mkdirSync(path.join(WORKSPACE, dir), { recursive: true });
const inWorkspace = p => { const r = path.resolve(String(p)); return r === WORKSPACE || r.startsWith(WORKSPACE + path.sep); };

// ── Events to the page (ipcRenderer.on, file opens, messages) ──
const clients = new Set();
function broadcast(channel, args) {
  const line = `data: ${JSON.stringify({ channel, args: encode(args) })}\n\n`;
  for (const res of clients) res.write(line);
}

// ── main.js with Electron replaced ──
const shim = require('./electron-shim.cjs')({ appDir: APP_DIR, workspace: WORKSPACE, broadcast, secret: TOKEN });
const load = Module._load;
Module._load = function (request, parent, isMain) {
  if (request === 'electron') return shim.electron;
  return load.apply(this, arguments);
};
process.resourcesPath = APP_DIR;
let mainError = '';
try { require(path.join(APP_DIR, 'main.js')); } catch (error) { mainError = error.stack || String(error); console.error('main.js failed to load:', mainError); }
process.on('uncaughtException', error => console.error('tools host:', error && error.stack || error));
process.on('unhandledRejection', error => console.error('tools host (promise):', error && error.stack || error));

// ── Values crossing HTTP: Buffers, fs.Stats, Dirents and errors keep their shape ──
function encode(value, depth = 0) {
  if (depth > 40) return null;
  if (Buffer.isBuffer(value) || value instanceof Uint8Array) return { __b64: Buffer.from(value).toString('base64') };
  if (value instanceof fs.Stats || (value && typeof value === 'object' && typeof value.isFile === 'function' && 'size' in value)) {
    return { __stats: { size: value.size, mode: value.mode, mtimeMs: value.mtimeMs, ctimeMs: value.ctimeMs, atimeMs: value.atimeMs, birthtimeMs: value.birthtimeMs, file: value.isFile(), dir: value.isDirectory(), link: !!(value.isSymbolicLink && value.isSymbolicLink()) } };
  }
  if (value instanceof fs.Dirent) return { __dirent: { name: value.name, file: value.isFile(), dir: value.isDirectory() } };
  if (value instanceof Error) return { __error: { message: value.message, code: value.code } };
  if (Array.isArray(value)) return value.map(v => encode(v, depth + 1));
  if (value && typeof value === 'object') { const out = {}; for (const [k, v] of Object.entries(value)) if (typeof v !== 'function') out[k] = encode(v, depth + 1); return out; }
  return value;
}
function decode(value) {
  if (Array.isArray(value)) return value.map(decode);
  if (value && typeof value === 'object') {
    if ('__b64' in value) return Buffer.from(value.__b64, 'base64');
    const out = {}; for (const [k, v] of Object.entries(value)) out[k] = decode(v); return out;
  }
  return value;
}

// ── Requests the page cannot make itself (CORS): only the AI APIs the tools use ──
const API_HOSTS=['api.wavespeed.ai','api.kie.ai','kieai.redpandaai.co','api.openai.com','generativelanguage.googleapis.com','aiplatform.googleapis.com','oauth2.googleapis.com','api.elevenlabs.io','aio.fm','tempfile.redpandaai.co'];
const apiHost=h=>API_HOSTS.some(a=>h===a||h.endsWith('.'+a)||(a==='aiplatform.googleapis.com'&&/^[a-z0-9-]+-aiplatform.googleapis.com$/.test(h)));
const WEB_CHANNELS=new Set(['hole-ai-openai-responses','hole-ai-openai-key-status','hole-ai-save-openai-key','hole-ai-clear-openai-key','hole-ai-gemini-key-status','hole-ai-save-gemini-key','hole-ai-clear-gemini-key','hole-ai-elevenlabs-key-status','hole-ai-save-elevenlabs-key','hole-ai-clear-elevenlabs-key','hole-ai-aio-fm-key-status','hole-ai-save-aio-fm-key','hole-ai-clear-aio-fm-key','hole-ai-aio-fm-catalog']);
function privateAddress(ip) {
  if (net.isIPv4(ip)) { const [a, b] = ip.split('.').map(Number); return a === 10 || a === 127 || a === 0 || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 100 && b >= 64 && b <= 127); }
  const v = ip.toLowerCase(); return v === '::1' || v === '::' || v.startsWith('fc') || v.startsWith('fd') || v.startsWith('fe80') || v.startsWith('::ffff:127.') || v.startsWith('::ffff:10.') || v.startsWith('::ffff:192.168.');
}
async function publicUrl(raw) {
  const u = new URL(raw);
  if (u.protocol !== 'https:' || !apiHost(u.hostname)) throw new Error('The web tools reach only their AI APIs: ' + u.hostname);
  const host = u.hostname.replace(/^\[|\]$/g, '');
  const ips = net.isIP(host) ? [host] : (await dns.lookup(host, { all: true })).map(a => a.address);
  if (!ips.length || ips.some(privateAddress)) throw new Error('That address is not reachable from the tools');
  return u;
}

// ── HTTP ──
const MIME = { '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif', '.heic': 'image/heic', '.mp4': 'video/mp4', '.mov': 'video/quicktime', '.webm': 'video/webm', '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.m4a': 'audio/mp4', '.json': 'application/json', '.txt': 'text/plain; charset=utf-8', '.srt': 'text/plain; charset=utf-8', '.ass': 'text/plain; charset=utf-8', '.html': 'text/plain; charset=utf-8', '.zip': 'application/zip', '.pdf': 'application/pdf', '.svg': 'image/svg+xml', '.ttf': 'font/ttf', '.otf': 'font/otf' };
const json = (res, code, body) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); };
const readBody = req => new Promise((resolve, reject) => { const chunks = []; req.on('data', c => chunks.push(c)); req.on('end', () => resolve(Buffer.concat(chunks))); req.on('error', reject); });
const readJson = async req => { const b = await readBody(req); return b.length ? JSON.parse(b.toString('utf8')) : {}; };
const safeName = n => String(n || 'file').replace(/[\\/:*?"<>|\x00-\x1f]+/g, '_').slice(-120) || 'file';
const escapeHtml = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function env() {
  const home = path.join(WORKSPACE, 'home'), temp = path.join(WORKSPACE, 'temp');
  return {
    platform: process.platform, arch: process.arch, sep: path.sep, workspace: WORKSPACE, appDir: APP_DIR, tmpdir: temp, homedir: home, cwd: WORKSPACE,
    execPath: process.execPath, resourcesPath: APP_DIR, cpus: os.cpus().length, totalmem: os.totalmem(), version: process.version, versions: process.versions,
    env: { HOME: home, USERPROFILE: home, TEMP: temp, TMP: temp, APPDATA: path.join(WORKSPACE, 'userData'), LOCALAPPDATA: path.join(WORKSPACE, 'userData'), PATH: '', NODE_ENV: 'production' },
    mainError: mainError ? mainError.split('\n')[0] : '', handlers: [...shim.handlers.keys()]
  };
}

function serveFile(req, res, file, asDir) {
  if (!inWorkspace(file)) return json(res, 403, { ok: false, error: { message: 'Outside the Generate workspace' } });
  let stat; try { stat = fs.statSync(file); } catch { return json(res, 404, { ok: false, error: { message: 'Not found' } }); }
  if (stat.isDirectory()) {
    const rows = fs.readdirSync(file, { withFileTypes: true }).sort((a, b) => Number(b.isDirectory()) - Number(a.isDirectory()) || a.name.localeCompare(b.name));
    const link = p => `?path=${encodeURIComponent(p)}`;
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    return res.end(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeHtml(path.basename(file))}</title><style>body{font:14px system-ui;background:#0b0b10;color:#e5e7eb;padding:20px}a{color:#a78bfa;text-decoration:none}li{margin:6px 0}</style><h3>${escapeHtml(file)}</h3><ul>${file !== WORKSPACE && inWorkspace(path.dirname(file)) ? `<li><a href="${link(path.dirname(file))}">..</a></li>` : ''}${rows.map(d => `<li><a href="${link(path.join(file, d.name))}"${d.isDirectory() ? '' : ' download'}>${escapeHtml(d.name)}${d.isDirectory() ? '/' : ''}</a></li>`).join('')}</ul>`);
  }
  const type = MIME[path.extname(file).toLowerCase()] || 'application/octet-stream';
  const range = /bytes=(\d*)-(\d*)/.exec(req.headers.range || '');
  const headers = { 'content-type': type, 'accept-ranges': 'bytes', 'cache-control': 'private, max-age=60' };
  if (asDir === 'download') headers['content-disposition'] = `attachment; filename="${safeName(path.basename(file))}"`;
  if (range) {
    const start = range[1] ? Number(range[1]) : Math.max(0, stat.size - Number(range[2]));
    const end = range[1] && range[2] ? Math.min(Number(range[2]), stat.size - 1) : stat.size - 1;
    res.writeHead(206, { ...headers, 'content-range': `bytes ${start}-${end}/${stat.size}`, 'content-length': end - start + 1 });
    return fs.createReadStream(file, { start, end }).pipe(res);
  }
  res.writeHead(200, { ...headers, 'content-length': stat.size });
  fs.createReadStream(file).pipe(res);
}

const server = http.createServer(async (req, res) => {
  try {
    if (req.headers['x-tools-token'] !== TOKEN) return json(res, 403, { ok: false, error: { message: 'Forbidden' } });
    const url = new URL(req.url, 'http://host');
    const route = url.pathname.replace(/^\/api\/generate\/tools/, '');
    if (route === '/env') return json(res, 200, env());
    if (route === '/events') {
      res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-store', connection: 'keep-alive' });
      res.write(': ready\n\n'); clients.add(res);
      const ping = setInterval(() => res.write(': ping\n\n'), 25000);
      req.on('close', () => { clearInterval(ping); clients.delete(res); });
      return;
    }
    if (route.startsWith('/ipc/') && req.method === 'POST') {
      const channel = decodeURIComponent(route.slice(5));
      if (!WEB_CHANNELS.has(channel)) return json(res, 200, { ok: false, error: { message: 'This tool runs in the HoleAI desktop app', code: 'DESKTOP_ONLY' } });
      const { args, choice } = await readJson(req);
      try { const value = await shim.invoke(channel, decode(args || []), choice); return json(res, 200, { ok: true, value: encode(value) }); }
      catch (error) {
        if (error instanceof shim.DialogNeeded) return json(res, 409, { ok: false, dialog: error.dialog });
        return json(res, 200, { ok: false, error: { message: error && error.message || String(error), code: error && error.code } });
      }
    }
    if (route === '/upload' && req.method === 'POST') {
      const dir = path.join(WORKSPACE, 'uploads', new Date().toISOString().slice(0, 10)); fs.mkdirSync(dir, { recursive: true });
      const file = path.join(dir, crypto.randomUUID().slice(0, 8) + '-' + safeName(url.searchParams.get('name')));
      await new Promise((resolve, reject) => { const out = fs.createWriteStream(file); req.pipe(out); out.on('finish', resolve); out.on('error', reject); req.on('error', reject); });
      return json(res, 200, { ok: true, path: file });
    }
    if (route === '/file') return serveFile(req, res, path.resolve(String(url.searchParams.get('path') || WORKSPACE)), url.searchParams.get('download') ? 'download' : '');
    if (route === '/proxy' && req.method === 'POST') {
      let target; try { target = await publicUrl(String(url.searchParams.get('url') || '')); } catch (error) { return json(res, 400, { ok: false, error: { message: error.message } }); }
      const method = String(req.headers['x-proxy-method'] || 'GET').toUpperCase();
      let headers = {}; try { headers = JSON.parse(String(req.headers['x-proxy-headers'] || '{}')); } catch {}
      for (const h of ['host', 'origin', 'referer', 'cookie', 'content-length', 'connection']) delete headers[h];
      const body = ['GET', 'HEAD'].includes(method) ? undefined : await readBody(req);
      let upstream;
      try { upstream = await fetch(target, { method, headers, body, redirect: 'follow' }); }
      catch (error) { return json(res, 502, { ok: false, error: { message: `Could not reach ${target.hostname}: ${error.message}` } }); }
      const pass = {}; upstream.headers.forEach((v, k) => { if (!['content-encoding', 'content-length', 'transfer-encoding', 'set-cookie', 'connection'].includes(k)) pass[k] = v; });
      res.writeHead(upstream.status, { 'content-type': upstream.headers.get('content-type') || 'application/octet-stream', 'x-proxy-headers': encodeURIComponent(JSON.stringify(pass)), 'x-proxy-url': encodeURIComponent(upstream.url) });
      if (!upstream.body) return res.end();
      const reader = upstream.body.getReader();
      for (;;) { const { done, value } = await reader.read(); if (done) break; res.write(Buffer.from(value)); }
      return res.end();
    }
    if (route === '/crypto' && req.method === 'POST') {
      const { op, alg, data, key, format, inputEncoding } = await readJson(req);
      try {
        const input = Buffer.from(String(data || ''), inputEncoding === 'base64' ? 'base64' : 'utf8');
        if (op === 'sign') { const s = crypto.createSign(alg); s.update(input); const out = s.sign(key); return json(res, 200, { ok: true, value: format ? out.toString(format) : { __b64: out.toString('base64') } }); }
        if (op === 'hash') { const out = crypto.createHash(alg).update(input).digest(); return json(res, 200, { ok: true, value: format ? out.toString(format) : { __b64: out.toString('base64') } }); }
        if (op === 'hmac') { const out = crypto.createHmac(alg, key).update(input).digest(); return json(res, 200, { ok: true, value: format ? out.toString(format) : { __b64: out.toString('base64') } }); }
        return json(res, 400, { ok: false, error: { message: 'Unknown crypto call' } });
      } catch (error) { return json(res, 200, { ok: false, error: { message: error.message } }); }
    }
    if (route === '/call/heic' && req.method === 'POST') {
      const { buffer, format, quality } = decode(await readJson(req));
      try { const out = await require('heic-convert')({ buffer, format: format || 'JPEG', quality: quality ?? 0.92 }); return json(res, 200, { ok: true, value: encode(Buffer.from(out)) }); }
      catch (error) { return json(res, 200, { ok: false, error: { message: error.message } }); }
    }
    if (route === '/call/tz' && req.method === 'POST') {
      const { lat, lon } = await readJson(req);
      try { return json(res, 200, { ok: true, value: String(require('tz-lookup')(Number(lat), Number(lon)) || '') }); }
      catch { return json(res, 200, { ok: true, value: '' }); }
    }
    return json(res, 404, { ok: false, error: { message: 'Unknown tools call' } });
  } catch (error) {
    if (!res.headersSent) json(res, 500, { ok: false, error: { message: error.message } }); else res.end();
  }
});
server.listen(PORT, '127.0.0.1', () => { console.log(`HOLEAI_TOOLS_LISTENING ${server.address().port}`); });
