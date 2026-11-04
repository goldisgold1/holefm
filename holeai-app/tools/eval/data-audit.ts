// Data audit ($0, counts only; owner 2026-10-11: "re-audit once in a while to see if it makes sense based on our training data,
// I might be wrong"). Each selling rule the bot follows, next to what she really did in her imported chats (Fanvue, Stacked;
// Telegram has no PPV records). Never prints chat text: numbers only. Disagreements are for the owner to decide, never changed
// silently.
//   npx tsx tools/eval/data-audit.ts --chats <folder>,... [--from <qa workspace.sqlite> --creator <id>]
import {resolve} from 'node:path';
import {loadChats} from './human-test.ts';
import {fixtureHeat,vulnerabilityFromText} from '../../server/brain.ts';
import {FREE_CHAT,GFE_FREE_CHAT,SALES_TRIES} from '../../server/director.ts';
import {Store} from '../../server/store.ts';
import type {ChatTurn} from '../../server/chats.ts';
import {INITIAL_STATE,type Creator} from '../../shared/types.ts';
import {normalizeState,onFanMessage,onOutbound} from '../../server/ledger.ts';

const SESSION=6*3600_000;
const q=(xs:number[],p:number)=>{if(!xs.length)return NaN;const s=[...xs].sort((a,b)=>a-b);return s[Math.min(s.length-1,Math.floor(p*(s.length-1)+0.5))];};
const med=(xs:number[])=>q(xs,0.5),range=(xs:number[])=>xs.length?`${q(xs,0.25)}–${q(xs,0.75)}`:'—';
const pct=(n:number,d:number)=>d?Math.round(100*n/d):NaN;
const hers=(t:ChatTurn)=>t.who==='her'&&!t.bot;
const ppvOf=(t:ChatTurn)=>hers(t)?t.sell?.find(z=>z.ppv)?.ppv:undefined;
const text=(t:ChatTurn)=>t.bubbles.join(' ').toLowerCase();

export interface AuditRow {rule:string;bot:string;her:string;verdict:'ok'|'differs'|'thin';note?:string}

