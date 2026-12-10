// Telegram for HoleAI (owner 2026-10-12): her own Telegram account, answered by a bot connected through Telegram Business, with
// DropFans as the vault and the paywall. Same safety as Stacked: only pilot chats are imported or answered (each one ticked adult
// by the team, or all of them once the owner confirms fans only arrive through her age-gated channel), live sending is off until switched on (dry runs are logged), every
// send re-checks the stop controls, and her bubbles keep their typing times. A PPV is a DropFans drop: her blurred preview and
// caption with an "Unlock $X" button to its buy link; sales come back from DropFans and unlock it in the ledger.
// Seller (owner 2026-10-23: "switch over to stacked ... the stacked paid link auto generated with the price"): the bot sells with
// DropFans drops or Stacked paid links (Telegram card); a person in a chat can send either, picked by the items' vault. A Stacked
// PPV is a new paid link for those items at that price behind the same blurred photo and "Unlock $X" button; his purchase comes
// back from Stacked's transactions.
import {spawn} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {AsyncLocalStorage} from 'node:async_hooks';
import type {Engine} from './engine.ts';
import type {Store} from './store.ts';
import {normalizeState,onMassPpv} from './ledger.ts';
import {blurPreview} from './blur.ts';
import {describeFanMedia,describeVaultItem,mediaLine} from './vision.ts';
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
/** tg-accounts-1111 (owner 2026-11-11: the second model sells on "Both telegram and stacked"): another model's Telegram account
 *  on the same bot. Which creator it is, and its OWN 18+ confirmation and Live switch: it starts with both off, so nothing of
 *  it is read, answered or sent until a person sets it up. The first model's account keeps the settings at the top level. */
