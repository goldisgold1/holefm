/** Synthetic fixture worker only. This is not an MCP entrypoint. */
import {resolve} from 'node:path';
import {PinnedChatAccess} from './native.mjs';
import {ChatParityService} from './service.mjs';
import {TOOLS} from './contract.mjs';
import {grant} from './fixture.mjs';
const [dbPath,revision,request]=process.argv.slice(2);
const access=await new PinnedChatAccess({chatApp:resolve('_inspect/holeai'),tenantDatabases:{main:resolve(dbPath)}}).load();
const service=new ChatParityService({access,current:grant,enabled:true,approvedTools:TOOLS.map(t=>t.name)});
try{const result=service.call('chatting_saved_draft_reject',{creator_id:'c1',job_id:'j1',expected_revision:revision,request_id:request,reason:'Fixture race'});process.stdout.write(JSON.stringify({ok:true,replayed:result.replayed})+'\n');}
catch(e){process.stdout.write(JSON.stringify({ok:false,code:e.code??'unclassified'})+'\n');}
