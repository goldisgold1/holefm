// Source-only activation seam. The shipped configuration is intentionally null.
// No environment, caller request, model input, tenant cookie or secret selects it.
import {KernelAdmission,reviewedCodeCheck} from './production-node-admission.mjs';
import {configureMainStore} from './production-native-writers.mjs';
import fs from 'node:fs';

export const PREPARED_OWNER_WRITER_CONFIGURATION=null;
function configuredAdmission({main,storePath},configuration){
  const keys=['nativeRoot','pythonExecutable','nativeOwnerId','nativeSubject','mainStorePath','nativeCodeRoot','sourcePins','effectProof'];
  if(main!==true||!configuration||Object.keys(configuration).sort().join('|')!==keys.sort().join('|')||configuration.mainStorePath!==storePath||typeof configuration.effectProof!=='function')throw Error('reviewed_fixed_main_writer_configuration_required');
  const required=['index.ts','accounts.ts','app.ts','front.ts','keys.ts','store.ts','generate.ts','team.ts','scopes.ts','wavespeed.ts',
    'production-node-admission.mjs','production-native-writers.mjs','production-writer-runtime.mjs','lock_fd.py','native_admission.py','production-upload.mjs'];
  if(required.some(name=>!Object.hasOwn(configuration.sourcePins??{},'server/'+name)))throw Error('complete_node_writer_source_union_required');
  const admission=new KernelAdmission({nativeRoot:configuration.nativeRoot,pythonExecutable:configuration.pythonExecutable,
    sourceCheck:reviewedCodeCheck(configuration.nativeCodeRoot,configuration.sourcePins),enabled:true});
  return admission;
}
function bind(store,storePath,admission,configuration){
  configureMainStore(store,{tenant:'main',nativeOwnerId:configuration.nativeOwnerId,nativeSubject:configuration.nativeSubject,
    storePath,admission,effectProof:configuration.effectProof});
}
export function configurePreparedOwnerWriters(store,fixed,configuration=PREPARED_OWNER_WRITER_CONFIGURATION){
  if(configuration===null||fixed.main===false)return undefined;
  const admission=configuredAdmission(fixed,configuration);bind(store,fixed.storePath,admission,configuration);
  return admission;
}
export function createPreparedNativeStore(Store,fixed,configuration=PREPARED_OWNER_WRITER_CONFIGURATION){
  if(configuration===null||fixed.main===false)return new Store(fixed.storePath);
  const admission=configuredAdmission(fixed,configuration);
  // Enabled production never provisions a missing workspace DB/owner. The
  // existing native constructor's PRAGMA/schema maintenance also joins the
  // outer fence before SQLite opens; no changed schema is introduced.
  if(!fs.lstatSync(fixed.storePath).isFile())throw Error('preexisting_main_store_required');
  return admission.withAdmissionSync(()=>{
    const store=new Store(fixed.storePath);
    try{bind(store,fixed.storePath,admission,configuration);return store;}catch(error){store.close();throw error;}
  });
}
