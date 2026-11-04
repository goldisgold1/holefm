import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { matchPayment } from '../server/stacked/payments.ts';
import type { PaymentEvent, SentOffer, SendPpvResponse } from '../server/stacked/types.ts';

const recorded = JSON.parse(readFileSync(new URL('./fixtures/stacked/recorded-api.json', import.meta.url), 'utf8'));
const sent: SendPpvResponse = recorded.specExamples['POST /chats/{channelUrl}/messages/ppv'];
const atMs = Date.parse('2026-10-10T00:00:00Z');
const payment: PaymentEvent = { event: 'payment', eventId: 'payment_fixture', creatorUserId: 'creator_fixture',
  eventType: 'payment.succeeded', type: 'ppv_message', buyerUserId: 'fan_fixture', transactionId: 'transaction_fixture',
  paidUnitAmount: sent.unitAmountGross, currency: sent.currency, atMs };
const offer: SentOffer = { offerId: 'offer_fixture', creatorUserId: payment.creatorUserId, channelUrl: 'channel_fixture',
  fanUserId: payment.buyerUserId, ppvMessagePublicId: sent.ppvMessagePublicId,
  unitAmountGross: sent.unitAmountGross, currency: sent.currency, sentAtMs: atMs - 1000, status: 'sent' };
test('Stacked payments: exact PPV linkage identifies the offer without relying on price/recency', () => {
  assert.deepEqual(matchPayment({ ...payment, ppvMessagePublicId: sent.ppvMessagePublicId, paidUnitAmount: 0 },
    [{ ...offer, status: 'unlocked', sentAtMs: atMs - 31 * 86400_000 }]), { offerId: offer.offerId, confidence: 'exact' });
});
test('Stacked payments: heuristic uses the recorded buyer gross amount, not net', () => {
  assert.notEqual(sent.unitAmount, sent.unitAmountGross, 'Recorded fixture must distinguish net/gross');
  assert.deepEqual(matchPayment(payment, [offer]), { offerId: offer.offerId, confidence: 'heuristic' });
  assert.equal(matchPayment({ ...payment, paidUnitAmount: sent.unitAmount }, [offer]), null);
});
test('Stacked payments: multiple same-buyer/amount candidates are ambiguous, newest first', () => {
  const newer = { ...offer, offerId: 'offer_newer', ppvMessagePublicId: 'ppv_newer', sentAtMs: atMs - 500 };
  const snapshot = structuredClone([offer, newer]);
  assert.deepEqual(matchPayment(payment, [offer, newer]), { ambiguous: ['offer_newer', offer.offerId] });
  assert.deepEqual([offer, newer], snapshot);
});
test('Stacked payments: a late unlock of an unpurchased offer remains eligible within thirty days', () => {
  assert.deepEqual(matchPayment(payment, [{ ...offer, status: 'unpurchased', sentAtMs: atMs - 30 * 86400_000 }]),
    { offerId: offer.offerId, confidence: 'heuristic' });
});
test('Stacked payments: old, future, unlocked or declined offers do not heuristic-match', () => {
  for (const candidate of [{ ...offer, sentAtMs: atMs - 30 * 86400_000 - 1 }, { ...offer, sentAtMs: atMs + 1 },
    { ...offer, status: 'unlocked' as const }, { ...offer, status: 'declined' as const }]) {
    assert.equal(matchPayment(payment, [candidate]), null);
  }
});
test('Stacked payments: buyer, creator, currency and optional channel constrain matching', () => {
  for (const wrong of [{ ...payment, buyerUserId: 'other_fan' }, { ...payment, creatorUserId: 'other_creator' },
    { ...payment, currency: 'eur' }, { ...payment, channelUrl: 'other_channel' }]) {
    assert.equal(matchPayment(wrong, [offer]), null);
    assert.equal(matchPayment({ ...wrong, ppvMessagePublicId: offer.ppvMessagePublicId }, [offer]), null);
  }
  assert.deepEqual(matchPayment({ ...payment, currency: payment.currency.toUpperCase() }, [offer]),
    { offerId: offer.offerId, confidence: 'heuristic' });
});
test('Stacked payments: explicit unknown/empty linkage does not fall back to the heuristic', () => {
  assert.equal(matchPayment({ ...payment, ppvMessagePublicId: 'unknown_ppv' }, [offer]), null);
  assert.equal(matchPayment({ ...payment, ppvMessagePublicId: '' }, [offer]), null);
});
test('Stacked payments: duplicate exact IDs are ambiguous rather than guessed', () => {
  assert.deepEqual(matchPayment({ ...payment, ppvMessagePublicId: offer.ppvMessagePublicId },
    [offer, { ...offer, offerId: 'second_offer' }]), { ambiguous: [offer.offerId, 'second_offer'] });
});
test('Stacked payments: no match for other payment types, empty offers or invalid amounts/time', () => {
  assert.equal(matchPayment(payment, []), null);
  for (const invalid of [{ ...payment, type: 'membership' }, { ...payment, paidUnitAmount: NaN },
    { ...payment, paidUnitAmount: -1 }, { ...payment, paidUnitAmount: 500.5 }, { ...payment, atMs: NaN }]) {
    assert.equal(matchPayment(invalid, [offer]), null);
  }
});
test('Stacked payments: association alone never applies an unlock or erases lifecycle', () => {
  const snapshot = structuredClone(offer);
  const refund = { ...payment, eventType: 'payment.refunded' as const, refundedUnitAmount: payment.paidUnitAmount,
    ppvMessagePublicId: offer.ppvMessagePublicId };
  assert.deepEqual(matchPayment(refund, [offer]), { offerId: offer.offerId, confidence: 'exact' });
  assert.deepEqual(offer, snapshot); assert.equal(refund.eventType, 'payment.refunded');
});
