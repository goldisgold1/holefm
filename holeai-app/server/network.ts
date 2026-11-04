// Layer 3 of the SaaS data model (dev list, "Three layers"): a creator account may choose to share anonymous NUMBERS from its own
// chats so the HoleAI base learns what sells and when. Never text, names, fans, media or a single sale: only counts per price band,
// heated turns before a buy and time to unlock, and only from an account with 5+ real fans and 10+ offers. Off by default, and
// only that account's owner can switch it on (its Settings); the terms of service must cover it before any client is asked
// (owner: legal later). The main owner sees the pooled numbers once 3+ accounts share (server/front.ts), as advice next to his own
// numbers; nothing changes the base by itself.
import type {Store} from './store.ts';
import type {Conversation,OfferRecord} from '../shared/types.ts';

export const SHARE_KEY='network_share';
export interface ShareSetting {on:boolean;at:number}
export const shareOf=(store:Store):ShareSetting=>store.get<ShareSetting>('meta',SHARE_KEY)??{on:false,at:0};

const BANDS:[number,number,string][]=[[0,15,'Under $15'],[15,25,'$15–24'],[25,40,'$25–39'],[40,60,'$40–59'],[60,100,'$60–99'],[100,Infinity,'$100+']];
const HEATED:[number,number,string][]=[[0,2,'0–1'],[2,4,'2–3'],[4,7,'4–6'],[7,Infinity,'7+']];
const MINUTES:[number,number,string][]=[[0,5,'Under 5 min'],[5,30,'5–30 min'],[30,180,'30 min–3 h'],[180,Infinity,'3 h+']];
const band=(bands:[number,number,string][],n:number)=>bands.findIndex(([lo,hi])=>n>=lo&&n<hi);
export interface Patterns {accounts:number;fans:number;offers:number;
  prices:{label:string;sent:number;bought:number}[];heatedBeforeBuy:{label:string;bought:number;letGo:number}[];timeToUnlock:{label:string;count:number}[];
  deals:{sent:number;bought:number}}
export const MIN_FANS=5,MIN_OFFERS=10,MIN_ACCOUNTS=3;
const empty=():Patterns=>({accounts:0,fans:0,offers:0,prices:BANDS.map(([,,label])=>({label,sent:0,bought:0})),heatedBeforeBuy:HEATED.map(([,,label])=>({label,bought:0,letGo:0})),
  timeToUnlock:MINUTES.map(([,,label])=>({label,count:0})),deals:{sent:0,bought:0}});

/** One account's numbers (what it would share), or undefined while it is too small to share without singling anyone out. */
export function patternsOf(store:Store):Patterns|undefined{
  const convs=store.all<Conversation>('conversation').filter(c=>c.platform&&!c.playground);
  const offers=convs.flatMap(c=>(c.state.offers??[]) as OfferRecord[]).filter(o=>o.price>0&&o.status!=='sent');
  if(convs.length<MIN_FANS||offers.length<MIN_OFFERS)return undefined;
  const p=empty();p.accounts=1;p.fans=convs.length;p.offers=offers.length;
  for(const o of offers){
    const bought=o.status==='unlocked',b=band(BANDS,o.price),h=band(HEATED,o.heatedTurns??0);
    if(b>=0){p.prices[b].sent++;if(bought)p.prices[b].bought++;}
    if(h>=0){if(bought)p.heatedBeforeBuy[h].bought++;else p.heatedBeforeBuy[h].letGo++;}
    if(bought&&o.resolvedAt){const m=band(MINUTES,(o.resolvedAt-o.sentAt)/60_000);if(m>=0)p.timeToUnlock[m].count++;}
    if(o.deal){p.deals.sent++;if(bought)p.deals.bought++;}
  }
  return p;
}
/** The pooled numbers of the accounts that share (counts add up; nothing per account survives). */
export function pool(list:Patterns[]):Patterns{
  const out=empty();
  for(const p of list){out.accounts+=p.accounts;out.fans+=p.fans;out.offers+=p.offers;out.deals.sent+=p.deals.sent;out.deals.bought+=p.deals.bought;
    p.prices.forEach((x,i)=>{out.prices[i].sent+=x.sent;out.prices[i].bought+=x.bought;});
    p.heatedBeforeBuy.forEach((x,i)=>{out.heatedBeforeBuy[i].bought+=x.bought;out.heatedBeforeBuy[i].letGo+=x.letGo;});
    p.timeToUnlock.forEach((x,i)=>{out.timeToUnlock[i].count+=x.count;});}
  return out;
}
