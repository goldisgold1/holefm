// Sales watch by hand (WATCH 1129): prints what server/sales-watch.ts would raise, from the database opened READ-ONLY.
// It raises nothing unless called with --send. Output: counts, rule names, the AI host name and reason labels only; creators are
// shown as #1, #2... (never a name or id), nothing from a chat.
//   npx tsx tools/sales-watch.ts [--db <path>]            what it would raise now
//   npx tsx tools/sales-watch.ts --days 7 [--db <path>]   dry run: each of the last 7 days, checked every 15 minutes as the hook would
//   npx tsx tools/sales-watch.ts --send [--db <path>]     raise now, once per creator, rule and day (writes the notification + key)
import {DatabaseSync} from 'node:sqlite';
import {checkSales,checkSilent,dayOf,loadWatchInput,measure,runSalesWatch,HEARTBEAT_ID,HEARTBEAT_KIND,WATCH_EVERY_MS,WATCH_KIND,type Alarm,type Heartbeat,type WatchReader} from '../server/sales-watch.ts';

const args=process.argv.slice(2),flag=(n:string)=>args.includes(n),value=(n:string)=>{const i=args.indexOf(n);return i>=0?args[i+1]:undefined;};
const dbPath=value('--db')??'/opt/holeai/data/workspace.sqlite';

/** A read-only snapshot reader: each kind is read once; the kind 'secret' is never read. */
function readOnly(path:string):WatchReader&{close():void}{
  const db=new DatabaseSync(`file:${path}?mode=ro`,{readOnly:true});
  const cache=new Map<string,unknown[]>();
  const kind=(k:string)=>{
    if(k==='secret')throw new Error('refused');
    if(!cache.has(k))cache.set(k,(db.prepare('SELECT data FROM records WHERE kind=? ORDER BY updated_at,id').all(k) as {data:string}[]).map(r=>{try{return JSON.parse(r.data);}catch{return null;}}));
    return cache.get(k)!;
  };
  const byConv=new Map<string,unknown[]>();
  return {
    get:<T>(k:string,id:string)=>kind(k).find(x=>(x as any)?.id===id) as T|undefined,
    all:<T>(k:string)=>kind(k) as T[],
    createdSince:<T>(ks:string[],from:number)=>ks.flatMap(k=>kind(k)).filter(x=>Number((x as any)?.createdAt)>=from) as T[],
    byConversation:<T>(k:string,cid:string)=>{
      if(!byConv.size)for(const m of kind('message')){const c=String((m as any)?.conversationId??'');if(!byConv.has(c))byConv.set(c,[]);byConv.get(c)!.push(m);}
      return (k==='message'?byConv.get(cid)??[]:kind(k).filter(x=>(x as any)?.conversationId===cid)) as T[];
    },
    close:()=>db.close(),
  };
}

const show=(a:Alarm)=>`${a.rule}: ${a.text}`;

if(flag('--send')){
  const {Store}=await import('../server/store.ts');
  const store=new Store(dbPath);
  const r=runSalesWatch(store,{});
  console.log(`raised ${r.raised.length}, already raised today ${r.skipped}, creators skipped ${r.failed}`);
  for(const a of r.raised)console.log('  '+show(a));
  store.close();
}else{
  const reader=readOnly(dbPath);
  const creators=reader.all<any>('creator').filter(c=>c&&typeof c.id==='string');
  const label=new Map(creators.map((c,i)=>[c.id,`#${i+1}`]));
  const days=Number(value('--days')??0),now=Date.now();
  if(!days){
    // ROUND2 1129: the watch's own heartbeat (one record, overwritten each pass): is the alarm alive?
    const hb=reader.get<Heartbeat>(HEARTBEAT_KIND,HEARTBEAT_ID);
    console.log(hb?`last pass ${Math.round((now-hb.at)/60_000)} min ago: pages ${hb.pages}, raised ${hb.raised}, found ${hb.found}, failed ${hb.failed}${checkSilent(hb,now)?' (STALE: the next pass raises "Watch silent")':''}`:'no pass recorded yet (heartbeat missing)');
    const r=runSalesWatch(reader,{now,send:false});
    console.log(`now ${new Date(now).toISOString()}: would raise ${r.found.length}${r.failed?`, creators skipped ${r.failed}`:''}`);
    for(const a of r.found)console.log(`  ${label.get(a.creatorId)} ${reader.get(WATCH_KIND,a.key)?'(already raised today) ':''}${show(a)}`);
  }else{
    // Each day, every 15 minutes as the hook runs: the first moment each rule would fire (once per creator, rule and day).
    const started=performance.now();let evals=0;
    for(let d=days-1;d>=0;d--){
      const day=dayOf(now-d*86_400_000);
      let t=now-d*86_400_000;while(dayOf(t-WATCH_EVERY_MS)===day)t-=WATCH_EVERY_MS;// first check of that day
      const fired=new Map<string,{at:number;a:Alarm}>();let peak:Record<string,ReturnType<typeof measure>>={};
      for(;dayOf(t)===day&&t<=now;t+=WATCH_EVERY_MS){
        const jobs=reader.createdSince<unknown>(['job'],t-86_400_000);
        for(const c of creators){
          const input=loadWatchInput(reader,c,t,jobs);evals++;
          const m=measure(input),p=peak[c.id];
          if(!p||m.stuckTurns+m.readings+m.fanMessages>p.stuckTurns+p.readings+p.fanMessages)peak[c.id]=m;
          for(const a of checkSales(input))if(!fired.has(a.key))fired.set(a.key,{at:t,a});
        }
      }
      console.log(`${day}: would raise ${fired.size}`);
      for(const {at,a} of fired.values())console.log(`  ${new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Berlin',hour:'2-digit',minute:'2-digit'}).format(at)} Berlin ${label.get(a.creatorId)} ${show(a)}`);
      for(const [id,m] of Object.entries(peak))if(m.readings||m.stuckTurns||m.fanMessages||m.aiReplies)
        console.log(`  busiest check ${label.get(id)}: readings ${m.uncertain}/${m.readings} uncertain${m.worstHost?` (worst ${m.worstHost} ${m.worstU}/${m.worstN})`:''}; offer_ready turns ${m.stuckTurns}, offers ${m.offers}${m.topLabel?`, top block "${m.topLabel}" ${m.topLabelCount}`:''}; open chats ${m.openChats}, fan msgs ${m.fanMessages}, AI replies ${m.aiReplies}, AI paused ${m.aiPaused}`);
    }
    console.log(`checks ${evals}, ${Math.round(performance.now()-started)} ms in all (snapshot reader)`);
  }
  reader.close();
}
