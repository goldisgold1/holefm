// When she follows up after he goes quiet (owner, 2026-10-11): "u there?" / "hiii" / "hellooo" two to three minutes after he stops
// answering mid-chat; if he asked her to wait ("give me 15 mins", "brb", "busy for a few hours") she does not ping, she checks back
// once that time is up ("u back? 😏"); never inside her quiet hours (a check-back due then waits until they end, a quick ping is
// dropped). A goodbye is never pinged.
import type {AIConfig} from '../shared/types.ts';
import {resolveWhen} from './dates.ts';
import {inWindow} from './rules.ts';

/** Minutes he asked her to wait, from his own words (undefined: he did not). */
export function waitMinutes(text:string):number|undefined {
  const t=text.toLowerCase();
  const n=t.match(/\b(?:give me|gimme|back in|in|wait|about|like|another|for)\s+(?:like\s+|about\s+)?(\d{1,3}|a|an|one|two|three|few|couple(?: of)?)\s*(sec|secs|second|seconds|min|mins|minute|minutes|hr|hrs|hour|hours)\b/);
  if(n){
    const amount=/^\d+$/.test(n[1])?Number(n[1]):({a:1,an:1,one:1,two:2,three:3,few:3,couple:2,'couple of':2} as Record<string,number>)[n[1]]??1;
    const unit=n[2];
    return unit.startsWith('s')?2:unit.startsWith('h')?amount*60:Math.max(1,amount);
  }
  if(/\b(?:one|1) sec\b|\bhold on\b|\bhang on\b|\bone moment\b/.test(t))return 5;
  if(/\bbrb\b|\bbe right back\b/.test(t))return 10;
  if(/\b(?:a few|couple(?: of)?) hours\b/.test(t))return 180;
  if(/\bafter (?:work|class|school|my shift|the gym)\b/.test(t))return 240;
  if(/\b(?:busy|driving|at work|in a meeting|in class) (?:rn|right now|atm)\b/.test(t))return 60;
  return undefined;
}
/**
 * He promises to buy later (owner 2026-10-11: "I'll buy on payday / Friday"): the day he named (payday with no day: the coming
 * Friday), so she checks back then about the set still waiting in the chat. `today` is her local date (YYYY-MM-DD).
 */
export function buyLater(text:string,today:string):{date:string;words:string}|undefined {
  const t=text.toLowerCase(),words=text.trim().slice(0,160);
  const when=/\b(?:tonight|tomorrow|tmrw|tmr|day after tomorrow|next week|this weekend|the weekend|weekend|next month|in (?:\d{1,2}|a|one|two|three) (?:days?|weeks?)|(?:next |this |on )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b/.exec(t)?.[0];
  const payday=/\b(?:pay ?day|when i get paid|once i get paid|after i get paid|till i get paid|get paid)\b/.test(t);
  const buying=/\b(?:buy|get|grab|unlock|open|cop|pay for|treat myself|afford)\b/.test(t)&&/\b(?:i'?ll|i will|gonna|going to|can|let me|lemme|promise|def(?:initely)?)\b/.test(t);
  const broke=/\b(?:broke|no money|money'?s? tight|tight on money|short on (?:cash|money))\b.{0,24}\b(?:till|until|til|before)\b/.test(t);
  if(!payday&&!((buying||broke)&&when))return undefined;
  const date=resolveWhen(when??'friday',today);
  return date&&date>today||(date===today&&/\btonight\b/.test(t))?{date:date!,words}:undefined;
}

/** He is wrapping up: a goodbye is never pinged ("u there?" after "gn" reads like a bot). */
export const GOODBYE=/\b(?:good ?night|gn|nighty|sweet dreams|gotta go|got to go|gtg|ttyl|talk (?:to (?:u|you) )?(?:later|tomorrow|tmrw)|bye+|heading to (?:bed|sleep)|going to (?:bed|sleep))\b/i;

/** Her local hour from her quiet-hours offset. */
const hourAt=(config:Pick<AIConfig,'quietHours'>,at:number)=>((at/3600000+(config.quietHours?.tzOffset??0))%24+24)%24;
/** Inside her quiet hours (Chat behavior → quiet hours). */
export function inQuietHours(config:Pick<AIConfig,'quietHours'>,at:number):boolean {
  const q=config.quietHours;
  return q?.start!==undefined&&q.end!==undefined&&q.start!==q.end&&inWindow(hourAt(config,at),q.start,q.end);
}
/** The first moment at or after `at` outside her quiet hours (minute steps, at most a day ahead). */
export function afterQuietHours(config:Pick<AIConfig,'quietHours'>,at:number):number {
  let t=at;for(let k=0;k<24*60&&inQuietHours(config,t);k++)t+=60_000;
  return t;
}
/** "u there?" two to three minutes after her reply, the same for the same seed. */
export const pingDelayMs=(minutes:number|undefined,seed:number)=>Math.max(1,minutes??2)*60_000+(seed%60)*1000;
