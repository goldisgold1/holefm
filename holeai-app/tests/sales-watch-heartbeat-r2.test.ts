// ROUND2 1129 (ALARM): a sales-watch pass that finds nothing wrote nothing, so nobody could tell a quiet alarm from a dead one.
// Each pass now overwrites ONE heartbeat record (when it ran, how many pages it checked, how many alarms it raised); and the watch
// raises one owner alarm of its own when its previous heartbeat is older than HEARTBEAT_STALE_MS (it was not running).
// Offline only: an in-memory store, hand-built records, a stub notifier.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import * as SW from '../server/sales-watch.ts';
const {runSalesWatch,maybeRunSalesWatch,WATCH_KIND,WATCH_EVERY_MS,FIRST_RUN_DELAY_MS}=SW;
// The names the fix exports (fallbacks = the intended values, so the RED run on old code fails on behaviour, not on an import).
const X=SW as Record<string,any>,HEARTBEAT_KIND:string=X.HEARTBEAT_KIND??'meta',HEARTBEAT_ID:string=X.HEARTBEAT_ID??'sales_watch_heartbeat',HEARTBEAT_STALE_MS:number=X.HEARTBEAT_STALE_MS??2*3_600_000;

const H=3_600_000,MIN=60_000;
const NOW=Date.UTC(2026,10,25,15,0,0);// Nov 25 2026, 16:00 Berlin
function creator(store:Store,id:string){store.put('creator',id,{id,name:`Model ${id}`,platform:'Stacked',revision:1,config:{aiPaused:false}},id);}
/** A chat that raises "gone quiet": he wrote 2 h ago, she never answered. */
function quiet(store:Store,creatorId:string){
  const cid=`conv-${creatorId}`;
  store.put('conversation',cid,{id:cid,creatorId,fan:{name:'X'},state:{offers:[]},paused:false,takeover:false,platform:{kind:'stacked',channelUrl:`ch-${cid}`}});
  store.put('message',`m-${cid}`,{id:`m-${cid}`,conversationId:cid,role:'fan',content:'INVENTED',at:NOW-2*H,status:'received'});
}
const beat=(s:Store)=>s.get<any>(HEARTBEAT_KIND,HEARTBEAT_ID);
const rows=(s:Store,kind:string)=>(s.db.prepare('SELECT count(*) AS n FROM records WHERE kind=?').get(kind) as {n:number}).n;
const silent=(s:Store)=>s.all<any>('notification').filter(n=>n.rule==='watch_silent');

test('every pass leaves one heartbeat (overwritten, not a growing table): when it ran, pages checked, alarms raised; a pass that finds nothing too',()=>{
  const s=new Store(':memory:');creator(s,'c1');creator(s,'c2');
  runSalesWatch(s,{now:NOW});
  assert.deepEqual({at:beat(s)?.at,pages:beat(s)?.pages,raised:beat(s)?.raised},{at:NOW,pages:2,raised:0},'a pass that found nothing still says it ran');
  const metaRows=rows(s,HEARTBEAT_KIND);
  quiet(s,'c1');
  runSalesWatch(s,{now:NOW+WATCH_EVERY_MS});
  assert.deepEqual({at:beat(s)?.at,pages:beat(s)?.pages,raised:beat(s)?.raised},{at:NOW+WATCH_EVERY_MS,pages:2,raised:1});
  for(let k=2;k<40;k++)runSalesWatch(s,{now:NOW+k*WATCH_EVERY_MS});
  assert.equal(rows(s,HEARTBEAT_KIND),metaRows,'40 passes, still one heartbeat row');
  assert.equal(beat(s).raised,0,'later passes raise nothing new (once a day) and say so');
});

test('the timer hook writes the heartbeat on the passes it runs (not in its first minutes after a start)',()=>{
  const s=new Store(':memory:');creator(s,'c1');
  maybeRunSalesWatch(s,{now:NOW});
  assert.equal(beat(s),undefined,'the first tick after a start only arms the hook');
  maybeRunSalesWatch(s,{now:NOW+FIRST_RUN_DELAY_MS});
  assert.equal(beat(s)?.at,NOW+FIRST_RUN_DELAY_MS);
});

test('a dry run (send:false) never writes the heartbeat or raises the silent alarm',()=>{
  const s=new Store(':memory:');creator(s,'c1');
  s.put(HEARTBEAT_KIND,HEARTBEAT_ID,{at:NOW-10*H,pages:1,raised:0,found:0,failed:0});
  runSalesWatch(s,{now:NOW,send:false});
  assert.equal(beat(s).at,NOW-10*H);assert.equal(silent(s).length,0);
});

test('its own heartbeat older than the limit raises ONE owner alarm, once per day; a fresh or missing heartbeat raises none',()=>{
  const s=new Store(':memory:');creator(s,'c1');const pushes:string[]=[];
  const notify=(n:{fan:string})=>{pushes.push(n.fan);};
  // Healthy: the last pass was 15 min ago.
  s.put(HEARTBEAT_KIND,HEARTBEAT_ID,{at:NOW-WATCH_EVERY_MS,pages:1,raised:0,found:0,failed:0});
  runSalesWatch(s,{now:NOW,notify});assert.equal(silent(s).length,0,'a fresh heartbeat is no alarm');
  // The watch did not run for 3 hours (over the limit).
  assert.ok(3*H>HEARTBEAT_STALE_MS);
  s.put(HEARTBEAT_KIND,HEARTBEAT_ID,{at:NOW-3*H,pages:1,raised:0,found:0,failed:0});
  const r=runSalesWatch(s,{now:NOW+MIN,notify});
  assert.equal(silent(s).length,1,'one alarm');
  assert.match(silent(s)[0].reason,/not run for 3 h/);
  assert.equal(beat(s).raised,1,'the heartbeat counts it');
  assert.ok(r.raised.some(a=>a.rule==='watch_silent'));
  assert.equal(pushes.filter(p=>/silent/i.test(p)).length,1,'the phones hear it once');
  // Silent again later the same day: no second alarm.
  s.put(HEARTBEAT_KIND,HEARTBEAT_ID,{at:NOW-H,pages:1,raised:0,found:0,failed:0});
  runSalesWatch(s,{now:NOW+2*H,notify});
  assert.equal(silent(s).length,1,'once per day');
  assert.ok(s.all<any>(WATCH_KIND).some(x=>x.rule==='watch_silent'),'kept in the store, so a restart does not repeat it');
  // First pass ever (no heartbeat yet, a fresh install): nothing to compare, no alarm.
  const t=new Store(':memory:');creator(t,'c1');runSalesWatch(t,{now:NOW});assert.equal(silent(t).length,0);
});

test('the heartbeat holds counts and times only: no creator names, ids or chat text',()=>{
  const s=new Store(':memory:');creator(s,'c1');quiet(s,'c1');runSalesWatch(s,{now:NOW});
  const text=JSON.stringify(beat(s));
  assert.doesNotMatch(text.replace('"id":"sales_watch_heartbeat"',''),/INVENTED|Model c1|c1|conv-/);
  assert.deepEqual(Object.keys(beat(s)).sort(),['at','failed','found','id','pages','raised']);
});
