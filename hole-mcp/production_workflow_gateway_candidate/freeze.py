"""Explicit offline review authoring; never a runtime repin or deployment."""
import ast
import hashlib
import json
from pathlib import Path
import re
import shutil

HERE=Path(__file__).resolve().parent;WORK=HERE.parent
INPUTS={
 'production_vault_candidate/frozen-manifest.json':'012e50a0d1c120598ce9ee7b36af0970168295d5b761185c47cd14e8f7a0cad1',
 'production_vault_transport_candidate/frozen-manifest.json':'72008512ed77b17746e8973d7192f3396edffbbe9c5a15e52690f4571b0d96c7',
 'production_plan_authoring_candidate/file-manifest.json':'404ce7db9a21cd13e44f3d35b9ea25b7747fcecfaa459a7910fc137a69483f3d',
 'production_studio_recipe_candidate/frozen-manifest.json':'4055a1fc76c786c4bec318aa77ededdcd88605d34be22d7bb68f1dd6006aae25',
 'production_studio_native_context_candidate/frozen-manifest.json':'9e3c03ae9e76571b30887cbfeb3dc4e85ad0d796bb46de4fc80ab6fea64cd41a',
 'production_workflow_review_candidate/frozen-manifest.json':'903f5f3d42261a8bd3fdf0eb50c215daa3415af6ef515782707f1cf8cc71fa5f',
 'production_workflow_upload_candidate/file-manifest.json':'e20b708078c99fe4272090f82bf4e848ba23acf386ad9888df7ceb159d743aec',
 'production_reel_workflow_candidate/frozen-manifest.json':'317f55e7452eada68fc28c76bbb385722aea381a04c59c7b4847a4285e32c391',
}


def sha(raw):return hashlib.sha256(raw).hexdigest()
def native_module(path):
    parts=path.relative_to(WORK).with_suffix('').parts
    if parts[-1]=='__init__':parts=parts[:-1]
    return '.'.join(parts) if all(re.fullmatch('[A-Za-z_][A-Za-z0-9_]*',p) for p in parts) else None
def resolve(name):
    stem=WORK.joinpath(*name.split('.'))
    for candidate in (stem.with_suffix('.py'),stem/'__init__.py'):
        if candidate.is_file():return candidate
    return None


def build_manifest():
    files={};modules={};namespaces={};todo=[]
    def add(path,want=None):
        path=Path(path).absolute();path.relative_to(WORK)
        if path.resolve()!=path or any(p.is_symlink() for p in [path,*path.parents]):raise ValueError('review_source_path_unsafe')
        raw=path.read_bytes();actual=sha(raw)
        if want is not None and actual!=want:raise ValueError('frozen_dependency_drift:'+path.relative_to(WORK).as_posix())
        name=path.relative_to(WORK).as_posix()
        if name in files and files[name]!=actual:raise ValueError('source_identity_conflict')
        first=name not in files;files[name]=actual
        if path.suffix=='.py':
            module=native_module(path)
            if module:modules[module]=name
            if first:todo.append(path)
    for name,want in INPUTS.items():
        manifest=WORK/name;add(manifest,want);doc=json.loads(manifest.read_bytes())
        entries=doc['files'];entries=entries.items() if isinstance(entries,dict) else ((r['path'],r) for r in entries)
        for relative,row in entries:
            add(manifest.parent/relative,row if isinstance(row,str) else row['sha256'])
    # Same reviewed107 native dictionary, copied without changing the original.
    native=WORK/'marketing_reconciled_release_candidate/reviewed-marketing-pins.json'
    if sha(native.read_bytes())!='0ffbce06178ef5407f95745822f7b1909fb0a856ab796b002c7cabcf0f8389a9':raise ValueError('reconciliation_dictionary_changed')
    target=HERE/'reviewed-marketing-pins.json'
    if not target.exists():shutil.copyfile(native,target)
    if target.read_bytes()!=native.read_bytes():raise ValueError('separate_reviewed_dictionary_changed')
    add(target)
    for path in sorted(HERE.glob('*.py')):add(path)
    add(HERE/'engine-source-overlay.json')
    while todo:
        path=todo.pop();module=native_module(path)
        if module is None:continue
        package=module.split('.') if path.name=='__init__.py' else module.split('.')[:-1]
        imports=[]
        for node in ast.walk(ast.parse(path.read_bytes(),filename=str(path))):
            if isinstance(node,ast.Import):imports.extend(a.name for a in node.names)
            elif isinstance(node,ast.ImportFrom):
                prefix=package[:len(package)-node.level+1] if node.level else []
                base='.'.join(prefix+([node.module] if node.module else []))
                if base:imports.append(base)
                imports.extend(base+'.'+a.name if base else a.name for a in node.names)
        for name in imports:
            if name.startswith('hole_mcp'):continue # actual package has its separate21-entry guard
            candidate=resolve(name)
            if candidate is None:continue
            for end in range(1,len(name.split('.'))):
                parent_name='.'.join(name.split('.')[:end]);parent=resolve(parent_name)
                if parent is not None and parent.name=='__init__.py':add(parent)
                elif parent is None:
                    directory=WORK.joinpath(*parent_name.split('.'))
                    if directory.is_dir():namespaces[parent_name]=directory.relative_to(WORK).as_posix()
            add(candidate)
    # Fixed runtime resources referenced by the actual selected private ports.
    for name in ('production_vault_candidate/source-manifest.json','production_vault_transport_candidate/source-manifest.json',
                 'production_workflow_upload_candidate/runtime-pins.json','personal_release_binding_candidate/native-package-pins.json'):
        add(WORK/name)
    # Follow explicit source dependencies already reviewed by frozen components.
    for name in ('production_reel_workflow_candidate/integration-dependencies.json',
                 'production_workflow_review_candidate/dependency-pins.json'):
        doc=json.loads((WORK/name).read_bytes())
        entries=doc.get('files',doc)
        for relative,row in entries.items():
            if isinstance(row,str) and re.fullmatch('[a-f0-9]{64}',row):add(WORK/relative,row)
            elif isinstance(row,dict) and 'sha256' in row:add(WORK/relative,row['sha256'])
    return {'schema':'whole-workflow-source-union.v1','files':dict(sorted(files.items())),
        'modules':dict(sorted(modules.items())),'namespaces':dict(sorted(namespaces.items())),'reviewed_inputs':INPUTS}


def main():
    target=HERE/'source-union.json'
    if target.exists():raise ValueError('Existing reviewed source union is immutable; create a new reviewed version')
    value=build_manifest();target.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    print(json.dumps({'files':len(value['files']),'modules':len(value['modules']),'manifest_sha256':sha(target.read_bytes()),'activation':False}))

if __name__=='__main__':main()
