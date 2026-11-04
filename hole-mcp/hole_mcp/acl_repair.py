"""Prepared, root-only repair of previously approved read ACLs after inode replacement.

Dry-run by default. A root-owned immutable policy, not gateway configuration, fixes
the exact files, expected owners and existing read-service UID. No recursive ACL,
default ACL, chmod, chown, credential read, SQL, data content or tenant operation.
"""
import argparse,json,os,pwd,re,stat,subprocess
from pathlib import Path

def bits(value):return (4 if value[0]=='r' else 0)|(2 if value[1]=='w' else 0)|(1 if value[2]=='x' else 0)
def perms(value):return ('r' if value&4 else '-')+('w' if value&2 else '-')+('x' if value&1 else '-')

def proposed_acl(raw,grantee):
    entries={}
    for line in raw.splitlines():
        line=line.split('#',1)[0].strip()
        if not line:continue
        parts=line.split(':')
        if len(parts)!=3 or parts[0] not in {'user','group','mask','other'} or not re.fullmatch('[r-][w-][x-]',parts[2]):raise PermissionError('ACL format requires review')
        entries[(parts[0],parts[1])]=bits(parts[2])
    if not {('user',''),('group',''),('other','')}<=entries.keys():raise PermissionError('Incomplete source ACL')
    existing=entries.get(('user',str(grantee)))
    if existing is not None and existing!=4:raise PermissionError('An existing service grant differs from the approved read-only grant')
    old_mask=entries.get(('mask',''),entries[('group','')]);new_mask=old_mask|4
    for key,value in entries.items():
        masked=key[0]=='group' or key[0]=='user' and key[1] and key[1]!=str(grantee)
        if masked and value&new_mask!=value&old_mask:raise PermissionError('Repair would widen another existing ACL entry')
    if existing==4 and old_mask&4:return None
    return 'u:'+str(grantee)+':r--,m::'+perms(new_mask)

def repair_file(path,*,grantee,expected_owner,apply=False):
    path=Path(path)
    try:descriptor=os.open(path,os.O_RDONLY|os.O_CLOEXEC|os.O_NOFOLLOW)
    except FileNotFoundError:return 'absent'
    try:
        info=os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=expected_owner:raise PermissionError('Source inode ownership or type changed')
        if path.stat(follow_symlinks=False).st_ino!=info.st_ino:raise PermissionError('Source was replaced during permission review')
        reference='/proc/self/fd/'+str(descriptor)
        result=subprocess.run(['getfacl','-cpn',reference],capture_output=True,text=True,check=True,pass_fds=(descriptor,),timeout=3)
        change=proposed_acl(result.stdout,grantee)
        if change is None:return 'unchanged'
        if not apply:return 'would_repair'
        subprocess.run(['setfacl','--no-mask','-m',change,reference],capture_output=True,text=True,check=True,pass_fds=(descriptor,),timeout=3)
        return 'repaired'
    finally:os.close(descriptor)

def validate_policy(policy):
    uid=pwd.getpwnam('hole-mcp').pw_uid
    if set(policy)!={'grantee_uid','files','self_accounts'} or policy['grantee_uid']!=uid:raise PermissionError('Policy must target only the existing read-service account')
    accounts=policy['self_accounts']
    if set(accounts)!={'Vincent','Eleanor'} or any(not re.fullmatch('[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',value) for value in accounts.values()):raise PermissionError('Policy must contain exactly the approved Self bindings')
    allowed={}
    for base,owner in [('/opt/holeai/data/workspace.sqlite',pwd.getpwnam('holeai').pw_uid),('/opt/transcendence/data/server.sqlite',pwd.getpwnam('tos').pw_uid)]:
        for suffix in ('','-wal','-shm'):allowed[base+suffix]=owner
    for account in accounts.values():
        for suffix in ('','-wal','-shm'):allowed['/opt/transcendence/data/workspaces/'+account+'/transcendence-os.sqlite'+suffix]=pwd.getpwnam('tos').pw_uid
    for name in ['work_planning.json','accounts.json','campaigns.json','episode_cards.json','usr_workflow.json','production_monitoring.json']:
        allowed['/home/admin/reels-expert/state/'+name]=0
    files=policy['files']
    if not isinstance(files,list) or len(files)!=len(allowed) or {r.get('path') for r in files}!=set(allowed):raise PermissionError('Policy paths differ from the fixed approved source families')
    if any(set(r)!={'path','owner_uid'} or r['owner_uid']!=allowed[r['path']] for r in files):raise PermissionError('Policy source owners require review')
    return uid,files

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--policy',type=Path,default=Path('/etc/hole-mcp/source-acl-policy.json'));parser.add_argument('--apply-approved-acl-repair',action='store_true');args=parser.parse_args()
    if os.geteuid()!=0:raise PermissionError('This operator-only helper requires root')
    info=args.policy.stat(follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:raise PermissionError('A root-owned policy with no group/other write access is required')
    uid,files=validate_policy(json.loads(args.policy.read_text()))
    counts={}
    for item in files:
        status=repair_file(item['path'],grantee=uid,expected_owner=item['owner_uid'],apply=args.apply_approved_acl_repair)
        counts[status]=counts.get(status,0)+1
    print(json.dumps({'applied':args.apply_approved_acl_repair,'source_count':len(files),'counts':counts,'data_content_read':False}))

if __name__=='__main__':main()
