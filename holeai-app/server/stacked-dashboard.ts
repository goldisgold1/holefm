// Stacked Mode for the retained dashboard: every page (inbox, vault, fans, lists, posts, mass messages, earnings, links,
// memberships) reads the linked Stacked creator, and HoleAI's own pages (Fan Center, Mass Messages, vault pickers,
// analytics) get Stacked data in the shapes they already use. Every write goes through one gate: with "Dashboard
// actions" off (the default) a write is a logged dry run and nothing changes on Stacked.
import {randomUUID} from 'node:crypto';
import {baseConfig} from './base.ts';void baseConfig;
import {startingSettings} from './setup-copy.ts';
import type {Engine} from './engine.ts';
import type {Store} from './store.ts';
import type {StackedSync} from './stacked-sync.ts';
import type {StackedClient,StackedFetch} from './stacked/client.ts';
import {readFan} from './director.ts';
import type {ChatSummary,LibraryAsset,ListMembersResponse,MassAudience,MassMessage,Member,MemberList,Message as StackedMessage,PostInput,Transaction} from './stacked/types.ts';
import {INITIAL_CONFIG,STAGE_LABELS,type Conversation,type Creator,type Media,type OfferRecord,type QaFeedback} from '../shared/types.ts';
import {fanDossier} from './crm.ts';
import {replyInfos} from './qa-feedback.ts';

export const STACKED_PREFIX='st_';
const DAY=86400_000;
const dollars=(cents:number|undefined)=>Math.round(cents??0)/100;
const cents=(usd:number)=>Math.round(usd*100);
const iso=(ms:number)=>new Date(ms).toISOString();
export interface StackedAccount {id:string;userId:string;name:string;username:string;accessTypes:string[];linked:boolean;}
export type SendInput={kind:'text'|'media'|'ppv'|'tip';text?:string;assetPublicIds?:string[];priceUsd?:number;caption?:string;note?:string;key?:string};
type Window={days?:number;startTime?:string;endTime?:string};

export class StackedDashboard {
  private cache=new Map<string,{at:number;value:unknown}>();
  /** clientOf: the Stacked client while a key is set (Settings → Connections), read on every call. */
  constructor(private store:Store,private engine:Engine,private sync:StackedSync,private clientOf:()=>StackedClient|undefined,private fetchImpl:StackedFetch=fetch){}
  private get client(){return this.clientOf();}

  private api(){if(!this.client)throw new Error('Add the Stacked API key in Settings → Connections');return this.client;}
  /** The Stacked creator a local page is linked to. */
  userIdOf(creatorId:string){const id=this.sync.config().links[creatorId];if(!id)throw new Error('This page is not linked to a Stacked creator');return id;}
  writesOn(){return this.sync.config().dashboardWrites===true;}
  private async memo<T>(key:string,ms:number,fn:()=>Promise<T>):Promise<T>{const hit=this.cache.get(key);if(hit&&Date.now()-hit.at<ms)return hit.value as T;const value=await fn();this.cache.set(key,{at:Date.now(),value});return value;}
  private forget(creatorId:string){for(const key of this.cache.keys())if(key.startsWith(`${creatorId}:`))this.cache.delete(key);}

  /** Every write: a dry run unless Dashboard actions are on. Either way it is audited (ids and counts, no message text). */
  private async write<T>(creatorId:string,action:string,detail:Record<string,unknown>,fn:()=>Promise<T>){
    if(!this.writesOn()){this.store.audit('stacked_dashboard_dry_run',{...detail,operation:action},creatorId);return {ok:true,dryRun:true,action};}
    const result=await fn();this.forget(creatorId);
    this.store.audit('stacked_dashboard_action',{...detail,operation:action},creatorId);
    return {ok:true,dryRun:false,action,result};
  }

  /** Stacked creators the key reaches, as dashboard pages. A page is created and linked the first time it is listed. */
  async accounts():Promise<StackedAccount[]>{
    if(!this.client)return [];
    const creators=await this.memo('accounts',60_000,async()=>(await this.api().listCreators()).data.creators);
    const cfg=this.sync.config(),links={...cfg.links},created:string[]=[];
    const accounts=creators.map(c=>{
      const id=STACKED_PREFIX+c.userId,linkedElsewhere=Object.entries(links).some(([local,remote])=>remote===c.userId&&local!==id);
      if(!this.store.get('creator',id)){
        const name=c.displayName||c.username;
        // PKG5 1130: a new page starts from the owner's selling settings (base.ts), in the main workspace too; never prices or voice.
        const start=startingSettings(this.store);
        const creator:Creator={id,name,platform:'Stacked',revision:1,config:{...INITIAL_CONFIG,contentMode:'adult',...start.config,creatorName:name,humanChatters:false}};
        this.store.transaction(()=>{this.store.put('creator',id,creator,id);this.store.put('scripts',id,[],id);this.store.put('catalog',id,[],id);
          if(start.from)this.store.put('meta',`setup_base:${id}`,{from:start.from,at:Date.now()},id);});created.push(id);
      }
      // Never two local pages on one Stacked creator: the poller would import and answer each chat twice.
      if(!links[id]&&!linkedElsewhere)links[id]=c.userId;
      return {id,userId:c.userId,name:c.displayName||c.username,username:c.username,accessTypes:c.accessTypes,linked:links[id]===c.userId};
    });
    if(JSON.stringify(links)!==JSON.stringify(cfg.links))this.sync.saveConfig({links});
    for(const id of created){this.store.audit('stacked_page_created',{creatorId:id},id);void this.sync.sync(id).catch(error=>this.store.audit('stacked_sync_failed',{error:(error as Error).message},id));}
    return accounts;
  }

