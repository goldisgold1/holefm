"""Explicit semantic rebase of the frozen Reel source contract.

Only business_view.py evidence changes to the reviewed server snapshot. No
runtime hashes are learned from the live filesystem and no upstream file changes.
"""
import hashlib
import json
from pathlib import Path

from generation_candidate.batch_mcp.engine import BatchError
from production_reel_workflow_candidate.source import NativeSources,HERE as FROZEN

HERE=Path(__file__).resolve().parent
OLD='4ec88c6961eedd0c5241f17446108a301214385b6383a577304210ec1d682885'
MERGED='5ee468449eef19aea5eb3beba9da1d5189b31d24af4d743d1f6c90018869bb87'
BASE_MANIFEST='f3ec599421dcde297293ca88817d7c53eab9ece87e73c15d5292da93385f2e42'


def reviewed_manifest():
    raw=(FROZEN/'native-source-manifest.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=BASE_MANIFEST:raise BatchError('reviewed_reel_baseline_changed')
    old=json.loads(raw)
    row=old.get('evidence_only',{}).get('core/business_view.py')
    if not isinstance(row,dict) or row.get('sha256')!=OLD:raise BatchError('reviewed_reel_baseline_changed')
    merged=json.loads(json.dumps(old));merged['evidence_only']['core/business_view.py']['sha256']=MERGED
    return merged


class ReconciledReelSources(NativeSources):
    def __init__(self,root):
        self.root=Path(root).absolute();self.fixture_only=False
        self.manifest=reviewed_manifest();self._loaded={}
        self.check()

    def check(self):
        if self.fixture_only is not False or self.manifest!=reviewed_manifest():raise BatchError('reconciled_reel_contract_changed')
        if self.root.resolve()!=self.root or any(p.is_symlink() for p in [self.root,*self.root.parents]):
            raise BatchError('reconciled_reel_root_unsafe')
        # Base checks exact native originals, fixed fragment hashes and every
        # evidence-only policy file. Its get() still executes the same fragments.
        return super().check()
