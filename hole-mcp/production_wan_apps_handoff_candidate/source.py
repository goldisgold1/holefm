"""Compile only native C5 planning validators; no provider or process nodes."""
import ast
import copy
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
from .contracts import require, hashed, digest

HERE = Path(__file__).resolve().parent
APP_SHA = '60d12454d0c256c545fecb3e32f571d43c874e9e83da718a9eb8c62998f9b7f6'
PINS_SHA = '205a2de94c1f984691c9be7725306bafd19a5d5f7d90e6041b8ff6e8add168d8'


class NativeC5Planning:
    def __init__(self, root, *, enabled=False):
        self.root, self.enabled = Path(root).absolute(), enabled
        raw = (HERE / 'source-pins.json').read_bytes()
        require(hashed(raw) == PINS_SHA, 'native_c5_app_source_manifest_changed')
        self.pins = json.loads(raw); self._pin_digest = digest(self.pins)
        self.check()

    def check(self):
        require(type(self.enabled) is bool and self.enabled, 'native_c5_app_planning_disabled')
        require(hashed((HERE / 'source-pins.json').read_bytes()) == PINS_SHA and digest(self.pins) == self._pin_digest,
                'native_c5_app_source_changed')
        for relative, expected in self.pins['native_sources'].items():
            path = self.root / relative
            require(path.is_file() and not any(v.is_symlink() for v in [path, *path.parents]) and hashed(path.read_bytes()) == expected,
                    'native_c5_app_source_changed')
        require(hashed((HERE / 'connected-app-contracts.json').read_bytes()) == APP_SHA == self.pins['connected_app_contracts_sha256'],
                'connected_app_contract_changed')
        return True

    @property
    def digest(self): return digest(self.pins)

    def selected(self, relative, names, namespace=None):
        self.check(); chosen = []
        require(relative in self.pins['native_sources'], 'unreviewed_native_c5_planning_source')
        raw = (self.root / relative).read_bytes()
        require(hashed(raw) == self.pins['native_sources'][relative], 'native_c5_app_source_changed')
        # Parse/execute the exact buffer just verified, never a later reread.
        for node in ast.parse(raw).body:
            targets = {node.name} if isinstance(node, ast.FunctionDef) else {t.id for t in getattr(node, 'targets', []) if isinstance(t, ast.Name)}
            if targets & set(names): chosen.append(node)
        scope = {'Decimal': Decimal, 'InvalidOperation': InvalidOperation, 'Any': object, 'Path': Path, 'json': json,
                 'hashlib': __import__('hashlib'), 'ROOT': self.root, **(namespace or {})}
        exec(compile(ast.Module(body=chosen, type_ignores=[]), '<native-c5-plan-only>', 'exec'), scope)
        require(set(names) <= set(scope), 'native_c5_planning_function_changed')
        return scope

    def limits(self):
        return self.selected('scripts/c5_wan_segment_plan.py', ['KIE_MAX_REFERENCE_VIDEO', 'KIE_MAX_INPUT_PLUS_OUTPUT', 'MAX_REFERENCE_BYTES',
            'STITCH_CHECKS', 'decimal', 'validate_reference_request', 'validate_prepared_clip', 'validate_stitch_qa'])

    def specs(self):
        rows = self.selected('scripts/c5_wan_prepare_references.py', ['SOURCES'])['SOURCES']
        return {ec: {'source_sha256': row['sha256'].lower(), 'segments': row['segments']} for ec, row in rows.items()}

    def checks(self): return self.selected('scripts/c5_wan_segment_runner.py', ['REQUIRED_QA'])['REQUIRED_QA']

    def validate_saved(self, plan, verify_asset):
        scope = self.selected('scripts/c5_wan_segment_runner.py', ['SCHEMA', '_hash', '_immutable', 'load_plan'],
            {'_read': lambda _: copy.deepcopy(plan), '_verify_asset': verify_asset,
             'validate_reference_request': self.limits()['validate_reference_request']})
        value = scope['load_plan'](Path('fixed-private-bound-plan'))
        ec = value['ec_id']; specs = self.specs()
        require(ec in specs and value['source']['sha256'].lower() == specs[ec]['source_sha256'], 'native_c5_source_or_ec_changed')
        require(len(value['segments']) == len(specs[ec]['segments']), 'native_c5_child_count_changed')
        for child, (sid, start, end, output) in zip(value['segments'], specs[ec]['segments']):
            require((child['id'], child['source_start_seconds'], child['source_end_seconds'], child['request']['settings']['duration']) ==
                    (sid, start, end, output), 'native_c5_child_timing_changed')
            actual = Decimal(str(child['request']['reference_video']['duration_seconds']))
            require(abs(actual - (Decimal(end) - Decimal(start))) <= Decimal('.034'), 'native_c5_reference_timing_changed')
        require(value['single_master']['output_seconds'] == sum(v[3] for v in specs[ec]['segments']), 'native_c5_single_master_duration_changed')
        return value

    def app_contract(self):
        self.check(); raw = (HERE / 'connected-app-contracts.json').read_bytes()
        require(hashed(raw) == APP_SHA, 'connected_app_contract_changed'); contract = json.loads(raw)
        require(contract['wan']['catalog_read_succeeded'] is True, 'authenticated_wan_app_schema_missing')
        return contract
