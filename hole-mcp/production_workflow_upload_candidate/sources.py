"""Exact current native import paths and private runtime source closure."""
import hashlib
from pathlib import Path
import re
import sys
from production_approval_candidate.contracts import digest
from .contracts import fail

HERE=Path(__file__).resolve().parent;WORK=HERE.parent
NATIVE=('store.ts','keys.ts','wavespeed.ts','production-native-writers.mjs')
RUNTIME=('__init__.py','contracts.py','sources.py','consent.py','runtime.py','receipts.py','originals.py',
    'native_upload.mjs','runtime_worker.mjs','child_exec.py')
FROZEN={'shared/upload.mjs':'production_bootstrap_candidate/production-upload.mjs',
    'shared/node_admission.mjs':'production_node_admission_candidate/node_admission.mjs',
    'shared/native_writers.mjs':'production_node_admission_candidate/native_writers.mjs',
    'python/original_runtime.py':'production_runtime_candidate/runtime.py',
    'python/consent.py':'production_runtime_candidate/consent.py',
    'python/access.py':'production_access_candidate/access.py',
    'python/browser.py':'production_bootstrap_candidate/browser.py',
    'python/workflow_review.py':'production_workflow_review_candidate/review.py',
    'python/output_originals.py':'production_workflow_gateway_candidate/originals.py',
    'python/upload_receipts.py':'production_bootstrap_candidate/uploads.py',
    'python/native_originals.py':'production_provider_candidate/originals.py',
    'python/approval_contracts.py':'production_approval_candidate/contracts.py',
    'python/approval_service.py':'production_approval_candidate/service.py',
    'python/approval_store.py':'production_approval_candidate/store.py',
    'python/approval_access.py':'production_approval_candidate/access.py',
    'python/admission.py':'production_admission_candidate/native_admission.py'}
NAMES=frozenset(['native/server/'+n for n in NATIVE]+['runtime/'+n for n in RUNTIME]+list(FROZEN))

class WorkflowPins:
    def __init__(self,native_root,expected):
        self.native_root,self.expected=Path(native_root).absolute(),dict(expected)
        if set(self.expected)!=NAMES or any(not isinstance(v,str) or not re.fullmatch('[a-f0-9]{64}',v) for v in self.expected.values()):fail('exact_workflow_upload_source_union_required')
    def paths(self):return {name:self.native_root/name[7:] if name.startswith('native/') else HERE/name[8:] if name.startswith('runtime/') else WORK/FROZEN[name] for name in NAMES}
    def __call__(self):
        paths=self.paths()
        checked=set()
        for name,path in paths.items():
            # Share directory validation within this single check only. Every
            # subsequent critical verification starts from a fresh empty set.
            for parent in path.parents:
                if parent not in checked:
                    if parent.is_symlink() or parent.resolve(strict=True)!=parent:fail('workflow_upload_source_path_unsafe')
                    checked.add(parent)
            if (path.is_symlink() or not path.is_file() or path.stat().st_nlink!=1 or path.stat().st_size>4*1024*1024
                    or hashlib.sha256(path.read_bytes()).hexdigest()!=self.expected[name]):fail('workflow_upload_source_changed')
        loaded={name[:-3].replace('/','.'):'runtime/'+name for name in RUNTIME if name.endswith('.py') and name!='__init__.py'}
        loaded={'production_workflow_upload_candidate.'+name:path for name,path in loaded.items()}
        loaded.update({relative[:-3].replace('/','.'):name for name,relative in FROZEN.items() if relative.endswith('.py')})
        for module_name,name in loaded.items():
            module=sys.modules.get(module_name)
            if module is not None and Path(module.__file__).absolute()!=paths[name]:fail('workflow_upload_loaded_source_mismatch')
        return digest(self.expected)
