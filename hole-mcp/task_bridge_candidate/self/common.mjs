import {createHash} from 'node:crypto';
export const fail=(code,message=code,status=403)=>{throw Object.assign(new Error(message),{code,status});};
export const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
export const own=(x,k)=>Object.prototype.hasOwnProperty.call(x,k);
export const canonical=x=>JSON.stringify(x,(_k,v)=>object(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
export const sha=x=>createHash('sha256').update(typeof x==='string'||Buffer.isBuffer(x)?x:canonical(x)).digest('hex');
export const HEX=/^[a-f0-9]{64}$/;
export const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
export const ID=/^[A-Za-z0-9_.:@-]{1,160}$/;
export const SUBJECT=/^[a-z0-9_-]{1,64}\.[A-Za-z0-9-]{8,64}$/;
export function closed(x,keys,required=keys){
  if(!object(x)||Object.keys(x).some(k=>!keys.includes(k))||required.some(k=>!own(x,k)))fail('invalid_arguments','Unsupported or missing field',400);
  return x;
}
export function text(x,max=500){if(typeof x!=='string'||!x.trim()||x.length>max||/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(x))fail('invalid_arguments','Invalid text',400);return x;}
export function assertIdentity(i){
  if(!object(i)||!SUBJECT.test(i.subject??'')||i.subject!==`${i.tenant}.${i.user_id}`||!UUID.test(i.account_id??'')||
    !ID.test(i.client_id??'')||!ID.test(i.grant_id??'')||!Array.isArray(i.scopes)||i.scopes.length>128||
    i.scopes.some(s=>typeof s!=='string'||s.length>80)||i.active!==true)fail('authority_unavailable','Verified current subject, original grant and client are required');
  return i;
}
export function sameAuthority(a,b){assertIdentity(b);if(canonical([a.tenant,a.subject,a.user_id,a.account_id,a.client_id,a.grant_id,[...a.scopes].sort()])!==
  canonical([b.tenant,b.subject,b.user_id,b.account_id,b.client_id,b.grant_id,[...b.scopes].sort()]))fail('authority_changed','The original task authority changed');}
export const requireScope=(i,s)=>{if(!i.scopes.includes(s))fail('insufficient_scope',`Requires ${s}`);};
export function packet(p,i){
  const keys=['schema','tenant','task_id','canonical_source_key','holefmRef','source_revision','team_revision','title','details','status','source_eligible','scheduled_date','planned_week_start','owner'];
  closed(p,keys);closed(p.owner,['login','user_id','subject']);
  if(p.schema!=='marketing-self-task.v1'||p.tenant!==i.tenant||!/^wp_[a-f0-9]{24}$/.test(p.task_id??'')||p.holefmRef!==`plan:${p.task_id}`||
    !HEX.test(p.source_revision??'')||!HEX.test(p.team_revision??'')||typeof p.source_eligible!=='boolean'||
    !['planned','in_progress','blocked','waiting','done','cancelled'].includes(p.status)||
    !(p.owner.user_id===null&&p.owner.subject===null||p.owner.subject===`${i.tenant}.${p.owner.user_id}`&&SUBJECT.test(p.owner.subject??''))||
    !(p.owner.login===null||p.owner.login===''||ID.test(p.owner.login??'')))fail('source_packet_invalid','Current authoritative Marketing task binding is required',409);
  text(p.canonical_source_key,400);text(p.title,500);
  if(typeof p.details!=='string'||p.details.length>8000)fail('source_packet_invalid','Task details exceed the bounded source contract',409);
  return p;
}
export function mutationArgs(a,kind){
  const fields=kind==='link'?['scope','expected_revision','request_id','reason']:['self_task_id','deadline','plannedWeekStart','assignee_member_id','expected_revision','request_id','reason'];
  closed(a,fields,kind==='link'?fields:['self_task_id','expected_revision','request_id','reason']);
  if(!HEX.test(a.expected_revision??'')||!ID.test(a.request_id??''))fail('invalid_arguments','A current revision and bounded request ID are required',400);
  text(a.reason,500);
  if(kind==='link'&&!['personal','company'].includes(a.scope)||kind==='plan'&&!ID.test(a.self_task_id??''))fail('invalid_arguments','Invalid task or scope',400);
  if(kind==='plan'&&!['deadline','plannedWeekStart','assignee_member_id'].some(k=>own(a,k)))fail('invalid_arguments','Choose a due date, week or Company assignee',400);
  if(own(a,'assignee_member_id')&&!/^member_[a-f0-9]{32}$/.test(a.assignee_member_id??''))fail('invalid_arguments','Use a verified Company member identifier',400);
  return a;
}
export const revision=(identity,wrapper,hub,memberRevision)=>sha({subject:identity.subject,account_id:identity.account_id,wrapper:wrapper??null,hub:hub??null,memberRevision});
export function publicTask(w){
  if(!w)return null;
  const v=w.values??{};
  return {self_task_id:String(w.recordId??v.id),title:String(v.title??'').slice(0,500),status:String(v.status??''),
    scope:v.companyScope==='company'?'company':'personal',archived:w.archived===true,deadline:v.deadline??null,plannedWeekStart:v.plannedWeekStart??null,
    assigneeDeviceIds:Array.isArray(v.assigneeDeviceIds)?v.assigneeDeviceIds.filter(x=>typeof x==='string').slice(0,32):[],
    holefmRef:typeof v.holefmRef==='string'?v.holefmRef:null,canonical_source_key:typeof v.holefmCanonicalSourceKey==='string'?v.holefmCanonicalSourceKey:null,
    calendar_action_performed:false};
}
