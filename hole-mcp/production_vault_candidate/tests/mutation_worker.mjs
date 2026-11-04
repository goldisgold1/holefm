/** Disposable fixture process only. No executable host endpoint. */
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
import {loadNative} from '../native.mjs';
import {openReadOnlyStore,fixedPath} from '../common.mjs';
import {ExistingVaultAuthority} from '../authority.mjs';
import {NativeVaultAdapter} from '../vault.mjs';
globalThis.fetch=()=>{throw Error('NETWORK_FORBIDDEN');};
const input=JSON.parse(readFileSync(0,'utf8'));if(!input.root.includes('production_vault_candidate')||!input.root.includes('_test_tmp'))throw Error('Fixture path only');
const native=await loadNative(input.sourceRoot,{dependencyRoot:input.dependencyRoot,parserRoot:input.parserRoot}),path=fixedPath(join(input.root,'native.sqlite')).path;
const db=new DatabaseSync(path);db.exec('PRAGMA busy_timeout=5000');const store=Object.create(native.Store.prototype);store.db=db;
const ro=openReadOnlyStore(path,native.Store),authority=new ExistingVaultAuthority({config:input.config,native,enabled:true}),identity=authority.identity(input.bearer),adapter=new NativeVaultAdapter({native,readStore:ro,writeStore:store,mediaRoot:input.root,binding:input.config.binding,current:authority.forBearer(input.bearer),withAdmission:fn=>fn(),enabled:true});
try{console.log(JSON.stringify(adapter.call(identity,'generation_vault_asset_update',input.args)));}catch(e){console.log(JSON.stringify({code:e.code??'fixture_error'}));}finally{ro.close();store.close();}
