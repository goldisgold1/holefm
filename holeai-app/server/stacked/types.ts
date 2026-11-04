/** Wire contract: Stacked External API 1.0.0-beta, recorded 2026-10-10.
 * Source: https://api.stacked.com/external-service/openapi.json
 * Independent of the V3 controller. Timestamps and money retain the spec's units.
 */
export interface Money { unitAmount: number; currency: string }
export interface Me {
  account: { type: 'creator' | 'agency'; id: string };
  apiKeyId: number;
  createdByUserId: string;
  name: string;
  keyPrefix: string;
  scopes: string[];
  createdAt: string;
  lastUsedAt?: string;
}
export interface AccessibleCreator {
  userId: string;
  username: string;
  displayName?: string;
  accessTypes: Array<'owner' | 'manager' | 'agency'>;
}
export interface MessageThumbnail { url?: string; type?: string; width?: number; height?: number }
export interface MessageFile {
  url?: string;
  name?: string;
  type?: string;
  size?: number;
  width?: number;
  height?: number;
  durationSec?: number;
  thumbnailUrl?: string;
  thumbnails?: MessageThumbnail[];
  requireAuth?: boolean;
  rawData?: string;
}
export interface MessageReaction { key: string; userIds: string[]; updatedAt?: number }
export interface Message {
  messageId: number;
  type: string;
  customType: string;
  userId: string;
  /** Epoch milliseconds. */
  createdAt: number;
  text?: string;
  data?: string;
  metadata?: Record<string, unknown>;
  updatedAt?: number;
  file?: MessageFile;
  files?: MessageFile[];
  thumbnails?: MessageThumbnail[];
  isRemoved?: boolean;
  parentMessageId?: number;
  reactions?: MessageReaction[];
  replyCount?: number;
  requireAuth?: boolean;
}
export interface ChatMember {
  userId: string;
  nickname: string;
  isOnline: boolean;
  lastSeenAt: number;
  isBlockedByCreator: boolean;
  isBlockingCreator: boolean;
  displayName?: string;
  profileUrl?: string;
  /** This is not a documented age-verification assertion. */
  verificationStatus?: string;
}
export interface ChatSummary {
  channelUrl: string;
  name: string;
  customType: string;
  unreadMessageCount: number;
  messageCount: number;
  memberUserIds: string[];
  coverUrl?: string;
  /** Epoch seconds, unlike Message.createdAt. */
  createdAt?: number;
  lastMessage?: Message;
  members?: ChatMember[];
}
export interface MembershipTierSummary { stripeProductId: string; name: string }
export interface Member {
  userId: string;
  subscriptionId: string;
  status: string;
  tier: MembershipTierSummary;
  joinedAt: string;
  cancelAtPeriodEnd: boolean;
  totalSpend: Money;
  username?: string;
  displayName?: string;
  canceledAt?: string;
  currentPeriodEnd?: string;
  lastActiveAt?: string;
  city?: string;
  countryCode?: string;
  /** Optional IANA zone; the current spec exposes this on GET /members/{userId}. */
  timezone?: string;
}
export interface MemberList {
  listId: string;
  name: string;
  memberCount: number;
  isSystem: boolean;
  createdAt?: string;
  updatedAt?: string;
}
export type MediaType = 'image' | 'video' | 'audio';
export interface LibraryAsset {
  assetPublicId: string;
  mediaType: MediaType;
  mimeType: string;
  createdAt: string;
  title?: string;
  description?: string;
  url?: string;
  thumbnailUrl?: string;
  width?: number;
  height?: number;
  fileSize?: number;
  durationSec?: number;
  bunnyVideoId?: string;
  blurhash?: string;
  batchIndex?: number;
  thumbnailWidth?: number;
  thumbnailHeight?: number;
  thumbnailMimeType?: string;
}
export interface Transaction {
  transactionId: string;
  creatorUserId: string;
  type: string;
  status: string;
  currency: string;
  paidUnitAmount: number;
  saleUnitAmount: number;
  refundedUnitAmount: number;
  netCreatorUnitAmount: number;
  platformFeeUnitAmount: number;
  agencyFeeUnitAmount: number;
  affiliateFeeUnitAmount: number;
  occurredAt: string;
  buyerUserId?: string;
  paidLinkId?: string;
  collectionPublicId?: string;
  postPublicId?: string;
  trackingLinkCode?: string;
  paymentMethod?: { type?: string; brand?: string; last4?: string };
  failureReason?: string;
}

