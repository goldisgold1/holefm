import {withNativeAdmissionSync} from './production-native-writers.mjs';
// The real team behind the dashboard's Employee Management page (owner 2026-10-13: "remove placeholder team member and wire the
// team member up for real", "add team member account to employee management"). Employees are HoleAI accounts: the dashboard's role,
// permission keys (server/scopes.ts) and assigned creators; "Generate invite" makes a one-time link where the person picks a
// username and password; shifts come from real use of the dashboard, and messages and sales from what each person sent.
import {createHash,randomBytes,randomUUID,scryptSync} from 'node:crypto';
import type {Store} from './store.ts';
import type {Conversation} from '../shared/types.ts';
import {owner,userById,users,type Session,type User} from './accounts.ts';
import {ROLE_DEFAULTS,TEAM_ROLES,isPermission,type Permission,type TeamRole} from './scopes.ts';

const digest=(s:string)=>createHash('sha256').update(s).digest('hex');
const HOUR=3_600_000,DAY=24*HOUR,SHIFT_GAP=30*60_000,ON_SHIFT=15*60_000,INVITE_TTL=7*DAY;
const iso=(t:number|undefined)=>t?new Date(t).toISOString():null;
const slug=(s:string)=>s.toLowerCase().replace(/@.*$/,'').replace(/[^a-z0-9._-]+/g,'.').replace(/^[^a-z0-9]+|[.]+$/g,'').slice(0,24)||'member';

export type DashRole='owner'|TeamRole;
/** An account as the dashboard's Employee Management shows it (its own employee shape). */
export function employeeOf(u:User,creatorName:(id:string)=>string){
  const role:DashRole=u.role==='owner'?'owner':u.teamRole??'chatter',ids=u.accountIds??[];
  return {id:u.id,name:u.name,email:u.email??null,username:u.username,role,status:u.disabled?'inactive':'active',commissionRate:u.commissionRate??0,
    permissions:u.role==='owner'?[...ROLE_DEFAULTS.admin,'billing.manage']:u.permissions??ROLE_DEFAULTS[role as TeamRole]??[],assignedAccountIds:ids,assignedCreators:ids.map(creatorName),
    inviteStatus:u.role==='owner'?'accepted':u.invite?.status??'none',inviteUrl:null,created_at:iso(u.createdAt)};
}
export const teamMembers=(store:Store)=>users(store).filter(u=>!u.removed&&(u.role==='owner'||!!u.permissions));

