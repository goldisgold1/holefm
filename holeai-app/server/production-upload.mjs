// Inactive native upload boundary. No key, fetch, SDK, listener or schema setup.
import {DatabaseSync} from 'node:sqlite';
import {createHash} from 'node:crypto';
import {lstatSync,realpathSync,readFileSync,openSync,closeSync,fstatSync,readSync,constants} from 'node:fs';
import {dirname,resolve} from 'node:path';
import {AsyncLocalStorage} from 'node:async_hooks';

export const canonical=x=>JSON.stringify(sort(x));
function sort(x){if(Array.isArray(x))return x.map(sort);if(x&&typeof x==='object')return Object.fromEntries(Object.keys(x).sort().map(k=>[k,sort(x[k])]));if(typeof x==='number'&&!Number.isFinite(x))throw Error('invalid_numeric_material');return x;}
export const digest=x=>createHash('sha256').update(Buffer.isBuffer(x)?x:typeof x==='string'?x:canonical(x)).digest('hex');
const SHA=/^[0-9a-f]{64}$/,ID=/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$/;
const TABLES=['metadata','upload_intents','upload_results','upload_audit'];
const admissionScope=new AsyncLocalStorage();
function exact(value,keys){if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).sort().join('\0')!==[...keys].sort().join('\0'))throw Error('closed_upload_material_required');}
function safe(path){let p=resolve(path);if(realpathSync(p)!==p)throw Error('upload_journal_path_unsafe');for(let q=p;;q=dirname(q)){if(lstatSync(q).isSymbolicLink())throw Error('upload_journal_path_unsafe');if(dirname(q)===q)break;}if(!lstatSync(p).isFile()||lstatSync(p).nlink!==1)throw Error('upload_journal_path_unsafe');return p;}

export function readOriginalBytes(path,expectedSize){
  if(!Number.isSafeInteger(expectedSize)||expectedSize<1||expectedSize>64*1024*1024)throw Error('native_upload_image_bound');
  const p=safe(path),fd=openSync(p,constants.O_RDONLY|(constants.O_NOFOLLOW??0));
  try{const a=fstatSync(fd);if(!a.isFile()||a.size!==expectedSize||a.nlink!==1)throw Error('native_upload_original_changed');
    const parts=[];let total=0;
    while(total<=expectedSize){const b=Buffer.allocUnsafe(Math.min(256*1024,expectedSize+1-total));const n=readSync(fd,b,0,b.length,null);if(!n)break;parts.push(b.subarray(0,n));total+=n;}
    const z=fstatSync(fd),live=lstatSync(p);if(total!==expectedSize||z.size!==a.size||z.mtimeMs!==a.mtimeMs||z.ino!==a.ino||z.dev!==a.dev||live.ino!==a.ino||live.dev!==a.dev)throw Error('native_upload_original_changed');
    return Buffer.concat(parts,total);
  }finally{closeSync(fd);}
}

export function fixedSourceDigest(nativeRoot,expected){
  exact(expected,['server/generate.ts','server/store.ts','server/production-upload.mjs']);
  return ()=>{for(const [name,sha] of Object.entries(expected)){if(!SHA.test(sha)||digest(readFileSync(safe(resolve(nativeRoot,name))))!==sha)throw Error('native_upload_source_changed');}return digest(expected);};
}

