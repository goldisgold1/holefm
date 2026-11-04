import type { PaymentEvent, PaymentMatch, SentOffer } from './types.ts';

const THIRTY_DAYS_MS = 30 * 24 * 60 * 60 * 1000;
function scopeMatches(payment: PaymentEvent, offer: SentOffer): boolean {
  return payment.buyerUserId === offer.fanUserId
    && payment.currency.toLowerCase() === offer.currency.toLowerCase()
    && payment.creatorUserId === offer.creatorUserId
    && (payment.channelUrl === undefined || payment.channelUrl === offer.channelUrl);
}
function match(candidates: SentOffer[], confidence: 'exact' | 'heuristic'): PaymentMatch {
  const ids = [...new Set(candidates.map(offer => offer.offerId))];
  if (ids.length === 0) return null;
  if (ids.length > 1) return { ambiguous: ids };
  return { offerId: ids[0], confidence };
}

/** Associates events with offers; does NOT mark them purchased. The reducer must inspect
 * eventType/status, deduplicate transactionId and handle refunds separately.
 * An explicit but unknown link never falls back to an amount-based guess.
 */
export function matchPayment(payment: PaymentEvent, sentOffers: readonly SentOffer[]): PaymentMatch {
  if (payment.type !== 'ppv_message' || !payment.buyerUserId || !payment.currency
      || !Number.isSafeInteger(payment.paidUnitAmount) || payment.paidUnitAmount < 0) return null;
  if (payment.ppvMessagePublicId !== undefined) {
    if (!payment.ppvMessagePublicId.trim()) return null;
    return match(sentOffers.filter(offer => offer.ppvMessagePublicId === payment.ppvMessagePublicId
      && scopeMatches(payment, offer)), 'exact');
  }
  if (!Number.isFinite(payment.atMs)) return null;
  const candidates = sentOffers.filter(offer => {
    const age = payment.atMs - offer.sentAtMs;
    return (offer.status === 'sent' || offer.status === 'unpurchased') && scopeMatches(payment, offer)
      && Number.isSafeInteger(offer.unitAmountGross) && offer.unitAmountGross === payment.paidUnitAmount
      && Number.isFinite(offer.sentAtMs) && age >= 0 && age <= THIRTY_DAYS_MS;
  }).sort((a, b) => b.sentAtMs - a.sentAtMs || a.offerId.localeCompare(b.offerId));
  // Present the newest first, but do not treat recency as proof when two offers qualify.
  return match(candidates, 'heuristic');
}
