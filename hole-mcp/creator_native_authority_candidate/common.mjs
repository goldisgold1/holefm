import {DatabaseSync} from 'node:sqlite';
import {lstatSync,realpathSync,statSync} from 'node:fs';
import {isAbsolute,resolve} from 'node:path';
import {createHash} from 'node:crypto';

export const fail=(code,status=403)=>{throw Object.assign(new Error(code),{code,status});};
export const ID=/^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,159}$/;
export const TENANT=/^[a-z0-9_-]{1,64}$/;
export const USER=/^[A-Za-z0-9-]{8,64}$/;
export const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
export const sha=value=>createHash('sha256').update(value).digest('hex');
export const pick=(v,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(v??{},k)).map(k=>[k,structuredClone(v[k])]));
export function canonicalPath(path,directory=false){
  if(typeof path!=='string'||!isAbsolute(path))fail('approved_native_path_required',503);
  try{
    const s=lstatSync(path),real=realpathSync(path);
    if(s.isSymbolicLink()||real!==resolve(path)||!(directory?s.isDirectory():s.isFile()))fail('native_path_binding_changed',503);
    return {path:real,device:s.dev,inode:s.ino};
  }catch(error){if(error.code?.startsWith('native_'))throw error;fail('native_store_unavailable',503);}
}
export function readDatabase(path,operation){
  const before=canonicalPath(path);let db;
  try{
    db=new DatabaseSync(before.path,{readOnly:true,allowExtension:false});
    db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=1500');
    // A read transaction keeps size admission and materialization in the same
    // SQLite snapshot without creating a journal or changing native records.
    db.exec('BEGIN');
    const value=operation(db),after=canonicalPath(path);
    if(before.device!==after.device||before.inode!==after.inode)fail('native_path_binding_changed',503);
    db.exec('COMMIT');
    return value;
  }finally{db?.close();}
}
export function json(raw,max=262144){
  if(typeof raw!=='string'||Buffer.byteLength(raw)>max)fail('native_saved_value_bound',413);
  let value;try{value=JSON.parse(raw);}catch{fail('native_saved_value_invalid',503);}
  if(!value||typeof value!=='object'||Array.isArray(value))fail('native_saved_value_invalid',503);
  return value;
}
export function strings(value,{maximum=1000,pattern=ID,optional=false}={}){
  if(optional&&value===undefined)return;
  if(!Array.isArray(value)||value.length>maximum||new Set(value).size!==value.length||value.some(s=>typeof s!=='string'||!pattern.test(s)))fail('approved_policy_shape_invalid',503);
}
export function boundedRows(rows){
  if(rows.length>10000||rows.reduce((sum,r)=>sum+Buffer.byteLength(String(r.data??r.data_json??'')),0)>4*1024*1024)fail('native_saved_store_bound',413);
  return rows;
}
export function admitRows(db,source,params=[]){
  // `source` is a fixed internal SELECT fragment, never a caller or MCP value.
  // SQLite computes lengths before any private JSON strings are materialized.
  const size=db.prepare(`SELECT count(*) AS n,total(length(CAST(payload AS BLOB))) AS bytes,max(length(CAST(payload AS BLOB))) AS largest FROM (${source})`).get(...params);
  if(size.largest>262144)fail('native_saved_value_bound',413);
  if(size.n>10000||size.bytes>4*1024*1024)fail('native_saved_store_bound',413);
}
