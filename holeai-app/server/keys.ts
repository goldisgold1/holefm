// Integration keys pasted in Settings → Connections (owner 2026-10-13: "add those settings into the app settings so I can just paste
// them in the app… this is meant to be a SaaS"). Each key is encrypted at rest (AES-256-GCM) with a master key kept in a file next
// to the data, never in the database, so a copied database or backup alone does not reveal them. A key is never sent back to the
// browser: only whether it is set and its last 4 characters. Integrations read keys on every use, so a pasted key works without a
// restart; the server's environment (.env) is only the fallback. Scopes (owner 2026-10-13: "stacked keys and wavespeed keys are
// expose for member so they use they own"; "Admins power… only me see it"): the workspace keys are the owner's and only the owner
// sees or changes them; a member pastes her own Stacked and WaveSpeed keys, sees only those, and never falls back to the owner's.
import {createCipheriv,createDecipheriv,randomBytes} from 'node:crypto';
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {dirname} from 'node:path';
import type {Store} from './store.ts';
import {coordinatedStore} from './production-native-writers.mjs';

export type KeyName='stacked'|'dropfans'|'wavespeed'|'telegram'|'fanvue1Id'|'fanvue1Secret'|'fanvue2Id'|'fanvue2Secret'|'fanvueRedirect';
export const KEY_SPECS:{name:KeyName;label:string;group:string;env:string;secret:boolean}[]=[
  {name:'stacked',label:'Stacked API key',group:'Stacked',env:'STACKED_API_KEY',secret:true},
  {name:'fanvue1Id',label:'Fanvue app 1 · client ID',group:'Fanvue',env:'FANVUE_1_CLIENT_ID',secret:false},
  {name:'fanvue1Secret',label:'Fanvue app 1 · client secret',group:'Fanvue',env:'FANVUE_1_CLIENT_SECRET',secret:true},
  {name:'fanvue2Id',label:'Fanvue app 2 · client ID',group:'Fanvue',env:'FANVUE_2_CLIENT_ID',secret:false},
  {name:'fanvue2Secret',label:'Fanvue app 2 · client secret',group:'Fanvue',env:'FANVUE_2_CLIENT_SECRET',secret:true},
  {name:'fanvueRedirect',label:'Fanvue redirect URI',group:'Fanvue',env:'FANVUE_REDIRECT_URI',secret:false},
  {name:'dropfans',label:'DropFans API key',group:'DropFans',env:'DROPFANS_API_KEY',secret:true},
  {name:'wavespeed',label:'WaveSpeed API key',group:'Generate',env:'WAVESPEED_API_KEY',secret:true},
  {name:'telegram',label:'Telegram bot token',group:'Telegram',env:'TELEGRAM_BOT_TOKEN',secret:true},
];
/** The keys a member brings herself; every other key is the owner's (admin) only. */
export const MEMBER_KEYS:KeyName[]=['stacked','wavespeed'];
/** Shown to members as coming soon (owner 2026-10-13: "Telegram, Stacked, Fanvue, Onlyfans… WIP… only stacked is built out"). */
export const MEMBER_SOON=['Telegram','Fanvue','OnlyFans'];
export const isKeyName=(x:string):x is KeyName=>KEY_SPECS.some(k=>k.name===x);
interface Sealed {iv:string;tag:string;data:string;last4:string;setAt:number}
export interface KeyStatus {name:KeyName;label:string;group:string;secret:boolean;source:'app'|'env'|'none';last4?:string;setAt?:number}

export class Keys {
  private master:Buffer;
  /** masterFile: where the master key lives (created on first use, owner-only); undefined = an in-memory key (tests). */
  constructor(private store:Store,masterFile?:string,private env:NodeJS.ProcessEnv=process.env){
    if(!masterFile){this.master=randomBytes(32);return;}
    if(existsSync(masterFile))this.master=Buffer.from(readFileSync(masterFile,'utf8').trim(),'base64');
    else{if(coordinatedStore(store))throw new Error('Production requires the existing key master; automatic provisioning is disabled');mkdirSync(dirname(masterFile),{recursive:true});this.master=randomBytes(32);writeFileSync(masterFile,this.master.toString('base64'),{mode:0o600});}
    if(this.master.length!==32)throw new Error('The keys master file is damaged');
  }
  private id(name:KeyName,scope='workspace'){return `key:${name}:${scope}`;}
  /** The workspace (owner) key: pasted in Settings, else the server environment. */
  get(name:KeyName):string|undefined {
    const sealed=this.store.get<Sealed>('secret',this.id(name));
    if(sealed)try{return this.open(sealed);}catch{/* sealed with another master key: fall back to the environment */}
    return this.env[KEY_SPECS.find(k=>k.name===name)!.env]?.trim()||undefined;
  }
  /** A member's own key (scope user:<id>); never the owner's. */
  getOwn(name:KeyName,userId:string):string|undefined {
    const sealed=this.store.get<Sealed>('secret',this.id(name,`user:${userId}`));
    if(!sealed)return undefined;try{return this.open(sealed);}catch{return undefined;}
  }
  set(name:KeyName,value:string,scope='workspace'){
    const v=value.trim();if(!v)throw new Error('Paste a value first');if(v.length>4000)throw new Error('That value is too long');
    const iv=randomBytes(12),c=createCipheriv('aes-256-gcm',this.master,iv),data=Buffer.concat([c.update(v,'utf8'),c.final()]);
    this.store.put('secret',this.id(name,scope),{iv:iv.toString('base64'),tag:c.getAuthTag().toString('base64'),data:data.toString('base64'),last4:v.slice(-4),setAt:Date.now()} satisfies Sealed,scope==='workspace'?'':scope);
  }
  remove(name:KeyName,scope='workspace'){this.store.remove('secret',this.id(name,scope));}
  /** What is set, never the value: the workspace's keys (with the environment fallback), or one member's own keys. */
  status(scope='workspace'):KeyStatus[] {
    const member=scope!=='workspace';
    return KEY_SPECS.filter(k=>!member||MEMBER_KEYS.includes(k.name)).map(k=>{
      const sealed=this.store.get<Sealed>('secret',this.id(k.name,scope));
      if(sealed)return {name:k.name,label:k.label,group:k.group,secret:k.secret,source:'app',last4:sealed.last4,setAt:sealed.setAt};
      const fromEnv=member?undefined:this.env[k.env]?.trim();
      return {name:k.name,label:k.label,group:k.group,secret:k.secret,source:fromEnv?'env':'none',...(fromEnv?{last4:fromEnv.slice(-4)}:{})};
    });
  }
  private open(s:Sealed):string {
    const d=createDecipheriv('aes-256-gcm',this.master,Buffer.from(s.iv,'base64'));d.setAuthTag(Buffer.from(s.tag,'base64'));
    return Buffer.concat([d.update(Buffer.from(s.data,'base64')),d.final()]).toString('utf8');
  }
}
