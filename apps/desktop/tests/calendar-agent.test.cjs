const { test } = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { createServer } = require('node:http');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');
const { randomUUID } = require('node:crypto');

const source = fs.readFileSync(path.join(__dirname, '../calendar-agent.cjs'), 'utf8');
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(check) {
  for (let tries = 0; tries < 200; tries++) { if (check()) return; await delay(10); }
  assert.fail('Calendar condition did not arrive');
}

// A real HTTP boundary with two signed-in identities. The Google worker is
// synthetic, so failures and writes never reach a user's Google account.
async function setup(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'holefm-calendar-agent-'));
  const fixture = { account: 'owner1', bodies: [], states: new Map(), leases: new Map(), polls: new Map(),
    queued: new Map(), results: new Map(), registrations: 0, dropNextPoll: false,
    workerCalls: [], workerErrors: new Map(), spawns: [] };
  const calendar = { status: 'connected', calendars: [{ id: 'primary', name: 'QA', primary: true, selected: true }],
    agenda: [], priorities: [], selectedCalendarIds: ['primary'], failedCalendarIds: [], current: null, next: null,
    stale: false, overlapCount: 0, timezone: 'Asia/Bangkok', lastSyncedAt: new Date().toISOString() };
  const server = createServer(async (req, res) => {
    const account = /qa_account=([a-z0-9]+)/.exec(req.headers.cookie || '')?.[1];
    const send = (code, value) => { if (!res.destroyed) { res.writeHead(code, { 'Content-Type': 'application/json' }); res.end(JSON.stringify(value)); } };
    if (req.url === '/api/auth/status') return send(200, { authenticated: Boolean(account), account: { id: account }, csrf: 'csrf-' + account });
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const body = JSON.parse(Buffer.concat(chunks).toString() || '{}');
    const action = req.url.split('/').at(-1);
    fixture.bodies.push({ account, action, body });
    if (req.headers.origin !== base || req.headers['x-csrf-token'] !== 'csrf-' + account) return send(403, { error: 'Session changed' });
    if (action === 'register') {
      const lease = randomUUID();
      fixture.leases.set(account, lease); fixture.registrations++;
      return send(200, { lease });
    }
    if (fixture.leases.get(account) !== body.lease) return send(409, { error: 'Computer disconnected' });
    if (action === 'state') { fixture.states.set(account, body.state); return send(200, { ok: true }); }
    if (action === 'poll') {
      if (fixture.dropNextPoll) { fixture.dropNextPoll = false; return send(503, { error: 'Server restarting' }); }
      const queue = fixture.queued.get(account) || [];
      fixture.queued.set(account, []);
      if (queue.length) return send(200, { commands: queue });
      fixture.polls.set(account, commands => { fixture.polls.delete(account); send(200, { commands }); });
      res.once('close', () => fixture.polls.delete(account));
      return;
    }
    if (action === 'result') { fixture.results.set(body.id, body); return send(200, { ok: true }); }
    if (action === 'disconnect') { fixture.leases.delete(account); return send(200, { ok: true }); }
    return send(404, {});
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const base = 'http://127.0.0.1:' + server.address().port;
  const queue = (method, args = [], account = 'owner1') => {
    const command = { id: randomUUID(), method, args };
    const poll = fixture.polls.get(account);
    if (poll) poll([command]);
    else fixture.queued.set(account, [...(fixture.queued.get(account) || []), command]);
    return command.id;
  };
  class Worker extends EventEmitter {
    send(message, callback) {
      fixture.workerCalls.push(message);
      queueMicrotask(() => {
        const failure = fixture.workerErrors.get(message.method);
        if (failure) this.emit('message', { id: message.id, error: failure });
        else {
          if (message.method === 'disconnect') calendar.status = 'disconnected';
          this.emit('message', { id: message.id, result: structuredClone(calendar) });
        }
        callback?.();
      });
    }
    kill() { queueMicrotask(() => this.emit('exit', 0)); }
  }
  const mocks = {
    electron: { app: { isPackaged: true, getPath: () => dir },
      session: { fromPartition: () => ({ fetch: (url, init) => {
        assert.equal(init.credentials, 'include');
        return fetch(url, { ...init, headers: { ...init.headers, Cookie: 'qa_account=' + fixture.account } });
      } }) },
      dialog: { showOpenDialog: () => assert.fail('No authorization dialog may open automatically') } },
    'node:child_process': { spawn: (...args) => { fixture.spawns.push(args); return new Worker(); } }
  };
  const module = { exports: {} };
  vm.runInNewContext(source, {
    require: name => mocks[name] || require(name), module, exports: module.exports,
    URL, AbortController, AbortSignal, process,
    // Shorten only background retry sleeps. Operation timeouts retain their
    // production values, and cancellation uses the real AbortSignal/fetch.
    setTimeout: (fn, ms) => setTimeout(fn, ms === 1000 || ms === 5000 ? 10 : ms),
    clearTimeout, setInterval, clearInterval
  }, { filename: 'calendar-agent.cjs' });
  const agent = module.exports.createCalendarAgent({ selfUrl: base, partition: 'qa-calendar' });
  t.after(async () => {
    agent.stop(); await delay(30);
    server.closeAllConnections(); await new Promise(resolve => server.close(resolve));
    fs.rmSync(dir, { recursive: true, force: true });
  });
  return { agent, fixture, queue, dir };
}

test('does not enable Calendar or open Google authorization before an explicit connection', async t => {
  const { agent, fixture } = await setup(t);
  await delay(60);
  assert.equal(agent.info().enabled, false);
  assert.equal(fixture.workerCalls.length, 0);
  assert.equal(fixture.bodies.length, 0);
});

test('explicit connection publishes over authenticated HTTP and relays a Calendar edit', async t => {
  const { agent, fixture, queue } = await setup(t);
  await agent.connect();
  await until(() => fixture.polls.has('owner1'));
  assert.equal(agent.info().connected, true);
  assert.equal(fixture.states.get('owner1').status, 'connected');
  const command = queue('setEventDone', ['primary', 'qa-event', true]);
  await until(() => fixture.results.has(command));
  assert.equal(fixture.results.get(command).result.status, 'connected');
  const call = fixture.workerCalls.find(item => item.method === 'setEventDone');
  assert.deepEqual(Array.from(call.args), ['primary', 'qa-event', true]);
  assert.equal(fixture.spawns[0][2].windowsHide, true);
});

test('switching the signed-in account blocks an operation already queued by the previous account', async t => {
  const { agent, fixture, queue } = await setup(t);
  await agent.connect();
  await until(() => fixture.polls.has('owner1'));
  fixture.account = 'member2';
  queue('savePlannerEvent', [{ changes: { title: 'Must not execute' } }]);
  await until(() => agent.info().message.includes('different Self') || agent.info().message.includes('sign-in changed'));
  assert.equal(fixture.workerCalls.some(item => item.method === 'savePlannerEvent'), false);
  assert.equal(fixture.states.has('member2'), false);
  assert.equal(fixture.bodies.some(item => item.account === 'member2'), false);
});

test('reconnects the same computer after a temporary server outage', async t => {
  const { agent, fixture } = await setup(t);
  fixture.dropNextPoll = true;
  await agent.connect();
  await until(() => fixture.registrations >= 2 && fixture.polls.has('owner1'));
  assert.equal(agent.info().connected, true);
  assert.equal(fixture.states.get('owner1').status, 'connected');
});

test('disconnect persists the disabled state and stops publishing Calendar data', async t => {
  const { agent, fixture, queue, dir } = await setup(t);
  await agent.connect();
  await until(() => fixture.polls.has('owner1'));
  const command = queue('disconnect');
  await until(() => fixture.results.has(command) && !agent.info().enabled);
  assert.equal(JSON.parse(fs.readFileSync(path.join(dir, 'calendar-connection.json'), 'utf8')).enabled, false);
  await until(() => !agent.info().connected);
  const count = fixture.bodies.length;
  await delay(60);
  assert.equal(fixture.bodies.length, count);
});

test('provider errors are sanitized and web commands cannot open Google OAuth or import credentials', async t => {
  const { agent, fixture, queue } = await setup(t);
  await agent.connect();
  await until(() => fixture.polls.has('owner1'));
  fixture.workerErrors.set('refresh', 'private-provider-error-with-synthetic-token');
  const command = queue('refresh');
  await until(() => fixture.results.has(command));
  assert.equal(fixture.results.get(command).error, 'Calendar could not finish this action. Refresh or reconnect Google Calendar.');
  queue('connect');
  await delay(50);
  queue('importCredentials', [{ synthetic: true }]);
  await delay(50);
  assert.equal(fixture.workerCalls.some(item => ['connect', 'importCredentials'].includes(item.method)), false);
  assert.equal(JSON.stringify(fixture.bodies).includes('private-provider-error-with-synthetic-token'), false);
});
