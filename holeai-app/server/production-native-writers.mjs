// Optional per-instance MAIN Store coordination. This grants no permission.
import fs from 'node:fs';
import {resolve,isAbsolute,join} from 'node:path';

const symbol=Symbol.for('hole.native.node.writer.bindings.v1');
const bindings=globalThis[symbol]??=new WeakMap();
const SHA=/^[a-f0-9]{64}$/;
const kinds=new Set(['user','session','device_token','gen_asset','gen_job','gen_character','gen_collection','gen_settings','gen_prompt']);
const fail=code=>{throw Error(code);};
const canonical=raw=>{if(typeof raw!=='string'||!isAbsolute(raw)||resolve(raw)!==raw||fs.realpathSync(raw)!==raw||!fs.lstatSync(raw).isFile())fail('fixed_native_store_required');return raw;};

export function configureMainStore(store,{tenant,nativeOwnerId,nativeSubject,storePath,admission,effectProof}={}){
  if(tenant!=='main'||typeof nativeOwnerId!=='string'||nativeSubject!=='main.'+nativeOwnerId||!admission||typeof admission.withAdmission!=='function'||typeof admission.withAdmissionSync!=='function'||typeof admission.assertHeld!=='function')fail('fixed_main_native_writer_binding_required');
  if(bindings.has(store))fail('native_store_already_bound');
  const path=canonical(storePath),main=store.db.prepare('PRAGMA database_list').all().find(r=>r.name==='main');
  const owner=store.get('user',nativeOwnerId);
  if(!main?.file||canonical(main.file)!==path||!owner||owner.id!==nativeOwnerId||owner.role!=='owner'||owner.disabled||owner.removed)fail('fixed_main_native_writer_binding_required');
  if(effectProof!==undefined&&typeof effectProof!=='function')fail('native_effect_proof_required');
  bindings.set(store,Object.freeze({path,admission,effectProof,nativeOwnerId,nativeSubject}));
  return true;
}
export const coordinatedStore=store=>bindings.has(store);
export const admissionForStore=store=>bindings.get(store)?.admission;
export function withNativeAdmission(store,fn){const b=bindings.get(store);return b?b.admission.withAdmission(fn):fn();}
export function withNativeAdmissionSync(store,fn){const b=bindings.get(store);return b?b.admission.withAdmissionSync(fn):fn();}
export function nativeRecordWrite(store,kind,id,fn){
  const b=bindings.get(store);
  // Include the operator password and workspace/member WaveSpeed keys without
  // reading or emitting any key material. Other integration keys stay outside.
  return b&&(kinds.has(kind)||kind==='secret'&&(id==='operator'||String(id).startsWith('key:wavespeed:')))?b.admission.withAdmissionSync(fn):fn();
}
export function nativeTransaction(store,fn){return withNativeAdmissionSync(store,fn);}

export function createEffectfulWriter({admission,assertCurrent}={}){
  if(!admission||typeof admission.withAdmissionSync!=='function'||typeof assertCurrent!=='function')fail('trusted_effectful_writer_required');
  return Object.freeze({initiate(send){
    if(typeof send!=='function')fail('fixed_native_effect_callback_required');
    return admission.withAdmissionSync(()=>{
      admission.assertHeld();const checked=assertCurrent();
      if(checked!==true)fail('successful_synchronous_current_proof_required');
      // Parent runtime owns original-grant/consent/paid-scope validation. This
      // adapter only enforces its successful synchronous check under admission.
      const response=Promise.resolve(send());response.catch(()=>{});return {response};
    });
  }});
}

export async function nativeEffect(store,userId,effect,send){
  const b=bindings.get(store);if(!b)return await send();
  // Legacy Generate does not gain MCP authorization from this fence. Runtime
  // must inject its own current authenticated native-request proof. Absent
  // integration blocks the irreversible operation rather than trusting uid().
  if(typeof b.effectProof!=='function')fail('current_native_effect_proof_required');
  const started=await b.admission.withAdmission(()=>{
    b.admission.assertHeld();const proof=b.effectProof(userId,effect);
    if(typeof proof!=='string'||!SHA.test(proof))fail('current_native_effect_proof_required');
    const response=Promise.resolve(send());response.catch(()=>{});return {proof,response};
  });
  const result=await started.response;
  await b.admission.withAdmission(()=>{
    b.admission.assertHeld();if(b.effectProof(userId,effect)!==started.proof)fail('native_effect_authority_changed');
  });
  return result;
}
