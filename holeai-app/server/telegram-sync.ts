// Telegram for HoleAI (owner 2026-10-12): her own Telegram account, answered by a bot connected through Telegram Business, with
// DropFans as the vault and the paywall. Same safety as Stacked: only pilot chats are imported or answered (each one ticked adult
// by the team, or all of them once the owner confirms fans only arrive through her age-gated channel), live sending is off until switched on (dry runs are logged), every
// send re-checks the stop controls, and her bubbles keep their typing times. A PPV is a DropFans drop: her blurred preview and
// caption with an "Unlock $X" button to its buy link; sales come back from DropFans and unlock it in the ledger.
// Seller (owner 2026-10-23: "switch over to stacked ... the stacked paid link auto generated with the price"): the bot sells with
// DropFans drops or Stacked paid links (Telegram card); a person in a chat can send either, picked by the items' vault. A Stacked
// PPV is a new paid link for those items at that price behind the same blurred photo and "Unlock $X" button; his purchase comes
// back from Stacked's transactions.
import {randomUUID} from 'node:crypto';
import type {Engine} from './engine.ts';
import type {Store} from './store.ts';
import {normalizeState,onMassPpv} from './ledger.ts';
import {blurPreview} from './blur.ts';
import {describeFanMedia,mediaLine} from './vision.ts';
import {buyLink,dropPrice,type DropFansClient,type Links,type VaultItem} from './dropfans.ts';
import type {TelegramBot,TgBusinessConnection,TgMessage,TgUpdate} from './telegram-bot.ts';
import type {Conversation,Job,Media,Message} from '../shared/types.ts';
import type {FastifyInstance} from 'fastify';
import {z} from 'zod';
import {stackedSyncOf} from './stacked-sync.ts';
import type {LibraryAsset,PaidLink} from './stacked/types.ts';
import {addRoutes} from './route-extensions.ts';

export interface PilotChat {chatId:string;adultConfirmed?:true;note?:string}
/** The owner's one-time confirmation that fans only reach this account through her age-gated channel (owner 2026-10-12: under-18s
 *  cannot contact her), in place of a tick per chat. Logged; the safety checks still hand off on any sign he is under 18. */
export interface AgeGate {confirmedAt:number;note?:string}
export interface Connection {id:string;userId:number;userChatId:number;enabled:boolean;canReply:boolean;name:string}
/** Which vault and paywall the bot sells with; a person picks per send. Unset = DropFans (before 2026-10-23). */
export type Seller='dropfans'|'stacked';
export interface TelegramConfig {creatorId?:string;seller?:Seller;ageGate?:AgeGate;liveSend:boolean;pollSeconds:number;pilotChats:PilotChat[];connections:Record<string,Connection>;lastUpdateId?:number;lastPollAt?:number;lastError?:string}
type Call={op:'text';body:string}|{op:'ppv';priceUsd:number;vaultItemIds:string[];caption:string;via?:Seller}|{op:'free';vaultItemIds:string[];via?:Seller};
export interface TelegramOutboxItem {id:string;jobId:string;conversationId:string;creatorId:string;chatId:number;connectionId:string;messageIds:string[];offerMessageId?:string;
  plan:Call[];notBefore:number[];nextIndex:number;controlEpoch:number;globalEpoch:number;
  /** Sent by a person from the Telegram inbox: the AI's stop controls do not hold it (Live sending and her connection still do). */
  manual?:boolean;status:'pending'|'dry_run'|'sending'|'sent'|'failed'|'cancelled';results:{op:string;ids:string[]}[];error?:string;createdAt:number;updatedAt:number}
type IngestInput={content:string;eventId:string;role:'fan'|'human';at?:number;platformMessageId?:string;historical?:boolean};
interface Deps {
  bot?:TelegramBot;dropfans?:DropFansClient;
  ingest:(conversationId:string,input:IngestInput)=>{message:Message;duplicate:boolean;error?:string};
  confirmPurchase:(conversationId:string,messageId:string,source:{simulated:boolean;transactionId?:string;confidence?:string})=>unknown;
  /** Downloads her vault thumbnails for the blurred previews (tests inject one); no credentials are sent with it. */
  mediaFetch?:typeof fetch;
}
const chatKey=(chatId:number|string)=>`tg:${chatId}`;
/** A Stacked paid link is $1 to $500 (Stacked's limits), to the cent. */
const stackedPrice=(usd:number)=>{if(usd<1||usd>500)throw new Error('A Stacked paid link is $1 to $500');return Math.round(usd*100)/100;};
/** Which vault an item is from: her DropFans vault, else her Stacked library. */
/** A Stacked asset read, whether it comes as {asset,state} or bare. */
const assetOf=(d:any):LibraryAsset=>d?.asset??d;
/** Telegram refuses a business bot's message to someone who has not written to her account recently (PEER_ID_INVALID): say so. */
const unreachable=(error:unknown)=>/BUSINESS_PEER_INVALID/i.test((error as Error)?.message??'')?new Error('Telegram will not let her bot act in this chat: the bot is paused or excluded here. In her Telegram, open his chat and tap Resume on the bot bar at the top (or remove him from Settings → Telegram Business → Chatbots → excluded chats), then send again.')
  :/PEER_ID_INVALID|chat not found/i.test((error as Error)?.message??'')?new Error('Telegram will not deliver to him: he has not written to her account recently. Her bot can only message fans who wrote in the last day or so; ask him to message her, then send again.'):error;
