// PKG4 1130: is the read right? About 20 of her labels a week (the Director's spend tier and chat style, the Brain's need) go to
// Vincent as yes/no on the weekly page; the labels are trusted at 80% right over his last 50 answers. Plus an automatic part from
// what happened next: did "transactional" fans buy fast, did "time waster" fans later spend. Stacked judged chats only; ids,
// labels and counts only (the owner reads the chat through the page's existing owner-only Read chat).
import type {Store} from '../store.ts';
import type {Creator,Job} from '../../shared/types.ts';
import {judgedChat} from './attribution.ts';
import {load} from './scoreboard.ts';
import {fanTypeOf,firstFanAt} from './slow.ts';
import {stat} from './types.ts';

const KIND='chat_label',DAY=86_400_000,WEEK_N=20,TRUST_N=50,TRUST=0.8;
export interface LabelItem {id:string;conversationId:string;tier:string;style:string;need?:string;at:number}
export interface LabelAnswer {id:string;creatorId:string;conversationId:string;right:boolean;at:number}
export function labelSample(store:Store,creatorId:string,now:number,n=WEEK_N):LabelItem[] {
  const cfg=store.get<Creator>('creator',creatorId)?.config??{},done=new Set(store.all<LabelAnswer>(KIND,creatorId).map(a=>a.id)),out:LabelItem[]=[];
  for(const l of load(store,creatorId).filter(x=>judgedChat(x.conv))){
    const t=fanTypeOf(l,cfg),jobs=store.byConversation<Job>('job',l.conv.id).filter(j=>j.status==='sent'&&j.createdAt>=now-7*DAY&&j.brain);
    for(const j of jobs.sort((a,b)=>b.createdAt-a.createdAt).slice(0,3)){if(done.has(j.id))continue;
      out.push({id:j.id,conversationId:l.conv.id,tier:t.tier,style:t.style,...(j.brain?.output?.scene?.hisNeed?{need:j.brain.output.scene.hisNeed}:{}),at:j.createdAt});}
  }
  return out.sort((a,b)=>b.at-a.at).slice(0,n);
}
export function answerLabel(store:Store,creatorId:string,id:string,conversationId:string,right:boolean,now:number){
  const a:LabelAnswer={id,creatorId,conversationId,right,at:now};store.put(KIND,id,a,creatorId);return a;
}
export function labelTrust(store:Store,creatorId:string){
  const last=store.all<LabelAnswer>(KIND,creatorId).sort((a,b)=>b.at-a.at).slice(0,TRUST_N),s=stat(last.filter(a=>a.right).length,last.length,TRUST_N);
  return {...s,trusted:s.state!=='collecting'&&(s.rate??0)>=TRUST};
}
/** What happened next, by label: transactional fans who bought within 48 h of their first message; time wasters who later spent. */
export function labelAuto(store:Store,creatorId:string,now:number){
  const cfg=store.get<Creator>('creator',creatorId)?.config??{},ls=load(store,creatorId).filter(x=>judgedChat(x.conv));
  const tr=ls.filter(l=>fanTypeOf(l,cfg).style==='transactional'),tw=ls.filter(l=>fanTypeOf(l,cfg).tier==='timewaster');
  return {transactional:{fans:tr.length,boughtWithin48h:tr.filter(l=>l.sales.some(s=>s.at-firstFanAt(l)<=2*DAY&&s.at<=now)).length},
    timewaster:{fans:tw.length,laterSpent:tw.filter(l=>l.sales.some(s=>s.at<=now)||(l.conv.fan.spentUsd??0)>0).length}};
}
