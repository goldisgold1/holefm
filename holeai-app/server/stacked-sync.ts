// Stacked integration for HoleAI V1: link creators, sync the library and lists, poll chats and payments, and send
// accepted replies through an outbox. Live sending is OFF by default: planned sends are recorded as a dry run.
import {randomUUID} from 'node:crypto';
import type {Engine} from './engine.ts';
import type {Store} from './store.ts';
import {StackedClient,StackedError} from './stacked/client.ts';
import {planSends} from './stacked/outbox.ts';
import {matchPayment} from './stacked/payments.ts';
import {describeFanMedia,mediaLine} from './vision.ts';
import type {AccessibleCreator,ChatSummary,MassMessage,Me,Member,Message as StackedMessage,PaymentEvent,PlannedSend,SentOffer,Transaction} from './stacked/types.ts';
import {normalizeState} from './ledger.ts';
import {isDormant} from './ai-queue.ts';
import type {Conversation,Creator,Job,Media,Message} from '../shared/types.ts';

/** pilotFanUserIds: the only Stacked fans HoleAI may import, reply to or send to (empty = none). */
/** dashboardWrites: whether Stacked Mode pages may change Stacked (send, post, upload, edit lists); off = logged dry runs. */
export interface StackedConfig {links:Record<string,string>;liveSend:boolean;pollSeconds:number;pilotFanUserIds:string[];dashboardWrites?:boolean;lastPollAt?:number;lastError?:string;}
export interface OutboxItem {
  id:string;jobId:string;conversationId:string;creatorId:string;creatorUserId:string;channelUrl:string;manual:boolean;
  /** Set for a switched-on service acknowledgment: the takeover that follows it must not cancel the send itself. */
  handoffAfterSend?:boolean;controlEpoch?:number;globalEpoch?:number;
  messageIds:string[];offerMessageId?:string;plan:PlannedSend[];
  /** Human timing: when each planned call may go (ms epoch), and how far execution got. */
  notBefore?:number[];nextIndex?:number;
  status:'pending'|'dry_run'|'sending'|'sent'|'failed'|'cancelled';results:{operation:string;platformIds:string[]}[];error?:string;createdAt:number;updatedAt:number;
}
type IngestInput={content:string;eventId:string;role:'fan'|'human';at?:number;platformMessageId?:string;historical?:boolean;pipeline?:'two_layer'|'legacy';mass?:MassInfo};
interface Deps {
  client?:StackedClient;
  ingest:(conversationId:string,input:IngestInput)=>{message:Message;duplicate:boolean;error?:string};
  confirmPurchase:(conversationId:string,messageId:string,source:{simulated:boolean;transactionId?:string;confidence?:string})=>unknown;
  /** A tip from a fan whose chat is linked (owner 2026-10-11: counts as buying, she thanks him). */
  recordTip?:(conversationId:string,amountUsd:number,source:{simulated:boolean;transactionId?:string})=>unknown;
  /** Fetch for fan photo links (tests inject one); no credentials are ever sent with it. */
  mediaFetch?:typeof fetch;
}
/** A mass message as one fan's chat shows it: which send it was and, for a paid one, the PPV he can unlock. */
export interface MassInfo {massMessageId:string;ppv?:{ppvMessagePublicId?:string;unitAmount:number;unitAmountGross?:number;currency:string;assetPublicIds:string[]}}
const MEDIA_TYPES=new Set(['IMAGE','VIDEO','AUDIO','FILE']);
/**
 * A creator-side message HoleAI did not send that is one of her mass messages: same kind (paid or not, media or text), the
 * same words, sent while that mass message went out. Mass messages are never a person taking over the chat.
 */
export function massFor(masses:MassMessage[],m:StackedMessage):MassMessage|undefined {
  const paid=/^PPV/.test(m.customType),media=!paid&&(MEDIA_TYPES.has(m.customType)||!!m.file||!!m.files?.length),text=(m.text??'').trim();
  return masses.find(x=>{
    const from=Date.parse(x.startedAt??x.createdAt)-5*60_000,to=Date.parse(x.completedAt??x.updatedAt??x.createdAt)+30*60_000;
    if(!(m.createdAt>=from&&m.createdAt<=to))return false;
    if(paid)return !!x.ppv&&[x.ppv.caption,x.text,''].some(t=>(t??'').trim()===text);
    if(media)return !!x.assetPublicIds?.length;
    return !!text&&(x.text??'').trim()===text;
  });
}
export function massInfo(x:MassMessage,m:StackedMessage):MassInfo {
  if(!x.ppv||!/^PPV/.test(m.customType))return {massMessageId:x.massMessageId};
  let data:any;try{data=m.data?JSON.parse(m.data):undefined;}catch{/* no details */}
  return {massMessageId:x.massMessageId,ppv:{ppvMessagePublicId:typeof data?.ppvMessagePublicId==='string'?data.ppvMessagePublicId:undefined,
    unitAmount:Number(data?.price?.unitAmount??x.ppv.unitAmount),unitAmountGross:typeof data?.price?.unitAmountGross==='number'?data.price.unitAmountGross:undefined,
    currency:String(data?.price?.currency??'usd'),assetPublicIds:x.ppv.assetPublicIds}};
}
const HISTORY_IMPORT=30;
/** Sendbird admin events (a fan joined, the channel changed) have no sender: never a fan turn, never history. */
const isSystem=(m:StackedMessage)=>m.type==='ADMM'||m.customType.startsWith('SENDBIRD:')||!m.userId;
/** What a paid message or tip request was, in the words HoleAI's history uses (Stacked keeps it in the message data). */
function paidLabel(m:StackedMessage){
  try{
    const d=m.data?JSON.parse(m.data):undefined;
    if(/^PPV/.test(m.customType))return `[paid message${d?.price?.display?` ${d.price.display}`:''}]`;
    if(m.customType==='PAYMENT_REQUEST')return `[tip request${typeof d?.unit_amount==='number'?` $${(d.unit_amount/100).toFixed(2).replace(/\.00$/,'')}`:''}]`;
  }catch{/* not JSON */}
  return '';
}
/** An unmatched PPV payment is retried this long after it occurred before it is left for manual linking. */
const RETRY_UNMATCHED_MS=24*3600_000;
/**
 * FIX1201 (audit Dec 1: tips were 61% of November's NET and invisible to her): the money facts kept on every Stacked payment row
 * (cents, as Stacked sends them). netCreatorUnitAmount is Stacked's own after-fee figure (OpenAPI Transaction: "creator take-home
 * after platform, agency, and affiliate fees"); the chat loop counts her money from it (chat-loop/attribution.ts afterFeeUsd).
 */