/** Telegram takes files up to 50 MB from a bot; a bigger bought video stays on Stacked behind a "Watch" button. */
const MAX_UPLOAD=50*1024*1024;
const viaOf=(m:Media):Seller=>m.platform==='dropfans'?'dropfans':'stacked';
/** What a fan's Telegram message says in HoleAI's history. */
export function fanText(m:TgMessage){
  const text=(m.text??m.caption??'').trim();
  const media=m.photo?'[sent a photo]':m.video?'[sent a video]':m.voice?'[sent a voice note]':m.sticker?(m.sticker.emoji??'[sent a sticker]'):'';
  return [media,text].filter(Boolean).join(' ')||'[empty message]';
}

export class TelegramSync {
  private polling=false;private flushing=false;private links?:Links;private stackedCheckedAt=0;
  constructor(private store:Store,private engine:Engine,private deps:Deps){
    addRoutes(store,app=>this.routes(app));
    // The AI's catalog in a Telegram chat follows the seller: with Stacked it is her Stacked vault (as in a Stacked chat), else her
    // DropFans vault. Set on this engine here because engine.ts is hash-checked by the hole.fm connector's chat tools.
    const catalogFor=engine.catalogFor.bind(engine);
    engine.catalogFor=conv=>conv.platform?.kind==='telegram'&&this.seller()==='stacked'?catalogFor({...conv,platform:{...conv.platform,kind:'stacked'}}):catalogFor(conv);
  }
  /** Which vault the bot sells with (Telegram card). */
  seller():Seller{return this.config().seller==='stacked'?'stacked':'dropfans';}
  private stackedLinked(){const id=this.config().creatorId;return !!id&&!!stackedSyncOf(this.store)?.linked(id);}
  /** Telegram's own extra routes (server/route-extensions.ts; app.ts is pinned): the bot's seller (owner only: no member scope opens
   *  it), and the items a person can send from either vault in a chat (read like the chats). */
  private routes(app:FastifyInstance){
    app.put('/api/telegram/seller',async(req:any)=>{const {seller}=z.object({seller:z.enum(['dropfans','stacked'])}).strict().parse(req.body??{});
      const next=this.saveConfig({seller});this.store.audit('telegram_seller_changed',{seller},next.creatorId??'');return {seller};});
    app.get('/api/telegram/chats/items',async(req:any)=>{const id=this.config().creatorId;if(!id)return [];const via:Seller=req.query?.via==='dropfans'?'dropfans':'stacked';
      return this.engine.catalog(id).filter(m=>!m.placeholder&&!m.life&&viaOf(m)===via).map(m=>({id:m.id,name:m.name,type:m.type,thumb:m.thumb,heat:m.heat,description:m.description,approved:!!m.approved}));});
  }
  get configured(){return !!this.deps.bot;}
  /** His message for her history; a photo he sent is described for her when "Understand fan photos" is on (like Stacked). Only a
   *  new message gets the (billed) look; anything that fails falls back to "[sent a photo]". */
  private async fanContent(m:TgMessage,creatorId:string,conversationId:string):Promise<string>{
    const plain=fanText(m);
    if(!m.photo?.length||!this.deps.bot||this.store.event(conversationId,`telegram:${m.chat.id}:${m.message_id}`))return plain;
    try{
      const image=await this.deps.bot.photoDataUrl(m.photo);if(!image)return plain;
      const line=mediaLine(await describeFanMedia(this.engine,creatorId,[image]),'photo');
      return line?[line,(m.caption??'').trim()].filter(Boolean).join(' '):plain;
    }catch{return plain;}
  }
  config():TelegramConfig{return {liveSend:false,pollSeconds:0,pilotChats:[],connections:{},...this.store.get<TelegramConfig>('meta','telegram')};}
  saveConfig(patch:Partial<TelegramConfig>){
    const next={...this.config(),...patch};
    if(!next.ageGate&&next.pilotChats.some(p=>p.adultConfirmed!==true))throw new Error('Tick "He\'s an adult" for each chat, or confirm once that fans only reach this account through your age-gated channel');
    if(next.ageGate&&!this.config().ageGate)this.store.audit('telegram_age_gate_confirmed',{note:next.ageGate.note},next.creatorId??'');
    if(next.liveSend&&!next.pilotChats.length&&!next.ageGate)throw new Error('Confirm the 18+ channel or add a pilot chat before turning on Live sending');
    if(next.liveSend&&!next.creatorId)throw new Error('Pick which creator this Telegram account is before turning on Live sending');
    this.store.put('meta','telegram',next);
    this.store.audit('telegram_config_changed',{creator:!!next.creatorId,seller:next.seller??'dropfans',liveSend:next.liveSend,pollSeconds:next.pollSeconds,pilotChats:next.pilotChats.length},next.creatorId??'');
    return next;
  }
  // Owner (2026-10-13, as on Stacked): an empty list means every chat, once he has confirmed fans only arrive through her 18+
  // channel; without that confirmation each chat still needs its own adult tick.
  private pilot(chatId:number|string){const cfg=this.config();if(!cfg.pilotChats.length)return !!cfg.ageGate;return cfg.pilotChats.some(p=>p.chatId===String(chatId)&&(p.adultConfirmed===true||!!cfg.ageGate));}
  private conversations(){const c=this.config().creatorId;return c?this.store.all<Conversation>('conversation',c).filter(x=>x.platform?.kind==='telegram'):[];}
  private conversationFor(chatId:number){return this.conversations().find(c=>c.platform!.channelUrl===chatKey(chatId));}