/** Add or change an employee (the dashboard's saveEmployee). A new one can sign in once the invite link is used. */
export function saveEmployee(store:Store,input:{id?:string;name?:string;email?:string|null;role?:string;status?:string;commissionRate?:number;permissions?:string[];accountIds?:string[]}){
  return withNativeAdmissionSync(store,()=>{
    const role=(TEAM_ROLES as readonly string[]).includes(input.role??'')?input.role as TeamRole:'chatter';
    const perms=(input.permissions?.length?input.permissions:ROLE_DEFAULTS[role]).filter(isPermission) as Permission[];
    const existing=input.id?userById(store,input.id):undefined;
    if(existing?.role==='owner'){
      // The owner keeps every permission; only the name and email are hers to change here.
      const u={...existing,name:input.name?.trim()||existing.name,email:input.email?.trim()||existing.email};store.put('user',u.id,u);return u;
    }
    if(existing){
      const u:User={...existing,name:input.name?.trim()||existing.name,email:input.email===undefined?existing.email:input.email?.trim()||undefined,teamRole:role,permissions:perms,
        accountIds:input.accountIds??existing.accountIds??[],commissionRate:Math.max(0,Math.min(100,Number(input.commissionRate??existing.commissionRate??0))),
        disabled:input.status?input.status!=='active':existing.disabled,modes:[...new Set([...existing.modes,'chatting' as const])]};
      store.put('user',u.id,u);store.audit('employee_updated',{userId:u.id,role,permissions:perms.length,creators:u.accountIds?.length??0});
      if(u.disabled&&!existing.disabled)signOut(store,u.id);
      return u;
    }
    const name=input.name?.trim();if(!name)throw new Error('Name the employee first');
    const base=slug(input.email||name);let username=base,k=1;while(users(store).some(x=>x.username===username))username=`${base}${++k}`;
    // No password until the invite is used: a random one nobody knows.
    const salt=randomBytes(16).toString('hex'),hash=scryptSync(randomBytes(32).toString('hex'),salt,64).toString('hex');
    const u:User={id:randomUUID(),username,name,role:'member',modes:['chatting'],salt,hash,createdAt:Date.now(),teamRole:role,permissions:perms,accountIds:input.accountIds??[],
      commissionRate:Math.max(0,Math.min(100,Number(input.commissionRate??0))),...(input.email?.trim()?{email:input.email.trim()}:{}),invite:{status:'none'},disabled:input.status?input.status!=='active':false};
    store.put('user',u.id,u);store.audit('employee_added',{userId:u.id,role,permissions:perms.length});return u;
  });
}
function signOut(store:Store,userId:string){return withNativeAdmissionSync(store,()=>{for(const s of store.all<Session>('session'))if(s.userId===userId&&s.key)store.remove('session',s.key);});}
/** Remove from the team: signed out and switched off, kept (never deleted) so past shifts and sales still name them. */
export function removeEmployee(store:Store,id:string){
  return withNativeAdmissionSync(store,()=>{
    const u=userById(store,id);if(!u)throw new Error('Employee not found');if(u.role==='owner')throw new Error('The owner cannot be removed');
    store.put('user',u.id,{...u,removed:true,disabled:true,invite:{status:'none'}});signOut(store,u.id);store.audit('employee_removed',{userId:u.id});
  });
}
/** A one-time sign-up link (7 days): the person picks a username and password there. */
export function createInvite(store:Store,id:string,host:string){
  return withNativeAdmissionSync(store,()=>{
    const u=userById(store,id);if(!u||u.removed)throw new Error('Employee not found');if(u.role==='owner')throw new Error('The owner already has an account');
    const token=randomBytes(24).toString('base64url');
    store.put('user',u.id,{...u,invite:{hash:digest(token),expires:Date.now()+INVITE_TTL,status:'pending'}});store.audit('employee_invited',{userId:u.id});
    return {ok:true,url:`https://${host}/invite/${token}`};
  });
}
export function revokeInvite(store:Store,id:string){
  return withNativeAdmissionSync(store,()=>{
    const u=userById(store,id);if(!u)throw new Error('Employee not found');
    store.put('user',u.id,{...u,invite:{status:u.invite?.status==='accepted'?'accepted':'none'}});store.audit('employee_invite_revoked',{userId:u.id});return {ok:true};
  });
}
export function inviteFor(store:Store,token:string){
  const h=digest(token);return users(store).find(u=>!u.removed&&u.invite?.status==='pending'&&u.invite.hash===h&&(u.invite.expires??0)>Date.now());
}
/** The invite page's form: her username and password; the account switches on. */
export function acceptInvite(store:Store,token:string,input:{username:string;password:string}){
  return withNativeAdmissionSync(store,()=>{
    const u=inviteFor(store,token);if(!u)throw new Error('This invite link has expired or was used. Ask for a new one.');
    const username=input.username.trim().toLowerCase();
    if(!/^[a-z0-9][a-z0-9._-]{1,31}$/.test(username))throw new Error('Username: 2–32 letters, numbers, dots, dashes or underscores');
    if(users(store).some(x=>x.id!==u.id&&x.username===username))throw new Error('That username is taken');
    if(input.password.length<12)throw new Error('Password: at least 12 characters');
    const salt=randomBytes(16).toString('hex');
    store.put('user',u.id,{...u,username,salt,hash:scryptSync(input.password,salt,64).toString('hex'),invite:{status:'accepted'},disabled:false});
    store.audit('employee_joined',{userId:u.id});return {ok:true,username};
  });
}

/** Shifts from real use: a request after 30 quiet minutes starts one; on shift while active in the last 15 minutes. */
interface Shift {id:string;userId:string;clockIn:number;lastSeen:number}
const lastTouch=new Map<string,number>();
export function touchShift(store:Store,userId:string,now=Date.now()){
  if(now-(lastTouch.get(userId)??0)<60_000)return;lastTouch.set(userId,now);
  const open=store.all<Shift>('shift').filter(s=>s.userId===userId).sort((a,b)=>b.lastSeen-a.lastSeen)[0];
  if(open&&now-open.lastSeen<SHIFT_GAP)store.put('shift',open.id,{...open,lastSeen:now});
  else{const s:Shift={id:randomUUID(),userId,clockIn:now,lastSeen:now};store.put('shift',s.id,s);}
}
const shiftView=(s:Shift,u:User|undefined,now:number)=>({id:s.id,employeeId:s.userId,name:u?.name??'Former member',role:u?.role==='owner'?'owner':u?.teamRole??'chatter',
  clockIn:iso(s.clockIn),clockOut:now-s.lastSeen<ON_SHIFT?null:iso(s.lastSeen)});
export function shifts(store:Store,now=Date.now()){
  const all=store.all<Shift>('shift').sort((a,b)=>b.lastSeen-a.lastSeen),who=(id:string)=>userById(store,id);
  return {open:all.filter(s=>now-s.lastSeen<ON_SHIFT).map(s=>shiftView(s,who(s.userId),now)),recent:all.filter(s=>now-s.lastSeen>=ON_SHIFT).slice(0,20).map(s=>shiftView(s,who(s.userId),now))};
}

