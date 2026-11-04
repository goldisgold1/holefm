/** Exact trusted source handlers only. No app/Engine/Store constructor is run. */
import {DatabaseSync} from 'node:sqlite';
import {existsSync,lstatSync,readFileSync,realpathSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRequire,stripTypeScriptTypes} from 'node:module';
import {createHash} from 'node:crypto';
import {fail} from './contract.mjs';
const require=createRequire(import.meta.url);
const pins=JSON.parse(readFileSync(new URL('./source-pins.json',import.meta.url),'utf8'));
const sha=x=>createHash('sha256').update(x).digest('hex');
const regular=path=>{
  if(!existsSync(path))fail('native_store_unavailable',503);
  const s=lstatSync(path);
  if(!s.isFile()||s.isSymbolicLink()||s.nlink!==1||resolve(path)!==realpathSync(path))fail('native_store_binding_changed',503);
  return s;
};
function handler(source,method,route){
  const marker=`app.${method}('${route}',`;
  const start=source.indexOf(marker);if(start<0||source.indexOf(marker,start+marker.length)>=0)fail('native_handler_changed',503);
  const end=source.indexOf(';});',start);if(end<0)fail('native_handler_changed',503);
  let body=source.slice(start+marker.length,end+2);
  if(!body.startsWith('async(')||/\bawait\b/.test(body))fail('native_handler_changed',503);
  // These two pinned handlers have no await. Remove only their async modifier so
  // the original synchronous Store.transaction encloses every native write.
  body=body.slice(5);
  const code=stripTypeScriptTypes(`const nativeHandler=${body};`,{mode:'strip'});
  return new Function('engine','store','z',`"use strict";${code};return nativeHandler;`);
}
export class PinnedChatAccess{
  constructor({chatApp,tenantDatabases}={}){
    if(typeof chatApp!=='string'||!tenantDatabases||typeof tenantDatabases!=='object'||Array.isArray(tenantDatabases))fail('native_access_unconfigured',503);
    this.chatApp=resolve(chatApp);this.databases=Object.freeze({...tenantDatabases});this.loaded=false;
    for(const [tenant,path] of Object.entries(this.databases))if(!/^[a-z0-9_-]{1,64}$/.test(tenant)||typeof path!=='string'||resolve(path)!==path)fail('native_access_unconfigured',503);
    if(new Set(Object.values(this.databases).map(p=>process.platform==='win32'?p.toLowerCase():p)).size!==Object.keys(this.databases).length)fail('duplicate_tenant_store_binding',503);
  }
  assertSources(){
    for(const [name,digest] of Object.entries(pins)){
      let raw;try{raw=readFileSync(join(this.chatApp,name));}catch{fail('native_source_unavailable',503);}
      if(sha(raw)!==digest)fail('native_source_changed',503);
    }
  }
  async load(){
    this.assertSources();
    const [accounts,store,crm,z]=await Promise.all([import(pathToFileURL(join(this.chatApp,'server/accounts.ts')).href),import(pathToFileURL(join(this.chatApp,'server/store.ts')).href),import(pathToFileURL(join(this.chatApp,'server/crm.ts')).href),import(pathToFileURL(require.resolve('zod',{paths:[this.chatApp,resolve('full_shared_patch/self')]})).href)]);
    this.allowed=accounts.allowed;this.publicUser=accounts.publicUser;this.Store=store.Store;this.crm=crm;this.z=z.z;
    const source=readFileSync(join(this.chatApp,'server/app.ts'),'utf8');
    this.rejectFactory=handler(source,'post','/api/jobs/:id/reject');
    this.nicknameFactory=handler(source,'patch','/api/conversations/:id/nickname');
    this.loaded=true;return this;
  }
  withStore(tenant,write,fn){
    if(!this.loaded)fail('native_access_unconfigured',503);this.assertSources();
    const path=this.databases[tenant];if(!path)fail('tenant_not_enrolled');
    const before=regular(path),db=new DatabaseSync(path,{readOnly:!write});
    try{
      const after=regular(path);if(before.dev!==after.dev||before.ino!==after.ino)fail('native_store_binding_changed',503);
      db.exec('PRAGMA busy_timeout=1500');if(!write)db.exec('PRAGMA query_only=ON');
      const store=Object.create(this.Store.prototype);store.db=db;
      if(write)return store.transaction(()=>fn(store));
      db.exec('BEGIN');try{const value=fn(store);db.exec('COMMIT');return value;}catch(error){db.exec('ROLLBACK');throw error;}
    }finally{db.close();}
  }
  engine(store,creatorId){
    const creator=id=>{if(id!==creatorId)fail('creator_not_granted');const c=store.get('creator',id);if(!c)fail('not_found',404);return c;};
    return {store,creator,conversation:id=>{const c=store.get('conversation',id);if(!c||c.creatorId!==creatorId)fail('not_found',404);return c;},controllers:{get:()=>undefined}};
  }
}
