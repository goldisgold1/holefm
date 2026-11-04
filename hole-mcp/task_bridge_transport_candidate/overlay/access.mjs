/** Server-only fixed existing DB factory. No constructor, migration, account,
 * device, grant or organization creation. No path/tenant selector is a tool arg. */
import {DatabaseSync} from 'node:sqlite';
import {readFileSync,realpathSync,lstatSync,statSync} from 'node:fs';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {allowed,publicUser} from '../../_inspect/holeai/server/accounts.ts';
import {loadDomain} from '../../task_bridge_candidate/self/domain.mjs';
import {assertIdentity,fail,sha,canonical,SUBJECT} from '../../task_bridge_candidate/self/common.mjs';
const HERE=dirname(fileURLToPath(import.meta.url));
export class NativeSelfAccess{
  constructor({selfApp,selfData,workspaceRoot=resolve(HERE,'../..'),pins,verifiedTeam}={}){
    if(!pins||typeof verifiedTeam!=='function')fail('native_access_unavailable','Pinned source and verified native user reader required',503);
    this.app=realpathSync(selfApp);this.data=realpathSync(selfData);this.root=realpathSync(workspaceRoot);this.pins=pins;this.verifiedTeam=verifiedTeam;
  }
  assertSources(){for(const [p,h] of Object.entries(this.pins)){let actual;try{actual=sha(readFileSync(join(this.root,p)));}catch{fail('native_source_changed','Reviewed native source is unavailable',503);}
    if(actual!==h)fail('native_source_changed','Reviewed native source changed',503);}}
  canonical(p,directory=false){let s;try{s=lstatSync(p);}catch{fail('native_workspace_unavailable','Existing native workspace required',503);}
    if(s.isSymbolicLink()||realpathSync(p)!==resolve(p)||!(directory?s.isDirectory():s.isFile())||!directory&&s.nlink!==1)
      fail('native_workspace_unavailable','Native canonical path rejected',503);
    return s;
  }
  verify(i){
    assertIdentity(i);this.assertSources();
    const team=this.verifiedTeam(i),actors=team?.users?.filter(u=>u.id===i.user_id);
    if(team?.tenant!==i.tenant||!Array.isArray(team?.users)||team.users.length>100||actors?.length!==1||actors[0].disabled||actors[0].removed||
      !allowed(publicUser(actors[0]),'/api/self','GET')||!allowed(publicUser(actors[0]),'/api/marketing','GET'))
      fail('native_mode_revoked','The current native actor must retain Self and Marketing access');
    this.canonical(this.data,true);this.canonical(join(this.data,'workspaces'),true);
    const registry=join(this.data,'server.sqlite'),directory=join(this.data,'workspaces',i.account_id),path=join(directory,'transcendence-os.sqlite');
    this.canonical(directory,true);const ws=this.canonical(path),server=this.canonical(registry);
    const db=new DatabaseSync(registry,{readOnly:true});try{
      const a=db.prepare('SELECT id,email,status FROM accounts WHERE id=?').get(i.account_id);
      if(!a||a.status!=='active'||a.email!==i.subject.toLowerCase()+'@holeai.sso')fail('native_account_revoked','Current own native SSO account required');
    }finally{db.close();}
    return {path,registry,device:ws.dev,inode:ws.ino,serverDevice:server.dev,serverInode:server.ino};
  }
  async open(i,{readOnly=true}={}){
    const proof=this.verify(i),domain=await loadDomain(this.app,this.pins);
    const database=Object.create(domain.AppDatabase.prototype),store=Object.create(domain.ServerStore.prototype);
    database.path=proof.path;store.path=proof.registry;
    try{database.db=new DatabaseSync(proof.path,{readOnly});store.db=new DatabaseSync(proof.registry,{readOnly:true});}
    catch{database.db?.close();store.db?.close();fail('native_workspace_unavailable','Existing native database handles are unavailable',503);}
    let closed=false;
    try{
      for(const db of [database.db,store.db]){db.exec('PRAGMA foreign_keys=ON;PRAGMA busy_timeout=2000');if(readOnly)db.exec('PRAGMA query_only=ON');}
      database.auditWritesSinceRetention=0;database.companyApplying=false;database.companyRewardsReconciling=false;
      database.progressionMigrationInProgress=false;database.performanceArchiveInProgress=false;
      database.companyDeviceId=()=>database.getSetting('company_device_id_v1')||fail('native_device_missing','Existing native device identity is required',409);
      const membership=()=>{
        const m=store.membershipFor(i.account_id);
        if(!m||store.getSetting('holeai_org:'+i.tenant)!==m.org.id||database.companySpaceId()!==m.org.companySpaceId)
          fail('company_membership_unavailable','Current managed native organization and space required');
        const devices=store.listDevices(m.org.id);if(devices.length>500)fail('native_size_bound','Company device directory exceeds bound',409);
        // 2026-10-18: a person may run Self on several devices; the own workspace setting picks the device.
        const own=devices.filter(d=>d.accountId===i.account_id&&d.kind==='workspace'&&d.deviceId===database.companyDeviceId());
        if(own.length!==1)fail('native_device_binding_mismatch','Current own workspace device is ambiguous');
        return m;
      };
      const members=()=>{
        const m=membership(),team=this.verifiedTeam(i);
        if(!team||team.tenant!==i.tenant||!Array.isArray(team.users)||team.users.length>100||!/^[a-f0-9]{64}$/.test(team.revision??''))fail('native_team_unavailable','Current verified HoleAI team required',503);
        const users=new Map();
        for(const u of team.users){if(!u||typeof u.id!=='string'||users.has(u.id))fail('native_team_unavailable','Ambiguous verified team',503);users.set(u.id,u);}
        const rows=store.listMembers(m.org.id),devices=store.listDevices(m.org.id);if(rows.length>100)fail('native_size_bound','Company membership exceeds bound',409);
        const result=[];
        for(const row of rows){
          if(row.status!=='active'||!row.email.endsWith('@holeai.sso'))continue;
          const subject=row.email.slice(0,-'@holeai.sso'.length),prefix=i.tenant+'.';if(!subject.startsWith(prefix)||!SUBJECT.test(subject))continue;
          const user=users.get(subject.slice(prefix.length));
          if(!user||user.disabled||user.removed||`${i.tenant}.${user.id}`.toLowerCase()!==subject||!allowed(publicUser(user),'/api/self','GET'))continue;
          const candidates=devices.filter(d=>d.accountId===row.accountId&&d.kind==='workspace');
          if(!candidates.length||candidates.filter(d=>d.deviceId===row.deviceId).length!==1)continue;
          const nativeRole=user.role==='owner'?'owner':user.title==='coo'?'admin':'member';if(row.role!==nativeRole)continue;
          result.push({member_id:'member_'+sha([m.org.id,row.accountId,row.deviceId]).slice(0,32),account_id:row.accountId,device_id:row.deviceId,
            subject:`${i.tenant}.${user.id}`,user_id:user.id,login:user.username,name:row.name,role:row.role});
        }
        const memberRevision=sha({org:m.org,role:m.role,team_revision:team.revision,members:result});
        if(!result.some(r=>r.account_id===i.account_id&&r.subject===i.subject))fail('native_team_revoked','The actor is no longer a verified native Company member');
        return {org:m.org,role:m.role,members:result,team_revision:team.revision,revision:memberRevision};
      };
      const recheck=()=>{if(closed)fail('native_handle_closed');const p=this.verify(i);if(canonical(p)!==canonical(proof))fail('native_workspace_replaced','Native handle changed');};
      return {database,store,domain,identity:i,readOnly,membership,members,recheck,
        close:()=>{if(!closed){closed=true;database.db.close();store.db.close();}}};
    }catch(e){database.db.close();store.db.close();throw e;}
  }
}
