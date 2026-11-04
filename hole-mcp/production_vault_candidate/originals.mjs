/** Trusted internal original-byte reader. Metadata is not byte/hash proof. */
import {openSync,closeSync,readSync,fstatSync,lstatSync,constants} from 'node:fs';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {fixedPath,pick,canonical,digest} from './common.mjs';
import {fail,validate,ID} from './contracts.mjs';
const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
const MIME={jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',webp:'image/webp',gif:'image/gif',avif:'image/avif',heic:'image/heic',mp4:'video/mp4',mov:'video/quicktime',webm:'video/webm',m4v:'video/mp4',mp3:'audio/mpeg',wav:'audio/wav',m4a:'audio/mp4'};
const stamp=s=>pick(s,['dev','ino','size','mtimeMs','ctimeMs','nlink']);
export class NativeVaultOriginals{
 constructor(adapter,{enabled=false,maxBytes=512*1024*1024,chunkBytes=1024*1024}={}){
  if(typeof enabled!=='boolean'||!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>1024*1024*1024||!Number.isSafeInteger(chunkBytes)||chunkBytes<1||chunkBytes>1024*1024)fail('invalid_original_policy',503);
  this.adapter=adapter;this.enabled=enabled;this.maxBytes=maxBytes;this.chunkBytes=chunkBytes;
 }
 open_original(identity,native_asset_id){
  if(!this.enabled)fail('original_reader_disabled');validate(ID,native_asset_id);
  const adapter=this.adapter,tool='generation_vault_asset_detail';adapter.authority(identity,tool);
  if(adapter.ro.db.prepare('PRAGMA query_only').get().query_only!==1)fail('readonly_native_store_required',503);
  const asset=adapter.info(adapter.ro,'gen_asset',native_asset_id).data;
  if(!UUID.test(asset.id)||!Object.hasOwn(MIME,asset.ext)||!['image','video','audio'].includes(asset.kind)||MIME[asset.ext]!==asset.mime||!asset.mime.startsWith(asset.kind+'/'))fail('native_media_shape_invalid',503);
  const root=fixedPath(adapter.mediaRoot,true),dir=fixedPath(join(root.path,'media'),true),path=join(dir.path,asset.id+'.'+asset.ext),before=fixedPath(path);
  const row=lstatSync(path);if(row.nlink!==1||row.size<1||row.size>this.maxBytes||row.size!==asset.size)fail('native_original_bound_or_size_changed',413);
  let fd;try{
   fd=openSync(path,constants.O_RDONLY|(constants.O_NOFOLLOW??0));const initial=fstatSync(fd);
   if(initial.dev!==before.dev||initial.ino!==before.ino||initial.nlink!==1||!initial.isFile())fail('native_original_changed',503);
   const base=canonical(stamp(initial)),record=digest(asset);let closed=false;
   const close=()=>{if(!closed){closeSync(fd);closed=true;}};
   const check=()=>{
    try{adapter.authority(identity,tool);if(closed)fail('original_reader_closed',503);
     const current=adapter.info(adapter.ro,'gen_asset',native_asset_id).data;
     const currentRoot=fixedPath(adapter.mediaRoot,true),currentDir=fixedPath(join(root.path,'media'),true);
     if(digest(current)!==record||canonical(stamp(fstatSync(fd)))!==base||canonical(stamp(lstatSync(path)))!==base||currentRoot.dev!==root.dev||currentRoot.ino!==root.ino||currentDir.dev!==dir.dev||currentDir.ino!==dir.ino)fail('native_original_changed',503);
    }catch(e){close();throw e;}
   };
   check();const hash=createHash('sha256'),buffer=Buffer.alloc(Math.min(this.chunkBytes,initial.size));let position=0;
   while(position<initial.size){check();const n=readSync(fd,buffer,0,Math.min(buffer.length,initial.size-position),position);if(!n)fail('native_original_changed',503);hash.update(buffer.subarray(0,n));position+=n;}
   check();const sha256=hash.digest('hex'),receipt=Object.freeze({schema:'native-vault-original.v1',tenant:identity.tenant,subject:identity.subject,user_id:identity.user_id,
    native_asset_id:asset.id,sha256,bytes:initial.size,mime:asset.mime,kind:asset.kind,ext:asset.ext,width:asset.width??null,height:asset.height??null,
    metadata_revision:record,original_bytes_verified:true,ownership_verified:true,mime_source:'native_saved_metadata',duration_seconds:null,duration_verified:false,
    source_pins:adapter.native.sourcePins,provider_called:false,upload_authorized:false});
   const chunkBytes=this.chunkBytes;
   return Object.freeze({receipt,close,*chunks(){try{let offset=0;while(offset<initial.size){check();const b=Buffer.alloc(Math.min(chunkBytes,initial.size-offset)),n=readSync(fd,b,0,b.length,offset);if(n!==b.length)fail('native_original_changed',503);check();offset+=n;yield b;}check();}finally{close();}}});
  }catch(e){if(fd!==undefined)try{closeSync(fd);}catch{}throw e;}
 }
}
