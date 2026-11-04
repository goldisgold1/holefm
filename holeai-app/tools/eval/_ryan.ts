import {resolve} from 'node:path';
import {Store} from '../../server/store.ts';
const st=new Store(resolve('output/qa-voice-20261011/workspace.sqlite'));
const convs=st.all<any>('conversation').filter(c=>c.playground).sort((a,b)=>b.updatedAt-a.updatedAt);
const name=process.argv[2]??'';
const c=convs.find(c=>JSON.stringify(c.fan).toLowerCase().includes(name.toLowerCase()))??convs[0];
console.log('chat',c.id.slice(0,8),'fan',c.fan?.nickname??c.fan?.name,'turns',c.state.turns,'updated',new Date(c.updatedAt).toISOString());
const msgs=st.all<any>('message',c.creatorId).filter(m=>m.conversationId===c.id).sort((a,b)=>a.at-b.at);
const jobs=st.all<any>('job',c.creatorId).filter(j=>j.conversationId===c.id);
const byJob=new Map(jobs.map(j=>[j.id,j]));
console.log('keys',Object.keys(msgs[1]??{}).join(','));
const from=Number(process.argv[3]??0);
for(const m of msgs){
  const j=m.jobId?byJob.get(m.jobId):undefined;
  const tag=m.role==='fan'?'him':'her';
  const extra=[m.offer?`[PPV $${m.offer.price}${m.offer.unlocked?' UNLOCKED':''}]`:'',m.media?`[media]`:'',j?`{${j.kind} ${j.talkMove??''} ${j.decision?.stage??''}}`:''].filter(Boolean).join(' ');
  if((m.turn??99)>=from)console.log(`${new Date(m.at).toISOString().slice(11,19)} ${tag}: ${String(m.text??m.body??m.content??m.parts?.map?.((p:any)=>p.text).join(' ')??'').slice(0,200)} ${extra}`);
}
console.log('offers',JSON.stringify((c.state.offers??[]).map((o:any)=>({p:o.price,origin:o.origin,status:o.status,bought:!!o.purchasedAt||o.status==='purchased'}))));
console.log('jobs',jobs.length,'failed',jobs.filter(j=>j.status==='failed').length,'scheduled',jobs.filter(j=>j.status==='scheduled').length,'pending',jobs.filter(j=>['pending','generating','queued'].includes(j.status)).length);
st.close();
