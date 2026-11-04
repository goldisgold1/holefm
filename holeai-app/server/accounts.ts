import {withNativeAdmissionSync} from './production-native-writers.mjs';
// Accounts (owner 2026-10-12: "create an account infrastructure; my girlfriend also has an account"). The owner has every mode;
// a member (his girlfriend) has only the modes he gives her, Self Transcendence by default, and her own private data. The old single
// operator password becomes the owner account, so signing in with just the password keeps working. Phone apps sign in with a
// device token (Bearer), revocable per device.
import {randomBytes,randomUUID,scryptSync,timingSafeEqual,createHash} from 'node:crypto';
import type {Store} from './store.ts';
import {BASICS,creatorInPath,scopeFor,type Permission,type TeamRole} from './scopes.ts';

export const MODES=['chatting','marketing','generate','self'] as const;
export type Mode=typeof MODES[number];
/** Team roles (owner 2026-10-12, Employee Management): each is a set of modes, and whether money pages (earnings, payments, revenue) show. */
export const ROLES={coo:{label:'COO',modes:['chatting','marketing','generate','self'],revenue:true},manager:{label:'Manager',modes:['chatting','generate','self'],revenue:true},
  chatter:{label:'Chatter',modes:['chatting'],revenue:false},personal:{label:'Personal',modes:['self'],revenue:false}} as const satisfies Record<string,{label:string;modes:readonly Mode[];revenue:boolean}>;
export type RoleKey=keyof typeof ROLES;
export const ROLE_KEYS=Object.keys(ROLES) as RoleKey[];
export interface User {id:string;username:string;name:string;role:'owner'|'member';modes:Mode[];salt:string;hash:string;createdAt:number;disabled?:boolean;
  /** Their team role; none = modes ticked by hand, money pages shown. */
  title?:RoleKey;
  /** Employee Management (the dashboard's Team page, 2026-10-13): its role, its permission keys (what the server lets the account
   *  open, server/scopes.ts), the creators assigned (empty = all), commission, email, the invite link state, and removed (kept, never
   *  deleted, for the history). */
  teamRole?:TeamRole;permissions?:Permission[];accountIds?:string[];commissionRate?:number;email?:string;
  invite?:{hash?:string;expires?:number;status:'none'|'pending'|'accepted'};removed?:boolean}
export interface DeviceToken {id:string;key:string;userId:string;name:string;createdAt:number;lastUsedAt?:number}
export interface Session {expires:number;csrf:string;userId?:string;key?:string}
export type PublicUser=Pick<User,'id'|'username'|'name'|'role'|'modes'|'title'|'teamRole'|'permissions'|'accountIds'>;

const digest=(s:string)=>createHash('sha256').update(s).digest('hex');
const hashOf=(password:string,salt:string)=>scryptSync(password,salt,64);
export const publicUser=(u:User):PublicUser=>({id:u.id,username:u.username,name:u.name,role:u.role,modes:u.role==='owner'?[...MODES]:u.modes,...(u.title?{title:u.title}:{}),
  ...(u.role!=='owner'&&u.permissions?{teamRole:u.teamRole,permissions:[...u.permissions],accountIds:[...(u.accountIds??[])]}:{})});
export const users=(store:Store)=>store.all<User>('user');
export const owner=(store:Store)=>users(store).find(u=>u.role==='owner');
export const userById=(store:Store,id:string|undefined)=>id?store.get<User>('user',id):undefined;
const USERNAME=/^[a-z0-9][a-z0-9._-]{1,31}$/;