export class UploadJournal {
  constructor(path){this.path=safe(path);const db=new DatabaseSync(this.path,{readOnly:true});try{this.verify(db);}finally{db.close();}}
  verify(db){
    if(db.prepare("SELECT value FROM metadata WHERE name='schema'").get()?.value!=='native-original-upload-journal.v1')throw Error('upload_schema_not_provisioned');
    const triggers=new Set(db.prepare("SELECT name FROM sqlite_master WHERE type='trigger'").all().map(r=>r.name));
    for(const t of TABLES)for(const op of ['update','delete'])if(!triggers.has(t+'_no_'+op))throw Error('upload_schema_not_provisioned');
  }
  read(id){const db=new DatabaseSync(safe(this.path),{readOnly:true});try{this.verify(db);return {intent:db.prepare('SELECT * FROM upload_intents WHERE id=?').get(id),result:db.prepare('SELECT * FROM upload_results WHERE intent_id=?').get(id)};}finally{db.close();}}
  write(fn){
    if(admissionScope.getStore()!==this)throw Error('shared_native_upload_admission_missing');
    const before=lstatSync(safe(this.path)),db=new DatabaseSync(this.path);
    try{this.verify(db);db.exec('PRAGMA foreign_keys=ON; PRAGMA synchronous=FULL; PRAGMA busy_timeout=2000; BEGIN IMMEDIATE');const after=lstatSync(safe(this.path));if(before.dev!==after.dev||before.ino!==after.ino)throw Error('upload_journal_replaced');const result=fn(db);db.exec('COMMIT');return result;}
    catch(e){try{db.exec('ROLLBACK');}catch{}throw e;}finally{db.close();}
  }
  begin(id,m){return this.write(db=>{
    const prior=db.prepare('SELECT * FROM upload_intents WHERE id=?').get(id);if(prior)return false;
    db.prepare('INSERT INTO upload_intents VALUES(?,?,?,?,?,?,?,?,?,?,?)').run(id,m.proof.tenant,m.proof.subject,m.native_asset_id,m.sha256,m.proof.client_id,m.proof.grant_hash,m.proof.session_hash,canonical(m),digest(m),m.started_ms);
    db.prepare('INSERT INTO upload_audit(intent_id,event,created_ms,payload_digest) VALUES(?,?,?,?)').run(id,'intent',m.started_ms,digest(m));return true;
  });}
  finish(id,state,m,now){return this.write(db=>{
    const prior=db.prepare('SELECT * FROM upload_results WHERE intent_id=?').get(id);if(prior)throw Error('upload_result_already_recorded');
    db.prepare('INSERT INTO upload_results VALUES(?,?,?,?,?)').run(id,state,canonical(m),digest(m),now);
    db.prepare('INSERT INTO upload_audit(intent_id,event,created_ms,payload_digest) VALUES(?,?,?,?)').run(id,state,now,digest(m));
  });}
}