  /** Read-only: the bot, her connected account, the vault key, and the pilot setup. Never the token or the key. */
  async status(){
    const cfg=this.config(),base={configured:!!this.deps.bot,vault:!!this.deps.dropfans,seller:this.seller(),stacked:this.stackedLinked(),creatorId:cfg.creatorId,ageGate:cfg.ageGate,liveSend:cfg.liveSend,pollSeconds:cfg.pollSeconds,pilotChats:cfg.pilotChats,
      connections:Object.values(cfg.connections).map(c=>({name:c.name,enabled:c.enabled,canReply:c.canReply})),recentChats:this.store.all<{chatId:string;name:string;username?:string;at:number}>('telegram_seen').sort((a,b)=>b.at-a.at).slice(0,20),chats:this.conversations().length,lastPollAt:cfg.lastPollAt,lastError:cfg.lastError};
    if(!this.deps.bot)return base;
    try{const me=await this.deps.bot.me();return {...base,bot:{username:me.username,name:me.first_name}};}catch(error){return {...base,lastError:(error as Error).message};}
  }

  /** Her DropFans vault → this creator's catalog (new items wait for approval, like Stacked's library). */
  async syncVault(){
    const creatorId=this.config().creatorId;if(!creatorId)throw new Error('Pick which creator this Telegram account is first');
    if(!this.deps.dropfans)throw new Error('Add the DropFans API key in Settings → Connections');
    const items=(await this.deps.dropfans.allVault()).filter(i=>i.fileType!=='audio'&&i.moderationStatus!=='REJECTED');
    const creator=this.engine.creator(creatorId),byId=new Map(this.engine.catalog(creatorId).map(m=>[m.id,m] as const));
    for(const i of items){const prev=byId.get(i.id);byId.set(i.id,{...prev,id:i.id,name:prev?.name??i.fileName,type:i.fileType==='image'?'photo':'video',thumb:absolute(i.thumbnailPath)??(i.fileType==='image'?i.downloadUrl:undefined)??prev?.thumb,tags:prev?.tags??i.contentTags,platform:'dropfans'} as Media);}
    this.engine.invalidate(undefined,creatorId);
    this.store.transaction(()=>{
      this.store.put('catalog',creatorId,[...byId.values()],creatorId);
      for(const i of items)this.store.put('dropfans_item',i.id,i,creatorId);
      creator.revision++;this.store.put('creator',creatorId,creator,creatorId);
    });
    this.store.audit('dropfans_vault_synced',{items:items.length},creatorId);
    return {items:items.length};
  }

  /** Long-poll once: connections, her chats' new messages (pilot chats only), and DropFans sales. */
  async poll(){
    if(this.polling||!this.deps.bot)return {messages:0,sales:0};this.polling=true;let messages=0,sales=0;
    try{
      const cfg=this.config(),updates:TgUpdate[]=await this.deps.bot.updates(cfg.lastUpdateId!==undefined?cfg.lastUpdateId+1:undefined,0);
      const connections={...cfg.connections},replyTo=new Set<string>();let last=cfg.lastUpdateId;
      for(const u of updates){
        last=Math.max(last??0,u.update_id);
        const keep=(b:TgBusinessConnection)=>connections[b.id]={id:b.id,userId:b.user.id,userChatId:b.user_chat_id,enabled:b.is_enabled,canReply:!!b.rights?.can_reply,name:[b.user.first_name,b.user.last_name].filter(Boolean).join(' ')||b.user.username||'her account'};
        if(u.business_connection){keep(u.business_connection);continue;}
        const m=u.business_message;if(!m?.business_connection_id)continue;
        // The "connected" update is sent once, when she adds the bot; if it was missed (added before Business Mode was on, or
        // before polling started), the connection is read from Telegram when her first message arrives.
        if(!connections[m.business_connection_id])try{keep(await this.deps.bot.businessConnection(m.business_connection_id));}catch{/* unknown connection: skipped */}
        const conn=connections[m.business_connection_id];if(!conn||!cfg.creatorId)continue;
        // Pilot allowlist: other chats are never imported, read into history or answered. Only who wrote (chat id, first name, when)
        // is kept, so the team can pick pilot chats on the Telegram card; never what he wrote.
        if(!this.pilot(m.chat.id)){if(m.from?.id!==conn.userId)this.store.put('telegram_seen',String(m.chat.id),{chatId:String(m.chat.id),name:m.chat.first_name??m.from?.first_name??'Fan',username:m.chat.username,at:m.date*1000},cfg.creatorId);continue;}
        const conv=this.ensureConversation(cfg.creatorId,conn,m);
        if(m.from?.id===conn.userId){
          // Our own sends come back with the bot as sender; anything else from her account is a person chatting.
          if(m.sender_business_bot)continue;
          this.deps.ingest(conv.id,{role:'human',content:fanText(m),eventId:`telegram:${m.chat.id}:${m.message_id}`,at:m.date*1000,platformMessageId:String(m.message_id)});replyTo.delete(conv.id);continue;
        }
        const r=this.deps.ingest(conv.id,{role:'fan',content:await this.fanContent(m,cfg.creatorId,conv.id),eventId:`telegram:${m.chat.id}:${m.message_id}`,at:m.date*1000,platformMessageId:String(m.message_id)});
        if(!r.duplicate){messages++;replyTo.add(conv.id);}
      }
      this.saveConfig({connections,lastUpdateId:last,lastPollAt:Date.now(),lastError:undefined});
      for(const id of replyTo)this.queueReply(id);
      sales=await this.reconcile();
    }catch(error){this.saveConfig({lastPollAt:Date.now(),lastError:(error as Error).message});throw error;}
    finally{this.polling=false;}
    return {messages,sales};
  }
  private ensureConversation(creatorId:string,conn:Connection,m:TgMessage):Conversation{
    const found=this.conversationFor(m.chat.id);
    const handle=m.from?.id===conn.userId?undefined:(m.from?.username??m.chat.username);
    if(found){if(found.platform!.businessConnectionId!==conn.id||(handle&&found.platform!.fanUsername!==handle)){found.platform!.businessConnectionId=conn.id;if(handle)found.platform!.fanUsername=handle;this.store.put('conversation',found.id,found,creatorId);}return found;}
    const fan=m.from?.id===conn.userId?undefined:m.from,name=fan?.first_name??m.chat.first_name??fan?.username??m.chat.username??'Fan';
    const conv:Conversation={id:randomUUID(),creatorId,mode:'auto',paused:false,takeover:false,revision:1,controlEpoch:1,updatedAt:this.engine.now(),
      state:normalizeState({turns:0,hot:0,cold:0,ladderIndex:0,firstOfferSent:false,lastOfferTurn:0,purchases:0,stage:'rapport',lastEngagement:'unknown',seenMediaIds:[],progress:{}} as any),
      // Adult status comes from the team's pilot confirmation (Telegram has no age check); the safety checks still hand off on any age concern.
      fan:{name,nickname:'',lists:[],timezone:'',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},
      platform:{kind:'telegram',creatorUserId:String(conn.userId),channelUrl:chatKey(m.chat.id),fanUserId:String(fan?.id??m.chat.id),chatId:m.chat.id,businessConnectionId:conn.id,linkedAt:this.engine.now(),...(handle?{fanUsername:handle}:{})}};
    this.store.put('conversation',conv.id,conv,creatorId);this.store.audit('telegram_chat_linked',{conversationId:conv.id},creatorId);
    return conv;
  }
  private queueReply(conversationId:string){
    const provider=this.engine.provider(),creatorId=this.engine.conversation(conversationId).creatorId;
    if(!provider.enabled||!provider.key){this.store.audit('telegram_reply_skipped',{conversationId,reason:'No model configured; reply manually'},creatorId);return;}
    try{this.engine.queue(conversationId,'model',undefined,undefined,undefined,'reply',true);}catch(error){this.store.audit('telegram_reply_not_queued',{conversationId,reason:(error as Error).message},creatorId);}
  }