/** The owner account, made from the operator password the first time (same salt and hash, so the same password signs in). */
/** The owner's own sign-in name, hard to guess (owner 2026-10-13: "create an account for me like owner.randomID"). */
const ownerName=()=>`owner.${randomBytes(4).toString('hex').slice(0,6)}`;
export function ensureOwner(store:Store){
  return withNativeAdmissionSync(store,()=>{
    const found=owner(store);
    // The plain "owner" name becomes owner.<random> once; the password stays the same.
    if(found&&found.username==='owner'){const named={...found,username:ownerName()};store.put('user',named.id,named);store.audit('owner_username_set',{});return named;}
    if(found)return found;
    const operator=store.get<{salt:string;hash:string}>('secret','operator');if(!operator)return undefined;
    const u:User={id:randomUUID(),username:ownerName(),name:'Owner',role:'owner',modes:[...MODES],salt:operator.salt,hash:operator.hash,createdAt:Date.now()};
    store.put('user',u.id,u);store.audit('owner_account_created',{});return u;
  });
}
/** Username + password, or just the password for the owner (how the dashboard signed in before accounts). */
export function verify(store:Store,username:string|undefined,password:string):User|undefined{
  const name=username?.trim().toLowerCase(),u=name?users(store).find(x=>x.username===name):ensureOwner(store);
  if(!u||u.disabled||u.removed)return undefined;
  const ok=timingSafeEqual(Buffer.from(u.hash,'hex'),hashOf(password,u.salt));
  return ok?u:undefined;
}
export function createMember(store:Store,input:{username:string;name:string;password:string;modes?:Mode[];title?:RoleKey}):PublicUser{
  return withNativeAdmissionSync(store,()=>{
    const username=input.username.trim().toLowerCase();
    if(!USERNAME.test(username))throw new Error('Username: 2–32 letters, numbers, dots, dashes or underscores');
    if(users(store).some(u=>u.username===username))throw new Error('That username is taken');
    if(input.password.length<12)throw new Error('Password: at least 12 characters');
    const salt=randomBytes(16).toString('hex'),modes=[...new Set(input.modes?.length?input.modes:input.title?ROLES[input.title].modes:['self' as Mode])];
    const u:User={id:randomUUID(),username,name:input.name.trim()||username,role:'member',modes,salt,hash:hashOf(input.password,salt).toString('hex'),createdAt:Date.now(),...(input.title?{title:input.title}:{})};
    store.put('user',u.id,u);store.audit('account_created',{userId:u.id,modes});return publicUser(u);
  });
}
export function updateUser(store:Store,id:string,patch:{name?:string;modes?:Mode[];disabled?:boolean;password?:string;title?:RoleKey|null}):PublicUser{
  return withNativeAdmissionSync(store,()=>{
    const u=userById(store,id);if(!u)throw new Error('Account not found');
    if(u.role==='owner'&&(patch.disabled||patch.modes||patch.title))throw new Error('The owner account always has every mode and cannot be switched off');
    if(patch.password!==undefined){if(patch.password.length<12)throw new Error('Password: at least 12 characters');u.salt=randomBytes(16).toString('hex');u.hash=hashOf(patch.password,u.salt).toString('hex');}
    if(patch.name!==undefined)u.name=patch.name.trim()||u.name;
    if(patch.modes)u.modes=[...new Set(patch.modes)];
    // A role sets its modes; ticking modes by hand afterwards keeps the role's money rule.
    if(patch.title===null)delete u.title;else if(patch.title){u.title=patch.title;if(!patch.modes)u.modes=[...ROLES[patch.title].modes];}
    if(patch.disabled!==undefined)u.disabled=patch.disabled;
    store.put('user',u.id,u);
    // A password change or switching an account off signs it out everywhere (its sessions and device tokens).
    if(patch.password!==undefined||patch.disabled){for(const s of store.all<Session>('session'))if(s.userId===u.id&&s.key)store.remove('session',s.key);for(const d of devices(store,u.id))store.remove('device_token',d.key);}
    store.audit('account_updated',{userId:u.id,fields:Object.keys(patch)});return publicUser(u);
  });
}

