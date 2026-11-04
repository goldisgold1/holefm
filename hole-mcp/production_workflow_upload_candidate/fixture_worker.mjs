// Disposable synthetic transport only. Production worker never selects it.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import {serve} from './runtime_worker.mjs';
globalThis.fetch=()=>{throw Error('real_network_forbidden');};
await serve({fetchImpl:async(url,init)=>{
 assert.equal(url,'https://api.wavespeed.ai/api/v3/media/upload/binary');assert.equal(init.method,'POST');assert.equal(init.redirect,'error');
 assert.equal(init.headers.Authorization,'Bearer fixture-owner-upload-key-only');
 const values=[...init.body.entries()];assert.equal(values.length,1);assert.equal(values[0][0],'file');
 const file=values[0][1],raw=Buffer.from(await file.arrayBuffer());assert.ok(raw.length>0);
 fs.appendFileSync(process.env.WORKFLOW_FIXTURE_LOG,JSON.stringify({name:file.name,mime:file.type,bytes:raw.length,sha256:createHash('sha256').update(raw).digest('hex')})+'\n');
 if(process.env.WORKFLOW_FIXTURE_MODE==='lost')throw Error('synthetic_post_received_reply_lost');
 if(process.env.WORKFLOW_FIXTURE_MODE==='delayed')await new Promise(r=>setTimeout(r,250));
 const host=process.env.WORKFLOW_FIXTURE_MODE==='bad_host'?'unapproved.example.net':'uploads.example.org';
 return new Response(JSON.stringify({data:{download_url:'https://'+host+'/workflow/'+file.name}}),{status:200,headers:{'Content-Type':'application/json'}});
}});
