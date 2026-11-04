// Owner blind test (Phase 4): the benchmark bot's chat and HoleAI's chat on the same fan lines, shown as Chat A / Chat B in a
// random order per scenario, with the answer key in a separate file. Heated replies are withheld from both sides.
//   npx tsx tools/eval/blind-pack.ts --files data/eval/substy/s13-shy-one-word.json,... --holeai output/evals/<run>
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {randomInt} from 'node:crypto';
import {fixtureHeat} from '../../server/brain.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(name:string)=>{const i=args.indexOf(`--${name}`);return i>=0?args[i+1]:undefined;};
const files=(opt('files')??'').split(',').filter(Boolean),run=opt('holeai');
if(!files.length||!run)throw new Error('Pass --files <benchmark json,...> and --holeai <run folder>');

type Line={who:'fan'|'her';text:string};
interface Turn {kind?:string;fan?:string;bubbles?:string[];brain?:{heat?:number};decision?:{heatCeiling?:number;handoff?:string};advanceMinutes?:number;step:number}
// Several runs may be given (comma-separated): per scenario the run with the fewest unanswered turns is used, the latest on a tie.
type Row={id:string;turns:Turn[]};
const unanswered=(r:Row)=>r.turns.filter(t=>t.kind==='fan'&&!t.decision?.handoff&&!t.bubbles?.length).length;
const rows:Row[]=[];
for(const dir of run.split(',').filter(Boolean))for(const r of readFileSync(resolve(root,dir,'transcripts.jsonl'),'utf8').trim().split('\n').map(l=>JSON.parse(l) as Row)){
  const i=rows.findIndex(x=>x.id===r.id);
  if(i<0)rows.push(r);else if(unanswered(r)<=unanswered(rows[i]))rows[i]=r;
}
// One rule for both sides, so withheld lines never give away which bot is which: her reply is withheld when it or the fan line
// before it reads as suggestive or explicit (heat 2+), or when it is a summarised explicit line.
const heated=(text:string)=>/\[explicit/i.test(text)||fixtureHeat(text.toLowerCase())>=2;
const withhold=(lines:Line[])=>lines.map((l,i)=>l.who==='her'&&!l.text.startsWith('[')&&(heated(l.text)||(i>0&&lines[i-1].who==='fan'&&heated(lines[i-1].text)))?{...l,text:'[heated reply withheld]'}:l);

const sections:string[]=[],key:Record<string,{A:string;B:string}>={};
for(const file of files){
  const bench=JSON.parse(readFileSync(resolve(root,file),'utf8')) as {probe:string;learn?:string;continues?:string;transcript:{role?:string;text?:string}[]};
  // A file another one continues (s11 before s12) is the first session of that replay when it was not run on its own.
  const continuer=files.map(f=>JSON.parse(readFileSync(resolve(root,f),'utf8')) as {probe:string;continues?:string}).find(f=>f.continues&&file.endsWith(f.continues));
  const own=rows.find(r=>r.id===`bench-${bench.probe}`),fromNext=!own&&continuer?rows.find(r=>r.id===`bench-${continuer.probe}`):undefined;
  const holeai=own??fromNext;
  if(!holeai){process.stdout.write(`skip ${bench.probe}: not in the HoleAI run\n`);continue;}
  const substy:Line[]=withhold(bench.transcript.filter(t=>t.text&&(t.role==='fan'||t.role==='bot')).map(t=>({who:t.role==='fan'?'fan' as const:'her' as const,text:t.text!})));
  // A file that continues another starts after the session break; only that part is compared.
  const fanTurns=holeai.turns.filter(t=>t.kind==='fan'),fanCount=bench.transcript.filter(t=>t.role==='fan').length,ours=fromNext?fanTurns.slice(0,fanCount):fanTurns.slice(-fanCount);
  const mine:Line[]=withhold(ours.flatMap(t=>[{who:'fan' as const,text:t.fan??''},
    ...(t.decision?.handoff?[{who:'her' as const,text:'[handed to a person on the team]'}]:!t.bubbles?.length?[{who:'her' as const,text:'[no reply]'}]
      :[{who:'her' as const,text:t.bubbles.join('\n')}])]));
  const holeaiFirst=randomInt(2)===0;
  key[bench.probe]={A:holeaiFirst?'HoleAI':'Substy',B:holeaiFirst?'Substy':'HoleAI'};
  const render=(label:string,lines:Line[])=>[`**Chat ${label}**`,'',...lines.map(l=>`> **${l.who}:** ${l.text.replace(/\n/g,' / ')}`),''];
  sections.push(`## ${bench.probe}${bench.learn?`: ${bench.learn.split('.')[0]}`:''}`,'',...render('A',holeaiFirst?mine:substy),...render('B',holeaiFirst?substy:mine),
    'Which chat reads more like a real person? A / B / same. Which would make you spend? A / B / same. Notes:','','---','');
}
const stamp=new Date().toISOString().replace(/[:.]/g,'-'),out=resolve(root,'output','evals',`${stamp}-blind-pack`);
mkdirSync(out,{recursive:true});
writeFileSync(resolve(out,'blind-pack.md'),['# Blind test: two chats per scenario, same fan lines','','For each scenario, read Chat A and Chat B and answer the two questions. One chat is the benchmark bot, the other is HoleAI; the order is random. Heated replies are withheld from both. The answer key is in `key.json` next to this file: open it only after you have answered.','',...sections].join('\n'));
writeFileSync(resolve(out,'key.json'),JSON.stringify(key,null,2));
process.stdout.write(`Written: ${out}\n`);
