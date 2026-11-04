// Fine-tune dataset for the writer (owner 2026-10-12: "implement"; rented GPU under the owner's control, upload approved once it
// is set up). Her imported chats from the workspace (already anonymized at import: names → {name}/{her}, links and contacts →
// [link]), only the training part of each chat (the first 70%: the held-out 30% stays out so the blind test stays fair), her own
// replies only as targets (Substy and mass messages are never targets and are left out of the context), each with the chat
// before it and its funnel step and heat (server/playbook.ts labels) so the model learns how she texts at each moment.
// Writes JSONL (chat format) to output/finetune/ and prints counts only, never text.
//   npx tsx tools/train/build-dataset.ts [--from <workspace.sqlite>] [--context 12] [--val 0.05]
import {mkdirSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {Store} from '../../server/store.ts';
import {labelSteps} from '../../server/playbook.ts';
import {TRAIN_SHARE} from '../../server/moves.ts';
import {fixtureHeat} from '../../server/brain.ts';
import type {ChatTurn,ImportedChat} from '../../server/chats.ts';

const root=resolve(import.meta.dirname??'.','..','..');
/** Her bubbles as one message: one bubble per line (the writer splits them back). PPV markers become a short note. */
const herText=(t:ChatTurn)=>t.bubbles.map(b=>b.replace(/^\[PPV \$\d+(?:\.\d+)?\]\s*/,'').trim()).filter(Boolean).join('\n');
const hisText=(t:ChatTurn)=>t.bubbles.join('\n').trim();
const ppvNote=(t:ChatTurn)=>{const p=t.sell?.find(z=>z.ppv)?.ppv;return p?` [she attached a locked $${p.price} PPV]`:'';};

export interface Example {messages:{role:'system'|'user'|'assistant';content:string}[];meta:{source:string;step?:string;heat:number}}
/** One chat's examples: every reply of hers in its training part, with up to `context` turns before it. */
export function examplesOf(chat:ImportedChat,context=12):Example[] {
  const turns=chat.turns.filter(t=>!t.bot),end=Math.floor(turns.length*TRAIN_SHARE),labels=labelSteps({...chat,turns});
  const out:Example[]=[];
  for(let k=1;k<end;k++){
    const t=turns[k];if(t.who!=='her')continue;
    const target=herText(t);if(!target||target.length<2)continue;
    // The chat before it: his messages as the user, hers as the assistant; consecutive turns of one side are merged.
    const before=turns.slice(Math.max(0,k-context),k);if(!before.some(x=>x.who==='him'))continue;
    const msgs:Example['messages']=[];
    for(const x of before){const role=x.who==='him'?'user':'assistant',content=x.who==='him'?hisText(x):herText(x)+ppvNote(x);if(!content)continue;
      const last=msgs.at(-1);if(last&&last.role===role)last.content+=`\n${content}`;else msgs.push({role,content});}
    if(msgs[0]?.role==='assistant')msgs.shift();if(!msgs.length||msgs.at(-1)!.role!=='user')continue;
    const label=labels.get(k),heat=fixtureHeat(hisText([...before].reverse().find(x=>x.who==='him')!).toLowerCase());
    const step=label?.step,ppv=t.sell?.find(z=>z.ppv)?.ppv;
    const system=`You are {her}, a creator texting a fan on your page. Text exactly like yourself: short bubbles, one per line.${step?` Moment: ${step}.`:''} His heat: ${heat}.${ppv?` This message comes with a locked $${ppv.price} PPV you are sending him.`:''}`;
    out.push({messages:[{role:'system',content:system},...msgs,{role:'assistant',content:target}],meta:{source:chat.source,step,heat}});
  }
  return out;
}

async function main(){
  const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
  const from=resolve(opt('from')??'output/qa-voice-20261011/workspace.sqlite'),context=Number(opt('context')??12),valShare=Number(opt('val')??0.05);
  const st=new Store(from),chats=st.all<ImportedChat>('chat_import');st.close();
  const all=chats.flatMap(c=>examplesOf(c,context));
  // A small validation slice from the training part (whole chats, so nothing leaks between them); the held-out 30% is never here.
  // Whole small chats until about valShare of the examples (never the big ones: they would eat the training set).
  const sizes=chats.map(c=>({c,n:examplesOf(c,context).length})).filter(x=>x.n>0).sort((x,y)=>x.n-y.n),want=Math.round(all.length*valShare),valChats=new Set<string>();
  let got=0;for(const [i,x] of sizes.entries()){if(got>=want)break;if(i%3===1){valChats.add(x.c.id);got+=x.n;}}
  const train:Example[]=[],val:Example[]=[];
  for(const c of chats)for(const e of examplesOf(c,context))(valChats.has(c.id)?val:train).push(e);
  const dir=resolve(root,'output','finetune');mkdirSync(dir,{recursive:true});
  const line=(e:Example)=>JSON.stringify({messages:e.messages});
  writeFileSync(resolve(dir,'train.jsonl'),train.map(line).join('\n')+'\n');writeFileSync(resolve(dir,'val.jsonl'),val.map(line).join('\n')+'\n');
  const by=(xs:Example[],k:(e:Example)=>string)=>Object.fromEntries([...xs.reduce((m,e)=>m.set(k(e),(m.get(k(e))??0)+1),new Map<string,number>())].sort((a,b)=>b[1]-a[1]));
  const chars=all.reduce((n,e)=>n+e.messages.reduce((a,m)=>a+m.content.length,0),0);
  console.log(`Fine-tune dataset from ${chats.length} chats (training part only): ${train.length} train, ${val.length} validation examples; about ${Math.round(chars/4/1000)}k tokens.`);
  console.log('By source:',JSON.stringify(by(all,e=>e.meta.source)),'\nBy step:',JSON.stringify(by(all,e=>e.meta.step??'unlabeled')));
  console.log(`Written: ${resolve(dir,'train.jsonl')} and val.jsonl (stays on this PC until the GPU is set up).`);
}
if(process.argv[1]&&resolve(process.argv[1])===resolve(import.meta.filename))await main();
