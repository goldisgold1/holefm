/** Extra Self READ ops (owner-approved 2026-10-18). Database handle is read-only; any write throws. */
import {readFileSync,existsSync} from 'node:fs';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
import {DatabaseSync} from 'node:sqlite';
const SELF_APP='/opt/transcendence/app';
let Accounting;
async function accountingClass(){
  if(Accounting)return Accounting;
  let source=readFileSync(join(SELF_APP,'out/server/index.js'),'utf8');
  const NL=String.fromCharCode(10),marker=NL+'const config = loadConfig();';
  if(source.indexOf(marker)<0||source.indexOf(marker)!==source.lastIndexOf(marker))throw Object.assign(new Error('Self accounting loader requires review for this release'),{code:'domain_version_changed',status:503});
  source=source.slice(0,source.indexOf(marker));
  const require=createRequire(join(SELF_APP,'package.json'));
  source=source.replace(/from "(zod|openai)"/g,(_m,name)=>'from '+JSON.stringify(pathToFileURL(require.resolve(name)).href));
  source+=NL+'export {AccountingService};'+NL;
  ({AccountingService:Accounting}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64')));
  return Accounting;
}
async function accounting(database){
  const A=await accountingClass(),a=Object.create(A.prototype),db=database.path&&!existsSync(database.path+'-wal')&&!existsSync(database.path+'-shm')?new DatabaseSync(new URL('file://'+database.path+'?immutable=1'),{readOnly:true}):new DatabaseSync(database.path,{readOnly:true});
  db.exec('PRAGMA query_only=ON');a.db=db;a.appDatabase=database;a.companyMetricChanged=()=>{};a.closed=false;return a;
}
const DAY=864e5;
const fail=(code,message,status=400)=>{throw Object.assign(new Error(message),{code,status});};
const DATE=/^\d{4}-\d{2}-\d{2}$/;
function page(rows,a){const limit=Math.min(Math.max(a.limit??20,1),50),offset=Math.min(Math.max(a.offset??0,0),10000);
  return {items:rows.slice(offset,offset+limit),total:rows.length,offset,next_offset:offset+limit<rows.length?offset+limit:null};}
export async function selfExtraCall(op,a,{database}){
  const date=a.date??new Date().toISOString().slice(0,10);
  if(!DATE.test(date))fail('invalid_arguments','date must be YYYY-MM-DD');
  if(op==='habits')return page(database.list('habits'),a);
  if(op==='sleep')return database.getSleepOverview(date);
  if(op==='time'){
    const days=Math.min(Math.max(a.days??7,1),31),end=Date.parse(date+'T23:59:59Z'),start=end-days*DAY;
    const v=database.getTimeTrackingDashboard({start,end});
    const {entries,...rest}=v||{};return {...rest,entries:page(Array.isArray(entries)?entries:[],a)};
  }
  if(op==='performance'){
    const v=database.getPerformanceOverview(date),weeks=Array.isArray(v?.weeks)?v.weeks:[],n=Math.min(Math.max(a.weeks??4,1),12);
    return {...v,weeks:weeks.slice(-n),weeks_total:weeks.length};
  }
  if(op==='accounting'){
    const month=a.month??date.slice(0,7);if(!/^\d{4}-\d{2}$/.test(month))fail('invalid_arguments','month must be YYYY-MM');
    const acct=await accounting(database);
    try{const v=acct.dashboard(a.book_id??null,month);const {entries,...rest}=v||{};return {...rest,entries:page(Array.isArray(entries)?entries:[],a)};}finally{acct.db.close();}
  }
  if(op==='accounting_summary'){const acct=await accounting(database);try{return acct.motivationSummary();}finally{acct.db.close();}}
  fail('private_protocol_invalid','Unknown Self read');
}
