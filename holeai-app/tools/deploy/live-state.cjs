// One line of the live launch switches (no keys, no message text), for the launch watch:
//   bash tools/deploy/vps.sh 'cat > /tmp/ls.cjs && node /tmp/ls.cjs; rm -f /tmp/ls.cjs' < tools/deploy/live-state.cjs
const {DatabaseSync}=require('node:sqlite');
const db=new DatabaseSync('/opt/holeai/data/workspace.sqlite',{readOnly:true});
const c=JSON.parse(db.prepare("select data from records where kind='meta' and id='stacked'").get()?.data??'{}');
const keys=db.prepare("select id from records where kind='secret' and id like 'key:%:workspace'").all().map(r=>r.id.split(':')[1]).sort().join(',');
const since=Date.now()-3600_000;
const fan=db.prepare("select count(*) n from records where kind='message' and updated_at>? and json_extract(data,'$.role')='fan'").get(since).n;
console.log(`liveSend=${c.liveSend?'ON':'off'} polling=${c.pollSeconds||0}s pilotFans=${(c.pilotFanUserIds||[]).length} keys=${keys||'none'} fanMsgsLastHour=${fan}`);
