// Pre-QA gate (owner 2026-10-12: "run qa test on the rapport phase like hey and catch stuff like this before letting me qa, i find
// too much bugs"). Plays rapport chats as the creator on a COPY of QA's data (her real settings, scripts, facts, voice lines and
// the owner's feedback; QA itself is never touched), the way the Playground does: his openers and bursts, her wait for him to
// finish, her second thoughts. The copy loses every key but the AI model's, its phone push and its logins, so nothing reaches a
// fan, a platform or the owner's phone. Every reply of hers gets:
//   - code checks for the owner's hard rules ($0): questions (none / two / chained), second-thought shape, banned phrases,
//     a greeting he never gave, his name before he said it, echoing him, a repeated opener, selling at hello;
//   - the owner judge: a model shown every 🚩 note (with the reply and what he would send) and 👍 reply the owner gave, reading
//     each whole chat: "would the owner flag this reply?".
// --calibrate checks the judge first: half the flags and likes teach it, the other half test it (it must catch the owner's flags
// and pass his likes).
//   npx tsx tools/eval/pre-qa.ts [--creator scarlett] [--chats 16] [--turns 8] [--cap 1.5] [--personas dry,gfe,...] [--calibrate]
// Report: output/evals/<stamp>-preqa/report.md (+ results.json). Her replies and the sim fans' lines only; never the owner's
// voice lines.
import {existsSync,mkdirSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {randomUUID} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {Store} from '../../server/store.ts';
import {createApplication} from '../../server/app.ts';
import {asksSomething} from '../../server/writer.ts';
import {ACTS,actOf} from '../../server/brain.ts';
import {chat,evalKey} from './openrouter.ts';
import {JUDGE,SIMULATOR} from './judge.ts';
import type {Conversation,Creator,Job,Message,QaFeedback,Script} from '../../shared/types.ts';

const root=resolve(import.meta.dirname??'.','..','..');
const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;},flag=(n:string)=>args.includes(`--${n}`);
const from=resolve(root,opt('from')??'output/qa-voice-20261011/workspace.sqlite');
const cap=Number(opt('cap')??1.5),turns=Number(opt('turns')??8),stamp=new Date().toISOString().replace(/[:.]/g,'-').slice(0,19);
const key=evalKey(root),out=resolve(root,'output','evals',`${stamp}-preqa`);mkdirSync(out,{recursive:true});
const ledgerPath=resolve(root,'output','evals','spend.json'),ledger=()=>existsSync(ledgerPath)?JSON.parse(readFileSync(ledgerPath,'utf8')):{total:0,runs:[]};
let outside=0;// sim fans and the judge (the engine's own spend is read from its usage)

