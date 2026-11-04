// Voice fill (owner 2026-10-12: "scan my chat again and properly add Scarlett voice lines now"): her thin Voice line moments get
// her own best lines from her real chats (the playbook built from them: funnel step labels, what worked, Substy turns left out).
// Candidates per moment come from the step (opener → greeting, haggle → negotiate, payoff → after_buy…) or, for chat turns,
// from what she answered (server/learn.ts momentOf); the same filters as "Learn from her chats" (no links, handles, prices,
// "free", nothing too long), never a line she already has. A cheap judge picks the best few per moment: natural, clearly that
// moment, makes sense on its own, no names. Her existing lines are never changed. Lines are never printed, only counts.
//   npx tsx tools/eval/voice-fill.ts --creator <id> [--from <workspace.sqlite>] [--target 4] [--cap 0.10] [--apply]
import {resolve} from 'node:path';
import {Store} from '../../server/store.ts';
import {UNUSABLE,momentOf} from '../../server/learn.ts';
import {classifyLine} from '../../server/voice.ts';
import {VOICE_MOMENTS,type Creator,type VoiceCategory} from '../../shared/types.ts';
import {voiceCounts} from '../../server/voice.ts';
import {chat,evalKey} from './openrouter.ts';
import {JUDGE} from './judge.ts';

interface Example {step:string;heat?:number;herHeat?:number;fan:string[];her:string[];worked?:number}
const STEP_MOMENT:Partial<Record<string,VoiceCategory>>={opener:'greeting',reengage:'welcome_back',haggle:'negotiate',payoff:'after_buy',drop:'drop',nudge:'nudge',aftercare:'goodnight',tease:'flirty'};

/** What she answered, by his message; a snippet the offline Brain cannot read is sorted by her own words. */
const safeMoment=(text:string,fan:string):VoiceCategory=>{try{return fan.trim()?momentOf(text,fan):classifyLine(text);}catch{return classifyLine(text);}};
export function candidatesFor(examples:Example[],existing:string[]):Map<VoiceCategory,{text:string;score:number;fan:string}[]> {
  const have=new Set(existing.map(l=>l.trim().toLowerCase())),seen=new Set<string>(),out=new Map<VoiceCategory,{text:string;score:number;fan:string}[]>();
  for(const e of examples){
    if(e.her.length!==1)continue;
    const text=e.her[0].replace(/\s+/g,' ').trim(),key=text.toLowerCase(),fan=e.fan.join(' / ').slice(0,300);
    if(text.length<2||text.length>160||text.split(' ').length>28||UNUSABLE.test(text)||have.has(key)||seen.has(key))continue;
    const moment:VoiceCategory=STEP_MOMENT[e.step]??(e.step==='heated'?((e.herHeat??e.heat??2)>=3?'explicit':'heated'):safeMoment(text,fan));
    let score=e.worked??0.5;
    if(text.length<=70)score+=0.2;if(text===text.toLowerCase())score+=0.1;if(/\?\s*\S{0,4}$/.test(text))score+=0.1;if(/\b(?:dear|sir|kindly|regards)\b/i.test(text))score-=1;
    seen.add(key);(out.get(moment)??out.set(moment,[]).get(moment)!).push({text,score,fan});
  }
  for(const list of out.values())list.sort((a,b)=>b.score-a.score);
  return out;
}

const PICK={type:'object',properties:{picks:{type:'array',items:{type:'integer'}}},required:['picks'],additionalProperties:false};
async function judge(key:string,moment:VoiceCategory,list:{text:string;fan:string}[],k:number):Promise<{picks:number[];cost:number}> {
  const m=VOICE_MOMENTS[moment];
  const sys=['You pick voice lines for a creator\'s chatbot. Every line below is something she really sent in her chats.',
    `Pick at most ${k} lines that are best for this moment: "${m.label}" (${m.hint}; he might say: ${m.fan.join(' | ')||'nothing, she starts'}).`,
    'A good pick sounds natural and like her, clearly fits this moment, makes sense on its own without the chat around it, and has no names of people, no prices, no links.',
    'Pick fewer, or none, if they do not fit. Reply with JSON {"picks":[numbers]} only, best first.'].join(' ');
  const user=list.map((c,i)=>`${i+1}. ${c.text}${c.fan?`   (he had said: ${c.fan.slice(0,140)})`:''}`).join('\n');
  const r=await chat(key,JUDGE.model,[{role:'system',content:sys},{role:'user',content:user}],{providers:JUDGE.providers,maxTokens:120,temperature:0,json:PICK});
  let picks:number[]=[];try{picks=(JSON.parse(r.text).picks as number[]).map(n=>n-1).filter(n=>Number.isInteger(n)&&n>=0&&n<list.length);}catch{/* a reply that is not JSON picks nothing */}
  return {picks:[...new Set(picks)].slice(0,k),cost:r.cost};
}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const id=opt('creator');if(!id)throw new Error('Pass --creator <id>');
  const target=Number(opt('target')??4),cap=Number(opt('cap')??0.1),apply=args.includes('--apply');
  const store=new Store(resolve(opt('from')??'output/qa-voice-20261011/workspace.sqlite'));
  try{
    const c=store.get<Creator>('creator',id);if(!c)throw new Error(`No creator ${id}`);
    const pb=store.get<any>('playbook',id),examples:Example[]=pb?.examples??pb??[];
    const lines=c.config.voiceExamples??[],cats={...(c.config.voiceCategories??{})} as Record<string,VoiceCategory>,before=voiceCounts(cats);
    const pool=candidatesFor(examples,lines),key=evalKey(resolve(import.meta.dirname,'..','..'));
    let cost=0;const added:{text:string;moment:VoiceCategory}[]=[];
    console.log(`Voice fill: ${c.name}, ${lines.length} lines now, ${examples.length} playbook moments; target ${target} per moment${apply?'':' (dry run)'}.`);
    for(const moment of Object.keys(VOICE_MOMENTS) as VoiceCategory[]){
      const need=target-(before[moment]??0),list=(pool.get(moment)??[]).slice(0,10);
      if(need<=0){console.log(`  ${moment.padEnd(14)} ${before[moment]} ✓`);continue;}
      if(!list.length){console.log(`  ${moment.padEnd(14)} ${before[moment]} → no candidates in her chats`);continue;}
      if(cost>=cap){console.log(`  ${moment.padEnd(14)} skipped: cap $${cap} reached`);continue;}
      const r=await judge(key,moment,list,need);cost+=r.cost;
      for(const i of r.picks)added.push({text:list[i].text,moment});
      console.log(`  ${moment.padEnd(14)} ${before[moment]} → ${(before[moment]??0)+r.picks.length}  (${list.length} candidates, judge picked ${r.picks.length})`);
    }
    console.log(`\n${added.length} lines picked, judge cost $${cost.toFixed(4)}.`);
    if(apply&&added.length){
      const fresh=store.get<Creator>('creator',id)!;
      fresh.config={...fresh.config,voiceExamples:[...(fresh.config.voiceExamples??[]),...added.map(a=>a.text)],voiceCategories:{...(fresh.config.voiceCategories??{}),...Object.fromEntries(added.map(a=>[a.text,a.moment]))}};
      fresh.revision=(fresh.revision??0)+1;store.put('creator',id,fresh,id);store.audit('voice_fill',{added:added.length},id);
      console.log(`Applied: ${fresh.config.voiceExamples!.length} lines now.`);
    }
  }finally{store.close();}
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