/** The spec makes sendIdempotencyKey optional; HoleAI deliberately requires it. */
export interface SendTextRequest {
  text: string;
  sendIdempotencyKey: string;
  customType?: string;
  data?: string;
  parentMessageId?: number;
}
/** No `data` field is documented for media or PPV sends. */
export interface SendMediaRequest {
  assetPublicIds: string[];
  sendIdempotencyKey: string;
  /** Sent by Stacked as a separate text message before the media. */
  caption?: string;
  parentMessageId?: number;
}
export interface SendPpvRequest {
  assetPublicIds: string[];
  unitAmount: number;
  sendIdempotencyKey: string;
  caption?: string;
  customThumbnailAssetPublicId?: string;
  expiresAt?: number;
  recipientUserId?: string;
}
export interface SendPpvResponse {
  ppvMessagePublicId: string;
  messageId: number;
  /** Net price in minor units. */
  unitAmount: number;
  /** Buyer's marked-up price; use this for payment matching. */
  unitAmountGross: number;
  currency: string;
  provider: string;
  caption?: string;
  customThumbnailUrl?: string;
  stripePriceId?: string;
  stripeProductId?: string;
}
export interface ListChatsOptions {
  limit?: number; cursor?: string; search?: string; unreadOnly?: boolean;
  memberUserId?: string; showEmpty?: boolean;
}
export interface ListMessagesOptions {
  limit?: number;
  /** Only one of these four pagination anchors can be supplied. */
  beforeMessageId?: number;
  afterMessageId?: number;
  beforeTimestamp?: number;
  afterTimestamp?: number;
}
export interface ListMembersOptions {
  limit?: number;
  offset?: number;
  status?: 'all' | 'active' | 'expiring' | 'past_due' | 'canceled';
  tierStripeProductId?: string;
  userId?: string;
  search?: string;
  sort?: 'joined_desc' | 'joined_asc' | 'spend_desc';
}
export interface ListLibraryAssetsOptions {
  limit?: number; offset?: number; folderPublicId?: string; mediaType?: MediaType;
}
export interface ListTransactionsOptions {
  startTime?: string; endTime?: string; type?: string; includeFailed?: boolean;
  buyerUserId?: string; limit?: number; cursor?: string;
}
export interface ListCreatorsResponse { creators: AccessibleCreator[] }
export interface ListChatsResponse { chats: ChatSummary[]; nextCursor?: string }
export interface ListMessagesResponse { messages: Message[] }
export interface ListMembersResponse { members: Member[]; nextOffset?: number }
export interface ListMemberListsResponse { memberLists: MemberList[] }
export interface ListLibraryAssetsResponse { assets: LibraryAsset[]; nextOffset?: number }
export interface ListTransactionsResponse { transactions: Transaction[]; nextCursor?: string }
export interface SendMediaResponse { messages: Message[] }

