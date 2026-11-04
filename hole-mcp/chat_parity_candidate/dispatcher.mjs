/** Private original-request adapter. No public listener, env or credentials. */
import {ChatParityService} from './service.mjs';
import {ExistingChatAccess} from './current_access.mjs';
import {TOOLS,fail} from './contract.mjs';
export function createChatDispatcher({access,currentAccess,enabled=false,approvedTools=[]}={}){
  if(!(currentAccess instanceof ExistingChatAccess)||currentAccess.access!==access)fail('current_native_authority_required',503);
  const approved=new Set(approvedTools);
  return Object.freeze({
    eligible(authorization,name){return enabled===true&&approved.has(name)&&currentAccess.eligible(authorization,name);},
    call(request){
      if(enabled!==true)fail('chat_parity_disabled');
      if(!request||typeof request!=='object'||Array.isArray(request)||Object.keys(request).some(k=>!['name','arguments','authorization'].includes(k))||typeof request.name!=='string'||!TOOLS.some(t=>t.name===request.name)||!approved.has(request.name)||typeof request.authorization!=='string'||Buffer.byteLength(JSON.stringify(request))>64000)fail('invalid_private_request',400);
      return new ChatParityService({access,current:currentAccess.forBearer(request.authorization),enabled:true,approvedTools:[request.name]}).call(request.name,request.arguments);
    },
    response(request){
      try{return {ok:true,data:this.call(request)};}
      catch(error){return {ok:false,code:typeof error.code==='string'&&/^[a-z_]{1,80}$/.test(error.code)?error.code:'native_chat_rejected',status:Number.isInteger(error.status)&&error.status>=400&&error.status<=599?error.status:503,error:'The current scoped native saved-chat operation was rejected'};}
    },
  });
}