/** A new device token for a phone app: shown once, stored only as its hash. */
export function createDevice(store:Store,userId:string,name:string){
  return withNativeAdmissionSync(store,()=>{
    const token=`hd_${randomBytes(32).toString('hex')}`,d:DeviceToken={id:randomUUID(),key:digest(token),userId,name:name.trim().slice(0,60)||'Phone',createdAt:Date.now()};
    store.put('device_token',d.key,d);store.audit('device_token_created',{userId,deviceId:d.id});return {token,device:{id:d.id,name:d.name,createdAt:d.createdAt}};
  });
}
export function deviceFor(store:Store,token:string|undefined){
  return withNativeAdmissionSync(store,()=>{
    if(!token?.startsWith('hd_'))return undefined;
    const key=digest(token),d=store.get<DeviceToken>('device_token',key);if(!d)return undefined;
    if(!d.lastUsedAt||Date.now()-d.lastUsedAt>3600_000){d.lastUsedAt=Date.now();store.put('device_token',key,d);}
    return d;
  });
}
export const devices=(store:Store,userId:string)=>store.all<DeviceToken>('device_token').filter(d=>d.userId===userId);
export const publicDevice=(d:DeviceToken)=>({id:d.id,name:d.name,createdAt:d.createdAt,lastUsedAt:d.lastUsedAt});
export function revokeDevice(store:Store,userId:string,deviceId:string){
  return withNativeAdmissionSync(store,()=>{
    const d=devices(store,userId).find(x=>x.id===deviceId);if(!d)throw new Error('Device not found');
    store.remove('device_token',d.key);store.audit('device_token_revoked',{userId,deviceId});return {ok:true};
  });
}

/** What a member may open: her own account, sign-in, and the API of each mode she has (Self Transcendence: /api/self). */
const MODE_API:Record<Mode,RegExp|undefined>={self:/^\/api\/self(\/|$|\?)/,chatting:/^\/api\/(?!(?:self|marketing|generate)(?:\/|$|\?))/,marketing:/^\/api\/marketing(\/|$|\?)/,generate:/^\/api\/generate(\/|$|\?)/};
/** The owner's settings, whatever modes a member has (owner 2026-10-13, team accounts): accounts, the AI key and spend limits, prompts,
 *  the stop switch, the platforms' live switches and connections, dev tools; and changes to her persona, scripts and prices. */
const ADMIN_ONLY=/^\/api\/(?:users|provider|prompts|control|stacked\/config|stacked\/sync|telegram\/config|telegram\/vault-sync|fanvue|development|reference|sensitive-words|preferences|clock)(?:\/|$)/;
const ADMIN_WRITES=/^\/api\/creators(?:\/|$)/;
/** Whatever an employee's scopes say: accounts, the AI key and limits, prompts, the stop switch, live switches and connections. */
const OWNER_ONLY=/^\/api\/(?:users|provider|prompts|control|stacked\/config|stacked\/sync|telegram\/config|fanvue|development|reference|clock)(?:\/|$)/;
export function allowed(user:PublicUser,url:string,method='GET'){
  if(user.role==='owner')return true;
  const path=url.split('?')[0];
  // Managed in Employee Management: its permission keys decide (server/scopes.ts), on her assigned creators only.
  if(user.permissions){
    if(OWNER_ONLY.test(path))return false;
    if(BASICS.test(path))return true;
    if(user.modes.some(m=>m!=='chatting'&&MODE_API[m]?.test(path)))return true;
    const need=scopeFor(path,method);if(!need||!need.some(p=>user.permissions!.includes(p)))return false;
    const creator=creatorInPath(path);return !creator||!user.accountIds?.length||user.accountIds.includes(decodeURIComponent(creator));
  }
  if(ADMIN_ONLY.test(path)||(method!=='GET'&&ADMIN_WRITES.test(path)))return false;
  if(/^\/api\/(me|auth\/(status|logout|verify|devices(\/[^/]+)?))$/.test(path))return true;
  // Her own connection keys (Stacked, WaveSpeed); the routes keep her to those.
  if(/^\/api\/keys(\/[a-zA-Z0-9]+(\/test)?)?$/.test(path))return true;
  if(user.title&&!ROLES[user.title]?.revenue&&MONEY.test(path))return false;
  return user.modes.some(m=>MODE_API[m]?.test(path));
}
/** Money pages a role without revenue never opens: earnings, payments, spend and the Learning report's revenue. */
const MONEY=/^\/api\/(?:learning|stacked\/c\/[^/]+\/(?:insights|transactions|dash\/spend))(?:\/|$)/;

/** Which mode an address belongs to on the shared domain (ai.holeacquisition.com/marketing, /generate, /self; the rest is Chatting). */
export function modeOfPath(uri:string):Mode{const p=uri.split('?')[0];return /^\/marketing(\/|$)/.test(p)?'marketing':/^\/generate(\/|$)/.test(p)?'generate':/^\/self(\/|$)/.test(p)?'self':'chatting';}
