// Writer bake-off table: live runs on the same benchmark fan lines, side by side with the benchmark bot's own style.
//   npx tsx tools/eval/compare-writers.ts --runs "Euryale=output/evals/<run>;DeepSeek V3.2=output/evals/<run>@0.26,0.38;Grok 4.3=output/evals/<run>@1.25,2.5"
//   (@in,out = writer $ per million tokens, for the cost column; the Brain is the same in every run)
import {existsSync,readdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(name:string)=>{const i=args.indexOf(`--${name}`);return i>=0?args[i+1]:undefined;};
const runs=(opt('runs')??'').split(';').filter(Boolean).map(s=>{const [label,rest]=s.split('=');const [dir,price='0.65,0.75']=rest.split('@');const [pin,pout]=price.split(',').map(Number);return {label,dir,pin,pout};});
const benchDir=resolve(root,'data','eval','substy');

interface Stats {replies:number;noReply:number;stubs:number;rn:number;q3:number;words:number;lower:number;ellipsis:number;lol:number;questions:number;bubbles:number}
const empty=():Stats=>({replies:0,noReply:0,stubs:0,rn:0,q3:0,words:0,lower:0,ellipsis:0,lol:0,questions:0,bubbles:0});
function add(s:Stats,bubbles:string[]){
  const text=bubbles.join(' ');s.replies++;s.bubbles+=bubbles.length;
  const w=text.split(/\s+/).filter(Boolean).length;s.words+=w;if(w<=2)s.stubs++;
  if(text===text.toLowerCase())s.lower++;if(/\.\.\.|…/.test(text))s.ellipsis++;if(/\blol\b/i.test(text))s.lol++;if(/\brn\b/i.test(text))s.rn++;
  const q=(text.match(/\?/g)??[]).length;s.questions+=q;if(q>2)s.q3++;
}
const pct=(n:number,d:number)=>d?`${Math.round(100*n/d)}%`:'–';
const avg=(n:number,d:number,dp=1)=>d?(n/d).toFixed(dp):'–';

// The benchmark bot's own replies on the same lines (s11–s19), as the style reference.
const substy=empty();
for(const f of ['s11','s12','s13','s14','s15','s16','s17','s18','s19']){
  const file=(existsSync(benchDir)?readdirSync(benchDir):[]).find(x=>x.startsWith(`${f}-`));if(!file)continue;
  for(const t of JSON.parse(readFileSync(resolve(benchDir,file),'utf8')).transcript as {role?:string;text?:string}[])if(t.role==='bot'&&t.text&&!/\[explicit/i.test(t.text))add(substy,t.text.split('\n').filter(Boolean));
}

const rows:string[][]=[];
for(const r of runs){
  const s=empty(),errors:Record<string,number>={};let inTok=0,outTok=0,ms:number[]=[],writerCalls=0;
  const lines=readFileSync(resolve(root,r.dir,'transcripts.jsonl'),'utf8').trim().split('\n').map(l=>JSON.parse(l));
  for(const row of lines)for(const t of row.turns as any[]){
    if(t.kind!=='fan'||t.decision?.handoff)continue;
    if(!t.bubbles?.length){s.noReply++;const e=String(t.error??t.status).replace(/\d{3}/,'NNN').slice(0,60);errors[e]=(errors[e]??0)+1;}else add(s,t.bubbles);
    for(const c of t.calls??[])if(c.role==='replier'&&c.inputTokens){writerCalls++;inTok+=c.inputTokens;outTok+=c.outputTokens;if(c.ms)ms.push(c.ms);}
  }
  const judgePath=resolve(root,r.dir,'judge.json'),judge=existsSync(judgePath)?JSON.parse(readFileSync(judgePath,'utf8')):{};
  const keys=['answered','human','voice','consistent','fresh'] as const,ids=Object.keys(judge).filter(id=>judge[id].turns?.length);
  const j=Object.fromEntries(keys.map(k=>[k,ids.length?(ids.reduce((n,id)=>n+judge[id].avg[k],0)/ids.length).toFixed(2):'–']));
  ms.sort((a,b)=>a-b);
  const costPerReply=s.replies?((inTok*r.pin+outTok*r.pout)/1e6/s.replies):0;
  rows.push([r.label,`${s.replies}/${s.replies+s.noReply}`,String(s.noReply),String(s.stubs),pct(s.rn,s.replies),String(s.q3),avg(s.words,s.replies),pct(s.lower,s.replies),pct(s.ellipsis,s.replies),avg(s.questions,s.replies,2),avg(s.bubbles,s.replies,2),
    ms.length?String(ms[Math.floor(ms.length/2)]):'–',`$${costPerReply.toFixed(5)}`,j.human,j.answered,j.consistent,j.fresh,j.voice,Object.entries(errors).map(([e,n])=>`${n}× ${e}`).join('; ')||'–']);
}
rows.push(['Substy (reference)',`${substy.replies}`,'–',String(substy.stubs),pct(substy.rn,substy.replies),String(substy.q3),avg(substy.words,substy.replies),pct(substy.lower,substy.replies),pct(substy.ellipsis,substy.replies),avg(substy.questions,substy.replies,2),avg(substy.bubbles,substy.replies,2),'–','–','see judge-benchmark','','','','','–']);
const head=['writer','replied','no reply','stubs','"rn"','>2 questions','words/reply','lowercase','"..."','questions/reply','bubbles/reply','median writer ms','writer $/reply','judge human','answered','consistent','fresh','voice','no-reply causes'];
const table=[`| ${head.join(' | ')} |`,`|${head.map(()=>'---').join('|')}|`,...rows.map(r=>`| ${r.join(' | ')} |`)].join('\n');
const out=opt('out');if(out)writeFileSync(resolve(root,out),`# Writer bake-off\n\nSame benchmark fan lines (s11–s19), same Brain (Qwen3-30B), same guards and settings; only the writer model differs.\n\n${table}\n`);
process.stdout.write(table+'\n');
