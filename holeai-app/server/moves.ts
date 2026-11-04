// Her moves and selling anchors, read from her real chats (docs/HUMAN-ARCHITECTURE.md): which Director move one of her turns
// makes (dig, care, clarify, her life, a context flirt…), which flirt tactic it shows, and what marks a drop, money talk or a
// haggle. Her playbook (server/playbook.ts) uses these to label every turn she wrote with its funnel step. Only the first 70%
// of each chat is used (TRAIN_SHARE; the human test cuts from the rest).
import type {ChatTurn} from './chats.ts';
import {fixtureHeat} from './brain.ts';
import {flirtTactic,type FlirtTactic,type SellMomentKey,type TalkMove} from './talk.ts';

export const TRAIN_SHARE=0.7;
export const MEDIA_ONLY=/^\[(?:photo|video|voice note|sticker|gif|file)\]$/;
const words=(t:string)=>new Set(t.toLowerCase().match(/[a-z]{4,}/g)??[]);
const ASKS=/\?|\b(?:wyd|wbu|hbu|wat u doin|what u doin|how was|did u|do u|r u|are u|have u)\b/i;
const CLARIFY=/^(?:huh|wut|what|wdym|what do u mean|wym|\?+)\b|\b(?:dont get (?:it|this)|wut did u say|what did u say|what u mean)\b/i;
const CARE=/\b(?:hug|hugs|eaten|eat something|eat well|rest|get some sleep|take care|proud of u|hard work|feel better|u ok|you ok|u alright|aww+|poor (?:baby|thing)|that sucks)\b/i;
const AFFECTION=/\b(?:miss(?:ed)? (?:u|you)|thinking (?:about|of) (?:u|you)|love (?:u|you)|moah|mwah|xoxo)\b/i;
const SELF=/^(?:i|im|i'm|my|me|just|been|currently|today)\b/i;

/** The move one of her turns makes, from her words and his turn before it. */
export function labelTurn(fan:ChatTurn,her:ChatTurn):TalkMove {
  const herText=her.bubbles.join(' '),fanText=fan.bubbles.join(' ');
  // Pet names ("babe", "baby") are how she talks, not a flirt.
  const flirt=(t:string)=>fixtureHeat(t.toLowerCase().replace(/\b(?:babe|baby|bby|bb|hun|honey|mama|mamas)\b/g,''));
  const herHeat=flirt(herText),fanHeat=flirt(fanText);
  if(CLARIFY.test(her.bubbles[0]??''))return 'clarify';
  if(fan.media?.includes('photo')&&ASKS.test(herText))return 'his_photo';
  if(CARE.test(herText))return 'care';
  if(AFFECTION.test(herText))return 'affection';
  if(herHeat>=1)return fanHeat>=1?'react':'context_flirt';
  const asks=ASKS.test(herText),shared=[...words(herText)].some(w=>words(fanText).has(w));
  if(asks)return shared?'dig':'new_topic';
  if(her.bubbles.some(b=>SELF.test(b)))return 'her_life';
  if(her.bubbles.length===1&&herText.split(/\s+/).length<=3)return 'short';
  return 'react';
}

/** Which of her flirt tactics a reply shows: playing dumb, flipping his words back, a wink one step up, or the naughty guess. */
export function herTactic(fan:string,her:string):FlirtTactic|undefined {
  const h=her.toLowerCase(),f=fan.toLowerCase();
  if(/\b(?:wat|what|wym|wdym) (?:u|you|do u|do you) mean\b/.test(h))return 'play_dumb';
  if(/\b(?:how about|what about) (?:ur|your|u|you)\b/.test(h)||(/\?/.test(h)&&[...new Set(f.match(/[a-z]{4,}/g)??[])].some(w=>h.includes(w))&&/\b(?:ur|your|u|you)\b/.test(h)))return 'flip_it';
  // The cheeky guess ("ur dickie :)?"): a guess at his word with a smiley and a question mark (her words may not be on any list).
  if(/(?::\)|;\))\s*\?|\b(?:ur|your) \w+ ?(?::\)|;\))\?/.test(h))return 'naughty_guess';
  if(/;\)|😉|😏|\bhehe\b/.test(h)&&fixtureHeat(h)>=fixtureHeat(f))return 'one_up';
  return fixtureHeat(h)>=1?flirtTactic(f,fixtureHeat(f),'build',[]):undefined;
}
// ── Her selling, from her real chats (owner, 2026-10-11: "sell like me") ──────────────────────────────────────────────
export const MONEY=/\$|\bcash ?app\b|\bpaypal\b|\bvenmo\b|\bzelle\b|\bpay(?:ed|ing)?\b|\bpaid\b|\bsent (?:it|u|you)\b|\btip\b|\bbucks\b|\bunlock(?:ed)?\b|\bbuy\b|\bbought\b|\bworth it\b/i;
export const CONTENT=/\b(?:pics?|vids?|videos?|content|set|clip|selfies?|custom|naughty|spicy|show (?:u|you|me))\b/i;
export const HAGGLE=/\b(?:too much|cheaper|discount|lower|how about \$?\d|can (?:u|you) do \$?\d|do \$?\d+\??$)/i;
export const isDrop=(t:ChatTurn,around:ChatTurn[])=>t.who==='her'&&(!!t.sell?.some(s=>s.ppv)||((t.media??[]).some(m=>m==='photo'||m==='video')&&around.some(a=>MONEY.test(a.bubbles.join(' '))||CONTENT.test(a.bubbles.join(' ')))));
/** The selling moment a decision is at: the drop, the nudge while it waits, the thank-you, building toward the next one, a haggle. */
export function sellMomentOf(d:{beat?:string;offer?:{price:number;media?:unknown[]};upcoming?:unknown;negotiation?:unknown}):SellMomentKey|undefined {
  if(d.beat==='objection')return 'objection';
  if(d.negotiation)return 'haggle';
  if(d.beat==='drop'||d.offer?.price||d.offer?.media?.length)return 'drop';
  if(d.beat==='tease_unlock')return 'nudge';
  if(d.beat==='payoff')return 'payoff';
  if(d.beat==='build'&&d.upcoming)return 'tease';
  return undefined;
}
