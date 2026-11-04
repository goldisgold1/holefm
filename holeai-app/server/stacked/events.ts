import type { EventContext, InternalEvent, PaymentEvent, SubscriptionEvent, WebhookEnvelope } from './types.ts';

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}
function nonblank(value: unknown): value is string { return typeof value === 'string' && !!value.trim(); }
function integer(value: unknown): value is number { return Number.isSafeInteger(value) && Number(value) >= 0; }
function oursMarker(data: unknown): boolean {
  if (typeof data !== 'string') return false;
  try {
    const marker: unknown = JSON.parse(data);
    return record(marker) && record(marker.holeai) && nonblank(marker.holeai.jobId);
  } catch { return false; }
}
const ignored = (reason: string): InternalEvent => ({ event: 'ignored', reason });

/** Pure transport mapping. Does not advance turns, apply purchases, dedupe or stop the scheduler.
 * `event` is the discriminator; payment.type and subscription.kind retain their wire meanings.
 */
export function toInternalEvent(envelope: WebhookEnvelope, ctx: EventContext = {}): InternalEvent {
  const data = envelope.data;
  if (!record(data) || !nonblank(data.creatorUserId) || !nonblank(envelope.id)) {
    return ignored('Missing envelope or creator identity');
  }
  if (ctx.creatorUserId !== undefined && ctx.creatorUserId !== data.creatorUserId) {
    return ignored('Creator does not match routing context');
  }
  if (envelope.type === 'message.updated' || envelope.type === 'message.deleted') {
    // These are reconciliation events, not new fan turns or creator takeover signals.
    return ignored(`${envelope.type} requires history reconciliation; not a new message`);
  }
  if (envelope.type === 'message.created') {
    const message: unknown = data.message;
    const channel: unknown = data.channel;
    if (!record(message) || !record(channel) || !nonblank(channel.channelUrl)
        || !nonblank(message.userId) || !integer(message.messageId) || !integer(message.createdAt)
        || (message.text !== undefined && typeof message.text !== 'string')) {
      return ignored('Invalid message or channel');
    }
    if (data.sender && data.sender.userId !== message.userId) return ignored('Conflicting sender identities');
    if (message.isRemoved === true) return ignored('Removed message is not new input');
    // Sendbird admin events (joins, channel changes) are never a fan turn.
    if (message.type === 'ADMM' || String(message.customType ?? '').startsWith('SENDBIRD:')) return ignored('System event, not a message');
    const common = {
      eventId: envelope.id,
      creatorUserId: data.creatorUserId,
      channelUrl: channel.channelUrl,
      messageId: String(message.messageId),
      text: typeof message.text === 'string' ? message.text : '',
      atMs: message.createdAt,
      hasMedia: message.type === 'FILE' || ['IMAGE', 'VIDEO', 'AUDIO', 'FILE'].includes(String(message.customType))
        || record(message.file) || (Array.isArray(message.files) && message.files.length > 0),
    };
    if (message.userId !== data.creatorUserId) {
      return { event: 'fan_message', ...common, fanUserId: message.userId };
    }
    const known = ctx.knownOutboundIds?.has(common.messageId)
      || ctx.knownOutboundIds?.has(message.messageId);
    const ours = oursMarker(message.data) || known ? true
      : ctx.inflight?.has(common.channelUrl) ? 'pending' : false;
    const fanUserId = ctx.channelFanUserIds?.get(common.channelUrl);
    return { event: 'creator_message', ...common, ...(fanUserId ? { fanUserId } : {}), ours };
  }
  if (envelope.type === 'payment.succeeded' || envelope.type === 'payment.failed'
      || envelope.type === 'payment.refunded') {
    const atMs = Date.parse(envelope.createdAt);
    if (!nonblank(data.transactionId) || !nonblank(data.buyerUserId) || !nonblank(data.type)
        || !nonblank(data.currency) || !integer(data.paidUnitAmount) || !Number.isFinite(atMs)) {
      return ignored('Incomplete payment identity, amount or timestamp');
    }
    const result: PaymentEvent = {
      event: 'payment', eventId: envelope.id, creatorUserId: data.creatorUserId,
      eventType: envelope.type as PaymentEvent['eventType'], type: data.type, buyerUserId: data.buyerUserId,
      transactionId: data.transactionId, paidUnitAmount: data.paidUnitAmount,
      currency: data.currency, atMs,
    };
    if (typeof data.status === 'string') result.status = data.status;
    if (integer(data.refundedUnitAmount)) result.refundedUnitAmount = data.refundedUnitAmount;
    // G4: not documented today. Only accept well-formed top-level extensions; paidLinkId is unrelated.
    if (nonblank(data.ppvMessagePublicId)) result.ppvMessagePublicId = data.ppvMessagePublicId;
    if (nonblank(data.channelUrl)) result.channelUrl = data.channelUrl;
    else if (record(data.channel) && nonblank(data.channel.channelUrl)) result.channelUrl = data.channel.channelUrl;
    return result;
  }
  const kinds = new Map<string, SubscriptionEvent['kind']>([
    ['subscription.created', 'created'], ['subscription.renewed', 'renewed'],
    ['subscription.cancelled', 'cancelled'], ['subscription.expired', 'expired'],
  ]);
  const kind = kinds.get(envelope.type);
  if (kind) {
    if (!nonblank(data.userId)) return ignored('Subscription lacks user identity');
    return {
      event: 'subscription', eventId: envelope.id, creatorUserId: data.creatorUserId, kind, userId: data.userId,
      ...(typeof data.isFirstSubscription === 'boolean' ? { isFirstSubscription: data.isFirstSubscription } : {}),
    };
  }
  if (envelope.type === 'asset.ready') {
    return nonblank(data.assetPublicId)
      ? { event: 'asset_ready', eventId: envelope.id, creatorUserId: data.creatorUserId, assetPublicId: data.assetPublicId }
      : ignored('Asset readiness event lacks asset identity');
  }
  return ignored(`Unsupported event type: ${envelope.type}`);
}