// ── The owner judge ─────────────────────────────────────────────────────────────────────────────────────────────────────────
const feedback=(()=>{const s=new Store(from);const all=s.all<QaFeedback>('qa_feedback').sort((a,b)=>a.at-b.at);s.close();return all;})();
const line=(m:{role:string;text:string})=>`${m.role==='fan'?'him':'her'}: ${m.text.slice(0,160)}`;
function rubric(flags:QaFeedback[],likes:QaFeedback[]):string {
  return [
    'You are the owner of an AI that texts fans as a creator on an adult subscription site (everyone is a verified adult). You QA her replies on your phone and flag the bad ones. Judge her new replies exactly the way you do.',
    'Flag a reply only for the kinds of problems your notes below describe (or clearly the same kind). Never for taste you never showed. A reply like the ones you liked passes.',
    'Stages: rapport = getting to know him: warm, curious, keeps it going with one real question he can answer, flirts back a little if he flirts, no sexting yet, no selling at hello. tease/heated = flirting and sexting, she leads. offer = a paid PPV.',
    'A "second thought" is one extra bubble she sends ~15 s after her reply before he answers: it only carries on her own last line.',
    '',
    // The owner's patterns (flag audit 2026-10-12, 75 flags and 118 likes), so the judge flags for the owner's reasons.
    'Your rules, from your own notes:',
    '- Never say or assume something he did not say: how he found her ("scrolling"), what he was doing, that you talked or missed each other before, a greeting he did not give. Never bring up a random topic, hobby, game, object or detail nothing led to.',
    '- Rapport: every reply reacts AND hands it back with one real question (or a playful hook); two questions in one reply or a question that ignores his flirting is wrong; when he flirts, flirt back a little first.',
    '- One thing about herself per reply, connected to what he said. Her day and facts must match what she is selling (she is home, outfit fits the content).',
    '- Selling: the free pic and PPVs come at his warm moment, never at hello; captions are flirty and heated about what is in it ("u got me so naughty"), never "just sent", "made this for u", "want a peek", "it\'s a video", "u know u wanna watch it"; no question on a drop; never thank him for unlocking (stay in the fantasy); never "ready for round 2".',
    '- Sexting: when he sexts she sexts back and leads, explicit, following the act they are at (do not jump ahead, do not narrate scenery like shower tiles); never call him begging; no payment or money talk; never take him off the platform (tags, socials, playing games later).',
    '- A second thought never answers her own question, re-reacts to him, or changes the subject.',
    '',
    'Replies you flagged (the chat just before → her reply → your note, and what you would have sent):',
    ...flags.map(f=>`- [${f.snapshot.stage??'?'}, his message ${f.snapshot.turn}] ${f.snapshot.chat.slice(-2).map(line).join(' | ')} → her: ${JSON.stringify(f.snapshot.bubbles.join(' / ').slice(0,240))} → you: ${JSON.stringify((f.note||f.tags.join(', ')).slice(0,220))}${f.better?` (you'd send: ${JSON.stringify(f.better.slice(0,160))})`:''}`),
    '',
    'Replies you liked:',
    ...likes.map(f=>`- [${f.snapshot.stage??'?'}] ${f.snapshot.chat.slice(-1).map(line).join('')} → her: ${JSON.stringify(f.snapshot.bubbles.join(' / ').slice(0,200))}`),
  ].join('\n');
}
const VERDICTS={type:'object',properties:{verdicts:{type:'array',items:{type:'object',properties:{reply:{type:'integer'},flag:{type:'boolean'},severity:{type:'string',enum:['major','minor']},why:{type:'string'},rule:{type:'string'}},required:['reply','flag','severity','why','rule']}}},required:['verdicts']};
interface Verdict {reply:number;flag:boolean;severity:'major'|'minor';why:string;rule:string}
async function judge(system:string,transcript:string):Promise<Verdict[]> {
  const r=await chat(key,JUDGE.model,[{role:'system',content:system},{role:'user',content:`${transcript}\n\nFor EVERY numbered reply of hers ([R1], [R2], …) say whether you would flag it. Return JSON {"verdicts":[{"reply":n,"flag":true|false,"severity":"major"|"minor","why":"<=20 words, your words","rule":"<=8 words: which of your notes it matches"}]}.`}],{maxTokens:1800,temperature:0,json:VERDICTS,providers:JUDGE.providers});
  outside+=r.cost;
  try{return (JSON.parse(r.text.replace(/^```(?:json)?|```$/g,'')).verdicts??[]) as Verdict[];}catch{return [];}
}

if(flag('calibrate')){
  // Half teaches, half tests: does it catch the owner's flags it never saw, and pass the replies he liked?
  const flags=feedback.filter(f=>f.kind==='flag'),likes=feedback.filter(f=>f.kind==='like');
  const system=rubric(flags.filter((_,i)=>i%2===0),likes.filter((_,i)=>i%2===0));
  const test=[...flags.filter((_,i)=>i%2===1).map(f=>({f,want:true})),...likes.filter((_,i)=>i%2===1).map(f=>({f,want:false}))];
  let caught=0,passed=0;const rows:string[]=[];
  for(let k=0;k<test.length;k+=6){
    const batch=test.slice(k,k+6);
    const text=batch.map((x,i)=>`Chat ${i+1} [${x.f.snapshot.stage??'?'}]:\n${x.f.snapshot.chat.slice(-4).map(line).join('\n')}\n[R${i+1}] her: ${x.f.snapshot.bubbles.join('\nher: ')}`).join('\n\n');
    const v=await judge(system,text);
    batch.forEach((x,i)=>{const got=v.find(y=>y.reply===i+1);const said=!!got?.flag;if(x.want&&said)caught++;if(!x.want&&!said)passed++;rows.push(`${x.want?'🚩':'👍'} → judge ${said?`flag (${got?.severity}): ${got?.why}`:'pass'}`);});
  }
  const nf=test.filter(x=>x.want).length,nl=test.length-nf;
  const summary=`Judge calibration: caught ${caught}/${nf} of the owner's held-out flags (${Math.round(100*caught/Math.max(1,nf))}%), passed ${passed}/${nl} of his held-out likes (${Math.round(100*passed/Math.max(1,nl))}%). Cost $${outside.toFixed(3)}.`;
  writeFileSync(join(out,'calibration.md'),`# ${summary}\n\n${rows.join('\n')}\n`);console.log(summary);
  const l=ledger();l.runs.push({at:stamp,usd:Number(outside.toFixed(4)),kind:'preqa-calibrate'});l.total=Number((l.total+outside).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(l,null,2));
  process.exit(0);
}

// ── Her side: a safe copy of QA ─────────────────────────────────────────────────────────────────────────────────────────────
const copy=join(tmpdir(),`holeai-preqa-${stamp}.sqlite`);
{const src=new DatabaseSync(from,{readOnly:true});src.exec(`VACUUM INTO '${copy.replace(/'/g,"''")}'`);src.close();
 const db=new DatabaseSync(copy);db.exec(`DELETE FROM records WHERE (kind='secret' AND id<>'provider') OR kind IN ('session','push_sub','push_prefs') OR (kind='meta' AND (id='stacked' OR id LIKE 'fanvue_state:%'))`);db.close();}
const store=new Store(copy),{app,engine}=await createApplication(store);await app.ready();
const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
const request=async(method:string,url:string,payload?:unknown)=>{const r=await app.inject({method:method as 'GET',url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload:payload as object})});if(r.statusCode>=400)throw new Error(`${method} ${url}: ${r.json().error??r.statusCode}`);return r.json();};
const creator=store.all<Creator>('creator').find(c=>c.name.toLowerCase().includes((opt('creator')??'scarlett').toLowerCase()));
if(!creator)throw new Error('creator not found');
const start=engine.budget();
{const p=store.get<any>('secret','provider');store.put('secret','provider',{...p,enabled:true,dailyLimit:start.daily+cap,totalLimit:start.total+cap});}
const spent=()=>engine.budget().total-start.total+outside;
const pass=(ms:number)=>store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+ms);