  // ── Inbox ──
  private localConversation(creatorId:string,fanUserId:string){return this.store.all<Conversation>('conversation',creatorId).find(c=>c.platform?.kind==='stacked'&&c.platform.fanUserId===fanUserId);}
  private chatView(creatorId:string,uid:string,chat:ChatSummary){
    const fanUserId=chat.memberUserIds.find(id=>id!==uid)??'',member=chat.members?.find(m=>m.userId===fanUserId),conv=this.localConversation(creatorId,fanUserId);
    return {channelUrl:chat.channelUrl,fanUserId,name:member?.displayName||member?.nickname||chat.name||'Fan',username:member?.nickname??'',unread:chat.unreadMessageCount,messageCount:chat.messageCount,
      isOnline:!!member?.isOnline,lastSeenAt:member?.lastSeenAt,blocked:!!(member?.isBlockedByCreator||member?.isBlockingCreator),lastMessage:chat.lastMessage?this.messageView(chat.lastMessage,uid):undefined,
      ai:{pilot:this.sync.config().pilotFanUserIds.includes(fanUserId),conversationId:conv?.id,paused:conv?.paused??false,takeover:conv?.takeover??false,
        // Where he is in her funnel, for the chat list (owner 2026-10-13: tell his stage at a glance).
        ...(conv?{stage:conv.state.stage,stageLabel:STAGE_LABELS[conv.state.stage]??conv.state.stage,heat:conv.state.sessionHeat??0,pending:!!conv.state.pendingOfferId,spentUsd:conv.fan.spentUsd}:{})}};
  }
  /**
   * One chat message for the inbox. Media carries both the thumbnail and the full file so the page can show and play it.
   * A paid message only has blurred previews on Stacked; when the AI sent it, `offers` maps it to the real vault items.
   */
  private messageView(m:StackedMessage,uid:string,offers?:Map<string,OfferRecord>,catalog?:Map<string,Media>){
    // `file` and `files` usually describe the same item (the first has the thumbnail): show it once.
    const files=[...(m.file?[m.file]:[]),...(m.files??[])].filter((f,i,all)=>all.findIndex(x=>x.url===f.url)===i);
    let data:any;try{data=m.data?JSON.parse(m.data):undefined;}catch{/* plain text data */}
    const kindOf=(mime?:string,hint?:string)=>/^video\//.test(mime??'')||hint==='VIDEO'||hint==='video'?'video':/^audio\//.test(mime??'')||hint==='AUDIO'||hint==='audio'?'audio':/^image\//.test(mime??'')||hint==='IMAGE'||hint==='image'||hint==='photo'?'image':'file';
    // Paid messages and tip requests keep their details in the message data (PPV_IMAGE, PAYMENT_REQUEST).
    const offer=/^PPV/.test(m.customType)&&typeof data?.ppvMessagePublicId==='string'?offers?.get(data.ppvMessagePublicId):undefined;
    const ppv=/^PPV/.test(m.customType)?{price:data?.price?.unitAmount as number|undefined,gross:data?.price?.unitAmountGross as number|undefined,items:Array.isArray(data?.mediaItems)?data.mediaItems.length:0,
      bought:offer?offer.status==='unlocked':undefined}:undefined;
    const tip=m.customType==='PAYMENT_REQUEST'?{amount:data?.unit_amount as number|undefined,status:data?.status as string|undefined}:undefined;
    const previews=offer?offer.mediaIds.map(id=>({kind:kindOf(undefined,catalog?.get(id)?.type),thumb:catalog?.get(id)?.thumb,assetId:id,locked:false,name:catalog?.get(id)?.name}))
      :Array.isArray(data?.mediaItems)?data.mediaItems.filter((i:any)=>typeof i?.blurredThumbnailUrl==='string').map((i:any)=>({kind:kindOf(undefined,i.mediaType),thumb:i.blurredThumbnailUrl,locked:true})):[];
    return {id:m.messageId,fromCreator:m.userId===uid,text:m.text??'',at:m.createdAt,type:m.customType||m.type,removed:!!m.isRemoved,voice:m.customType==='AUDIO'||/^audio\//.test(m.file?.type??''),
      system:m.type==='ADMM'||m.customType.startsWith('SENDBIRD:')||!m.userId,ppv,tip,
      media:[...files.map(f=>{const kind=kindOf(f.type,m.customType);return {kind,url:f.url,thumb:f.thumbnailUrl??(kind==='image'?f.url:undefined),duration:f.durationSec,name:f.name,locked:!!(f.requireAuth||m.requireAuth)};}),...previews],ours:!!data?.holeai,...(typeof data?.holeai?.jobId==='string'?{jobId:data.holeai.jobId as string}:{})};
  }
  async chats(creatorId:string,q:{search?:string;unreadOnly?:boolean;cursor?:string}={}){
    const uid=this.userIdOf(creatorId),page=(await this.api().listChats(uid,{limit:50,search:q.search||undefined,unreadOnly:q.unreadOnly||undefined,cursor:q.cursor||undefined})).data;
    return {chats:page.chats.filter(c=>c.memberUserIds.length===2).map(c=>this.chatView(creatorId,uid,c)),nextCursor:page.nextCursor};
  }
  async messages(creatorId:string,channelUrl:string,before?:number){
    const uid=this.userIdOf(creatorId),list=(await this.api().listMessages(uid,channelUrl,{limit:50,...(before?{beforeMessageId:before}:{})})).data.messages;
    // Paid messages the AI sent in this chat, by their Stacked id, so the inbox shows the real items and whether he bought.
    const conv=this.store.all<Conversation>('conversation',creatorId).find(c=>c.platform?.kind==='stacked'&&c.platform.channelUrl===channelUrl);
    const offers=new Map((conv?.state.offers??[]).filter(o=>o.externalId).map(o=>[o.externalId!,o])),catalog=new Map(this.engine.catalog(creatorId).map(m=>[m.id,m]));
    // Her AI replies carry what they were meant to do (the hover card) and the owner's 👍 / 🚩 on them.
    const infos=conv?replyInfos(this.engine,conv):new Map();
    return {conversationId:conv?.id,feedback:conv?this.store.all<QaFeedback>('qa_feedback',creatorId).filter(f=>f.conversationId===conv.id):[],
      messages:list.sort((a,b)=>a.messageId-b.messageId).map(m=>{const v=this.messageView(m,uid,offers,catalog);return v.jobId&&infos.has(v.jobId)?{...v,info:infos.get(v.jobId)}:v;})};
  }
  async openChat(creatorId:string,fanUserId:string){const uid=this.userIdOf(creatorId);return this.chatView(creatorId,uid,(await this.api().openChat(uid,fanUserId)).data);}
  markRead(creatorId:string,channelUrl:string){const uid=this.userIdOf(creatorId);return this.write(creatorId,'chat.read',{channelUrl},()=>this.api().markRead(uid,channelUrl));}
  deleteMessage(creatorId:string,channelUrl:string,messageId:number){const uid=this.userIdOf(creatorId);return this.write(creatorId,'chat.delete_message',{channelUrl,messageId},()=>this.api().deleteMessage(uid,channelUrl,messageId));}
  /** An operator's message from the Stacked inbox. A double click reuses `key`, so Stacked sends it once. */
  send(creatorId:string,channelUrl:string,input:SendInput){
    const uid=this.userIdOf(creatorId),key=input.key||randomUUID(),api=this.api();
    const assets=input.assetPublicIds??[],detail={channelUrl,kind:input.kind,assets:assets.length,priceUsd:input.priceUsd};
    if(input.kind==='text'&&!input.text?.trim())throw new Error('Write a message first');
    if((input.kind==='media'||input.kind==='ppv')&&!assets.length)throw new Error('Pick at least one vault item');
    if(input.kind==='ppv'&&!(Number(input.priceUsd)>=1))throw new Error('A paid message costs at least $1');
    if(input.kind==='tip'&&!(Number(input.priceUsd)>0))throw new Error('Enter the tip amount');
    return this.write(creatorId,`chat.send_${input.kind}`,detail,async()=>{
      if(input.kind==='text')return (await api.sendText(uid,channelUrl,{text:input.text!.trim(),sendIdempotencyKey:key})).data;
      if(input.kind==='media')return (await api.sendMedia(uid,channelUrl,{assetPublicIds:assets,sendIdempotencyKey:key,...(input.caption?.trim()?{caption:input.caption.trim()}:{})})).data;
      if(input.kind==='ppv')return (await api.sendPpv(uid,channelUrl,{assetPublicIds:assets,unitAmount:cents(input.priceUsd!),sendIdempotencyKey:key,...(input.caption?.trim()?{caption:input.caption.trim()}:{})})).data;
      return (await api.sendTipRequest(uid,channelUrl,{unitAmount:cents(input.priceUsd!),sendIdempotencyKey:key,...(input.note?.trim()?{note:input.note.trim()}:{})})).data;
    });
  }

