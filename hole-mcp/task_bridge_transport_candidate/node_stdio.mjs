/** Fixed one-request private pipe; no listening socket, route or credential. */
import {readSync,writeSync} from 'node:fs';
import net from 'node:net';
import http from 'node:http';
import https from 'node:https';
import {NativeSelfPort} from './overlay/port.mjs';
import {canonical,closed,fail} from '../task_bridge_candidate/self/common.mjs';

const MAX=190000,MAX_CALLBACKS=48;
let pending=Buffer.alloc(0),sequence=0,request;
const deny=()=>{throw Object.assign(new Error('External calls are disabled for the task bridge'),{code:'external_call_blocked',status:503});};
globalThis.fetch=deny;net.Socket.prototype.connect=deny;http.request=deny;http.get=deny;https.request=deny;https.get=deny;
console.log=()=>{};console.info=()=>{};console.warn=()=>{};
function line(){
  while(true){
    const end=pending.indexOf(10);
    if(end>=0){const raw=pending.subarray(0,end);pending=pending.subarray(end+1);if(raw.length>MAX)fail('private_protocol_invalid');return JSON.parse(raw.toString('utf8'));}
    if(pending.length>MAX)fail('private_protocol_invalid');
    const buffer=Buffer.alloc(8192),n=readSync(0,buffer,0,buffer.length,null);
    if(!n)fail('private_protocol_invalid','Private callback ended',503);
    pending=Buffer.concat([pending,buffer.subarray(0,n)]);
  }
}
function send(value){const wire=JSON.stringify(value)+'\n';if(Buffer.byteLength(wire)>MAX)fail('native_size_bound');writeSync(1,wire);}
function callback(op,args){
  if(++sequence>MAX_CALLBACKS)fail('private_protocol_invalid');
  const id=sequence;send({kind:'callback',id,op,args});const r=line();
  closed(r,['kind','id','ok','data','code','status'],['kind','id','ok']);
  if(r.kind!=='callback_result'||r.id!==id)fail('private_protocol_invalid');
  if(r.ok!==true)fail(typeof r.code==='string'?r.code:'authority_unavailable','The current native authority/source check failed',Number.isInteger(r.status)?r.status:403);
  return r.data;
}
try{
  request=line();closed(request,['kind','op','identity','config','args']);
  if(request.kind!=='request')fail('private_protocol_invalid');
  closed(request.config,['selfApp','selfData','workspaceRoot','pins']);
  const identity=request.identity;
  const port=new NativeSelfPort({...request.config,enabled:true,
    current:i=>{if(canonical(i)!==canonical(identity))fail('authority_changed');return callback('current',{});},
    nativeTeam:i=>{if(canonical(i)!==canonical(identity))fail('authority_changed');return callback('native_team',{});},
    sourceCurrent:(i,task_id)=>{if(canonical(i)!==canonical(identity))fail('authority_changed');return callback('source',{task_id});}});
  const a=request.args;let data;
  switch(request.op){
    case 'context':closed(a,['packet']);data=await port.context(identity,a.packet);break;
    case 'task_context':closed(a,['self_task_id']);data=await port.task_context(identity,a.self_task_id);break;
    case 'link':closed(a,['packet','mutation']);data=await port.link(identity,a.packet,a.mutation);break;
    case 'assignees':closed(a,['team']);data=await port.assignees(identity,a.team);break;
    case 'plan':closed(a,['packet','team','mutation']);data=await port.plan(identity,a.packet,a.team,a.mutation);break;
    default:fail('private_protocol_invalid','Unsupported private operation',400);
  }
  send({kind:'result',ok:true,data});
}catch(e){
  const code=typeof e?.code==='string'&&/^[a-z_]{1,80}$/.test(e.code)?e.code:'native_task_unavailable';
  const status=Number.isInteger(e?.status)&&e.status>=400&&e.status<=599?e.status:503;
  send({kind:'result',ok:false,code,status});process.exitCode=1;
}
