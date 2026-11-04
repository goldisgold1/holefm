import {createHash} from 'node:crypto';
import {lstatSync,realpathSync} from 'node:fs';
import {resolve,dirname} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {fail} from './contracts.mjs';
export const sha=v=>createHash('sha256').update(v).digest('hex');
export const canonical=v=>JSON.stringify(v,(_k,x)=>x&&typeof x==='object'&&!Array.isArray(x)?Object.fromEntries(Object.entries(x).sort(([a],[b])=>a.localeCompare(b))):x);
export const digest=v=>sha(canonical(v));
export function fixedPath(path,directory=false){
 try{const p=resolve(path);let now=p;
  while(true){const st=lstatSync(now);if(st.isSymbolicLink())fail('native_path_rejected',503);const parent=dirname(now);if(parent===now)break;now=parent;}
  const st=lstatSync(p);if(realpathSync(p)!==p||(directory?!st.isDirectory():!st.isFile()))fail('native_path_rejected',503);
  return {path:p,dev:st.dev,ino:st.ino};
 }catch(e){if(e.code==='native_path_rejected')throw e;fail('native_path_rejected',503);}
}
export function openReadOnlyStore(path,NativeStore){
 const before=fixedPath(path),db=new DatabaseSync(before.path,{readOnly:true});
 try{const after=fixedPath(path);if(before.dev!==after.dev||before.ino!==after.ino)fail('native_storage_changed',503);
  db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=1500;');
  const columns=db.prepare('PRAGMA table_info(records)').all().map(x=>x.name);
  if(canonical(columns)!==canonical(['kind','id','creator_id','data','updated_at']))fail('native_schema_changed',503);
  const store=Object.create(NativeStore.prototype);store.db=db;return store;
 }catch(e){db.close();throw e;}
}
const SECRET=/^(?:.*token.*|.*secret.*|.*password.*|api[_-]?key|key|salt|hash|authorization|cookie|csrf|credentials|iv|tag|request|getUrl|outputs|wsUrl|wsUrlAt)$/i;
export function safe(v,depth=0,budget={nodes:0}){
 if(++budget.nodes>10000||depth>8)fail('native_size_bound',413);
 if(v===null||typeof v==='boolean')return v;
 if(typeof v==='number'){if(!Number.isFinite(v))fail('native_shape_changed',503);return v;}
 if(typeof v==='string'){if(v.length>12000)fail('native_size_bound',413);return v.replace(/https?:\/\/[^\s<>"']+/gi,'[saved URL omitted]').replace(/\b(?:sk-|hfm_|hd_)[A-Za-z0-9_-]{16,}\b/g,'[credential omitted]').replace(/\bBearer\s+[A-Za-z0-9_.-]+/gi,'Bearer [credential omitted]');}
 if(Array.isArray(v)){if(v.length>2000)fail('native_size_bound',413);return v.map(x=>safe(x,depth+1,budget));}
 if(!v||typeof v!=='object')return undefined;
 if(Object.keys(v).length>150)fail('native_size_bound',413);
 return Object.fromEntries(Object.entries(v).filter(([k])=>!SECRET.test(k)&&!['__proto__','constructor','prototype'].includes(k)).map(([k,x])=>[k,safe(x,depth+1,budget)]));
}
export const pick=(v,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(v??{},k)).map(k=>[k,v[k]]));
export function bounded(value){const result=safe(value);if(Buffer.byteLength(JSON.stringify(result))>180000)fail('native_size_bound',413);return result;}
