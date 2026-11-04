/** Fixed backend ownership check. Constructor performs no app boot or migrations. */
import {DatabaseSync} from 'node:sqlite';
import {existsSync,realpathSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {loadSelfDomain} from './domain_loader.mjs';
import {fail} from './self_task_writes.mjs';

const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;
export function createWriteAccess(config) {
  const handles=new Map();
  const ro=path=>{
    const canonical=realpathSync(path);
    if(handles.has(canonical))return handles.get(canonical);
    const db=new DatabaseSync(canonical,{readOnly:true});db.exec('PRAGMA query_only=ON; PRAGMA busy_timeout=1500');handles.set(canonical,db);return db;
  };
  let Store;
  const context=async (identity,scope='self.tasks.write')=>{
    if(config.enabled!==true)fail('activation_required','Self writes have not been activated');
    const binding=config.bindings?.[identity?.subject];
    if(!binding||binding.tenant!=='main'||identity.tenant!=='main'||!identity.subject.startsWith('main.')||
       !['Vincent','Eleanor'].includes(binding.owner)||identity.owner!==binding.owner||identity.role!==binding.role||identity.account_id!==binding.self_account_id||
       !UUID.test(identity.account_id??'')||scope!=='self.tasks.write'||!identity.scopes?.includes(scope)) fail('forbidden','The approved Self write binding rejected this request');
    if(config.verifyCurrentIdentity) await config.verifyCurrentIdentity(identity);
    else {
      if(!Store)({Store}=await import(pathToFileURL(join(config.chatApp,'server/store.ts')).href));
      const store=Object.create(Store.prototype);store.db=ro(join(config.chatData,'workspace.sqlite'));
      const user=store.get('user',identity.subject.slice(5));
      if(!user||user.disabled||user.removed||user.role!==binding.role||
         !((identity.owner==='Vincent'&&user.role==='owner')||(user.name??'').trim().toLowerCase()===identity.owner.toLowerCase())||
         (user.role!=='owner'&&!user.modes?.includes('self'))) fail('forbidden','Current backend ownership or Self permission has changed');
    }
    const account=ro(join(config.selfData,'server.sqlite')).prepare('SELECT id,email,status FROM accounts WHERE id=?').get(identity.account_id);
    if(!account||account.status!=='active'||account.email!==identity.subject.toLowerCase()+'@holeai.sso') fail('forbidden','The current Self account binding rejected this request');
    const directory=resolve(config.selfData,'workspaces',identity.account_id);
    const expected=join(directory,'transcendence-os.sqlite');
    if(!existsSync(expected)||realpathSync(directory)!==directory||realpathSync(expected)!==expected) fail('forbidden','The approved workspace file requires review');
    const {AppDatabase,PlanningService,calendarFields,PROGRESSION_MIGRATION_KEY}=await loadSelfDomain(config.selfApp);
    const database=Object.create(AppDatabase.prototype);
    database.path=expected;database.db=new DatabaseSync(expected);
    database.db.exec('PRAGMA foreign_keys=ON; PRAGMA busy_timeout=1500; PRAGMA synchronous=FULL');
    database.auditWritesSinceRetention=0;
    database.companyApplying=false;database.companyRewardsReconciling=false;
    database.progressionMigrationInProgress=false;database.performanceArchiveInProgress=false;
    database.companyDeviceId=()=>database.getSetting('company_device_id_v1')||fail('domain_unavailable','Saved device identity is missing',503);
    const planning=Object.create(PlanningService.prototype);
    planning.database=database;planning.calendar=undefined;planning.changed=undefined;
    planning.taskCalendarWrites=new Map();planning.workBlockCalendarWrites=new Map();
    return {database,planning,calendarFields,progressionKey:PROGRESSION_MIGRATION_KEY,identity,close:()=>database.db.close()};
  };
  return {context,close:()=>{for(const db of handles.values())db.close();handles.clear();}};
}
