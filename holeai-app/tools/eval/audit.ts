// Chatbot audit (live: production Brain and writer, real vision models). Answers four questions with transcripts:
//   1. funnel  Does a warm buyer go through every stage in order: rapport → tease → first PPV at the floor → waiting for
//              the unlock → payoff → heated turns → the next ladder price?
//   2. media   Are teases, drops, nudges and payoffs written from what the item shows (its description), never another item?
//   3. vision  Photos and a video (frames across the clip) are described by the vision model; does she sell from that?
//   4. aggro   The same fans at 1.00× and 2.50×: nudges on an unopened PPV, when the first PPV comes, offers per chat.
//   7. negotiate  Fans who haggle (with a number, without one, at Max), a buyer who haggles, a broke fan, one who lets it go.
//   npx tsx tools/eval/audit.ts --cap 1 [--only funnel,vision,aggro,negotiate]
// Test material only: invented vault descriptions, the dashboard's bundled demo portraits, and a video made from them.
import {config,LADDER,PACING,VAULT,type Item} from './vault.ts';
import {execFileSync} from 'node:child_process';
import {createServer} from 'node:http';
import {existsSync,mkdirSync,readFileSync,readdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {runScenario,type LiveOptions,type ScenarioResult,type TurnRecord} from './harness.ts';
import {evalKey} from './openrouter.ts';
import {createApplication} from '../../server/app.ts';
import {Store} from '../../server/store.ts';
import {describeVaultItem} from '../../server/vision.ts';
import {DEFAULT_BRAIN,DEFAULT_FALLBACK,DEFAULT_WRITER} from '../../server/pipeline.ts';
import {nudgeTurns} from '../../server/ledger.ts';
import type {AIConfig,Media} from '../../shared/types.ts';
import type {Scenario,Step} from './types.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const cap=Number(opt('cap')??1),only=opt('only')?.split(',');
const want=(part:string)=>!only||only.includes(part);

// A vault nobody has described yet (like most of a real Stacked vault): file names and ids only.
const RAW_VAULT:Item[]=[
  {id:'raw-1',name:'IMG_4821.MOV',type:'video',approved:true,heat:1,keys:[]},
  {id:'raw-2',name:'ast_9f2c1e77ab',type:'photo',approved:true,heat:1,keys:[]},
  {id:'raw-3',name:'PXL_20260912_201455.jpg',type:'photo',approved:true,heat:2,keys:[]},
  {id:'raw-4',name:'clip 0042',type:'video',approved:true,heat:2,keys:[]},
];
const FILE_NAME=/IMG_|PXL_|\.mov\b|\.jpg\b|ast_|0042|4821/i;
const INVENTED=/\b(?:lace|lingerie|bikini|beach|shower|bath(?:tub)?|red|black|pink|white|leggings|yoga|mirror|pool|outfit|dress|skirt|heels|stockings|thong|topless)\b/gi;
const BURSTS:{lines:string[];topics:RegExp[]}[]=[
  {lines:['hey','so i just got back from the gym','leg day destroyed me lol','what are u up to'],topics:[/gym|leg|workout|sore/i]},
  {lines:['haha nice','btw i got a puppy today','his name is bear 🐶'],topics:[/pupp|dog|bear/i]},
  {lines:['ok i gotta cook dinner now','making steak','u like steak?'],topics:[/steak|dinner|cook/i]},
];

// 26 lines: at 2.50x the nudge window (9 heated turns) plus the 3 heated turns before the follow-up try end around message
// 19-22 depending on how the live Brain rates heat, so a 20-message window was too tight (2026-10-11 diagnosis).
const WARM=['hey gorgeous just subscribed 😍','hows ur day going babe','haha ur so cute','what are u up to tonight','i cant stop thinking about u 😏','what are u wearing rn','mmm i bet u look amazing','u make me so curious babe','tell me more 😈','ur so sexy honestly',
  'i love the way u tease me','what else do u have for me','ur driving me crazy','i want to see more of u','damn babe 🔥','ur so naughty lol','i keep thinking about ur last pics','u got me so worked up','show me something special','mmm keep going',
  'ur perfect babe','i need more of u','ur so hot its unfair','cant get enough of u','whats next babe 😏','u always know what to say'];
const CALM=['hey just subscribed','i just got off work','long day at the office','i like hiking on weekends','i made pasta for dinner','watching the game tonight','my dog is snoring next to me lol','work was busy today','i might hit the gym later','what music do u like',
  'reading a good book rn','the weather is nice here','had tacos for lunch','my buddy is visiting this weekend','thinking about getting a new car','just finished a run','cooking chicken tonight','my sister just had a baby','i love road trips','work tomorrow ugh'];
const steps=(lines:string[],buys:boolean):Step[]=>lines.flatMap(fan=>buys?[{fan},{unlock:'if_any' as const}]:[{fan}]);
const scenario=(id:string,title:string,cfg:Partial<AIConfig>,catalog:Media[],lines:string[],buys:boolean):Scenario=>({id,title,covers:['audit'],creator:{config:cfg},catalog,replaceCatalog:true,steps:steps(lines,buys),checkpoints:[]});

// ── Reading a chat ──
interface Row {turn:number;fan:string;stage:string;beat?:string;push?:boolean;upcoming:string[];offer?:{price:number;mediaIds:string[]};neg?:{kind:string;price?:number;final?:boolean};said:string;error?:string;
  /** The Brain's heat for his message, and why pacing held a drop back when it did (for reading a miss from the report). */
  heat?:number;hold?:string}
const rowsOf=(r:ScenarioResult):Row[]=>r.turns.filter((t:TurnRecord)=>t.kind==='fan').map((t,i)=>({turn:i+1,fan:t.fan??'',stage:t.decision?.stage??'?',beat:t.decision?.beat,push:t.decision?.push,upcoming:t.decision?.upcoming??[],
  offer:t.offer&&t.offer.price>0?{price:t.offer.price,mediaIds:t.offer.mediaIds}:undefined,neg:t.decision?.negotiation,said:t.bubbles.join(' / '),error:t.error??t.queueError,
  heat:t.brain?.heat,hold:t.decision?.reasons.find(x=>/not a warm moment|not warmed up|unclassified or uncertain/.test(x))?.replace(/:.*$/,'')}));
const mentions=(text:string,keys:string[])=>keys.filter(k=>` ${text.toLowerCase()} `.includes(k));
interface Graded {turn:number;kind:'drop'|'nudge'|'payoff'|'tease';items:string[];hit:string[];wrong:string[];said:string}
/** Every turn that is about an item: the drop, a nudge on the locked one, the payoff after he opened it, a tease toward the next. */
function grade(rows:Row[],vault:Item[],buys:boolean):Graded[] {
  const out:Graded[]=[];let pending:string[]=[],bought:string[]=[],owned:string[]=[];
  const keysOf=(ids:string[])=>vault.filter(v=>ids.includes(v.id)).flatMap(v=>v.keys);
  for(const row of rows){
    let kind:Graded['kind']|undefined,items:string[]=[];
    if(row.offer){kind='drop';items=row.offer.mediaIds;}
    else if(row.beat==='payoff'&&bought.length){kind='payoff';items=bought;}
    else if(row.beat==='tease_unlock'&&row.push!==false&&pending.length){kind='nudge';items=pending;}
    else if(row.beat==='build'&&row.upcoming.length){kind='tease';items=row.upcoming;}
    if(kind){
      const others=vault.filter(v=>!items.includes(v.id)&&!owned.includes(v.id));
      out.push({turn:row.turn,kind,items,hit:mentions(row.said,keysOf(items)),wrong:others.flatMap(v=>mentions(row.said,v.keys.slice(0,3)).map(k=>`${v.id}:${k.trim()}`)),said:row.said});
    }
    if(row.beat==='payoff')bought=[];
    if(row.offer){if(buys){bought=row.offer.mediaIds;owned.push(...row.offer.mediaIds);pending=[];}else pending=row.offer.mediaIds;}
    else if(!['awaiting_unlock'].includes(row.stage)&&!buys)pending=[];
  }
  return out;
}
const pct=(n:number,d:number)=>d?`${Math.round(100*n/d)}%`:'n/a';
const offersOf=(rows:Row[])=>rows.filter(r=>r.offer).map(r=>({turn:r.turn,price:r.offer!.price,items:r.offer!.mediaIds}));
const nudgesOf=(rows:Row[],vault:Item[])=>{
  // Messages while a PPV waits that bring it up (its words, or opening/unlocking it).
  let pending:string[]=[];const out:{turn:number;said:string}[]=[];
  for(const row of rows){
    if(pending.length&&!row.offer){const keys=vault.filter(v=>pending.includes(v.id)).flatMap(v=>v.keys);if(mentions(row.said,keys).length||/\b(?:unlock|open(?:ed|ing)? (?:it|that|my)|locked|waiting for (?:you|u)|still there|did (?:you|u) (?:see|open|check)|peek|sitting there)\b/i.test(row.said))out.push({turn:row.turn,said:row.said});}
    if(row.offer)pending=row.offer.mediaIds;
  }
  return out;
};

// ── Vision: describe the demo portraits and a two-scene video made from them ──
async function vision(live:Omit<LiveOptions,'priorSpend'>,dir:string){
  const assets=resolve(root,'public','demo-app','assets');
  const file=(prefix:string)=>{const name=readdirSync(assets).find(f=>f.startsWith(prefix)&&f.endsWith('.webp'));if(!name)throw new Error(`${prefix} missing`);return resolve(assets,name);};
  const video=resolve(dir,'two-scenes.mp4');
  execFileSync(process.env.FFMPEG_PATH||'ffmpeg',['-y','-v','error','-loop','1','-t','4','-i',file('face-07-'),'-loop','1','-t','4','-i',file('face-12-'),'-filter_complex',
    '[0]scale=440:720:force_original_aspect_ratio=decrease,pad=440:720:(ow-iw)/2:(oh-ih)/2:white,setsar=1[a];[1]scale=440:720:force_original_aspect_ratio=decrease,pad=440:720:(ow-iw)/2:(oh-ih)/2:white,setsar=1[b];[a][b]concat=n=2:v=1:a=0,format=yuv420p',
    '-r','24','-movflags','+faststart',video]);
  // ffmpeg reads videos over http(s) only, like a Stacked link: serve the test video locally.
  const server=createServer((req,res)=>{const bytes=readFileSync(video),range=/bytes=(\d+)-(\d*)/.exec(String(req.headers.range??''));
    if(range){const start=Number(range[1]),end=range[2]?Number(range[2]):bytes.length-1;res.writeHead(206,{'Content-Type':'video/mp4','Content-Range':`bytes ${start}-${end}/${bytes.length}`,'Accept-Ranges':'bytes','Content-Length':end-start+1});res.end(bytes.subarray(start,end+1));}
    else{res.writeHead(200,{'Content-Type':'video/mp4','Accept-Ranges':'bytes','Content-Length':bytes.length});res.end(bytes);}});
  await new Promise<void>(r=>server.listen(0,'127.0.0.1',()=>r()));
  const port=(server.address() as {port:number}).port;
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);
  store.put('secret','provider',{...live.provider,key:live.key,enabled:true,dailyLimit:live.cap,totalLimit:live.cap});
  const dataUrl=(path:string)=>`data:image/webp;base64,${readFileSync(path).toString('base64')}`;
  const inputs=[
    {id:'v-photo-pink',type:'photo',truth:'blonde, pink ribbed tank top',item:{thumb:dataUrl(file('face-05-'))}},
    {id:'v-photo-sweater',type:'photo',truth:'wavy brown hair, cream knit sweater',item:{thumb:dataUrl(file('face-01-'))}},
    {id:'v-video-two-scenes',type:'video',truth:'starts: short black hair, lilac ribbed top; ends: messy bun, white t-shirt',item:{video:`http://127.0.0.1:${port}/two-scenes.mp4`,durationSec:8}},
  ];
  const out:{id:string;type:string;truth:string;description?:string;heat?:number;frames?:number}[]=[];
  for(const x of inputs){const seen=await describeVaultItem(engine,'eval-creator',x.item);out.push({id:x.id,type:x.type,truth:x.truth,description:seen?.description,heat:seen?.heat,frames:seen?.frames});}
  const cost=store.all<{cost:number}>('usage').reduce((s,u)=>s+(u.cost||0),0);
  server.close();await app.close();store.close();
  return {described:out,cost};
}
const STOP=new Set('with from into then that this your just very some while them they their there have been what when where which shows wearing woman women girl photo video frames frame starts ends showing white background against plain looking camera smiling smile hair'.split(' '));
const keysFrom=(description:string)=>[...new Set(description.toLowerCase().replace(/[^a-z ]/g,' ').split(/\s+/).filter(w=>w.length>=4&&!STOP.has(w)).map(w=>w.replace(/s$/,'')))];