export class NativeUploadRecorder {
  constructor({journal,currentProof,withAdmission,sourceDigest,uploadHosts=[],clock=Date.now,enabled=false,timeoutMs=15000}){
    if(typeof enabled!=='boolean')throw Error('explicit_upload_activation_required');
    if(!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>60000)throw Error('bounded_upload_deadline_required');
    this.journal=journal;this.currentProof=currentProof;this.admission=withAdmission;this.source=sourceDigest;this.hosts=new Set(uploadHosts);this.clock=clock;this.enabled=enabled;this.timeoutMs=timeoutMs;
  }
  proof(user){
    if(this.enabled!==true||!this.journal||typeof this.currentProof!=='function'||typeof this.admission!=='function'||typeof this.source!=='function')throw Error('trusted_upload_boundary_not_configured');
    const p=this.currentProof(user);
    exact(p,['tenant','subject','owner','role','task_owner_id','client_id','actor','grant_hash','session_hash','expires_at_ms']);
    if(p.tenant!=='main'||p.owner!=='Vincent'||p.role!=='owner'||p.task_owner_id!=='ceo'||p.subject!=='main.'+user||!ID.test(p.client_id)||typeof p.actor!=='string'||p.actor.length>160||!SHA.test(p.grant_hash)||!SHA.test(p.session_hash)||!Number.isSafeInteger(p.expires_at_ms)||p.expires_at_ms<=this.clock())throw Error('current_original_upload_grant_required');
    return p;
  }
  snapshot(a,current,read){
    const live=current();if(!live||live.id!==a.id||live.userId!==a.userId||live.mime!==a.mime||live.ext!==a.ext||live.size!==a.size||!ID.test(a.id))throw Error('native_upload_asset_changed');
    if(!({png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp'}[a.ext]===a.mime))throw Error('native_upload_fixed_image_extension_required');
    if(!['image/png','image/jpeg','image/webp'].includes(a.mime)||!Number.isSafeInteger(a.size)||a.size<1||a.size>64*1024*1024)throw Error('native_upload_image_bound');
    const bytes=read();if(!Buffer.isBuffer(bytes)||bytes.length!==a.size)throw Error('native_upload_original_bytes_required');
    return {bytes:Buffer.from(bytes),sha:digest(bytes)};
  }
  destination(raw){
    if(typeof raw!=='string'||raw.length>4096)throw Error('trusted_upload_destination_required');
    const u=new URL(raw);if(u.protocol!=='https:'||u.username||u.password||u.hash||(u.port&&u.port!=='443')||!this.hosts.has(u.hostname)||!/^([a-z0-9-]+\.)+[a-z][a-z0-9-]*$/i.test(u.hostname)||/^\d+(\.\d+){3}$/.test(u.hostname))throw Error('trusted_upload_destination_required');
    return raw;
  }
  admitted(fn){return this.admission(()=>admissionScope.run(this.journal,fn));}
  async url(a,current,read,send,cache){
    const proof=this.proof(a.userId),source=this.source();if(!SHA.test(source))throw Error('native_upload_source_digest_required');
    const initial=this.snapshot(a,current,read),key={tenant:proof.tenant,subject:proof.subject,native_asset_id:a.id,sha256:initial.sha,client_id:proof.client_id,grant_hash:proof.grant_hash,session_hash:proof.session_hash};
    const id='upintent_'+digest(key),m={schema:'native-original-upload-intent.v1',...key,proof,bytes:a.size,mime:a.mime,source_digest:source,started_ms:this.clock()};
    const prior=this.journal.read(id);
    if(prior.intent){
      const old=JSON.parse(prior.intent.material_json);if(digest(old)!==prior.intent.material_digest||old.source_digest!==source||canonical(old.proof)!==canonical(proof))throw Error('native_upload_intent_changed');
      if(!prior.result||prior.result.state!=='committed')throw Error('native_upload_uncertain_hold');
      const receipt=JSON.parse(prior.result.material_json);if(digest(receipt)!==prior.result.material_digest||receipt.expires_at_ms<=this.clock()||receipt.sha256!==initial.sha||receipt.intent_id!==id)throw Error('native_upload_receipt_expired_or_changed');
      this.destination(receipt.url);if(canonical(this.proof(a.userId))!==canonical(proof)||this.source()!==source||this.snapshot(a,current,read).sha!==initial.sha)throw Error('native_upload_authority_changed');return receipt.url;
    }
    await this.admitted(async()=>{if(canonical(this.proof(a.userId))!==canonical(proof)||this.snapshot(a,current,read).sha!==initial.sha)throw Error('native_upload_authority_changed');if(!this.journal.begin(id,m))throw Error('native_upload_uncertain_hold');});
    let url;
    const sent=Buffer.from(initial.bytes);
    let timer,transmitted=false,response;
    try{
      await this.admitted(async()=>{
        if(canonical(this.proof(a.userId))!==canonical(proof)||this.source()!==source||this.snapshot(a,current,read).sha!==initial.sha)throw Error('native_upload_authority_changed');
        // Initiate the one upload while the shared admission still excludes
        // cooperating native grant/source/media writers. Do not wait for the
        // response under that lock, and never retry an ambiguous operation.
        transmitted=true;response=Promise.resolve(send(sent));response.catch(()=>{});
      });
      url=this.destination(await Promise.race([response,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('upload_deadline')),this.timeoutMs);})]));
    }
    catch(e){await this.admitted(async()=>this.journal.finish(id,transmitted?'uncertain':'rejected',{schema:'native-original-upload-hold.v1',intent_id:id,reason:transmitted?'upload_response_unconfirmed':'pre_upload_source_or_grant_changed'},this.clock()));throw Error(transmitted?'native_upload_uncertain_hold':'native_upload_receipt_not_admissible');}
    finally{clearTimeout(timer);}
    return await this.admitted(async()=>{
      try{
        if(canonical(this.proof(a.userId))!==canonical(proof)||this.source()!==source||this.snapshot(a,current,read).sha!==initial.sha||digest(sent)!==initial.sha)throw Error('native_upload_authority_or_bytes_changed');
        const now=this.clock(),receipt={schema:'native-original-upload.v1',intent_id:id,...key,proof,bytes:a.size,mime:a.mime,provider:'wavespeed',url,source_digest:source,completed_ms:now,expires_at_ms:Math.min(now+6*3600_000,proof.expires_at_ms)};
        if(receipt.expires_at_ms<=now)throw Error('native_upload_grant_expired');
        this.journal.finish(id,'committed',receipt,now);
        // The cache is only a convenience; receipt is already durable. A cache
        // failure never causes retransmission, and the fresh callback preserves
        // native manual fields rather than saving the stale captured asset.
        try{cache(url,now);}catch{}
        return url;
      }catch(e){const state=this.journal.read(id);if(!state.result)this.journal.finish(id,'rejected',{schema:'native-original-upload-hold.v1',intent_id:id,reason:'post_upload_source_or_grant_changed'},this.clock());throw Error('native_upload_receipt_not_admissible');}
    });
  }
}
