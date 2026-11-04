// Fanvue, read-only (owner, 2026-10-11: her selling on 3 Fanvue accounts). Each account authorises this app through
// Fanvue's own OAuth 2.0 + PKCE sign-in (https://api.fanvue.com/docs/authentication/overview): the owner signs in there, the
// tokens stay in this workspace (never printed), refresh tokens are single-use and rotated. The export reads her chats and
// messages (GET /v1/chats, GET /v1/chats/{userUuid}/messages) into the same format as her Stacked chats, names out, and
// marks paid messages with their price and whether he bought, when Fanvue's message fields say so.
// Client id and secret per account come from .env: FANVUE_1_CLIENT_ID / FANVUE_1_CLIENT_SECRET (2, 3…).
import {createHash,randomBytes} from 'node:crypto';
import type {Store} from './store.ts';
import {anonymize,hers,TURN_GAP_MS,type ChatTurn,type ImportedChat,type StackedExport} from './chats.ts';

export const FANVUE={auth:'https://auth.fanvue.com/oauth2/auth',token:'https://auth.fanvue.com/oauth2/token',api:'https://api.fanvue.com/v1',version:'2025-06-26'};
/** Read-only: her chats and profile, plus a refresh token. Override with FANVUE_SCOPES if Fanvue names them differently. */
export const fanvueScopes=(env:NodeJS.ProcessEnv=process.env)=>env.FANVUE_SCOPES??'openid offline_access read:self read:chat';
export interface FanvueSlot {slot:string;clientId:string;clientSecret:string}
export function fanvueSlots(env:NodeJS.ProcessEnv=process.env):FanvueSlot[] {
  return [1,2,3,4,5].map(n=>({slot:String(n),clientId:env[`FANVUE_${n}_CLIENT_ID`]??'',clientSecret:env[`FANVUE_${n}_CLIENT_SECRET`]??''})).filter(s=>s.clientId&&s.clientSecret);
}
interface Tokens {access_token:string;refresh_token?:string;expires_at:number}
const b64url=(b:Buffer)=>b.toString('base64').replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
const tokenKey=(slot:string)=>`fanvue:${slot}`;
export const fanvueConnected=(store:Store,slot:string)=>!!store.get<Tokens>('secret',tokenKey(slot));

