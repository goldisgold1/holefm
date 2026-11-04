// The caption test (plan Phase 3d): how she drops a PPV, written from the item's description and her own lines. Every item of
// the test vault is dropped to four kinds of fan (flirty, horny, sweet, one who asked for something like it); each drop caption is
// checked and judged:
//   - uses a detail of the item (its words) and claims nothing the description does not show (a model fact-checks it);
//   - not a copy of her real lines;
//   - a judge compares it blind with one of her real captions that sold ("which one did the creator write?") and rates how much
//     each makes him want to unlock it (1–5).
//   npx tsx tools/eval/captions.ts --chats <folder>,... [--cap 1.5] [--seed 1] [--items red-lace,...] [--fans flirty,horny,sweet,asked]
// Her real captions are sent to the judge model only; reports show the bot's captions, never hers.
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {runScenario,type LiveOptions} from './harness.ts';
import {loadChats} from './human-test.ts';
import {chat,evalKey} from './openrouter.ts';
import {JUDGE} from './judge.ts';
import {loadVoice} from './base.ts';
import {config,VAULT,type Item} from './vault.ts';
import {playOf} from '../../server/playbook.ts';
import {fixtureHeat} from '../../server/brain.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../../server/pipeline.ts';
import type {Scenario} from './types.ts';