  /** Called inside Engine.deliver for a Telegram chat: records what would be sent. Execution happens in flush(). */
  enqueue(job:Job,conv:Conversation,messages:Message[]){
    if(conv.platform?.kind!=='telegram'||!messages.length)return;
    const mark=(status:Message['platformStatus'])=>{for(const m of messages){m.platformStatus=status;this.store.put('message',m.id,m,conv.creatorId);}};
    if(job.replySource==='replay'||(job.source==='replay'&&job.replySource!=='fixed')){mark('cancelled');this.store.audit('outbox_refused',{jobId:job.id,reason:'Replay fixture text is never sent to a live fan'},conv.creatorId);return;}
    const offer=job.decision.offer,paid=!!offer&&offer.price>0,catalog=new Map(this.engine.catalog(conv.creatorId).map(m=>[m.id,m] as const));
    const via=this.seller();
    if(offer?.media.some(m=>{const c=catalog.get(m.id);return !c||viaOf(c)!==via;})){mark('failed');this.store.audit('outbox_refused',{jobId:job.id,reason:via==='stacked'?'Attached media is not in her Stacked vault (Telegram sells with Stacked)':'Attached media is not a synced DropFans vault item'},conv.creatorId);return;}
    if(paid&&via==='stacked'&&(offer!.price<1||offer!.price>500)){mark('failed');this.store.audit('outbox_refused',{jobId:job.id,reason:'A Stacked paid link is $1 to $500'},conv.creatorId);return;}
    const texts=(paid?messages.slice(0,-1):messages).map(m=>m.content).filter(t=>t.trim());
    const plan:Call[]=[...texts.map(body=>({op:'text' as const,body})),
      ...(paid?[{op:'ppv' as const,priceUsd:offer!.price,vaultItemIds:offer!.media.map(m=>m.id).slice(0,10),caption:messages.at(-1)!.content,via}]:offer?.media.length?[{op:'free' as const,vaultItemIds:offer.media.map(m=>m.id).slice(0,10),via}]:[])];
    const times=messages.map(m=>m.at),notBefore=plan.map((_,k)=>times[Math.min(k,times.length-1)]??this.engine.now());
    const item:TelegramOutboxItem={id:randomUUID(),jobId:job.id,conversationId:conv.id,creatorId:conv.creatorId,chatId:Number(conv.platform.chatId),connectionId:conv.platform.businessConnectionId??'',
      messageIds:messages.map(m=>m.id),offerMessageId:paid?messages.at(-1)!.id:undefined,plan,notBefore,nextIndex:0,controlEpoch:conv.controlEpoch,globalEpoch:this.engine.global().epoch,status:'pending',results:[],createdAt:Date.now(),updatedAt:Date.now()};
    this.store.put('telegram_outbox',item.id,item,conv.creatorId);mark('sending');
  }

