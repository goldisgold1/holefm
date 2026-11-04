import { createHmac, timingSafeEqual } from 'node:crypto';
import type { WebhookEnvelope } from './types.ts';

export type WebhookHeaders = Headers | Record<string, string | string[] | undefined>;
export class WebhookVerificationError extends Error {
  constructor(message: string) { super(message); this.name = 'WebhookVerificationError'; }
}
function header(headers: WebhookHeaders, name: string): string | undefined {
  if (headers instanceof Headers) return headers.get(name) ?? undefined;
  const entries = Object.entries(headers).filter(([key]) => key.toLowerCase() === name);
  if (entries.length !== 1 || typeof entries[0][1] !== 'string') return undefined;
  return entries[0][1];
}
function decodeBase64(value: string): Buffer | undefined {
  // Buffer.from alone is permissive: validate the full string and its round-trip too.
  if (!value || !/^[A-Za-z0-9+/]+={0,2}$/.test(value) || value.length % 4 === 1) return;
  const decoded = Buffer.from(value, 'base64');
  if (decoded.toString('base64').replace(/=+$/, '') !== value.replace(/=+$/, '')) return;
  return decoded;
}
function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

/** Authenticate the exact raw body bytes before parsing any JSON.
 * The caller must durably deduplicate envelope.id; verification alone does not prevent replay.
 */
export function verifyWebhook(
  rawBody: string | Uint8Array,
  headers: WebhookHeaders,
  secret: string,
  nowSeconds = Math.floor(Date.now() / 1000),
): WebhookEnvelope {
  const key = secret.startsWith('whsec_') ? decodeBase64(secret.slice(6)) : undefined;
  if (!key?.length) throw new WebhookVerificationError('Invalid webhook secret');
  const id = header(headers, 'svix-id');
  const timestamp = header(headers, 'svix-timestamp');
  const signatures = header(headers, 'svix-signature');
  if (!id || !timestamp || !signatures || !/^\d+$/.test(timestamp)) {
    throw new WebhookVerificationError('Missing or invalid webhook headers');
  }
  const time = Number(timestamp);
  if (!Number.isSafeInteger(time) || !Number.isFinite(nowSeconds)
      || Math.abs(nowSeconds - time) > 300) {
    throw new WebhookVerificationError('Webhook timestamp outside tolerance');
  }
  const bytes = typeof rawBody === 'string' ? Buffer.from(rawBody, 'utf8') : Buffer.from(rawBody);
  const expected = createHmac('sha256', key).update(`${id}.${timestamp}.`).update(bytes).digest();
  const valid = signatures.split(/\s+/).some(entry => {
    const parts = entry.split(',');
    if (parts.length !== 2 || parts[0] !== 'v1') return false;
    const actual = decodeBase64(parts[1]);
    return actual?.length === expected.length && timingSafeEqual(expected, actual);
  });
  if (!valid) throw new WebhookVerificationError('Invalid webhook signature');

  let value: unknown;
  try { value = JSON.parse(bytes.toString('utf8')); }
  catch { throw new WebhookVerificationError('Verified body is not JSON'); }
  if (!record(value) || typeof value.id !== 'string' || !value.id.trim()
      || typeof value.type !== 'string' || !value.type.trim()
      || typeof value.createdAt !== 'string' || !Number.isFinite(Date.parse(value.createdAt))
      || !record(value.data) || typeof value.data.creatorUserId !== 'string'
      || !value.data.creatorUserId.trim()) {
    throw new WebhookVerificationError('Invalid webhook envelope');
  }
  // Svix's delivery id and the application's envelope id are different identifiers.
  return { id: value.id, type: value.type, createdAt: value.createdAt, data: value.data } as WebhookEnvelope;
}
