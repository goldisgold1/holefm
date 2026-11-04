// Her real chats (owner, 2026-10-11): Telegram Desktop exports of the owner chatting as the creator. They teach the writer
// how she converses (whole exchanges, by move; docs/HUMAN-ARCHITECTURE.md) and give the human test its real replies.
// Privacy: the text is stored for the writer and the local human test only. Routes return counts, never text; the fan's
// names become {name}, hers {her}; handles, links, phone numbers and emails become [link].
import {createHash} from 'node:crypto';
import type {Store} from './store.ts';

/** One Telegram message, as Telegram Desktop exports it (Settings → Export chat history → JSON). */
export interface TelegramMessage {
  id:number; type:string; date_unixtime?:string; from?:string; from_id?:string;
  text?:string|(string|{type:string;text:string})[]; photo?:string; media_type?:string; sticker_emoji?:string; file?:string;
  reply_to_message_id?:number;
}
export interface TelegramExport {name?:string;type?:string;id?:number;messages:TelegramMessage[]}
export type ChatMedia='photo'|'video'|'voice'|'sticker'|'gif'|'file';
export interface ChatTurn {who:'her'|'him';at:number;bubbles:string[];replyTo?:string;media?:ChatMedia[];
  /** Time since the turn before (ms), so a new day or a long silence is visible. */
  gap?:number;
  /** Her selling in this turn (Stacked, Fanvue): a PPV with its listed price, whether it sold and what he paid when it was
   *  discounted, or a tip request. */
  sell?:{ppv?:{price:number;sold:boolean;paid?:number};tip?:{amount:number}}[];
  /** Sent on her account but not written by her: an AI chatter such as Substy (a third-party app) or a mass message. Kept as
   *  context so his replies make sense; never one of her examples, her stats or a "worked" credit. */
  bot?:boolean}
/** Her own turns: hers and written by her (not a bot or a mass message). */
export const hers=(t:ChatTurn)=>t.who==='her'&&!t.bot;
export interface ImportedChat {id:string;importedAt:number;source:string;turns:ChatTurn[]}
/** A Stacked export (tools/chats/stacked-export.ts): her chats with fans, selling marked. */
export interface StackedExport {creatorUserId:string;chats:ImportedChat[]}
export interface Sender {id:string;name:string;messages:number}

/** The senders of an export, so the owner can say which one is her (Telegram's chat name is the contact's saved name). */
export function sendersOf(json:TelegramExport):Sender[] {
  const by=new Map<string,Sender>();
  for(const m of json.messages??[]){if(m.type!=='message'||!m.from_id)continue;const s=by.get(m.from_id)??{id:m.from_id,name:m.from??'',messages:0};s.messages++;by.set(m.from_id,s);}
  return [...by.values()].sort((a,b)=>b.messages-a.messages);
}

/** Which sender is her: `me` (a sender id, or part of her display name), else the one whose name matches her creator name. */
export function herSender(json:TelegramExport,me?:string,creatorName?:string):Sender|undefined {
  const senders=sendersOf(json);
  if(senders.length!==2)return undefined;
  const pick=(q:string)=>senders.find(s=>s.id===q)??senders.find(s=>s.name&&s.name.toLowerCase().includes(q.toLowerCase()));
  if(me?.trim())return pick(me.trim());
  if(creatorName?.trim()){const hit=senders.filter(s=>s.name.toLowerCase().includes(creatorName.trim().toLowerCase()));if(hit.length===1)return hit[0];}
  return undefined;
}

/** Message text: plain parts joined; links, emails and phone numbers become [link]; custom emoji keep their emoji. */
export function normalizeText(text:TelegramMessage['text']):string {
  if(typeof text==='string')return text;
  return (text??[]).map(p=>typeof p==='string'?p:['link','text_link','email','phone','mention','mention_name'].includes(p.type)?'[link]':p.text).join('');
}

const escape=(s:string)=>s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
/** Names out, contact details out. `fan` and `her` are the display names (and their first words) to replace. */
export function anonymize(text:string,names:{fan:string[];her:string[]}):string {
  let out=text.replace(/https?:\/\/\S+|www\.\S+/gi,'[link]').replace(/[\w.+-]+@[\w-]+\.[\w.]+/g,'[link]').replace(/@\w{3,}/g,'[link]').replace(/\+?\d[\d\s().-]{7,}\d/g,'[link]');
  const words=(list:string[])=>[...new Set(list.flatMap(n=>[n.trim(),...n.trim().split(/\s+/)]).filter(w=>w.length>=3))].sort((a,b)=>b.length-a.length);
  for(const w of words(names.fan))out=out.replace(new RegExp(`\\b${escape(w)}\\b`,'gi'),'{name}');
  for(const w of words(names.her))out=out.replace(new RegExp(`\\b${escape(w)}\\b`,'gi'),'{her}');
  return out;
}

function mediaOf(m:TelegramMessage):ChatMedia|undefined {
  if(m.photo)return 'photo';
  switch(m.media_type){
    case 'sticker':return 'sticker';
    case 'voice_message':return 'voice';
    case 'video_file':case 'video_message':return 'video';
    case 'animation':return 'gif';
    default:return m.file?'file':undefined;
  }
}
const MEDIA_TEXT:Record<ChatMedia,string>={photo:'[photo]',video:'[video]',voice:'[voice note]',sticker:'[sticker]',gif:'[gif]',file:'[file]'};
/** A new turn after this long, even from the same sender. */
export const TURN_GAP_MS=6*3_600_000;