export function auditChats(chats:{turns:ChatTurn[]}[],bot:{floor:number;hotTurns:number;ladder:number[];tries:typeof SALES_TRIES;free:typeof FREE_CHAT;gfeFree:number;maxDiscountPct?:number}):AuditRow[] {
  const first:number[]=[],freeFirst:number[]=[],freeGap:number[]=[],between:number[]=[],signalNeutral:number[]=[],prices:number[][]=[[],[],[],[],[]];
  let withPpv=0,freeOpened=0;
  // After a PPV he let go, within the same session: her next PPVs (tries), whether each sold, whether he had bought before.
  const tries={new:[] as boolean[][],buyer:[] as boolean[][]},afterCapChat={new:[] as number[],buyer:[] as number[]};
  const follow={new:{cheaper:0,same:0,higher:0,cheaperSold:0,sameSold:0},buyer:{cheaper:0,same:0,higher:0,cheaperSold:0,sameSold:0}};
  const afterSale:number[]=[],afterLetGo:number[]=[],rewarm:number[]=[];let returning=0;
  // Deals: sold PPVs he paid less for (her discount), and how big.
  const discounts:number[]=[];let soldCount=0,paidKnown=0;
  let money=0,moneyThenBought=0;
  for(const chat of chats){
    const t=chat.turns,paid=t.map((x,i)=>ppvOf(x)?i:-1).filter(i=>i>=0);
    const his=(a:number,b:number)=>t.slice(a,b).filter(x=>x.who==='him').length;
    // Money talk, then a purchase later in the chat (the objection rule).
    const m=t.findIndex(x=>x.who==='him'&&vulnerabilityFromText(text(x))==='financial');
    if(m>=0){money++;if(paid.some(i=>i>m&&ppvOf(t[i])!.sold))moneyThenBought++;}
    if(!paid.length)continue;withPpv++;
    // Back for a new session after he already got PPVs: his turns before her first PPV of that session.
    for(let i=1;i<t.length;i++){if(t[i].at-t[i-1].at<=SESSION||!paid.some(j=>j<i))continue;returning++;let end=t.length;for(let j=i+1;j<t.length;j++)if(t[j].at-t[j-1].at>SESSION){end=j;break;}
      const k=t.slice(i,end).findIndex(x=>!!ppvOf(x));if(k>=0)rewarm.push(his(i,i+k));}
    first.push(his(0,paid[0]));
    const free=t.map((x,i)=>hers(x)&&x.media?.length&&!x.sell?.some(z=>z.ppv||z.tip)?i:-1).filter(i=>i>=0&&i<paid[0]);
    if(free.length){freeOpened++;freeFirst.push(his(0,free[0]));freeGap.push(his(free.at(-1)!+1,paid[0]));}
    for(let k=1;k<paid.length;k++){const gap=his(paid[k-1]+1,paid[k]);between.push(gap);(ppvOf(t[paid[k-1]])!.sold?afterSale:afterLetGo).push(gap);}
    paid.forEach((i,k)=>{const pp=ppvOf(t[i])!;if(pp.sold){soldCount++;if(pp.paid!==undefined)paidKnown++;if(pp.paid!==undefined&&pp.paid<pp.price)discounts.push(Math.round(100*(pp.price-pp.paid)/pp.price));}if(k<5)prices[k].push(pp.price);const prev=[...t.slice(0,i)].reverse().find(x=>x.who==='him');if(prev)signalNeutral.push(fixtureHeat(text(prev))<1?1:0);});
    // Sessions: split on long gaps.
    const sessionOf=(i:number)=>{let s=0;for(let k=1;k<=i;k++)if(t[k].at-t[k-1].at>SESSION)s++;return s;};
    for(const [k,i] of paid.entries()){
      const p=ppvOf(t[i])!;if(p.sold)continue;
      const boughtBefore=paid.slice(0,k).some(j=>ppvOf(t[j])!.sold),who=boughtBefore?'buyer':'new',sess=sessionOf(i);
      // Her tries after this let-go in the same session, until one sells.
      const later=paid.slice(k+1).filter(j=>sessionOf(j)===sess);
      const outcome:boolean[]=[];for(const j of later){const sold=ppvOf(t[j])!.sold;outcome.push(sold);if(sold)break;}
      // Only the first let-go of a run is a starting point.
      const prevPaid=paid[k-1];if(prevPaid!==undefined&&!ppvOf(t[prevPaid])!.sold&&sessionOf(prevPaid)===sess)continue;
      tries[who].push(outcome);
      const next=later[0],fw=follow[who];if(next!==undefined){const np=ppvOf(t[next])!;if(np.price<p.price){fw.cheaper++;if(np.sold)fw.cheaperSold++;}else if(np.price===p.price){fw.same++;if(np.sold)fw.sameSold++;}else fw.higher++;}
      // Her messages after the last let-go of the run when nothing sold that session (her free chat).
      if(!outcome.includes(true)){const lastGo=later.length?later.at(-1)!:i;let end=t.length;for(let j=lastGo+1;j<t.length;j++)if(t[j].at-t[j-1].at>SESSION){end=j;break;}
        afterCapChat[who].push(t.slice(lastGo+1,end).filter(hers).length);}
    }
  }
  const rows:AuditRow[]=[];
  const verdict=(ok:boolean,n:number):AuditRow['verdict']=>n<8?'thin':ok?'ok':'differs';
  // The live turn counter on her real chats (owner 2026-10-12: "make it count turns, not messages"): every pacing setting counts his
  // turns, and her numbers above are his turns, so the counter must give the same count on the same chat.
  let counted=0,matched=0,hisTurns=0,hisMessages=0;
  for(const chat of chats){
    const state=normalizeState(INITIAL_STATE());let his=0;
    for(const t of chat.turns){if(t.who==='him'){his++;for(const _ of t.bubbles){onFanMessage(state,t.at);hisMessages++;}}else onOutbound(state);}
    if(!his)continue;counted++;hisTurns+=his;if(state.turns===his)matched++;
  }
  rows.push({rule:'Live turn counter (his messages until she replies = 1 turn)',bot:`${counted?Math.round(100*matched/counted):0}% of chats counted the same as her data`,
    her:`${hisTurns} turns from ${hisMessages} of his messages (${(hisMessages/Math.max(1,hisTurns)).toFixed(2)} a turn)`,verdict:verdict(matched===counted,counted),
    note:matched<counted?`${counted-matched} chats count differently: the pacing runs off her numbers there.`:undefined});
  rows.push({rule:'First PPV (his turns before it)',bot:`floor ${bot.floor} (hot fans from rapport turns, calm by twice)`,her:`${med(first)} (middle half ${range(first)}, ${first.length} chats)`,verdict:verdict(Math.abs(med(first)-bot.floor)<=6,first.length),note:Math.abs(med(first)-bot.floor)>6?`Set "Turns before first PPV" near ${med(first)} for this creator.`:undefined});
  rows.push({rule:'A free one before the first PPV',bot:'always, when a script free step or a Free-tagged pair exists',her:`${pct(freeOpened,withPpv)}% of chats; at his message ${med(freeFirst)} (${range(freeFirst)}); PPV ${med(freeGap)} messages later (${range(freeGap)})`,verdict:verdict(pct(freeOpened,withPpv)>=60,withPpv)});
  rows.push({rule:'Between PPVs',bot:`${bot.hotTurns} heated turns (or a calm buyer after a few)`,her:`${med(between)} of his turns (${range(between)})`,verdict:verdict(Math.abs(med(between)-bot.hotTurns*1.6)<=3,between.length)});
  rows.push({rule:'Drop on a plain message (no flirt first)',bot:'yes: she creates the moment',her:`${pct(signalNeutral.reduce((a,b)=>a+b,0),signalNeutral.length)}% of her drops`,verdict:verdict(pct(signalNeutral.reduce((a,b)=>a+b,0),signalNeutral.length)>=40,signalNeutral.length)});
  const ladder=prices.filter(p=>p.length>=3).map(med);
  rows.push({rule:'Price ladder (1st, 2nd, 3rd… PPV)',bot:bot.ladder.length?`$${bot.ladder.join(' → $')}`:'default',her:ladder.length?`$${ladder.join(' → $')}`:'—',verdict:verdict(!ladder.length||!bot.ladder.length||Math.abs(ladder[0]-bot.ladder[0])<=8,prices[0].length)});
  for(const who of ['new','buyer'] as const){
    const runs=tries[who],cap=who==='new'?bot.tries.new:bot.tries.regular;
    const at=(k:number)=>{const reached=runs.filter(r=>r.length>k);return {n:reached.length,sold:reached.filter(r=>r[k]).length};};
    const t1=at(0),t2=at(1),t3=at(2);
    const beyond=at(cap);
    rows.push({rule:`${who==='new'?'New sub':'Past buyer'} who lets one go: tries in the same session`,bot:`${cap} more tr${cap===1?'y':'ies'}`,
      her:`${runs.length} let-gos; she tried again ${pct(t1.n,runs.length)}%; try 1 sold ${pct(t1.sold,t1.n)}%${t2.n?`, try 2 ${pct(t2.sold,t2.n)}%`:''}${t3.n?`, try 3 ${pct(t3.sold,t3.n)}%`:''}`,
      verdict:verdict(!(beyond.n>=5&&pct(beyond.sold,beyond.n)>=25),runs.length),
      note:beyond.n>=5&&pct(beyond.sold,beyond.n)>=25?`Her try ${cap+1} still sells ${pct(beyond.sold,beyond.n)}% (${beyond.n} cases): consider ${cap+1} tries.`:undefined});
    const chat=afterCapChat[who],mine=who==='new'?bot.free.new:bot.free.regular;
    rows.push({rule:`${who==='new'?'New sub':'Past buyer'}: her messages after the last try (no sale)`,bot:`${mine} (GFE ${bot.gfeFree})`,her:`${med(chat)} (${range(chat)}, ${chat.length} cases)`,verdict:verdict(Math.abs(med(chat)-mine)<=5,chat.length)});
  }
  for(const who of ['new','buyer'] as const){
    const x=follow[who],n=x.cheaper+x.same+x.higher,cheapWins=(x.cheaper>=4&&x.same>=3&&pct(x.cheaperSold,x.cheaper)-pct(x.sameSold,x.same)>=15)||(n>=5&&pct(x.cheaper,n)>=60);
    // The bot (owner 2026-10-11, from this audit): the first try after a let-go is cheaper and milder for everyone.
    const botCheap=true;
    rows.push({rule:`${who==='new'?'New sub':'Past buyer'}: the try after a let-go, cheaper or same price`,bot:'first try cheaper and milder, then other items at the step price',
      her:`cheaper ${pct(x.cheaper,n)}% (sold ${pct(x.cheaperSold,x.cheaper)}%), same ${pct(x.same,n)}% (sold ${pct(x.sameSold,x.same)}%), higher ${pct(x.higher,n)}%`,
      verdict:verdict(botCheap||!cheapWins,n),note:!botCheap&&cheapWins?'Her follow-up is usually cheaper and it sells: consider the cheaper version for past buyers too (Negotiation → Deals for buyers).':undefined});
  }
  rows.push({rule:'Next PPV after a sale vs after a let-go',bot:`${bot.hotTurns} heated turns either way`,her:`after a sale ${med(afterSale)} of his turns (${range(afterSale)}), after a let-go ${med(afterLetGo)} (${range(afterLetGo)})`,verdict:verdict(true,afterSale.length)});
  rows.push({rule:'Back for a new session: warm-up before its first PPV',bot:'2–9 of his turns (the Director, per fan and session; 2 when hot)',her:`${med(rewarm)} (${range(rewarm)}, ${rewarm.length} of ${returning} returning sessions had a PPV)`,verdict:verdict(med(rewarm)>=2&&med(rewarm)<=9,rewarm.length)});
  rows.push({rule:'Deals: how often and how much off',bot:`Negotiation: at most ${bot.maxDiscountPct??25}% off, one deal per PPV`,her:paidKnown?`${pct(discounts.length,paidKnown)}% of her sales were discounted; median ${med(discounts)}% off (${range(discounts)})`:`unknown: what he paid is not in the chat exports (0 of ${soldCount} sales)`,verdict:verdict(!discounts.length||med(discounts)<=(bot.maxDiscountPct??25)+10,paidKnown),note:discounts.length>=5&&med(discounts)>(bot.maxDiscountPct??25)+10?`Her deals go deeper (median ${med(discounts)}% off): consider a bigger Biggest discount.`:undefined});
  rows.push({rule:'Money talk is an objection (selling goes on)',bot:'playful, PPV stays open, sells later',her:`${money} fans talked money; ${pct(moneyThenBought,money)}% bought later in the chat`,verdict:verdict(pct(moneyThenBought,money)>=20,money),note:money>=8&&pct(moneyThenBought,money)<20?'Few of them bought later: reconsider selling after money talk.':undefined});
  return rows;
}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const dirs=(opt('chats')??'').split(',').filter(Boolean);if(!dirs.length)throw new Error('Pass --chats <export folder>[,<another>]');
  const chats=dirs.flatMap(d=>{try{return loadChats(d);}catch{return [];}});
  let maxDiscountPct=25,floor=6,hotTurns=3,ladder:number[]=[12,18,27,40,60],tries={...SALES_TRIES},free={...FREE_CHAT},gfeFree=GFE_FREE_CHAT,label='defaults';
  if(opt('from')){
    const st=new Store(resolve(opt('from')!)),c=st.get<Creator>('creator',opt('creator')??'');st.close();
    if(c){const p=c.config.pacing??{};floor=p.firstPpvFloor??floor;hotTurns=p.hotTurns??hotTurns;ladder=(c.config.funnelSteps??[]).filter(s=>s.kind==='ppv').map(s=>s.priceUsd??0)||ladder;
      tries={...tries,...c.config.notBuying?.tries} as typeof tries;maxDiscountPct=c.config.negotiation?.maxDiscountPct??25;free={...free,...c.config.notBuying?.freeChat} as typeof free;gfeFree=c.config.notBuying?.gfeFreeChat??gfeFree;label=`${c.id}'s settings`;}
  }
  const rows=auditChats(chats,{floor,hotTurns,ladder,tries,free,gfeFree,maxDiscountPct});
  console.log(`Data audit: her ${chats.length} imported chats vs the bot (${label}). Counts only.\n`);
  for(const r of rows)console.log(`${r.verdict==='ok'?'✅':r.verdict==='thin'?'·':'⚠️'} ${r.rule}\n   bot: ${r.bot}\n   her: ${r.her}${r.note?`\n   → ${r.note}`:''}`);
  const differs=rows.filter(r=>r.verdict==='differs').length;
  console.log(`\n${rows.length-differs} of ${rows.length} aligned${differs?`, ${differs} to look at`:''} (· = too few cases to tell).`);
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
