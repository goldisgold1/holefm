import test from 'node:test';
import assert from 'node:assert/strict';
import { planSends } from '../server/stacked/outbox.ts';

const input = { jobId: 'job_fixture', channelUrl: 'channel_fixture', bubbles: ['Hey Alex', 'How was your weekend?'] };
test('Stacked outbox: deterministic text order, zero-based keys and HoleAI marker', () => {
  const result = planSends(input);
  assert.deepEqual(result, input.bubbles.map((text, i) => ({ operation: 'sendText', channelUrl: input.channelUrl,
    body: { text, data: '{"holeai":{"jobId":"job_fixture"}}', sendIdempotencyKey: `holeai:job_fixture:t${i}` } })));
  assert.deepEqual(planSends(input), result);
});
test('Stacked outbox: locked PPV follows text with cents conversion, caption and its own key', () => {
  const result = planSends({ ...input, offer: { priceUsd: 12.345, assetPublicIds: ['asset_fixture'], caption: 'Weekend photo set' } });
  assert.deepEqual(result[2], { operation: 'sendPpv', channelUrl: input.channelUrl,
    body: { assetPublicIds: ['asset_fixture'], unitAmount: 1235, sendIdempotencyKey: 'holeai:job_fixture:ppv', caption: 'Weekend photo set' } });
  assert.equal('data' in result[2].body, false);
});
test('Stacked outbox: free media follows text with the media key, no undocumented data field', () => {
  const result = planSends({ ...input, freeMedia: ['asset_fixture'] });
  assert.deepEqual(result[2], { operation: 'sendMedia', channelUrl: input.channelUrl,
    body: { assetPublicIds: ['asset_fixture'], sendIdempotencyKey: 'holeai:job_fixture:m' } });
  assert.equal('data' in result[2].body, false);
});
test('Stacked outbox: exact $5 floor passes, sub-floor and invalid prices fail', () => {
  const result = planSends({ ...input, offer: { priceUsd: 5, assetPublicIds: ['asset'] } });
  assert.equal(result[2].operation === 'sendPpv' && result[2].body.unitAmount, 500);
  for (const priceUsd of [4.999, 0.5, 0, -5, NaN, Infinity, Number.MAX_SAFE_INTEGER]) {
    assert.throws(() => planSends({ ...input, offer: { priceUsd, assetPublicIds: ['asset'] } }), /floor/);
  }
});
test('Stacked outbox: never bundles locked and free media in one plan', () => {
  assert.throws(() => planSends({ ...input, offer: { priceUsd: 5, assetPublicIds: ['locked_asset'] }, freeMedia: ['free_asset'] }), /both/);
});
test('Stacked outbox: validates asset IDs, deduplicates in order and keeps inputs immutable', () => {
  const ids = [' asset_a ', 'asset_a', 'asset_b'];
  const result = planSends({ ...input, freeMedia: ids });
  assert.deepEqual(result[2].operation === 'sendMedia' && result[2].body.assetPublicIds, ['asset_a', 'asset_b']);
  assert.deepEqual(ids, [' asset_a ', 'asset_a', 'asset_b']);
  for (const invalid of [[], ['']]) {
    assert.throws(() => planSends({ ...input, freeMedia: invalid }), /assetPublicIds/);
    assert.throws(() => planSends({ ...input, offer: { priceUsd: 5, assetPublicIds: invalid } }), /assetPublicIds/);
  }
  assert.throws(() => planSends({ ...input, freeMedia: Array.from({ length: 21 }, (_, i) => `asset_${i}`) }), /20/);
});
test('Stacked outbox: empty plans and media-only plans are deterministic', () => {
  assert.deepEqual(planSends({ ...input, bubbles: [] }), []);
  const result = planSends({ ...input, bubbles: [], freeMedia: ['asset'] });
  assert.equal(result.length, 1); assert.equal(result[0].body.sendIdempotencyKey, 'holeai:job_fixture:m');
});
test('Stacked outbox: validates text/caption and rejects oversized idempotency keys', () => {
  for (const bubbles of [[''], [' '], ['x'.repeat(5001)]]) assert.throws(() => planSends({ ...input, bubbles }), /bubbles/);
  assert.throws(() => planSends({ ...input, jobId: '' }), /required/);
  assert.throws(() => planSends({ ...input, channelUrl: '' }), /required/);
  assert.throws(() => planSends({ ...input, jobId: 'é'.repeat(65) }), /128 UTF-8 bytes/);
  assert.throws(() => planSends({ ...input, offer: { priceUsd: 5, assetPublicIds: ['asset'], caption: 'x'.repeat(1001) } }), /caption/);
});
