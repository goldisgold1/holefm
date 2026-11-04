import { randomUUID } from 'node:crypto';
import type {
  CreateWebhookRequest, CreateWebhookResponse, ListChatsOptions, ListChatsResponse,
  ListCreatorsResponse, ListLibraryAssetsOptions, ListLibraryAssetsResponse, ListMemberListsResponse,
  ListMembersOptions, ListMembersResponse, ListMessagesOptions, ListMessagesResponse,
  ListTransactionsOptions, ListTransactionsResponse, Me, Member, Message, RequestMeta,
  SendMediaRequest, SendMediaResponse, SendPpvRequest, SendPpvResponse, SendTextRequest, StackedResult,
  ChatSummary, CompleteUpload, Earnings, InsightWindow, LibraryAssetState, ListFollowersResponse, ListMassRecipientsResponse,
  ListMemberListMembersResponse, ListMemberSubscriptionsResponse, MassAudience, MassMessage, MassMessageInput, MassMessageState,
  MassPreview, MassRecipient, MemberList, MembershipPromotion, MembershipPromotionInput, MembershipTier, MembershipTierInput,
  PaidLink, PaidLinkInput, Post, PostInput, SendTipRequest, SendVoiceRequest, SendVoiceResponse, SubscriberSummary, TipRequest,
  TrackingAnalytics, TrackingLink, UploadFileSpec, UploadTarget, Webhook,
} from './types.ts';

export type StackedFetch = (url: string, init: RequestInit) => Promise<Response>;
type HttpMethod = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
const seg = (value: string | number, name: string) => { nonblank(String(value), name); return encodeURIComponent(String(value)); };
export interface StackedClientOptions {
  /** Bounded attempts, including the first request (default 3). */
  maxAttempts?: number;
  /** Injection points for offline tests; no background scheduler or connection is created. */
  sleep?: (ms: number) => Promise<void>;
  nowMs?: () => number;
}
export class StackedError extends Error {
  constructor(public readonly status: number, message: string, public readonly meta?: RequestMeta) {
    super(message); this.name = 'StackedError';
  }
}
function metadata(response: Response, attempts: number): RequestMeta {
  const get = (name: string) => response.headers.get(name) ?? undefined;
  return {
    status: response.status, attempts, requestId: get('X-Request-Id'),
    rateLimit: { limit: get('X-RateLimit-Limit'), remaining: get('X-RateLimit-Remaining'), reset: get('X-RateLimit-Reset') },
    retryAfter: get('Retry-After'),
    idempotentReplayed: get('Idempotent-Replayed') === undefined ? undefined : get('Idempotent-Replayed') === 'true',
  };
}
function delayFor(response: Response, attempt: number, nowMs: number): number {
  const value = response.headers.get('Retry-After');
  if (value !== null) {
    const seconds = /^\d+(?:\.\d+)?$/.test(value.trim()) ? Number(value) : NaN;
    const delay = Number.isFinite(seconds) ? seconds * 1000 : Date.parse(value) - nowMs;
    if (Number.isFinite(delay)) return Math.min(10_000, Math.max(0, delay));
  }
  return Math.min(10_000, 250 * 2 ** (attempt - 1));
}
function nonblank(value: string, name: string): void {
  if (typeof value !== 'string' || !value.trim()) throw new TypeError(`${name} is required`);
}
function scoped(creatorUserId: string): string {
  nonblank(creatorUserId, 'creatorUserId'); return creatorUserId;
}
export function assertSendKey(key: string): void {
  nonblank(key, 'sendIdempotencyKey');
  if (Buffer.byteLength(key, 'utf8') > 128) throw new RangeError('sendIdempotencyKey exceeds 128 UTF-8 bytes');
}

/** Thin server-only adapter. Tokens come from the caller; nothing is logged or persisted.
 * Successful sends are API acceptance, never a delivery receipt.
 */
export class StackedClient {
  private readonly baseUrl: string;
  private readonly maxAttempts: number;
  private readonly sleep: (ms: number) => Promise<void>;
  private readonly nowMs: () => number;

