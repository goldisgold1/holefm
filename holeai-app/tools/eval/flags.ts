// The owner's 👍 / 🚩 on her replies (Playground and real fans; server/qa-feedback.ts), for the fix loop: grouped by what is wrong
// and where in the funnel, then each flag with what was behind it (his turn, the Brain's read, the Director's move, the policy's
// last reasons) and the chat before it. A flag on a real fan's reply is the owner's OK to read that chat; likes are listed as
// counts only. $0.
//   npx tsx tools/eval/flags.ts [--from <workspace.sqlite>] [--since <hours>] [--all (include ones already handled)]
import {resolve} from 'node:path';
import {Store} from '../../server/store.ts';
import type {QaFeedback} from '../../shared/types.ts';

const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const st=new Store(resolve(opt('from')??'output/qa-voice-20261011/workspace.sqlite'));
const since=opt('since')?Date.now()-Number(opt('since'))*3600_000:0;
const all=st.all<QaFeedback>('qa_feedback').filter(f=>f.at>=since).sort((a,b)=>a.at-b.at);st.close();
const flags=all.filter(f=>f.kind==='flag'),likes=all.filter(f=>f.kind==='like');
const count=(xs:string[])=>Object.entries(xs.reduce<Record<string,number>>((m,x)=>(m[x]=(m[x]??0)+1,m),{})).sort((a,b)=>b[1]-a[1]).map(([k,n])=>`${k} ×${n}`).join(', ');
console.log(`${flags.length} flags, ${likes.length} likes${since?` in the last ${opt('since')}h`:''}.`);
if(flags.length){
  console.log(`What: ${count(flags.flatMap(f=>f.tags.length?f.tags:['(note only)']))}`);
  console.log(`Where: ${count(flags.map(f=>f.snapshot.stage??'?'))}`);
  console.log(`Move: ${count(flags.map(f=>f.snapshot.move??'(none)'))}`);
}
if(likes.length)console.log(`Liked at: ${count(likes.map(f=>f.snapshot.stage??'?'))}`);
for(const [k,f] of flags.entries()){
  const s=f.snapshot;
  console.log(`\n── 🚩 ${k+1} · ${new Date(f.at).toISOString().slice(5,16)} · ${f.source??'playground'} · turn ${s.turn} · ${s.stage}${s.beat?`/${s.beat}`:''} · move ${s.move??'-'}${s.offer?` · sent $${s.offer.price} ${s.offer.origin??''}`:''}`);
  console.log(`   tags: ${f.tags.join(', ')||'-'}${f.note?` · note: ${f.note}`:''}`);
  if(f.better)console.log(`   owner would send: ${f.better}`);
  if(s.brain)console.log(`   brain: ${s.brain.intent} heat ${s.brain.heat} ${s.brain.engagement??''} ${s.brain.mood??''} interest ${s.brain.offerInterest??''}`);
  console.log(`   why: ${s.reasons.slice(-3).join(' | ').slice(0,500)}`);
  for(const m of s.chat.slice(-8))console.log(`   ${m.role==='fan'?'him':'her'}: ${m.text.slice(0,160)}`);
  console.log(`   >>> flagged reply: ${s.bubbles.join(' / ')}`);
}
