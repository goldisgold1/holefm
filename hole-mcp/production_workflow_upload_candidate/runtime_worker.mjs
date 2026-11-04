// Fixed private child protocol. No bearer, route, callable expression or listener.
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
import {runWorkflowOriginals} from './native_upload.mjs';
export function serve(options={}){
 let sequence=0,buffer='';
 function read(){while(!buffer.includes('\n')){const b=Buffer.allocUnsafe(4096),n=fs.readSync(0,b,0,b.length,null);if(!n)throw Error('private_parent_pipe_closed');buffer+=b.subarray(0,n).toString('utf8');if(Buffer.byteLength(buffer)>131072)throw Error('private_parent_frame_bound');}const i=buffer.indexOf('\n'),line=buffer.slice(0,i);buffer=buffer.slice(i+1);return JSON.parse(line);}
 const write=v=>fs.writeSync(1,JSON.stringify(v)+'\n');
 function rpc(v){const id=++sequence;write({id,...v});const r=read();if(!r||Object.keys(r).sort().join('|')!=='data|id|ok'||r.id!==id||r.ok!==true)throw Error('private_original_proof_unavailable');return r.data;}
 return(async()=>{try{const c=read(),result=await runWorkflowOriginals(c,rpc,options);write({id:++sequence,op:'complete',result});}catch{write({id:++sequence,op:'error'});process.exitCode=1;}})();
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)await serve();