const moneyOf=(t:Transaction)=>({buyerUserId:t.buyerUserId,paidUnitAmount:t.paidUnitAmount,netCreatorUnitAmount:t.netCreatorUnitAmount,currency:t.currency,occurredAt:t.occurredAt,type:t.type});
/** FIX1201: rows written before the money facts were kept get them from the ledger once per page. GUESS: 120 days reaches back past
 *  HoleAI's first Stacked day (mid-October 2026). Per payment type at most 20 pages of 250 (Stacked's page maximum): 5,000 payments,
 *  20 reads; a failed read waits 6 h. */
const MONEY_BACKFILL_DAYS=120,MONEY_BACKFILL_PAGES=20,MONEY_BACKFILL_RETRY_MS=6*3600_000;
const lacksMoney=(row:{transaction?:{netCreatorUnitAmount?:unknown}}|undefined)=>!!row&&!Number.isFinite(Number(row.transaction?.netCreatorUnitAmount??NaN));
const NEW_SUBSCRIBER_DAYS=30;
/**
 * Whether a Stacked member still has his membership (FUNNEL 2026-11-29). GET /members/{id} returns the RAW subscription status
 * (Stacked API doc: `trialing`, `active`, `past_due`, `unpaid`, `canceled`); `expiring` is only a filter word of the members
 * list (an `active` member with cancelAtPeriodEnd), kept for safety. A trial or a payment retry is still a member (the Stacked
 * Mode fans page counts past_due as active too); canceled, unpaid and anything unknown are not. Her All Members list matches on it.
 */
/**
 * Quiet fans' member flag (ROUND2 1129): the daily member read runs inside the chat poll, which skips fans quiet for 30+ days
 * (and chats outside Stacked's newest 50), so a wrong "not a member" flag stayed until he wrote again (6 of 9 Stacked fans).
 * Each poll also re-reads ONE Stacked fan whose flag is false or unset and whose last read is over 24 h old (oldest first), at most
 * MEMBER_REFRESH_PER_DAY a day over all pages. It is the same GET /members/{id} as the daily read (Stacked has no member list read
 * in the poll to reuse), so these are extra calls: at most 20 a day (TARGET), each fan at most once a day. A member flag (true)
 * on a quiet fan is not re-read here. One meta record, overwritten: the day, the count and the chats tried that day.
 */
export const MEMBER_REFRESH_PER_DAY=20,MEMBER_REFRESH_PER_POLL=1,MEMBER_REFRESH_KEY='stacked_member_refresh';
interface MemberRefresh {day:string;used:number;tried:string[]}
export const memberIsSubscriber=(m:Pick<Member,'status'>)=>['active','trialing','past_due','expiring'].includes(m.status);
/** Stacked fans are treated as platform age-verified adults (gap G7: confirm this platform rule). */
const PLATFORM_AGE_VERIFIED=true;

const syncs=new WeakMap<object,StackedSync>();
/** The workspace's Stacked connection, for Telegram's Stacked paid links (server/telegram-sync.ts). */
export const stackedSyncOf=(store:object)=>syncs.get(store);
export class StackedSync {
  private flushing=false;private polling=false;private statusCache?:{at:number;me:Me;creators:AccessibleCreator[]};
  constructor(private store:Store,private engine:Engine,private deps:Deps){syncs.set(store,this);}

  get configured(){return !!this.deps.client;}
  config():StackedConfig {return {links:{},liveSend:false,pollSeconds:0,pilotFanUserIds:[],dashboardWrites:false,...this.store.get<StackedConfig>('meta','stacked')};}
  // No pilot list means every fan (owner 2026-10-13: "enable for all… disable the pilot fan thingy"); a list keeps it to those fans.
  private pilot(fanUserId:string|undefined){const list=this.config().pilotFanUserIds;return !!fanUserId&&(!list.length||list.includes(fanUserId));}
  saveConfig(patch:Partial<StackedConfig>){const next={...this.config(),...patch};
this.store.put('meta','stacked',next);this.store.audit('stacked_config_changed',{links:Object.keys(next.links).length,liveSend:next.liveSend,pollSeconds:next.pollSeconds,pilotFans:next.pilotFanUserIds.length,dashboardWrites:!!next.dashboardWrites});return next;}
  private client(){if(!this.deps.client)throw new Error('Add the Stacked API key in Settings → Connections');return this.deps.client;}
  /** Her Stacked API for a linked page (Telegram sells with Stacked paid links, owner 2026-10-23). A paid link is a Stacked write,
   *  so `write` also needs Dashboard actions on. */
  apiFor(creatorId:string,write=false){const uid=this.config().links[creatorId];
    if(!this.deps.client)throw new Error('Add the Stacked API key in Settings → Connections');
    if(!uid)throw new Error('Link her page to Stacked first (Stacked card)');
    if(write&&!this.config().dashboardWrites)throw new Error('Turn on Dashboard actions in the Stacked card: a paid link is a Stacked write');
    return {client:this.deps.client,creatorUserId:uid};}
  linked(creatorId:string){return !!this.deps.client&&!!this.config().links[creatorId];}

