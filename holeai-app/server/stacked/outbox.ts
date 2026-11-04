import { assertSendKey } from './client.ts';
import type { PlannedSend } from './types.ts';

export interface SendPlanInput {
  jobId: string;
  channelUrl: string;
  bubbles: string[];
  offer?: { priceUsd: number; assetPublicIds: string[]; caption?: string };
  freeMedia?: string[];
  /** Send the reply as one AI voice note in her voice (never with an offer or media). */
  voice?: boolean;
}
function assets(ids: string[], max?: number): string[] {
  if (!Array.isArray(ids) || ids.length === 0 || ids.some(id => typeof id !== 'string' || !id.trim())) {
    throw new TypeError('Media requires nonempty assetPublicIds');
  }
  const result = [...new Set(ids.map(id => id.trim()))];
  if (max !== undefined && result.length > max) throw new RangeError(`Media exceeds ${max} assets`);
  return result;
}

/** Pure ordered plan. Executing/approving, persistence, cancellation and delivery status belong to the caller. */
export function planSends({ jobId, channelUrl, bubbles, offer, freeMedia, voice }: SendPlanInput): PlannedSend[] {
  if (typeof jobId !== 'string' || !jobId.trim() || typeof channelUrl !== 'string' || !channelUrl.trim()) {
    throw new TypeError('jobId and channelUrl are required');
  }
  if (!Array.isArray(bubbles) || bubbles.some(text => typeof text !== 'string' || !text.trim() || text.length > 5000)) {
    throw new TypeError('Text bubbles must be nonempty strings of at most 5000 characters');
  }
  if (offer !== undefined && freeMedia !== undefined) {
    throw new TypeError('A single plan cannot contain both a locked offer and free media');
  }
  const key = (suffix: string) => {
    const value = `holeai:${jobId}:${suffix}`; assertSendKey(value); return value;
  };
  const data = JSON.stringify({ holeai: { jobId } });
  const texts = bubbles.map((text, i) => ({ text, data, sendIdempotencyKey: key(`t${i}`) }));
  if (voice && offer === undefined && freeMedia === undefined && bubbles.length) {
    // Spoken words only: emoji are not read out.
    const spoken = bubbles.join(' ').replace(/\p{Extended_Pictographic}(?:\uFE0F|\u200D\p{Extended_Pictographic})*/gu, '').replace(/\s{2,}/g, ' ').trim();
    if (spoken) return [{ operation: 'sendVoice', channelUrl, body: { text: spoken.slice(0, 5000), sendIdempotencyKey: key('v') }, fallback: texts }];
  }
  const calls: PlannedSend[] = texts.map(body => ({ operation: 'sendText', channelUrl, body }));
  if (offer !== undefined) {
    const unitAmount = Math.round(offer.priceUsd * 100);
    if (!Number.isFinite(offer.priceUsd) || offer.priceUsd < 5 || !Number.isSafeInteger(unitAmount) || unitAmount < 100) {
      throw new RangeError('PPV price must meet the hole.fm $5 floor and Stacked 100-cent minimum');
    }
    if (offer.caption !== undefined && (typeof offer.caption !== 'string' || offer.caption.length > 1000)) {
      throw new RangeError('PPV caption exceeds 1000 characters');
    }
    calls.push({ operation: 'sendPpv', channelUrl, body: {
      assetPublicIds: assets(offer.assetPublicIds), unitAmount, sendIdempotencyKey: key('ppv'),
      ...(offer.caption === undefined ? {} : { caption: offer.caption }),
    } });
  } else if (freeMedia !== undefined) {
    calls.push({ operation: 'sendMedia', channelUrl, body: {
      assetPublicIds: assets(freeMedia, 20), sendIdempotencyKey: key('m'),
    } });
  }
  return calls;
}
