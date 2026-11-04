/** One fixed private request. Original bearer and grant DB never enter Node. */
import {readSync,writeSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import {loadNative} from '../production_vault_candidate/native.mjs';
import {NativeVaultAdapter} from '../production_vault_candidate/vault.mjs';
import {NativeVaultOriginals} from '../production_vault_candidate/originals.mjs';
import {fixedPath,openReadOnlyStore} from '../production_vault_candidate/common.mjs';
import {TOOLS,validate,fail} from '../production_vault_candidate/contracts.mjs';
const MAX=190000,buffer=Buffer.alloc(65536);let used=0,position=0,sequence=0;
const closed=(v,keys)=>{if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).sort().join('\0')!==[...keys].sort().join('\0'))fail('private_protocol_invalid',503);};
function receive(){
 const chunks=[];let size=0;
 while(true){if(position===used){used=readSync(0,buffer,0,buffer.length,null);position=0;if(!used)fail('private_protocol_closed',503);}
  const end=buffer.indexOf(10,position),stop=end<0?used:end+1,part=buffer.subarray(position,stop);size+=part.length;if(size>MAX)fail('private_frame_bound',413);chunks.push(Buffer.from(part));position=stop;
  if(end>=0){let value;try{value=JSON.parse(Buffer.concat(chunks).toString('utf8'));}catch{fail('private_protocol_invalid',503);}return value;}
 }
}
function send(row){const bytes=Buffer.from(JSON.stringify(row)+'\n');if(bytes.length>MAX)fail('private_frame_bound',413);writeSync(1,bytes);}
let ro,store,handle;
try{
 const input=receive();closed(input,['schema','op','identity','name','arguments','config','admission_held']);
 if(input.schema!=='native-vault-private.v1'||!['call','original'].includes(input.op)||!TOOLS[input.name])fail('private_protocol_invalid',503);
 validate(TOOLS[input.name].inputSchema,input.arguments);
 const c=input.config;closed(c,['sourceRoot','dependencyRoot','parserRoot','nativeDatabase','mediaRoot','binding','writeEnabled','originalsEnabled','maxOriginalBytes']);
 if(!c.binding||c.binding.tenant!==input.identity.tenant||c.binding.subject!==input.identity.subject||c.binding.user_id!==input.identity.user_id||typeof c.writeEnabled!=='boolean'||typeof c.originalsEnabled!=='boolean')fail('identity_binding_mismatch');
 const native=await loadNative(c.sourceRoot,{dependencyRoot:c.dependencyRoot,parserRoot:c.parserRoot});
 const current=(identity,name)=>{
  if(name!==input.name||++sequence>4096)fail('private_callback_bound',503);
  send({kind:'current',id:sequence,name});const response=receive();
  closed(response,response.ok===true?['kind','id','ok','proof']:['kind','id','ok','code','status']);
  if(response.kind!=='current_result'||response.id!==sequence||typeof response.ok!=='boolean')fail('private_protocol_invalid',503);
  if(!response.ok)fail(/^[a-z_]{1,80}$/.test(response.code??'')?response.code:'current_request_rejected',response.status>=400&&response.status<=599?response.status:403);
  return response.proof;
 };
 ro=openReadOnlyStore(c.nativeDatabase,native.Store);
 if(!TOOLS[input.name].read){
  if(!c.writeEnabled||input.admission_held!==true||input.op!=='call')fail('native_write_admission_required',503);
  const before=fixedPath(c.nativeDatabase),db=new DatabaseSync(before.path,{allowExtension:false});const after=fixedPath(c.nativeDatabase);
  if(before.dev!==after.dev||before.ino!==after.ino){db.close();fail('native_storage_changed',503);}db.exec('PRAGMA busy_timeout=1500');
  store=Object.create(native.Store.prototype);store.db=db;const original=store.transaction.bind(store);let phase=false;
  store.transaction=fn=>{const value=original(fn);if(!phase){send({kind:'phase',request_id:input.arguments.request_id,data_committed:true});phase=true;}return value;};
 }
 const adapter=new NativeVaultAdapter({native,readStore:ro,writeStore:store,mediaRoot:c.mediaRoot,binding:c.binding,current,
  withAdmission:fn=>{if(input.admission_held!==true)fail('native_write_admission_required',503);return fn();},enabled:true});
 if(input.op==='call'){send({kind:'result',ok:true,data:adapter.call(input.identity,input.name,input.arguments)});}
 else{
  if(input.name!=='generation_vault_asset_detail'||Object.keys(input.arguments).join()!=='asset_id')fail('private_protocol_invalid',503);
  handle=new NativeVaultOriginals(adapter,{enabled:c.originalsEnabled,maxBytes:c.maxOriginalBytes}).open_original(input.identity,input.arguments.asset_id);
  send({kind:'original',receipt:handle.receipt});let n=0,big=Buffer.alloc(0),offset=0;const iterator=handle.chunks();
  while(true){
   const request=receive();closed(request,['kind','sequence']);if(request.kind!=='next'||request.sequence!==++n)fail('private_protocol_invalid',503);
   // Pull before advancing the native iterator: its fresh current() callbacks
   // must be handled while Python is waiting for this exact next response.
   if(offset===big.length){const item=iterator.next();if(item.done){send({kind:'end',sequence:n,bytes:handle.receipt.bytes,sha256:handle.receipt.sha256});break;}big=item.value;offset=0;}
   send({kind:'chunk',sequence:n,base64:big.subarray(offset,offset+65536).toString('base64')});offset=Math.min(big.length,offset+65536);
  }
 }
}catch(e){send({kind:'result',ok:false,code:/^[a-z_]{1,80}$/.test(e.code??'')?e.code:'native_operation_rejected',status:Number.isInteger(e.status)?e.status:503});}
finally{handle?.close();ro?.close();store?.close();}
