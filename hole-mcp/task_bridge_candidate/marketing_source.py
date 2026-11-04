"""Fixed, saved-native Marketing source packets for native Add to Self.

No source task is created, assigned or scheduled by this reader. The original
Marketing source ID and plan:<id> relationship remain authoritative.
"""
from contextlib import closing
import copy,hashlib,json,re,sqlite3
from pathlib import Path

from hole_mcp.security import Fault
from hole_mcp.backend import read_guard

ID=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,199}$')
LOGIN=re.compile(r'^[a-z0-9][a-z0-9._-]{1,31}$')

def fail(code,status=403):raise Fault(code,'The canonical Marketing task context is unavailable for this connection',status)
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def identifier(value):
    if not isinstance(value,str) or not ID.fullmatch(value):fail('invalid_arguments',400)
    return value


class HoleUsers:
    """Exact indexed main-tenant user projection, with no secret fields read."""
    def __init__(self,database,*,check_sources):
        self.path=Path(database).absolute();self.check_sources=check_sources
    def _query(self,condition,value):
        self.check_sources()
        if any(p.is_symlink() for p in (self.path,*self.path.parents)) or not self.path.is_file():fail('identity_source_unavailable',503)
        # condition is chosen only by these two fixed methods. No generic query
        # API, password/hash/salt, session token or settings record is returned.
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=1.5)) as db:
            db.execute('PRAGMA query_only=ON')
            rows=db.execute("SELECT id,json_extract(data,'$.id'),json_extract(data,'$.username'),"
              "json_extract(data,'$.role'),json_extract(data,'$.modes'),json_extract(data,'$.disabled'),"
              "json_extract(data,'$.removed'),json_extract(data,'$.title') FROM records WHERE kind='user' AND "+condition+' LIMIT 3',(value,)).fetchall()
        if len(rows)!=1:return None
        key,user_id,login,role,modes,disabled,removed,title=rows[0]
        if (key!=user_id or disabled or removed or role not in {'owner','member'} or not isinstance(user_id,str) or
                not isinstance(login,str) or not LOGIN.fullmatch(login)):return None
        try:modes=json.loads(modes) if isinstance(modes,str) else []
        except ValueError:return None
        if role!='owner' and (not isinstance(modes,list) or 'self' not in modes):return None
        identifier(user_id)
        return {'id':user_id,'username':login,'user_id':user_id,'subject':'main.'+user_id,'login':login,'role':role,
                'modes':['chatting','marketing','generate','self'] if role=='owner' else modes,
                'title':title,'disabled':False,'removed':False}
    def by_login(self,login):
        if not isinstance(login,str) or not LOGIN.fullmatch(login):return None
        return self._query("json_extract(data,'$.username')=?",login)
    def by_subject(self,subject):
        if not isinstance(subject,str) or not subject.startswith('main.'):return None
        return self._query('id=?',identifier(subject[5:]))


class NativeMarketingSource:
    def __init__(self,backend,users,*,source_pins,enabled=False):
        self.backend,self.users,self.pins,self.enabled=backend,users,dict(source_pins),enabled
        if type(enabled) is not bool or not self.pins:fail('task_source_configuration_required',503)
    def check(self):
        if not self.enabled:fail('task_source_disabled',503)
        for name,expected in self.pins.items():
            path=Path(self.backend.marketing_root)/name
            if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
                fail('native_task_source_changed',503)
    def _ready(self,p):
        self.check()
        if (p.tenant!='main' or p.owner not in {'Vincent','Eleanor'} or
                {'Vincent':('owner','ceo'),'Eleanor':('member','coo')}.get(p.owner)!=(p.role,p.task_owner_id)):
            fail('native_owner_binding_required')
        p.require('marketing.read')
        self.backend._market(p)  # fixed actual native HoleAI identity check
        return self.current_actor(p)
    def current_actor(self,p):
        """Cheap fresh native owner/title/mode binding for commit callbacks."""
        self.check()
        actor=self.users.by_subject(p.subject)
        if (actor is None or actor['role']!=p.role or
                p.owner=='Eleanor' and actor.get('title')!='coo'):fail('current_native_identity_required')
        return actor
    def _team(self,planner):
        raw=planner._read(planner.STATE/'team.json',{'members':[],'ai':{}})
        members=raw.get('members') if isinstance(raw,dict) else None
        if not isinstance(members,list) or len(members)>20:fail('native_team_unavailable',503)
        seen=set();verified=[];unavailable=[]
        for row in members:
            if not isinstance(row,dict):fail('native_team_unavailable',503)
            member_id=identifier(row.get('id'))
            if member_id in seen:fail('native_team_unavailable',503)
            seen.add(member_id)
            login=row.get('login');user=self.users.by_login(login)
            if user is None:
                unavailable.append({'member_id':member_id,'reason':'native_login_not_currently_resolvable'});continue
            verified.append({'member_id':member_id,'label':str(row.get('name') or row.get('title') or member_id)[:160],**user})
        if len({r['subject'] for r in verified})!=len(verified):fail('ambiguous_native_team_identity',409)
        return {'schema':'verified-marketing-team.v1','tenant':'main','revision':digest({'raw':raw,'verified':verified}),
                'members':verified,'unavailable':unavailable}
    def team(self,p):
        self._ready(p)
        with self.backend._read_context():return self._team(self.backend._m('work_planning'))
    def native_team(self,p):
        """Private Node factory input; still only native public user fields."""
        team=self.team(p)
        # The authenticated actor's native access is independent of a planner
        # login alias. Read the same current subject used by grant/native checks;
        # never infer that actor from a display name or a task owner alias.
        actor=self.current_actor(p)
        users=[actor]+[self.users.by_subject(row['subject']) for row in team['members'] if row['subject']!=p.subject]
        return {'tenant':team['tenant'],'revision':team['revision'],'users':users}
    def packet(self,p,task_id):
        identifier(task_id);self._ready(p)
        with self.backend._read_context():
            planner=self.backend._m('work_planning')
            try:view=planner.view(task_id=task_id)
            except planner.WorkPlanningError as e:fail(e.code,e.status)
            task=copy.deepcopy(view['task']);team=self._team(planner)
            if task.get('id')!=task_id or not isinstance(task.get('source_key'),str) or planner._source_id(task['source_key'])!=task_id:
                fail('native_task_identity_changed',503)
            owner=next((r for r in team['members'] if r['member_id']==task.get('owner')),None)
            if task.get('archived_at') or task.get('deleted_at'):fail('source_task_archived',409)
            # Per-task source revision remains stable if unrelated work changes.
            # The full native planner revision is separately returned as context.
            canonical={k:task.get(k) for k in ('id','source_key','title','details','owner','scheduled_date','status','links',
                         'source_eligible','source_waiting','history','updated_at','done_checks','done_evidence')}
            packet={'schema':'marketing-self-task.v1','tenant':'main','task_id':task_id,
                'canonical_source_key':task['source_key'],'holefmRef':'plan:'+task_id,
                'source_revision':digest(canonical),'team_revision':team['revision'],
                'title':task['title'],'details':task.get('details',''),'status':task['status'],
                'source_eligible':task.get('source_eligible',True),
                'scheduled_date':task.get('scheduled_date'),'planned_week_start':None,
                # Native manual Add permits any visible business item; unlike
                # automatic import it does not require source-owner==actor.
                # Legacy aliases never become invented assignee identities.
                'owner':{k:owner[k] if owner else None for k in ('login','user_id','subject')}}
            return packet,team,{'task':task,'marketing_plan_revision':view['revision']}