  // ── Fans and lists ──
  private async allMembers(creatorId:string){
    return this.memo(`${creatorId}:members`,30_000,async()=>{const uid=this.userIdOf(creatorId),out:Member[]=[];
      for(let offset:number|undefined=0;offset!==undefined&&out.length<1000;){const page:ListMembersResponse=(await this.api().listMembers(uid,{limit:100,offset,status:'all'})).data;out.push(...page.members);offset=page.nextOffset;}
      return out;});
  }
  async members(creatorId:string,q:{search?:string;status?:string;sort?:string;offset?:number}={}){
    const uid=this.userIdOf(creatorId);
    return (await this.api().listMembers(uid,{limit:50,offset:q.offset,search:q.search||undefined,status:(q.status||'all') as any,sort:(q.sort||'joined_desc') as any})).data;
  }
  async member(creatorId:string,fanUserId:string){
    const uid=this.userIdOf(creatorId),api=this.api();
    const [member,subscriptions,transactions]=await Promise.all([api.getMember(uid,fanUserId).then(r=>r.data),api.listMemberSubscriptions(uid,fanUserId,{limit:20}).then(r=>r.data.subscriptions).catch(()=>[]),api.listTransactions(uid,{buyerUserId:fanUserId,limit:100}).then(r=>r.data.transactions)]);
    const conv=this.localConversation(creatorId,fanUserId),note=conv?.fan.note??this.store.get<{note:string}>('fan_note',`${creatorId}:${fanUserId}`)?.note;
    return {member,subscriptions,transactions,note,ai:{pilot:this.sync.config().pilotFanUserIds.includes(fanUserId),conversationId:conv?.id}};
  }
  /**
   * The inbox side panel: what he spent and on what (the items, when the AI sold them), what still waits for him to open,
   * the AI's status with him and what the AI knows about him. Amounts from Stacked are cents; offer prices are dollars.
   */
  async fanPanel(creatorId:string,fanUserId:string){
    const base=await this.member(creatorId,fanUserId),conv=this.localConversation(creatorId,fanUserId),offers=conv?.state.offers??[];
    const catalog=new Map(this.engine.catalog(creatorId).map(m=>[m.id,m]));
    const item=(id:string)=>{const m=catalog.get(id);return {id,name:m?.name&&m.name!==id?m.name:undefined,type:m?.type,thumb:m?.thumb,description:m?.description};};
    const net=(t:Transaction)=>t.paidUnitAmount-(t.refundedUnitAmount??0),paid=(base.transactions as Transaction[]).filter(t=>t.status==='succeeded');
    // A payment the sync matched to one of the AI's paid messages names the offer, so the items he bought are known.
    const purchases=paid.map(t=>{const offerId=this.store.get<{offerId?:string}>('stacked_tx',t.transactionId)?.offerId,offer=offerId?offers.find(o=>o.id===offerId):undefined;
      return {id:t.transactionId,type:t.type,at:t.occurredAt,amount:net(t),byAi:!!offer,items:(offer?.mediaIds??[]).map(item)};});
    const sum=(re:RegExp)=>paid.filter(t=>re.test(t.type)).reduce((n,t)=>n+net(t),0);
    return {...base,purchases,
      waiting:offers.filter(o=>o.status==='sent'||o.status==='unpurchased').map(o=>({id:o.id,at:iso(o.sentAt),price:o.price,status:o.status,items:o.mediaIds.map(item)})),
      totals:{spent:paid.reduce((n,t)=>n+net(t),0),ppv:sum(/ppv|message|post|paid_link|collection/),tips:sum(/tip|payment_request/),subscriptions:sum(/member|subscri/),highest:Math.max(0,...paid.map(net)),lastPaidAt:paid.map(t=>t.occurredAt).sort().at(-1)},
      dossier:fanDossier(this.engine,creatorId,fanUserId),
      ai:{...base.ai,paused:conv?.paused??false,takeover:conv?.takeover??false,liveSend:this.sync.config().liveSend},
      // His local chat, so the fan panel can show the facts list (server/facts.ts).
      conversationId:conv?.id,nickname:conv?.fan.nickname,
      // The Director's read of him (tier and chat style), and the list it would add him to when Dashboard actions are off.
      director:conv?{...readFan(conv.state,conv.fan,this.engine.creatorFor(conv).config),suggestion:conv.fan.listSuggestion}:undefined};
  }
  /** Adds the fan to the AI pilot (the AI chats with him) or takes him off it; no pilot fans left also stops live sending. */
  setPilot(fanUserId:string,on:boolean){
    // An empty list means every fan (owner 2026-10-13). Turning one fan on must not shrink "everyone" to that fan
    // (owner 2026-11-25: one click on Oct 24 left the AI answering a single fan for a month).
    if(on&&!this.sync.config().pilotFanUserIds.length){this.store.audit('stacked_pilot_added',{fanUserId,everyFan:true});return this.sync.config();}
    const ids=this.sync.config().pilotFanUserIds.filter(id=>id!==fanUserId);
    if(on){if(ids.length>=50)throw new Error('The AI pilot holds 50 fans at most');ids.push(fanUserId);}
    this.store.audit(on?'stacked_pilot_added':'stacked_pilot_removed',{fanUserId});
    return this.sync.saveConfig({pilotFanUserIds:ids,...(!ids.length?{liveSend:false}:{})});
  }
  async followers(creatorId:string,q:{cursor?:string;search?:string}={}){const uid=this.userIdOf(creatorId);return (await this.api().listFollowers(uid,{limit:100,cursor:q.cursor||undefined,search:q.search||undefined})).data;}
  async lists(creatorId:string){const uid=this.userIdOf(creatorId);return (await this.api().listMemberLists(uid,{includeSystemLists:true})).data.memberLists;}
  async listMembers(creatorId:string,listId:string,offset?:number){const uid=this.userIdOf(creatorId);return (await this.api().listMemberListMembers(uid,listId,{limit:100,offset})).data;}
  createList(creatorId:string,name:string,userIds?:string[]){const uid=this.userIdOf(creatorId);return this.after(creatorId,this.write(creatorId,'list.create',{members:userIds?.length??0},async()=>(await this.api().createMemberList(uid,name.trim(),userIds)).data));}
  renameList(creatorId:string,listId:string,name:string){const uid=this.userIdOf(creatorId);return this.after(creatorId,this.write(creatorId,'list.rename',{listId},async()=>(await this.api().renameMemberList(uid,listId,name.trim())).data));}
  deleteList(creatorId:string,listId:string){const uid=this.userIdOf(creatorId);return this.after(creatorId,this.write(creatorId,'list.delete',{listId},()=>this.api().deleteMemberList(uid,listId)));}
  setListMembers(creatorId:string,listId:string,userIds:string[],remove:boolean){
    const uid=this.userIdOf(creatorId);
    return this.after(creatorId,this.write(creatorId,remove?'list.remove_members':'list.add_members',{listId,members:userIds.length},async()=>(await (remove?this.api().removeListMembers(uid,listId,userIds):this.api().addListMembers(uid,listId,userIds))).data));
  }
  /** After a real list change, the AI's copy of her lists follows at once. */
  private async after<T extends {dryRun:boolean}>(creatorId:string,done:Promise<T>){const r=await done;if(!r.dryRun)void this.syncLists(creatorId).catch(()=>{});return r;}
  /**
   * Her Stacked lists into hole.fm (owner 2026-10-13: "the lists here and in Creator AI Settings are not in sync"): the page's
   * list record (Creator AI Settings → Fan lists, Script Center targeting) and each AI chat's own lists, so a list's mode,
   * aggressiveness and scripts apply to the fans on it. Custom lists only: All Members / Following Only follow his subscription.
   */
  async syncLists(creatorId:string){
    const lists=await this.lists(creatorId);this.forget(creatorId);
    const byFan=await this.membership(creatorId,lists),ids=new Set(lists.map(l=>l.listId));let changed=0;const touched:string[]=[];
    this.store.transaction(()=>{
      this.store.put('lists',creatorId,lists.map(l=>({id:l.listId,name:l.name,count:l.memberCount,system:l.isSystem})),creatorId);
      for(const conv of this.store.all<Conversation>('conversation',creatorId)){
        if(conv.platform?.kind!=='stacked')continue;
        // Lists that are not hers on Stacked (a local one, a test list) stay; her Stacked lists follow Stacked.
        const next=[...new Set([...conv.fan.lists.filter(id=>!ids.has(id)&&!/^[0-9a-f-]{20,}$/i.test(id)),...(byFan.get(conv.platform.fanUserId)??[])])];
        if(next.length===conv.fan.lists.length&&next.every(id=>conv.fan.lists.includes(id)))continue;
        conv.fan={...conv.fan,lists:next};conv.revision++;this.store.put('conversation',conv.id,conv,creatorId);changed++;touched.push(conv.id);
      }
    });
    // Only the chats whose lists changed (owner 2026-10-25): invalidating the whole creator every 10 minutes threw away
    // every reply waiting its human-like delay.
    for(const id of touched)this.engine.invalidate(id);
    if(changed)this.store.audit('stacked_lists_synced',{lists:lists.length,chats:changed},creatorId);
    return {lists:lists.length,chats:changed};
  }
  /** Which custom lists each fan is on (system lists are left out: they are derived by Stacked). */
  /** The list ids a fan is in (non-system lists), for the Director's list read and its auto-lists. */
  async fanListIds(creatorId:string,fanUserId:string){const lists=await this.lists(creatorId);return (await this.membership(creatorId,lists)).get(fanUserId)??[];}
  private async membership(creatorId:string,lists:MemberList[]){
    return this.memo(`${creatorId}:membership`,30_000,async()=>{const byFan=new Map<string,string[]>();
      for(const list of lists.filter(l=>!l.isSystem).slice(0,30))for(let offset:number|undefined=0;offset!==undefined;){
        const page=await this.listMembers(creatorId,list.listId,offset);for(const m of page.members)byFan.set(m.userId,[...(byFan.get(m.userId)??[]),list.listId]);offset=page.nextOffset;if((offset??0)>2000)break;}
      return byFan;});
  }

