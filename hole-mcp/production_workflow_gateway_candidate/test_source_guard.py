"""Actual assembled paired package + imported factory/worker/source closure."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import ModuleType,SimpleNamespace
import unittest
from unittest.mock import patch

from .source_guard import verify_runtime_files,ReviewedMarketingGuard,WorkflowSourceError
from .freeze import build_manifest

ROOT=Path(__file__).resolve().parent.parent


class SourceGuardTests(unittest.TestCase):
    def setUp(self):
        holder=tempfile.TemporaryDirectory(prefix='sg-',dir=ROOT);self.addCleanup(holder.cleanup)
        self.root=Path(holder.name);source=self.root/'module.py';source.write_text('VALUE = 1\n')
        self.value={'schema':'whole-workflow-source-union.v1','files':{'module.py':hashlib.sha256(source.read_bytes()).hexdigest()},
            'modules':{'reviewed_guard_fixture':'module.py'},'namespaces':{},'reviewed_inputs':{}}
        self.manifest=self.root/'manifest.json';self.write()
    def write(self):
        self.manifest.write_text(json.dumps(self.value));self.expected=hashlib.sha256(self.manifest.read_bytes()).hexdigest()
    def test_readonly_exact_file_and_manifest_guard_reject_each_tamper(self):
        before={p:p.read_bytes() for p in self.root.iterdir()}
        self.assertEqual(verify_runtime_files(self.root,self.manifest,self.expected)['files'],1)
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        (self.root/'module.py').write_text('VALUE = 2\n')
        with self.assertRaises(WorkflowSourceError):verify_runtime_files(self.root,self.manifest,self.expected)
        self.manifest.write_text('{}')
        with self.assertRaises(WorkflowSourceError):verify_runtime_files(self.root,self.manifest,self.expected)
    def test_actual_loaded_module_path_cannot_be_substituted_by_untouched_copy(self):
        module=ModuleType('reviewed_guard_fixture');module.__file__=str(self.root/'module.py')
        module.__spec__=SimpleNamespace(origin=module.__file__)
        with patch.dict(sys.modules,{'reviewed_guard_fixture':module}):
            self.assertEqual(verify_runtime_files(self.root,self.manifest,self.expected)['modules'],1)
            module.__file__=str(self.root/'reference.py')
            with self.assertRaisesRegex(WorkflowSourceError,'actual_workflow_import_path_changed'):
                verify_runtime_files(self.root,self.manifest,self.expected)
    def test_path_selector_and_unreviewed_loaded_submodule_are_rejected(self):
        self.value['files']={'../escape.py':'a'*64};self.write()
        with self.assertRaises(WorkflowSourceError):verify_runtime_files(self.root,self.manifest,self.expected)
        self.setUp()
        with patch.dict(sys.modules,{'reviewed_guard_fixture.unreviewed':ModuleType('reviewed_guard_fixture.unreviewed')}):
            with self.assertRaisesRegex(WorkflowSourceError,'unreviewed_workflow_module_loaded'):
                verify_runtime_files(self.root,self.manifest,self.expected)
    def test_actual107_reviewed_native_files_pass_without_any_write(self):
        native=ROOT/'marketing_reconciled_release_candidate/native'
        self.assertEqual(ReviewedMarketingGuard(native)(),107)
    def test_reviewed_namespace_rejects_extra_search_path(self):
        namespace=self.root/'namespace';namespace.mkdir()
        self.value['namespaces']={'reviewed_namespace_fixture':'namespace'};self.write()
        module=ModuleType('reviewed_namespace_fixture');module.__file__=None;module.__spec__=SimpleNamespace(origin=None)
        module.__path__=[str(namespace)]
        with patch.dict(sys.modules,{'reviewed_namespace_fixture':module}):
            self.assertEqual(verify_runtime_files(self.root,self.manifest,self.expected)['namespaces'],1)
            module.__path__.append(str(self.root/'unreviewed'))
            with self.assertRaisesRegex(WorkflowSourceError,'actual_workflow_namespace_path_changed'):
                verify_runtime_files(self.root,self.manifest,self.expected)


class AssembledSourceTests(unittest.TestCase):
    def test_actual_reconciled_package_import_and_runtime_union_then_tamper_and_shadow_denied(self):
        from assemble_reconciled_personal_release import assemble_reconciled
        from test_reconciled_assembly import ReconciledAssembly
        union=build_manifest();fixture=ReconciledAssembly();fixture.setUp();self.addCleanup(fixture.doCleanups)
        archive=ROOT/'output/mcp-personal-reconciled-release-20261017/personal-reconciled-overlay-053019.zip'
        original=hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual(original,'49a6b696a291977119fa3913f799d25785c2d8201d42ee3a943e1520a75b511d')
        assemble_reconciled(archive,original,fixture.baseline,fixture.dest,fixture.releases,fixture.native)
        for name,want in union['files'].items():
            source,target=ROOT/name,fixture.dest/name
            if target.exists():self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(),want,name)
            else:target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
        manifest=fixture.dest/'production_workflow_gateway_candidate/source-union.json'
        manifest.write_text(json.dumps(union,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        expected=hashlib.sha256(manifest.read_bytes()).hexdigest()
        def run(mode):
            child=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(fixture.dest/'production_workflow_gateway_candidate/guard_fixture.py'),
                str(fixture.dest),str(ROOT/'marketing_reconciled_release_candidate/native'),expected,mode],
                cwd=fixture.dest,capture_output=True,text=True,timeout=45)
            self.assertEqual(child.returncode,0,child.stderr)
            return json.loads(child.stdout)
        result=run('clean');self.assertTrue(result['success']);self.assertEqual(result['files'],len(union['files']))
        self.assertTrue(run('shadow')['rejected'])
        path=fixture.dest/'production_workflow_gateway_candidate/catalog.py';path.write_bytes(path.read_bytes()+b'\n# changed executable\n')
        self.assertTrue(run('tamper')['rejected'])
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),original)


if __name__=='__main__':unittest.main(verbosity=2)