/** What a person sent from the dashboard (inbox, Telegram, PPVs), for their messages and sales. */
export function recordSend(store:Store,userId:string|undefined,detail:{conversationId?:string;messageId?:string;kind:string;price?:number;creatorId?:string}){
  if(!userId)return;const id=randomUUID();store.put('team_send',id,{id,userId,...detail,createdAt:Date.now()},detail.creatorId??'');
}
function windowOf(w:string,now:number):[number,number]{
  const today=new Date(now);today.setHours(0,0,0,0);const t=today.getTime();
  return w==='today'?[t,now]:w==='yesterday'?[t-DAY,t]:w==='week'?[now-7*DAY,now]:[now-30*DAY,now];
}
/** The dashboard's employee metrics, from real shifts and sends: hours, messages, PPV sales they sent, commission. */
export function teamMetrics(store:Store,w:string,now=Date.now()){
  const [from,to]=windowOf(w,now),open=new Set(shifts(store,now).open.map(s=>s.employeeId));
  const sends=store.createdSince<{createdAt:number;userId:string;conversationId?:string;messageId?:string;kind:string;price?:number}>(['team_send'],from).filter(a=>a.createdAt<to);
  const sold=(a:{conversationId?:string;messageId?:string})=>{if(!a.conversationId||!a.messageId)return 0;const c=store.get<Conversation>('conversation',a.conversationId);const o=c?.state.offers?.find(x=>x.messageId===a.messageId&&x.status==='unlocked');return o?o.price:0;};
  const employees=teamMembers(store).map(u=>{
    const hours=store.all<Shift>('shift').filter(s=>s.userId===u.id).reduce((h,s)=>h+Math.max(0,Math.min(s.lastSeen,to)-Math.max(s.clockIn,from)),0)/HOUR;
    const mine=sends.filter(a=>a.userId===u.id),ppvs=mine.filter(a=>a.kind==='ppv').map(sold).filter(v=>v>0),revenue=Math.round(ppvs.reduce((a,b)=>a+b,0));
    const rate=u.commissionRate??0,role=u.role==='owner'?'owner':u.teamRole??'chatter';
    return {id:u.id,name:u.name,role,commissionRate:rate,activeNow:open.has(u.id),hours:+hours.toFixed(1),messages:mine.length,revenue,sales:ppvs.length,ppv:revenue,tips:0,
      perHour:+(revenue/Math.max(1,hours)).toFixed(1),commission:Math.round(revenue*rate/100)};
  });
  return {window:w,employees,shifts:shifts(store,now).recent,totalAttributed:employees.reduce((a,e)=>a+e.revenue,0)};
}

/** The invite page (no sign-in needed): pick a username and password. */
export function invitePage(name:string|undefined){
  const body=name?`<h1>Join hole.fm</h1><p>Hi ${name.replace(/[<>&"]/g,'')}, pick how you sign in.</p>
<form id="f"><label>Username<input name="username" autocomplete="username" required minlength="2" maxlength="32" pattern="[a-zA-Z0-9][a-zA-Z0-9._-]{1,31}"></label>
<label>Password (12+ characters)<input name="password" type="password" autocomplete="new-password" required minlength="12"></label>
<button>Create my account</button><p id="m"></p></form>
<script>document.getElementById('f').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target),m=document.getElementById('m');m.textContent='…';
const r=await fetch('/api/auth/invite',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:location.pathname.split('/').pop(),username:f.get('username'),password:f.get('password')})});
const j=await r.json().catch(()=>({}));if(r.ok){m.textContent='Done. Sign in as '+j.username+'…';setTimeout(()=>location.href='/',1200);}else m.textContent=j.error||'Something went wrong';};</script>`
    :'<h1>Link expired</h1><p>This invite link has expired or was already used. Ask for a new one.</p>';
  return `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Join hole.fm</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#141414;color:#e1e4e8;font:15px 'TikTok Sans',system-ui,sans-serif}
form,h1,p{max-width:340px}main{width:min(360px,92vw);padding:28px;border:1px solid rgba(64,69,74,.8);border-radius:16px;background:#1a1a1a}h1{font-size:20px;margin:0 0 6px}
label{display:block;margin:14px 0 0;font-size:12px;color:#8b949e}input{display:block;width:100%;box-sizing:border-box;margin-top:6px;min-height:38px;padding:8px 12px;border-radius:10px;border:1px solid rgba(64,69,74,.9);background:rgba(49,54,59,.35);color:#e1e4e8;font:inherit;font-size:16px}
button{margin-top:18px;width:100%;min-height:38px;border:0;border-radius:10px;background:#e1e4e8;color:#24292e;font:inherit;font-weight:600;cursor:pointer}#m{font-size:13px;color:#8b949e}</style>
<main>${body}</main>`;
}
export const ownerOf=owner;
