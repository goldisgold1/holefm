"""Fixed operator-only C5 saved-plan mapping; never a public path selector."""
from dataclasses import dataclass
import copy
import json
from pathlib import Path
from .contracts import require, digest, hashed


@dataclass(frozen=True)
class C5PlanFile:
    tenant: str
    subject: str
    native_plan_id: str
    native_plan_snapshot_digest: str
    queue_id: str
    queue_revision: str
    path: Path
    file_sha256: str
    reference: str


def unique(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, 'duplicate_native_c5_plan_field'); value[key] = item
    return value


class FixedC5PlanFiles:
    def __init__(self, bindings=(), *, enabled=False):
        self.bindings, self.enabled = tuple(bindings), enabled
        require(type(enabled) is bool and all(type(v) is C5PlanFile for v in self.bindings), 'explicit_fixed_c5_plan_bindings_required')

    def _binding(self, p, queue_id):
        require(self.enabled is True, 'fixed_c5_plan_files_disabled')
        selected = [v for v in self.bindings if (v.tenant, v.subject, v.queue_id) == (p.tenant, p.subject, queue_id)]
        require(len(selected) == 1, 'current_owned_c5_child_plan_binding_missing')
        return selected[0]

    def _read(self, binding):
        path = binding.path.absolute()
        require(path == path.resolve() and path.is_file() and not any(v.is_symlink() for v in [path, *path.parents]) and
                0 < path.stat().st_size <= 2_000_000, 'bounded_fixed_c5_plan_required')
        raw = path.read_bytes(); require(hashed(raw) == binding.file_sha256, 'fixed_c5_plan_file_changed')
        return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: _nonfinite())

    def current(self, p, record, owned):
        binding = self._binding(p, owned['queue_id'])
        require(binding.native_plan_id == record['native_plan']['id'] and binding.native_plan_snapshot_digest == record['native_plan_digest'] and
                binding.queue_revision == digest(owned['item']) and binding.reference, 'current_owned_c5_binding_revision_changed')
        return copy.deepcopy(self._read(binding)), binding.reference

    def verify_asset(self, p, owned, row):
        body = self._read(self._binding(p, owned['queue_id']))
        allowed = [body['source'], body['motion_manifest'], body['route_selection'], body['appearance_qa']]
        allowed += [r for s in body['segments'] for r in s['request']['reference_images'] + [s['request']['reference_video']]]
        require(any(v and v.get('path') == row.get('path') and v.get('sha256', '').lower() == row.get('sha256', '').lower() for v in allowed),
                'fixed_c5_plan_asset_not_bound')
        path = Path(row['path']).absolute()
        require(path == path.resolve() and path.is_file() and not any(v.is_symlink() for v in [path, *path.parents]) and
                0 < path.stat().st_size <= 100_000_000 and hashed(path.read_bytes()) == row['sha256'].lower(), 'fixed_c5_bound_asset_changed')
        return True


def _nonfinite(): raise ValueError('nonfinite_native_c5_plan_rejected')
