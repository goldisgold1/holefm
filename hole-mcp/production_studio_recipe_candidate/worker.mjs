// Fixed private pure-planning child, not an MCP listener or provider process.
import {planStudio} from './planner.mjs';
globalThis.fetch=()=>{throw Error('studio_network_forbidden');};
let raw='';
try{
  for await(const chunk of process.stdin){raw+=chunk;if(Buffer.byteLength(raw)>1600000)throw Error('studio_capture_size_limit');}
  const input=JSON.parse(raw);
  if(!input||Object.keys(input).sort().join('|')!=='capture|request')throw Error('closed_studio_worker_required');
  process.stdout.write(JSON.stringify({ok:true,plan:await planStudio(input.request,input.capture)}));
}catch(error){
  const message=String(error.message??'studio_planning_failed');
  process.stdout.write(JSON.stringify({ok:false,error:/^[A-Za-z0-9_ .:-]{1,160}$/.test(message)?message:'studio_planning_failed'}));
  process.exitCode=1;
}