export const WEBHOOK_EVENT_TYPES = [
  'asset.ready', 'message.created', 'message.updated', 'message.deleted',
  'post.updated', 'post.published', 'post.deleted', 'follower.created',
  'subscription.created', 'subscription.renewed', 'subscription.cancelled', 'subscription.expired',
  'payment.succeeded', 'payment.failed', 'payment.refunded',
  'mass_message.completed', 'mass_message.failed', 'mass_message.cancelled',
] as const;
export type WebhookEventType = typeof WEBHOOK_EVENT_TYPES[number];
export interface CreateWebhookRequest { url: string; events: WebhookEventType[] }
export interface CreateWebhookResponse {
  id: string; url: string; events: WebhookEventType[]; createdAt: string; secret: string;
}
export interface WebhookData {
  creatorUserId: string;
  channel?: { channelUrl: string; name: string; customType: string };
  message?: Message;
  sender?: { userId: string; nickname?: string; profileUrl?: string };
  transactionId?: string;
  type?: string;
  status?: string;
  currency?: string;
  paidUnitAmount?: number;
  refundedUnitAmount?: number;
  buyerUserId?: string;
  paidLinkId?: string;
  subscriptionId?: string;
  userId?: string;
  tier?: { stripeProductId: string };
  currentPeriodStart?: string;
  currentPeriodEnd?: string;
  cancelAtPeriodEnd?: boolean;
  canceledAt?: string;
  isFirstSubscription?: boolean;
  assetPublicId?: string;
  mediaType?: MediaType;
  state?: string;
  postPublicId?: string;
  updatedAt?: string;
  followEventId?: string;
  source?: 'organic' | 'subscription';
  massMessageId?: string;
  recipientCount?: number;
  sentCount?: number;
  failedCount?: number;
  scheduledAt?: string;
  /** Forward-compatible extensions, including G4 linkage if Stacked adds it. */
  [key: string]: unknown;
}
export interface WebhookEnvelope {
  id: string;
  /** Unknown future events are verified, then ignored by the mapper. */
  type: WebhookEventType | (string & {});
  createdAt: string;
  data: WebhookData;
}
export interface RequestMeta {
  status: number;
  attempts: number;
  requestId?: string;
  rateLimit: { limit?: string; remaining?: string; reset?: string };
  retryAfter?: string;
  idempotentReplayed?: boolean;
}
/** A successful send is accepted by the API, not proof of fan delivery or unlock. */
export interface StackedResult<T> { data: T; meta: RequestMeta }

export interface EventContext {
  /** Optional expected owner; prevents accidentally routing an agency event to another creator. */
  creatorUserId?: string;
  /** Peer identity must come from a known chat, not guesses about a creator webhook. */
  channelFanUserIds?: ReadonlyMap<string, string>;
  knownOutboundIds?: ReadonlySet<string | number>;
  /** Channel-keyed set/map of sends whose response or outbound IDs are not recorded yet. */
  inflight?: ReadonlySet<string> | ReadonlyMap<string, unknown>;
}
interface InternalMessage {
  eventId: string;
  creatorUserId: string;
  channelUrl: string;
  /** Normalized decimal string; reject unsafe wire integers instead of silently rounding. */
  messageId: string;
  text: string;
  atMs: number;
  hasMedia: boolean;
}
export interface FanMessageEvent extends InternalMessage { event: 'fan_message'; fanUserId: string }
export interface CreatorMessageEvent extends InternalMessage {
  event: 'creator_message'; fanUserId?: string; ours: boolean | 'pending';
}
export interface PaymentEvent {
  event: 'payment';
  eventId: string;
  creatorUserId: string;
  /** Keep lifecycle separate from purchase type so a failure/refund cannot masquerade as an unlock. */
  eventType: 'payment.succeeded' | 'payment.failed' | 'payment.refunded';
  type: string;
  buyerUserId: string;
  transactionId: string;
  paidUnitAmount: number;
  currency: string;
  status?: string;
  refundedUnitAmount?: number;
  /** Optional future linkage, not present in the recorded spec. */
  ppvMessagePublicId?: string;
  channelUrl?: string;
  atMs: number;
}
export interface SubscriptionEvent {
  event: 'subscription'; eventId: string; creatorUserId: string;
  kind: 'created' | 'renewed' | 'cancelled' | 'expired'; userId: string;
  isFirstSubscription?: boolean;
}
export interface AssetReadyEvent {
  event: 'asset_ready'; eventId: string; creatorUserId: string; assetPublicId: string;
}
export interface IgnoredEvent { event: 'ignored'; reason: string }
export type InternalEvent = FanMessageEvent | CreatorMessageEvent | PaymentEvent
  | SubscriptionEvent | AssetReadyEvent | IgnoredEvent;

export type PlannedSend =
  | { operation: 'sendText'; channelUrl: string; body: SendTextRequest }
  | { operation: 'sendMedia'; channelUrl: string; body: SendMediaRequest }
  | { operation: 'sendPpv'; channelUrl: string; body: SendPpvRequest }
  /** An AI voice note; `fallback` is sent as text when the creator has no active AI voice on Stacked. */
  | { operation: 'sendVoice'; channelUrl: string; body: SendVoiceRequest; fallback: SendTextRequest[] };
