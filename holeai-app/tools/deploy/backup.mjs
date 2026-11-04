// Nightly HoleAI backup (cron 3:30, installed as /opt/holeai/backup.mjs): a consistent snapshot of the live data and of each
// creator account's workspace, 14 days kept on the server. tools/deploy/offsite.sh then sends an encrypted copy to Google Drive.
import {DatabaseSync} from "node:sqlite";
import {existsSync,mkdirSync,readdirSync,unlinkSync,statSync} from "node:fs";
const dir="/opt/holeai/backups",stamp=new Date().toISOString().slice(0,10);
/** A consistent copy of a live database (VACUUM INTO); a second run the same day replaces that day's copy. */
const snap=(src,dest)=>{const db=new DatabaseSync(src,{readOnly:true});try{if(existsSync(dest))unlinkSync(dest);db.exec(`VACUUM INTO '${dest}'`);}finally{db.close();}};
snap("/opt/holeai/data/workspace.sqlite",`${dir}/workspace-${stamp}.sqlite`);
const tenants="/opt/holeai/data/tenants";
if(existsSync(tenants)){
  mkdirSync(`${dir}/tenants`,{recursive:true});
  for(const id of readdirSync(tenants)){const src=`${tenants}/${id}/workspace.sqlite`;if(/^[a-z0-9]+$/i.test(id)&&existsSync(src))snap(src,`${dir}/tenants/${id}-${stamp}.sqlite`);}
}
const prune=d=>{if(!existsSync(d))return;for(const f of readdirSync(d))if(/\.sqlite$/.test(f)&&Date.now()-statSync(`${d}/${f}`).mtimeMs>14*86400_000)unlinkSync(`${d}/${f}`);};
prune(dir);prune(`${dir}/tenants`);
console.log(`${new Date().toISOString()} backup ok: ${stamp}`);
