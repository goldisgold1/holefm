import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { verifyWebhook, WebhookVerificationError } from '../server/stacked/webhooks.ts';

const fixtures = JSON.parse(readFileSync(new URL('./fixtures/stacked/recorded-events.json', import.meta.url), 'utf8'));
const body = JSON.stringify(fixtures.examples['message.created']);
const secret = `whsec_${Buffer.from('fictional-local-signing-key').toString('base64')}`;
const now = 1_791_590_400;
function signed(raw: string | Uint8Array = body, timestamp = now) {
  const id = 'delivery_fixture_123';
  const signature = createHmac('sha256', Buffer.from(secret.slice(6), 'base64'))
    .update(`${id}.${timestamp}.`).update(raw).digest('base64');
  return { 'svix-id': id, 'svix-timestamp': String(timestamp), 'svix-signature': `v1,${signature}` };
}
test('Stacked webhook: verifies recorded envelope without conflating delivery and envelope IDs', () => {
  assert.deepEqual(verifyWebhook(body, signed(), secret, now), fixtures.examples['message.created']);
});
test('Stacked webhook: accepts exact UTF-8 bytes, whitespace and non-ASCII text', () => {
  const raw = Buffer.from(JSON.stringify({ ...fixtures.examples['message.created'],
    data: { ...fixtures.examples['message.created'].data, note: 'café 🌊' } }, null, 2) + '\n');
  assert.equal(verifyWebhook(raw, new Headers(signed(raw)), secret, now).data.note, 'café 🌊');
});
test('Stacked webhook: rejects invalid signature', () => {
  const headers = { ...signed(), 'svix-signature': `v1,${Buffer.alloc(32, 1).toString('base64')}` };
  assert.throws(() => verifyWebhook(body, headers, secret, now), /Invalid webhook signature/);
});
test('Stacked webhook: rejects stale and future timestamps outside five minutes', () => {
  for (const offset of [-301, 301]) {
    assert.throws(() => verifyWebhook(body, signed(body, now + offset), secret, now), /outside tolerance/);
  }
});
test('Stacked webhook: accepts the inclusive five-minute boundaries', () => {
  for (const offset of [-300, 300]) assert.equal(verifyWebhook(body, signed(body, now + offset), secret, now).type, 'message.created');
});
test('Stacked webhook: rejects any tampered body byte', () => {
  assert.throws(() => verifyWebhook(body + ' ', signed(), secret, now), /Invalid webhook signature/);
});
test('Stacked webhook: accepts any matching v1 signature among multiple entries', () => {
  const headers = signed();
  headers['svix-signature'] = `v2,ignored v1,${Buffer.alloc(32).toString('base64')} ${headers['svix-signature']} v1,broken`;
  assert.equal(verifyWebhook(body, headers, secret, now).type, 'message.created');
});
test('Stacked webhook: verifies before attempting JSON parsing', () => {
  assert.throws(() => verifyWebhook('{not-json', signed(), secret, now), /Invalid webhook signature/);
  assert.throws(() => verifyWebhook('{not-json', signed('{not-json'), secret, now), /Verified body is not JSON/);
});
test('Stacked webhook: header names are case insensitive, duplicate/array headers are rejected', () => {
  const headers = signed();
  assert.equal(verifyWebhook(body, { 'Svix-Id': headers['svix-id'], 'SVIX-TIMESTAMP': headers['svix-timestamp'],
    'Svix-Signature': headers['svix-signature'] }, secret, now).type, 'message.created');
  assert.throws(() => verifyWebhook(body, { ...headers, 'Svix-Id': 'other' }, secret, now), WebhookVerificationError);
  assert.throws(() => verifyWebhook(body, { ...headers, 'svix-id': [headers['svix-id']] }, secret, now), WebhookVerificationError);
});
test('Stacked webhook: rejects malformed headers, secret and signature encodings', () => {
  assert.throws(() => verifyWebhook(body, {}, secret, now), /headers/);
  assert.throws(() => verifyWebhook(body, { ...signed(), 'svix-timestamp': '123abc' }, secret, now), /headers/);
  for (const invalidSecret of ['', 'not-prefixed', 'whsec_%%%']) {
    assert.throws(() => verifyWebhook(body, signed(), invalidSecret, now), /Invalid webhook secret/);
  }
  for (const signature of ['v1,a', 'v1,%%%', 'v1,AA==', 'v2,' + signed()['svix-signature'].slice(3)]) {
    assert.throws(() => verifyWebhook(body, { ...signed(), 'svix-signature': signature }, secret, now), /Invalid webhook signature/);
  }
});
test('Stacked webhook: rejects signed but invalid envelopes', () => {
  for (const invalid of [[], {}, { ...fixtures.examples['message.created'], id: '' },
    { ...fixtures.examples['message.created'], createdAt: 'not-a-date' },
    { ...fixtures.examples['message.created'], data: { creatorUserId: '' } }]) {
    const raw = JSON.stringify(invalid);
    assert.throws(() => verifyWebhook(raw, signed(raw), secret, now), /Invalid webhook envelope/);
  }
});
test('Stacked webhook: authenticates unknown future event types for mapper handling', () => {
  const raw = JSON.stringify({ ...fixtures.examples['message.created'], type: 'future.event' });
  assert.equal(verifyWebhook(raw, signed(raw), secret, now).type, 'future.event');
});
