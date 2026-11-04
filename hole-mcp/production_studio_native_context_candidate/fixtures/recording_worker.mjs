// TEST ONLY: fixed no-network transport injection, never an allowed live worker.
import fs from 'node:fs';
import {captureCatalog} from '../native_context.mjs';
let pending=Buffer.alloc(0),sequence=0;
function line(){for(;;){const i=pending.indexOf(10);if(i>=0){const row=pending.subarray(0,i);pending=pending.subarray(i+1);return JSON.parse(row.toString('utf8'));}const b=Buffer.alloc(8192),n=fs.readSync(0,b);if(!n)throw Error('parent closed');pending=Buffer.concat([pending,b.subarray(0,n)]);if(pending.length>2000000)throw Error('frame bound');}}
const rpc=body=>{const id=++sequence;fs.writeSync(1,JSON.stringify({id,...body})+'\n');const reply=line();if(reply.id!==id||reply.ok!==true)throw Error('proof denied');return reply.data;};
globalThis.fetch=()=>{throw Error('Network forbidden in fixture');};
try{
  const c=line();
  const result=await captureCatalog(c,rpc,{fetchImpl:async(url,init)=>{
    if(url!=='https://api.wavespeed.ai/api/v3/models'||init.method||init.body)throw Error('only synthetic models GET allowed');
    return new Response(JSON.stringify({code:200,data:[{model_id:'fixture/video',name:'Synthetic native model',type:'video',base_price:.25,api_schema:{api_schemas:[{api_path:'/fixture/video',request_schema:{properties:{duration:{type:'integer',minimum:1,maximum:10},video:{type:'string',format:'uri'}},required:['duration','video']}}]}}]}));
  }});
  fs.writeSync(1,JSON.stringify({op:'complete',result})+'\n');
}catch{fs.writeSync(1,JSON.stringify({op:'error',code:'synthetic_capture_held'})+'\n');process.exitCode=1;}
