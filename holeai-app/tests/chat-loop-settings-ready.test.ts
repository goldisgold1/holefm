// Chat loop Task 15 (decided Nov 22: not yet, per Fable): selling settings stay Vincent's; the loop only proposes starting
// pacing-only trials once the money gate is read, the AI sends 100+ offers a week two weeks running, and no prompt trial runs.
import test from 'node:test';
import assert from 'node:assert/strict';
import {Store} from '../server/store.ts';
import {settingsReady,settingsStep,READY} from '../server/chat-loop/settings-ready.ts';
import {openProposals,decide} from '../server/chat-loop/proposals.ts';
import {weekOf} from '../server/chat-loop/summary.ts';
import {loadPrompts,definePrompt,startExperiment,stopExperiment} from '../server/prompts.ts';

const D=86_400_000,NOW=Date.UTC(2026,11,20,12),WK=weekOf(NOW);
function world(s:Store,fans:number,aiOffersPerWeek:number){
  for(let i=0;i<fans;i++){const id=`c${i}`,t0=NOW-60*D;
    const offers=Array.from({length:i<aiOffersPerWeek?2:0},(_,k)=>({id:`o${i}${k}`,messageId:`${id}-a${k}`,price:10,status:'sent',sentAt:WK-(k+1)*7*D+D,mediaIds:[],source:'script',sessionId:'s',heatedTurns:0}));
    s.put('conversation',id,{id,creatorId:'m',fan:{name:'x'},state:{offers},platform:{kind:'stacked',linkedAt:0}},'m');
    s.put('message',`${id}-f`,{id:`${id}-f`,conversationId:id,role:'fan',content:'x',at:t0,status:'received'},'m');
    for(const [k,o] of offers.entries())s.put('message',o.messageId,{id:o.messageId,conversationId:id,role:'ai',content:'x',at:o.sentAt,status:'sent',jobId:`j${i}${k}`},'m');}
}

test('not ready under the money-gate sample: no proposal',()=>{const s=new Store(':memory:');try{loadPrompts(s);
  world(s,30,30);const r=settingsStep(s,'m',NOW);assert.equal(r.ready,false);assert.equal(openProposals(s,'m').length,0);}finally{s.close();}});
test('not ready under 100 AI offers a week',()=>{const s=new Store(':memory:');try{loadPrompts(s);
  world(s,120,60);const r=settingsReady(s,'m',NOW);assert.deepEqual(r.aiOffersByWeek,[60,60]);assert.equal(r.ready,false);}finally{s.close();}});
test('not ready while a prompt trial runs',()=>{const s=new Store(':memory:');try{loadPrompts(s);
  definePrompt({id:'test.sr',label:'SR',group:'Writer',about:''},'x');startExperiment(s,'test.sr','y');
  world(s,120,110);assert.equal(settingsReady(s,'m',NOW).ready,false);stopExperiment(s,'test.sr');}finally{s.close();}});
test('all three hold: one proposal, never a second, and approving it changes no setting',async()=>{const s=new Store(':memory:');try{loadPrompts(s);
  s.put('creator','m',{id:'m',name:'M',platform:'stacked',config:{aggroMult:1},revision:1},'m');
  world(s,120,110);assert.equal(settingsStep(s,'m',NOW).ready,true);settingsStep(s,'m',NOW);
  const ps=openProposals(s,'m').filter(p=>p.kind==='setting');assert.equal(ps.length,1);assert.match(ps[0].title,/pacing knobs only/);
  decide(s,ps[0].id,true,NOW);assert.deepEqual(s.get<any>('creator','m').config,{aggroMult:1});
  assert.equal(READY.AI_OFFERS_WEEK,100);}finally{s.close();}});