/** The export as turns: consecutive messages from one sender are one turn of bubbles. */
export function parseTelegram(json:TelegramExport,her:Sender):ImportedChat {
  const msgs=(json.messages??[]).filter(m=>m.type==='message'&&m.from_id).sort((a,b)=>Number(a.date_unixtime)-Number(b.date_unixtime)||a.id-b.id);
  const fanNames=[...new Set([json.name??'',...msgs.filter(m=>m.from_id!==her.id).map(m=>m.from??'')].filter(Boolean))];
  const names={fan:fanNames,her:[her.name].filter(Boolean)},byId=new Map(msgs.map(m=>[m.id,m]));
  const bubbleOf=(m:TelegramMessage)=>{
    const media=mediaOf(m),text=anonymize(normalizeText(m.text).trim(),names);
    if(media==='sticker')return {text:m.sticker_emoji||MEDIA_TEXT.sticker,media};
    return {text:text?(media?`${MEDIA_TEXT[media]} ${text}`:text):media?MEDIA_TEXT[media]:'',media};
  };
  const turns:ChatTurn[]=[];
  for(const m of msgs){
    const who=m.from_id===her.id?'her':'him',at=Number(m.date_unixtime)*1000,{text,media}=bubbleOf(m);
    if(!text)continue;
    const last=turns.at(-1),lastAt=last?.at??0;
    const quoted=m.reply_to_message_id?byId.get(m.reply_to_message_id):undefined;
    const replyTo=quoted?bubbleOf(quoted).text.slice(0,160)||undefined:undefined;
    if(last&&last.who===who&&at-lastAt<TURN_GAP_MS){last.bubbles.push(text);if(media)last.media=[...(last.media??[]),media];if(replyTo&&!last.replyTo)last.replyTo=replyTo;last.at=at;continue;}
    turns.push({who,at,bubbles:[text],...(media?{media:[media]}:{}),...(replyTo?{replyTo}:{}),...(last?{gap:at-lastAt}:{})});
  }
  const id=createHash('sha256').update(`${json.id??''}:${msgs[0]?.id??''}:${her.id}`).digest('hex').slice(0,16);
  return {id,importedAt:Date.now(),source:'telegram',turns};
}

/** She asks him something: a "?", or a question texted without one ("wat u doin", "wbu"). */
const ASKS=/\?|\b(?:wyd|wbu|hbu|wat u doin|what u doin|what r u|how was ur|did u|do u|r u|are u|have u)\b/i;
const rates=new Map<string,{key:string;rate:number}>();
const mixes=new Map<string,{key:string;mix:number[]}>();
/** How many bubbles her turns have: shares for 1, 2, 3, 4 and 5+ (undefined: no chats). */
export function herBubbleMix(store:Store,creatorId:string):number[]|undefined {
  const chats=store.all<ImportedChat>('chat_import',creatorId);if(!chats.length)return undefined;
  const key=chats.map(c=>`${c.id}:${c.importedAt}`).join(','),hit=mixes.get(creatorId);if(hit?.key===key)return hit.mix;
  const turns=chats.flatMap(c=>c.turns.filter(hers).map(t=>t.bubbles.filter(b=>!/^\[(?:photo|video|voice note|sticker|gif|file)\]$/.test(b)).length)).filter(n=>n>0);
  const mix=[1,2,3,4,5].map(n=>turns.filter(k=>n===5?k>=5:k===n).length/Math.max(1,turns.length));
  mixes.set(creatorId,{key,mix});return mix;
}
/** Her own question rate: the share of her turns in her imported chats that ask him something (undefined: no chats). */
export function herAskRate(store:Store,creatorId:string):number|undefined {
  const chats=store.all<ImportedChat>('chat_import',creatorId);if(!chats.length)return undefined;
  const key=chats.map(c=>`${c.id}:${c.importedAt}`).join(','),hit=rates.get(creatorId);if(hit?.key===key)return hit.rate;
  const turns=chats.flatMap(c=>c.turns.filter(hers));
  const rate=Math.min(0.5,Math.max(0.15,turns.filter(t=>t.bubbles.some(b=>ASKS.test(b))).length/Math.max(1,turns.length)));
  rates.set(creatorId,{key,rate});return rate;
}

/** What the owner sees about an import: counts only. */
export function chatStats(chat:ImportedChat){
  const her=chat.turns.filter(hers),him=chat.turns.filter(t=>t.who==='him'),bot=chat.turns.filter(t=>t.who==='her'&&t.bot).length;
  const first=chat.turns[0]?.at??0,last=chat.turns.at(-1)?.at??0;
  return {id:chat.id,source:chat.source,importedAt:chat.importedAt,turns:chat.turns.length,herTurns:her.length,hisTurns:him.length,...(bot?{botTurns:bot}:{}),
    herBubbles:her.reduce((n,t)=>n+t.bubbles.length,0),hisBubbles:him.reduce((n,t)=>n+t.bubbles.length,0),days:Math.max(1,Math.round((last-first)/86_400_000))};
}
