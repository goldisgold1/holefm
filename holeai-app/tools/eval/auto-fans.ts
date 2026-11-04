// Start auto fans (server/auto-qa.ts) on a stopped server's data, so they are playing the moment it starts: "selling" (3 chats
// played to her free pic / first PPV / his first unlock, then the owner's) and "rapport" (7 kinds of fan, 10 messages each).
// The server must be stopped (one writer per database); the running server plays them, live in the Playground.
//   npx tsx tools/eval/auto-fans.ts [--from <workspace.sqlite>] [--creator scarlett] [--kinds selling,rapport] [--resume] [--retire <persona> --note <text>] [--personas buyer,dealer,...]
import {resolve} from 'node:path';
import {Store} from '../../server/store.ts';
import {createApplication} from '../../server/app.ts';
import type {Conversation,Creator} from '../../shared/types.ts';

const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const store=new Store(resolve(opt('from')??'output/qa-voice-20261011/workspace.sqlite'));
const {app,autoQa}=await createApplication(store);
try{
  const creator=store.all<Creator>('creator').find(c=>c.name.toLowerCase().includes((opt('creator')??'scarlett').toLowerCase()));
  if(!creator)throw new Error('creator not found');
  // --resume: chats whose sim fan stopped on a model error carry on where they were.
  if(args.includes('--resume')){
    const stuck=store.all<Conversation>('conversation').filter(c=>c.creatorId===creator.id&&c.playground?.auto?.status==='failed'&&/did not answer|aborted|timeout|fetch failed/i.test(c.playground.auto.note??''));
    for(const c of stuck){c.playground={...c.playground!,auto:{...c.playground!.auto!,status:'playing',misses:0,note:undefined,nextAt:undefined}};store.put('conversation',c.id,c,c.creatorId);}
    console.log(`resumed ${stuck.length} chats`);
  }
  // --retire <persona>: stop that persona's chats still playing (e.g. after a fix their saved state predates), with a note.
  const retire=opt('retire');
  if(retire){
    const old=store.all<Conversation>('conversation').filter(c=>c.creatorId===creator.id&&c.playground?.auto?.persona===retire&&c.playground.auto.status==='playing');
    for(const c of old){c.playground={...c.playground!,auto:{...c.playground!.auto!,status:'stopped',note:opt('note')??'Stopped: replaced by a fresh run'}};store.put('conversation',c.id,c,c.creatorId);}
    console.log(`retired ${old.length} ${retire} chats`);
  }
  // --personas buyer,dealer,…: a small pilot-sized run (one call at a time, like 2–3 real fans), 30 messages each.
  if(opt('personas')){const runs=opt('personas')!.split(',').map(persona=>({persona,until:'turns' as const,turns:30}));const made=autoQa.start(creator.id,'ppv',runs);console.log(`pilot-sized run: ${made.map(c=>`${c.fan.name} · ${c.playground?.auto?.persona}`).join(', ')}`);}
  for(const kind of (opt('kinds')??'').split(',').filter(Boolean) as ('selling'|'rapport'|'ppv')[]){
    const made=autoQa.start(creator.id,kind);
    console.log(`${kind}: ${made.length} chats for ${creator.name} (${made.map(c=>`${c.fan.name} · ${c.playground?.auto?.persona} → ${c.playground?.auto?.until}`).join(', ')})`);
  }
}finally{await app.close();store.close();}
