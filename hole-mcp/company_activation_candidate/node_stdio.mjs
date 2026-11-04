/** One-request four-operation child. No bearer, network, SQL or filesystem tool. */
import {readSync,writeSync} from 'node:fs';
import net from 'node:net';import http from 'node:http';import https from 'node:https';
import {NativeCompanyPort} from './port.mjs';
import {canonical,closed,fail} from '../task_bridge_candidate/self/common.mjs';
const MAX=190000;let pending=Buffer.alloc(0),sequence=0;
const deny=()=>{throw Object.assign(new Error('External calls disabled'),{code:'external_call_blocked',status:503});};
globalThis.fetch=deny;net.Socket.prototype.connect=deny;http.request=deny;http.get=deny;https.request=deny;https.get=deny;
console.log=()=>{};console.info=()=>{};console.warn=()=>{};
function line(){while(true){const end=pending.indexOf(10);if(end>=0){const raw=pending.subarray(0,end);pending=pending.subarray(end+1);if(raw.length>MAX)fail('private_protocol_invalid');return JSON.parse(raw.toString('utf8'));}
  if(pending.length>MAX)fail('private_protocol_invalid');const b=Buffer.alloc(8192),n=readSync(0,b,0,b.length,null);if(!n)fail('private_protocol_invalid');pending=Buffer.concat([pending,b.subarray(0,n)]);}}
function send(value){const raw=JSON.stringify(value)+'\n';if(Buffer.byteLength(raw)>MAX)fail('native_size_bound');writeSync(1,raw);}
function callback(op,args){if(++sequence>48)fail('private_protocol_invalid');const id=sequence;send({kind:'callback',id,op,args});const row=line();closed(row,['kind','id','ok','data','code','status'],['kind','id','ok']);
  if(row.kind!=='callback_result'||row.id!==id)fail('private_protocol_invalid');if(row.ok!==true)fail(typeof row.code==='string'?row.code:'authority_unavailable','Private authority callback failed',Number.isInteger(row.status)?row.status:403);return row.data;}
try{
  const row=line();closed(row,['kind','op','identity','config','args']);if(row.kind!=='request')fail('private_protocol_invalid');
  closed(row.config,['selfApp','selfData','workspaceRoot','pins','companyEnabled']);
  const identity=row.identity,check=i=>{if(canonical(i)!==canonical(identity))fail('authority_changed');};
  const port=new NativeCompanyPort({...row.config,enabled:true,
    current:i=>{check(i);return callback('current',{});},nativeTeam:i=>{check(i);return callback('native_team',{});},
    sourceCurrent:(i,task_id)=>{check(i);return callback('source',{task_id});}});
  const a=row.args;let data;
  switch(row.op){
    case 'sharing_context':closed(a,['packet','self_task_id']);data=await port.sharing_context(identity,a.packet,a.self_task_id);break;
    case 'share':closed(a,['packet','mutation']);data=await port.share(identity,a.packet,a.mutation);break;
    case 'assign':closed(a,['packet','team','mutation']);data=await port.assign(identity,a.packet,a.team,a.mutation);break;
    case 'assignees':closed(a,['team']);data=await port.assignees(identity,a.team);break;
    case 'item_context':data=await port.item_context(identity,a);break;
    case 'item_share':data=await port.item_share(identity,a);break;
    case 'item_unshare':data=await port.item_unshare(identity,a);break;
    default:fail('private_protocol_invalid');
  }
  send({kind:'result',ok:true,data});
}catch(error){send({kind:'result',ok:false,code:typeof error?.code==='string'&&/^[a-z_]{1,80}$/.test(error.code)?error.code:'native_task_unavailable',status:Number.isInteger(error?.status)&&error.status>=400&&error.status<=599?error.status:503});process.exitCode=1;}
