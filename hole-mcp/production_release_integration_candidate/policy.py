"""Reject an effective existing unit that cannot contain proposed production I/O."""
import hashlib
from pathlib import PurePosixPath
import shlex


def graph_paths(value,marketing_root,workspace_root):
    """Fixed code-derived I/O ceiling for the concrete production graph.

    No desired path list can remove an actual native/journal dependency. The
    declared lists must equal this projection before any constructor runs.
    """
    def fixed(path):
        path=PurePosixPath(str(path))
        if not path.is_absolute() or '..' in path.parts or any(c in str(path) for c in ('%','*','?','[',']','\\','\n','\r',' ')):
            raise ValueError('literal_production_graph_path_required')
        return str(path)
    root=fixed(marketing_root);workspace=fixed(workspace_root)
    native='/opt/holeai/app';data='/opt/holeai/data';storage='/var/lib/hole-mcp/production-workflow'
    reads={native,workspace,root+'/core',root+'/scripts',root+'/clients',root+'/state',storage,
           data+'/workspace.sqlite',data+'/generate/media',fixed(value['native']['dependency_root']),fixed(value['native']['parser_root']),
           fixed(value['binaries']['node']),fixed(value['binaries']['ffprobe'])}
    writes={root+'/state',storage}
    if value['rv_enabled']:reads.add(fixed(value['binaries']['ffmpeg']))
    if value['vault_write_enabled']:
        # SQLite WAL/SHM and native media cleanup require the parent directories.
        writes.update({data,data+'/generate/media'})
    if value['upload_enabled'] or value['catalog_capture_enabled']:reads.add(data+'/keys.secret')
    if value['worker_enabled']:
        transport=value['transport']
        if transport['wavespeed'] or transport['kie']:reads.add(root+'/.env')
        if transport['wavespeed']:reads.add(root+'/mcp_server')
        if transport['kling']:
            # The actual CLI's existing credential/config storage is not
            # source-defined here. No guessed $HOME/.config grant is accepted.
            raise ValueError('actual_kling_existing_account_storage_mapping_required')
    return tuple(sorted(reads)),tuple(sorted(writes))


def declared_graph_paths(policy,value,marketing_root,workspace_root):
    reads,writes=graph_paths(value,marketing_root,workspace_root)
    for key,expected in (('read_paths',reads),('write_paths',writes)):
        declared=policy.get(key)
        if (not isinstance(declared,list) or any(not isinstance(p,str) for p in declared)
                or len(set(declared))!=len(declared) or set(declared)!=set(expected)):
            raise ValueError('effective_policy_must_cover_exact_production_graph')
    return reads,writes


def fields(raw):
    if not isinstance(raw,bytes) or len(raw)>128000:raise ValueError('bounded_effective_unit_required')
    text=raw.decode('utf-8')
    if '\\\n' in text:raise ValueError('flattened_effective_unit_required')
    result={}
    for line in text.splitlines():
        line=line.strip()
        if not line or line.startswith(('#',';','[')):continue
        if '=' not in line:raise ValueError('effective_unit_parse_failed')
        key,value=line.split('=',1)
        result.setdefault(key,[]).append(value)
    return result


def paths(values):
    result=[]
    for value in values:
        if not value:result=[];continue
        for token in shlex.split(value):
            token=token.lstrip('-+')
            if not token.startswith('/') or any(x in token for x in ('%','*','?','[',']','..')):raise ValueError('literal_effective_unit_paths_required')
            result.append(PurePosixPath(token))
    return result


def verify_effective_policy(raw,expected_sha256,*,read_paths,write_paths):
    """Pure validation, never a chmod, mount, unit or grant action.

    OS observation must supply the current merged effective unit and reviewed
    digest; a desired template cannot prove the live sandbox. Runtime startup
    also requires root's current-role/source/FD validator, outside this parser.
    """
    if hashlib.sha256(raw).hexdigest()!=expected_sha256:raise ValueError('effective_unit_changed')
    policy=fields(raw)
    denied=paths(policy.get('InaccessiblePaths',[]))
    writable=paths(policy.get('ReadWritePaths',[]))
    reads=paths([' '.join(read_paths)]);writes=paths([' '.join(write_paths)])
    for path in reads+writes:
        if any(path==target or path.is_relative_to(target) for target in denied):raise ValueError('effective_unit_denies_production_path')
    strict=(policy.get('ProtectSystem') or [''])[-1]=='strict'
    if strict:
        for path in writes:
            if not any(path==target or path.is_relative_to(target) for target in writable):raise ValueError('effective_unit_write_path_not_approved')
    if len(set(reads))!=len(reads) or len(set(writes))!=len(writes):raise ValueError('duplicate_production_path')
    return {'effective_unit_sha256':expected_sha256,'required_reads':list(map(str,reads)),
            'required_writes':list(map(str,writes)),'settings_changed':False}