export interface TgAccount {creatorId:string;ageGate?:AgeGate;liveSend:boolean;name?:string;assignedAt:number}
/** The Telegram page (creator id) a dashboard request is about; unset = the first model's. Set from X-HoleAI-TG-Page. */
const pageScope=new AsyncLocalStorage<string>();
export interface TelegramConfig {accounts?:Record<string,TgAccount>;primaryUserIds?:number[];creatorId?:string;seller?:Seller;ageGate?:AgeGate;liveSend:boolean;pollSeconds:number;pilotChats:PilotChat[];connections:Record<string,Connection>;lastUpdateId?:number;lastPollAt?:number;lastError?:string}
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
  videoThumb?:(url:string)=>Promise<Uint8Array|undefined>;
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
  private videoThumbs=new Map<string,{bytes:Uint8Array;at:number}>();
  constructor(private store:Store,private engine:Engine,private deps:Deps){
    addRoutes(store,app=>this.routes(app),'telegram-routes');addRoutes(store,app=>this.previewRoute(app as any),'telegram-preview');
    // The AI's catalog in a Telegram chat follows the seller: with Stacked it is her Stacked vault (as in a Stacked chat), else her
    // DropFans vault. Set on this engine here because engine.ts is hash-checked by the hole.fm connector's chat tools.
    const catalogFor=engine.catalogFor.bind(engine);
    engine.catalogFor=conv=>conv.platform?.kind==='telegram'&&this.seller()==='stacked'?catalogFor({...conv,platform:{...conv.platform,kind:'stacked'}}):catalogFor(conv);
    // One-time 4-frame + Grok 4.3 re-describe pass across all synced DropFans items.
    if(this.deps.dropfans){
      const t=setTimeout(()=>{try{
        const st=this.store.get<any>('meta','dropfans_vision_v2_2026_12_06');if(st?.doneAt)return;
        const id=this.raw().creatorId;if(!id)return;
        this.store.put('meta','dropfans_vision_v2_2026_12_06',{startedAt:Date.now()});
        void this.describeDropFans({overwrite:true,limit:60}).then(r=>{try{this.store.put('meta','dropfans_vision_v2_2026_12_06',{doneAt:Date.now(),...r});}catch{}})
          .catch(e=>{try{this.store.put('meta','dropfans_vision_v2_2026_12_06',{error:String((e as Error)?.message??e).slice(0,200),at:Date.now()});}catch{}});
      }catch{}},3000);
      t.unref?.();
    }
  }
  /** Which vault the bot sells with (Telegram card). */
  seller():Seller{return this.raw().seller==='stacked'?'stacked':'dropfans';}
  private stackedLinked(){const id=this.config().creatorId;return !!id&&!!stackedSyncOf(this.store)?.linked(id);}
  /** Telegram's own extra routes (server/route-extensions.ts; app.ts is pinned): the bot's seller (owner only: no member scope opens
   *  it), and the items a person can send from either vault in a chat (read like the chats). */
  private routes(app:FastifyInstance){
    // tg-accounts-1111: a request for another model's Telegram page sees HER chats, vault and switches through config().
    app.addHook('onRequest',(req:any,_reply:any,done:()=>void)=>{const p=req.headers?.['x-holeai-tg-page'];
      if(typeof p==='string'&&p&&String(req.url).startsWith('/api/telegram')&&this.accountOf(p))pageScope.run(p,done);else done();});
    app.get('/api/telegram/pages',async()=>this.pages());
    app.put('/api/telegram/accounts/:userId',async(req:any)=>{const {creatorId}=z.object({creatorId:z.string().min(1).max(200)}).strict().parse(req.body??{});return this.assign(String(req.params.userId),creatorId);});
    app.delete('/api/telegram/accounts/:userId',async(req:any)=>this.unassign(String(req.params.userId)));
    app.put('/api/telegram/seller',async(req:any)=>{const {seller}=z.object({seller:z.enum(['dropfans','stacked'])}).strict().parse(req.body??{});
      const next=this.saveConfig({seller});this.store.audit('telegram_seller_changed',{seller},next.creatorId??'');return {seller};});
    const videoUrlOf=(m:Media)=>{const v=this.store.get<VaultItem>('dropfans_item',m.id);return v?.fileType==='video'?(v.downloadUrl??undefined):undefined;};
    app.get('/api/telegram/chats/items',async(req:any)=>{const id=this.config().creatorId;if(!id)return [];const via:Seller=req.query?.via==='dropfans'?'dropfans':'stacked';
      return this.engine.catalog(id).filter(m=>!m.placeholder&&!m.life&&viaOf(m)===via).map(m=>({id:m.id,name:m.name,type:m.type,thumb:this.mediaThumb(m),videoUrl:via==='dropfans'?videoUrlOf(m):undefined,heat:m.heat,description:m.description,approved:!!m.approved}));});
    app.get('/api/telegram/chats/vault-full',async()=>{const id=this.config().creatorId;if(!id)return [];
      const filtered=this.engine.catalog(id).filter(m=>!m.placeholder&&!m.life&&m.platform==='dropfans');
      const sorted=filtered.map((m,idx)=>({m,idx,ts:Date.parse(String(this.store.get<VaultItem>('dropfans_item',m.id)?.createdAt??''))||0})).sort((a,b)=>(b.ts-a.ts)||(b.idx-a.idx)).map(x=>x.m);
      return sorted.map(m=>({id:m.id,name:m.name,type:m.type,thumb:this.mediaThumb(m),videoUrl:videoUrlOf(m),heat:m.heat,description:m.description,approved:!!m.approved}));});
    const dashVaultHandler=async(req:any)=>{
      const id=this.config().creatorId;if(!id)return {items:[],hasMore:false,seller:this.seller()};
      const via:Seller=req.query?.via==='stacked'?'stacked':req.query?.via==='dropfans'?'dropfans':this.seller();
      const t=typeof req.query?.type==='string'?req.query.type:'';
      const offset=Math.max(0,Number(req.query?.offset??0)||0),limit=Math.min(500,Math.max(1,Number(req.query?.limit??200)||200));
      const filtered=this.engine.catalog(id).filter(m=>!m.placeholder&&!m.life&&viaOf(m)===via&&(!t||(t==='video'?m.type==='video':m.type!=='video')));
      const all=via==='dropfans'?filtered.map((m,idx)=>({m,idx,ts:Date.parse(String(this.store.get<VaultItem>('dropfans_item',m.id)?.createdAt??''))||0})).sort((a,b)=>(b.ts-a.ts)||(b.idx-a.idx)).map(x=>x.m):filtered;
      const slice=all.slice(offset,offset+limit);
      return {items:slice.map(m=>{const thumb=this.mediaThumb(m),videoUrl=via==='dropfans'?videoUrlOf(m):undefined;return {id:m.id,type:m.type==='video'?'video':'photo',thumb,full:videoUrl??thumb,videoUrl,title:m.name,description:m.description,heat:m.heat,approved:!!m.approved,platform:via,likes:0,buyers:0,tips:0};}),
        hasMore:offset+limit<all.length,nextOffset:offset+limit<all.length?offset+limit:undefined,seller:via};
    };
    const dashVaultListsHandler=async(req:any)=>{
      const id=this.config().creatorId;if(!id)return [];
      const via:Seller=req.query?.via==='stacked'?'stacked':req.query?.via==='dropfans'?'dropfans':this.seller();
      const all=this.engine.catalog(id).filter(m=>!m.placeholder&&!m.life&&viaOf(m)===via),videos=all.filter(m=>m.type==='video').length;
      return [{id:'all',name:via==='dropfans'?'All 2fans media':'All Stacked media',type:'all',photos:all.length-videos,videos,total:all.length}];
    };
    app.get('/api/telegram/dash/vault',dashVaultHandler);
    app.get('/api/telegram/chats/dash-vault',dashVaultHandler);
    app.get('/api/telegram/dash/vault-lists',dashVaultListsHandler);
    app.get('/api/telegram/chats/dash-vault-lists',dashVaultListsHandler);
    app.post('/api/telegram/vault-redescribe',async(req:any)=>{
      const b=z.object({ids:z.array(z.string().max(200)).max(200).optional(),overwrite:z.boolean().optional(),limit:z.number().int().min(1).max(200).optional()}).strict().parse(req.body??{});
      return this.describeDropFans(b);
    });
  }
  async describeDropFans(opts:{ids?:string[];overwrite?:boolean;limit?:number}={}){
    const id=this.config().creatorId;if(!id)throw new Error('No Telegram creator configured');
    const creator=this.engine.creator(id),catalog=this.engine.catalog(id);
    for(const m of catalog)if(m.platform==='dropfans'&&!m.thumb){const t=this.mediaThumb(m);if(t)m.thumb=t;}
    const targets=catalog.filter(m=>m.platform==='dropfans'&&!m.placeholder&&(opts.ids?opts.ids.includes(m.id):(!m.description||opts.overwrite))).slice(0,opts.limit??60);
    let described=0,multiFrame=0;const queue=[...targets];
    await Promise.all(Array.from({length:6},async()=>{for(let item=queue.shift();item;item=queue.shift()){
      const v=this.store.get<VaultItem>('dropfans_item',item.id);
      const video=v?.fileType==='video'?(v.downloadUrl??undefined):undefined;
      const thumb=this.mediaThumb(item);
      try{
        const res=await describeVaultItem(this.engine,id,{thumb,video,durationSec:v?.durationSeconds??undefined});
        if(res){
          item.description=res.description;item.heat=res.heat;
          if(res.facts)item.facts=res.facts;if(res.hooks)item.hooks=res.hooks;
          if(res.tags?.length)item.tags=[...new Set([...(item.tags??[]),...res.tags])];
          if(res.frames>1)multiFrame++;described++;
        }
      }catch{/* continue remaining items */}
    }}));
    this.store.put('catalog',id,catalog,id);creator.revision++;this.store.put('creator',id,creator,id);
    this.store.audit('telegram_vault_described',{described,multiFrame,attempted:targets.length},id);
    return {described,multiFrame,attempted:targets.length,total:catalog.filter(m=>m.platform==='dropfans').length};
  }
  private mediaThumb(m:Media):string|undefined{
    if(m.thumb)return m.thumb;
    if(m.platform==='dropfans'){const v=this.store.get<VaultItem>('dropfans_item',m.id);return absolute(v?.thumbnailPath)??(v?.fileType==='image'?v.downloadUrl??absolute(v.filePath):undefined);}
    return undefined;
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
  /** The stored record, whole. Everything inside this class works from it (never from the dashboard's view). */
  private raw():TelegramConfig{return {liveSend:false,pollSeconds:0,pilotChats:[],connections:{},...this.store.get<TelegramConfig>('meta','telegram')};}
  /** The extra account a creator's Telegram page runs on, if it is one: [her Telegram user id, the account]. */
  private accountOf(creatorId:string|undefined,cfg=this.raw()):[string,TgAccount]|undefined{return creatorId?Object.entries(cfg.accounts??{}).find(([,a])=>a.creatorId===creatorId):undefined;}
  /** Whose account a connection is: an assigned extra account, else the first model's (the accounts connected before any other
   *  was added). A NEW account nobody assigned is nobody's: nothing of it is read or answered. */
  private ownerOf(conn:Connection,cfg=this.raw()):{creatorId?:string;ageGate?:AgeGate;liveSend:boolean}|undefined{
    const a=cfg.accounts?.[String(conn.userId)];if(a)return a;
    if(cfg.primaryUserIds&&!cfg.primaryUserIds.includes(conn.userId))return undefined;
    return {creatorId:cfg.creatorId,ageGate:cfg.ageGate,liveSend:cfg.liveSend};
  }
  /** The 18+ confirmation and Live switch of the account a creator's Telegram runs on. An unknown creator: nothing is live. */
  private switches(creatorId:string,cfg=this.raw()):{ageGate?:AgeGate;liveSend:boolean}{
    const a=this.accountOf(creatorId,cfg)?.[1];return a??(creatorId===cfg.creatorId?{ageGate:cfg.ageGate,liveSend:cfg.liveSend}:{liveSend:false});}
  /** Every creator with a Telegram account here: the first model's, then the assigned ones. */
  private creators(cfg=this.raw()):string[]{return [...new Set([cfg.creatorId,...Object.values(cfg.accounts??{}).map(a=>a.creatorId)].filter((x):x is string=>!!x))];}
  /** What the dashboard sees. A request for another model's page sees HER creator, 18+ confirmation and Live switch. */
  config():TelegramConfig{
    const cfg=this.raw(),page=pageScope.getStore(),acc=page&&page!==cfg.creatorId?this.accountOf(page,cfg):undefined;
    return acc?{...cfg,creatorId:acc[1].creatorId,ageGate:acc[1].ageGate,liveSend:acc[1].liveSend}:cfg;
  }
  /** The dashboard's save. On another model's page her 18+ confirmation and Live switch go to HER account; the rest is shared. */
  saveConfig(patch:Partial<TelegramConfig>){
    const cfg=this.raw(),page=pageScope.getStore(),acc=page&&page!==cfg.creatorId?this.accountOf(page,cfg):undefined;
    if(!acc)return this.saveRaw(patch);
    const [uid,a]=acc,{creatorId:_creator,ageGate,liveSend,accounts:_a,primaryUserIds:_p,...shared}=patch;
    const next:TgAccount={...a,...('ageGate' in patch?{ageGate}:{}),...(liveSend===undefined?{}:{liveSend})};
    if(next.liveSend&&!next.ageGate&&!(shared.pilotChats??cfg.pilotChats).length)throw new Error('Confirm the 18+ channel or add a pilot chat before turning on Live sending');
    if(next.ageGate&&!a.ageGate)this.store.audit('telegram_age_gate_confirmed',{note:next.ageGate.note,account:uid},a.creatorId);
    this.saveRaw({...shared,accounts:{...cfg.accounts,[uid]:next}});
    this.store.audit('telegram_account_changed',{account:uid,liveSend:next.liveSend,ageGate:!!next.ageGate},a.creatorId);
    return this.config();
  }
  /** Her Telegram pages for the dashboard: the first model's, then each assigned account; and accounts waiting for a model. */
  pages(){
    const cfg=this.raw(),byUser=new Map<number,Connection>();for(const c of Object.values(cfg.connections))if(!byUser.has(c.userId)||c.enabled)byUser.set(c.userId,c);
    const primary=[...byUser.values()].filter(c=>!cfg.accounts?.[String(c.userId)]&&(!cfg.primaryUserIds||cfg.primaryUserIds.includes(c.userId)));
    return {
      pages:[...(cfg.creatorId?[{creatorId:cfg.creatorId,primary:true,liveSend:cfg.liveSend,ageGate:!!cfg.ageGate,name:primary[0]?.name,connected:primary.some(c=>c.enabled)}]:[]),
        ...Object.entries(cfg.accounts??{}).map(([uid,a])=>({creatorId:a.creatorId,primary:false,userId:uid,liveSend:a.liveSend,ageGate:!!a.ageGate,name:byUser.get(Number(uid))?.name??a.name,connected:!!byUser.get(Number(uid))?.enabled}))],
      waiting:[...byUser.values()].filter(c=>!this.ownerOf(c,cfg)).map(c=>({userId:String(c.userId),name:c.name,connected:c.enabled})),
    };
  }
  /** A new Telegram account gets its model. Live sending and the 18+ confirmation start OFF for it. */
  assign(userId:string,creatorId:string){
    const cfg=this.raw(),conn=Object.values(cfg.connections).find(c=>String(c.userId)===userId);
    if(!conn)throw new Error('That Telegram account has not connected the bot yet');
    if(this.ownerOf(conn,cfg))throw new Error('That Telegram account already has its model');
    this.engine.creator(creatorId);
    if(creatorId===cfg.creatorId||this.accountOf(creatorId,cfg))throw new Error('That model already has a Telegram account');
    this.saveRaw({accounts:{...cfg.accounts,[userId]:{creatorId,liveSend:false,name:conn.name,assignedAt:Date.now()}}});
    this.store.audit('telegram_account_assigned',{account:userId},creatorId);
    return this.pages();
  }
  /** Take a model off an extra account (only while its Live sending is off). Its chats stay with the model. */
  unassign(userId:string){
    const cfg=this.raw(),a=cfg.accounts?.[userId];if(!a)throw new Error('No such Telegram account');
    if(a.liveSend)throw new Error('Turn Live sending off on her Telegram page first');
    const {[userId]:_gone,...rest}=cfg.accounts!;this.saveRaw({accounts:rest});
    this.store.audit('telegram_account_unassigned',{account:userId},a.creatorId);
    return this.pages();
  }
  private saveRaw(patch:Partial<TelegramConfig>){
    const next={...this.raw(),...patch};
    if(!next.ageGate&&next.pilotChats.some(p=>p.adultConfirmed!==true))throw new Error('Tick "He\'s an adult" for each chat, or confirm once that fans only reach this account through your age-gated channel');
    if(next.ageGate&&!this.raw().ageGate)this.store.audit('telegram_age_gate_confirmed',{note:next.ageGate.note},next.creatorId??'');
    if(next.liveSend&&!next.pilotChats.length&&!next.ageGate)throw new Error('Confirm the 18+ channel or add a pilot chat before turning on Live sending');
    if(next.liveSend&&!next.creatorId)throw new Error('Pick which creator this Telegram account is before turning on Live sending');
    this.store.put('meta','telegram',next);
    this.store.audit('telegram_config_changed',{creator:!!next.creatorId,seller:next.seller??'dropfans',liveSend:next.liveSend,pollSeconds:next.pollSeconds,pilotChats:next.pilotChats.length},next.creatorId??'');
    return next;
  }
  // Owner (2026-10-13, as on Stacked): an empty list means every chat, once he has confirmed fans only arrive through her 18+
  // channel; without that confirmation each chat still needs its own adult tick.
  private pilot(chatId:number|string,gate:AgeGate|undefined){const cfg=this.raw();if(!cfg.pilotChats.length)return !!gate;return cfg.pilotChats.some(p=>p.chatId===String(chatId)&&(p.adultConfirmed===true||!!gate));}
  private conversations(c:string|undefined=this.config().creatorId){return c?this.store.all<Conversation>('conversation',c).filter(x=>x.platform?.kind==='telegram'):[];}
  private conversationFor(creatorId:string,chatId:number){return this.conversations(creatorId).find(c=>c.platform!.channelUrl===chatKey(chatId));}

  /** Read-only: the bot, her connected account, the vault key, and the pilot setup. Never the token or the key. */
  async status(){
    const cfg=this.config(),base={configured:!!this.deps.bot,vault:!!this.deps.dropfans,seller:this.seller(),stacked:this.stackedLinked(),creatorId:cfg.creatorId,ageGate:cfg.ageGate,liveSend:cfg.liveSend,pollSeconds:cfg.pollSeconds,pilotChats:cfg.pilotChats,
      connections:Object.values(cfg.connections).filter(c=>this.ownerOf(c)?.creatorId===cfg.creatorId).map(c=>({name:c.name,enabled:c.enabled,canReply:c.canReply})),recentChats:this.store.all<{chatId:string;name:string;username?:string;at:number}>('telegram_seen').sort((a,b)=>b.at-a.at).slice(0,20),chats:this.conversations().length,lastPollAt:cfg.lastPollAt,lastError:cfg.lastError};
    if(!this.deps.bot)return base;
    try{const me=await this.deps.bot.me();return {...base,bot:{username:me.username,name:me.first_name}};}catch(error){return {...base,lastError:(error as Error).message};}
  }

  /** Her DropFans vault → this creator's catalog (new items wait for approval, like Stacked's library). */
  async syncVault(){
    const creatorId=this.config().creatorId;if(!creatorId)throw new Error('Pick which creator this Telegram account is first');
    if(this.accountOf(creatorId))throw new Error('The DropFans vault belongs to the first Telegram account. Her page sells with her Stacked vault');
    if(!this.deps.dropfans)throw new Error('Add the DropFans API key in Settings → Connections');
    const items=(await this.deps.dropfans.allVault()).filter(i=>i.fileType!=='audio'&&i.moderationStatus!=='REJECTED');
    const creator=this.engine.creator(creatorId),byId=new Map(this.engine.catalog(creatorId).map(m=>[m.id,m] as const));
    for(const i of items){const prev=byId.get(i.id);byId.set(i.id,{...prev,id:i.id,name:prev?.name??i.fileName,type:i.fileType==='image'?'photo':'video',thumb:absolute(i.thumbnailPath)??(i.fileType==='image'?i.downloadUrl??absolute(i.filePath):undefined)??prev?.thumb,tags:prev?.tags??i.contentTags,platform:'dropfans'} as Media);}
    this.engine.invalidate(undefined,creatorId);
    this.store.transaction(()=>{
      this.store.put('catalog',creatorId,[...byId.values()],creatorId);
      for(const i of items)this.store.put('dropfans_item',i.id,i,creatorId);
      creator.revision++;this.store.put('creator',creatorId,creator,creatorId);
    });
    this.store.audit('dropfans_vault_synced',{items:items.length},creatorId);
    void this.describeDropFans({limit:15}).catch(()=>undefined);
    return {items:items.length};
  }

  /** Long-poll once: connections, her chats' new messages (pilot chats only), and DropFans sales. */
  async poll(){
    if(this.polling||!this.deps.bot)return {messages:0,sales:0};this.polling=true;let messages=0,sales=0;
    try{
      const cfg=this.raw();
      // tg-accounts-1111: the accounts connected so far are the first model's; any account connected later waits for its model.
      if(!cfg.primaryUserIds&&Object.keys(cfg.connections).length)cfg.primaryUserIds=[...new Set(Object.values(cfg.connections).map(c=>c.userId))];
      const updates:TgUpdate[]=await this.deps.bot.updates(cfg.lastUpdateId!==undefined?cfg.lastUpdateId+1:undefined,0);
      const connections={...cfg.connections},replyTo=new Set<string>();let last=cfg.lastUpdateId;
      for(const u of updates){
        last=Math.max(last??0,u.update_id);
        const keep=(b:TgBusinessConnection)=>connections[b.id]={id:b.id,userId:b.user.id,userChatId:b.user_chat_id,enabled:b.is_enabled,canReply:!!b.rights?.can_reply,name:[b.user.first_name,b.user.last_name].filter(Boolean).join(' ')||b.user.username||'her account'};
        if(u.business_connection){keep(u.business_connection);continue;}
        const m=u.business_message;if(!m?.business_connection_id)continue;
        // The "connected" update is sent once, when she adds the bot; if it was missed (added before Business Mode was on, or
        // before polling started), the connection is read from Telegram when her first message arrives.
        if(!connections[m.business_connection_id])try{keep(await this.deps.bot.businessConnection(m.business_connection_id));}catch{/* unknown connection: skipped */}
        const conn=connections[m.business_connection_id],own=conn&&this.ownerOf(conn,cfg),creatorId=own?.creatorId;if(!conn||!own||!creatorId)continue;
        // Pilot allowlist: other chats are never imported, read into history or answered. Only who wrote (chat id, first name, when)
        // is kept, so the team can pick pilot chats on the Telegram card; never what he wrote.
        if(!this.pilot(m.chat.id,own.ageGate)){if(m.from?.id!==conn.userId)this.store.put('telegram_seen',String(m.chat.id),{chatId:String(m.chat.id),name:m.chat.first_name??m.from?.first_name??'Fan',username:m.chat.username,at:m.date*1000},creatorId);continue;}
        const conv=this.ensureConversation(creatorId,conn,m);
        if(m.from?.id===conn.userId){
          // Our own sends come back with the bot as sender; anything else from her account is a person chatting.
          if(m.sender_business_bot)continue;
          this.deps.ingest(conv.id,{role:'human',content:fanText(m),eventId:`telegram:${m.chat.id}:${m.message_id}`,at:m.date*1000,platformMessageId:String(m.message_id)});replyTo.delete(conv.id);continue;
        }
        const r=this.deps.ingest(conv.id,{role:'fan',content:await this.fanContent(m,creatorId,conv.id),eventId:`telegram:${m.chat.id}:${m.message_id}`,at:m.date*1000,platformMessageId:String(m.message_id)});
        if(!r.duplicate){messages++;replyTo.add(conv.id);}
      }
      this.saveRaw({connections,lastUpdateId:last,lastPollAt:Date.now(),lastError:undefined,...(cfg.primaryUserIds?{primaryUserIds:cfg.primaryUserIds}:{})});
      for(const id of replyTo)this.queueReply(id);
      sales=await this.reconcile();
    }catch(error){this.saveRaw({lastPollAt:Date.now(),lastError:(error as Error).message});throw error;}
    finally{this.polling=false;}
    return {messages,sales};
  }
  private ensureConversation(creatorId:string,conn:Connection,m:TgMessage):Conversation{
    const found=this.conversationFor(creatorId,m.chat.id);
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
    const view=this.config(),chats=this.conversations(view.creatorId).filter(c=>c.platform?.chatId&&this.pilot(c.platform.chatId,view.ageGate));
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
        const sw=this.switches(item.creatorId);
        if(!this.pilot(item.chatId,sw.ageGate)){save({status:'cancelled',error:'Chat is not on the pilot list'},'cancelled');continue;}
        if(!item.manual&&(global.stopped||conv.paused||creator.config.aiPaused||conv.takeover||conv.controlEpoch!==item.controlEpoch||global.epoch!==item.globalEpoch)){save({status:'cancelled',error:'Stopped, paused or taken over before sending'},'cancelled');continue;}
        if(!sw.liveSend||!this.deps.bot){save({status:'dry_run'},'dry_run');this.store.audit('outbox_dry_run',{outboxId:item.id,jobId:item.jobId,calls:item.plan.map(p=>p.op),platform:'telegram'},item.creatorId);continue;}
        const conn=this.raw().connections[item.connectionId];
        if(conn&&this.ownerOf(conn)?.creatorId!==item.creatorId){save({status:'failed',error:'That Telegram account is not this model\'s: nothing was sent'},'failed');continue;}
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
  private previews=new Map<string,{jpeg:Uint8Array;at:number}>();
  private previewUrl(jpeg:Uint8Array):string|undefined{
    const host=process.env.HOLEAI_PUBLIC_HOST;if(!host)return undefined;
    for(const [k,v] of this.previews)if(Date.now()-v.at>30*60_000)this.previews.delete(k);
    const id=randomUUID();this.previews.set(id,{jpeg,at:Date.now()});return `https://${host}/tgp/${id}.jpg`;
  }
  /** A blurred preview Telegram fetches by link (see sendLocked); only blurred pictures ever live here. */
  previewRoute(app:{get:(path:string,handler:(req:any,reply:any)=>unknown)=>unknown}){
    app.get('/tgp/:name',(req,reply)=>{const p=this.previews.get(String(req.params.name).replace(/\.jpg$/,''));
      return p?reply.header('Content-Type','image/jpeg').header('Cache-Control','public, max-age=600').send(Buffer.from(p.jpeg)):reply.code(404).send({error:'Not found'});});
  }
  albumRetryMs=1500;   // tg-album-fallback-1121: the wait before the second album try (tests set 0)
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
    // tg-album-fallback-1121: Telegram rejected every picture upload (album and single) with Bad Gateway while text still went
    // through. The offer then leaves as a line of text with the Unlock button, so a sale is never blocked by the preview.
    const tgDown=(e:unknown)=>Number((e as {status?:number})?.status)>=500||/Timeout|Abort/.test(String((e as Error)?.name));
    if(jpegs.length)try{return await this.sendLockedPictures(item,jpegs,caption,button,count);}catch(e){
      if(!tgDown(e))throw e;
      // tg-preview-url-1121: uploads were refused while a picture sent by LINK went through, so the same blurred pictures are
      // offered to Telegram from this server (unguessable address, kept 30 minutes) before falling back to plain text.
      const urls=jpegs.map(j=>this.previewUrl(j));
      if(urls.every(Boolean))try{
        if(urls.length===1){const m=await bot.sendPhoto(item.chatId,item.connectionId,{photo:urls[0]!,caption,button});return {messageId:m.message_id};}
        const ms:TgMessage[]=[];for(const [k,u] of urls.entries())ms.push(await bot.sendPhoto(item.chatId,item.connectionId,{photo:u!,...(k===0&&caption?{caption}:{})}));
        const l=await bot.sendButton(item.chatId,item.connectionId,`🔒 ${count} items for you`,button);
        return {messageId:ms[0].message_id,album:ms.map(m=>m.message_id),buttonMessageId:l.message_id};
      }catch(e2){this.store.audit('telegram_preview_link_failed',{outboxId:item.id,error:String((e2 as Error).message).slice(0,160)},item.creatorId);}
      // the blurred previews are kept so a person can send them by hand (Vincent Nov 21: "give me the blur versions")
      await import('node:fs/promises').then(async fs=>{const dir='/opt/holeai/.cache/tmp/tg-preview';await fs.mkdir(dir,{recursive:true});for(const [k,j] of jpegs.entries())await fs.writeFile(`${dir}/${item.id}-${k}.jpg`,j);}).catch(()=>undefined);
      const line=await bot.sendButton(item.chatId,item.connectionId,[caption,`🔒 ${count} item${count===1?'':'s'} for you`].filter(Boolean).join(String.fromCharCode(10)),button);
      this.store.audit('telegram_preview_skipped',{outboxId:item.id,error:String((e as Error).message).slice(0,160)},item.creatorId);
      return {messageId:line.message_id};}
    return this.sendLockedPictures(item,jpegs,caption,button,count);
  }
  private async sendLockedPictures(item:TelegramOutboxItem,jpegs:Uint8Array[],caption:string,button:{text:string;url:string},count:number):Promise<{messageId:number;album?:number[];buttonMessageId?:number}>{
    const bot=this.deps.bot!;
    if(jpegs.length>1){
      // tg-album-fallback-1121: Telegram answered "Bad Gateway" to every album. A 5xx is Telegram's failure, not his chat: one more
      // try, then the same blurred pictures one by one (caption on the first), so the offer still leaves.
      const down=(e:unknown)=>Number((e as {status?:number})?.status)>=500||/Timeout|Abort/.test(String((e as Error)?.name));
      const album=(await bot.sendAlbum(item.chatId,item.connectionId,jpegs,caption)
        .catch(async e=>{if(!down(e))throw e;const one:TgMessage[]=[];for(const [k,j] of jpegs.slice(0,10).entries())one.push(await bot.sendPhoto(item.chatId,item.connectionId,{jpeg:j,...(k===0&&caption?{caption}:{})}));return one;})).map(m=>m.message_id);
      const line=await bot.sendButton(item.chatId,item.connectionId,`🔒 ${count} items for you`,button);
      return {messageId:album[0],album,buttonMessageId:line.message_id};
    }
    const sent=jpegs[0]?await bot.sendPhoto(item.chatId,item.connectionId,{jpeg:jpegs[0],caption,button})
      :await bot.sendButton(item.chatId,item.connectionId,[caption,`🔒 ${Math.max(1,count)} item${Math.max(1,count)===1?'':'s'} for you`].filter(Boolean).join('\n'),button);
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
  private async extractVideoThumb(url:string):Promise<Uint8Array|undefined>{
    if(!/^https?:\/\//i.test(url))return undefined;
    const grab=(sec:string):Promise<Uint8Array|undefined>=>new Promise(resolve=>{
      let child:ReturnType<typeof spawn>;
      try{child=spawn(process.env.FFMPEG_PATH||'ffmpeg',['-v','error','-protocol_whitelist','http,https,tls,tcp,crypto','-ss',sec,'-i',url,'-frames:v','1','-vf','scale=720:-2','-f','image2pipe','-vcodec','mjpeg','pipe:1'],{stdio:['ignore','pipe','ignore'],windowsHide:true});}
      catch{resolve(undefined);return;}
      let done=false,size=0,over=false;const chunks:Buffer[]=[];
      const finish=(v:Uint8Array|undefined)=>{if(!done){done=true;clearTimeout(timer);resolve(v);}};
      const timer=setTimeout(()=>{try{child.kill();}catch{}finish(undefined);},20_000);
      child.stdout!.on('data',(c:Buffer)=>{size+=c.length;if(size>8*1024*1024){over=true;try{child.kill();}catch{}}else chunks.push(c);});
      child.on('error',()=>finish(undefined));
      child.on('close',code=>finish(!over&&code===0&&size?new Uint8Array(Buffer.concat(chunks)):undefined));
    });
    return (await grab('0.50'))??(await grab('0.00'));
  }
  private async thumbBytes(vaultItemId:string,full=false):Promise<Uint8Array|undefined>{
    const v=this.store.get<VaultItem>('dropfans_item',vaultItemId),url=full&&v?.fileType==='image'?v.downloadUrl??absolute(v.filePath)??absolute(v.thumbnailPath):absolute(v?.thumbnailPath)??(v?.fileType==='image'?v.downloadUrl??absolute(v.filePath):undefined);
    if(url)try{const res=await (this.deps.mediaFetch??fetch)(url,{redirect:'follow'});if(res.ok)return new Uint8Array(await res.arrayBuffer());}catch(e){if(v?.fileType!=='video')throw e;}
    if(v?.fileType!=='video')return undefined;
    const hit=this.videoThumbs.get(vaultItemId);
    if(hit){if(Date.now()-hit.at<6*3600_000)return hit.bytes;this.videoThumbs.delete(vaultItemId);}
    const vurl=absolute(v.downloadUrl);if(!vurl)return undefined;
    const bytes=await (this.deps.videoThumb?this.deps.videoThumb(vurl):this.extractVideoThumb(vurl));
    if(!bytes?.length)return undefined;
    if(this.videoThumbs.size>=128){for(const [k,e] of this.videoThumbs)if(Date.now()-e.at>=6*3600_000)this.videoThumbs.delete(k);}
    while(this.videoThumbs.size>=128){const oldest=this.videoThumbs.keys().next().value;if(oldest===undefined)break;this.videoThumbs.delete(oldest);}
    this.videoThumbs.set(vaultItemId,{bytes,at:Date.now()});
    return bytes;
  }
  /** Sales of what she sent → purchases in the ledger (once each): DropFans drops, then Stacked paid links. */
  async reconcile(){return (await this.reconcileDropFans())+(await this.reconcileStacked().catch(error=>{this.store.audit('telegram_stacked_sales_failed',{error:(error as Error).message.slice(0,200)},this.raw().creatorId??'');return 0;}));}
  private async reconcileDropFans(){
    if(!this.deps.dropfans)return 0;
    const open=this.creators().flatMap(id=>this.conversations(id)).flatMap(c=>(normalizeState(c.state).offers??[]).filter(o=>o.externalId&&o.status!=='unlocked'&&!this.store.get('dropfans_sale',o.externalId)&&!this.store.get('tg_paid_link',o.externalId)).map(o=>({conv:c,offer:o})));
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
    const since=Date.now()-30*86400_000,all=this.creators().flatMap(id=>this.conversations(id)).flatMap(c=>(normalizeState(c.state).offers??[]).filter(o=>o.externalId&&o.status!=='unlocked'&&(o.sentAt??0)>since&&this.store.get('tg_paid_link',o.externalId)).map(o=>({conv:c,offer:o})));
    const st=stackedSyncOf(this.store);
    if(!all.length||!st||Date.now()-this.stackedCheckedAt<60_000)return 0;this.stackedCheckedAt=Date.now();let applied=0;
    for(const creatorId of new Set(all.map(x=>x.conv.creatorId))){   // tg-accounts-1111: her sales come from HER Stacked page
    if(!st.linked(creatorId))continue;
    const open=all.filter(x=>x.conv.creatorId===creatorId);
    const {client,creatorUserId}=st.apiFor(creatorId),txs=(await client.listTransactions(creatorUserId,{limit:50})).data.transactions;
    for(const {conv,offer} of open){
      const t=txs.find(x=>x.paidLinkId===offer.externalId&&x.status==='succeeded');if(!t||this.store.get('tg_paid_link_sale',t.transactionId))continue;
      this.deps.confirmPurchase(conv.id,offer.messageId,{simulated:false,transactionId:`stacked:${t.transactionId}`,confidence:'exact'});
      this.store.put('tg_paid_link_sale',t.transactionId,{conversationId:conv.id,paidLinkId:offer.externalId,cents:t.paidUnitAmount,at:Date.now()},conv.creatorId);applied++;
      await this.unlockInChat(conv,offer.messageId,offer.externalId!).catch(error=>this.store.audit('telegram_unlock_in_chat_failed',{conversationId:conv.id,error:(error as Error).message.slice(0,200)},conv.creatorId));
    }
    }
    return applied;
  }
  /** His purchase (owner 2026-10-23: "replace the chat with the original media ... with the video"): the PPV message in his chat
   *  becomes the photo or video itself (its first item, caption kept, Unlock button gone) and any other items follow. An item
   *  over 50 MB shows its clear picture with a "Watch" button to the paid link instead. */
  private async unlockInChat(conv:Conversation,messageId:string,paidLinkId:string){
    const m=this.store.get<Message>('message',messageId),tgId=Number(m?.platformMessageId),bot=this.deps.bot,connection=conv.platform?.businessConnectionId;
    if(!m?.offer?.media.length||!tgId||!bot||!connection||!this.switches(conv.creatorId).liveSend)return;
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
