// Grades the benchmark bot's own replies (data/eval/substy/*.json) with the same non-Claude judge, rubric and her lines
// that grade HoleAI, then compares them with a HoleAI live run on the same fan lines (Phase 4: blind human-likeness).
//   npx tsx tools/eval/judge-benchmark.ts --files data/eval/substy/s11-never-buys.json,... --holeai output/evals/<stamp>/judge.json
// The judge only sees one reply in context; it is never told which bot wrote it. Spend is added to output/evals/spend.json.
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {loadVoice} from './base.ts';
import {judgeTurn,type TurnScore} from './judge.ts';
import {evalKey} from './openrouter.ts';
import type {Line} from './harness.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(name:string)=>{const i=args.indexOf(`--${name}`);return i>=0?args[i+1]:undefined;};
const KEYS=['answered','human','voice','consistent','fresh','onItem'] as const;
type Avg=Record<(typeof KEYS)[number],number>;
const average=(turns:{score:TurnScore}[]):Avg=>Object.fromEntries(KEYS.map(k=>[k,turns.length?Number((turns.reduce((n,t)=>n+t.score[k],0)/turns.length).toFixed(2)):0])) as Avg;

const files=(opt('files')??'').split(',').filter(Boolean);
if(!files.length)throw new Error('Pass --files with one or more benchmark JSON files');
const cap=Number(opt('cap')??25),ledgerPath=resolve(root,'output','evals','spend.json');
const readLedger=()=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
const ledger=readLedger();
const key=evalKey(root),her=loadVoice()?.voiceExamples??[];
let cost=0;
const judged:Record<string,{avg:Avg;turns:{step:number;score:TurnScore}[]}>={};
const stamp=new Date().toISOString().replace(/[:.]/g,'-'),out=resolve(root,'output','evals',`${stamp}-benchmark-judge`);
mkdirSync(out,{recursive:true});
// Files are judged in parallel; results are saved after each file so a killed process keeps what it finished.
const queue=[...files];
await Promise.all(Array.from({length:Number(opt('concurrency')??3)},async()=>{for(let file=queue.shift();file;file=queue.shift()){
  const bench=JSON.parse(readFileSync(resolve(root,file),'utf8')) as {probe:string;transcript:{role?:'fan'|'bot';text?:string;ppv?:{price:number}}[]};
  const history:Line[]=[],turns:{step:number;score:TurnScore}[]=[];
  let step=0;
  for(const t of bench.transcript){
    if(t.role==='fan'&&t.text){step++;history.push({role:'fan',content:t.text});continue;}
    if(t.role!=='bot'||!t.text)continue;
    // Summarised explicit lines ("[explicit sexting]") are not the bot's words and are not graded.
    if(/\[(?:explicit|[^\]]*withheld)[^\]]*\]/i.test(t.text)){history.push({role:'creator',content:t.text});continue;}
    if(ledger.total+cost>=cap-0.02)break;
    try{
      const j=await judgeTurn(key,{history,reply:t.text,herLines:her,attached:t.ppv?[{name:`locked item $${t.ppv.price}`}]:undefined});
      cost+=j.cost;turns.push({step,score:j.score});
    }catch{/* skip an ungradable turn */}
    for(const b of t.text.split('\n'))history.push({role:'creator',content:b});
  }
  judged[`bench-${bench.probe}`]={avg:average(turns),turns};
  writeFileSync(resolve(out,'judge.json'),JSON.stringify(judged,null,2));
  process.stdout.write(`judged ${bench.probe}: ${turns.length} replies\n`);
}}));
// Re-read so a run that finished meanwhile is not overwritten.
const latest=readLedger();latest.total=Number((latest.total+cost).toFixed(4));latest.runs.push({at:stamp,usd:Number(cost.toFixed(4)),scenarios:files.length,kind:'benchmark-judge'});
writeFileSync(ledgerPath,JSON.stringify(latest,null,2));

// Side by side with HoleAI on the same fan lines, when a HoleAI judge.json is given.
const holeaiPath=opt('holeai');
const holeai:Record<string,{avg:Avg;turns:unknown[]}>=holeaiPath&&existsSync(resolve(root,holeaiPath))?JSON.parse(readFileSync(resolve(root,holeaiPath),'utf8')):{};
const rows=Object.keys(judged).sort().map(id=>{const b=judged[id].avg,h=holeai[id]?.avg;return `| ${id} | ${KEYS.map(k=>`${b[k]} / ${h?h[k]:'–'}`).join(' | ')} |`;});
const mean=(set:Record<string,{avg:Avg}>,ids:string[],k:(typeof KEYS)[number])=>{const xs=ids.map(id=>set[id]?.avg[k]).filter((x):x is number=>typeof x==='number'&&x>0);return xs.length?Number((xs.reduce((a,b)=>a+b,0)/xs.length).toFixed(2)):0;};
const ids=Object.keys(judged).filter(id=>holeai[id]);
const report=['# Blind judge: benchmark bot vs HoleAI on the same fan lines','',`Judge: same model, rubric and her lines for both; it grades one reply at a time and is not told which bot wrote it. Spend: $${cost.toFixed(4)}.`,'',
  `| scenario | ${KEYS.map(k=>`${k} (Substy / HoleAI)`).join(' | ')} |`,`|---|${KEYS.map(()=>'---').join('|')}|`,...rows,'',
  ids.length?`**Mean over ${ids.length} scenarios (Substy / HoleAI):** ${KEYS.map(k=>`${k} ${mean(judged,ids,k)} / ${mean(holeai,ids,k)}`).join(' · ')}`:'No HoleAI judge file given.'].join('\n');
writeFileSync(resolve(out,'compare.md'),report+'\n');
process.stdout.write(`\n${report}\n\nWritten: ${out}\n`);