  // ── Vault ──
  async vault(creatorId:string,q:{type?:string;offset?:number;limit?:number}={}){
    const uid=this.userIdOf(creatorId);
    return (await this.api().listLibraryAssets(uid,{limit:Math.min(q.limit??60,100),offset:q.offset,mediaType:(['image','video','audio'].includes(q.type??'')?q.type:undefined) as any})).data;
  }
  private async allAssets(creatorId:string){
    return this.memo(`${creatorId}:assets`,30_000,async()=>{const out:LibraryAsset[]=[];for(let offset:number|undefined=0;offset!==undefined&&out.length<2000;){const page=await this.vault(creatorId,{offset,limit:100});out.push(...page.assets);offset=page.nextOffset;}return out;});
  }
  async assetState(creatorId:string,assetPublicId:string){const uid=this.userIdOf(creatorId);return (await this.api().getLibraryAsset(uid,assetPublicId)).data;}
  deleteAsset(creatorId:string,assetPublicId:string){const uid=this.userIdOf(creatorId);return this.write(creatorId,'vault.delete',{assetPublicId},()=>this.api().deleteLibraryAsset(uid,assetPublicId));}
  /** Uploads one file into the vault: S3 multipart parts for images and audio, Bunny TUS for videos. */
  upload(creatorId:string,file:{bytes:Buffer;mimeType:string;name:string}){
    const uid=this.userIdOf(creatorId),api=this.api();
    if(!/^(image|video|audio)\//.test(file.mimeType))throw new Error('Only images, videos and audio can go in the vault');
    if(!file.bytes.length)throw new Error('The file is empty');
    return this.write(creatorId,'vault.upload',{mimeType:file.mimeType,bytes:file.bytes.length},async()=>{
      const [target]=(await api.startUploads(uid,[{mimeType:file.mimeType,fileSize:file.bytes.length}])).data.assets;
      if(target.fileUpload){
        const t=target.fileUpload,etags:string[]=[];
        for(const [index,url] of t.urls.entries()){
          const part=file.bytes.subarray(index*t.partSize,(index+1)*t.partSize);
          const response=await this.fetchImpl(url,{method:'PUT',headers:{'Content-Type':'application/octet-stream'},body:part as unknown as BodyInit,redirect:'error'});
          const etag=response.headers.get('ETag');if(!response.ok||!etag)throw new Error(`Upload part ${index+1} of ${t.urls.length} failed (${response.status})`);etags.push(etag);
        }
        await api.completeUploads(uid,[{bucket:t.bucket,key:t.key,uploadId:t.uploadId,etags}]);
      }else if(target.bunnyUpload){
        const b=target.bunnyUpload,b64=(s:string)=>Buffer.from(s,'utf8').toString('base64');
        const auth={AuthorizationSignature:b.tusSignature,AuthorizationExpire:String(b.uploadExpiration),VideoId:b.videoId,LibraryId:b.libraryId,'Tus-Resumable':'1.0.0'};
        const create=await this.fetchImpl('https://video.bunnycdn.com/tusupload',{method:'POST',headers:{...auth,'Upload-Length':String(file.bytes.length),'Upload-Metadata':`filetype ${b64(file.mimeType)},title ${b64(file.name||'video')}`},redirect:'error'});
        const location=create.headers.get('Location');if(!create.ok||!location)throw new Error(`Video upload could not start (${create.status})`);
        const target2=new URL(location,'https://video.bunnycdn.com/tusupload').toString(),chunk=32*1024*1024;
        for(let offset=0;offset<file.bytes.length;offset+=chunk){
          const part=await this.fetchImpl(target2,{method:'PATCH',headers:{...auth,'Upload-Offset':String(offset),'Content-Type':'application/offset+octet-stream'},body:file.bytes.subarray(offset,offset+chunk) as unknown as BodyInit,redirect:'error'});
          if(!part.ok)throw new Error(`Video upload stopped at ${Math.round(offset/file.bytes.length*100)}% (${part.status})`);
        }
      }else throw new Error('Stacked did not return an upload target');
      return {assetPublicId:target.assetPublicId,mediaType:target.mediaType};
    });
  }

  // ── Posts, mass messages, links, memberships ──
  async posts(creatorId:string,offset?:number){const uid=this.userIdOf(creatorId);return (await this.api().listPosts(uid,{limit:30,offset})).data;}
  createPost(creatorId:string,body:PostInput){const uid=this.userIdOf(creatorId);return this.write(creatorId,'post.create',{assets:body.assetPublicIds.length,paid:!!body.unitAmount,scheduled:!!body.scheduledAt},async()=>(await this.api().createPost(uid,body)).data);}
  updatePost(creatorId:string,postId:string,body:Partial<PostInput>){const uid=this.userIdOf(creatorId);return this.write(creatorId,'post.update',{postId},async()=>(await this.api().updatePost(uid,postId,body)).data);}
  deletePost(creatorId:string,postId:string){const uid=this.userIdOf(creatorId);return this.write(creatorId,'post.delete',{postId},()=>this.api().deletePost(uid,postId));}
  async massMessages(creatorId:string,offset?:number){const uid=this.userIdOf(creatorId);return (await this.api().listMassMessages(uid,{limit:50,offset})).data;}
  async previewMass(creatorId:string,recipients:MassAudience){const uid=this.userIdOf(creatorId);return (await this.api().previewMassMessage(uid,recipients)).data;}
  createMass(creatorId:string,body:{recipients:MassAudience;text?:string;assetPublicIds?:string[];ppv?:{assetPublicIds:string[];priceUsd:number;caption?:string};scheduledAt?:string}){
    const uid=this.userIdOf(creatorId);
    if(!body.text?.trim()&&!body.assetPublicIds?.length&&!body.ppv)throw new Error('Add a message, media or a paid item');
    if(body.ppv&&!(body.ppv.priceUsd>=1))throw new Error('A paid mass message costs at least $1');
    const wire={recipients:body.recipients,...(body.text?.trim()?{text:body.text.trim()}:{}),...(body.assetPublicIds?.length?{assetPublicIds:body.assetPublicIds}:{}),
      ...(body.ppv?{ppv:{assetPublicIds:body.ppv.assetPublicIds,unitAmount:cents(body.ppv.priceUsd),...(body.ppv.caption?.trim()?{caption:body.ppv.caption.trim()}:{})}}:{}),...(body.scheduledAt?{scheduledAt:body.scheduledAt}:{})};
    return this.write(creatorId,'mass.create',{paid:!!body.ppv,scheduled:!!body.scheduledAt,lists:body.recipients.memberListIds?.length??0},async()=>(await this.api().createMassMessage(uid,wire)).data);
  }
  cancelMass(creatorId:string,id:string){const uid=this.userIdOf(creatorId);return this.write(creatorId,'mass.cancel',{massMessageId:id},async()=>(await this.api().cancelMassMessage(uid,id)).data);}
  async massRecipients(creatorId:string,id:string,cursor?:string){const uid=this.userIdOf(creatorId);return (await this.api().listMassRecipients(uid,id,{limit:100,cursor})).data;}
  async paidLinks(creatorId:string){const uid=this.userIdOf(creatorId);return (await this.api().listPaidLinks(uid,{includeInactive:true,limit:100})).data;}
  createPaidLink(creatorId:string,body:{name:string;assetPublicIds:string[];priceUsd:number;caption?:string;expiresAt?:string}){
    const uid=this.userIdOf(creatorId);if(!(body.priceUsd>=1))throw new Error('A paid link costs at least $1');
    return this.write(creatorId,'paid_link.create',{assets:body.assetPublicIds.length},async()=>(await this.api().createPaidLink(uid,{name:body.name.trim(),assetPublicIds:body.assetPublicIds,unitAmount:cents(body.priceUsd),...(body.caption?.trim()?{caption:body.caption.trim()}:{}),...(body.expiresAt?{expiresAt:body.expiresAt}:{})})).data);
  }
  setPaidLinkActive(creatorId:string,id:string,isActive:boolean){const uid=this.userIdOf(creatorId);return this.write(creatorId,'paid_link.update',{paidLinkId:id,isActive},async()=>(await this.api().updatePaidLink(uid,id,{isActive})).data);}
  /** Tracking links with their numbers over the window (daily series for the chart): clicks, uniques, customers, purchases, sales. */
  async trackingLinks(creatorId:string,days=30){
    const uid=this.userIdOf(creatorId),links=(await this.api().listTrackingLinks(uid,{includeInactive:true})).data.trackingLinks;
    const window={startTime:iso(Date.now()-days*DAY)};
    const stats=await Promise.all(links.map(l=>this.api().trackingAnalytics(uid,l.trackingLinkId,window).then(r=>r.data).catch(()=>undefined)));
    return {days,trackingLinks:links.map((l,i)=>({...l,last30:stats[i],stats:stats[i]}))};
  }
  /** Marketing Polaris (owner 2026-10-14: subscribers, first buyers and NET per 1M views, from the chatting stats). Per tracking
   * link over [startTime, endTime): Stacked's link analytics (clicks, uniques, signups, subscriptions, purchases, NET), plus first
   * buyers = buyers whose first succeeded non-subscription purchase ever falls in the window and carries this link's code. Counts and
   * amounts only: no fan names or messages leave HoleAI. Transactions are read from 2026-01-01 (capped as allTransactions is). */
  async marketingStats(creatorId:string,startTime:string,endTime:string,whaleUsd=200){
    const uid=this.userIdOf(creatorId),links=(await this.api().listTrackingLinks(uid,{includeInactive:true})).data.trackingLinks;
    const stats=await Promise.all(links.map(l=>this.api().trackingAnalytics(uid,l.trackingLinkId,{startTime,endTime}).then(r=>r.data).catch(()=>undefined)));
    const all=await this.allTransactions(creatorId,{startTime:'2026-01-01T00:00:00Z',endTime});
    const firstBuy=new Map<string,Transaction>(),firstSub=new Map<string,Transaction>(),subTimes=new Map<string,number[]>(),buys=new Map<string,number[]>(),spent=new Map<string,number>(),whaleAt=new Map<string,number>(),limit=Math.round(whaleUsd*100);
    for(const t of [...all].sort((a,b)=>Date.parse(a.occurredAt)-Date.parse(b.occurredAt))){
      if(t.status!=='succeeded'||!t.buyerUserId)continue;
      // Whales (Marketing weekly KPIs, owner 2026-10-14): the moment a fan's total paid spend first passes the whale line.
      const total=(spent.get(t.buyerUserId)??0)+(t.paidUnitAmount??0);spent.set(t.buyerUserId,total);
      if(total>limit&&!whaleAt.has(t.buyerUserId))whaleAt.set(t.buyerUserId,Date.parse(t.occurredAt));
      if(/member|subscri/.test(t.type)){if(!firstSub.has(t.buyerUserId))firstSub.set(t.buyerUserId,t);(subTimes.get(t.buyerUserId)??subTimes.set(t.buyerUserId,[]).get(t.buyerUserId)!).push(Date.parse(t.occurredAt));continue;}
      if(!firstBuy.has(t.buyerUserId))firstBuy.set(t.buyerUserId,t);
      (buys.get(t.buyerUserId)??buys.set(t.buyerUserId,[]).get(t.buyerUserId)!).push(Date.parse(t.occurredAt));
    }
    const from=Date.parse(startTime),to=Date.parse(endTime),firstByCode=new Map<string,number>();
    // Repeat buyers (OFM Gate 8, owner 2026-10-19): a first buyer of this window who buys again (any succeeded
    // non-subscription purchase) within 14 days of the first purchase. firstBuyersMatured14d = first buyers whose 14 days
    // have fully passed by endTime, so the repeat-buyer rate is only read on a mature cohort.
    const repeatByCode=new Map<string,number>(),maturedByCode=new Map<string,number>(),repeatMaturedByCode=new Map<string,number>(),D14=14*24*3600*1000;
    for(const [buyer,t] of firstBuy){const at=Date.parse(t.occurredAt);if(!(at>=from&&at<to&&t.trackingLinkCode))continue;
      const code=t.trackingLinkCode;firstByCode.set(code,(firstByCode.get(code)??0)+1);
      const again=(buys.get(buyer)??[]).some(x=>x>at&&x<=at+D14);
      if(again)repeatByCode.set(code,(repeatByCode.get(code)??0)+1);
      if(at+D14<=to){maturedByCode.set(code,(maturedByCode.get(code)??0)+1);if(again)repeatMaturedByCode.set(code,(repeatMaturedByCode.get(code)??0)+1);}}
    // First-buyer cohort (OFM Gate 8, owner 2026-10-19): fans whose FIRST subscription (paid subscription transaction)
    // falls in the window on this link; matured = their 7 days have passed by endTime; converted = their first
    // non-subscription purchase happened within 7 days after subscribing. Free subscriptions may not create a
    // transaction, so Marketing compares newSubscribersTx with the link's analytics subscriptions before scoring.
    const D7=7*24*3600*1000,subTx=new Map<string,number>(),subMat=new Map<string,number>(),fbMat=new Map<string,number>();
    for(const [buyer,s] of firstSub){const at=Date.parse(s.occurredAt);if(!(at>=from&&at<to&&s.trackingLinkCode))continue;
      const code=s.trackingLinkCode;subTx.set(code,(subTx.get(code)??0)+1);
      if(at+D7<=to){subMat.set(code,(subMat.get(code)??0)+1);const fb=firstBuy.get(buyer);
        if(fb){const p=Date.parse(fb.occurredAt);if(p>=at&&p<=at+D7)fbMat.set(code,(fbMat.get(code)??0)+1);}}}
    // Month-1 renewal (owner 2026-10-20 retention loop): of the paid subscribers who first subscribed on this link in the
    // window and whose 35 days have passed, how many paid another subscription 25-45 days after the first one.
    const DAY=24*3600*1000,dueMap=new Map<string,number>(),renewMap=new Map<string,number>();
    for(const [buyer,s] of firstSub){const at=Date.parse(s.occurredAt);if(!(at>=from&&at<to&&s.trackingLinkCode)||at+35*DAY>to)continue;
      const code=s.trackingLinkCode;dueMap.set(code,(dueMap.get(code)??0)+1);
      if((subTimes.get(buyer)??[]).some(x=>x>at+25*DAY&&x<=at+45*DAY))renewMap.set(code,(renewMap.get(code)??0)+1);}
    const whaleTimes=[...whaleAt.values()];
    return {window:{startTime,endTime},transactionsRead:all.length,transactionsCapped:all.length>=2000,
      whales:{thresholdUsd:whaleUsd,total:whaleTimes.filter(at=>at<to).length,new:whaleTimes.filter(at=>at>=from&&at<to).length},
      links:links.map((l,i)=>{const s=stats[i];return {name:l.name,code:l.code,trackingLinkId:l.trackingLinkId,createdAt:l.createdAt,
        clicks:s?.clicks??null,uniqueVisitors:s?.uniqueVisitors??null,signups:s?.signups??null,subscriptions:s?.subscriptions??null,
        purchases:s?.purchases??null,netUnitAmount:s?.netUnitAmount??null,currency:s?.currency??'usd',firstBuyers:firstByCode.get(l.code)??0,repeatBuyers:repeatByCode.get(l.code)??0,firstBuyersMatured14d:maturedByCode.get(l.code)??0,repeatBuyersMatured14d:repeatMaturedByCode.get(l.code)??0,newSubscribersTx:subTx.get(l.code)??0,subscribersMatured7d:subMat.get(l.code)??0,firstPpvBuyersMatured7d:fbMat.get(l.code)??0,subscribersDue30d:dueMap.get(l.code)??0,renewed30d:renewMap.get(l.code)??0,
        series:(s?.series??[]).map(x=>({day:x.bucketStart.slice(0,10),subscriptions:x.subscriptions,purchases:x.purchases,netUnitAmount:x.netUnitAmount}))};})};
  }
  createTrackingLink(creatorId:string,name:string,destinationUrl?:string){const uid=this.userIdOf(creatorId);return this.write(creatorId,'tracking_link.create',{},async()=>(await this.api().createTrackingLink(uid,{name:name.trim(),...(destinationUrl?{destinationUrl}:{})})).data);}
  deleteTrackingLink(creatorId:string,id:string){const uid=this.userIdOf(creatorId);return this.write(creatorId,'tracking_link.delete',{trackingLinkId:id},()=>this.api().deleteTrackingLink(uid,id));}
  async memberships(creatorId:string){const uid=this.userIdOf(creatorId),[tiers,promotions]=await Promise.all([this.api().listTiers(uid,{includeInactive:true}),this.api().listPromotions(uid)]);return {tiers:tiers.data.tiers,promotions:promotions.data.promotions};}
  createTier(creatorId:string,body:{name:string;priceUsd:number;description?:string;trialPeriodDays?:number}){const uid=this.userIdOf(creatorId);return this.write(creatorId,'tier.create',{},async()=>(await this.api().createTier(uid,{name:body.name.trim(),unitAmount:cents(body.priceUsd),...(body.description?{description:body.description}:{}),...(body.trialPeriodDays?{trialPeriodDays:body.trialPeriodDays}:{})})).data);}
  updateTier(creatorId:string,id:string,body:{name?:string;priceUsd?:number;description?:string}){const uid=this.userIdOf(creatorId);return this.write(creatorId,'tier.update',{tierId:id},async()=>(await this.api().updateTier(uid,id,{...(body.name?{name:body.name}:{}),...(body.description!==undefined?{description:body.description}:{}),...(body.priceUsd!==undefined?{unitAmount:cents(body.priceUsd)}:{})})).data);}
  deleteTier(creatorId:string,id:string){const uid=this.userIdOf(creatorId);return this.write(creatorId,'tier.delete',{tierId:id},()=>this.api().deleteTier(uid,id));}
  createPromotion(creatorId:string,body:{discountPercent:number;tierStripeProductIds:string[];endsAt?:string;maxRedemptions?:number}){const uid=this.userIdOf(creatorId);return this.write(creatorId,'promotion.create',{discountPercent:body.discountPercent},async()=>(await this.api().createPromotion(uid,body)).data);}
  stopPromotion(creatorId:string,id:string){const uid=this.userIdOf(creatorId);return this.write(creatorId,'promotion.stop',{promotionId:id},()=>this.api().stopPromotion(uid,id));}

  // ── Earnings ──
  private windowOf(w:Window){const end=w.endTime??iso(Date.now()),start=w.startTime??iso(Date.parse(end)-(w.days??30)*DAY);return {startTime:start,endTime:end};}
  private async allTransactions(creatorId:string,w:Window){
    const win=this.windowOf(w);
    return this.memo(`${creatorId}:tx:${win.startTime.slice(0,13)}`,30_000,async()=>{const uid=this.userIdOf(creatorId),out:Transaction[]=[];
      for(let cursor:string|undefined;out.length<2000;){const page=(await this.api().listTransactions(uid,{...win,limit:250,cursor})).data;out.push(...page.transactions);if(!page.nextCursor)break;cursor=page.nextCursor;}
      return out;});
  }
  async insights(creatorId:string,w:Window={}){
    const uid=this.userIdOf(creatorId),win=this.windowOf(w);
    const [earnings,subscribers,transactions]=await Promise.all([this.api().earnings(uid,win).then(r=>r.data.earnings[0]),this.api().subscriberSummary(uid,win).then(r=>r.data.summaries[0]),this.allTransactions(creatorId,w)]);
    return {window:win,earnings,subscribers,breakdown:breakdown(transactions),transactions:transactions.slice(0,100)};
  }
  async transactions(creatorId:string,q:{cursor?:string;type?:string}={}){const uid=this.userIdOf(creatorId);return (await this.api().listTransactions(uid,{limit:100,cursor:q.cursor||undefined,type:q.type||undefined,includeFailed:true})).data;}

  // ── HoleAI's own pages, fed by Stacked ──
  /** Fan Center: every Stacked member, with spend, lists, HoleAI notes and whether the AI looks after the chat. */
  async fanCenter(creatorId:string){
    const [members,lists,transactions]=await Promise.all([this.allMembers(creatorId),this.lists(creatorId),this.allTransactions(creatorId,{days:365})]);
    const on=await this.membership(creatorId,lists),spend=spendMap(transactions);
    const fans=members.map(m=>{
      const s=spend[m.userId],conv=this.localConversation(creatorId,m.userId),note=conv?.fan.note??this.store.get<{note:string}>('fan_note',`${creatorId}:${m.userId}`)?.note;
      return {id:m.userId,name:m.displayName||m.username||'Fan',username:m.username??m.userId,spend:s?.total??dollars(m.totalSpend.unitAmount),ppv:s?.ppvTotal??0,ppvCount:s?.ppvCount??0,tips:s?.tipTotal??0,biggest:s?.highest??0,
        lastPurchaseAt:s?.lastAt??null,status:['active','expiring','past_due'].includes(m.status)?'active':'expired',entryType:'paid',lastSeen:m.lastActiveAt??null,lastReplyAt:null,
        expiredAt:m.canceledAt??null,lists:on.get(m.userId)??[],note,ai:{pilot:this.sync.config().pilotFanUserIds.includes(m.userId),conversationId:conv?.id}};
    });
    return {fans,lists:lists.map(l=>({id:l.listId,name:l.name,type:l.isSystem?'fans':'custom',count:l.memberCount}))};
  }
  async dashLists(creatorId:string){return (await this.lists(creatorId)).map(l=>({id:l.listId,name:l.name,type:l.isSystem?'fans':'custom',count:l.memberCount}));}
  async dashVault(creatorId:string,q:{offset?:number;limit?:number;type?:string}={}){
    const page=await this.vault(creatorId,{offset:q.offset,limit:q.limit??60,type:q.type==='photo'?'image':q.type});
    return {items:page.assets.map(a=>({id:a.assetPublicId,type:a.mediaType==='image'?'photo':a.mediaType,thumb:a.thumbnailUrl??a.url,full:a.url??a.thumbnailUrl,createdAt:a.createdAt,duration:a.durationSec,title:a.title,likes:0,buyers:0,tips:0})),hasMore:page.nextOffset!==undefined,nextOffset:page.nextOffset};
  }
  async dashVaultLists(creatorId:string){
    const all=await this.allAssets(creatorId),photos=all.filter(a=>a.mediaType==='image').length,videos=all.filter(a=>a.mediaType==='video').length;
    return [{id:'all',name:'All media',type:'all',photos,videos,total:all.length}];
  }
  async dashMass(creatorId:string){
    const [mass,lists]=await Promise.all([this.massMessages(creatorId),this.lists(creatorId)]);
    const names=new Map(lists.map(l=>[l.listId,l.name])),audience=(m:MassMessage)=>[...(m.recipients.memberListIds??[]).map(id=>names.get(id)??'List'),...(m.recipients.userIds?.length?[`${m.recipients.userIds.length} fan${m.recipients.userIds.length===1?'':'s'}`]:[])].join(', ')||'Selected fans';
    const price=(m:MassMessage)=>dollars(m.ppv?.unitAmount);
    const messages=mass.massMessages.filter(m=>m.state!=='scheduled').map(m=>({id:m.massMessageId,text:m.text??m.ppv?.caption??'',sentAt:m.completedAt??m.startedAt??m.createdAt,sent:m.sentCount??0,viewed:0,purchased:m.purchaseCount??0,
      revenue:(m.purchaseCount??0)*price(m),price:price(m),mediaCount:(m.assetPublicIds?.length??0)+(m.ppv?.assetPublicIds.length??0),type:m.ppv?'ppv':'free',status:m.state==='canceled'||m.state==='reverted'?'unsent':'active',canUnsend:false,audience:audience(m)}));
    const queue=mass.massMessages.filter(m=>m.state==='scheduled').map(m=>({id:m.massMessageId,text:m.text??m.ppv?.caption??'',scheduleAt:m.scheduledAt,createdAt:m.createdAt,price:price(m),audience:audience(m),mediaFiles:[...(m.assetPublicIds??[]),...(m.ppv?.assetPublicIds??[])]}));
    return {messages,best:[...messages].filter(m=>m.revenue>0).sort((a,b)=>b.revenue-a.revenue).slice(0,3),queue};
  }
  async dashChats(creatorId:string){
    const {chats}=await this.chats(creatorId);
    return chats.map(c=>({id:c.fanUserId,name:c.name,username:c.username,unread:c.unread,lastText:c.lastMessage?.text||(c.lastMessage?.media.length?'Media':''),lastAt:c.lastMessage?iso(c.lastMessage.at):null,
      lastFromCreator:!!c.lastMessage?.fromCreator,lastIsTip:/TIP/i.test(c.lastMessage?.type??''),lastMediaCount:c.lastMessage?.media.length??0,meta:{name:c.name,username:c.username,lastSeen:c.lastSeenAt?iso(c.lastSeenAt):null}}));
  }
  async dashSpend(creatorId:string){return spendMap(await this.allTransactions(creatorId,{days:365}));}
  async dashFanSales(creatorId:string,fanUserId:string){
    const uid=this.userIdOf(creatorId),txs=(await this.api().listTransactions(uid,{buyerUserId:fanUserId,limit:100})).data.transactions.filter(t=>t.type!=='membership'&&t.status==='succeeded');
    const conv=this.localConversation(creatorId,fanUserId),offers=(conv?.state.offers??[]).filter(o=>o.status!=='unlocked');
    return [...txs.map(t=>({id:t.transactionId,at:t.occurredAt,price:dollars(t.paidUnitAmount),paid:true,media:0,text:t.type==='ppv_message'?'Paid message':t.type.replace(/_/g,' '),thumbs:[]})),
      ...offers.map(o=>({id:o.id,at:iso(o.sentAt),price:o.price,paid:false,media:o.mediaIds.length,text:'Sent by the AI, not bought yet',thumbs:[]}))];
  }
  /** Analytics rows for every linked Stacked page, in the dashboard's per-creator shape (dollars). */
  async dashAnalytics(period:string){
    const days=period==='day'?1:period==='week'?7:period==='year'?365:period==='all'?3650:30,accounts=await this.accounts();
    const perCreator=await Promise.all(accounts.filter(a=>a.linked).map(async a=>({id:a.id,name:a.name,username:a.username,earnings:breakdown(await this.allTransactions(a.id,{days}))})));
    return {perCreator};
  }
  /** Creator Analytics detail for a Stacked page, from its real payments (same shape as the dashboard's other pages). */
  async dashAnalyticsDetail(creatorId:string,period:string){
    const days=period==='day'?1:period==='week'?7:period==='year'?365:period==='all'?3650:30,end=Date.now(),start=end-days*DAY;
    const uid=this.userIdOf(creatorId);
    const [all,summary]=await Promise.all([this.allTransactions(creatorId,{days:Math.max(2*days,365)}),this.api().subscriberSummary(uid,{startTime:iso(start),endTime:iso(end)}).then(r=>r.data.summaries[0]).catch(()=>undefined)]);
    const paid=all.filter(t=>t.status==='succeeded'&&t.buyerUserId).map(t=>({...t,at:Date.parse(t.occurredAt),usd:dollars(t.paidUnitAmount-(t.refundedUnitAmount??0))}));
    const now=paid.filter(t=>t.at>=start),prev=paid.filter(t=>t.at>=start-days*DAY&&t.at<start);
    const sum=(xs:{usd:number}[])=>Math.round(xs.reduce((n,x)=>n+x.usd,0)*100)/100,gross=sum(now),prevGross=sum(prev);
    const kinds=(xs:Transaction[])=>{const b=breakdown(xs);return {subscriptions:b.subscriptions,messages:b.messages,tips:b.tips,posts:b.posts};};
    const k=kinds(now),labels:Record<string,string>={messages:'Messages',subscriptions:'Subscriptions',tips:'Tips',posts:'Posts'};
    const buyers=new Map<string,number>();for(const t of now)buyers.set(t.buyerUserId!,(buyers.get(t.buyerUserId!)??0)+t.usd);
    const firstBuy=new Map<string,{at:number;usd:number}>();for(const t of [...paid].sort((a,b)=>a.at-b.at))if(!firstBuy.has(t.buyerUserId!))firstBuy.set(t.buyerUserId!,{at:t.at,usd:t.usd});
    const fresh=[...buyers.keys()].filter(id=>firstBuy.get(id)!.at>=start),freshRevenue=sum(now.filter(t=>fresh.includes(t.buyerUserId!)));
    const ranked=[...buyers.values()].sort((a,b)=>b-a),top=ranked.slice(0,Math.max(1,Math.ceil(ranked.length/10))).reduce((n,x)=>n+x,0);
    const lifetime=new Map<string,number>();for(const t of paid)lifetime.set(t.buyerUserId!,(lifetime.get(t.buyerUserId!)??0)+t.usd);
    const ltv=lifetime.size?Math.round([...lifetime.values()].reduce((n,x)=>n+x,0)/lifetime.size*100)/100:0;
    const prevLifetime=new Map<string,number>();for(const t of paid.filter(x=>x.at<start))prevLifetime.set(t.buyerUserId!,(prevLifetime.get(t.buyerUserId!)??0)+t.usd);
    const bucketDays=Math.min(days,90),dayKey=(ms:number)=>new Date(ms).toISOString().slice(0,10);
    const trend=Array.from({length:bucketDays},(_,i)=>dayKey(end-(bucketDays-1-i)*DAY)),byDay=new Map<string,number>();for(const t of now)byDay.set(dayKey(t.at),(byDay.get(dayKey(t.at))??0)+t.usd);
    const subsByDay=new Map((summary?.series??[]).map(s=>[s.bucketStart.slice(0,10),s.newSubscribers] as const));
    const brackets=[['$0–10',0,10],['$10–25',10,25],['$25–50',25,50],['$50+',50,Infinity]] as const;
    const pct=(x:number)=>gross?Math.round(x/gross*1000)/10:0;
    return {window:period,rangeStart:iso(start),rangeEnd:iso(end),creatorCount:1,gross,prevGross,grossChangePct:prevGross?Math.round((gross-prevGross)/prevGross*1000)/10:0,count:now.length,
      avgPayment:now.length?Math.round(gross/now.length*100)/100:0,avgTx:now.length?Math.round(gross/now.length*100)/100:0,
      byType:Object.entries(k).map(([key,amount])=>({key,label:labels[key],amount,pct:pct(amount)})).sort((a,b)=>b.amount-a.amount),
      brackets:brackets.map(([label,lo,hi])=>{const xs=now.filter(t=>t.usd>=lo&&t.usd<hi);return {label,count:xs.length,amount:sum(xs)};}),
      payingFans:buyers.size,spendPerFan:buyers.size?Math.round(gross/buyers.size*100)/100:0,purchasesPerFan:buyers.size?Math.round(now.length/buyers.size*10)/10:0,
      topFansRevenue:Math.round(top*100)/100,topFansPct:pct(top),newFans:{revenue:freshRevenue,count:fresh.length,pct:pct(freshRevenue)},returningFans:{revenue:Math.round((gross-freshRevenue)*100)/100,count:buyers.size-fresh.length},
      firstTimeSpend:fresh.length?Math.round(fresh.reduce((n,id)=>n+firstBuy.get(id)!.usd,0)/fresh.length*100)/100:0,ltv,newSubscribers:summary?.newSubscribers??0,
      revenueTrend:trend.map(date=>({date,value:Math.round((byDay.get(date)??0)*100)/100})),subscriberTrend:trend.map(date=>({date,value:subsByDay.get(date)??0})),
      prev:{byType:kinds(prev),ltv:prevLifetime.size?Math.round([...prevLifetime.values()].reduce((n,x)=>n+x,0)/prevLifetime.size*100)/100:0}};
  }
  /** Saves a team note for a Stacked fan whose chat HoleAI has not imported; the import picks it up. */
  saveLooseNote(creatorId:string,fanUserId:string,note:string){this.store.put('fan_note',`${creatorId}:${fanUserId}`,{note:note.trim(),updatedAt:Date.now()},creatorId);}
}

/** Dollars by kind, in the dashboard's earnings shape. */
export function breakdown(transactions:Transaction[]){
  const out={total:0,subscriptions:0,posts:0,messages:0,tips:0,referrals:0,streams:0,count:0};
  for(const t of transactions){
    if(t.status!=='succeeded')continue;const amount=dollars(t.paidUnitAmount-(t.refundedUnitAmount??0));
    out.total+=amount;out.count++;
    if(/member|subscri/.test(t.type))out.subscriptions+=amount;else if(/tip/.test(t.type))out.tips+=amount;else if(/post|collection/.test(t.type))out.posts+=amount;else if(/affiliate|referral/.test(t.type))out.referrals+=amount;else out.messages+=amount;
  }
  for(const k of Object.keys(out) as (keyof typeof out)[])if(k!=='count')out[k]=Math.round(out[k]*100)/100;
  return out;
}
/** Per-fan spend in the dashboard's spend-map shape (dollars). */
export function spendMap(transactions:Transaction[]){
  const map:Record<string,{total:number;ppvTotal:number;ppvCount:number;tipTotal:number;tipCount:number;subTotal:number;count:number;highest:number;highestAt:string|null;highestType:string|null;lastAt:string|null;lastAmount:number;lastType:string|null}>={};
  for(const t of [...transactions].sort((a,b)=>Date.parse(a.occurredAt)-Date.parse(b.occurredAt))){
    if(t.status!=='succeeded'||!t.buyerUserId)continue;
    const s=map[t.buyerUserId]??={total:0,ppvTotal:0,ppvCount:0,tipTotal:0,tipCount:0,subTotal:0,count:0,highest:0,highestAt:null,highestType:null,lastAt:null,lastAmount:0,lastType:null};
    const amount=dollars(t.paidUnitAmount-(t.refundedUnitAmount??0)),type=/member|subscri/.test(t.type)?'subscription':/tip/.test(t.type)?'tip':'message';
    s.total+=amount;s.count++;
    if(type==='subscription')s.subTotal+=amount;else if(type==='tip'){s.tipTotal+=amount;s.tipCount++;}else{s.ppvTotal+=amount;s.ppvCount++;}
    if(amount>s.highest){s.highest=amount;s.highestAt=t.occurredAt;s.highestType=type;}
    s.lastAt=t.occurredAt;s.lastAmount=amount;s.lastType=type;
  }
  for(const s of Object.values(map))for(const k of ['total','ppvTotal','tipTotal','subTotal'] as const)s[k]=Math.round(s[k]*100)/100;
  return map;
}
