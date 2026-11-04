import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { StackedClient, StackedError } from '../server/stacked/client.ts';
import type { StackedClientOptions } from '../server/stacked/client.ts';
import type { CreateWebhookRequest } from '../server/stacked/types.ts';

const recorded = JSON.parse(readFileSync(new URL('./fixtures/stacked/recorded-api.json', import.meta.url), 'utf8'));
const fixtures: Record<string, unknown> = { ...recorded.specExamples, ...recorded.fictional };
const creator = 'creator_fixture';
const channel = 'channel/with spaces?';
const webhook: CreateWebhookRequest = { url: 'https://example.com/holeai/events', events: ['message.created', 'payment.succeeded'] };
interface Reply { status?: number; body?: unknown; headers?: Record<string, string> }
function harness(replies: Array<Reply | Error>, options: StackedClientOptions = {}) {
  const calls: Array<{ url: URL; init: RequestInit }> = [];
  const waits: number[] = [];
  const client = new StackedClient('https://api.stacked.com', () => 'fictional-test-token', async (url, init) => {
    calls.push({ url: new URL(url), init });
    const reply = replies.shift();
    if (!reply) throw new Error('Unexpected mock request');
    if (reply instanceof Error) throw reply;
    return new Response(JSON.stringify(reply.body ?? {}), { status: reply.status ?? 200, headers: reply.headers });
  }, { sleep: async ms => { waits.push(ms); }, ...options });
  return { client, calls, waits };
}
const routes: Array<{ name: string; method: string; path: string; run: (c: StackedClient) => Promise<unknown>; query?: Record<string, string> }> = [
  { name: 'me', method: 'GET', path: '/me', run: c => c.me() },
  { name: 'listCreators', method: 'GET', path: '/creators', run: c => c.listCreators() },
  { name: 'listChats', method: 'GET', path: '/chats', run: c => c.listChats(creator, { cursor: 'cursor_fixture', unreadOnly: false, showEmpty: true }),
    query: { cursor: 'cursor_fixture', unreadOnly: 'false', showEmpty: 'true' } },
  { name: 'listMessages', method: 'GET', path: '/chats/{channelUrl}/messages', run: c => c.listMessages(creator, channel, { beforeMessageId: 42, limit: 10 }),
    query: { beforeMessageId: '42', limit: '10' } },
  { name: 'sendText', method: 'POST', path: '/chats/{channelUrl}/messages', run: c => c.sendText(creator, channel, {
    text: 'How was your weekend?', sendIdempotencyKey: 'holeai:job:t0', data: '{"holeai":{"jobId":"job"}}' }) },
  { name: 'sendMedia', method: 'POST', path: '/chats/{channelUrl}/messages/media', run: c => c.sendMedia(creator, channel, {
    assetPublicIds: ['asset_fixture'], sendIdempotencyKey: 'holeai:job:m' }) },
  { name: 'sendPpv', method: 'POST', path: '/chats/{channelUrl}/messages/ppv', run: c => c.sendPpv(creator, channel, {
    assetPublicIds: ['asset_fixture'], unitAmount: 500, sendIdempotencyKey: 'holeai:job:ppv' }) },
  { name: 'getMember', method: 'GET', path: '/members/{userId}', run: c => c.getMember(creator, 'fan/fixture') },
  { name: 'listMembers', method: 'GET', path: '/members', run: c => c.listMembers(creator, { offset: 50, status: 'active', sort: 'spend_desc' }),
    query: { offset: '50', status: 'active', sort: 'spend_desc' } },
  { name: 'listMemberLists', method: 'GET', path: '/member-lists', run: c => c.listMemberLists(creator, { includeSystemLists: false }),
    query: { includeSystemLists: 'false' } },
  { name: 'listLibraryAssets', method: 'GET', path: '/library/assets', run: c => c.listLibraryAssets(creator, { offset: 0, folderPublicId: 'folder_fixture', mediaType: 'image' }),
    query: { offset: '0', folderPublicId: 'folder_fixture', mediaType: 'image' } },
  { name: 'listTransactions', method: 'GET', path: '/transactions', run: c => c.listTransactions(creator, { cursor: 'opaque/cursor', type: 'ppv_message', includeFailed: false }),
    query: { cursor: 'opaque/cursor', type: 'ppv_message', includeFailed: 'false' } },
  { name: 'createWebhook', method: 'POST', path: '/webhooks', run: c => c.createWebhook(webhook, creator) },
];
for (const route of routes) {
  test(`Stacked client: ${route.name} uses the documented method, URL, scope and response`, async () => {
    const fixture = fixtures[`${route.method} ${route.path}`];
    assert.ok(fixture, 'Missing recorded/fictional fixture');
    const h = harness([{ status: route.name === 'createWebhook' ? 201 : 200, body: fixture,
      headers: { 'X-Request-Id': 'request_fixture', 'X-RateLimit-Remaining': '59' } }]);
    const result = await route.run(h.client) as { data: unknown; meta: { requestId: string; rateLimit: { remaining: string } } };
    assert.deepEqual(result.data, fixture);
    const call = h.calls[0];
    const expectedPath = '/external-service/v1' + route.path.replace('{channelUrl}', encodeURIComponent(channel)).replace('{userId}', 'fan%2Ffixture');
    assert.equal(call.url.pathname, expectedPath);
    assert.equal(call.init.method, route.method);
    assert.equal(new Headers(call.init.headers).get('Authorization'), 'Bearer fictional-test-token');
    assert.equal(call.init.redirect, 'error');
    assert.equal(call.url.searchParams.get('creatorUserId'), ['me', 'listCreators'].includes(route.name) ? null : creator);
    for (const [key, value] of Object.entries(route.query ?? {})) assert.equal(call.url.searchParams.get(key), value);
    assert.equal(result.meta.requestId, 'request_fixture');
    assert.equal(result.meta.rateLimit.remaining, '59');
    if (route.method === 'POST') assert.ok(JSON.parse(String(call.init.body)));
    if (route.name.startsWith('send')) assert.ok(JSON.parse(String(call.init.body)).sendIdempotencyKey);
    assert.equal(h.calls.length, 1);
  });
}
test('Stacked client: every message pagination anchor works separately; combinations/unsafe values fail before fetch', async () => {
  for (const anchor of ['beforeMessageId', 'afterMessageId', 'beforeTimestamp', 'afterTimestamp'] as const) {
    const h = harness([{ body: { messages: [] } }]);
    await h.client.listMessages(creator, 'channel', { [anchor]: 123 });
    assert.equal(h.calls[0].url.searchParams.get(anchor), '123');
  }
  const h = harness([]);
  assert.throws(() => h.client.listMessages(creator, 'channel', { beforeMessageId: 1, afterMessageId: 2 }), /at most one/);
  for (const value of [0, -1, 1.5, NaN, Number.MAX_SAFE_INTEGER + 1]) {
    assert.throws(() => h.client.listMessages(creator, 'channel', { afterMessageId: value }), /safe-integer/);
  }
  assert.equal(h.calls.length, 0);
});
test('Stacked client: read retries 429, honours Retry-After and surfaces rate-limit/request headers', async () => {
  const h = harness([{ status: 429, body: { error: 'rate limited' }, headers: { 'Retry-After': '2' } },
    { body: fixtures['GET /me'], headers: { 'X-Request-Id': 'retry_success', 'X-RateLimit-Limit': '60',
      'X-RateLimit-Remaining': '58', 'X-RateLimit-Reset': '1791590400' } }]);
  const result = await h.client.me();
  assert.deepEqual(h.waits, [2000]);
  assert.deepEqual(result.meta, { status: 200, attempts: 2, requestId: 'retry_success',
    rateLimit: { limit: '60', remaining: '58', reset: '1791590400' }, retryAfter: undefined, idempotentReplayed: undefined });
});
test('Stacked client: Retry-After supports HTTP dates and is capped at ten seconds', async () => {
  const now = Date.parse('2026-10-10T00:00:00Z');
  for (const [header, expected] of [['100', 10_000], ['Sat, 10 Oct 2026 00:00:04 GMT', 4000],
    ['Sat, 10 Oct 2026 00:00:20 GMT', 10_000], ['Fri, 09 Oct 2026 23:59:59 GMT', 0], ['invalid', 250]] as const) {
    const h = harness([{ status: 429, headers: { 'Retry-After': header } }, { body: fixtures['GET /me'] }], { nowMs: () => now });
    await h.client.me(); assert.deepEqual(h.waits, [expected]);
  }
});
test('Stacked client: read retries 502 with bounded backoff', async () => {
  const h = harness([{ status: 502 }, { status: 502 }, { body: fixtures['GET /me'] }]);
  const result = await h.client.me();
  assert.deepEqual(h.waits, [250, 500]); assert.equal(result.meta.attempts, 3);
});
test('Stacked client: bounded retry exhaustion returns the final error and headers', async () => {
  const h = harness(Array.from({ length: 3 }, () => ({ status: 429, body: { error: 'limited' },
    headers: { 'Retry-After': '1', 'X-Request-Id': 'limited_request', 'X-RateLimit-Remaining': '0' } })));
  await assert.rejects(h.client.me(), (error: unknown) => {
    assert.ok(error instanceof StackedError); assert.equal(error.status, 429); assert.equal(error.message, 'limited');
    assert.equal(error.meta?.requestId, 'limited_request'); assert.equal(error.meta?.attempts, 3);
    assert.equal(error.meta?.rateLimit.remaining, '0'); return true;
  });
  assert.equal(h.calls.length, 3); assert.deepEqual(h.waits, [1000, 1000]);
});
test('Stacked client: every keyed send retries with byte-identical body and key', async () => {
  for (const method of ['sendText', 'sendMedia', 'sendPpv'] as const) {
    const route = routes.find(route => route.name === method)!;
    const h = harness([{ status: 502, body: { error: 'gateway' } },
      { body: fixtures[`${route.method} ${route.path}`], headers: { 'Idempotent-Replayed': 'true' } }]);
    const result = await route.run(h.client) as { meta: { idempotentReplayed: boolean } };
    assert.equal(h.calls.length, 2);
    assert.equal(h.calls[0].init.body, h.calls[1].init.body);
    assert.equal(JSON.parse(String(h.calls[0].init.body)).sendIdempotencyKey,
      JSON.parse(String(h.calls[1].init.body)).sendIdempotencyKey);
    assert.equal(result.meta.idempotentReplayed, true);
  }
});
test('Stacked client: non-idempotent webhook create is never retried on 429 or 502', async () => {
  for (const status of [429, 502]) {
    const h = harness([{ status, body: { error: 'write failed' }, headers: { 'Retry-After': '1' } }]);
    await assert.rejects(h.client.createWebhook(webhook, creator), (error: unknown) => error instanceof StackedError && error.status === status);
    assert.equal(h.calls.length, 1); assert.deepEqual(h.waits, []);
  }
});
test('Stacked client: webhook scope can be omitted only for the documented agency-wide registration', async () => {
  const h = harness([{ status: 201, body: fixtures['POST /webhooks'] }]);
  await h.client.createWebhook(webhook); assert.equal(h.calls[0].url.searchParams.has('creatorUserId'), false);
});
test('Stacked client: error envelopes preserve status/message, including an erroneous 200 envelope', async () => {
  for (const status of [400, 401, 403, 500, 200]) {
    const h = harness([{ status, body: { error: 'documented error' } }]);
    await assert.rejects(h.client.me(), (error: unknown) => error instanceof StackedError && error.status === status && error.message === 'documented error');
    assert.equal(h.calls.length, 1);
  }
});
test('Stacked client: invalid JSON and transport errors are typed and do not leak token/exception details', async () => {
  const malformed = new StackedClient('https://api.stacked.com', () => 'fictional-test-token', async () => new Response('not-json', { status: 200 }));
  await assert.rejects(malformed.me(), (error: unknown) => error instanceof StackedError && error.message === 'Stacked returned invalid JSON');
  const h = harness([new Error('private transport details')]);
  await assert.rejects(h.client.createWebhook(webhook, creator), (error: unknown) => error instanceof StackedError && error.status === 0 && error.message === 'Stacked transport request failed');
  assert.equal(h.calls.length, 1); assert.deepEqual(h.waits, []);
});
test('Stacked client: safe read transport retries are bounded', async () => {
  const h = harness([new Error('connection closed'), { body: fixtures['GET /me'] }]);
  await h.client.me(); assert.equal(h.calls.length, 2); assert.deepEqual(h.waits, [250]);
});
test('Stacked client: all chat sends require a nonempty key limited in UTF-8 bytes', () => {
  const h = harness([]);
  for (const key of ['', ' ', 'é'.repeat(65)]) {
    assert.throws(() => h.client.sendText(creator, 'channel', { text: 'Hello', sendIdempotencyKey: key }));
    assert.throws(() => h.client.sendMedia(creator, 'channel', { assetPublicIds: ['asset'], sendIdempotencyKey: key }));
    assert.throws(() => h.client.sendPpv(creator, 'channel', { assetPublicIds: ['asset'], unitAmount: 500, sendIdempotencyKey: key }));
  }
  assert.equal(h.calls.length, 0);
});
test('Stacked client: every creator-scoped method rejects missing scope before any request', () => {
  const h = harness([]);
  const missing = undefined as unknown as string;
  const calls = [
    () => h.client.listChats(missing), () => h.client.listMessages(missing, 'channel'),
    () => h.client.sendText(missing, 'channel', { text: 'Hello', sendIdempotencyKey: 'key' }),
    () => h.client.sendMedia(missing, 'channel', { assetPublicIds: ['asset'], sendIdempotencyKey: 'key' }),
    () => h.client.sendPpv(missing, 'channel', { assetPublicIds: ['asset'], unitAmount: 500, sendIdempotencyKey: 'key' }),
    () => h.client.getMember(missing, 'fan'), () => h.client.listMembers(missing),
    () => h.client.listMemberLists(missing), () => h.client.listLibraryAssets(missing), () => h.client.listTransactions(missing),
  ];
  for (const call of calls) assert.throws(call, /creatorUserId is required/);
  assert.equal(h.calls.length, 0);
});
test('Stacked client: validates the base URL and permits the documented explicit API base', async () => {
  for (const base of ['ftp://example.com', 'https://name:password@example.com', 'https://example.com/?token=fixture', 'https://example.com/#part', 'https://example.com/other']) {
    assert.throws(() => new StackedClient(base, () => 'fictional-test-token', async () => new Response('{}')));
  }
  let requested = '';
  const client = new StackedClient('https://api.stacked.com/external-service/v1/', () => 'fictional-test-token', async url => {
    requested = url; return new Response(JSON.stringify(fixtures['GET /me']));
  });
  await client.me(); assert.equal(requested, 'https://api.stacked.com/external-service/v1/me');
});

