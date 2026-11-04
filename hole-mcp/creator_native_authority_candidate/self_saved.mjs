/** Existing personal Self DBs only. No domain/app constructor or touchSession. */
import {join} from 'node:path';
import {canonicalPath,fail,UUID,readDatabase,json,boundedRows,admitRows,sha} from './common.mjs';

export class PersonalSavedReader{
  constructor({dataRoot,isCompanyRecord}={}){this.root=dataRoot;this.company=isCompanyRecord;}
  verify({tenant,subject,account_id}){
    if(!UUID.test(account_id??'')||typeof this.company!=='function')fail('self_mapping_unverified');
    canonicalPath(this.root,true);canonicalPath(join(this.root,'workspaces'),true);
    canonicalPath(join(this.root,'workspaces',account_id),true);
    const path=join(this.root,'workspaces',account_id,'transcendence-os.sqlite');
    const proof=canonicalPath(path);
    const account=readDatabase(join(this.root,'server.sqlite'),db=>db.prepare('SELECT id,email,status FROM accounts WHERE id=?').get(account_id));
    if(!account||account.id!==account_id||account.status!=='active'||account.email!==`${subject.toLowerCase()}@holeai.sso`)fail('self_mapping_unverified');
    readDatabase(path,db=>db.prepare('SELECT id,data_json,updated_at FROM workspace_records LIMIT 0').all());
    return {tenant,subject,account_id,...proof};
  }
  listSaved(identity,originalProof){
    const fresh=this.verify(identity);
    if(fresh.path!==originalProof.path||fresh.device!==originalProof.device||fresh.inode!==originalProof.inode)fail('self_mapping_unverified');
    return readDatabase(fresh.path,db=>{
      admitRows(db,"SELECT data_json AS payload FROM workspace_records WHERE json_extract(data_json,'$.databaseId')='db_tasks' ORDER BY updated_at DESC,id LIMIT 10001");
      const rows=boundedRows(db.prepare("SELECT id,data_json FROM workspace_records WHERE json_extract(data_json,'$.databaseId')='db_tasks' ORDER BY updated_at DESC,id LIMIT 10001").all());
      const parent=db.prepare('SELECT id,data_json FROM workspace_records WHERE id=?');
      return rows.map(row=>{
        const wrapper=json(row.data_json);
        if(wrapper.databaseId!=='db_tasks'||row.id!==`db_tasks:${wrapper.recordId}`||wrapper.id!==row.id||wrapper.values?.id&&wrapper.values.id!==wrapper.recordId)fail('self_record_binding_invalid',503);
        const values={...wrapper.values,id:wrapper.recordId};
        if(wrapper.archived===true||this.company(values)||values.companyOwnerDeviceId||values.companyCalendarOwnerDeviceId||values.assigneeDeviceIds?.length)return null;
        let parentCompany;
        if(values.projectId){
          const found=parent.get(`db_projects:${values.projectId}`);
          if(found){
            const p=json(found.data_json);
            if(p.databaseId!=='db_projects'||p.recordId!==values.projectId||p.id!==found.id)fail('self_record_binding_invalid',503);
            parentCompany=!!(p.archived||this.company(p.values)||p.values?.companyOwnerDeviceId||p.values?.assigneeDeviceIds?.length);
          }
          if(parentCompany!==false)return null;
        }
        return {values,archived:false,parentCompany,revision:sha(JSON.stringify(wrapper)),updatedAt:wrapper.updatedAt??null};
      }).filter(Boolean);
    });
  }
}