  /** Read-only: who the key belongs to and which creators it can reach. */
  async status(){
    // dormant: linked fans with no message or purchase in 30+ days (no background AI for them; server/ai-queue.ts).
    const cfg={...this.config(),dormant:this.store.all<Conversation>('conversation').filter(c=>c.platform?.kind==='stacked'&&isDormant(c,this.engine.now())).length};
    if(!this.deps.client)return {configured:false,...cfg};
    try{
      if(!this.statusCache||Date.now()-this.statusCache.at>60_000){
        const [me,creators]=await Promise.all([this.client().me(),this.client().listCreators()]);
        this.statusCache={at:Date.now(),me:me.data,creators:creators.data.creators};
      }
      const {me,creators}=this.statusCache;
      return {configured:true,...cfg,me:{account:me.account,name:me.name,keyPrefix:me.keyPrefix,scopes:me.scopes},creators:creators.map(c=>({userId:c.userId,username:c.username,displayName:c.displayName}))};
    }catch(error){return {configured:true,...cfg,lastError:(error as Error).message};}
  }

  private linkedConversations(creatorId:string){return this.store.all<Conversation>('conversation',creatorId).filter(c=>c.platform?.kind==='stacked');}
  // Through the channel index: the poll looks up every chat it reads, so this never scans all her conversations.
  private conversationFor(creatorId:string,channelUrl:string){return this.store.byChannel<Conversation>(channelUrl).find(c=>c.creatorId===creatorId&&c.platform?.kind==='stacked');}

  /** Library assets → catalog overlay (new items need explicit approval, D6); member lists → Script Center lists; chats → conversations. */
  async sync(creatorId:string){
    const creator=this.engine.creator(creatorId),creatorUserId=this.config().links[creatorId];
    if(!creatorUserId)throw new Error('Link this creator to a Stacked creator first');
    const client=this.client(),assets=[];
    for(let offset:number|undefined=0;offset!==undefined&&assets.length<2000;){
      const page=await client.listLibraryAssets(creatorUserId,{limit:100,offset});assets.push(...page.data.assets);offset=page.data.nextOffset;
    }
    const byId=new Map(this.engine.catalog(creatorId).map(m=>[m.id,m] as const));
    for(const a of assets){
      const prev=byId.get(a.assetPublicId);
      byId.set(a.assetPublicId,{...prev,id:a.assetPublicId,name:prev?.name??a.title??a.assetPublicId,description:prev?.description??a.description,type:a.mediaType==='image'?'photo':a.mediaType,thumb:a.thumbnailUrl??prev?.thumb,platform:'stacked'} as Media);
    }
    const lists=(await client.listMemberLists(creatorUserId,{includeSystemLists:true})).data.memberLists;
    this.engine.invalidate(undefined,creatorId);
    this.store.transaction(()=>{
      this.store.put('catalog',creatorId,[...byId.values()],creatorId);
      this.store.put('lists',creatorId,lists.map(l=>({id:l.listId,name:l.name,count:l.memberCount,system:l.isSystem})),creatorId);
      creator.revision++;this.store.put('creator',creatorId,creator,creatorId);
    });
    const chats=(await client.listChats(creatorUserId,{limit:50})).data.chats;
    let created=0;for(const chat of chats)if(await this.ensureConversation(creatorId,creatorUserId,chat))created++;
    this.store.audit('stacked_synced',{assets:assets.length,lists:lists.length,chats:chats.length,created},creatorId);
    return {assets:assets.length,lists:lists.length,chats:chats.length};
  }

