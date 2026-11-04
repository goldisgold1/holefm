// Pilot watch (launch step B4): what the live chatbot did in the last N hours, as counts and timings only (never a fan's or her
// message text, never a key). Runs on the VPS against the live database, read-only:
//   bash tools/deploy/vps.sh 'cat > /tmp/lw.cjs && node /tmp/lw.cjs 6; rm -f /tmp/lw.cjs' < tools/deploy/live-watch.cjs   (6 = hours)
const {DatabaseSync}=require('node:sqlite');
const hours=Number(process.argv[2]??process.argv[1]??6)||6,since=Date.now()-hours*3600_000;
const db=new DatabaseSync('/opt/holeai/data/workspace.sqlite',{readOnly:true});
const rows=(kind)=>db.prepare('select data from records where kind=? and updated_at>?').all(kind,since).map(r=>JSON.parse(r.data));
const s=(ms)=>ms>=60_000?`${(ms/60_000).toFixed(1)} min`:`${Math.round(ms/1000)} s`;
const med=(xs)=>{if(!xs.length)return '–';const v=[...xs].sort((a,b)=>a-b);return s(v[Math.floor((v.length-1)/2)]);};
const convs=new Map(db.prepare("select data from records where kind='conversation'").all().map(r=>{const c=JSON.parse(r.data);return [c.id,c];}));
const real=(id)=>!!convs.get(id)?.platform;
const msgs=rows('message').filter(m=>real(m.conversationId)&&m.at>=since);
const jobs=rows('job').filter(j=>real(j.conversationId)&&j.createdAt>=since);
const audit=rows('audit');
// Fan → her first bubble, per fan turn.
const waits=[];const by=new Map();for(const m of msgs.sort((a,b)=>a.at-b.at)){const k=m.conversationId;if(!by.has(k))by.set(k,[]);by.get(k).push(m);}
for(const ms of by.values()){let fanAt;for(const m of ms){if(m.role==='fan'){fanAt??=m.at;}else if(fanAt!==undefined){waits.push(m.at-fanAt);fanAt=undefined;}}}
const status={};for(const j of jobs)status[j.status]=(status[j.status]??0)+1;
const calls={};for(const j of jobs)for(const c of j.calls??[])if(c.startedAt&&c.finishedAt){(calls[c.role]??=[]).push(c.finishedAt-c.startedAt);}
const hosts={};for(const a of audit)if(a.action==='model_call_finished'&&(a.details??a).provider){const p=(a.details??a).provider;hosts[p]=(hosts[p]??0)+1;}
const count=(re)=>audit.filter(a=>re.test(a.action)).length;
const offers=msgs.filter(m=>m.offer);
const cfg=JSON.parse(db.prepare("select data from records where kind='meta' and id='stacked'").get()?.data??'{}');
const spend=jobs.reduce((t,j)=>t+Number(j.cost||0),0);
console.log(`Live, last ${hours} h · Live sending ${cfg.liveSend?'ON':'off'} · polling ${cfg.pollSeconds||0} s · pilot fans ${(cfg.pilotFanUserIds||[]).length}`);
console.log(`Chats with activity ${by.size} · fan messages ${msgs.filter(m=>m.role==='fan').length} · her bubbles ${msgs.filter(m=>m.role!=='fan').length}`);
console.log(`Fan → her reply: median ${med(waits)} · slowest ${waits.length?s(Math.max(...waits)):'–'} (pacing included)`);
console.log(`Replies by status: ${JSON.stringify(status)}`);
console.log(`AI step times (median): ${Object.entries(calls).map(([k,v])=>`${k} ${med(v)}`).join(' · ')||'–'} · hosts ${JSON.stringify(hosts)}`);
console.log(`PPVs/free pics sent ${offers.length} (${offers.map(m=>m.offer.price?`$${m.offer.price}`:'free').join(', ')||'–'}) · unlocks ${count(/purchase_confirmed|payment_linked|stacked_purchase/)} · tips ${count(/tip_recorded/)}`);
console.log(`Needs a person ${count(/reply_needs_person/)} · failed pipelines ${count(/pipeline_failed/)} · resumed after restart ${count(/reply_resumed_after_restart/)} · Stacked send errors ${count(/outbox_failed|stacked_send_failed/)}`);
console.log(`AI spend on real chats: $${spend.toFixed(3)}`);