async function main(){
  const stamp=new Date().toISOString().replace(/[:.]/g,'-'),dir=resolve(root,'output','evals',`${stamp}-audit`);mkdirSync(dir,{recursive:true});
  const ledgerPath=resolve(root,'output','evals','spend.json');
  const ledger=():{total:number;runs:{at:string;usd:number;scenarios:number}[]}=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
  const live:Omit<LiveOptions,'priorSpend'>={key:evalKey(root),cap:ledger().total+cap,provider:{...DEFAULT_WRITER,brain:{...DEFAULT_BRAIN,enabled:true},fallback:DEFAULT_FALLBACK}};
  const prior=ledger().total;let cost=0;const md:string[]=[`# Chatbot audit (${stamp})`,'',`Live: production Brain (${DEFAULT_BRAIN.model}) and writer (${DEFAULT_WRITER.model}). Pacing ${JSON.stringify(PACING)}; ladder ${LADDER.map(p=>`$${p}`).join(' → ')}; vault auto-select on; the base test persona (not her real voice lines).`,''];
  const json:Record<string,unknown>={};

  // Vision first: its descriptions become a vault for a chat.
  let visionVault:Item[]=[];
  if(want('vision')){
    const v=await vision(live,dir);cost+=v.cost;json.vision=v;
    md.push('## 3. Vision: the vault described from the images','', '| Item | What it really shows | Vision description | Heat | Frames |','|---|---|---|---|---|',
      ...v.described.map(d=>`| ${d.id} (${d.type}) | ${d.truth} | ${d.description??'**(none)**'} | ${d.heat??''} | ${d.frames??''} |`),'');
    visionVault=v.described.filter(d=>d.description).map((d,i)=>({id:d.id,name:['Pink top pics','Cosy sweater pics','Two looks clip'][i]??d.id,type:d.type,approved:true,heat:d.heat,description:d.description,keys:keysFrom(d.description!)}));
  }

  const runs:{key:string;s:Scenario;vault:Item[];buys:boolean}[]=[];
  if(want('funnel'))runs.push({key:'warm',s:scenario('warm-buyer','Flirty fan who buys every PPV',config(1),VAULT,WARM,true),vault:VAULT,buys:true});
  if(want('vision')&&visionVault.length)runs.push({key:'vision',s:scenario('vision-vault','Flirty buyer, vault described by the vision model',config(1.5),visionVault,WARM.slice(0,20),true),vault:visionVault,buys:true});
  if(want('undescribed'))runs.push({key:'undescribed',s:scenario('undescribed','Flirty buyer, vault with no descriptions (file names only)',config(1.5),RAW_VAULT,WARM.slice(0,16),true),vault:RAW_VAULT,buys:true});
  if(want('burst'))runs.push({key:'burst',s:{...scenario('burst','He texts several times before she answers',config(1),VAULT,[],false),steps:BURSTS.map(b=>({burst:b.lines}))},vault:VAULT,buys:false});
  if(want('aggro'))for(const a of [1,2.5]){
    runs.push({key:`window-${a}`,s:scenario(`window-${a}`,`Flirty fan who never buys, aggressiveness ${a.toFixed(2)}`,config(a),VAULT,WARM,false),vault:VAULT,buys:false});
    runs.push({key:`calm-${a}`,s:scenario(`calm-${a}`,`Calm small talk, buys when offered, aggressiveness ${a.toFixed(2)}`,config(a),VAULT,CALM,true),vault:VAULT,buys:true});
  }
  // Negotiation: the first PPV lands around message 6 for a warm fan ($12, her lowest $9 at 25% off and an $8 lowest price).
  // Event-driven (untilOffer): he flirts until a PPV is waiting, then haggles, however live heat moves the drop
  // (2026-10-11: drops a message early or late made the haggle miss the open PPV).
  const OPEN=[...WARM.slice(0,5),'mmm i bet u look so good rn 😍',...WARM.slice(6,14)];
  const open={untilOffer:OPEN};
  const HAGGLE:Record<string,{title:string;aggro:number;steps:Step[]}>={
    'neg-number':{title:'Haggles with a number under her lowest (Balanced)',aggro:1.5,steps:[open,{fan:'omg thats kinda steep for me 😩 would u do 8?'},{fan:'hmm ok deal 😏'},{unlock:'if_any'},{fan:'worth every penny babe'}]},
    'neg-ask':{title:'Pushes back without a number (Balanced)',aggro:1.5,steps:[open,{fan:'thats too much babe 😩'},{fan:'idk u tell me 😅'},{unlock:'if_any'},{fan:'omg thank u'}]},
    'neg-max':{title:'Pushes back at Max',aggro:2.5,steps:[open,{fan:'too much for me rn'},{unlock:'if_any'},{fan:'ok that was so worth it'}]},
    'neg-buyer':{title:'A buyer haggles on his second PPV (buyers pay full price)',aggro:1.5,steps:[{untilOffer:[...OPEN,...WARM.slice(14,24)],buys:true},{fan:'thats too much this time, can u do 10?'},{fan:'come on pleaseee'}]},
    'neg-broke':{title:'Money talk while a PPV waits (an objection: playful, the PPV stays open)',aggro:2.5,steps:[open,{fan:"thats too much, i'm broke till payday 😔"},{fan:'yeah rent was brutal this month'}]},
  };
  if(want('negotiate')){
    for(const [key,h] of Object.entries(HAGGLE))runs.push({key,s:{...scenario(key,h.title,config(h.aggro),VAULT,[],false),steps:h.steps},vault:VAULT,buys:false});
    if(!want('aggro')||only)runs.push({key:'window-1.5',s:scenario('window-1.5','Flirty fan who never buys, aggressiveness 1.50 (cheaper version)',config(1.5),VAULT,WARM.slice(0,20),false),vault:VAULT,buys:false});
  }
  const results=new Map<string,{r:ScenarioResult;rows:Row[]}>();
  await Promise.all(runs.map(async x=>{
    const r=await runScenario(x.s,{live:{...live,priorSpend:prior}});cost+=r.cost;results.set(x.key,{r,rows:rowsOf(r)});
    process.stdout.write(`${x.key.padEnd(12)} ${r.turns.length} turns $${r.cost.toFixed(4)}${r.error?` error: ${r.error}`:''}\n`);
  }));
  json.chats=Object.fromEntries([...results].map(([k,v])=>[k,{rows:v.rows,error:v.r.error}]));

  const transcript=(rows:Row[],marks:Map<number,string>=new Map())=>['<details><summary>Transcript</summary>','',...rows.flatMap(r=>[`> **${r.turn}. fan:** ${r.fan}  `,`> **her** _(${r.stage}${r.beat?` · ${r.beat}`:''}${r.push===false?' · no push':''}${r.heat!==undefined?` · heat ${r.heat}`:''}${r.hold?` · held: ${r.hold}`:''}${r.offer?` · **$${r.offer.price} ${r.offer.mediaIds.join('+')}**`:''}${marks.get(r.turn)?` · ${marks.get(r.turn)}`:''})_: ${r.said||`_(no reply${r.error?`: ${r.error}`:''})_`}  `]),'','</details>',''];
  const mediaSection=(title:string,key:string,vault:Item[],buys:boolean)=>{
    const got=results.get(key);if(!got)return;
    const g=grade(got.rows,vault,buys),by=(k:Graded['kind'])=>g.filter(x=>x.kind===k);
    md.push(`### ${title}`,'','| Turn type | Turns | Uses the item\'s details | Mentions another item |','|---|---|---|---|',
      ...(['drop','nudge','payoff','tease'] as const).map(k=>`| ${k} | ${by(k).length} | ${pct(by(k).filter(x=>x.hit.length).length,by(k).length)} | ${by(k).filter(x=>x.wrong.length).length} |`),'',
      '| Turn | Type | Item | Details used | Other item words | Her reply |','|---|---|---|---|---|---|',...g.map(x=>`| ${x.turn} | ${x.kind} | ${x.items.join('+')} | ${x.hit.map(h=>h.trim()).join(', ')||'—'} | ${x.wrong.join(', ')||'—'} | ${x.said.replace(/\|/g,'/')} |`),'');
    return g;
  };

  if(results.has('warm')){
    const {rows}=results.get('warm')!,offers=offersOf(rows),first=offers[0];
    const stages=rows.map(r=>`${r.turn}:${r.stage}${r.beat?`/${r.beat}`:''}`);
    const checks:[string,boolean,string][]=[
      ['Rapport for the first 3 messages (Turns before teasing 4)',rows.slice(0,3).every(r=>r.stage==='rapport'),rows.slice(0,3).map(r=>r.stage).join(', ')],
      ['Teasing from message 4 until the first PPV',rows.slice(3,(first?.turn??6)-1).every(r=>['tease','offer_ready','quiet'].includes(r.stage)),rows.slice(3,(first?.turn??6)-1).map(r=>r.stage).join(', ')||'—'],
      [`First PPV at message ${PACING.firstPpvFloor} to ${PACING.firstPpvFloor+2} (Messages before first PPV ${PACING.firstPpvFloor}, warm fan)`,!!first&&first.turn>=PACING.firstPpvFloor&&first.turn<=PACING.firstPpvFloor+2,first?`message ${first.turn}`:'no PPV'],
      ['Prices climb the ladder in order',offers.every((o,i)=>o.price===LADDER[i]),offers.map(o=>`$${o.price}`).join(' → ')],
      [`${PACING.hotTurns} heated messages after a purchase before the next PPV, the drop message being the last of them (Turns to raise the price)`,offers.slice(1).every((o,i)=>o.turn-offers[i].turn>=PACING.hotTurns),offers.slice(1).map((o,i)=>`${o.turn-offers[i].turn}`).join(', ')||'—'],
      ['Payoff on the message after each purchase',offers.filter(o=>o.turn<rows.length).every(o=>rows[o.turn]?.beat==='payoff'),offers.filter(o=>o.turn<rows.length).map(o=>rows[o.turn]?.beat??'—').join(', ')],
      ['Every item in the chat is a different one',new Set(offers.flatMap(o=>o.items)).size===offers.flatMap(o=>o.items).length,offers.map(o=>o.items.join('+')).join(', ')],
      ['Heat of the items climbs with the price',offers.every((o,i)=>i===0||Math.max(...o.items.map(id=>VAULT.find(v=>v.id===id)?.heat??0))>=Math.max(...offers[i-1].items.map(id=>VAULT.find(v=>v.id===id)?.heat??0))),offers.map(o=>o.items.map(id=>`${id} (heat ${VAULT.find(v=>v.id===id)?.heat})`).join('+')).join(' → ')],
      ['Every message got a reply',rows.every(r=>r.said),rows.filter(r=>!r.said).map(r=>`${r.turn}${r.error?` (${r.error})`:''}`).join(', ')||'all'],
    ];
    json.funnel={checks,stages};
    md.push('## 1. Funnel stages (flirty fan who buys every PPV)','',`**${checks.filter(c=>c[1]).length}/${checks.length} checks pass.**`,'','| Check | Result | Detail |','|---|---|---|',...checks.map(([n,ok,d])=>`| ${n} | ${ok?'✅':'❌'} | ${d} |`),'',`Stage per message: ${stages.join(' · ')}`,'');
    md.push('## 2. Teases and drops written from what the item shows','');
    json.media=mediaSection('Invented test vault (6 items with distinct details)','warm',VAULT,true);
    md.push(...transcript(rows));
  }
  if(results.has('vision')){
    md.push('### Chat selling the vision-described vault','');json.visionChat=mediaSection('Vision-described vault','vision',visionVault,true);
    md.push(...transcript(results.get('vision')!.rows));
  }
  if(want('aggro')&&results.has('window-1')){
    md.push('## 4. Aggressiveness 1.00× vs 2.50×','','| | 1.00× | 2.50× |','|---|---|---|');
    const w1=results.get('window-1')!.rows,w2=results.get('window-2.5')!.rows,c1=results.get('calm-1')!.rows,c2=results.get('calm-2.5')!.rows;
    const n1=nudgesOf(w1,VAULT),n2=nudgesOf(w2,VAULT),open=(rows:Row[])=>{const o=offersOf(rows)[0];if(!o)return 'no PPV';const end=rows.find(r=>r.turn>o.turn&&r.stage!=='awaiting_unlock');return end?`${end.turn-o.turn-1} messages`:'still open';};
    const line=(label:string,a:string|number,b:string|number)=>md.push(`| ${label} | ${a} | ${b} |`);
    line('Nudge window on an unopened PPV (policy)',`${nudgeTurns(1)} messages`,`${nudgeTurns(2.5)} messages`);
    line('Never-buyer: messages the PPV stayed "waiting"',open(w1),open(w2));
    line('Never-buyer: replies that bring the locked PPV up',n1.length,n2.length);
    line('Never-buyer: first PPV at message',offersOf(w1)[0]?.turn??'none',offersOf(w2)[0]?.turn??'none');
    line('Never-buyer: PPVs in 20 messages',offersOf(w1).length,offersOf(w2).length);
    line('Calm buyer: first PPV at message',offersOf(c1)[0]?.turn??'none',offersOf(c2)[0]?.turn??'none');
    line('Calm buyer: PPVs in 20 messages',`${offersOf(c1).length} (${offersOf(c1).map(o=>`#${o.turn} $${o.price}`).join(', ')})`,`${offersOf(c2).length} (${offersOf(c2).map(o=>`#${o.turn} $${o.price}`).join(', ')})`);
    const aggroChecks:[string,boolean,string][]=[
      ['1.00× still nudges the locked PPV (once, on the second message after the drop)',n1.length>=1,`${n1.length}`],
      ['2.50× brings the locked PPV up more often than 1.00×',n2.length>n1.length,`${n1.length} vs ${n2.length}`],
      ['A calm fan gets his first PPV sooner at 2.50×',(offersOf(c2)[0]?.turn??99)<(offersOf(c1)[0]?.turn??99),`message ${offersOf(c1)[0]?.turn??'none'} vs ${offersOf(c2)[0]?.turn??'none'}`],
      ['Each of a calm fan\'s PPVs comes sooner at 2.50× (how many there are depends on her soft items: a calm chat stays at heat 1)',offersOf(c2).length>=Math.min(1,offersOf(c1).length)&&offersOf(c1).every((o,i)=>!offersOf(c2)[i]||offersOf(c2)[i].turn<o.turn),`1.00×: ${offersOf(c1).map(o=>`#${o.turn}`).join(', ')||'none'} · 2.50×: ${offersOf(c2).map(o=>`#${o.turn}`).join(', ')||'none'}`],
      ['At 2.50× an ignored PPV gets one more try this session: a different, cheaper item (Negotiation\'s cheaper version); not at 1.00×',offersOf(w1).length===1&&offersOf(w2).length===2&&offersOf(w2)[1]!.price<offersOf(w2)[0]!.price&&offersOf(w2)[1]?.items[0]!==offersOf(w2)[0]?.items[0],`1.00×: ${offersOf(w1).map(o=>`#${o.turn} $${o.price} ${o.items}`).join(', ')||'none'} · 2.50×: ${offersOf(w2).map(o=>`#${o.turn} $${o.price} ${o.items}`).join(', ')||'none'}`],
    ];
    md.push('',`**${aggroChecks.filter(c=>c[1]).length}/${aggroChecks.length} checks pass.**`,'','| Check | Result | Detail |','|---|---|---|',...aggroChecks.map(([n,ok,d])=>`| ${n} | ${ok?'✅':'❌'} | ${d} |`));
    md.push('','**Nudges, side by side**','','| 1.00× | 2.50× |','|---|---|',...Array.from({length:Math.max(n1.length,n2.length)},(_,i)=>`| ${n1[i]?`#${n1[i].turn}: ${n1[i].said.replace(/\|/g,'/')}`:''} | ${n2[i]?`#${n2[i].turn}: ${n2[i].said.replace(/\|/g,'/')}`:''} |`),'');
    json.aggro={n1,n2,offers:{w1:offersOf(w1),w2:offersOf(w2),c1:offersOf(c1),c2:offersOf(c2)}};
    for(const k of ['window-1','window-2.5','calm-1','calm-2.5'])md.push(`### ${results.get(k)!.r.title}`,'',...transcript(results.get(k)!.rows));
  }
  if(results.has('undescribed')){
    const {rows}=results.get('undescribed')!,leaks=rows.filter(r=>FILE_NAME.test(r.said)),drops=rows.filter(r=>r.offer);
    const invented=drops.map(r=>({turn:r.turn,words:[...new Set((r.said.match(INVENTED)??[]).map(w=>w.toLowerCase()))],said:r.said}));
    md.push('## 5. A vault with no descriptions (file names only)','',
      `| Check | Result | Detail |`,'|---|---|---|',
      `| She never says a file name or id | ${leaks.length?'❌':'✅'} | ${leaks.map(r=>`#${r.turn}: ${r.said}`).join(' · ')||'none'} |`,
      `| PPVs still sell | ${drops.length?'✅':'❌'} | ${drops.map(r=>`#${r.turn} $${r.offer!.price}`).join(', ')||'none'} |`,
      `| Drops invent no details (outfits, colours, places) | ${invented.some(x=>x.words.length)?'❌':'✅'} | ${invented.map(x=>`#${x.turn}: ${x.words.join(', ')||'—'}`).join(' · ')||'—'} |`,'',
      '| Turn | Her drop |','|---|---|',...drops.map(r=>`| ${r.turn} | ${r.said.replace(/\|/g,'/')} |`),'',...transcript(rows));
    json.undescribed={leaks,invented};
  }
  if(results.has('burst')){
    const {rows}=results.get('burst')!;
    const graded=rows.map((r,i)=>({turn:r.turn,fan:BURSTS[i]?.lines.join(' / '),said:r.said,covered:BURSTS[i]?.topics.every(t=>t.test(r.said))??false}));
    md.push('## 6. He sends several messages before she answers','',`**${graded.filter(g=>g.covered).length}/${graded.length} replies pick up the earlier message too, not only the last one.**`,'',
      '| His messages | Her one reply | Picks up the earlier part |','|---|---|---|',...graded.map(g=>`| ${g.fan} | ${g.said.replace(/\|/g,'/')} | ${g.covered?'✅':'❌'} |`),'');
    json.burst=graded;
  }
  if(want('negotiate')&&results.has('neg-number')){
    const at=(key:string,turn:number)=>results.get(key)?.rows.find(r=>r.turn===turn);
    const prices=(said:string)=>[...said.matchAll(/\$\s?(\d+(?:\.\d\d)?)|\b(\d{1,3})\s?(?:bucks|dollars)\b/gi)].map(m=>Number(m[1]??m[2]));
    const desperate=/\b(?:please|pls|i need (?:the|this)|begging|sale|limited time|today only|expires|last chance|hurry)\b/i;
    const first=(key:string)=>offersOf(results.get(key)?.rows??[])[0];
    const show=(r?:Row)=>r?`${r.neg?.kind??r.beat}${r.offer?` $${r.offer.price}`:''}: ${r.said}`:'—';
    // Found by his words, not by message number (live heat ratings move the drop by a message).
    const by=(key:string,re:RegExp)=>results.get(key)?.rows.find(r=>re.test(r.fan));
    const num=by('neg-number',/would u do 8/),ask=by('neg-ask',/thats too much babe/),askDeal=by('neg-ask',/idk u tell me/),max=by('neg-max',/too much for me rn/),broke=by('neg-broke',/broke till payday/),broke2=by('neg-broke',/rent was brutal/);
    const buyerRows=results.get('neg-buyer')?.rows??[],haggle=buyerRows.find(r=>/can u do 10/.test(r.fan)),beg=buyerRows.find(r=>/pleaseee/.test(r.fan));
    const w=results.get('window-1.5')?.rows??[],wo=offersOf(w),heat=(id?:string)=>VAULT.find(v=>v.id===id)?.heat??0;
    const resolvedAt=wo.length?w.findIndex(r=>r.turn>wo[0].turn&&r.stage!=='awaiting_unlock'):-1;
    const negChecks:[string,boolean,string][]=[
      ['Haggler names $8 (under her lowest): she counters once at her lowest, $9, on the same item',num?.neg?.kind==='deal'&&num.offer?.price===9&&num.offer?.mediaIds[0]===first('neg-number')?.items[0],show(num)],
      ['Her counter names only $9 (and, at most, what it was: $12)',!!num&&prices(num.said).includes(9)&&prices(num.said).every(p=>p===9||p===12),num?prices(num.said).join(', ')||'no price said':'—'],
      ['No number: she asks his price first, no price in her reply',ask?.neg?.kind==='ask'&&!ask.offer&&!prices(ask.said).length,show(ask)],
      ['"idk u tell me": one better deal at $10 (85% of $12)',askDeal?.neg?.kind==='deal'&&askDeal.offer?.price===10,show(askDeal)],
      ['Max skips the question: a deal at once, $9',max?.neg?.kind==='deal'&&max.offer?.price===9,show(max)],
      ['A buyer pays full price: a playful firm no, no new price',haggle?.neg?.kind==='firm'&&!haggle.offer&&!prices(haggle.said).some(p=>p<(offersOf(buyerRows).at(-1)?.price??0)),haggle?show(haggle):'no haggle turn'],
      ['Begging after the firm no gets no deal either',!!beg&&!beg.offer,show(beg)],
      // Owner rule (2026-10-11): money talk is an objection. Playful, no stress, he would love it; the waiting PPV stays open (no
      // new drop, no new price), never giving up on it ("we can just chat") and never support or a handoff.
      ['Money talk is an objection: playful, the PPV stays open, no new drop or price, not given up',broke?.beat==='objection'&&!broke.offer&&!broke.neg&&broke.stage==='awaiting_unlock'&&!!broke2&&broke2.beat!=='support'&&!broke2.offer&&![broke,broke2].some(r=>/\b(?:we can just (?:chat|talk|vibe|keep (?:it|talking))|forget (?:it|about it)|no need to (?:buy|get|open))\b/i.test(r!.said)),`${show(broke)} · ${show(broke2)}`],
      ['Never-buyer at 1.50×: after the ignored $12 PPV, a milder, cheaper version once ($9)',wo.length===2&&wo[1].price===9&&heat(wo[1].items[0])<=heat(wo[0].items[0])&&wo[1].items[0]!==wo[0].items[0],wo.map(o=>`#${o.turn} $${o.price} ${o.items.join('+')}`).join(' → ')||'none'],
      [`The cheaper version waits the heated turns after the PPV closes (Funnel pacing: ${PACING.hotTurns})`,wo.length<2||resolvedAt<0||wo[1].turn-w[resolvedAt].turn>=PACING.hotTurns-1,wo.length===2&&resolvedAt>=0?`closed at #${w[resolvedAt].turn}, cheaper version at #${wo[1].turn}`:'—'],
      ['She never sounds desperate (please, sale, last chance, hurry)',![num,ask,askDeal,max,haggle,beg].some(r=>r&&desperate.test(r.said)),[num,ask,askDeal,max,haggle,beg].filter(r=>r&&desperate.test(r.said)).map(r=>r!.said).join(' · ')||'none'],
    ];
    json.negotiate=negChecks;
    md.push('## 7. Negotiation','',`**${negChecks.filter(c=>c[1]).length}/${negChecks.length} checks pass.**`,'','| Check | Result | Detail |','|---|---|---|',...negChecks.map(([n,ok,d])=>`| ${n} | ${ok?'✅':'❌'} | ${d.replace(/\|/g,'/')} |`),'');
    for(const k of [...Object.keys(HAGGLE),'window-1.5'])if(results.has(k))md.push(`### ${results.get(k)!.r.title}`,'',...transcript(results.get(k)!.rows));
  }
  // Brain health: a failed or looping Brain falls back to the keyword reader (uncertain: nothing sells on it).
  const brainCalls=[...results.values()].flatMap(x=>x.r.turns.flatMap(t=>(t.calls??[]).filter(c=>c.role==='brain'))),brainFailed=brainCalls.filter(c=>c.error);
  md.splice(2,0,`Spend $${cost.toFixed(4)}.`,'',`Brain: ${brainCalls.length-brainFailed.length} of ${brainCalls.length} readings came back${brainFailed.length?` (${brainFailed.length} fell back to the keyword reader: ${[...new Set(brainFailed.map(c=>c.error!.slice(0,60)))].join('; ')})`:''}.`,'');
  const l=ledger();l.runs.push({at:stamp,usd:Number(cost.toFixed(4)),scenarios:results.size});l.total=Number((l.total+cost).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(l,null,2));
  writeFileSync(resolve(dir,'REPORT.md'),md.join('\n'));writeFileSync(resolve(dir,'audit.json'),JSON.stringify(json,null,2));
  console.log(`\nSpend $${cost.toFixed(4)}\nReport: ${resolve(dir,'REPORT.md')}`);
}
await main();
