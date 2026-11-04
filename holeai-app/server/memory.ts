// Memory decided by the Brain (owner, 2026-10-11): every fact a fan states about himself is remembered at once, so she can
// call back to it ("how was the shop today?"). Sensitive ones (health, money trouble, family trouble, sexual details) are
// remembered with care: she brings them up only if he does. A fact the team set is never silently replaced; traits the
// model would only infer (personality, wealth, looks) are never stored.
import type {AIConfig,MemoryFact} from '../shared/types.ts';

/** The plain basics (name, job, city…): kept for the fan dossier's order. */
export const BASIC_KEYS=[/^(?:real )?name$/,/^nick ?names?$/,/^age$/,/^(?:job|work|occupation|profession)$/,/^(?:location|city|lives in|hometown|country|state)$/,/^time ?zone$/,
  /^pets?(?: name)?$/,/^(?:dog|cat)(?:'?s)? name$/,/^(?:hobby|hobbies|interests?)$/,/^(?:favou?rite|fav)\b/,/^birthday$/,/^(?:sports? team|team|music|games?|shows?)$/,/^(?:car|truck)$/];
const SENSITIVE=/\b(?:sick|ill(?:ness)?|cancer|hospital|surgery|depress\w*|anxiety|therap\w*|meds|debts?|broke|loans?|bankrupt|divorc\w*|died|death|funeral|grief|abuse\w*|drunk|drugs?|addict\w*|suicid\w*|kinks?|fetish\w*|sex\w*|penis|dick|cock|wife|girlfriend|married)\b/i;

/** Inferred traits, not stated facts: never stored. */
const INFERRED=/^(?:personality|character|wealth|income|rich|looks?|attractive\w*|mood|vibe|type|intent)$/;
/** A fact to handle with care: she brings it up only if he does. */
export const careFact=(s:{key:string;value:string})=>SENSITIVE.test(`${s.key} ${s.value}`);
/** Whether a Brain memory suggestion is remembered now (on unless Memory is switched off). */
export function autoRemember(config:AIConfig,suggestion:{key:string;value:string},existing:MemoryFact[]):boolean {
  if(config.autoRememberBasics===false)return false;
  const key=suggestion.key.trim().toLowerCase().replace(/[\s_-]+/g,' ');
  if(INFERRED.test(key))return false;
  const value=suggestion.value.trim();
  if(!value||value.length>200)return false;
  if(key==='age'){const n=Number(value.match(/\d+/)?.[0]);if(!(n>=18&&n<=99))return false;}
  // A fact the team entered or approved stays authoritative: a model suggestion never silently replaces it.
  if(existing.some(f=>f.accepted&&f.provenance==='operator'&&f.key.trim().toLowerCase()===suggestion.key.trim().toLowerCase()))return false;
  return true;
}
