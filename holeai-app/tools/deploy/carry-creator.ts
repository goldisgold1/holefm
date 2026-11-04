// Move day (docs/LAUNCH-TONIGHT.md step 7): carry one creator's QA work into the live data. Run only with both servers stopped
// on these files (one writer per database). Backs the target up first (data/backups/), then copies from QA:
//   her settings (the whole config: selling, pacing, negotiation, persona, content limits, texting, voice lines: copied, never read),
//   her scripts and her vault (with its descriptions), her life (storylines, today), her imported chats, playbook and moves, and
//   every QA feedback record (the owner's flags, likes and "what I'd send" count for every creator).
// Her live fans, conversations, platform links and fan lists are left as they are. Prints counts only.
//   npx tsx tools/deploy/carry-creator.ts --from <qa workspace.sqlite> --to <live workspace.sqlite> --creator <id> [--dry]
import {mkdirSync} from 'node:fs';
import {dirname,join,resolve} from 'node:path';
import {DatabaseSync} from 'node:sqlite';

const args=process.argv.slice(2),opt=(n:string)=>{const i=args.indexOf(`--${n}`);return i>=0?args[i+1]:undefined;};
const from=resolve(opt('from')??''),to=resolve(opt('to')??''),creatorId=opt('creator')??'',dry=args.includes('--dry');
if(!opt('from')||!opt('to')||!creatorId)throw new Error('Pass --from <qa db> --to <live db> --creator <id>');
const src=new DatabaseSync(from,{readOnly:true}),dst=new DatabaseSync(to);
const row=(db:DatabaseSync,kind:string,id:string)=>db.prepare('SELECT data,creator_id,updated_at FROM records WHERE kind=? AND id=?').get(kind,id) as {data:string;creator_id:string;updated_at:number}|undefined;
const put=(kind:string,id:string,data:string,creator:string)=>dst.prepare('INSERT INTO records(kind,id,creator_id,data,updated_at) VALUES(?,?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data,creator_id=excluded.creator_id,updated_at=excluded.updated_at').run(kind,id,creator,data,Date.now());

const qaCreator=row(src,'creator',creatorId),liveCreator=row(dst,'creator',creatorId);
if(!qaCreator)throw new Error('Creator not in QA');if(!liveCreator)throw new Error('Creator not in the live data');
if(!dry){
  const backup=join(dirname(to),'backups',`workspace-before-carry-${new Date().toISOString().replace(/[:.]/g,'-').slice(0,19)}.sqlite`);
  mkdirSync(dirname(backup),{recursive:true});dst.exec(`VACUUM INTO '${backup.replace(/'/g,"''")}'`);console.log(`backup: ${backup}`);
}
const counts:Record<string,number>={};const add=(k:string)=>counts[k]=(counts[k]??0)+1;
const plan:{kind:string;id:string;data:string;creator:string}[]=[];
// Her settings: the QA config over the live one; the live record keeps its own identity fields and gets a new revision.
{const live=JSON.parse(liveCreator.data),qa=JSON.parse(qaCreator.data);plan.push({kind:'creator',id:creatorId,data:JSON.stringify({...live,config:qa.config,revision:(live.revision??1)+1}),creator:creatorId});add('settings');}
// Her scripts, vault and life: one record each, keyed by her id.
for(const kind of ['scripts','catalog','life'])if(row(src,kind,creatorId)){plan.push({kind,id:creatorId,data:row(src,kind,creatorId)!.data,creator:creatorId});add(kind);}
// Her chats, playbook, moves and her day: every record of these kinds that is hers.
for(const kind of ['chat_import','playbook','moves','life_day'])
  for(const r of src.prepare('SELECT id,data,creator_id FROM records WHERE kind=? AND creator_id=?').all(kind,creatorId) as {id:string;data:string;creator_id:string}[]){plan.push({kind,id:r.id,data:r.data,creator:r.creator_id});add(kind);}
// The owner's QA feedback, all of it (it counts for every creator); records already live stay.
for(const r of src.prepare("SELECT id,data,creator_id FROM records WHERE kind='qa_feedback'").all() as {id:string;data:string;creator_id:string}[])
  if(!row(dst,'qa_feedback',r.id)){plan.push({kind:'qa_feedback',id:r.id,data:r.data,creator:r.creator_id});add('qa_feedback');}
if(!dry){dst.exec('BEGIN');try{for(const p of plan)put(p.kind,p.id,p.data,p.creator);dst.exec('COMMIT');}catch(e){dst.exec('ROLLBACK');throw e;}}
console.log(`${dry?'would carry':'carried'}:`,counts);
src.close();dst.close();
