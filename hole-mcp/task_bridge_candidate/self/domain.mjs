/** Definitions only: the unique app boot footer is removed before import. */
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {fail,sha} from './common.mjs';
const cache=new Map();
export async function loadDomain(app,pins){
  const path=join(app,'out/server/index.js'),bytes=readFileSync(path);
  if(sha(bytes)!==pins['full_shared_patch/self/out/server/index.js'])fail('native_source_changed','Native Self source changed',503);
  const key=app+':'+sha(bytes);if(cache.has(key))return cache.get(key);
  let source=bytes.toString('utf8');const marker='\nconst config = loadConfig();';
  if(source.split(marker).length!==2)fail('native_boot_boundary_changed','Native app boot boundary requires review',503);
  source=source.slice(0,source.indexOf(marker));const require=createRequire(join(app,'package.json'));
  source=source.replace(/from "(zod|openai)"/g,(_m,name)=>`from ${JSON.stringify(pathToFileURL(require.resolve(name)).href)}`);
  source+='\nexport {AppDatabase,ServerStore,Organizations,CompanyService,HoleFmBridge,PlanningService,validPlanningDate,companyAssignees,ENTITY_TABLES};\n';
  const domain=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));cache.set(key,domain);return domain;
}

/** Native upsert helpers own transaction boundaries. Join the outer atomic
 * task+receipt transaction with savepoints; never permit native DDL/attach. */
export async function nativeSavepoints(database,operation){
  const connection=database.db,stack=[];let sequence=0;
  const safe=sql=>{if(/\b(?:CREATE|ALTER|DROP|ATTACH|DETACH|VACUUM)\b/i.test(sql))fail('native_schema_change_blocked','Native schema requires separate maintenance',409);};
  database.db=new Proxy(connection,{get(target,key){
    if(key==='exec')return sql=>{
      const s=String(sql).trim().replace(/;$/,'').trim();
      if(/^BEGIN(?: (?:IMMEDIATE|EXCLUSIVE|DEFERRED))?$/i.test(s)){const name='linked_native_'+(++sequence);target.exec('SAVEPOINT '+name);stack.push(name);return;}
      if(/^(?:COMMIT|END)(?: TRANSACTION)?$/i.test(s)){if(!stack.length)fail('native_transaction_changed');target.exec('RELEASE SAVEPOINT '+stack.pop());return;}
      if(/^ROLLBACK(?: TRANSACTION)?$/i.test(s)){if(!stack.length)fail('native_transaction_changed');const name=stack.pop();target.exec('ROLLBACK TO SAVEPOINT '+name);target.exec('RELEASE SAVEPOINT '+name);return;}
      safe(s);return target.exec(sql);
    };
    if(key==='prepare')return sql=>{safe(sql);return target.prepare(sql);};
    const value=Reflect.get(target,key,target);return typeof value==='function'?value.bind(target):value;
  }});
  try{const result=await operation();if(stack.length)fail('native_transaction_changed');return result;}finally{database.db=connection;}
}