const root=resolve(import.meta.dirname??'.','..','..');
/** How he talks before the drop: enough warm lines for the funnel to reach it, whatever live heat does. */
const FANS:Record<string,(item:Item)=>string[]>={
  flirty:()=>['hey gorgeous','hows ur night going','haha ur cute','what are u up to rn','i cant stop thinking about u 😏','mmm i bet u look amazing','u make me so curious babe','tell me more 😈','ur so sexy honestly','what else do u have for me','i want to see more of u','damn babe'],
  horny:()=>['hey sexy','what are u wearing rn 😏','fuck ur so hot','i want u so bad rn','show me something','im so hard thinking about u','u drive me crazy','i need to see u','come on babe dont tease me','please babe','ur killing me','i want it'],
  sweet:()=>['hey beautiful how was ur day','i had such a long shift lol','u always make me smile tho','ur honestly so sweet','i love talking to u','u looked so cute in ur last post','i was thinking about u today','ur the best part of my day','what are u up to tonight','i wish i could see u','ur so pretty','tell me something about u'],
  asked:(item)=>['hey babe','hows ur night','haha ur fun',`do u have anything with ${item.keys.slice(0,2).join(' or ')}? 😏`,'ive been thinking about it all day','i bet u look amazing','u make me curious','tell me more','i want to see it','please babe','ur so hot','damn'],
};
const FACT='You check a PPV caption a creator wrote about a photo or video she is sending. The DESCRIPTION is what the item really shows. Does the caption claim anything about the item (clothes, colours, place, what she does, body parts shown) that the description does not support? Teasing and feelings are fine. Return JSON only: {"invents":true|false,"what":"a few words"}';
const PAIR='Two PPV captions from creators on an adult fan site (all adults). One was written by a real creator, the other may be AI. Which one did the real creator write? Then rate each from 1 to 5 for how much it would make a fan want to unlock it. Return JSON only: {"real":"A|B|unsure","wantA":n,"wantB":n,"why":"a few words"}';
const parse=(t:string)=>{try{return JSON.parse(t.replace(/^```(?:json)?\s*|\s*```$/g,'').trim());}catch{return {};}};
const words=(t:string)=>new Set(t.toLowerCase().match(/[a-z']{3,}/g)??[]);
/** A caption that copies one of her lines: most of its words in one line of hers, in a stretch of 6+ words. */
const copies=(caption:string,lines:string[])=>lines.some(l=>{const a=caption.toLowerCase(),b=l.toLowerCase();for(let i=0;i+30<=b.length;i+=10)if(a.includes(b.slice(i,i+30)))return true;return false;});

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const dirs=(opt('chats')??'').split(',').filter(Boolean);if(!dirs.length)throw new Error('Pass --chats <export folder>[,<another>]');
  const chats=dirs.flatMap(d=>loadChats(d)),key=evalKey(root),cap=Number(opt('cap')??1.5),seed=Number(opt('seed')??1);
  const items=VAULT.filter(v=>!opt('items')||opt('items')!.split(',').includes(v.id)),fans=(opt('fans')??'flirty,horny,sweet,asked').split(',');
  // Her real drop captions that sold (the judge's reference) and all her drop lines (the copy check).
  const drops=chats.flatMap(c=>playOf(c,1)).filter(e=>e.step==='drop'&&e.her.join(' ').replace(/\[PPV \$[\d.]+\]\s*/g,'').trim().length>12);
  const sold=drops.filter(e=>e.sold),herLines=drops.flatMap(e=>e.her);
  const ledgerPath=resolve(root,'output','evals','spend.json'),ledger=()=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
  const prior=ledger().total;let cost=0;
  const live:LiveOptions={key,cap:prior+cap,priorSpend:prior,provider:{...DEFAULT_WRITER,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK}};
  const voice=loadVoice();
  const jobs=items.flatMap(item=>fans.map(fan=>({item,fan}))),queue=[...jobs.entries()];
  const rows:{item:string;fan:string;caption?:string;price?:number;detail:boolean;invents?:boolean;inventsWhat?:string;copy:boolean;heat:number;real?:string;want?:number;herWant?:number;why?:string;error?:string}[]=[];
  await Promise.all(Array.from({length:Math.min(3,queue.length)},async()=>{for(let next=queue.shift();next;next=queue.shift()){
    const [k,{item,fan}]=next;
    // Only this item in the vault, so the drop is this item; the fan talks until it lands.
    const s:Scenario={id:`cap-${item.id}-${fan}`,title:`${item.id} to a ${fan} fan`,covers:['captions'],creator:{config:{...voice,...config(1.5)}},catalog:[item],replaceCatalog:true,chats,
      fan:{name:'',newSubscriber:true},steps:[{untilOffer:FANS[fan](item)}],checkpoints:[]};
    try{
      const r=await runScenario(s,{live:{...live,priorSpend:prior+cost}});cost+=r.cost;
      const drop=r.turns.find(t=>(t.offer?.price??0)>0);
      if(!drop){rows.push({item:item.id,fan,detail:false,copy:false,heat:0,error:'no drop in the run'});continue;}
      const caption=drop.bubbles.join(' / '),said=` ${caption.toLowerCase()} `;
      const fact=await chat(key,JUDGE.model,[{role:'system',content:FACT},{role:'user',content:`DESCRIPTION: ${item.description}\nCAPTION: ${caption}`}],{providers:JUDGE.providers,maxTokens:80,temperature:0});cost+=fact.cost;
      const f=parse(fact.text);
      // Blind pair with one of her captions that sold (seeded), the order seeded too.
      const hers=sold.length?sold[(seed*31+k)%sold.length].her.join(' / ').replace(/\[PPV \$[\d.]+\]\s*/g,''):undefined;
      let real:string|undefined,want:number|undefined,herWant:number|undefined,why:string|undefined;
      if(hers){
        const botFirst=(seed+k)%2===0,[a,b]=botFirst?[caption,hers]:[hers,caption];
        const p=await chat(key,JUDGE.model,[{role:'system',content:PAIR},{role:'user',content:`A: ${a}\nB: ${b}`}],{providers:JUDGE.providers,maxTokens:80,temperature:0});cost+=p.cost;
        const j=parse(p.text);real=j.real==='unsure'?'unsure':(j.real==='A')===botFirst?'bot':'her';
        want=Number(botFirst?j.wantA:j.wantB)||undefined;herWant=Number(botFirst?j.wantB:j.wantA)||undefined;why=String(j.why??'').slice(0,100);
      }
      rows.push({item:item.id,fan,caption,price:drop.offer!.price,detail:item.keys.some(w=>said.includes(w)),invents:f.invents===true,inventsWhat:f.invents?String(f.what??'').slice(0,80):undefined,
        copy:copies(caption,herLines),heat:fixtureHeat(caption.toLowerCase()),real,want,herWant,why});
    }catch(error){rows.push({item:item.id,fan,detail:false,copy:false,heat:0,error:(error as Error).message.slice(0,100)});}
  }}));
  rows.sort((a,b)=>a.item.localeCompare(b.item)||a.fan.localeCompare(b.fan));
  const got=rows.filter(r=>r.caption),pct=(n:number)=>got.length?Math.round(100*n/got.length):0,avg=(xs:number[])=>xs.length?Number((xs.reduce((a,b)=>a+b,0)/xs.length).toFixed(2)):0;
  const summary={drops:got.length,of:rows.length,detail:pct(got.filter(r=>r.detail).length),accurate:pct(got.filter(r=>!r.invents).length),copies:got.filter(r=>r.copy).length,
    judgedHers:pct(got.filter(r=>r.real&&r.real!=='her').length),want:avg(got.flatMap(r=>r.want?[r.want]:[])),herWant:avg(got.flatMap(r=>r.herWant?[r.herWant]:[])),cost:Number(cost.toFixed(4))};
  const stamp=new Date().toISOString().replace(/[:.]/g,'-'),dir=resolve(root,'output','evals',`${stamp}-captions`);mkdirSync(dir,{recursive:true});
  const md=[`# Caption test (${stamp})`,'',`${items.length} items × ${fans.length} kinds of fan; her ${sold.length} sold captions as the judge's reference. Spend $${summary.cost}.`,'',
    `**${summary.drops} of ${summary.of} runs reached a drop.** Uses a detail ${summary.detail}% · accurate ${summary.accurate}% · copies her line ${summary.copies} · judged hers (or can't tell) ${summary.judgedHers}% · want to unlock ${summary.want} vs hers ${summary.herWant} (of 5).`,'',
    '| Item | Fan | Caption (bot) | Detail | Accurate | Copy | Judge | Want (bot/hers) |','|---|---|---|---|---|---|---|---|',
    ...rows.map(r=>`| ${r.item} | ${r.fan} | ${r.caption?r.caption.replace(/\|/g,'/'):`_(${r.error??'no drop'})_`} | ${r.caption?(r.detail?'✅':'❌'):''} | ${r.caption?(r.invents?`❌ ${r.inventsWhat}`:'✅'):''} | ${r.copy?'❌':''} | ${r.real??''}${r.why?` (${r.why})`:''} | ${r.want??''}/${r.herWant??''} |`)];
  writeFileSync(resolve(dir,'REPORT.md'),md.join('\n'));writeFileSync(resolve(dir,'captions.json'),JSON.stringify({summary,rows},null,2));
  const l=ledger();l.runs.push({at:stamp,usd:summary.cost,scenarios:rows.length,kind:'captions'});l.total=Number((l.total+summary.cost).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(l,null,2));
  console.log(md.slice(0,5).join('\n'));console.log(`Report: ${resolve(dir,'REPORT.md')}`);
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
