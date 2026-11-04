// The HoleAI base for new creator accounts (dev list, "Base + voice for the SaaS", 2026-10-13): a new workspace starts from the
// owner's selling settings (WHAT to do: pacing, aggressiveness, negotiation, whales, not-buying, checks) and HoleAI's prompts
// (shared, server/app.ts). HOW she says it stays each creator's own: persona, facts, voice lines, rates and lists are never
// copied, and no chat text leaves the owner's workspace.
import type {Store} from './store.ts';
import type {AIConfig,Conversation,Creator} from '../shared/types.ts';
import {herStyleLines,textingProfile,BASE_PATTERNS,type TextingProfile} from './texting.ts';
import {styleProfile,type StyleProfile} from './writer.ts';

/** Settings that describe how to sell, not who she is. */
export const BASE_KEYS=['contentMode','chatStyle','engineMode','aggroMult','pacing','replySpeed','locationMode','negotiation','notBuying','spendAnchor',
  'whales','secondThoughts','voiceCheck','meetupHandling','replyLanguage','autoRememberBasics','understandFanMedia','vaultAutoDescribe','voiceNotes'] as const;
const KEY='base_config';

/** The owner's selling settings, from the creator with the most real fans in the main workspace. */
const mainCreator=(main:Store)=>{const fans=new Map<string,number>();for(const c of main.all<Conversation>('conversation'))if(c.platform&&!c.playground)fans.set(c.creatorId,(fans.get(c.creatorId)??0)+1);
  return main.all<Creator>('creator').sort((a,b)=>(fans.get(b.id)??0)-(fans.get(a.id)??0))[0];};
export function baseFrom(main:Store):Partial<AIConfig>{
  const cfg=mainCreator(main)?.config;if(!cfg)return {};
  return Object.fromEntries(BASE_KEYS.filter(k=>cfg[k as keyof AIConfig]!==undefined).map(k=>[k,structuredClone(cfg[k as keyof AIConfig])])) as Partial<AIConfig>;
}
/** Saved in a new workspace when it is created; its creators start from it. */
export const saveBase=(store:Store,base:Partial<AIConfig>)=>store.put('meta',KEY,base);
export const baseConfig=(store:Store):Partial<AIConfig>=>store.get<Partial<AIConfig>>('meta',KEY)??{};

/**
 * The playbook as numbers only (dev list, "Base + voice"): how the owner's page texts, measured from her real bubbles (bubble
 * length, short bubbles, capitals, lowercase, commas, emoji, question and stretch rates), for a new creator who has no chats or
 * voice lines yet. Never words: her laughs, pet names, shorthand, emojis and lines stay in her workspace.
 */
export interface BasePatterns {texting:Omit<TextingProfile,'lines'>&{lines:number};style:Pick<StyleProfile,'lines'|'avgWords'|'lowercaseShare'|'emojiShare'|'questionShare'|'stretchShare'|'periodShare'|'ellipsisShare'>}
export function patternsFrom(main:Store):BasePatterns|undefined{
  const c=mainCreator(main);if(!c)return undefined;
  const lines=herStyleLines(main,c.id,c.config.voiceExamples);if(lines.length<50)return undefined;
  const t=textingProfile(main,c.id,c.config.voiceExamples),s=styleProfile(lines);
  const texting=Object.fromEntries(Object.entries(t).filter(([,v])=>typeof v==='number')) as BasePatterns['texting'];
  return {texting,style:{lines:s.lines,avgWords:s.avgWords,lowercaseShare:s.lowercaseShare,emojiShare:s.emojiShare,questionShare:s.questionShare,stretchShare:s.stretchShare,periodShare:s.periodShare,ellipsisShare:s.ellipsisShare}};
}
export const savePatterns=(store:Store,p:BasePatterns|undefined)=>{if(p)store.put('meta',BASE_PATTERNS,p);};

/** Her style profile for the writer: from her own lines, or the base's numbers while she has too few (never its words). */
export function herStyle(store:Store,creatorId:string,voiceLines:string[]=[]):StyleProfile{
  const lines=herStyleLines(store,creatorId,voiceLines),own=styleProfile(lines);
  const base=lines.length<20?store.get<BasePatterns>('meta',BASE_PATTERNS)?.style:undefined;
  return base?{...own,...base,emojis:[],laughs:[],pets:[],slang:[],shortYou:false}:own;
}
