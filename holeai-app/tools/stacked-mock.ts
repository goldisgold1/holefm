// In-memory Stacked External API (the endpoints HoleAI uses), for tests and for a QA server that must never reach
// real fans. `createStackedMock().fetch` plugs into StackedClient; `listen(port)` serves it over HTTP for a QA
// instance (STACKED_BASE_URL=http://127.0.0.1:<port>). Control routes under /__mock/ add fan messages and purchases.
import {createServer} from 'node:http';
import {randomUUID} from 'node:crypto';

type Any = any;
const day = 86400_000;
const svg = (label: string, a: string, b: string) => `data:image/svg+xml;utf8,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="320" height="400"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="320" height="400" fill="url(#g)"/><text x="160" y="210" font-family="Arial" font-size="28" fill="#fff" text-anchor="middle">${label}</text></svg>`)}`;

export interface MockOptions { token?: string; now?: () => number; seed?: boolean; grossMarkup?: number }
export function createStackedMock(options: MockOptions = {}) {
  const token = options.token ?? 'mock-key', now = options.now ?? Date.now, markup = options.grossMarkup ?? 1.2;
  const iso = (ms: number) => new Date(ms).toISOString();
  let nextMessageId = 1000;
  const state: Any = {
    creator: { userId: 'cr_luna', username: 'lunastacked', displayName: 'Luna (Stacked)' },
    fans: [], chats: [], assets: [], lists: [], posts: [], mass: [], paidLinks: [], trackingLinks: [], tiers: [], promotions: [],
    transactions: [], followers: [], webhooks: [], ppvs: new Map<string, Any>(), tips: [], idem: new Map<string, Any>(), calls: [] as string[],
  };
  const creatorId = () => state.creator.userId;
  function message(channelUrl: string, userId: string, patch: Any = {}) {
    const m = { messageId: ++nextMessageId, type: 'MESG', customType: '', userId, createdAt: now(), text: '', ...patch };
    const chat = state.chats.find((c: Any) => c.channelUrl === channelUrl); chat.messages.push(m);
    if (userId && userId !== creatorId()) chat.unread++;
    return m;
  }
  function seed() {
    const t = now();
    state.tiers.push({ stripeProductId: 'prod_monthly', name: 'Monthly', description: 'Everything on my page', isActive: true, benefits: [{ text: 'Daily posts' }], prices: [{ stripePriceId: 'price_m', unitAmount: 999, currency: 'usd', interval: 'month', isActive: true }] });
    const tier = { stripeProductId: 'prod_monthly', name: 'Monthly' };
    for (const [i, [userId, username, displayName]] of [['fan_josh', 'joshm', 'Josh'], ['fan_mike', 'mikeyb', 'Mike'], ['fan_alex', 'alexr', 'Alex']].entries()) {
      state.fans.push({ userId, username, displayName, status: 'active', subscriptionId: `sub_${userId}`, tier, joinedAt: iso(t - (5 + i * 20) * day), cancelAtPeriodEnd: false, totalSpend: { unitAmount: 999 * (i + 1), currency: 'usd' }, timezone: 'America/New_York', lastActiveAt: iso(t - i * 3600_000), currentPeriodEnd: iso(t + 20 * day) });
      state.followers.push({ userId, username, displayName, followedAt: iso(t - (6 + i * 20) * day), source: 'subscription' });
      const channelUrl = `dm_${userId}`;
      state.chats.push({ channelUrl, fanUserId: userId, createdAt: Math.floor((t - 5 * day) / 1000), unread: 0, messages: [] });
      // Real Stacked chats open with a Sendbird admin event that has no sender.
      message(channelUrl, '', { type: 'ADMM', customType: 'SENDBIRD:AUTO_EVENT_MESSAGE', text: `${displayName} joined the chat`, data: JSON.stringify({ type: 'USER_JOIN', users: [{ userId }] }), createdAt: t - 5 * day });
      for (let k = 0; k <= i; k++) state.transactions.push({ transactionId: `tx_sub_${userId}_${k}`, creatorUserId: creatorId(), type: 'membership', status: 'succeeded', currency: 'usd', paidUnitAmount: 999, saleUnitAmount: 999, refundedUnitAmount: 0, netCreatorUnitAmount: 799, platformFeeUnitAmount: 200, agencyFeeUnitAmount: 0, affiliateFeeUnitAmount: 0, occurredAt: iso(t - (k * 30 + i) * day), buyerUserId: userId });
    }
    message('dm_fan_josh', 'fan_josh', { text: 'hey luna 😍 just subscribed', createdAt: t - 2 * 3600_000 });
    message('dm_fan_mike', creatorId(), { text: 'hiii mike, how was your day?', createdAt: t - 26 * 3600_000 });
    message('dm_fan_mike', 'fan_mike', { text: 'long day babe, better now', createdAt: t - 25 * 3600_000 });
    const palette = [['#ec4899', '#8b5cf6'], ['#f59e0b', '#ef4444'], ['#06b6d4', '#3b82f6'], ['#22c55e', '#0ea5e9']];
    const items = [['Morning selfie', 'image'], ['Mirror set', 'image'], ['Beach tease', 'video'], ['Lingerie try-on', 'video'], ['Shower clip', 'video'], ['Bed pics', 'image'], ['Voice note', 'audio'], ['Gym set', 'image']];
    items.forEach(([title, mediaType], i) => {
      const [a, b] = palette[i % palette.length], thumb = svg(title, a, b);
      state.assets.push({ assetPublicId: `ast_${i + 1}`, mediaType, mimeType: mediaType === 'image' ? 'image/jpeg' : mediaType === 'video' ? 'video/mp4' : 'audio/mpeg', createdAt: iso(t - (i + 1) * day), title, url: thumb, thumbnailUrl: mediaType === 'audio' ? undefined : thumb, width: 1080, height: 1350, fileSize: 1_000_000 + i * 50_000, ...(mediaType !== 'image' ? { durationSec: 20 + i * 7 } : {}) });
    });
    state.lists.push({ listId: 'lst_all', name: 'All subscribers', isSystem: true, userIds: state.fans.map((f: Any) => f.userId), createdAt: iso(t - 60 * day) });
    state.lists.push({ listId: 'lst_whales', name: 'Whales', isSystem: false, userIds: ['fan_alex'], createdAt: iso(t - 10 * day) });
    state.posts.push({ postPublicId: 'pst_1', title: 'New set 💕', description: 'Mirror set is up', state: 'published', createdAt: iso(t - 2 * day), updatedAt: iso(t - 2 * day), publishedAt: iso(t - 2 * day), isExclusive: true, commentsDisabled: false, tierStripeProductIds: ['prod_monthly'], assets: [{ assetPublicId: 'ast_2', mediaType: 'image', mimeType: 'image/jpeg', ready: true, sortIndex: 0, thumbnailUrl: state.assets[1].thumbnailUrl }], likeCount: 14, commentCount: 3, viewCount: 120 });
    state.mass.push({ massMessageId: 'mm_1', state: 'completed', text: 'Good morning babes ☀️', assetPublicIds: ['ast_1'], recipients: { memberListIds: ['lst_all'] }, createdAt: iso(t - 3 * day), updatedAt: iso(t - 3 * day), completedAt: iso(t - 3 * day), recipientCount: 3, sentCount: 3, failedCount: 0, purchaseCount: 0 });
    state.mass.push({ massMessageId: 'mm_2', state: 'scheduled', text: 'Friday surprise 😈', assetPublicIds: [], ppv: { assetPublicIds: ['ast_4'], unitAmount: 1500, caption: 'only for u' }, recipients: { memberListIds: ['lst_whales'] }, scheduledAt: iso(t + 2 * day), createdAt: iso(t - 3600_000), updatedAt: iso(t - 3600_000) });
    state.paidLinks.push({ paidLinkId: 'pl_1', name: 'Beach tease', url: 'https://stacked.example/l/pl_1', isActive: true, assetPublicIds: ['ast_3'], unitAmount: 1200, unitAmountGross: Math.round(1200 * markup), currency: 'usd', createdAt: iso(t - 4 * day), updatedAt: iso(t - 4 * day) });
    state.trackingLinks.push({ trackingLinkId: 'tl_1', name: 'Instagram bio', code: 'igbio', url: 'https://stacked.example/t/igbio', destinationUrl: 'https://stacked.example/lunastacked', isActive: true, createdAt: iso(t - 9 * day), updatedAt: iso(t - 9 * day) });
  }
  if (options.seed !== false) seed();

  const err = (status: number, error: string) => ({ status, body: { error } });
  const ok = (body: Any, status = 200) => ({ status, body });
  const chatOf = (channelUrl: string) => state.chats.find((c: Any) => c.channelUrl === channelUrl);
  const fanOf = (userId: string) => state.fans.find((f: Any) => f.userId === userId);
  function chatSummary(c: Any) {
    const fan = fanOf(c.fanUserId);
    return { channelUrl: c.channelUrl, name: fan?.displayName ?? c.fanUserId, customType: 'direct', unreadMessageCount: c.unread, messageCount: c.messages.length,
      memberUserIds: [creatorId(), c.fanUserId], createdAt: c.createdAt, lastMessage: c.messages.at(-1),
      members: [{ userId: c.fanUserId, nickname: fan?.username ?? c.fanUserId, displayName: fan?.displayName, isOnline: false, lastSeenAt: now() - 600_000, isBlockedByCreator: false, isBlockingCreator: false }] };
  }
  const listView = (l: Any) => ({ listId: l.listId, name: l.name, isSystem: l.isSystem, memberCount: l.userIds.length, createdAt: l.createdAt, updatedAt: l.updatedAt ?? l.createdAt });
  const page = (items: Any[], q: URLSearchParams, key: string, max = 100) => {
    const limit = Math.min(Number(q.get('limit') ?? 50), max), offset = Number(q.get('offset') ?? 0), slice = items.slice(offset, offset + limit);
    return { [key]: slice, ...(offset + limit < items.length ? { nextOffset: offset + limit } : {}) };
  };
  function audience(r: Any) {
    let ids = new Set<string>([...(r.userIds ?? [])]);
    for (const id of r.memberListIds ?? []) for (const u of state.lists.find((l: Any) => l.listId === id)?.userIds ?? []) ids.add(u);
    for (const t of r.tierStripeProductIds ?? []) for (const f of state.fans.filter((f: Any) => f.tier.stripeProductId === t)) ids.add(f.userId);
    const selected = ids.size;
    for (const id of r.excludeMemberListIds ?? []) for (const u of state.lists.find((l: Any) => l.listId === id)?.userIds ?? []) ids.delete(u);
    for (const u of r.excludeUserIds ?? []) ids.delete(u);
    return { ids: [...ids], selected };
  }

  function route(method: string, path: string, q: URLSearchParams, body: Any): { status: number; body?: Any } {
    const parts = path.split('/').filter(Boolean).map(decodeURIComponent), [a, b, c, d, e] = parts;
    const needsCreator = !['me', 'creators', 'webhooks'].includes(a);
    if (needsCreator && q.get('creatorUserId') !== creatorId()) return err(403, 'creatorUserId is not accessible with this key');
    if (method === 'GET' && a === 'me') return ok({ account: { type: 'creator', id: creatorId() }, apiKeyId: 1, createdByUserId: creatorId(), name: 'HoleAI mock', keyPrefix: 'mock', scopes: ['chat:read', 'chat:write', 'insights:read', 'mass_messages:read', 'mass_messages:write', 'media:send', 'members:read', 'members:write', 'posts:read', 'posts:write', 'ppv:send', 'tracking_links:manage', 'webhooks:manage'], createdAt: iso(now() - 30 * day) });
    if (method === 'GET' && a === 'creators') return ok({ creators: [{ ...state.creator, accessTypes: ['owner'] }] });
    if (a === 'chats') {
      if (!b) {
        if (method === 'POST') { let chat = state.chats.find((x: Any) => x.fanUserId === body.recipientUserId); if (!fanOf(body.recipientUserId)) return err(404, 'Recipient is not a member'); if (!chat) { chat = { channelUrl: `dm_${body.recipientUserId}`, fanUserId: body.recipientUserId, createdAt: Math.floor(now() / 1000), unread: 0, messages: [] }; state.chats.push(chat); } return ok(chatSummary(chat)); }
        let chats = [...state.chats].sort((x: Any, y: Any) => (y.messages.at(-1)?.createdAt ?? 0) - (x.messages.at(-1)?.createdAt ?? 0));
        if (q.get('unreadOnly') === 'true') chats = chats.filter((x: Any) => x.unread);
        if (q.get('showEmpty') !== 'true') chats = chats.filter((x: Any) => x.messages.length);
        const s = q.get('search')?.toLowerCase(); if (s) chats = chats.filter((x: Any) => `${fanOf(x.fanUserId)?.displayName} ${fanOf(x.fanUserId)?.username}`.toLowerCase().includes(s));
        if (q.get('memberUserId')) chats = chats.filter((x: Any) => x.fanUserId === q.get('memberUserId'));
        return ok({ chats: chats.slice(0, Number(q.get('limit') ?? 50)).map(chatSummary) });
      }
      const chat = chatOf(b); if (!chat) return err(404, 'Chat not found');
      if (!c && method === 'GET') return ok(chatSummary(chat));
      if (c === 'read' && method === 'POST') { chat.unread = 0; return { status: 204 }; }
      if (c === 'messages') {
        if (!d && method === 'GET') {
          let list = chat.messages.filter((m: Any) => !m.isRemoved);
          const after = Number(q.get('afterMessageId') ?? 0), before = Number(q.get('beforeMessageId') ?? 0);
          if (after) list = list.filter((m: Any) => m.messageId > after);
          if (before) list = list.filter((m: Any) => m.messageId < before);
          return ok({ messages: list.slice(after ? 0 : -Number(q.get('limit') ?? 50)).slice(0, Number(q.get('limit') ?? 50)) });
        }
        if (method === 'POST') {
          const key = body?.sendIdempotencyKey, prior = key && state.idem.get(`${b}:${d ?? 'text'}:${key}`);
          if (prior) return { ...prior, replayed: true } as Any;
          let result: Any;
          if (!d) { if (!body.text?.trim()) return err(400, 'text is required'); result = ok(message(b, creatorId(), { text: body.text, ...(body.data ? { data: body.data } : {}) })); }
          else if (d === 'media') {
            if (!body.assetPublicIds?.length) return err(400, 'assetPublicIds is required');
            const sent = []; if (body.caption) sent.push(message(b, creatorId(), { text: body.caption }));
            for (const id of body.assetPublicIds) { const x = state.assets.find((y: Any) => y.assetPublicId === id); sent.push(message(b, creatorId(), { type: 'FILE', customType: x?.mediaType === 'video' ? 'VIDEO' : 'IMAGE', file: { url: x?.url, thumbnailUrl: x?.thumbnailUrl, type: x?.mimeType } })); }
            result = ok({ messages: sent });
          } else if (d === 'ppv') {
            if (!body.assetPublicIds?.length || !(body.unitAmount >= 100)) return err(400, 'assetPublicIds and unitAmount >= 100 are required');
            if (body.assetPublicIds.some((id: string) => !state.assets.some((x: Any) => x.assetPublicId === id))) return err(404, 'Unknown asset');
            const gross = Math.round(body.unitAmount * markup), items = body.assetPublicIds.map((id: string) => { const x = state.assets.find((y: Any) => y.assetPublicId === id); return { mediaType: x?.mediaType, blurredThumbnailUrl: x?.thumbnailUrl, width: 1080, height: 1350 }; });
            const m = message(b, creatorId(), { customType: 'PPV_IMAGE', text: body.caption ?? '' }), ppvMessagePublicId = `ppv_${m.messageId}`;
            m.data = JSON.stringify({ type: 'ppv', caption: body.caption ?? '', mediaItems: items, ppvMessagePublicId, preview: { width: 1080, height: 1350 }, price: { currency: 'usd', display: `$${(gross / 100).toFixed(2)}`, unitAmount: body.unitAmount, unitAmountGross: gross }, provider: 'stripe' });
            state.ppvs.set(ppvMessagePublicId, { channelUrl: b, fanUserId: chat.fanUserId, unitAmount: body.unitAmount, unitAmountGross: Math.round(body.unitAmount * markup), assetPublicIds: body.assetPublicIds, messageId: m.messageId, paid: false });
            result = ok({ ppvMessagePublicId, messageId: m.messageId, unitAmount: body.unitAmount, unitAmountGross: Math.round(body.unitAmount * markup), currency: 'usd', provider: 'stripe', caption: body.caption });
          } else if (d === 'tip-request') {
            if (!(body.unitAmount >= 1)) return err(400, 'unitAmount is required');
            const m = message(b, creatorId(), { customType: 'PAYMENT_REQUEST', text: body.note ?? 'Tip request', data: JSON.stringify({ currency: body.currency ?? 'usd', payment_request_id: `tip_${nextMessageId + 1}`, status: 'pending', unit_amount: body.unitAmount }) }), tip = { id: `tip_${m.messageId}`, channelUrl: b, creatorUserId: creatorId(), recipientUserId: chat.fanUserId, status: 'pending', unitAmount: body.unitAmount, currency: body.currency ?? 'usd', note: body.note, createdAt: now() };
            state.tips.push(tip); result = ok({ paymentRequest: tip });
          } else if (d === 'voice') {
            if (state.voiceEnabled === false) return err(400, 'The creator has no active AI voice');
            if (!body.text?.trim()) return err(400, 'text is required');
            const m = message(b, creatorId(), { type: 'FILE', customType: 'AUDIO', text: body.text, file: { url: 'https://stacked.example/voice.mp3', type: 'audio/mpeg', durationSec: Math.max(2, Math.round(body.text.length / 14)) } });
            result = ok({ fileUrl: 'https://stacked.example/voice.mp3', message: m });
          }
          else return err(404, 'Unknown send');
          if (key) state.idem.set(`${b}:${d ?? 'text'}:${key}`, result);
          return result;
        }
        const m = chat.messages.find((x: Any) => x.messageId === Number(d)); if (!m) return err(404, 'Message not found');
        if (!e && method === 'GET') return ok(m);
        if (!e && method === 'PATCH') { m.text = body.text; m.updatedAt = now(); return ok(m); }
        if (!e && method === 'DELETE') { m.isRemoved = true; return { status: 204 }; }
      }
    }
    if (a === 'members') {
      if (!b) { let fans = [...state.fans]; const s = q.get('search')?.toLowerCase(); if (s) fans = fans.filter((f: Any) => `${f.displayName} ${f.username}`.toLowerCase().includes(s)); const st = q.get('status'); if (st && st !== 'all') fans = fans.filter((f: Any) => f.status === st); if (q.get('sort') === 'spend_desc') fans.sort((x: Any, y: Any) => y.totalSpend.unitAmount - x.totalSpend.unitAmount); return ok(page(fans, q, 'members')); }
      const fan = fanOf(b); if (!fan) return err(404, 'Member not found');
      if (!c) return ok(fan);
      if (c === 'subscriptions') return ok({ subscriptions: [{ subscriptionId: fan.subscriptionId, userId: fan.userId, status: fan.status, createdAt: fan.joinedAt, updatedAt: fan.joinedAt, isResubscription: false, cancelAtPeriodEnd: false, currentPeriodEnd: fan.currentPeriodEnd, tier: fan.tier, price: { unitAmount: 999, currency: 'usd', interval: 'month' } }] });
    }
    if (method === 'GET' && a === 'followers') return ok({ followers: state.followers });
    if (a === 'member-lists') {
      if (!b && method === 'GET') return ok({ memberLists: state.lists.filter((l: Any) => q.get('includeSystemLists') === 'true' || !l.isSystem).map(listView) });
      if (!b && method === 'POST') { if (!body.name?.trim()) return err(400, 'name is required'); const l = { listId: `lst_${randomUUID().slice(0, 8)}`, name: body.name, isSystem: false, userIds: body.userIds ?? [], createdAt: iso(now()) }; state.lists.push(l); return ok(listView(l), 201); }
      const list = state.lists.find((l: Any) => l.listId === b); if (!list) return err(404, 'List not found');
      if (!c && method === 'GET') return ok(listView(list));
      if (list.isSystem && method !== 'GET') return err(409, 'System lists cannot be changed');
      if (!c && method === 'PATCH') { list.name = body.name; list.updatedAt = iso(now()); return ok(listView(list)); }
      if (!c && method === 'DELETE') { state.lists.splice(state.lists.indexOf(list), 1); return { status: 204 }; }
      if (c === 'members' && method === 'GET') return ok(page(list.userIds.map((u: string) => { const f = fanOf(u); return { userId: u, username: f?.username, displayName: f?.displayName }; }), q, 'members'));
      if (c === 'members' && method === 'POST') { const remove = d === 'remove'; for (const u of body.userIds ?? []) { const i = list.userIds.indexOf(u); if (remove && i >= 0) list.userIds.splice(i, 1); if (!remove && i < 0) list.userIds.push(u); } return ok(listView(list)); }
    }
    if (a === 'membership-tiers') {
      if (!b && method === 'GET') return ok({ tiers: state.tiers.filter((t: Any) => t.isActive || q.get('includeInactive') === 'true') });
      if (!b && method === 'POST') { const t = { stripeProductId: `prod_${randomUUID().slice(0, 8)}`, name: body.name, description: body.description, isActive: true, benefits: body.benefits ?? [], prices: [{ stripePriceId: `price_${randomUUID().slice(0, 8)}`, unitAmount: body.unitAmount, currency: body.currency ?? 'usd', interval: 'month', isActive: true, trialPeriodDays: body.trialPeriodDays }] }; state.tiers.push(t); return ok(t, 201); }
      const tier = state.tiers.find((t: Any) => t.stripeProductId === b); if (!tier) return err(404, 'Tier not found');
      if (method === 'PATCH') { Object.assign(tier, { ...body, unitAmount: undefined }); if (body.unitAmount) tier.prices[0].unitAmount = body.unitAmount; return ok(tier); }
      if (method === 'DELETE') { tier.isActive = false; return { status: 204 }; }
    }
    if (a === 'membership-promotions') {
      if (!b && method === 'GET') return ok({ promotions: state.promotions });
      if (!b && method === 'POST') { const p = { promotionId: `promo_${randomUUID().slice(0, 8)}`, discountPercent: body.discountPercent, status: 'active', redeemedCount: 0, createdAt: iso(now()), startsAt: body.startsAt, endsAt: body.endsAt, maxRedemptions: body.maxRedemptions, tiers: state.tiers.filter((t: Any) => body.tierStripeProductIds.includes(t.stripeProductId)).map((t: Any) => ({ stripeProductId: t.stripeProductId, name: t.name })) }; state.promotions.push(p); return ok(p, 201); }
      const p = state.promotions.find((x: Any) => x.promotionId === b); if (!p) return err(404, 'Promotion not found');
      if (method === 'DELETE') { p.status = 'canceled'; p.stoppedAt = iso(now()); return { status: 204 }; }
    }
    if (a === 'library' && b === 'assets') {
      if (!c && method === 'GET') { const t = q.get('mediaType'); return ok(page(state.assets.filter((x: Any) => !x.deleted && (!t || x.mediaType === t)), q, 'assets')); }
      if (c === 'uploads' && !d && method === 'POST') return ok({ assets: body.files.map((f: Any) => { const mediaType = f.mimeType.startsWith('video/') ? 'video' : f.mimeType.startsWith('audio/') ? 'audio' : 'image', id = `ast_up_${randomUUID().slice(0, 8)}`; state.assets.unshift({ assetPublicId: id, mediaType, mimeType: f.mimeType, createdAt: iso(now()), fileSize: f.fileSize, title: 'Upload', pending: true }); return mediaType === 'video' ? { assetPublicId: id, mediaType, bunnyUpload: { libraryId: 'lib', tusSignature: 'sig', uploadExpiration: Math.floor(now() / 1000) + 3600, videoId: id } } : { assetPublicId: id, mediaType, fileUpload: { bucket: 'mock', key: id, uploadId: `up_${id}`, partCount: 1, partSize: f.fileSize, urls: [`mock://upload/${id}`] } }; }) });
      if (c === 'uploads' && d === 'complete' && method === 'POST') { for (const u of body.uploads) { const x = state.assets.find((y: Any) => y.assetPublicId === u.key); if (x) delete x.pending; } return { status: 204 }; }
      const asset = state.assets.find((x: Any) => x.assetPublicId === c && !x.deleted); if (!asset) return err(404, 'Asset not found');
      if (method === 'GET') return ok({ asset, state: asset.pending ? 'uploading' : 'ready' });
      if (method === 'DELETE') { asset.deleted = true; return { status: 204 }; }
    }
    if (a === 'posts') {
      if (!b && method === 'GET') return ok(page(state.posts.filter((p: Any) => !q.get('state') || p.state === q.get('state')), q, 'posts'));
      if (!b && method === 'POST') { if (!body.assetPublicIds?.length && !body.description) return err(400, 'A post needs media or text'); const p = { postPublicId: `pst_${randomUUID().slice(0, 8)}`, title: body.title ?? '', description: body.description, state: body.scheduledAt ? 'scheduled' : 'published', createdAt: iso(now()), updatedAt: iso(now()), publishedAt: body.scheduledAt ? undefined : iso(now()), scheduledAt: body.scheduledAt, isExclusive: !!body.tierStripeProductIds?.length, commentsDisabled: !!body.commentsDisabled, tierStripeProductIds: body.tierStripeProductIds ?? [], price: body.unitAmount ? { unitAmount: body.unitAmount, currency: 'usd' } : undefined, assets: (body.assetPublicIds ?? []).map((id: string, i: number) => { const x = state.assets.find((y: Any) => y.assetPublicId === id); return { assetPublicId: id, mediaType: x?.mediaType ?? 'image', mimeType: x?.mimeType ?? 'image/jpeg', ready: true, sortIndex: i, thumbnailUrl: x?.thumbnailUrl }; }), likeCount: 0, commentCount: 0, viewCount: 0 }; state.posts.unshift(p); return ok({ postPublicId: p.postPublicId }, 201); }
      const post = state.posts.find((p: Any) => p.postPublicId === b); if (!post) return err(404, 'Post not found');
      if (method === 'GET') return ok(post);
      if (method === 'PATCH') { Object.assign(post, body, { updatedAt: iso(now()) }); return ok(post); }
      if (method === 'DELETE') { state.posts.splice(state.posts.indexOf(post), 1); return { status: 204 }; }
    }
    if (a === 'mass-messages') {
      if (!b && method === 'GET') return ok(page(state.mass.filter((m: Any) => !q.get('state') || m.state === q.get('state')), q, 'massMessages'));
      if (b === 'preview' && method === 'POST') { const { ids, selected } = audience(body.recipients ?? {}); return ok({ asOf: iso(now()), canSend: ids.length > 0, recipientCount: ids.length, selectedCount: selected, excludedCount: selected - ids.length, maxRecipients: 50000 }); }
      if (!b && method === 'POST') {
        const { ids } = audience(body.recipients ?? {}); if (!ids.length) return err(400, 'The audience is empty');
        if (!body.text && !body.assetPublicIds?.length && !body.ppv) return err(400, 'A mass message needs text, media or a PPV');
        const m = { massMessageId: `mm_${randomUUID().slice(0, 8)}`, ...body, assetPublicIds: body.assetPublicIds ?? [], createdAt: iso(now()), updatedAt: iso(now()), state: body.scheduledAt ? 'scheduled' : 'completed', recipientCount: ids.length, sentCount: body.scheduledAt ? 0 : ids.length, failedCount: 0, purchaseCount: 0, recipientIds: ids };
        if (!body.scheduledAt) { m.startedAt = m.createdAt; m.completedAt = iso(now()); for (const u of ids) { let chat = state.chats.find((x: Any) => x.fanUserId === u); if (!chat) { chat = { channelUrl: `dm_${u}`, fanUserId: u, createdAt: Math.floor(now() / 1000), unread: 0, messages: [] }; state.chats.push(chat); } const sent = message(chat.channelUrl, creatorId(), { text: body.text ?? body.ppv?.caption ?? '', customType: body.ppv ? 'PPV_IMAGE' : '' }); if (body.ppv) { const gross = Math.round(body.ppv.unitAmount * markup), ppvMessagePublicId = `ppv_${sent.messageId}`; sent.data = JSON.stringify({ type: 'ppv', caption: body.ppv.caption ?? '', mediaItems: body.ppv.assetPublicIds.map((id: string) => { const x = state.assets.find((y: Any) => y.assetPublicId === id); return { mediaType: x?.mediaType, blurredThumbnailUrl: x?.thumbnailUrl }; }), ppvMessagePublicId, price: { currency: 'usd', display: `$${(gross / 100).toFixed(2)}`, unitAmount: body.ppv.unitAmount, unitAmountGross: gross } }); state.ppvs.set(ppvMessagePublicId, { channelUrl: chat.channelUrl, fanUserId: u, unitAmount: body.ppv.unitAmount, unitAmountGross: gross, assetPublicIds: body.ppv.assetPublicIds, messageId: sent.messageId, paid: false }); } } }
        state.mass.unshift(m); const { recipientIds, ...view } = m; return ok(view, 201);
      }
      const m = state.mass.find((x: Any) => x.massMessageId === b); if (!m) return err(404, 'Mass message not found');
      if (!c && method === 'GET') { const { recipientIds, ...view } = m; return ok(view); }
      if (c === 'cancel' && method === 'POST') { if (m.state !== 'scheduled') return err(409, 'Only scheduled mass messages can be canceled'); m.state = 'canceled'; m.canceledAt = iso(now()); const { recipientIds, ...view } = m; return ok(view); }
      if (c === 'recipients' && method === 'GET') return ok({ asOf: iso(now()), state: m.state, recipients: (m.recipientIds ?? []).map((u: string) => ({ userId: u, status: m.state === 'completed' ? 'sent' : 'queued', messageIds: [], sentAt: m.completedAt })) });
    }
    if (a === 'paid-links') {
      if (!b && method === 'GET') return ok({ paidLinks: state.paidLinks.filter((l: Any) => l.isActive || q.get('includeInactive') === 'true') });
      if (!b && method === 'POST') { const l = { paidLinkId: `pl_${randomUUID().slice(0, 8)}`, ...body, url: '', isActive: true, unitAmountGross: Math.round(body.unitAmount * markup), currency: 'usd', createdAt: iso(now()), updatedAt: iso(now()) }; l.url = `https://stacked.example/l/${l.paidLinkId}`; state.paidLinks.unshift(l); return ok(l, 201); }
      const l = state.paidLinks.find((x: Any) => x.paidLinkId === b); if (!l) return err(404, 'Paid link not found');
      if (method === 'GET') return ok(l);
      if (method === 'PATCH') { Object.assign(l, body, { updatedAt: iso(now()) }); if (body.unitAmount) l.unitAmountGross = Math.round(body.unitAmount * markup); return ok(l); }
    }
    if (a === 'tracking-links') {
      if (!b && method === 'GET') return ok({ trackingLinks: state.trackingLinks.filter((l: Any) => l.isActive || q.get('includeInactive') === 'true') });
      if (!b && method === 'POST') { const code = randomUUID().slice(0, 6), l = { trackingLinkId: `tl_${code}`, name: body.name, code, url: `https://stacked.example/t/${code}`, destinationUrl: body.destinationUrl ?? `https://stacked.example/${state.creator.username}`, isActive: true, createdAt: iso(now()), updatedAt: iso(now()) }; state.trackingLinks.unshift(l); return ok(l, 201); }
      const l = state.trackingLinks.find((x: Any) => x.trackingLinkId === b); if (!l) return err(404, 'Tracking link not found');
      if (!c && method === 'DELETE') { l.isActive = false; return { status: 204 }; }
      if (c === 'analytics') return ok({ trackingLinkId: b, windowStart: q.get('startTime') ?? iso(now() - 30 * day), windowEnd: q.get('endTime') ?? iso(now()), clicks: 240, uniqueVisitors: 180, signups: 12, subscriptions: 5, purchases: 2, netUnitAmount: 3200, currency: 'usd', series: [] });
    }
    if (method === 'GET' && a === 'transactions') {
      let txs = [...state.transactions].sort((x: Any, y: Any) => Date.parse(y.occurredAt) - Date.parse(x.occurredAt));
      if (q.get('type')) txs = txs.filter((t: Any) => t.type === q.get('type'));
      if (q.get('buyerUserId')) txs = txs.filter((t: Any) => t.buyerUserId === q.get('buyerUserId'));
      if (q.get('includeFailed') !== 'true') txs = txs.filter((t: Any) => t.status !== 'failed');
      if (q.get('startTime')) txs = txs.filter((t: Any) => Date.parse(t.occurredAt) >= Date.parse(q.get('startTime')!));
      if (q.get('endTime')) txs = txs.filter((t: Any) => Date.parse(t.occurredAt) <= Date.parse(q.get('endTime')!));
      return ok({ transactions: txs.slice(0, Number(q.get('limit') ?? 50)) });
    }
    if (method === 'GET' && (a === 'earnings' || (a === 'subscribers' && b === 'summary'))) {
      const start = Date.parse(q.get('startTime') ?? iso(now() - 30 * day)), end = Date.parse(q.get('endTime') ?? iso(now()));
      const txs = state.transactions.filter((t: Any) => t.status === 'succeeded' && Date.parse(t.occurredAt) >= start && Date.parse(t.occurredAt) <= end);
      if (a === 'earnings') return ok({ earnings: [{ creatorUserId: creatorId(), currency: 'usd', grossUnitAmount: txs.reduce((n: number, t: Any) => n + t.paidUnitAmount, 0), netUnitAmount: txs.reduce((n: number, t: Any) => n + t.netCreatorUnitAmount, 0), windowStart: iso(start), windowEnd: iso(end), series: [] }] });
      return ok({ summaries: [{ creatorUserId: creatorId(), activeSubscribers: state.fans.filter((f: Any) => f.status === 'active').length, newSubscribers: state.fans.filter((f: Any) => Date.parse(f.joinedAt) >= start).length, canceledSubscribers: 0, resubscribers: 0, windowStart: iso(start), windowEnd: iso(end), series: [] }] });
    }
    if (a === 'webhooks') {
      if (!b && method === 'GET') return ok({ webhooks: state.webhooks });
      if (!b && method === 'POST') { const w = { id: `wh_${randomUUID().slice(0, 8)}`, url: body.url, events: body.events, createdAt: iso(now()) }; state.webhooks.push(w); return ok({ ...w, secret: 'whsec_mock' }, 201); }
      if (b && method === 'DELETE') { state.webhooks = state.webhooks.filter((w: Any) => w.id !== b); return { status: 204 }; }
    }
    return err(404, `No mock route for ${method} /${parts.join('/')}`);
  }

  /** Fan side of the conversation, for tests and the QA control route. */
  function fanSays(fanUserId: string, text: string, patch: Any = {}) { const chat = state.chats.find((c: Any) => c.fanUserId === fanUserId); if (!chat) throw new Error(`No chat with ${fanUserId}`); return message(chat.channelUrl, fanUserId, { text, ...patch }); }
  /** The fan buys a PPV: a succeeded ppv_message transaction at the buyer's (gross) price. */
  function purchase(ppvMessagePublicId: string) {
    const p = state.ppvs.get(ppvMessagePublicId); if (!p) throw new Error(`Unknown PPV ${ppvMessagePublicId}`);
    p.paid = true;
    const tx = { transactionId: `tx_${ppvMessagePublicId}`, creatorUserId: creatorId(), type: 'ppv_message', status: 'succeeded', currency: 'usd', paidUnitAmount: p.unitAmountGross, saleUnitAmount: p.unitAmount, refundedUnitAmount: 0, netCreatorUnitAmount: Math.round(p.unitAmount * 0.8), platformFeeUnitAmount: Math.round(p.unitAmount * 0.2), agencyFeeUnitAmount: 0, affiliateFeeUnitAmount: 0, occurredAt: iso(now()), buyerUserId: p.fanUserId };
    state.transactions.push(tx); return tx;
  }
  function addFan(userId: string, displayName: string) {
    state.fans.push({ userId, username: displayName.toLowerCase(), displayName, status: 'active', subscriptionId: `sub_${userId}`, tier: { stripeProductId: 'prod_monthly', name: 'Monthly' }, joinedAt: iso(now()), cancelAtPeriodEnd: false, totalSpend: { unitAmount: 999, currency: 'usd' }, timezone: 'America/New_York' });
    state.chats.push({ channelUrl: `dm_${userId}`, fanUserId: userId, createdAt: Math.floor(now() / 1000), unread: 0, messages: [] });
    state.lists.find((l: Any) => l.listId === 'lst_all')?.userIds.push(userId);
  }

  async function handle(method: string, url: URL, rawBody: string | undefined, auth: string | null) {
    const path = url.pathname.replace(/^\/external-service\/v1/, '');
    state.calls.push(`${method} ${path}`);
    if (auth !== `Bearer ${token}`) return { status: 401, body: { error: 'Invalid API key' } };
    let body: Any; try { body = rawBody ? JSON.parse(rawBody) : undefined; } catch { return { status: 400, body: { error: 'Invalid JSON' } }; }
    return route(method, path, url.searchParams, body);
  }
  const toResponse = (r: Any) => new Response(r.body === undefined ? null : JSON.stringify(r.body), { status: r.status, headers: { 'Content-Type': 'application/json', 'X-Request-Id': randomUUID(), ...(r.replayed ? { 'Idempotent-Replayed': 'true' } : {}) } });
  const fetchImpl = async (input: string, init: RequestInit = {}) => {
    const url = new URL(input), headers = new Headers(init.headers as HeadersInit);
    if (url.protocol === 'mock:') return new Response(null, { status: 200, headers: { ETag: `"etag-${randomUUID().slice(0, 6)}"` } });
    if (url.hostname === 'video.bunnycdn.com') {
      // Bunny TUS: create returns the upload URL; the PATCH finishes the video.
      if (init.method === 'POST') return headers.get('AuthorizationSignature') ? new Response(null, { status: 201, headers: { Location: `/tusupload/${headers.get('VideoId')}` } }) : new Response(null, { status: 401 });
      const asset = state.assets.find((a: Any) => a.assetPublicId === url.pathname.split('/').pop()); if (asset) delete asset.pending;
      return new Response(null, { status: 204, headers: { 'Upload-Offset': headers.get('Upload-Length') ?? '0' } });
    }
    return toResponse(await handle(init.method ?? 'GET', url, init.body as string | undefined, headers.get('Authorization')));
  };
  function listen(port: number) {
    const server = createServer(async (req, res) => {
      const chunks: Buffer[] = []; for await (const chunk of req) chunks.push(chunk as Buffer);
      const raw = Buffer.concat(chunks).toString('utf8'), url = new URL(req.url ?? '/', `http://127.0.0.1:${port}`);
      let result: Any;
      try {
        if (url.pathname.startsWith('/__mock/')) {
          const body = raw ? JSON.parse(raw) : {};
          if (url.pathname === '/__mock/fan-message') result = { status: 200, body: fanSays(body.fanUserId, body.text) };
          else if (url.pathname === '/__mock/purchase') result = { status: 200, body: purchase(body.ppvMessagePublicId) };
          else if (url.pathname === '/__mock/fan') { addFan(body.userId, body.displayName); result = { status: 200, body: { ok: true } }; }
          else if (url.pathname === '/__mock/state') result = { status: 200, body: { ppvs: [...state.ppvs.entries()], calls: state.calls.slice(-200), chats: state.chats } };
          else result = { status: 404, body: { error: 'Unknown mock control' } };
        } else if (url.pathname.startsWith('/upload/')) result = { status: 200, body: {} };
        else result = await handle(req.method ?? 'GET', url, raw || undefined, req.headers.authorization ?? null);
      } catch (error) { result = { status: 500, body: { error: (error as Error).message } }; }
      res.writeHead(result.status, { 'Content-Type': 'application/json', ...(result.replayed ? { 'Idempotent-Replayed': 'true' } : {}) });
      res.end(result.body === undefined ? undefined : JSON.stringify(result.body));
    });
    return new Promise<typeof server>(resolve => server.listen(port, '127.0.0.1', () => resolve(server)));
  }
  return { fetch: fetchImpl, state, fanSays, purchase, addFan, listen, token };
}

if (process.argv[1]?.endsWith('stacked-mock.ts')) {
  const port = Number(process.argv[2] ?? 8799), mock = createStackedMock({ token: process.env.STACKED_MOCK_TOKEN ?? 'mock-key' });
  await mock.listen(port);
  console.log(`Stacked mock on http://127.0.0.1:${port} (token ${mock.token})`);
}
