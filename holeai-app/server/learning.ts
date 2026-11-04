// The Learning loop's numbers (dev list #1, 2026-10-13): how she does with real fans (never Playground or test chats), and how a
// prompt version on trial does against the current one. Counts and rates only: no fan or creator text leaves this module.
import type {Store} from './store.ts';
import type {Conversation,Job,Message,QaFeedback} from '../shared/types.ts';
import {liveCounts} from './live-learning.ts';
import {experimentsNow} from './prompts.ts';

const HOUR=3_600_000,ANSWER_WINDOW=6*HOUR;
interface Group {replies:number;answered:number;offers:number;sold:number;revenue:number}
const group=():Group=>({replies:0,answered:0,offers:0,sold:0,revenue:0});
const rate=(n:number,d:number)=>d?Math.round(1000*n/d)/10:undefined;
const summary=(g:Group)=>({...g,answerRate:rate(g.answered,g.replies),saleRate:rate(g.sold,g.offers)});

export function learningReport(store:Store,o:{days?:number;now?:number}={}){
  const now=o.now??Date.now(),since=now-(o.days??30)*24*HOUR;
  const convs=store.all<Conversation>('conversation').filter(c=>!!c.platform&&!c.playground);
  const active=new Set<string>(),all=group(),waits:number[]=[],exps=experimentsNow(),byExp=new Map(Object.keys(exps).map(id=>[id,{tried:group(),rest:group()}] as const));
  const realIds=new Set(convs.map(c=>c.id));
  for(const c of convs){
    const msgs=store.byConversation<Message>('message',c.id).sort((a,b)=>a.at-b.at),jobs=new Map(store.byConversation<Job>('job',c.id).map(j=>[j.id,j] as const));
    const firstOf=new Map<string,Message>();for(const m of msgs)if(m.role==='ai'&&m.jobId&&!firstOf.has(m.jobId))firstOf.set(m.jobId,m);
    // Her replies: answered when he writes within 6 hours; reply time from his message before it.
    for(const [jobId,m] of firstOf){
      if(m.at<since||m.at>now)continue;const j=jobs.get(jobId);if(!j||(j.kind??'reply')!=='reply')continue;
      const answered=msgs.some(x=>x.role==='fan'&&x.at>m.at&&x.at-m.at<=ANSWER_WINDOW),fanBefore=[...msgs].reverse().find(x=>x.role==='fan'&&x.at<=m.at);
      all.replies++;active.add(c.id);if(answered)all.answered++;if(fanBefore&&m.at-fanBefore.at<6*HOUR)waits.push(m.at-fanBefore.at);
      for(const [id,g] of byExp){if(j.createdAt<exps[id].startedAt)continue;const k=j.variants?.includes(id)?g.tried:g.rest;k.replies++;if(answered)k.answered++;}
    }
    // Her PPVs: sent, sold, revenue (and which prompt versions wrote the message that carried them).
    for(const of of c.state.offers??[]){
      if(of.sentAt<since||of.sentAt>now||!(of.price>0))continue;const sold=of.status==='unlocked';
      all.offers++;if(sold){all.sold++;all.revenue+=of.price;}
      const j=jobs.get(msgs.find(m=>m.id===of.messageId)?.jobId??'');
      for(const [id,g] of byExp){if(of.sentAt<exps[id].startedAt)continue;const k=j?.variants?.includes(id)?g.tried:g.rest;k.offers++;if(sold){k.sold++;k.revenue+=of.price;}}
    }
  }
  const fb=store.all<QaFeedback>('qa_feedback').filter(f=>realIds.has(f.conversationId)&&f.at>=since&&f.at<=now);
  const learned=[...new Set(convs.map(c=>c.creatorId))].reduce((n,id)=>n+Object.values(liveCounts(store,id).live??{}).reduce((a:number,v)=>a+(v??0),0),0);
  waits.sort((a,b)=>a-b);
  return {days:o.days??30,fans:convs.length,activeFans:active.size,...summary(all),medianReplySeconds:waits.length?Math.round(waits[Math.floor((waits.length-1)/2)]/1000):undefined,
    feedback:{flags:fb.filter(f=>f.kind==='flag').length,likes:fb.filter(f=>f.kind==='like').length},learnedExamples:learned,
    experiments:[...byExp].map(([id,g])=>({id,share:exps[id].share,startedAt:exps[id].startedAt,tried:summary(g.tried),rest:summary(g.rest)}))};
}
