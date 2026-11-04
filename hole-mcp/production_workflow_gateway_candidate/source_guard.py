"""Verify executable bytes and actual imported paths in an assembled release.

Trusted pins are authored by the offline review step. Runtime never scans a
checkout to bless new hashes. No authentication, source or native setting changes.
"""
import hashlib
import json
from pathlib import Path,PurePosixPath
import re
import stat
import sys

HERE=Path(__file__).resolve().parent
WORK=HERE.parent
HEX=re.compile(r'^[a-f0-9]{64}$')
MARKETING_PINS='0ffbce06178ef5407f95745822f7b1909fb0a856ab796b002c7cabcf0f8389a9'


class WorkflowSourceError(RuntimeError):
    def __init__(self,code='workflow_runtime_source_changed'):
        self.code=code;super().__init__(code)


def safe_bytes(path,maximum=4*1024*1024):
    path=Path(path).absolute()
    if path.resolve()!=path or any(p.is_symlink() for p in [path,*path.parents]):raise WorkflowSourceError()
    before=path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or not 0<=before.st_size<=maximum:raise WorkflowSourceError()
    raw=path.read_bytes();after=path.stat()
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):raise WorkflowSourceError()
    return raw


def relative(value):
    if (not isinstance(value,str) or '\\' in value or not value or
            PurePosixPath(value).is_absolute() or '..' in PurePosixPath(value).parts or ':' in value):
        raise WorkflowSourceError()
    return value


def verify_runtime_files(root,manifest,expected_sha256,*,check_loaded=True):
    """Pure byte/path check; production RuntimeSourceGuard adds native binding."""
    try:
        if type(check_loaded)is not bool or not isinstance(expected_sha256,str) or not HEX.fullmatch(expected_sha256):raise WorkflowSourceError()
        root=Path(root).absolute();raw=safe_bytes(manifest)
        if hashlib.sha256(raw).hexdigest()!=expected_sha256:raise WorkflowSourceError()
        doc=json.loads(raw)
        if set(doc)!={'schema','files','modules','namespaces','reviewed_inputs'} or doc['schema']!='whole-workflow-source-union.v1':raise WorkflowSourceError()
        files,modules,namespaces=doc['files'],doc['modules'],doc['namespaces']
        if not isinstance(files,dict) or not 1<=len(files)<=4096 or not isinstance(modules,dict) or not isinstance(namespaces,dict):raise WorkflowSourceError()
        for name,want in files.items():
            if not isinstance(want,str) or not HEX.fullmatch(want) or hashlib.sha256(safe_bytes(root/relative(name))).hexdigest()!=want:
                raise WorkflowSourceError()
        for name,path in modules.items():
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*',name) or path not in files:raise WorkflowSourceError()
            if check_loaded and name in sys.modules:
                module=sys.modules[name];expected=root/path
                if Path(module.__file__).absolute()!=expected:raise WorkflowSourceError('actual_workflow_import_path_changed')
                spec=getattr(module,'__spec__',None)
                if spec is not None and Path(spec.origin).absolute()!=expected:raise WorkflowSourceError('actual_workflow_import_path_changed')
        for name,directory in namespaces.items():
            expected=root/relative(directory)
            if name in modules or not expected.is_dir() or expected.resolve()!=expected or (expected/'__init__.py').exists():raise WorkflowSourceError()
            if check_loaded and name in sys.modules:
                module=sys.modules[name]
                if (getattr(module,'__file__',None) is not None or getattr(getattr(module,'__spec__',None),'origin',None) is not None or
                        [Path(p).absolute() for p in module.__path__]!=[expected]):
                    raise WorkflowSourceError('actual_workflow_namespace_path_changed')
        prefixes={name.split('.')[0] for name in [*modules,*namespaces]}
        if check_loaded:
            for name,module in tuple(sys.modules.items()):
                if name.split('.')[0] in prefixes and module is not None and name not in modules and name not in namespaces:
                    raise WorkflowSourceError('unreviewed_workflow_module_loaded')
        return {'files':len(files),'modules':len(modules),'namespaces':len(namespaces),'manifest_sha256':expected_sha256}
    except WorkflowSourceError:raise
    except Exception:raise WorkflowSourceError() from None


class ReviewedMarketingGuard:
    def __init__(self,native_root):self.root=Path(native_root).absolute()
    def __call__(self):
        raw=safe_bytes(HERE/'reviewed-marketing-pins.json')
        if hashlib.sha256(raw).hexdigest()!=MARKETING_PINS:raise WorkflowSourceError('reviewed_marketing_contract_changed')
        pins=json.loads(raw)
        if len(pins)!=107:raise WorkflowSourceError('reviewed_marketing_contract_changed')
        for name,want in pins.items():
            if hashlib.sha256(safe_bytes(self.root/relative(name))).hexdigest()!=want:raise WorkflowSourceError('reviewed_marketing_source_changed')
        return len(pins)


class RuntimeSourceGuard:
    def __init__(self,expected_manifest_sha256,*,native_marketing_root):
        self.expected=expected_manifest_sha256;self.marketing=ReviewedMarketingGuard(native_marketing_root)
    def __call__(self):
        result=verify_runtime_files(WORK,HERE/'source-union.json',self.expected)
        # This requires the actual assembled root/hole_mcp package and its
        # unchanged21-entry binding, never the development reference copy.
        from personal_release_binding_candidate.binding import check_native_package
        check_native_package()
        self.marketing()
        return result