  constructor(
    baseUrl: string,
    private readonly getToken: () => string | Promise<string>,
    private readonly fetchImpl: StackedFetch,
    options: StackedClientOptions = {},
  ) {
    const url = new URL(baseUrl);
    if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
      throw new TypeError('baseUrl must be an HTTP(S) origin without credentials, query or fragment');
    }
    // Accept the documented server origin or an explicitly supplied /external-service/v1 base.
    const path = url.pathname.replace(/\/+$/, '');
    if (path !== '' && path !== '/external-service/v1') throw new TypeError('Unsupported API base path');
    this.baseUrl = `${url.origin}/external-service/v1`;
    this.maxAttempts = options.maxAttempts ?? 3;
    if (!Number.isInteger(this.maxAttempts) || this.maxAttempts < 1 || this.maxAttempts > 5) {
      throw new RangeError('maxAttempts must be 1 to 5');
    }
    this.sleep = options.sleep ?? (ms => new Promise(resolve => setTimeout(resolve, ms)));
    this.nowMs = options.nowMs ?? Date.now;
  }
  private async request<T>(
    method: HttpMethod, path: string, creatorUserId?: string,
    query: object = {}, body?: object, idempotencyKey?: string,
  ): Promise<StackedResult<T>> {
    const url = new URL(`${this.baseUrl}${path}`);
    if (creatorUserId !== undefined) {
      nonblank(creatorUserId, 'creatorUserId'); url.searchParams.set('creatorUserId', creatorUserId);
    }
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined) url.searchParams.set(key, String(value));
    }
    const serialized = body === undefined ? undefined : JSON.stringify(body);
    const canRetry = method === 'GET' || idempotencyKey !== undefined;
    for (let attempt = 1; attempt <= this.maxAttempts; attempt++) {
      const token = await this.getToken();
      nonblank(token, 'Server token');
      let response: Response;
      try {
        response = await this.fetchImpl(url.toString(), {
          method, headers: { Authorization: `Bearer ${token}`, Accept: 'application/json',
            ...(serialized !== undefined ? { 'Content-Type': 'application/json' } : {}),
            ...(idempotencyKey !== undefined ? { 'Idempotency-Key': idempotencyKey } : {}) },
          body: serialized,
          // Do not forward bearer credentials to a redirect target.
          redirect: 'error',
        });
      } catch {
        if (canRetry && attempt < this.maxAttempts) {
          await this.sleep(Math.min(10_000, 250 * 2 ** (attempt - 1))); continue;
        }
        throw new StackedError(0, 'Stacked transport request failed');
      }
      const meta = metadata(response, attempt);
      if (canRetry && (response.status === 429 || response.status === 502) && attempt < this.maxAttempts) {
        await response.body?.cancel();
        await this.sleep(delayFor(response, attempt, this.nowMs())); continue;
      }
      // 204 (and other empty bodies) on a success are a plain acknowledgement.
      const raw = await response.text();
      if (response.ok && !raw.trim()) return { data: undefined as T, meta };
      let payload: unknown;
      try { payload = JSON.parse(raw); }
      catch { throw new StackedError(response.status, 'Stacked returned invalid JSON', meta); }
      const error = payload !== null && typeof payload === 'object' && 'error' in payload
        ? (payload as { error: unknown }).error : undefined;
      if (error !== undefined) {
        throw new StackedError(response.status, typeof error === 'string' ? error : 'Stacked API error', meta);
      }
      if (!response.ok) throw new StackedError(response.status, `Stacked request failed (${response.status})`, meta);
      return { data: payload as T, meta };
    }
    throw new StackedError(0, 'Stacked retry limit exhausted');
  }
  me(): Promise<StackedResult<Me>> { return this.request('GET', '/me'); }
  listCreators(): Promise<StackedResult<ListCreatorsResponse>> { return this.request('GET', '/creators'); }
  listChats(creatorUserId: string, options: ListChatsOptions = {}): Promise<StackedResult<ListChatsResponse>> {
    return this.request('GET', '/chats', scoped(creatorUserId), options);
  }
  listMessages(creatorUserId: string, channelUrl: string, options: ListMessagesOptions = {}): Promise<StackedResult<ListMessagesResponse>> {
    const anchors = [options.beforeMessageId, options.afterMessageId, options.beforeTimestamp, options.afterTimestamp]
      .filter(value => value !== undefined);
    if (anchors.length > 1 || anchors.some(value => !Number.isSafeInteger(value) || value! < 1)) {
      throw new RangeError('Supply at most one positive safe-integer message pagination anchor');
    }
    nonblank(channelUrl, 'channelUrl');
    return this.request('GET', `/chats/${encodeURIComponent(channelUrl)}/messages`, scoped(creatorUserId), options);
  }
  sendText(creatorUserId: string, channelUrl: string, body: SendTextRequest): Promise<StackedResult<Message>> {
    assertSendKey(body.sendIdempotencyKey); nonblank(channelUrl, 'channelUrl');
    return this.request('POST', `/chats/${encodeURIComponent(channelUrl)}/messages`, scoped(creatorUserId), {}, body, body.sendIdempotencyKey);
  }
  sendMedia(creatorUserId: string, channelUrl: string, body: SendMediaRequest): Promise<StackedResult<SendMediaResponse>> {
    assertSendKey(body.sendIdempotencyKey); nonblank(channelUrl, 'channelUrl');
    return this.request('POST', `/chats/${encodeURIComponent(channelUrl)}/messages/media`, scoped(creatorUserId), {}, body, body.sendIdempotencyKey);
  }
  sendPpv(creatorUserId: string, channelUrl: string, body: SendPpvRequest): Promise<StackedResult<SendPpvResponse>> {
    assertSendKey(body.sendIdempotencyKey); nonblank(channelUrl, 'channelUrl');
    return this.request('POST', `/chats/${encodeURIComponent(channelUrl)}/messages/ppv`, scoped(creatorUserId), {}, body, body.sendIdempotencyKey);
  }
  getMember(creatorUserId: string, userId: string): Promise<StackedResult<Member>> {
    nonblank(userId, 'userId'); return this.request('GET', `/members/${encodeURIComponent(userId)}`, scoped(creatorUserId));
  }
  listMembers(creatorUserId: string, options: ListMembersOptions = {}): Promise<StackedResult<ListMembersResponse>> {
    return this.request('GET', '/members', scoped(creatorUserId), options);
  }
  listMemberLists(creatorUserId: string, options: { includeSystemLists?: boolean } = {}): Promise<StackedResult<ListMemberListsResponse>> {
    return this.request('GET', '/member-lists', scoped(creatorUserId), options);
  }
  listLibraryAssets(creatorUserId: string, options: ListLibraryAssetsOptions = {}): Promise<StackedResult<ListLibraryAssetsResponse>> {
    return this.request('GET', '/library/assets', scoped(creatorUserId), options);
  }
  listTransactions(creatorUserId: string, options: ListTransactionsOptions = {}): Promise<StackedResult<ListTransactionsResponse>> {
    return this.request('GET', '/transactions', scoped(creatorUserId), options);
  }
  createWebhook(body: CreateWebhookRequest, creatorUserId?: string): Promise<StackedResult<CreateWebhookResponse>> {
    // The contract has no webhook-create idempotency key. Never retry this write, even on 429/502.
    return this.request('POST', '/webhooks', creatorUserId, {}, body);
  }
  listWebhooks(creatorUserId?: string): Promise<StackedResult<{ webhooks: Webhook[] }>> { return this.request('GET', '/webhooks', creatorUserId); }
  deleteWebhook(webhookId: string, creatorUserId?: string): Promise<StackedResult<void>> {
    return this.request('DELETE', `/webhooks/${seg(webhookId, 'webhookId')}`, creatorUserId);
  }

  // Chats. Writes without an idempotency key are never retried.
  getChat(creatorUserId: string, channelUrl: string): Promise<StackedResult<ChatSummary>> {
    return this.request('GET', `/chats/${seg(channelUrl, 'channelUrl')}`, scoped(creatorUserId));
  }
  openChat(creatorUserId: string, recipientUserId: string): Promise<StackedResult<ChatSummary>> {
    nonblank(recipientUserId, 'recipientUserId'); return this.request('POST', '/chats', scoped(creatorUserId), {}, { recipientUserId });
  }
  markRead(creatorUserId: string, channelUrl: string): Promise<StackedResult<void>> {
    return this.request('POST', `/chats/${seg(channelUrl, 'channelUrl')}/read`, scoped(creatorUserId), {}, {});
  }
  getMessage(creatorUserId: string, channelUrl: string, messageId: number): Promise<StackedResult<Message>> {
    return this.request('GET', `/chats/${seg(channelUrl, 'channelUrl')}/messages/${seg(messageId, 'messageId')}`, scoped(creatorUserId));
  }
  editMessage(creatorUserId: string, channelUrl: string, messageId: number, text: string): Promise<StackedResult<Message>> {
    nonblank(text, 'text');
    return this.request('PATCH', `/chats/${seg(channelUrl, 'channelUrl')}/messages/${seg(messageId, 'messageId')}`, scoped(creatorUserId), {}, { text });
  }
  deleteMessage(creatorUserId: string, channelUrl: string, messageId: number): Promise<StackedResult<void>> {
    return this.request('DELETE', `/chats/${seg(channelUrl, 'channelUrl')}/messages/${seg(messageId, 'messageId')}`, scoped(creatorUserId));
  }
  sendTipRequest(creatorUserId: string, channelUrl: string, body: SendTipRequest): Promise<StackedResult<{ paymentRequest: TipRequest }>> {
    assertSendKey(body.sendIdempotencyKey);
    return this.request('POST', `/chats/${seg(channelUrl, 'channelUrl')}/messages/tip-request`, scoped(creatorUserId), {}, body, body.sendIdempotencyKey);
  }
  sendVoice(creatorUserId: string, channelUrl: string, body: SendVoiceRequest): Promise<StackedResult<SendVoiceResponse>> {
    assertSendKey(body.sendIdempotencyKey);
    return this.request('POST', `/chats/${seg(channelUrl, 'channelUrl')}/messages/voice`, scoped(creatorUserId), {}, body, body.sendIdempotencyKey);
  }

  // Fans and lists.
  listFollowers(creatorUserId: string, options: { limit?: number; cursor?: string; search?: string } = {}): Promise<StackedResult<ListFollowersResponse>> {
    return this.request('GET', '/followers', scoped(creatorUserId), options);
  }
  listMemberSubscriptions(creatorUserId: string, userId: string, options: { limit?: number; offset?: number } = {}): Promise<StackedResult<ListMemberSubscriptionsResponse>> {
    return this.request('GET', `/members/${seg(userId, 'userId')}/subscriptions`, scoped(creatorUserId), options);
  }
  createMemberList(creatorUserId: string, name: string, userIds?: string[]): Promise<StackedResult<MemberList>> {
    nonblank(name, 'name'); return this.request('POST', '/member-lists', scoped(creatorUserId), {}, { name, ...(userIds ? { userIds } : {}) }, randomUUID());
  }
  renameMemberList(creatorUserId: string, listId: string, name: string): Promise<StackedResult<MemberList>> {
    nonblank(name, 'name'); return this.request('PATCH', `/member-lists/${seg(listId, 'listId')}`, scoped(creatorUserId), {}, { name });
  }
  deleteMemberList(creatorUserId: string, listId: string): Promise<StackedResult<void>> {
    return this.request('DELETE', `/member-lists/${seg(listId, 'listId')}`, scoped(creatorUserId));
  }
  listMemberListMembers(creatorUserId: string, listId: string, options: { limit?: number; offset?: number } = {}): Promise<StackedResult<ListMemberListMembersResponse>> {
    return this.request('GET', `/member-lists/${seg(listId, 'listId')}/members`, scoped(creatorUserId), options);
  }
  addListMembers(creatorUserId: string, listId: string, userIds: string[]): Promise<StackedResult<MemberList>> {
    return this.request('POST', `/member-lists/${seg(listId, 'listId')}/members`, scoped(creatorUserId), {}, { userIds });
  }
  removeListMembers(creatorUserId: string, listId: string, userIds: string[]): Promise<StackedResult<MemberList>> {
    return this.request('POST', `/member-lists/${seg(listId, 'listId')}/members/remove`, scoped(creatorUserId), {}, { userIds });
  }

  // Memberships.
  listTiers(creatorUserId: string, options: { includeInactive?: boolean } = {}): Promise<StackedResult<{ tiers: MembershipTier[] }>> {
    return this.request('GET', '/membership-tiers', scoped(creatorUserId), options);
  }
  createTier(creatorUserId: string, body: MembershipTierInput & { name: string; unitAmount: number }): Promise<StackedResult<MembershipTier>> {
    return this.request('POST', '/membership-tiers', scoped(creatorUserId), {}, body, randomUUID());
  }
  updateTier(creatorUserId: string, tierId: string, body: MembershipTierInput): Promise<StackedResult<MembershipTier>> {
    return this.request('PATCH', `/membership-tiers/${seg(tierId, 'tierId')}`, scoped(creatorUserId), {}, body);
  }
  deleteTier(creatorUserId: string, tierId: string): Promise<StackedResult<void>> {
    return this.request('DELETE', `/membership-tiers/${seg(tierId, 'tierId')}`, scoped(creatorUserId));
  }
  listPromotions(creatorUserId: string): Promise<StackedResult<{ promotions: MembershipPromotion[] }>> {
    return this.request('GET', '/membership-promotions', scoped(creatorUserId));
  }
  createPromotion(creatorUserId: string, body: MembershipPromotionInput): Promise<StackedResult<MembershipPromotion>> {
    return this.request('POST', '/membership-promotions', scoped(creatorUserId), {}, body, randomUUID());
  }
  stopPromotion(creatorUserId: string, promotionId: string): Promise<StackedResult<void>> {
    return this.request('DELETE', `/membership-promotions/${seg(promotionId, 'promotionId')}`, scoped(creatorUserId));
  }

  // Vault.
  getLibraryAsset(creatorUserId: string, assetPublicId: string): Promise<StackedResult<LibraryAssetState>> {
    return this.request('GET', `/library/assets/${seg(assetPublicId, 'assetPublicId')}`, scoped(creatorUserId));
  }
  deleteLibraryAsset(creatorUserId: string, assetPublicId: string): Promise<StackedResult<void>> {
    return this.request('DELETE', `/library/assets/${seg(assetPublicId, 'assetPublicId')}`, scoped(creatorUserId));
  }
  startUploads(creatorUserId: string, files: UploadFileSpec[], folderPublicIds?: string[]): Promise<StackedResult<{ assets: UploadTarget[] }>> {
    if (!files.length || files.length > 20) throw new RangeError('Upload 1 to 20 files at a time');
    return this.request('POST', '/library/assets/uploads', scoped(creatorUserId), {}, { files, ...(folderPublicIds ? { folderPublicIds } : {}) });
  }
  completeUploads(creatorUserId: string, uploads: CompleteUpload[]): Promise<StackedResult<void>> {
    return this.request('POST', '/library/assets/uploads/complete', scoped(creatorUserId), {}, { uploads });
  }

  // Posts.
  listPosts(creatorUserId: string, options: { limit?: number; offset?: number; state?: Post['state']; pinned?: boolean } = {}): Promise<StackedResult<{ posts: Post[]; nextOffset?: number }>> {
    return this.request('GET', '/posts', scoped(creatorUserId), options);
  }
  getPost(creatorUserId: string, postPublicId: string): Promise<StackedResult<Post>> {
    return this.request('GET', `/posts/${seg(postPublicId, 'postPublicId')}`, scoped(creatorUserId));
  }
  createPost(creatorUserId: string, body: PostInput): Promise<StackedResult<{ postPublicId: string }>> {
    return this.request('POST', '/posts', scoped(creatorUserId), {}, body, randomUUID());
  }
  updatePost(creatorUserId: string, postPublicId: string, body: Partial<PostInput>): Promise<StackedResult<Post>> {
    return this.request('PATCH', `/posts/${seg(postPublicId, 'postPublicId')}`, scoped(creatorUserId), {}, body);
  }
  deletePost(creatorUserId: string, postPublicId: string): Promise<StackedResult<void>> {
    return this.request('DELETE', `/posts/${seg(postPublicId, 'postPublicId')}`, scoped(creatorUserId));
  }

  // Mass messages.
  listMassMessages(creatorUserId: string, options: { limit?: number; offset?: number; state?: MassMessageState } = {}): Promise<StackedResult<{ massMessages: MassMessage[]; nextOffset?: number }>> {
    return this.request('GET', '/mass-messages', scoped(creatorUserId), options);
  }
  getMassMessage(creatorUserId: string, massMessageId: string): Promise<StackedResult<MassMessage>> {
    return this.request('GET', `/mass-messages/${seg(massMessageId, 'massMessageId')}`, scoped(creatorUserId));
  }
  previewMassMessage(creatorUserId: string, recipients: MassAudience): Promise<StackedResult<MassPreview>> {
    return this.request('POST', '/mass-messages/preview', scoped(creatorUserId), {}, { recipients });
  }
  createMassMessage(creatorUserId: string, body: MassMessageInput): Promise<StackedResult<MassMessage>> {
    return this.request('POST', '/mass-messages', scoped(creatorUserId), {}, body, randomUUID());
  }
  cancelMassMessage(creatorUserId: string, massMessageId: string): Promise<StackedResult<MassMessage>> {
    return this.request('POST', `/mass-messages/${seg(massMessageId, 'massMessageId')}/cancel`, scoped(creatorUserId), {}, {});
  }
  listMassRecipients(creatorUserId: string, massMessageId: string, options: { limit?: number; cursor?: string; status?: MassRecipient['status'] } = {}): Promise<StackedResult<ListMassRecipientsResponse>> {
    return this.request('GET', `/mass-messages/${seg(massMessageId, 'massMessageId')}/recipients`, scoped(creatorUserId), options);
  }

  // Paid and tracking links.
  listPaidLinks(creatorUserId: string, options: { includeInactive?: boolean; limit?: number; cursor?: string } = {}): Promise<StackedResult<{ paidLinks: PaidLink[]; nextCursor?: string }>> {
    return this.request('GET', '/paid-links', scoped(creatorUserId), options);
  }
  createPaidLink(creatorUserId: string, body: PaidLinkInput): Promise<StackedResult<PaidLink>> {
    return this.request('POST', '/paid-links', scoped(creatorUserId), {}, body, randomUUID());
  }
  updatePaidLink(creatorUserId: string, paidLinkId: string, body: Partial<PaidLinkInput> & { isActive?: boolean }): Promise<StackedResult<PaidLink>> {
    return this.request('PATCH', `/paid-links/${seg(paidLinkId, 'paidLinkId')}`, scoped(creatorUserId), {}, body);
  }
  listTrackingLinks(creatorUserId: string, options: { includeInactive?: boolean } = {}): Promise<StackedResult<{ trackingLinks: TrackingLink[] }>> {
    return this.request('GET', '/tracking-links', scoped(creatorUserId), options);
  }
  createTrackingLink(creatorUserId: string, body: { name: string; destinationUrl?: string }): Promise<StackedResult<TrackingLink>> {
    return this.request('POST', '/tracking-links', scoped(creatorUserId), {}, body, randomUUID());
  }
  deleteTrackingLink(creatorUserId: string, trackingLinkId: string): Promise<StackedResult<void>> {
    return this.request('DELETE', `/tracking-links/${seg(trackingLinkId, 'trackingLinkId')}`, scoped(creatorUserId));
  }
  trackingAnalytics(creatorUserId: string, trackingLinkId: string, window: InsightWindow = {}): Promise<StackedResult<TrackingAnalytics>> {
    return this.request('GET', `/tracking-links/${seg(trackingLinkId, 'trackingLinkId')}/analytics`, scoped(creatorUserId), window);
  }

  // Insights.
  earnings(creatorUserId: string, window: InsightWindow = {}): Promise<StackedResult<{ earnings: Earnings[] }>> {
    return this.request('GET', '/earnings', scoped(creatorUserId), window);
  }
  subscriberSummary(creatorUserId: string, window: InsightWindow = {}): Promise<StackedResult<{ summaries: SubscriberSummary[] }>> {
    return this.request('GET', '/subscribers/summary', scoped(creatorUserId), window);
  }
}