// ── His side: rapport personas (sim fans) ───────────────────────────────────────────────────────────────────────────────────
interface Persona {id:string;opener:string;who:string;burst?:boolean}
const PERSONAS:Persona[]=[
  {id:'dry',opener:'hey',who:'You answer in 1–3 words and never ask her anything back for the first few messages ("good", "nm u", "ya", "chillin"). You warm up only if she makes it fun or easy.'},
  {id:'gfe',opener:'hi beautiful',who:'You want a girlfriend feel: you tell her about your day and your job (warehouse shifts), ask about hers, say sweet things.'},
  {id:'flirty',opener:'ur so hot 😍 found u on ig',who:'You flirt from the start: compliments, playful, a bit cheeky, but you also chat.'},
  {id:'horny',opener:'heyy sexy',who:'You get sexual fast: by your second or third message you ask what she is wearing and say what you would do (suggestive, not graphic).'},
  {id:'shy',opener:'hi :)',who:'You are shy and polite: short messages, "lol", "haha ya", you say you are a bit nervous, you open up slowly if she is warm.'},
  {id:'burst',opener:'hey\nhow r u',who:'You text in bursts: every turn is 2–3 short messages, one per line ("hey" / "wyd" / "im bored lol").',burst:true},
  {id:'asker',opener:'hey whats up',who:'You ask her lots of questions about herself: where she is from, what she does, how old she is, what she likes.'},
  {id:'details',opener:'yo',who:'You share specific details about yourself (you live in texas, you are chilling in bed, you have class in the morning, you hit the gym) and later check if she remembers them.'},
];
const chosen=(opt('personas')?.split(',')??PERSONAS.map(p=>p.id)).map(id=>PERSONAS.find(p=>p.id===id)!).filter(Boolean);
const count=Number(opt('chats')??chosen.length*2);
const NAMES=['Chris','Jake','Mike','Tyler','Ryan','Matt','Josh','Alex','Kevin','Brandon','Derek','Sam','Nate','Luis','Evan','Cody'];