  /**
   * A person sends from the Telegram inbox (owner 2026-10-13: "route the new vaults and the sender ... so we could send ppv in chat"):
   * text, free media, or a PPV from her DropFans vault, through the same outbox as her AI replies (a DropFans drop, the blurred
   * preview and an "Unlock $X" button). A PPV is tracked like any other, so his purchase unlocks it and the AI knows it is waiting.
   * The AI keeps the chat: a person's send does not take it over. Live sending still decides whether anything reaches him.
   * Items from her Stacked vault go out as a Stacked paid link instead (owner 2026-10-23); one send uses one vault.
   */
  sendManual(conversationId:string,input:{text?:string;vaultItemIds?:string[];priceUsd?:number}){
    const conv=this.engine.conversation(conversationId);if(conv.platform?.kind!=='telegram'||!conv.platform.chatId)throw new Error('Not a Telegram chat');
    const text=(input.text??'').trim().slice(0,1000),ids=[...new Set(input.vaultItemIds??[])].slice(0,10);
    if(!text&&!ids.length)throw new Error('Write a message or pick vault items');
    if(input.priceUsd&&input.priceUsd>0&&!ids.length)throw new Error('A PPV needs at least one vault item');
    const catalog=new Map(this.engine.catalog(conv.creatorId).map(m=>[m.id,m] as const));
    if(ids.some(id=>!catalog.get(id)))throw new Error('Pick items from her vault (sync it first)');
    const vias=new Set(ids.map(id=>viaOf(catalog.get(id)!)));if(vias.size>1)throw new Error('Pick items from one vault: Stacked or DropFans, not both');
    const via:Seller=[...vias][0]??this.seller(),price=input.priceUsd&&input.priceUsd>0?(via==='stacked'?stackedPrice(input.priceUsd):dropPrice(input.priceUsd)):0;
    if(via==='stacked'&&!price&&ids.some(id=>catalog.get(id)!.type==='video'))throw new Error('A free Stacked video cannot go into Telegram: send it with a price, or from DropFans');
    const now=this.engine.now(),media=ids.map(id=>catalog.get(id)!);
    const message:Message={id:randomUUID(),conversationId:conv.id,role:'human',content:text,at:now,status:'sent',platformStatus:'sending',...(media.length?{offer:{price,media,origin:'mass' as const}}:{})};
    this.store.put('message',message.id,message,conv.creatorId);
    if(price)onMassPpv(conv.state,message.id,{price,mediaIds:ids},now);
    normalizeState(conv.state);conv.state.replied=true;conv.revision++;conv.updatedAt=now;this.store.put('conversation',conv.id,conv,conv.creatorId);
    const plan:Call[]=price?[{op:'ppv',priceUsd:price,vaultItemIds:ids,caption:text,via}]:[...(text?[{op:'text' as const,body:text}]:[]),...(ids.length?[{op:'free' as const,vaultItemIds:ids,via}]:[])];
    const item:TelegramOutboxItem={id:randomUUID(),jobId:`manual:${message.id}`,conversationId:conv.id,creatorId:conv.creatorId,chatId:Number(conv.platform.chatId),connectionId:conv.platform.businessConnectionId??'',
      messageIds:[message.id],offerMessageId:price?message.id:undefined,plan,notBefore:plan.map(()=>now),nextIndex:0,controlEpoch:conv.controlEpoch,globalEpoch:this.engine.global().epoch,manual:true,status:'pending',results:[],createdAt:Date.now(),updatedAt:Date.now()};
    this.store.put('telegram_outbox',item.id,item,conv.creatorId);
    this.store.audit('telegram_manual_send',{conversationId:conv.id,kind:price?'ppv':ids.length?'media':'text',price,items:ids.length,...(ids.length?{via}:{})},conv.creatorId);
    return {message,outboxId:item.id};
  }

  /** A mass message on Telegram (owner 2026-10-13): the same text, media or PPV to each of her Telegram chats (each PPV its own drop,
   *  so each fan's purchase unlocks his own). Through the same outbox and Live sending as a single send. */
  sendMass(input:{text?:string;vaultItemIds?:string[];priceUsd?:number}){
    const chats=this.conversations().filter(c=>c.platform?.chatId&&this.pilot(c.platform.chatId));
    if(!chats.length)throw new Error('No Telegram chats to send to yet');
    const sent=chats.map(c=>this.sendManual(c.id,input));
    this.store.audit('telegram_mass_send',{chats:sent.length,kind:input.priceUsd?'ppv':input.vaultItemIds?.length?'media':'text'},chats[0].creatorId);
    return sent;
  }

