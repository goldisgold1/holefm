/** One-request fixed personal process. No network, bearer or public RPC. */
import {readSync,writeSync} from 'node:fs';
import net from 'node:net';
import http from 'node:http';
import https from 'node:https';
import {NativePersonalDatePort} from './port.mjs';
import {canonical,closed,fail} from '../task_bridge_candidate/self/common.mjs';
const MAX=190000,MAX_CALLBACKS=48;let pending=Buffer.alloc(0),sequence=0;
const deny=()=>{throw Object.assign(new Error('External calls disabled'),{code:'external_call_blocked',status:503});};
globalThis.fetch=deny;net.Socket.prototype.connect=deny;http.request=deny;http.get=deny;https.request=deny;https.get=deny;
console.log=()=>{};console.info=()=>{};console.warn=()=>{};
function line(){while(true){const end=pending.indexOf(10);if(end>=0){const raw=pending.subarray(0,end);pending=pending.subarray(end+1);if(raw.length>MAX)fail('private_protocol_invalid');return JSON.parse(raw.toString('utf8'));}
  if(pending.length>MAX)fail('private_protocol_invalid');const b=Buffer.alloc(8192),n=readSync(0,b,0,b.length,null);if(!n)fail('private_protocol_invalid');pending=Buffer.concat([pending,b.subarray(0,n)]);}}
function send(x){const raw=JSON.stringify(x)+'\n';if(Buffer.byteLength(raw)>MAX)fail('native_size_bound');writeSync(1,raw);}
function callback(op,args){if(++sequence>MAX_CALLBACKS)fail('private_protocol_invalid');const id=sequence;send({kind:'callback',id,op,args});const r=line();closed(r,['kind','id','ok','data','code','status'],['kind','id','ok']);
  if(r.kind!=='callback_result'||r.id!==id)fail('private_protocol_invalid');if(r.ok!==true)fail(typeof r.code==='string'?r.code:'authority_unavailable','Private authority/source callback failed',Number.isInteger(r.status)?r.status:403);return r.data;}
try{
  const r=line();closed(r,['kind','op','identity','config','args']);if(r.kind!=='request')fail('private_protocol_invalid');closed(r.config,['selfApp','selfData','workspaceRoot','pins','syncEnabled','companyPins','companyEnabled'],['selfApp','selfData','workspaceRoot','pins','syncEnabled']);
  const i=r.identity,check=x=>{if(canonical(x)!==canonical(i))fail('authority_changed');};
  const port=new NativePersonalDatePort({...r.config,enabled:true,current:x=>{check(x);return callback('current',{});},nativeTeam:x=>{check(x);return callback('native_team',{});},sourceCurrent:(x,task_id)=>{check(x);return callback('source',{task_id});}});
  const a=r.args;let data;
  switch(r.op){
    case 'sync_context':closed(a,['packet','self_task_id']);data=await port.sync_context(i,a.packet,a.self_task_id);break;
    case 'sync_date':closed(a,['packet','mutation']);data=await port.sync_date(i,a.packet,a.mutation,proof=>callback('source_date_commit',proof));break;
    default:fail('private_protocol_invalid');
  }
  send({kind:'result',ok:true,data});
}catch(e){send({kind:'result',ok:false,code:typeof e?.code==='string'&&/^[a-z_]{1,80}$/.test(e.code)?e.code:'native_task_unavailable',status:Number.isInteger(e?.status)&&e.status>=400&&e.status<=599?e.status:503});process.exitCode=1;}
