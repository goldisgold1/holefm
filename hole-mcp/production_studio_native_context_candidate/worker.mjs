import fs from 'node:fs';
import {readSaved,captureCatalog} from './native_context.mjs';

let pending=Buffer.alloc(0);
function line(max=2000000){for(;;){const n=pending.indexOf(10);if(n>=0){const out=pending.subarray(0,n);pending=pending.subarray(n+1);if(out.length>max)throw Error('native_context_private_frame_bound');return JSON.parse(out.toString('utf8'));}const b=Buffer.alloc(8192),got=fs.readSync(0,b);if(!got)throw Error('native_context_parent_closed');pending=Buffer.concat([pending,b.subarray(0,got)]);if(pending.length>max)throw Error('native_context_private_frame_bound');}}
let sequence=0;
const rpc=body=>{const id=++sequence;fs.writeSync(1,JSON.stringify({id,...body})+'\n');const reply=line();if(reply.id!==id||reply.ok!==true)throw Error('native_context_original_proof_rejected');return reply.data;};
try{const c=line(),result=c.action==='read_saved'?await readSaved(c):await captureCatalog(c,rpc);fs.writeSync(1,JSON.stringify({op:'complete',result})+'\n');}
catch{fs.writeSync(1,JSON.stringify({op:'error',code:'native_studio_context_held'})+'\n');process.exitCode=1;}