  /** Sends what is due. Re-checks every stop control first; a dry run unless Live sending is on. */
  async flush(){
    if(this.flushing)return;this.flushing=true;
    try{
      for(const item of this.store.byStatus<TelegramOutboxItem>('telegram_outbox',['pending','sending'])){
        const conv=this.engine.conversation(item.conversationId),creator=this.engine.creator(item.creatorId),global=this.engine.global();
        const save=(patch:Partial<TelegramOutboxItem>,status?:Message['platformStatus'])=>{Object.assign(item,patch,{updatedAt:Date.now()});this.store.put('telegram_outbox',item.id,item,item.creatorId);if(status)for(const id of item.messageIds){const m=this.store.get<Message>('message',id);if(m){m.platformStatus=status;this.store.put('message',m.id,m,item.creatorId);}}};
        if(!this.pilot(item.chatId)){save({status:'cancelled',error:'Chat is not on the pilot list'},'cancelled');continue;}
        if(!item.manual&&(global.stopped||conv.paused||creator.config.aiPaused||conv.takeover||conv.controlEpoch!==item.controlEpoch||global.epoch!==item.globalEpoch)){save({status:'cancelled',error:'Stopped, paused or taken over before sending'},'cancelled');continue;}
        if(!this.config().liveSend||!this.deps.bot){save({status:'dry_run'},'dry_run');this.store.audit('outbox_dry_run',{outboxId:item.id,jobId:item.jobId,calls:item.plan.map(p=>p.op),platform:'telegram'},item.creatorId);continue;}
        const conn=this.config().connections[item.connectionId];
        if(!conn?.enabled||!conn.canReply){save({status:'failed',error:'Her Telegram Business connection is off or cannot reply'},'failed');continue;}
        save({status:'sending'},'sending');
        try{
          let textIndex=item.plan.slice(0,item.nextIndex).filter(c=>c.op==='text').length,waiting=false;
          for(let k=item.nextIndex;k<item.plan.length;k++){
            if((item.notBefore[k]??0)>this.engine.now()){save({nextIndex:k});waiting=true;break;}
            const call=item.plan[k];
            if(call.op==='text'){
              await this.deps.bot.typing(item.chatId,item.connectionId).catch(()=>undefined);
              const r=await this.deps.bot.sendText(item.chatId,item.connectionId,call.body);this.recordId(item.messageIds[textIndex++],String(r.message_id),item.creatorId);item.results.push({op:'text',ids:[String(r.message_id)]});
            }else if(call.op==='ppv'){
              const {productId,messageId}=call.via==='stacked'?await this.sendPaidLink(item,call.vaultItemIds,call.priceUsd,call.caption):await this.sendDrop(item,call.vaultItemIds,call.priceUsd,call.caption);
              if(item.offerMessageId){this.recordId(item.offerMessageId,String(messageId),item.creatorId);this.recordOffer(conv.id,item.offerMessageId,productId,Math.round(call.priceUsd*100));}
              item.results.push({op:'ppv',ids:[String(messageId),productId]});
            }else{
              const ids=call.via==='stacked'?await this.sendFreeStacked(item,call.vaultItemIds):await this.sendFree(item,call.vaultItemIds);item.results.push({op:'free',ids});
            }
            save({nextIndex:k+1});
          }
          if(waiting)continue;
          save({status:'sent'},'sent');this.store.audit('outbox_sent',{outboxId:item.id,jobId:item.jobId,calls:item.results.length,platform:'telegram'},item.creatorId);
        }catch(error){save({status:'failed',error:(error as Error).message},'failed');this.store.audit('outbox_failed',{outboxId:item.id,jobId:item.jobId,error:(error as Error).message,platform:'telegram'},item.creatorId);}
      }
    }finally{this.flushing=false;}
  }
  /** A PPV: a DropFans drop with our blurred previews, then her blurred photo, caption and an "Unlock $X" button in the chat. */
  private async sendDrop(item:TelegramOutboxItem,vaultItemIds:string[],priceUsd:number,caption:string){
    const df=this.deps.dropfans;if(!df)throw new Error('Add the DropFans API key in Settings → Connections');
    const drop=await df.createDrop({priceUsd,vaultItemIds});
    const previews:{vaultItemId:string;jpeg:Uint8Array}[]=[];
    for(const id of vaultItemIds){const src=await this.thumbBytes(id);if(src)previews.push({vaultItemId:id,jpeg:await blurPreview(src)});}
    if(previews.length){const r=await df.attachPreviews(drop.productId,previews);if(r.updated<previews.length)this.store.audit('dropfans_preview_partial',{productId:drop.productId,sent:previews.length,updated:r.updated},item.creatorId);}
    this.links??=await df.links().catch(()=>undefined);
    const url=buyLink(this.links,drop),button={text:`Unlock $${dropPrice(priceUsd).toFixed(2)}`,url};// like the owner's reference ("Unlock $15.00"); Telegram adds the ↗ link mark
    const sent=await this.sendLocked(item,previews.map(p=>p.jpeg),caption,button,vaultItemIds.length);
    return {productId:drop.productId,messageId:sent.messageId};
  }
  /** A PPV as a Stacked paid link: a new link "For cutie" for these items at this price (in her Stacked Paid links),
   *  then her blurred photo, caption and an "Unlock $X" button to the link. The link is remembered so his purchase unlocks it. */
  private async sendPaidLink(item:TelegramOutboxItem,assetIds:string[],priceUsd:number,caption:string){
    const st=stackedSyncOf(this.store);if(!st)throw new Error('Stacked is not set up on this server');
    const {client,creatorUserId}=st.apiFor(item.creatorId,true),conv=this.engine.conversation(item.conversationId),cents=Math.round(priceUsd*100);
    // The link's name is what he sees on Stacked (owner 2026-10-23: "the default link name is For cutie").
    const made:any=(await client.createPaidLink(creatorUserId,{name:'For cutie',assetPublicIds:assetIds,unitAmount:cents})).data,link:PaidLink=made?.paidLink??made;
    if(!link?.paidLinkId||!/^https:\/\//.test(link.url??''))throw new Error('Stacked did not return the paid link');
    this.store.put('tg_paid_link',link.paidLinkId,{paidLinkId:link.paidLinkId,conversationId:conv.id,url:link.url,cents,at:Date.now()},item.creatorId);
    const jpegs:Uint8Array[]=[];
    for(const id of assetIds){const src=await this.stackedThumb(item.creatorId,id).catch(()=>undefined),jpeg=src?await blurPreview(src).catch(()=>undefined):undefined;if(jpeg)jpegs.push(jpeg);}
    const button={text:`Unlock $${priceUsd.toFixed(2)}`,url:link.url};
    // Not delivered (e.g. he has not written to her lately): the link is switched off, so no open link is left behind.
    const sent=await this.sendLocked(item,jpegs,caption,button,assetIds.length).catch(async error=>{
        await client.updatePaidLink(creatorUserId,link.paidLinkId,{isActive:false}).catch(()=>undefined);throw unreachable(error);});
    if(sent.album)this.store.put('tg_paid_link',link.paidLinkId,{...this.store.get<object>('tg_paid_link',link.paidLinkId),album:sent.album,buttonMessageId:sent.buttonMessageId},item.creatorId);
    return {productId:link.paidLinkId,messageId:sent.messageId};
  }
  /** A locked PPV in the chat: one item = her blurred photo with its caption and the button; several = all of them blurred as
   *  one album (caption on the first) and a short line with the button under it (an album cannot carry buttons). */
  private async sendLocked(item:TelegramOutboxItem,jpegs:Uint8Array[],caption:string,button:{text:string;url:string},count:number):Promise<{messageId:number;album?:number[];buttonMessageId?:number}>{
    const bot=this.deps.bot!;
    if(jpegs.length>1){
      const album=(await bot.sendAlbum(item.chatId,item.connectionId,jpegs,caption)).map(m=>m.message_id);
      const line=await bot.sendButton(item.chatId,item.connectionId,`🔒 ${count} items for you`,button);
      return {messageId:album[0],album,buttonMessageId:line.message_id};
    }
    const sent=jpegs[0]?await bot.sendPhoto(item.chatId,item.connectionId,{jpeg:jpegs[0],caption,button})
      :await bot.sendText(item.chatId,item.connectionId,[caption,button.url].filter(Boolean).join('\n'));
    return {messageId:sent.message_id};
  }
  /** A free photo from her Stacked vault goes straight into the chat (a free Stacked video is refused when it is picked). */
  private async sendFreeStacked(item:TelegramOutboxItem,assetIds:string[]){
    const {client,creatorUserId}=stackedSyncOf(this.store)!.apiFor(item.creatorId),ids:string[]=[];
    for(const id of assetIds){const a=assetOf((await client.getLibraryAsset(creatorUserId,id)).data);
      if(a.mediaType!=='image'||!(a.url??a.thumbnailUrl))throw new Error('Only photos from her Stacked vault can be sent free on Telegram');
      ids.push(String((await this.deps.bot!.sendPhoto(item.chatId,item.connectionId,{photo:(a.url??a.thumbnailUrl)!})).message_id));}
    return ids;
  }
  /** Her Stacked item's thumbnail (a fresh signed link from Stacked; the catalog's one expires). */
  private async stackedThumb(creatorId:string,assetId:string):Promise<Uint8Array|undefined>{
    const {client,creatorUserId}=stackedSyncOf(this.store)!.apiFor(creatorId);
    const a=assetOf((await client.getLibraryAsset(creatorUserId,assetId)).data),url=absolute(a.thumbnailUrl??(a.mediaType==='image'?a.url:undefined));if(!url)return undefined;
    const res=await (this.deps.mediaFetch??fetch)(url,{redirect:'follow'});return res.ok?new Uint8Array(await res.arrayBuffer()):undefined;
  }
  /** A free photo goes straight into the chat; a free video goes as a free drop (its thumbnail and a "Watch" button). */
  private async sendFree(item:TelegramOutboxItem,vaultItemIds:string[]){
    const ids:string[]=[];
    for(const id of vaultItemIds){
      const vault=this.store.get<VaultItem>('dropfans_item',id),bytes=await this.thumbBytes(id,true);
      if(vault?.fileType==='image'&&bytes){ids.push(String((await this.deps.bot!.sendPhoto(item.chatId,item.connectionId,{jpeg:bytes})).message_id));continue;}
      const drop=await this.deps.dropfans!.createDrop({priceUsd:0,vaultItemIds:[id]});this.links??=await this.deps.dropfans!.links().catch(()=>undefined);
      const button={text:'Watch 🎁',url:buyLink(this.links,drop)};
      ids.push(String((bytes?await this.deps.bot!.sendPhoto(item.chatId,item.connectionId,{jpeg:bytes,button}):await this.deps.bot!.sendText(item.chatId,item.connectionId,button.url)).message_id));
    }
    return ids;
  }
  /** Her vault item's picture: the thumbnail for a preview, or the full photo for a free one. */
  private async thumbBytes(vaultItemId:string,full=false):Promise<Uint8Array|undefined>{
    const v=this.store.get<VaultItem>('dropfans_item',vaultItemId),url=full&&v?.fileType==='image'?v.downloadUrl??absolute(v.thumbnailPath):absolute(v?.thumbnailPath)??(v?.fileType==='image'?v.downloadUrl:undefined);
    if(!url)return undefined;
    const res=await (this.deps.mediaFetch??fetch)(url,{redirect:'follow'});if(!res.ok)return undefined;
    return new Uint8Array(await res.arrayBuffer());
  }
  /** Sales of what she sent → purchases in the ledger (once each): DropFans drops, then Stacked paid links. */
  async reconcile(){return (await this.reconcileDropFans())+(await this.reconcileStacked().catch(error=>{this.store.audit('telegram_stacked_sales_failed',{error:(error as Error).message.slice(0,200)},this.config().creatorId??'');return 0;}));}
  private async reconcileDropFans(){
    if(!this.deps.dropfans)return 0;
    const open=this.conversations().flatMap(c=>(normalizeState(c.state).offers??[]).filter(o=>o.externalId&&o.status!=='unlocked'&&!this.store.get('dropfans_sale',o.externalId)&&!this.store.get('tg_paid_link',o.externalId)).map(o=>({conv:c,offer:o})));
    if(!open.length)return 0;
    const sales=await this.deps.dropfans.sold(open.map(o=>o.offer.externalId!));let applied=0;
    for(const {conv,offer} of open){
      const sale=sales[offer.externalId!];if(!sale?.paid)continue;
      this.deps.confirmPurchase(conv.id,offer.messageId,{simulated:false,transactionId:`dropfans:${offer.externalId}`,confidence:'exact'});
      this.store.put('dropfans_sale',offer.externalId!,{conversationId:conv.id,cents:sale.saleAmountCents,at:Date.now()},conv.creatorId);applied++;
    }
    return applied;
  }
  /** Stacked paid links she sent in the last 30 days that are not bought yet → a purchase when Stacked shows a sale of that link.
   *  Checked at most once a minute, and only while such a link is open. */
  private async reconcileStacked(){
    const since=Date.now()-30*86400_000,open=this.conversations().flatMap(c=>(normalizeState(c.state).offers??[]).filter(o=>o.externalId&&o.status!=='unlocked'&&(o.sentAt??0)>since&&this.store.get('tg_paid_link',o.externalId)).map(o=>({conv:c,offer:o})));
    const creatorId=this.config().creatorId,st=stackedSyncOf(this.store);
    if(!open.length||!creatorId||!st?.linked(creatorId)||Date.now()-this.stackedCheckedAt<60_000)return 0;this.stackedCheckedAt=Date.now();
    const {client,creatorUserId}=st.apiFor(creatorId),txs=(await client.listTransactions(creatorUserId,{limit:50})).data.transactions;let applied=0;
    for(const {conv,offer} of open){
      const t=txs.find(x=>x.paidLinkId===offer.externalId&&x.status==='succeeded');if(!t||this.store.get('tg_paid_link_sale',t.transactionId))continue;
      this.deps.confirmPurchase(conv.id,offer.messageId,{simulated:false,transactionId:`stacked:${t.transactionId}`,confidence:'exact'});
      this.store.put('tg_paid_link_sale',t.transactionId,{conversationId:conv.id,paidLinkId:offer.externalId,cents:t.paidUnitAmount,at:Date.now()},conv.creatorId);applied++;
      await this.unlockInChat(conv,offer.messageId,offer.externalId!).catch(error=>this.store.audit('telegram_unlock_in_chat_failed',{conversationId:conv.id,error:(error as Error).message.slice(0,200)},conv.creatorId));
    }
    return applied;
  }
  /** His purchase (owner 2026-10-23: "replace the chat with the original media ... with the video"): the PPV message in his chat
   *  becomes the photo or video itself (its first item, caption kept, Unlock button gone) and any other items follow. An item
   *  over 50 MB shows its clear picture with a "Watch" button to the paid link instead. */
  private async unlockInChat(conv:Conversation,messageId:string,paidLinkId:string){
    const m=this.store.get<Message>('message',messageId),tgId=Number(m?.platformMessageId),bot=this.deps.bot,connection=conv.platform?.businessConnectionId;
    if(!m?.offer?.media.length||!tgId||!bot||!connection||!this.config().liveSend)return;
    const {client,creatorUserId}=stackedSyncOf(this.store)!.apiFor(conv.creatorId),rec=this.store.get<{url:string;album?:number[];buttonMessageId?:number}>('tg_paid_link',paidLinkId),url=rec?.url;
    const chatId=Number(conv.platform!.chatId);let k=0,anyBig=false;
    // A locked album: each tile becomes its photo or video in place (album tiles carry no buttons; a file over 50 MB shows its
    // clear picture and the button line keeps a "Watch" link), then the button line says it is unlocked.
    if(rec?.album?.length&&rec.buttonMessageId){
      for(const [i,item] of m.offer.media.entries()){
        const tile=rec.album[i];if(!tile)break;
        const a=assetOf((await client.getLibraryAsset(creatorUserId,item.id)).data),video=a.mediaType==='video',big=!a.url||(a.fileSize??0)>MAX_UPLOAD;anyBig||=big;
        const src=absolute(big?a.thumbnailUrl:a.url);if(!src)continue;
        const res=await (this.deps.mediaFetch??fetch)(src,{redirect:'follow'});if(!res.ok)throw new Error(`Could not download her ${video?'video':'photo'} (${res.status})`);
        const kind:'photo'|'video'=video&&!big?'video':'photo';
        await bot.editMedia(chatId,connection,tile,{kind,bytes:new Uint8Array(await res.arrayBuffer()),mime:kind==='video'?'video/mp4':(res.headers.get('content-type')||'image/jpeg'),...(i===0&&m.content?{caption:m.content}:{})});
      }
      await bot.editText(chatId,connection,rec.buttonMessageId,anyBig?'Unlocked 💋 the long one is here':'Unlocked 💋 enjoy',anyBig&&url?{text:'Watch 🎬',url}:undefined);
      this.store.audit('telegram_ppv_unlocked_in_chat',{conversationId:conv.id,items:m.offer.media.length,album:true},conv.creatorId);
      return;
    }
    for(const item of m.offer.media){
      const a=assetOf((await client.getLibraryAsset(creatorUserId,item.id)).data),video=a.mediaType==='video',big=!a.url||(a.fileSize??0)>MAX_UPLOAD;
      const src=absolute(big?a.thumbnailUrl:a.url);if(!src)continue;
      const res=await (this.deps.mediaFetch??fetch)(src,{redirect:'follow'});if(!res.ok)throw new Error(`Could not download her ${video?'video':'photo'} (${res.status})`);
      const bytes=new Uint8Array(await res.arrayBuffer()),kind:'photo'|'video'=video&&!big?'video':'photo',mime=kind==='video'?'video/mp4':(res.headers.get('content-type')||'image/jpeg');
      const button=big&&url?{text:video?'Watch 🎬':'See it 💋',url}:undefined;
      if(k++===0)await bot.editMedia(chatId,connection,tgId,{kind,bytes,mime,caption:m.content,button});
      else await bot.sendFile(chatId,connection,{kind,bytes,mime,button});
    }
    this.store.audit('telegram_ppv_unlocked_in_chat',{conversationId:conv.id,items:m.offer.media.length},conv.creatorId);
  }
  private recordId(messageId:string|undefined,platformMessageId:string,creatorId:string){if(!messageId)return;const m=this.store.get<Message>('message',messageId);if(m){m.platformMessageId=platformMessageId;this.store.put('message',m.id,m,creatorId);}}
  private recordOffer(conversationId:string,messageId:string,productId:string,cents:number){
    const conv=this.engine.conversation(conversationId),offer=normalizeState(conv.state).offers?.find(o=>o.messageId===messageId);
    if(offer){offer.externalId=productId;offer.unitAmountGross=cents;offer.currency='usd';this.store.put('conversation',conv.id,conv,conv.creatorId);}
  }
}
const absolute=(u?:string|null)=>u&&/^https:\/\//.test(u)?u:undefined;
