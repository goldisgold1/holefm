/** Gateway Node-reader branch for the saved-chat parity READ tools (2026-10-18). */
import {PinnedChatAccess} from './chat_parity_candidate/native.mjs';
import {ExistingChatAccess} from './chat_parity_candidate/current_access.mjs';
import {createChatDispatcher} from './chat_parity_candidate/dispatcher.mjs';
import {createHash} from 'node:crypto';
const READS=['chatting_saved_drafts','chatting_saved_draft_detail','chatting_fan_note_context'];
const TOOLS=[...READS,'chatting_custom_context','chatting_saved_draft_reject','chatting_fan_note_update','chatting_fan_nickname_update','chatting_custom_create','chatting_custom_status_update'];
const cache=new Map();
async function dispatcher(chatApp,config){
  const key=createHash('sha256').update(JSON.stringify(config)).digest('hex');
  if(!cache.has(key)){
    const access=await new PinnedChatAccess({chatApp,tenantDatabases:config.tenant_databases}).load();
    const current=new ExistingChatAccess({config,access,enabled:true});
    cache.clear();cache.set(key,createChatDispatcher({access,currentAccess:current,enabled:true,approvedTools:TOOLS}));
  }
  return cache.get(key);
}
export async function chatParityCall(op,a,chatApp){
  const d=await dispatcher(chatApp,a.config);
  if(op==='eligible')return d.eligible(a.authorization,a.name)===true;
  if(op==='call'){if(!TOOLS.includes(a.name)){const e=new Error('Chat parity write tools are not enabled');e.code='chat_parity_unavailable';e.status=403;throw e;}
    return d.call({name:a.name,arguments:a.arguments,authorization:a.authorization});}
  const e=new Error('Unknown chat parity operation');e.code='private_protocol_invalid';e.status=400;throw e;
}
