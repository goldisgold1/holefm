// Launch smoke test (move day): real chat turns as one creator on a throwaway copy of a server's data, through the whole pipeline
// with its own AI connection (Brain, Director, writer, checks, her wait and delivery), so a new host proves its network, key and
// AI route without touching live chats. The copy keeps only the AI key; logins, phone push and platform tokens are dropped.
// Prints statuses and counts, never message text.
//   npx tsx tools/deploy/smoke.ts --from <workspace.sqlite> [--creator scarlett]
import {rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {randomUUID} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {Store} from '../../server/store.ts';
import {createApplication} from '../../server/app.ts';
import type {Creator,Job} from '../../shared/types.ts';

const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const from=opt('from');if(!from)throw new Error('Pass --from <workspace.sqlite>');
const copy=join(tmpdir(),`holeai-smoke-${Date.now()}.sqlite`);
{const src=new DatabaseSync(from,{readOnly:true});src.exec(`VACUUM INTO '${copy.replace(/'/g,"''")}'`);src.close();
 const db=new DatabaseSync(copy);db.exec(`DELETE FROM records WHERE (kind='secret' AND id<>'provider') OR kind IN ('session','push_sub','push_prefs') OR (kind='meta' AND (id='stacked' OR id LIKE 'fanvue_state:%'))`);db.close();}
const store=new Store(copy),{app,engine}=await createApplication(store);
let ok=true;
try{
  await app.ready();
  const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
  const request=async(method:string,url:string,payload?:unknown)=>{const r=await app.inject({method:method as 'GET',url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},...(payload===undefined?{}:{payload:payload as object})});if(r.statusCode>=400)throw new Error(`${method} ${url}: ${r.json().error??r.statusCode}`);return r.json();};
  const creator=store.all<Creator>('creator').find(c=>c.name.toLowerCase().includes((opt('creator')??'scarlett').toLowerCase()));if(!creator)throw new Error('creator not found');
  const p=engine.provider();console.log(`AI connection: ${p.enabled&&p.key?'on':'OFF'}, Brain ${p.brain?.enabled?'on':'OFF'}`);
  const conv=await request('POST','/api/conversations',{creatorId:creator.id,fan:{name:'Smoke',nickname:'',lists:[],timezone:'America/Chicago',ageStatus:'verified_adult',consent:'granted',newSubscriber:true},mode:'auto',playground:{placeholders:false}});
  for(const line of ['heyy ur so pretty','im good just chilling in bed wbu','haha thats cute, what u up to tonight?']){
    const t0=Date.now();await request('POST',`/api/conversations/${conv.id}/messages`,{content:line,eventId:randomUUID(),role:'fan',autoGenerate:true,source:'model',pipeline:'two_layer'});
    let job:Job|undefined;
    for(let k=0;k<120;k++){
      store.put('meta','clockOffset',(store.get<number>('meta','clockOffset')??0)+5000);await engine.tick();await Promise.all([...engine.active.values()]);await engine.tick();
      job=store.all<Job>('job').filter(j=>j.conversationId===conv.id&&j.kind==='reply').sort((a,b)=>b.createdAt-a.createdAt)[0];
      if(job&&['sent','failed','needs_review','cancelled','interrupted'].includes(job.status))break;
    }
    const bubbles=engine.messages(conv.id).filter(m=>m.role==='ai'&&m.jobId===job?.id).length;
    const good=job?.status==='sent'&&bubbles>0;ok&&=good;
    console.log(`${good?'✓':'✗'} reply ${job?.status??'none'} · ${bubbles} bubbles · ${(job?.calls??[]).filter(c=>c.attempts).map(c=>c.role).join('+')} · $${(job?.cost??0).toFixed(4)} · ${((Date.now()-t0)/1000).toFixed(0)} s${job?.error?` · ${job.error.slice(0,80)}`:''}`);
  }
}catch(error){ok=false;console.log(`✗ ${(error as Error).message}`);}
finally{await app.close();store.close();for(const f of [copy,`${copy}-wal`,`${copy}-shm`])rmSync(f,{force:true});}
console.log(ok?'SMOKE OK':'SMOKE FAILED');process.exit(ok?0:1);
