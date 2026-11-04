import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { toInternalEvent } from '../server/stacked/events.ts';
import { WEBHOOK_EVENT_TYPES } from '../server/stacked/types.ts';
import type { WebhookEnvelope } from '../server/stacked/types.ts';

const recorded = JSON.parse(readFileSync(new URL('./fixtures/stacked/recorded-events.json', import.meta.url), 'utf8')) as { examples: Record<string, WebhookEnvelope> };
const examples = recorded.examples;
function message(creator = false): WebhookEnvelope {
  const result = structuredClone(examples['message.created']);
  if (creator) {
    result.data.message!.userId = result.data.creatorUserId;
    result.data.sender = { userId: result.data.creatorUserId };
  }
  return result;
}
test('Stacked event fixtures cover every documented webhook type', () => {
  assert.deepEqual(Object.keys(examples).sort(), [...WEBHOOK_EVENT_TYPES].sort());
});
for (const [name, fixture] of Object.entries(examples)) {
  test(`Stacked mapping: recorded ${name}`, () => {
    const result = toInternalEvent(fixture);
    if (name === 'message.created') {
      assert.deepEqual(result, { event: 'fan_message', eventId: fixture.id,
        creatorUserId: fixture.data.creatorUserId, channelUrl: fixture.data.channel!.channelUrl,
        fanUserId: fixture.data.message!.userId, messageId: String(fixture.data.message!.messageId),
        text: fixture.data.message!.text, atMs: fixture.data.message!.createdAt, hasMedia: false });
    } else if (name.startsWith('payment.')) {
      assert.equal(result.event, 'payment');
      if (result.event !== 'payment') throw new Error('Expected payment');
      assert.equal(result.eventType, name);
      assert.equal(result.type, fixture.data.type);
      assert.equal(result.transactionId, fixture.data.transactionId);
      assert.equal(result.buyerUserId, fixture.data.buyerUserId);
      assert.equal(result.paidUnitAmount, fixture.data.paidUnitAmount);
      assert.equal(result.atMs, Date.parse(fixture.createdAt));
      assert.equal(result.ppvMessagePublicId, undefined);
      assert.equal(result.channelUrl, undefined);
      assert.equal(result.refundedUnitAmount, fixture.data.refundedUnitAmount);
    } else if (name.startsWith('subscription.')) {
      assert.equal(result.event, 'subscription');
      if (result.event !== 'subscription') throw new Error('Expected subscription');
      assert.equal(result.kind, name.split('.')[1]);
      assert.equal(result.userId, fixture.data.userId);
      assert.equal(result.isFirstSubscription, fixture.data.isFirstSubscription);
    } else if (name === 'asset.ready') {
      assert.deepEqual(result, { event: 'asset_ready', eventId: fixture.id,
        creatorUserId: fixture.data.creatorUserId, assetPublicId: fixture.data.assetPublicId });
    } else {
      assert.equal(result.event, 'ignored');
    }
  });
}
test('Stacked mapping: HoleAI text marker is ours even with in-flight sends', () => {
  const envelope = message(true);
  envelope.data.message!.data = JSON.stringify({ holeai: { jobId: 'job_fixture' } });
  const result = toInternalEvent(envelope, { inflight: new Set([envelope.data.channel!.channelUrl]) });
  assert.equal(result.event === 'creator_message' && result.ours, true);
});
test('Stacked mapping: known outbound integer and normalized string IDs are ours', () => {
  const envelope = message(true);
  for (const id of [envelope.data.message!.messageId, String(envelope.data.message!.messageId)]) {
    const result = toInternalEvent(envelope, { knownOutboundIds: new Set([id]) });
    assert.equal(result.event === 'creator_message' && result.ours, true);
  }
});
test('Stacked mapping: human creator message uses known peer and is not ours', () => {
  const envelope = message(true);
  const result = toInternalEvent(envelope, { channelFanUserIds: new Map([[envelope.data.channel!.channelUrl, 'fan_fixture']]) });
  assert.equal(result.event, 'creator_message');
  if (result.event !== 'creator_message') throw new Error('Expected creator message');
  assert.equal(result.ours, false); assert.equal(result.fanUserId, 'fan_fixture');
});
test('Stacked mapping: creator message remains available for takeover without guessing the peer', () => {
  const result = toInternalEvent(message(true));
  assert.equal(result.event, 'creator_message');
  if (result.event !== 'creator_message') throw new Error('Expected creator message');
  assert.equal(result.ours, false); assert.equal(result.fanUserId, undefined);
});
test('Stacked mapping: in-flight channel is pending, unrelated channel is human', () => {
  const envelope = message(true);
  const channel = envelope.data.channel!.channelUrl;
  for (const inflight of [new Set([channel]), new Map([[channel, { jobId: 'job_fixture' }]])]) {
    const result = toInternalEvent(envelope, { inflight });
    assert.equal(result.event === 'creator_message' && result.ours, 'pending');
  }
  const result = toInternalEvent(envelope, { inflight: new Set(['other_channel']) });
  assert.equal(result.event === 'creator_message' && result.ours, false);
});
test('Stacked mapping: fan cannot become our creator reply by copying a marker', () => {
  const envelope = message();
  envelope.data.message!.data = JSON.stringify({ holeai: { jobId: 'copied' } });
  assert.equal(toInternalEvent(envelope, { knownOutboundIds: new Set([envelope.data.message!.messageId]),
    inflight: new Set([envelope.data.channel!.channelUrl]) }).event, 'fan_message');
});
test('Stacked mapping: invalid JSON or incomplete markers are human creator messages', () => {
  for (const data of ['not-json', 'null', '{}', '{"holeai":{}}', '{"holeai":{"jobId":""}}']) {
    const envelope = message(true); envelope.data.message!.data = data;
    const result = toInternalEvent(envelope);
    assert.equal(result.event === 'creator_message' && result.ours, false);
  }
});
test('Stacked mapping: media-only fan messages preserve timestamp, ID and media signal', () => {
  const envelope = message();
  delete envelope.data.message!.text;
  envelope.data.message!.type = 'FILE'; envelope.data.message!.file = { url: 'https://example.com/fictional.jpg', type: 'image/jpeg' };
  const result = toInternalEvent(envelope);
  assert.equal(result.event, 'fan_message');
  if (result.event !== 'fan_message') throw new Error('Expected fan message');
  assert.equal(result.text, ''); assert.equal(result.hasMedia, true);
});
test('Stacked mapping: optional G4 extensions are defensive and paidLinkId is never a PPV ID', () => {
  const envelope = structuredClone(examples['payment.succeeded']);
  Object.assign(envelope.data, { type: 'ppv_message', ppvMessagePublicId: 'ppv_fixture', channelUrl: 'channel_fixture' });
  const linked = toInternalEvent(envelope);
  assert.equal(linked.event === 'payment' && linked.ppvMessagePublicId, 'ppv_fixture');
  assert.equal(linked.event === 'payment' && linked.channelUrl, 'channel_fixture');
  Object.assign(envelope.data, { ppvMessagePublicId: 7, channelUrl: {}, paidLinkId: 'a_paid_link' });
  const malformed = toInternalEvent(envelope);
  assert.equal(malformed.event === 'payment' && malformed.ppvMessagePublicId, undefined);
  assert.equal(malformed.event === 'payment' && malformed.channelUrl, undefined);
});
test('Stacked mapping: rejects cross-creator routing, conflicting sender and unsafe message IDs', () => {
  assert.equal(toInternalEvent(message(), { creatorUserId: 'other_creator' }).event, 'ignored');
  const conflict = message(); conflict.data.sender = { userId: 'different_sender' };
  assert.equal(toInternalEvent(conflict).event, 'ignored');
  const unsafe = message(); unsafe.data.message!.messageId = Number.MAX_SAFE_INTEGER + 1;
  assert.equal(toInternalEvent(unsafe).event, 'ignored');
});
test('Stacked mapping: missing event-specific fields are ignored rather than guessed', () => {
  for (const [type, extra] of [['message.created', {}], ['payment.succeeded', { type: 'ppv_message' }],
    ['subscription.created', {}], ['asset.ready', {}]] as const) {
    assert.equal(toInternalEvent({ id: 'fixture', type, createdAt: '2026-10-10T00:00:00Z',
      data: { creatorUserId: 'creator_fixture', ...extra } }).event, 'ignored');
  }
});
test('Stacked mapping: updates/deletes are reconciliation, never extra fan turns or takeover', () => {
  for (const type of ['message.updated', 'message.deleted']) {
    const result = toInternalEvent({ ...message(true), type });
    assert.equal(result.event, 'ignored');
    if (result.event !== 'ignored') throw new Error('Expected ignored');
    assert.match(result.reason, /reconciliation/);
  }
});
test('Stacked mapping: unknown types, including inherited property names, are ignored', () => {
  for (const type of ['future.event', 'toString', '__proto__']) assert.equal(toInternalEvent({ ...message(), type }).event, 'ignored');
});