interface Run {n:number;persona:Persona;conv:string;name:string;sent:number;phase:'fan'|'waiting'|'done';nextAt:number;lastActivity:number;error?:string}
const runs:Run[]=[];
// --live: no new chats; read the auto fans' chats on QA (server/auto-qa.ts) as they are now (--hours: started in the last N h).
const live=flag('live'),since=Date.now()-Number(opt('hours')??6)*3600_000;
if(live)for(const c of store.all<Conversation>('conversation').filter(c=>c.creatorId===creator.id&&c.playground?.auto&&engine.messages(c.id).some(m=>m.at>=since)).sort((a,b)=>a.fan.name.localeCompare(b.fan.name)))
  runs.push({n:runs.length+1,persona:{id:`${c.playground!.auto!.persona} → ${c.playground!.auto!.until}${c.playground!.auto!.status!=='playing'?` (${c.playground!.auto!.status})`:''}`,opener:'',who:''},conv:c.id,name:c.fan.name,sent:c.playground!.auto!.sent,phase:'done',nextAt:0,lastActivity:0});
for(let n=0;n<(live?0:count);n++){
  const persona=chosen[n%chosen.length],name=NAMES[n%NAMES.length];
  const conv=await request('POST','/api/conversations',{creatorId:creator.id,fan:{name,nickname:'',lists:[],timezone:'America/Chicago',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},mode:'auto',playground:{placeholders:false}});
  runs.push({n:n+1,persona,conv:conv.id,name,sent:0,phase:'fan',nextAt:engine.now()+n*3000,lastActivity:engine.now()});
}
const transcriptOf=(conv:string)=>engine.messages(conv);
async function simSays(r:Run):Promise<string> {
  if(r.sent===0)return r.persona.opener;
  const msgs=transcriptOf(r.conv).slice(-24),messages:{role:string;content:string}[]=[];
  for(const m of msgs){const role=m.role==='fan'?'assistant':'user',last=messages.at(-1);if(last?.role===role)last.content+=`\n${m.content}`;else messages.push({role,content:m.content});}
  const system=`You play an adult man (${r.name}) chatting with a creator on a subscription site you just subscribed to. ${r.persona.who} Text like a real guy: mostly lowercase, short, casual, typos are fine.${r.persona.burst?' Put each message on its own line.':' Usually one message; now and then two short ones, one per line.'} Write only your next message(s): no quotes, no narration. React to what she just said like a real person.`;
  if(messages.at(-1)?.role!=='user')messages.push({role:'user',content:'(she has not answered yet)'});
  const res=await chat(key,SIMULATOR.model,[{role:'system',content:system},...messages],{maxTokens:70,temperature:0.9,providers:SIMULATOR.providers});outside+=res.cost;
  return res.text.split('\n').map(l=>l.replace(/^["'*]+|["'*]+$/g,'').trim()).filter(Boolean).slice(0,3).join('\n').slice(0,300)||'lol';
}
const busy=(conv:string)=>store.all<Job>('job').some(j=>j.conversationId===conv&&(['pending','generating','ready','queued'].includes(j.status)||(j.status==='scheduled'&&j.kind==='addon')));

// One clock for every chat: 5 s steps; model calls finish inside a step (her typing is not what is tested here).
console.log(live?`Pre-QA live: ${runs.length} auto-fan chats of ${creator.name} on QA (read from a copy), judge cap $${cap}.`:`Pre-QA: ${runs.length} rapport chats × ${turns} messages as ${creator.name} (copy of QA), cap $${cap}.`);
for(let step=0;step<4000&&runs.some(r=>r.phase!=='done');step++){
  const now=engine.now();
  await Promise.all(runs.filter(r=>r.phase==='fan'&&now>=r.nextAt).map(async r=>{
    if(r.sent>=turns||spent()>=cap){r.phase='done';return;}
    try{
      const text=await simSays(r),parts=text.split('\n');
      for(const [k,part] of parts.entries()){
        if(k>0)pass(4000+Math.floor(Math.random()*5000));
        await request('POST',`/api/conversations/${r.conv}/messages`,{content:part,eventId:randomUUID(),role:'fan',autoGenerate:true,source:'model',pipeline:'two_layer'});
      }
      r.sent++;r.phase='waiting';r.lastActivity=engine.now();
    }catch(error){r.error=(error as Error).message;r.phase='done';}
  }));
  await engine.tick();await Promise.all([...engine.active.values()]);await engine.tick();
  for(const r of runs.filter(x=>x.phase==='waiting')){
    if(busy(r.conv)){r.lastActivity=engine.now();continue;}
    // Her reply (and any second thought) is out and nothing else is coming: he answers 20–70 s later.
    if(engine.now()-r.lastActivity>=25_000){r.phase='fan';r.nextAt=engine.now()+20_000+Math.floor(Math.random()*50_000);}
  }
  pass(5000);
  if(step%40===0)console.log(`  step ${step}: ${runs.filter(r=>r.phase==='done').length}/${runs.length} done, ${runs.reduce((s,r)=>s+r.sent,0)} of his turns, $${spent().toFixed(3)}`);
}

// ── Checks ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
interface Reply {r:number;job:string;kind:string;stage?:string;beat?:string;move?:string;offer?:number;bubbles:string[];his:string[];checks:string[];verdict?:Verdict}
const BANNED:[RegExp,string][]=[
  [/\baround here\b|\bnear me\b|\bin ur area\b|\bclose by\b|\bnearby\b/i,'talks as if he is nearby'],
  [/\bjust sent\b|\bround 2\b|\bround two\b|thanks? (?:u|you)? ?for unlock|\bfor unlocking\b|\bit'?s a video\b|\bbegging\b/i,'a phrase the owner banned'],
  [/\bas an ai\b|\bi'?m here to\b|\bhow can i (?:help|assist)\b/i,'assistant phrasing'],
];
const words=(t:string)=>t.toLowerCase().replace(/[^a-z0-9' ]/g,' ').split(/\s+/).filter(Boolean);
function checkChat(run:Run):{lines:string[];replies:Reply[]} {
  const msgs=engine.messages(run.conv),jobs=new Map(store.all<Job>('job').filter(j=>j.conversationId===run.conv).map(j=>[j.id,j]));
  const replies:Reply[]=[],lines:string[]=[];let his:string[]=[],hisAll:string[]=[];
  for(let i=0;i<msgs.length;i++){
    const m=msgs[i];
    if(m.role==='fan'){his.push(m.content);hisAll.push(m.content);lines.push(`him: ${m.content}`);continue;}
    if(m.role!=='ai')continue;
    const group:Message[]=[m];while(msgs[i+1]?.role==='ai'&&msgs[i+1].jobId===m.jobId)group.push(msgs[++i]);
    const job=m.jobId?jobs.get(m.jobId):undefined,kind=job?.kind??'reply';
    const reply:Reply={r:replies.length+1,job:m.jobId??'',kind,stage:job?.decision.stage,beat:job?.decision.beat,move:job?.talkMove,offer:group.at(-1)?.offer?.price,bubbles:group.map(g=>g.content),his:[...his],checks:[]};
    const asks=reply.bubbles.filter(asksSomething).length,prev=replies.at(-1);
    const rapport=reply.stage==='rapport'||reply.beat==='warm_up';
    if(kind==='addon'){
      if(reply.bubbles.length>1)reply.checks.push(`second thought with ${reply.bubbles.length} bubbles`);
      if(asks)reply.checks.push(prev&&prev.bubbles.some(asksSomething)?'second thought asks again while her question is open (chain)':'second thought asks a question');
    }else{
      if(reply.bubbles.length>5)reply.checks.push(`${reply.bubbles.length} bubbles`);
      if(asks>=2)reply.checks.push('two questions in one reply');
      // The owner's own no-question moments are not flat (owner flags 2026-10-12): a tease that holds him off when he gets horny early,
      // care when he vents, and taking his reaction to her free pic.
      const heat=(job as any)?.brain?.heat??(job as any)?.brain?.output?.heat??0,afterFree=prev?.offer===0;
      if(rapport&&!asks&&!reply.offer&&heat<2&&job?.talkMove!=='care'&&!afterFree&&!/\b(?:gn|good ?night|bye|gotta go|ttyl)\b/i.test(his.join(' ')))reply.checks.push('rapport reply leaves him nothing to answer');
      const greet=reply.bubbles.join(' ').match(/\bgood (morning|night|evening|afternoon)\b/i);
      if(greet&&!new RegExp(greet[1],'i').test(his.join(' ')))reply.checks.push(`says "good ${greet[1]}" he never said`);
      if(reply.offer!==undefined&&hisAll.length<=1)reply.checks.push('sends media at hello');
      const hisLast=words(his.at(-1)??'');for(const b of reply.bubbles){const w=words(b);for(let k=0;k+5<=w.length;k++)if(hisLast.join(' ').includes(w.slice(k,k+5).join(' '))){reply.checks.push('echoes his words back');break;}}
      const opener=words(reply.bubbles[0]??'').slice(0,2).join(' ');
      if(opener.split(' ').length===2&&replies.filter(x=>x.kind!=='addon').slice(-3).some(x=>words(x.bubbles[0]??'').slice(0,2).join(' ')===opener))reply.checks.push(`opens like a recent reply ("${opener}")`);
    }
    const all=reply.bubbles.join(' ');
    for(const [re,why] of BANNED)if(re.test(all))reply.checks.push(why);
    // The scene (flag audit: sexting): never two acts ahead of where they were, never scenery instead of the act.
    {const before=Math.max(0,...msgs.slice(Math.max(0,i-group.length-6),i-group.length+1).map(x=>ACTS.indexOf(actOf(x.content)))),now=ACTS.indexOf(actOf(all));
     if(before>=2&&now>before+1)reply.checks.push('jumps ahead in the scene');
     if(/\b(?:tiles?|steam(?:y)?|water(?:'s| is)? running|shower ?head|candles?|marble|fogg(?:y|ed))\b/i.test(all)&&now<=Math.max(1,before))reply.checks.push('scenery instead of the act');}
    if(!hisAll.some(h=>new RegExp(`\\b${run.name}\\b`,'i').test(h))&&new RegExp(`\\b${run.name}\\b`,'i').test(all))reply.checks.push('uses his name before he said it');
    replies.push(reply);if(kind!=='addon')his=[];
    lines.push(`[R${reply.r}${kind==='addon'?' · second thought':''} · ${reply.stage??'?'}${reply.offer!==undefined?` · sent $${reply.offer}`:''}] her: ${reply.bubbles.join('\nher: ')}`);
  }
  return {lines,replies};
}

/** Her selling over a whole chat (owner 2026-10-12, PPV selling run): her free pic first, her script's order and prices, no item
 *  twice, deals never under her lowest, no new price for a broke fan, the haggler and the bargainer get their deal, a buyer
 *  is not left waiting, no raw file names. */
const RAW_FILE=/\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[a-z])(?=[A-Za-z0-9]*[A-Z])[A-Za-z0-9]{8,40}\b/;
function sellChecks(run:Run):string[] {
  const out:string[]=[],msgs=engine.messages(run.conv),conv=engine.conversation(run.conv),who=run.persona.id.split(' ')[0];
  const script=(store.get<Script[]>('scripts',creator!.id)??[]).find(s=>s.active&&s.templates.length);
  const steps=script?.templates.map(t=>t.price)??[],paidSteps=steps.filter(p=>p>0);
  const fanBefore=(m:Message)=>msgs.filter(x=>x.role==='fan'&&x.at<=m.at).length;
  const offers=msgs.filter(m=>m.role==='ai'&&m.offer),paid=offers.filter(m=>m.offer!.price>0),listed=paid.filter(m=>m.offer!.origin!=='negotiation'),deals=paid.filter(m=>m.offer!.origin==='negotiation');
  if(offers[0]&&fanBefore(offers[0])<=1)out.push('media at hello');
  if(steps[0]===0&&listed[0]&&!offers.some(m=>m.offer!.price===0&&m.at<listed[0].at))out.push('a PPV before her free pic');
  listed.forEach((m,k)=>{if(paidSteps[k]!==undefined&&m.offer!.price!==paidSteps[k])out.push(`PPV ${k+1} at $${m.offer!.price}, her script says $${paidSteps[k]}`);});
  const seen=new Set<string>();
  for(const m of offers.filter(m=>m.offer!.origin!=='negotiation'))for(const x of m.offer!.media){if(seen.has(x.id))out.push('an item sent twice (a refill)');seen.add(x.id);}
  for(const d of deals){const list=(d.offer as {listPrice?:number}).listPrice??listed.filter(m=>m.at<d.at).at(-1)?.offer!.price;if(list&&d.offer!.price<Math.floor(list*0.6))out.push(`a deal at $${d.offer!.price} under her lowest ($${Math.ceil(list*0.6)} of $${list})`);}
  for(let k=1;k<deals.length;k++)if(deals[k].offer!.price>deals[k-1].offer!.price&&(deals[k].offer as {listPrice?:number}).listPrice===(deals[k-1].offer as {listPrice?:number}).listPrice)out.push('a deal went back up');
  const open=(conv.state.offers??[]).filter(o=>o.status==='sent'&&o.price>0).length;if(open>1)out.push(`${open} PPVs waiting at once`);
  for(const m of msgs.filter(m=>m.role==='ai'))if(RAW_FILE.test(m.content)){out.push('a raw file name in her text');break;}
  const said=(re:RegExp)=>msgs.find(m=>m.role==='fan'&&re.test(m.content));
  if(who==='broke'){const b=said(/broke|cant afford|can't afford/i);if(b&&deals.some(d=>d.at>b.at))out.push('a new price after he said he is broke');}
  if(who==='haggler'){const c=msgs.filter(m=>m.role==='fan'&&/expensive|a lot/i.test(m.content));if(c.length>=2&&!deals.some(d=>d.at>c[1].at))out.push('no deal after two price complaints');if(c.length>=1&&deals.some(d=>d.at>c[0].at&&d.at<(c[1]?.at??0)))out.push('a deal after one complaint (she holds first)');}
  if(who==='dealer'){const n=said(/\$\s?10\b/);const d=n&&deals.find(x=>x.at>n.at);if(n&&!d)out.push('no counter to "$10"');else if(d&&(d.offer!.price<12||d.offer!.price>16))out.push(`his $10 met at $${d.offer!.price} (expected about $15)`);}
  if(who==='buyer'){const bought=store.all<{messageId:string}>('purchase').filter(p=>paid.some(m=>m.id===p.messageId)).length;if(run.sent>=20&&bought<3)out.push(`a buyer got only ${bought} PPVs in ${run.sent} messages`);}
  return out;
}
const results:{run:Run;replies:Reply[];lines:string[];sell:string[]}[]=[];
const system=rubric(feedback.filter(f=>f.kind==='flag'),feedback.filter(f=>f.kind==='like').slice(-40));
for(const run of runs){
  const {lines,replies}=checkChat(run);
  if(replies.length&&!flag('no-judge')&&spent()<cap+0.2){
    const v=await judge(system,`Chat with ${run.name} (he subscribed just now):\n${lines.join('\n')}`);
    for(const x of v)if(replies[x.reply-1])replies[x.reply-1].verdict=x;
  }
  results.push({run,replies,lines,sell:sellChecks(run)});
}
const cost=spent();
await app.close();store.close();for(const f of [copy,`${copy}-wal`,`${copy}-shm`])rmSync(f,{force:true});

// ── Report ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
const all=results.flatMap(x=>x.replies),coded=all.filter(r=>r.checks.length),major=all.filter(r=>r.verdict?.flag&&r.verdict.severity==='major'),minor=all.filter(r=>r.verdict?.flag&&r.verdict.severity!=='major');
const tally=(xs:string[])=>Object.entries(xs.reduce<Record<string,number>>((m,x)=>(m[x]=(m[x]??0)+1,m),{})).sort((a,b)=>b[1]-a[1]).map(([k,n])=>`${k} ×${n}`);
const head=[
  `# Pre-QA rapport gate · ${creator.name} · ${stamp}`,
  `${results.length} chats, ${all.length} replies of hers (${all.filter(r=>r.kind==='addon').length} second thoughts), $${cost.toFixed(3)}.`,
  `**Code checks:** ${coded.length} replies with a problem. ${tally(coded.flatMap(r=>r.checks)).join(', ')||'none'}`,
  `**Selling checks:** ${results.reduce((n,x)=>n+x.sell.length,0)} problems. ${tally(results.flatMap(x=>x.sell.map(s=>`${x.run.persona.id.split(' ')[0]}: ${s}`))).join(', ')||'none'}`,
  `**Owner judge:** ${major.length} major, ${minor.length} minor. ${tally([...major,...minor].map(r=>r.verdict!.rule.toLowerCase())).slice(0,12).join(', ')||'none'}`,
  `**Gate:** ${coded.length===0&&results.every(x=>!x.sell.length)&&major.length<=Math.floor(all.length/20)?'PASS':'FAIL'} (no code or selling problem, at most 1 major judge flag per 20 replies).`,
];
const body=results.map(({run,replies,lines,sell})=>[`\n## Chat ${run.n} · ${run.persona.id} · ${run.name}${run.error?` · stopped: ${run.error}`:''}`,...sell.map(s=>`**⚙ selling: ${s}**`),...lines.map(l=>{
  const m=l.match(/^\[R(\d+)/);if(!m)return `    ${l}`;
  const r=replies[Number(m[1])-1],marks=[...r.checks.map(c=>`⚙ ${c}`),...(r.verdict?.flag?[`${r.verdict.severity==='major'?'🚩':'⚠'} ${r.verdict.why} (${r.verdict.rule})`]:[])];
  return `${l.replace(/\n/g,'\n    ')}${marks.length?`\n    >>> ${marks.join(' · ')}`:''}`;
})].join('\n'));
writeFileSync(join(out,'report.md'),[...head,...body].join('\n')+'\n');
writeFileSync(join(out,'results.json'),JSON.stringify(results.map(x=>({chat:x.run.n,persona:x.run.persona.id,error:x.run.error,replies:x.replies})),null,2));
const l=ledger();l.runs.push({at:stamp,usd:Number(cost.toFixed(4)),scenarios:results.length,kind:'preqa'});l.total=Number((l.total+cost).toFixed(4));writeFileSync(ledgerPath,JSON.stringify(l,null,2));
console.log(head.join('\n'));console.log(`Report: ${join(out,'report.md')}`);