export interface SentOffer {
  offerId: string;
  creatorUserId: string;
  channelUrl: string;
  fanUserId: string;
  ppvMessagePublicId?: string;
  /** Store this from SendPpvResponse, not the policy's net price. */
  unitAmountGross: number;
  currency: string;
  sentAtMs: number;
  status: 'sent' | 'unpurchased' | 'unlocked' | 'declined';
}
export type PaymentMatch = { offerId: string; confidence: 'exact' | 'heuristic' }
  | { ambiguous: string[] } | null;

// Dashboard surface (spec re-read 2026-10-11): chats, vault, posts, mass messages, lists, memberships, links, insights.
export interface TipRequest {
  id: string; channelUrl: string; creatorUserId: string; recipientUserId: string; status: string;
  unitAmount: number; currency: string; note?: string; createdAt?: number; paidAt?: number; cancelledAt?: number;
  paymentProvider?: string; sendbirdMessageId?: string;
}
export interface SendTipRequest { unitAmount: number; sendIdempotencyKey: string; currency?: string; note?: string; recipientUserId?: string }
export interface SendVoiceRequest { text: string; sendIdempotencyKey: string; delivery?: string; parentMessageId?: number; recipientUserId?: string }
export interface SendVoiceResponse { fileUrl: string; message: Message }
export interface Follower { userId: string; followedAt: string; source: 'organic' | 'subscription'; username?: string; displayName?: string }
export interface ListFollowersResponse { followers: Follower[]; nextCursor?: string }
export interface MemberListMember { userId: string; username?: string; displayName?: string }
export interface ListMemberListMembersResponse { members: MemberListMember[]; nextOffset?: number }
export interface MemberSubscription {
  subscriptionId: string; userId: string; status: string; createdAt: string; updatedAt: string; isResubscription: boolean;
  cancelAtPeriodEnd: boolean; canceledAt?: string; currentPeriodStart?: string; currentPeriodEnd?: string; trialStart?: string; trialEnd?: string;
  tier: MembershipTierSummary; price: { unitAmount?: number; currency?: string; interval?: string; [key: string]: unknown };
}
export interface ListMemberSubscriptionsResponse { subscriptions: MemberSubscription[]; nextOffset?: number }
export interface TierPrice { stripePriceId: string; unitAmount: number; currency: string; interval: 'month' | 'year'; isActive: boolean; trialPeriodDays?: number }
export interface MembershipTier { stripeProductId: string; name: string; description?: string; isActive: boolean; benefits: { text: string; icon?: string }[]; prices: TierPrice[] }
export interface MembershipTierInput { name?: string; description?: string; unitAmount?: number; currency?: string; trialPeriodDays?: number; benefits?: { text: string; icon?: string }[] }
export interface MembershipPromotion {
  promotionId: string; discountPercent: number; status: 'upcoming' | 'active' | 'ended' | 'canceled'; redeemedCount: number; createdAt: string;
  startsAt?: string; endsAt?: string; stoppedAt?: string; maxRedemptions?: number; tiers: MembershipTierSummary[];
}
export interface MembershipPromotionInput { discountPercent: number; tierStripeProductIds: string[]; startsAt?: string; endsAt?: string; maxRedemptions?: number }
export interface LibraryAssetState { asset: LibraryAsset; state: 'uploading' | 'processing' | 'ready' }
export interface UploadFileSpec { mimeType: string; fileSize: number; width?: number; height?: number; durationSec?: number; thumbnailMimeType?: string; thumbnailFileSize?: number }
export interface MultipartTarget { bucket: string; key: string; uploadId: string; partCount: number; partSize: number; urls: string[] }
export interface UploadTarget {
  assetPublicId: string; mediaType: MediaType; fileUpload?: MultipartTarget; thumbnailUpload?: MultipartTarget;
  bunnyUpload?: { libraryId: string; tusSignature: string; uploadExpiration: number; videoId: string };
}
export interface CompleteUpload { bucket: string; key: string; uploadId: string; etags: string[] }
export type MassMessageState = 'scheduled' | 'queued' | 'sending' | 'completed' | 'failed' | 'canceled' | 'reverted';
export interface MassAudience { memberListIds?: string[]; tierStripeProductIds?: string[]; userIds?: string[]; excludeMemberListIds?: string[]; excludeUserIds?: string[] }
export interface MassMessageInput {
  recipients: MassAudience; text?: string; assetPublicIds?: string[]; audioAssetPublicId?: string;
  ppv?: { assetPublicIds: string[]; unitAmount: number; caption?: string }; scheduledAt?: string;
}
export interface MassMessage extends MassMessageInput {
  massMessageId: string; state: MassMessageState; assetPublicIds: string[]; createdAt: string; updatedAt: string;
  recipientCount?: number; sentCount?: number; failedCount?: number; purchaseCount?: number;
  startedAt?: string; completedAt?: string; canceledAt?: string; errorSummary?: string;
}
export interface MassPreview { asOf: string; canSend: boolean; recipientCount: number; selectedCount: number; excludedCount: number; maxRecipients: number }
export interface MassRecipient { userId: string; status: 'queued' | 'sending' | 'sent' | 'failed'; messageIds: string[]; channelId?: string; sentAt?: string; failureCategory?: string }
export interface ListMassRecipientsResponse { asOf: string; state: MassMessageState; recipients: MassRecipient[]; nextCursor?: string }
export interface PostAsset { assetPublicId: string; mediaType: MediaType; mimeType: string; ready: boolean; sortIndex: number; url?: string; thumbnailUrl?: string }
export interface Post {
  postPublicId: string; title: string; state: 'published' | 'scheduled' | 'processing'; createdAt: string; updatedAt: string;
  description?: string; isExclusive: boolean; commentsDisabled: boolean; tierStripeProductIds: string[]; assets: PostAsset[];
  price?: { unitAmount: number; currency: string }; publishedAt?: string; scheduledAt?: string; pinnedAt?: string;
  likeCount?: number; commentCount?: number; viewCount?: number; language?: string;
}
export interface PostInput {
  assetPublicIds: string[]; title?: string; description?: string; unitAmount?: number; tierStripeProductIds?: string[];
  scheduledAt?: string; commentsDisabled?: boolean; language?: string;
}
export interface PaidLink {
  paidLinkId: string; name: string; url: string; isActive: boolean; assetPublicIds: string[]; unitAmount: number; unitAmountGross: number;
  currency: string; createdAt: string; updatedAt: string; caption?: string; expiresAt?: string; accessExpiresAt?: string; customThumbnailAssetPublicId?: string;
}
export interface PaidLinkInput { name: string; assetPublicIds: string[]; unitAmount: number; caption?: string; expiresAt?: string; accessExpiresAt?: string; customThumbnailAssetPublicId?: string }
export interface TrackingLink { trackingLinkId: string; name: string; code: string; url: string; destinationUrl: string; isActive: boolean; createdAt: string; updatedAt: string }
export interface TrackingAnalytics {
  trackingLinkId: string; windowStart: string; windowEnd: string; clicks: number; uniqueVisitors: number; signups: number;
  subscriptions: number; purchases: number; netUnitAmount: number; currency: string;
  series: { bucketStart: string; clicks: number; uniqueVisitors: number; signups: number; subscriptions: number; purchases: number; netUnitAmount: number }[];
}
export interface Earnings {
  creatorUserId: string; currency: string; grossUnitAmount: number; netUnitAmount: number; windowStart: string; windowEnd: string;
  series: { bucketStart: string; grossUnitAmount: number; netUnitAmount: number }[];
}
export interface SubscriberSummary {
  creatorUserId: string; activeSubscribers: number; newSubscribers: number; canceledSubscribers: number; resubscribers: number; windowStart: string; windowEnd: string;
  series: { bucketStart: string; newSubscribers: number; canceledSubscribers: number; resubscribers: number; totalSubscribers: number }[];
}
export interface Webhook { id: string; url: string; events: WebhookEventType[]; createdAt: string }
export interface InsightWindow { startTime?: string; endTime?: string }
