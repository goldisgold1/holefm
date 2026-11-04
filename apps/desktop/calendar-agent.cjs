// The native Calendar provider for this signed-in Self account. Google secrets
// stay in the encrypted local worker vault; only public event data reaches Self.
const { app, session, dialog } = require('electron');
const { spawn } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

function createCalendarAgent({ selfUrl, partition }) {
  const origin = new URL(selfUrl).origin;
  const prefsFile = path.join(app.getPath('userData'), 'calendar-connection.json');
  let prefs = { client: randomUUID().replaceAll('-', ''), enabled: false };
  try { prefs = { ...prefs, ...JSON.parse(fs.readFileSync(prefsFile, 'utf8')) }; } catch { /* First connection. */ }
  const save = () => { fs.mkdirSync(path.dirname(prefsFile), { recursive: true }); fs.writeFileSync(prefsFile, JSON.stringify(prefs)); };
  const local = session.fromPartition(partition);
  let child, state, lease, csrf, loop, stopped = false, connecting = false, lastMessage = '';
  let abort = new AbortController();
  let wanted = false;
  let generation = 0;
  const pending = new Map();
  const pause = ms => new Promise(resolve => { const timer = setTimeout(resolve, ms); timer.unref?.(); });
  const nativeMethods = new Set(['getState', 'refresh', 'connect', 'disconnect', 'importCredentials', 'setSelectedCalendars',
    'setEventDone', 'setEventPriority', 'createPriorityTask', 'listPlannerEvents', 'getPlannerEvent', 'savePlannerEvent', 'deletePlannerEvent']);
  const remoteMethods = new Set([...nativeMethods].filter(method => !['getState', 'connect', 'importCredentials'].includes(method)));

  function startWorker() {
    if (child) return;
    child = spawn(process.execPath, [...(app.isPackaged ? [] : [app.getAppPath()]), '--self-calendar-worker'], {
      windowsHide: true, stdio: ['ignore', 'ignore', 'ignore', 'ipc']
    });
    child.on('message', message => {
      if (message?.type === 'state') { state = message.state; return; }
      const entry = pending.get(message?.id);
      if (!entry) return;
      clearTimeout(entry.timer); pending.delete(message.id);
      if (message.error) entry.reject(new Error(message.error)); else entry.resolve(message.result);
    });
    child.on('error', () => { lastMessage = 'Calendar helper could not start. Restart hole.fm.'; });
    child.on('exit', () => {
      child = undefined;
      for (const entry of pending.values()) { clearTimeout(entry.timer); entry.reject(new Error('Calendar helper stopped. Restart hole.fm.')); }
      pending.clear();
    });
  }

  function call(method, args = []) {
    if (!nativeMethods.has(method)) return Promise.reject(new Error('Unknown Calendar action.'));
    startWorker();
    return new Promise((resolve, reject) => {
      const id = randomUUID();
      const timer = setTimeout(() => { pending.delete(id); reject(new Error('Calendar did not respond. Refresh or reconnect.')); }, method === 'connect' ? 300_000 : 40_000);
      pending.set(id, { resolve, reject, timer });
      child.send({ id, method, args }, error => { if (error) { clearTimeout(timer); pending.delete(id); reject(new Error('Calendar helper is unavailable.')); } });
    });
  }

  async function identity() {
    const response = await local.fetch(origin + '/api/auth/status', { credentials: 'include', signal: AbortSignal.timeout(15_000), headers: { accept: 'application/json' } });
    if (!response.ok) throw new Error('Open Self in hole.fm and sign in to connect Calendar.');
    const auth = await response.json();
    if (!auth.authenticated || !auth.account?.id || !auth.csrf) throw new Error('Open Self in hole.fm and sign in to connect Calendar.');
    csrf = auth.csrf;
    return auth.account.id;
  }

  async function post(action, body) {
    const response = await local.fetch(origin + '/api/calendar/bridge/' + action, {
      method: 'POST', credentials: 'include', signal: AbortSignal.any([abort.signal, AbortSignal.timeout(45_000)]),
      headers: { Origin: origin, 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify(body)
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      // Server messages contain only sanitized bridge errors, never provider errors.
      throw new Error(payload.error || 'Calendar connection is unavailable. Reopen Self in hole.fm.');
    }
    return payload;
  }

  async function ensureLease() {
    const account = await identity();
    if (account !== prefs.account) { lease = undefined; throw new Error('Calendar belongs to a different Self sign-in. Connect it from Settings for this account.'); }
    if (!lease) lease = (await post('register', { client: prefs.client })).lease;
  }
  async function publish() {
    await ensureLease();
    state = await call('getState');
    await post('state', { lease, state });
  }

  async function run() {
    while (!stopped) {
      if (!prefs.enabled || connecting) { await pause(1000); continue; }
      const currentGeneration = generation;
      try {
        await publish();
        if (currentGeneration !== generation) continue;
        lastMessage = '';
        const currentLease = lease;
        const payload = await post('poll', { lease: currentLease });
        for (const command of payload.commands || []) {
          if (!remoteMethods.has(command.method) || !Array.isArray(command.args)) continue;
          // Recheck the login before executing an operation queued while signed in.
          if (await identity() !== prefs.account || lease !== currentLease) throw new Error('Self sign-in changed.');
          let result, error;
          try { result = await call(command.method, command.args); }
          catch { error = 'Calendar could not finish this action. Refresh or reconnect Google Calendar.'; }
          await post('result', { lease: currentLease, id: command.id, result: result ?? null, error });
          if (command.method === 'disconnect' && !error) {
            prefs.enabled = false; save();
            await post('disconnect', { lease: currentLease });
            lease = undefined;
            break;
          }
        }
      } catch (error) {
        if (currentGeneration !== generation) continue;
        lease = undefined;
        if (!stopped) { lastMessage = error.message; await pause(5000); }
      }
    }
  }

  async function connect({ authorize = true } = {}) {
    if (connecting) throw new Error('Calendar is already connecting.');
    connecting = true;
    try {
      const account = await identity();
      // End the previous long poll before explicitly changing the account binding.
      generation++; abort.abort(); abort = new AbortController(); lease = undefined;
      state = await call('refresh');
      if (['disconnected', 'reauthorization_required'].includes(state.status) && authorize) state = await call('connect');
      if (state.status === 'not_configured') throw new Error('Import Google Desktop OAuth credentials, then connect Calendar.');
      if (!['connected', 'offline'].includes(state.status)) throw new Error('Google Calendar needs a new login. Open Calendar in Self Settings.');
      prefs.account = account; prefs.enabled = true; save();
      await publish();
      wanted = false; lastMessage = '';
    } finally { connecting = false; }
  }

  async function importCredentials(owner) {
    await identity();
    const result = await dialog.showOpenDialog(owner, { title: 'Import Google Desktop OAuth credentials', properties: ['openFile'], filters: [{ name: 'Google credentials', extensions: ['json'] }] });
    if (result.canceled || !result.filePaths[0]) return;
    const file = result.filePaths[0];
    const stat = fs.statSync(file);
    if (!stat.isFile() || stat.size > 64 * 1024) throw new Error('Choose a Google credentials JSON file up to 64 KB.');
    let input;
    try { input = JSON.parse(fs.readFileSync(file, 'utf8')); } catch { throw new Error('The Google credentials JSON file is invalid.'); }
    state = await call('importCredentials', [input]);
  }

  loop = run();
  const retry = setInterval(() => {
    if (wanted && !connecting) void connect({ authorize: false }).catch(error => { lastMessage = error.message; });
  }, 5000);
  retry.unref?.();
  return {
    connect,
    importCredentials,
    // Only an explicit launch request enables an existing local connection.
    // No OAuth browser is opened automatically.
    requestExisting: () => { wanted = true; void connect({ authorize: false }).catch(error => { lastMessage = error.message; }); },
    info: () => ({ available: true, enabled: prefs.enabled, connected: Boolean(lease), status: state?.status,
      calendars: state?.calendars?.length ?? 0, events: state?.agenda?.length ?? 0, lastSyncedAt: state?.lastSyncedAt, message: lastMessage }),
    stop: () => {
      stopped = true; clearInterval(retry); abort.abort(); child?.kill(); child = undefined;
      void loop.catch(() => {});
    }
  };
}
module.exports = { createCalendarAgent };