  /** Creates the local conversation for a direct chat and imports recent history without generating replies. */
  private async ensureConversation(creatorId:string,creatorUserId:string,chat:ChatSummary):Promise<boolean>{
    if(chat.memberUserIds.length!==2||this.conversationFor(creatorId,chat.channelUrl))return false;
    const fanUserId=chat.memberUserIds.find(id=>id!==creatorUserId);if(!fanUserId)return false;
    // Pilot allowlist: other fans' chats are never imported, read into history or answered.
    if(!this.pilot(fanUserId))return false;
    let member:Member|undefined;try{member=(await this.client().getMember(creatorUserId,fanUserId)).data;}catch(error){if(!(error instanceof StackedError))throw error;}
    const chatMember=chat.members?.find(m=>m.userId===fanUserId);
    // She answers on her own (owner 2026-10-13: "enable for all"); Live sending still decides whether anything leaves (dry run when off).
    const conv:Conversation={id:randomUUID(),creatorId,mode:'auto',paused:false,takeover:false,revision:1,controlEpoch:1,updatedAt:this.engine.now(),
      state:{...normalizeState({turns:0,hot:0,cold:0,ladderIndex:0,firstOfferSent:false,lastOfferTurn:0,purchases:0,stage:'rapport',lastEngagement:'unknown',seenMediaIds:[],progress:{}})},
      fan:{name:member?.displayName??chatMember?.displayName??chatMember?.nickname??member?.username??'Fan',nickname:'',lists:[],timezone:member?.timezone??'',
        ageStatus:PLATFORM_AGE_VERIFIED?'verified_adult':'unknown',consent:'granted',
        newSubscriber:!!member&&memberIsSubscriber(member)&&Date.now()-Date.parse(member.joinedAt)<NEW_SUBSCRIBER_DAYS*86400_000,
        ...(member?{subscriber:memberIsSubscriber(member)}:{}),
        // A team note written in Stacked Mode before the chat was imported.
        note:this.store.get<{note:string}>('fan_note',`${creatorId}:${fanUserId}`)?.note||undefined,
        ...(member?{spentUsd:Math.round(member.totalSpend.unitAmount)/100,spentCheckedAt:Date.now()}:{})},
      platform:{kind:'stacked',creatorUserId,channelUrl:chat.channelUrl,fanUserId,linkedAt:this.engine.now()}};
    this.store.put('conversation',conv.id,conv,creatorId);
    const history=(await this.client().listMessages(creatorUserId,chat.channelUrl,{limit:HISTORY_IMPORT})).data.messages.filter(m=>!m.isRemoved&&!isSystem(m)).sort((a,b)=>a.messageId-b.messageId);
    for(const m of history)this.deps.ingest(conv.id,this.toInput(m,creatorUserId,chat.channelUrl,true));
    const latest=history.at(-1)?.messageId??chat.lastMessage?.messageId;
    if(latest!==undefined){const c=this.engine.conversation(conv.id);c.platform!.lastMessageId=latest;this.store.put('conversation',c.id,c,creatorId);}
    return true;
  }
  private toInput(m:StackedMessage,creatorUserId:string,channelUrl:string,historical:boolean):IngestInput{
    const media=m.file||m.files?.length||['IMAGE','VIDEO','AUDIO','FILE'].includes(m.customType),label=paidLabel(m),text=(m.text??'').trim();
    // His voice note (owner 2026-10-11): she cannot listen, she asks him to type it.
    const audio=m.customType==='AUDIO'||[m.file,...(m.files??[])].some(f=>/^audio\//.test(f?.type??''));
    return {role:m.userId===creatorUserId?'human':'fan',content:[label,audio?'[sent a voice note]':'',text].filter(Boolean).join(' ')||(media?'[sent media]':'[empty message]'),eventId:`stacked:${channelUrl}:${m.messageId}`,at:m.createdAt,platformMessageId:String(m.messageId),historical};
  }
  /** A live fan message; a photo or video he sent is described for her when "Understand fan photos" is on. */
  private async fanInput(m:StackedMessage,creatorUserId:string,channelUrl:string,creatorId:string):Promise<IngestInput>{
    const input=this.toInput(m,creatorUserId,channelUrl,false),files=[...(m.file?[m.file]:[]),...(m.files??[])],conv=this.conversationFor(creatorId,channelUrl);
    // Already imported: no second (billed) look at the same photo.
    if(!files.length||!conv||this.store.event(conv.id,input.eventId))return input;
    const video=files.some(f=>/^video\//.test(f.type??''))||m.customType==='VIDEO';
    const urls=files.map(f=>video?f.thumbnailUrl:f.thumbnailUrl??f.url).filter((u):u is string=>!!u);
    const line=mediaLine(await describeFanMedia(this.engine,creatorId,urls,this.deps.mediaFetch),video?'video':'photo');
    return line?{...input,content:[line,(m.text??'').trim()].filter(Boolean).join(' ')}:input;
  }
  /**
   * Her side before we watched the chat, or her welcome (owner 2026-10-25): a creator-side message is not a takeover when it
   * was sent before HoleAI linked this chat (the history import can miss a message Stacked has not listed yet), or within
   * 2 minutes of the fan joining while he has not written yet (Stacked sends her welcome to every new sub).
   */
  private isWelcome(m:StackedMessage,conv:Conversation,joinedAt?:number){
    const linked=conv.platform?.linkedAt;
    if(linked!==undefined&&m.createdAt<=linked)return true;
    if(joinedAt===undefined||m.createdAt-joinedAt>120_000||m.createdAt<joinedAt)return false;
    return !this.store.byConversation<Message>('message',conv.id).some(x=>x.role==='fan');
  }
  /** A creator-side message is ours when we recorded its id, it carries our marker, or one of our sends is in flight. */
  private isOurs(m:StackedMessage,conv:Conversation){
    const id=String(m.messageId);
    if(this.store.byConversation<Message>('message',conv.id).some(x=>x.platformMessageId===id))return true;
    try{const marker=m.data?JSON.parse(m.data):undefined;if(marker?.holeai?.jobId)return true;}catch{/* not our JSON */}
    return this.store.byConversation<OutboxItem>('outbox',conv.id).some(o=>o.status==='sending'||o.results.some(r=>r.platformIds.includes(id)));
  }

  /** Read-only poll: new chat messages (fan turns, human replies) and confirmed PPV payments. */
  /**
   * Her vault, kept fresh without copying anything (owner 2026-10-12: "lightweight, I only need to see the photos and vids"): one
   * call for her newest 30 items adds new ones and refreshes the image links; the pictures and videos stay on Stacked and show as
   * embeds. Returns how many were added (they are described next when "Describe new items automatically" is on).
   */
  async refreshVault(creatorId:string){
    const creatorUserId=this.config().links[creatorId];if(!creatorUserId)return 0;
    const page=(await this.client().listLibraryAssets(creatorUserId,{limit:30,offset:0})).data.assets;
    const catalog=this.engine.catalog(creatorId),byId=new Map(catalog.map(m=>[m.id,m] as const));let added=0,changed=false;
    for(const a of page){
      const prev=byId.get(a.assetPublicId),thumb=a.thumbnailUrl??prev?.thumb;
      if(!prev){catalog.push({id:a.assetPublicId,name:a.title??a.assetPublicId,description:a.description,type:a.mediaType==='image'?'photo':a.mediaType,thumb,platform:'stacked'} as Media);added++;changed=true;}
      else if(thumb&&prev.thumb!==thumb){prev.thumb=thumb;changed=true;}
    }
    // New items can change an offer; a refreshed image link cannot (owner 2026-10-25: keep waiting replies alive).
    if(changed){if(added)this.engine.invalidate(undefined,creatorId);this.store.put('catalog',creatorId,catalog,creatorId);}
    if(added)this.store.audit('stacked_vault_refreshed',{added},creatorId);
    return added;
  }
  async poll(){
    if(this.polling)return {messages:0,payments:0};this.polling=true;
    let messages=0,payments=0;
    try{
      const cfg=this.config();
      for(const [creatorId,creatorUserId] of Object.entries(cfg.links)){
        const chats=(await this.client().listChats(creatorUserId,{limit:50})).data.chats;
        // Her recent mass messages, read once per poll and only when a creator-side message needs checking.
        let masses:MassMessage[]|undefined;
        const massOf=async(m:StackedMessage)=>{masses??=await this.recentMass(creatorUserId);return massFor(masses,m);};
        for(const chat of chats){
          if(await this.ensureConversation(creatorId,creatorUserId,chat))continue;
          const conv=this.conversationFor(creatorId,chat.channelUrl);if(!conv||!this.pilot(conv.platform!.fanUserId))continue;
          const last=conv.platform!.lastMessageId??0,isNew=(chat.lastMessage?.messageId??0)>last;
          // Dormant fans (no message or purchase in 30+ days; owner 2026-10-11): no per-chat work until he writes again.
          if(!isNew&&isDormant(conv,this.engine.now()))continue;
          await this.refreshSpend(conv,creatorUserId);
          if(!isNew)continue;
          const batch=(await this.client().listMessages(creatorUserId,chat.channelUrl,{afterMessageId:last,limit:100})).data.messages.filter(m=>!m.isRemoved).sort((a,b)=>a.messageId-b.messageId);
          let fanLast=false,maxId=last,joinedAt:number|undefined;
          for(const m of batch){
            maxId=Math.max(maxId,m.messageId);
            if(isSystem(m)){if(/ joined\.?$/.test(m.text??''))joinedAt=m.createdAt;continue;}
            if(m.userId===creatorUserId){
              if(this.isOurs(m,conv))continue;
              // One of her mass messages is part of the chat, never a person taking over (it reaches every fan on the list).
              const mass=await massOf(m);
              // Her welcome (owner 2026-10-25) is part of the chat, not a person taking over: recorded like synced history.
              const welcome=!mass&&this.isWelcome(m,conv,joinedAt);
              this.deps.ingest(conv.id,{...this.toInput(m,creatorUserId,chat.channelUrl,welcome),...(mass?{mass:massInfo(mass,m)}:{})});
              if(welcome)this.store.audit('welcome_message_received',{conversationId:conv.id,platformMessageId:String(m.messageId)},creatorId);
              if(!mass&&!welcome)fanLast=false;continue;
            }
            const result=this.deps.ingest(conv.id,await this.fanInput(m,creatorUserId,chat.channelUrl,creatorId));if(!result.duplicate){messages++;fanLast=true;}
          }
          const fresh=this.engine.conversation(conv.id);fresh.platform!.lastMessageId=maxId;this.store.put('conversation',fresh.id,fresh,creatorId);
          if(fanLast)this.queueReply(fresh.id);
        }
        await this.refreshQuietMembers(creatorId,creatorUserId);
        payments+=await this.reconcilePayments(creatorId,creatorUserId);
        await this.backfillMoney(creatorId,creatorUserId);
      }
      this.saveConfig({lastPollAt:Date.now(),lastError:undefined});
    }catch(error){this.saveConfig({lastPollAt:Date.now(),lastError:(error as Error).message});throw error;}
    finally{this.polling=false;}
    return {messages,payments};
  }
  /**
   * His total spend on her page and whether he is still a member, at most once a day (Selling → Big spenders start higher; her
   * All Members scripts). FUNNEL 2026-11-29: the member flag was read only at import, so a fan who subscribed, renewed or
   * cancelled later kept the old answer for good. Same single member read as before: no extra Stacked call.
   */
  private async refreshSpend(conv:Conversation,creatorUserId:string){
    if(conv.fan.spentCheckedAt&&Date.now()-conv.fan.spentCheckedAt<86400_000)return;
    try{
      const member=(await this.client().getMember(creatorUserId,conv.platform!.fanUserId)).data,fresh=this.engine.conversation(conv.id);
      const subscriber=memberIsSubscriber(member),from=fresh.fan.subscriber;
      fresh.fan={...fresh.fan,subscriber,spentUsd:Math.round(member.totalSpend.unitAmount)/100,spentCheckedAt:Date.now()};this.store.put('conversation',fresh.id,fresh,fresh.creatorId);
      if(from!==subscriber)this.store.audit('stacked_subscriber_changed',{conversationId:fresh.id,from:from??null,to:subscriber,status:member.status},fresh.creatorId);
    }catch(error){if(!(error instanceof StackedError))throw error;}
  }
  /** One capped re-read of a quiet fan's member flag per poll (see MEMBER_REFRESH_PER_DAY). The try is counted before the call. */
  private async refreshQuietMembers(creatorId:string,creatorUserId:string){
    const day=new Date().toISOString().slice(0,10),saved=this.store.get<MemberRefresh>('meta',MEMBER_REFRESH_KEY);
    const row:MemberRefresh=saved?.day===day?{...saved,tried:saved.tried??[]}:{day,used:0,tried:[]};
    const left=Math.min(MEMBER_REFRESH_PER_POLL,MEMBER_REFRESH_PER_DAY-row.used);if(left<=0)return;
    const now=Date.now(),tried=new Set(row.tried);
    const due=this.linkedConversations(creatorId).filter(c=>c.fan.subscriber!==true&&!!c.platform?.fanUserId&&this.pilot(c.platform.fanUserId)&&!tried.has(c.id)&&!(c.fan.spentCheckedAt&&now-c.fan.spentCheckedAt<86400_000))
      .sort((a,b)=>(a.fan.spentCheckedAt??0)-(b.fan.spentCheckedAt??0)).slice(0,left);
    for(const c of due){
      row.used++;row.tried=[...row.tried,c.id].slice(-MEMBER_REFRESH_PER_DAY);this.store.put('meta',MEMBER_REFRESH_KEY,row);
      await this.refreshSpend(c,creatorUserId);
    }
  }
  private async recentMass(creatorUserId:string):Promise<MassMessage[]>{
    try{return (await this.client().listMassMessages(creatorUserId,{limit:20})).data.massMessages.filter(x=>['sending','completed'].includes(x.state)&&Date.now()-Date.parse(x.createdAt)<7*86400_000);}
    catch(error){if(error instanceof StackedError)return [];throw error;}
  }
  /** Live conversations never get replay fixture text: without a configured model the operator replies by hand. */
  private queueReply(conversationId:string){
    const provider=this.engine.provider();
    if(!provider.enabled||!provider.key){this.store.audit('stacked_reply_skipped',{conversationId,reason:'No model configured; reply manually'},this.engine.conversation(conversationId).creatorId);return;}
    try{this.engine.queue(conversationId,'model',undefined,undefined,undefined,'reply',true);}catch(error){this.store.audit('stacked_reply_not_queued',{conversationId,reason:(error as Error).message},this.engine.conversation(conversationId).creatorId);}
  }

  private sentOffers(creatorId:string):(SentOffer&{conversationId:string;messageId:string})[] {
    return this.linkedConversations(creatorId).flatMap(c=>(normalizeState(c.state).offers??[]).filter(o=>o.externalId&&o.unitAmountGross!==undefined).map(o=>({
      offerId:o.id,conversationId:c.id,messageId:o.messageId,creatorUserId:c.platform!.creatorUserId,channelUrl:c.platform!.channelUrl,fanUserId:c.platform!.fanUserId,
      ppvMessagePublicId:o.externalId,unitAmountGross:o.unitAmountGross!,currency:o.currency??'usd',sentAtMs:o.sentAt,status:o.status})));
  }
  /** Purchases come only from the ledger. Exact or single heuristic matches unlock; ambiguity goes to review. */
  private async reconcilePayments(creatorId:string,creatorUserId:string){
    const txs=(await this.client().listTransactions(creatorUserId,{type:'ppv_message',limit:50})).data.transactions;
    let applied=0;const offers=this.sentOffers(creatorId);
    for(const t of txs){
      const prior=this.store.get<{status:string;finalAfter?:number}>('stacked_tx',t.transactionId);
      if((prior&&!(prior.status==='unmatched'&&prior.finalAfter&&Date.now()<prior.finalAfter))||t.status!=='succeeded'||t.type!=='ppv_message'||!t.buyerUserId)continue;
      const event:PaymentEvent={event:'payment',eventId:`tx:${t.transactionId}`,creatorUserId,eventType:'payment.succeeded',type:t.type,buyerUserId:t.buyerUserId,transactionId:t.transactionId,paidUnitAmount:t.paidUnitAmount,currency:t.currency,status:t.status,atMs:Date.parse(t.occurredAt)};
      const match=matchPayment(event,offers);
      if(match&&'offerId' in match){
        const offer=offers.find(o=>o.offerId===match.offerId)!;
        this.deps.confirmPurchase(offer.conversationId,offer.messageId,{simulated:false,transactionId:t.transactionId,confidence:match.confidence});
        this.store.put('stacked_tx',t.transactionId,{status:'applied',offerId:offer.offerId,confidence:match.confidence,transaction:moneyOf(t)},creatorId);applied++;
      }else if(match&&'ambiguous' in match){
        this.store.put('stacked_tx',t.transactionId,{status:'needs_review',transactionId:t.transactionId,candidates:match.ambiguous,transaction:moneyOf(t)},creatorId);this.store.audit('payment_needs_review',{transactionId:t.transactionId,candidates:match.ambiguous.length},creatorId);
      }else this.store.put('stacked_tx',t.transactionId,{status:'unmatched',transactionId:t.transactionId,finalAfter:Date.parse(t.occurredAt)+RETRY_UNMATCHED_MS,transaction:moneyOf(t)},creatorId);
    }
    // Tips (owner 2026-10-11): from a fan whose chat is linked here, a tip counts as buying and she thanks him.
    if(this.deps.recordTip){
      const recent=(await this.client().listTransactions(creatorUserId,{limit:50}).catch(()=>undefined))?.data.transactions??[];
      const convs=this.store.all<Conversation>('conversation').filter(c=>c.creatorId===creatorId&&c.platform?.kind==='stacked');
      for(const t of recent){
        if(!/tip/i.test(t.type)||t.status!=='succeeded'||!t.buyerUserId||this.store.get('stacked_tx',t.transactionId))continue;
        const conv=convs.find(c=>c.platform?.fanUserId===t.buyerUserId);
        this.store.put('stacked_tx',t.transactionId,{status:conv?'applied':'unmatched_tip',kind:'tip',transaction:moneyOf(t)},creatorId);
        if(conv){this.deps.recordTip(conv.id,(t.paidUnitAmount??0)/100,{simulated:false,transactionId:t.transactionId});applied++;}
      }
    }
    return applied;
  }

  /**
   * FIX1201: payment rows written before the money facts were kept get them from Stacked's ledger (read-only), once per page. One
   * pass of at most MONEY_BACKFILL_PAGES pages over the last MONEY_BACKFILL_DAYS days; it only adds the money facts to rows that
   * exist (never a purchase, a tip or a row of its own). Nothing to fill: done without a read. A failed read is audited, tried
   * again after 6 h, and never stops the poll.
   */
  private async backfillMoney(creatorId:string,creatorUserId:string):Promise<number>{
    const key=`stacked_money_backfill:${creatorId}`,mark=this.store.get<{doneAt?:number;failedAt?:number}>('meta',key),now=Date.now();
    if(mark?.doneAt||(mark?.failedAt&&now-mark.failedAt<MONEY_BACKFILL_RETRY_MS))return 0;
    if(!this.store.all<{transaction?:{netCreatorUnitAmount?:unknown}}>('stacked_tx',creatorId).some(lacksMoney)){this.store.put('meta',key,{doneAt:now,filled:0,pages:0},creatorId);return 0;}
    let filled=0,pages=0,capped=false;
    try{
      const startTime=new Date(now-MONEY_BACKFILL_DAYS*24*3600_000).toISOString();
      // Only the two payment types HoleAI keeps rows for (the reconcile reads ppv_message, and tips).
      for(const type of ['ppv_message','tip']){
        let cursor:string|undefined,n=0;
        do{
          const page=(await this.client().listTransactions(creatorUserId,{startTime,type,limit:250,...(cursor?{cursor}:{})})).data;pages++;n++;
          for(const t of page.transactions??[]){
            const row=this.store.get<Record<string,any>>('stacked_tx',t.transactionId);if(!lacksMoney(row)||!Number.isFinite(Number(t.netCreatorUnitAmount)))continue;
            // Only what the row lacks: the facts it already holds (who paid, when, what) stay as they are; the after-fee amount is added.
            const known=Object.fromEntries(Object.entries(moneyOf(t)).filter(([,v])=>v!==undefined&&v!==null));
            this.store.put('stacked_tx',t.transactionId,{...row,transaction:{...known,...(row!.transaction??{}),netCreatorUnitAmount:t.netCreatorUnitAmount}},creatorId);filled++;
          }
          cursor=page.nextCursor;
        }while(cursor&&n<MONEY_BACKFILL_PAGES);
        if(cursor)capped=true;
      }
    }catch(error){
      this.store.put('meta',key,{failedAt:now,filled,pages},creatorId);
      this.store.audit('stacked_money_backfill_failed',{reason:(error as Error).message.slice(0,160),filled,pages},creatorId);return filled;
    }
    this.store.put('meta',key,{doneAt:now,filled,pages,capped},creatorId);
    this.store.audit('stacked_money_backfill',{filled,pages,capped},creatorId);
    return filled;
  }
  /** Payments the matcher could not apply, for the Stacked panel. */
  reviewQueue(){return this.store.all<any>('stacked_tx').filter(t=>t&&['unmatched','needs_review'].includes(t.status));}
  /** An operator links a reviewed transaction to the offer message it paid for. */
  linkPayment(transactionId:string,conversationId:string,messageId:string){
    const prior=this.store.get<any>('stacked_tx',transactionId);if(!prior||!['unmatched','needs_review'].includes(prior.status))throw new Error('Transaction is not waiting for review');
    const conv=this.engine.conversation(conversationId);
    this.deps.confirmPurchase(conversationId,messageId,{simulated:false,transactionId,confidence:'operator'});
    this.store.put('stacked_tx',transactionId,{...prior,status:'applied',offerMessageId:messageId,confidence:'operator'},conv.creatorId);
    this.store.audit('payment_linked_by_operator',{transactionId,conversationId},conv.creatorId);
    return {ok:true};
  }
  /** Called inside Engine.deliver: records what would be sent. Execution happens in flush(). */
  enqueue(job:Job,conv:Conversation,messages:Message[]){
    if(!conv.platform||!messages.length)return;
    const mark=(status:Message['platformStatus'])=>{for(const m of messages){m.platformStatus=status;this.store.put('message',m.id,m,conv.creatorId);}};
    if(job.replySource==='replay'||(job.source==='replay'&&job.replySource!=='fixed')){mark('cancelled');this.store.audit('outbox_refused',{jobId:job.id,reason:'Replay fixture text is never sent to a live fan'},conv.creatorId);return;}
    const offer=job.decision.offer,paid=!!offer&&offer.price>0;
    const catalog=new Map(this.engine.catalog(conv.creatorId).map(m=>[m.id,m] as const));
    if(offer?.media.some(m=>(catalog.get(m.id) as Media&{platform?:string}|undefined)?.platform!=='stacked')){mark('failed');this.store.audit('outbox_refused',{jobId:job.id,reason:'Attached media is not a synced Stacked library asset'},conv.creatorId);return;}
    let plan:PlannedSend[];
    try{
      plan=planSends({jobId:job.id,channelUrl:conv.platform.channelUrl,
        bubbles:(paid?messages.slice(0,-1):messages).map(m=>m.content),
        offer:paid?{priceUsd:offer!.price,assetPublicIds:offer!.media.map(m=>m.id),caption:messages.at(-1)!.content}:undefined,
        freeMedia:!paid&&offer?.media.length?offer.media.map(m=>m.id):undefined,
        voice:!!job.decision.voiceNote&&!paid&&!offer?.media.length});
    }catch(error){mark('failed');this.store.audit('outbox_refused',{jobId:job.id,reason:(error as Error).message},conv.creatorId);return;}
    // Each text keeps its own time (the engine spaced her bubbles by typing time); the PPV or media goes with the last one.
    const times=messages.map(m=>m.at),notBefore=plan.map((_,k)=>times[Math.min(k,times.length-1)]??Date.now());
    const item:OutboxItem={notBefore,nextIndex:0,id:randomUUID(),jobId:job.id,conversationId:conv.id,creatorId:conv.creatorId,creatorUserId:conv.platform.creatorUserId,channelUrl:conv.platform.channelUrl,manual:!!job.manualScriptId,handoffAfterSend:false,controlEpoch:conv.controlEpoch,globalEpoch:this.engine.global().epoch,
      messageIds:messages.map(m=>m.id),offerMessageId:paid?messages.at(-1)!.id:undefined,plan,status:'pending',results:[],createdAt:Date.now(),updatedAt:Date.now()};
    this.store.put('outbox',item.id,item,conv.creatorId);mark('sending');
  }

  /** Executes pending outbox items. Re-checks every stop control first; dry run unless Live sending is on. */
  async flush(){
    if(this.flushing)return;this.flushing=true;
    try{
      for(const item of this.store.byStatus<OutboxItem>('outbox',['pending','sending']).filter(o=>o.status==='pending'||(o.nextIndex??0)>0)){
        const conv=this.engine.conversation(item.conversationId),creator=this.engine.creator(item.creatorId),global=this.engine.global();
        const save=(patch:Partial<OutboxItem>,status:Message['platformStatus'])=>{Object.assign(item,patch,{updatedAt:Date.now()});this.store.put('outbox',item.id,item,item.creatorId);for(const id of item.messageIds){const m=this.store.get<Message>('message',id);if(m){m.platformStatus=status;this.store.put('message',m.id,m,item.creatorId);}}};
        const ownHandoff=item.handoffAfterSend&&conv.controlEpoch===item.controlEpoch;
        const controlsChanged=(item.controlEpoch!==undefined&&conv.controlEpoch!==item.controlEpoch)||(item.globalEpoch!==undefined&&global.epoch!==item.globalEpoch);
        if(!this.pilot(conv.platform?.fanUserId)){save({status:'cancelled',error:'Fan is not on the pilot allowlist'},'cancelled');continue;}
        if(global.stopped||conv.paused||creator.config.aiPaused||(conv.takeover&&!item.manual&&!ownHandoff)||(controlsChanged&&!item.manual)){save({status:'cancelled',error:'Stopped, paused or taken over before sending'},'cancelled');continue;}
        if(!this.config().liveSend||!this.deps.client){save({status:'dry_run'},'dry_run');this.store.audit('outbox_dry_run',{outboxId:item.id,jobId:item.jobId,calls:item.plan.map(p=>p.operation)},item.creatorId);continue;}
        save({status:'sending'},'sending');
        try{
          const start=item.nextIndex??0;let textIndex=item.plan.slice(0,start).filter(c=>c.operation==='sendText').length,waiting=false;
          for(let k=start;k<item.plan.length;k++){
            const call=item.plan[k];
            // Not yet: the next bubble waits for its typing time (the engine's clock, so tests and /api/clock can move it).
            if((item.notBefore?.[k]??0)>this.engine.now()){item.nextIndex=k;this.store.put('outbox',item.id,item,item.creatorId);waiting=true;break;}
            if(call.operation==='sendText'){const r=await this.client().sendText(item.creatorUserId,call.channelUrl,call.body);this.recordId(item.messageIds[textIndex++],String(r.data.messageId),item.creatorId);item.results.push({operation:call.operation,platformIds:[String(r.data.messageId)]});}
            else if(call.operation==='sendMedia'){const r=await this.client().sendMedia(item.creatorUserId,call.channelUrl,call.body);item.results.push({operation:call.operation,platformIds:r.data.messages.map(m=>String(m.messageId))});}
            else if(call.operation==='sendVoice'){
              try{const r=await this.client().sendVoice(item.creatorUserId,call.channelUrl,call.body);this.recordId(item.messageIds[0],String(r.data.message.messageId),item.creatorId);item.results.push({operation:call.operation,platformIds:[String(r.data.message.messageId)]});}
              catch(error){
                // No active AI voice on her Stacked account (or the voice was refused): the same words go out as text.
                if(!(error instanceof StackedError)||error.status<400||error.status>=500||error.status===429)throw error;
                this.store.audit('voice_note_fallback',{outboxId:item.id,status:error.status},item.creatorId);
                for(const body of call.fallback){const r=await this.client().sendText(item.creatorUserId,call.channelUrl,body);this.recordId(item.messageIds[textIndex++],String(r.data.messageId),item.creatorId);item.results.push({operation:'sendText',platformIds:[String(r.data.messageId)]});}
              }
            }
            else{
              const r=await this.client().sendPpv(item.creatorUserId,call.channelUrl,call.body);
              if(item.offerMessageId){this.recordId(item.offerMessageId,String(r.data.messageId),item.creatorId);this.recordOffer(conv.id,item.offerMessageId,r.data.ppvMessagePublicId,r.data.unitAmountGross,r.data.currency);}
              item.results.push({operation:call.operation,platformIds:[String(r.data.messageId),r.data.ppvMessagePublicId]});
            }
            item.nextIndex=k+1;this.store.put('outbox',item.id,item,item.creatorId);
          }
          if(waiting)continue;
          save({status:'sent'},'sent');this.store.audit('outbox_sent',{outboxId:item.id,jobId:item.jobId,calls:item.results.length},item.creatorId);
        }catch(error){save({status:'failed',error:(error as Error).message},'failed');this.store.audit('outbox_failed',{outboxId:item.id,jobId:item.jobId,error:(error as Error).message},item.creatorId);}
      }
    }finally{this.flushing=false;}
  }
  private recordId(messageId:string|undefined,platformMessageId:string,creatorId:string){if(!messageId)return;const m=this.store.get<Message>('message',messageId);if(m){m.platformMessageId=platformMessageId;this.store.put('message',m.id,m,creatorId);}}
  private recordOffer(conversationId:string,messageId:string,ppvMessagePublicId:string,unitAmountGross:number,currency:string){
    const conv=this.engine.conversation(conversationId),offer=normalizeState(conv.state).offers!.find(o=>o.messageId===messageId);
    if(offer){offer.externalId=ppvMessagePublicId;offer.unitAmountGross=unitAmountGross;offer.currency=currency;this.store.put('conversation',conv.id,conv,conv.creatorId);}
  }
}

export function createStackedClient(key:string|undefined,fetchImpl:typeof fetch=fetch,baseUrl='https://api.stacked.com'){
  return key?new StackedClient(baseUrl,()=>key,(url,init)=>fetchImpl(url,init)):undefined;
}
export type {Creator};