test('the create calls Stacked requires an Idempotency-Key on send one (the owner hit "Header parameter Idempotency-Key is required")', async () => {
  const spec = JSON.parse(readFileSync(new URL('./fixtures/stacked/openapi.public.json', import.meta.url), 'utf8'));
  const required = Object.entries(spec.paths as Record<string, Record<string, any>>).flatMap(([path, ops]) => Object.entries(ops)
    .filter(([, op]) => (op.parameters ?? []).some((p: any) => (p.$ref ? spec.components.parameters[p.$ref.split('/').pop()] : p)?.name === 'Idempotency-Key'))
    .map(([method]) => `${method.toUpperCase()} ${path.replace('/external-service/v1', '')}`));
  const calls: Record<string, (c: StackedClient) => Promise<unknown>> = {
    'POST /member-lists': c => c.createMemberList(creator, 'Whales'),
    'POST /membership-tiers': c => c.createTier(creator, { name: 'VIP', unitAmount: 1000 } as any),
    'POST /membership-promotions': c => c.createPromotion(creator, { discountPercent: 20, tierStripeProductIds: ['t'] } as any),
    'POST /posts': c => c.createPost(creator, { assetPublicIds: [] } as any),
    'POST /mass-messages': c => c.createMassMessage(creator, { recipients: { memberListIds: ['l'] }, text: 'hi' } as any),
    'POST /paid-links': c => c.createPaidLink(creator, { name: 'Set', assetPublicIds: ['a'], unitAmount: 500 } as any),
    'POST /tracking-links': c => c.createTrackingLink(creator, { name: 'Instagram' }),
  };
  assert.deepEqual(Object.keys(calls).sort(), required.sort(), 'every create call the spec marks is covered');
  for (const [route, run] of Object.entries(calls)) {
    const { client, calls: seen } = harness([{ status: 200, body: {} }]);
    await run(client);
    const key = new Headers(seen[0].init.headers).get('Idempotency-Key');
    assert.ok(key && key.length >= 16, `${route} sends an Idempotency-Key`);
  }
});