/** The sign-in URL for one account: PKCE verifier and state kept server-side, single use, 15 minutes. */
export function fanvueAuthUrl(store:Store,s:FanvueSlot,redirectUri:string,now=Date.now()):string {
  const verifier=b64url(randomBytes(48)),challenge=b64url(createHash('sha256').update(verifier).digest()),state=b64url(randomBytes(24));
  store.put('meta',`fanvue_state:${state}`,{slot:s.slot,verifier,redirectUri,at:now});
  const q=new URLSearchParams({response_type:'code',client_id:s.clientId,redirect_uri:redirectUri,scope:fanvueScopes(),state,code_challenge:challenge,code_challenge_method:'S256'});
  return `${FANVUE.auth}?${q}`;
}
async function tokenRequest(s:FanvueSlot,body:Record<string,string>,fetchImpl:typeof fetch):Promise<Tokens> {
  const r=await fetchImpl(FANVUE.token,{method:'POST',headers:{Authorization:`Basic ${Buffer.from(`${s.clientId}:${s.clientSecret}`).toString('base64')}`,'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams(body)});
  const j:any=await r.json().catch(()=>({}));
  if(!r.ok||!j.access_token)throw new Error(`Fanvue sign-in failed (${r.status}${j.error?`: ${j.error}`:''})`);
  return {access_token:j.access_token,refresh_token:j.refresh_token,expires_at:Date.now()+Number(j.expires_in??3600)*1000};
}
/** Fanvue redirects back here: the state must be one we issued (single use, 15 minutes); the code becomes tokens. */
export async function fanvueCallback(store:Store,state:string,code:string,fetchImpl:typeof fetch=fetch,env:NodeJS.ProcessEnv=process.env):Promise<string> {
  const saved=store.get<{slot:string;verifier:string;redirectUri:string;at:number}>('meta',`fanvue_state:${state}`);
  if(!saved||Date.now()-saved.at>15*60_000)throw new Error('This sign-in link expired; start again from the dashboard');
  store.remove('meta',`fanvue_state:${state}`);
  const s=fanvueSlots(env).find(x=>x.slot===saved.slot);if(!s)throw new Error('That Fanvue account is not set up in .env');
  const t=await tokenRequest(s,{grant_type:'authorization_code',code,redirect_uri:saved.redirectUri,code_verifier:saved.verifier},fetchImpl);
  store.put('secret',tokenKey(s.slot),t);store.audit('fanvue_connected',{slot:s.slot});
  return s.slot;
}
const refreshing=new Map<string,Promise<Tokens>>();
/** A valid access token: refreshed when it is about to expire; one refresh at a time (refresh tokens are single-use). */
async function accessToken(store:Store,s:FanvueSlot,fetchImpl:typeof fetch,force=false):Promise<string> {
  const t=store.get<Tokens>('secret',tokenKey(s.slot));if(!t)throw new Error(`Fanvue account ${s.slot} is not connected`);
  if(!force&&t.expires_at-Date.now()>60_000)return t.access_token;
  if(!t.refresh_token)throw new Error(`Fanvue account ${s.slot} needs to sign in again`);
  let p=refreshing.get(s.slot);
  if(!p){p=tokenRequest(s,{grant_type:'refresh_token',refresh_token:t.refresh_token},fetchImpl).then(n=>{store.put('secret',tokenKey(s.slot),{...n,refresh_token:n.refresh_token??t.refresh_token});return n;}).finally(()=>refreshing.delete(s.slot));refreshing.set(s.slot,p);}
  return (await p).access_token;
}
async function get(store:Store,s:FanvueSlot,path:string,fetchImpl:typeof fetch):Promise<any> {
  const call=async(force:boolean)=>fetchImpl(`${FANVUE.api}${path}`,{headers:{Authorization:`Bearer ${await accessToken(store,s,fetchImpl,force)}`,'X-Fanvue-API-Version':FANVUE.version,Accept:'application/json'}});
  let r=await call(false);if(r.status===401)r=await call(true);
  // Rate limited: wait as Fanvue asks (or a little longer each time), a few times.
  for(let n=0;n<5&&r.status===429;n++){await new Promise(done=>setTimeout(done,Math.min(30,Number(r.headers.get('retry-after'))||2*(n+1))*1000));r=await call(false);}
  if(!r.ok)throw new Error(`Fanvue ${path.split('?')[0]}: ${r.status}`);
  return r.json();
}

// Fanvue's message fields are not all documented: read them defensively, and report the field names (never values).
const pickStr=(...v:unknown[])=>v.find(x=>typeof x==='string'&&x.trim()) as string|undefined;
const pickNum=(...v:unknown[])=>v.find(x=>typeof x==='number'&&Number.isFinite(x)) as number|undefined;
const pickBool=(...v:unknown[])=>v.find(x=>typeof x==='boolean') as boolean|undefined;
const timeOf=(m:any)=>Date.parse(pickStr(m.sentAt,m.createdAt,m.created_at,m.timestamp)??'')||0;
/** A message on her account that she wrote herself: a plain one-to-one message, not sent through an app. Fanvue marks the rest by
 *  type: its own AI (CHAT_TEXT_GENERATION / REPLY / REWRITE), automated messages, broadcasts, promotions. */
const OWN_TYPES=new Set(['SINGLE_RECIPIENT','none']);
/** Fanvue's own event messages (an unlock, a call): not chat text. */
const EVENT_TYPES=new Set(['LOCKED_MESSAGE_UNLOCKED','VOICE_CALL','MARKETING_KYC','GHOST_PROMOTION']);
/** What the export saw, to check how Fanvue's fields map: names and counts only, never text. */
export interface FanvueProbe {fields:string[];types:Record<string,number>;herMessages:number;botMessages:number;apps:number;media:{items:number;priced:number;bought:number};prices:{min:number;median:number;max:number}|null}
interface MediaInfo {kind:'photo'|'video'|'voice'|'file';price:number;paid:number;sold:boolean}

/** The media in one chat, by the message it was sent in: listed price (cents), what he paid, whether he bought it. */
async function chatMedia(store:Store,s:FanvueSlot,fan:string,fetchImpl:typeof fetch,pages:number):Promise<Map<string,MediaInfo>> {
  const by=new Map<string,MediaInfo>();let cursor:string|undefined;
  for(let k=0;k<pages;k++){
    const page=await get(store,s,`/chats/${encodeURIComponent(fan)}/media?limit=50${cursor?`&cursor=${encodeURIComponent(cursor)}`:''}`,fetchImpl);
    for(const m of (page.data??[]) as any[]){
      const id=pickStr(m.messageUuid);if(!id)continue;
      const kind=m.mediaType==='video'?'video':m.mediaType==='audio'?'voice':m.mediaType==='image'?'photo':'file';
      const price=pickNum(m.pricing?.USD?.price)??0,paid=pickNum(m.amountPaid?.USD?.price)??0,was=by.get(id);
      by.set(id,{kind:was?.kind??kind,price:Math.max(price,was?.price??0),paid:Math.max(paid,was?.paid??0),sold:!!pickStr(m.purchasedAt)||!!was?.sold});
    }
    cursor=page.nextCursor??undefined;if(!cursor)break;
  }
  return by;
}

/**
 * Her chats on one Fanvue account, as turns with paid messages marked (the same shape as her Stacked export). Paid messages
 * come from the chat's media list (listed price in cents, what he paid, `purchasedAt`). A message she did not write herself
 * (sent through a third-party app such as Substy, Fanvue's AI, automated, a broadcast) is marked `bot`: context only.
 */
export async function exportFanvue(store:Store,s:FanvueSlot,opts:{chats?:number;messages?:number}={},fetchImpl:typeof fetch=fetch):Promise<StackedExport&{fields:string[];paid:number;bought:number;probe:FanvueProbe}> {
  const chats:any[]=[];let cursor:string|undefined;
  do{const page=await get(store,s,`/chats?size=50${cursor?`&cursor=${encodeURIComponent(cursor)}`:''}`,fetchImpl);chats.push(...(page.data??[]));cursor=page.nextCursor??undefined;}while(cursor&&chats.length<(opts.chats??200));
  const fields=new Set<string>(),types:Record<string,number>={},apps=new Set<string>(),prices:number[]=[],out:ImportedChat[]=[],media={items:0,priced:0,bought:0};
  let paid=0,bought=0,herMessages=0,botMessages=0;
  for(const chat of chats.slice(0,opts.chats??200)){
    const fan=pickStr(chat.user?.uuid,chat.userUuid,chat.uuid,chat.fan?.uuid);if(!fan)continue;
    const names={fan:[chat.user?.displayName,chat.user?.handle,chat.user?.username,chat.user?.nickname].filter((x:unknown):x is string=>typeof x==='string'&&!!x),her:[] as string[]};
    const msgs:any[]=[];let before:string|undefined;
    for(let k=0;k<Math.ceil((opts.messages??400)/50);k++){
      const page=await get(store,s,`/chats/${encodeURIComponent(fan)}/messages?limit=50${before?`&sentBefore=${encodeURIComponent(before)}`:''}`,fetchImpl);
      const list:any[]=page.data??[];if(!list.length)break;
      for(const m of list)for(const key of Object.keys(m))fields.add(key);
      msgs.push(...list);const oldest=list.reduce((a,b)=>timeOf(a)<timeOf(b)?a:b);before=pickStr(oldest.sentAt,oldest.createdAt);if(list.length<50||!before)break;
    }
    if(!msgs.length)continue;
    const files=await chatMedia(store,s,fan,fetchImpl,Math.ceil((opts.messages??400)/50));
    for(const f of files.values()){media.items++;if(f.price>0)media.priced++;if(f.price>0&&f.sold)media.bought++;}
    const turns:ChatTurn[]=[];
    for(const m of msgs.sort((a,b)=>timeOf(a)-timeOf(b))){
      const sender=pickStr(m.sender?.uuid,m.senderUuid,m.sender_uuid,m.from?.uuid,m.authorUuid);
      const who:'her'|'him'=pickBool(m.isFromMe,m.fromMe,m.isOwn)??(sender?sender!==fan:false)?'her':'him';
      const type=typeof m.type==='string'&&m.type?m.type:'none';types[type]=(types[type]??0)+1;
      if(EVENT_TYPES.has(type)||m.status==='UNSENT')continue;
      const app=pickStr(m.appUuid),bot=who==='her'&&(!!app||!OWN_TYPES.has(type));
      if(who==='her'){herMessages++;if(bot)botMessages++;if(app)apps.add(app);}
      const file=files.get(String(m.uuid));
      let bubble=anonymize(pickStr(m.text,m.content,m.message,m.body)??'',names);
      let sell:ChatTurn['sell'];
      if(file&&file.price>0&&who==='her'){
        const dollars=file.price/100;paid++;if(file.sold)bought++;prices.push(dollars);
        sell=[{ppv:{price:dollars,sold:file.sold,...(file.sold&&file.paid&&file.paid<file.price?{paid:file.paid/100}:{})}}];bubble=`[PPV $${dollars}]${bubble?` ${bubble}`:''}`;
      }else if(type==='TIP'&&who==='him')bubble=`[tip]${bubble?` ${bubble}`:''}`;
      else if(!bubble&&file)bubble=file.kind==='voice'?'[voice note]':`[${file.kind}]`;
      else if(!bubble&&m.gif)bubble='[gif]';
      if(!bubble)continue;
      const at=timeOf(m),last=turns.at(-1),kinds=file?[file.kind==='voice'?'voice':file.kind] as ChatTurn['media']:undefined;
      if(last&&last.who===who&&at-last.at<TURN_GAP_MS){last.bubbles.push(bubble);last.at=at;if(bot)last.bot=true;if(sell)last.sell=[...(last.sell??[]),...sell];if(kinds)last.media=[...(last.media??[]),...kinds];continue;}
      turns.push({who,at,bubbles:[bubble],...(bot?{bot:true}:{}),...(sell?{sell}:{}),...(kinds?{media:kinds}:{}),...(last?{gap:at-last.at}:{})});
    }
    if(turns.filter(hers).length<3)continue;
    out.push({id:createHash('sha256').update(`fanvue:${s.slot}:${fan}`).digest('hex').slice(0,16),importedAt:Date.now(),source:'fanvue',turns});
  }
  const sorted=[...prices].sort((a,b)=>a-b);
  const probe:FanvueProbe={fields:[...fields].sort(),types,herMessages,botMessages,apps:apps.size,media,
    prices:sorted.length?{min:sorted[0],median:sorted[Math.floor(sorted.length/2)],max:sorted.at(-1)!}:null};
  return {creatorUserId:`fanvue-${s.slot}`,chats:out,fields:probe.fields,paid,bought,probe};
}
