// Chat loop proposals (plan Task 12, split out so the doctor can raise them): things only Vincent may approve on the weekly page.
// Approving records the decision; it applies nothing by itself (guards, persona facts, prices outside $10-$80, code changes are
// made by a person or a build session afterwards). The one exception is 'old_queue', handled in weekly.ts.
import {randomUUID} from 'node:crypto';
import type {Store} from '../store.ts';
import {recordChange} from './changelog.ts';

export type ProposalKind='guard'|'persona_fact'|'price'|'setting'|'old_queue'|'code';
export interface Proposal {id:string;creatorId:string;kind:ProposalKind;title:string;why:string;evidence:string;layer?:string;status:'open'|'approved'|'declined';at:number;decidedAt?:number}
const KIND='chat_proposal';

export function propose(store:Store,p:Omit<Proposal,'id'|'status'|'at'>&{at?:number}):Proposal {
  const x:Proposal={...p,id:randomUUID(),status:'open',at:p.at??Date.now()};store.put(KIND,x.id,x,p.creatorId);return x;
}
export const proposalsOf=(store:Store,creatorId:string)=>store.all<Proposal>(KIND,creatorId).sort((a,b)=>a.at-b.at);
export const openProposals=(store:Store,creatorId:string)=>proposalsOf(store,creatorId).filter(p=>p.status==='open');

export function decide(store:Store,id:string,approve:boolean,now:number):Proposal {
  const p=store.get<Proposal>(KIND,id);if(!p)throw new Error('Proposal not found');if(p.status!=='open')throw new Error('Already decided');
  const next:Proposal={...p,status:approve?'approved':'declined',decidedAt:now};store.put(KIND,id,next,p.creatorId);
  if(approve)recordChange(store,{at:now,creatorId:p.creatorId,kind:'human_approved',variable:`proposal:${p.kind}`,by:'owner',reason:p.title});
  store.audit(approve?'chat_loop_proposal_approved':'chat_loop_proposal_declined',{kind:p.kind},p.creatorId);
  return next;
}
