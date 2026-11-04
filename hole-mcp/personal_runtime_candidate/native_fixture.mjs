/** Actual native schema, accounts and SQLite; every byte is disposable fixture. */
import {readFileSync,mkdtempSync,mkdirSync,rmSync} from 'node:fs';
import {resolve,dirname,join,sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {loadDomain} from '../task_bridge_candidate/self/domain.mjs';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const HERE=dirname(fileURLToPath(import.meta.url)),BASE=HERE;
export const ROOT=resolve(BASE,'..'),APP=join(ROOT,'full_shared_patch/self'),PINS=JSON.parse(readFileSync(join(ROOT,'task_bridge_candidate/self/native-source-pins.json'),'utf8'));
export async function nativeFixture(){
  const temp=join(BASE,'_test_tmp');mkdirSync(temp,{recursive:true});const root=mkdtempSync(join(temp,'native-'));
  const selfData=join(root,'self');mkdirSync(selfData);const domain=await loadDomain(APP,PINS),dbs=[],accounts=[];
  const store=new domain.ServerStore(join(selfData,'server.sqlite'));
  try{
    const subjects=['main.owner-user-1','main.member-user-2'];
    for(const [index,subject] of subjects.entries()){
      const account=store.createAccount({email:subject+'@holeai.sso',name:index?'Eleanor':'Vincent',passwordHash:'FIXTURE_NOT_A_CREDENTIAL',role:index?'user':'admin'});accounts.push(account);
      const directory=join(selfData,'workspaces',account.id);mkdirSync(directory,{recursive:true});const db=new domain.AppDatabase(join(directory,'transcendence-os.sqlite'));dbs.push(db);
      const empty=join(root,'empty-'+index);mkdirSync(empty);db.seed(empty);db.ensureProgressionMigration();db.setSetting('company_device_id_v1','device-'+index);
    }
    const org=store.createOrganization({name:'Disposable Company',createdBy:accounts[0].id,ownerDeviceId:'device-0'});store.addMember(org.id,accounts[1].id,'admin');store.setSetting('holeai_org:main',org.id);
    for(let index=0;index<2;index++){dbs[index].setCompanySpace(org.companySpaceId,'device-0');store.registerDevice(org.id,'device-'+index,accounts[index].id,'workspace',index?'Eleanor':'Vincent');}
    const id='wp_'+createHash('sha256').update('rule:company:acct1').digest('hex').slice(0,24);
    dbs[0].saveWorkspaceRecord('db_tasks',{id:'existing-company',title:'Existing shared fixture',status:'Backlog',companyScope:'company',assigneeMode:'explicit',assigneeDeviceIds:['device-0'],
      companyOwnerDeviceId:'device-0',holefmRef:'plan:'+id,manualField:'preserve'});
    store.appendSyncEvents(org.id,'company',dbs[0].companyEventsAfter({}));
    const config={selfApp:APP,selfData,workspaceRoot:ROOT,pins:PINS};
    return {root,selfData,config,domain,dbs,store,accounts,org,companyTaskId:'existing-company',companySourceId:id,
      close(){for(const d of dbs)d.close();store.close();const path=resolve(root);assert.ok(path.startsWith(resolve(temp)+sep));rmSync(path,{recursive:true,force:true});}};
  }catch(e){for(const d of dbs)d.close();store.close();throw e;}
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  const f=await nativeFixture();console.log(JSON.stringify({config:f.config,account_id:f.accounts[0].id,company_task_id:f.companyTaskId,company_source_id:f.companySourceId}));
  process.stdin.once('data',()=>{f.close();process.exit(0);});process.stdin.resume();
}
