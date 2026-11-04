import copy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from contextlib import closing
import sqlite3
import threading
import unittest

from .assets import ExistingWorkflowAssets
from .reconciled_sources import ReconciledReelSources,reviewed_manifest,MERGED
from .rv_storage import ExistingRVStore
from production_reel_workflow_candidate.local_rv import SCHEMA as RV_SCHEMA

ROOT=Path(__file__).resolve().parent.parent


class AssetSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='as-',dir=ROOT);self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_unknown_owner_asset_read_does_not_create_a_partition(self):
        store=ExistingWorkflowAssets(self.root)
        before=set(self.root.rglob('*'))
        with self.assertRaises(Exception):store.verify('main','main.v','a'*64)
        self.assertEqual(before,set(self.root.rglob('*')))
        data=b'original bytes';sha=hashlib.sha256(data).hexdigest()
        written=store.put('main','main.v',[data],'image/png')
        self.assertEqual(written['sha256'],sha);self.assertEqual(store.verify('main','main.v',sha).read_bytes(),data)
        before=set(self.root.rglob('*'))
        with self.assertRaises(Exception):store.verify('main','main.e',sha)
        self.assertEqual(before,set(self.root.rglob('*')))

    def test_constructor_never_provisions_and_tampered_original_denies(self):
        missing=self.root/'absent'
        with self.assertRaises(Exception):ExistingWorkflowAssets(missing)
        self.assertFalse(missing.exists())
        store=ExistingWorkflowAssets(self.root);sha=store.put('main','main.v',[b'bytes'],'image/png')['sha256']
        path=store.verify('main','main.v',sha);path.write_bytes(b'other')
        with self.assertRaisesRegex(Exception,'integrity_failure'):store.verify('main','main.v',sha)

    def test_rv_saved_reads_are_query_only_and_missing_file_never_recreated(self):
        database=self.root/'rv.sqlite';media=self.root/'rv-media';media.mkdir()
        with closing(sqlite3.connect(database)) as db:db.executescript(RV_SCHEMA)
        lock=threading.RLock();store=ExistingRVStore(database,media,admission=lambda:lock)
        before=database.read_bytes()
        with store.read() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM runs').fetchone()[0],0)
            with self.assertRaises(sqlite3.OperationalError):db.execute("INSERT INTO runs VALUES('forbidden','main','main.v','r','{}','rendering',1)")
        self.assertEqual(before,database.read_bytes())
        with store.transaction() as db:db.execute("INSERT INTO runs VALUES('fixed','main','main.v','r','{}','rendering',1)")
        with store.read() as db:self.assertEqual(db.execute('SELECT count(*) FROM runs').fetchone()[0],1)
        database.unlink()
        with self.assertRaises(Exception):
            with store.read():pass
        self.assertFalse(database.exists())

    def test_reviewed_reel_delta_changes_only_the_semantically_reviewed_file(self):
        upstream=ROOT/'production_reel_workflow_candidate/native-source-manifest.json'
        before=upstream.read_bytes();old=json.loads(before);merged=reviewed_manifest()
        old['evidence_only']['core/business_view.py']['sha256']=MERGED
        self.assertEqual(merged,old);self.assertEqual(upstream.read_bytes(),before)

    def test_actual_merged_native_closure_and_fragment_compiler_pass_then_drift_denies(self):
        # Use the current reviewed desktop closure, replacing only the exact
        # four reconciled native files in this disposable private source copy.
        manifest=reviewed_manifest();native=Path('C:/Users/Administrator/Documents/reels-expert')
        for relative in [*manifest['files'],*manifest.get('evidence_only',{})]:
            source=(ROOT/'marketing_reconciled_release_candidate/native'/relative
                    if (ROOT/'marketing_reconciled_release_candidate/native'/relative).is_file() else native/relative)
            if not source.is_file():self.skipTest('Reviewed native source closure unavailable')
            target=self.root/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
        # The payload layout is fixed in the reconciliation receipt; use that
        # reviewed server file if the general native desktop still has old BV.
        candidates=[ROOT/'marketing_reconciled_release_candidate/native/core/business_view.py',
                    ROOT/'marketing_reconciled_release_candidate/payload/marketing/core/business_view.py',
                    ROOT/'marketing_reconciled_release_candidate/core/business_view.py',
                    ROOT/'server-snapshot-20261017T051259Z/server/core/business_view.py']
        destination=self.root/'core/business_view.py'
        if hashlib.sha256(destination.read_bytes()).hexdigest()!=MERGED:
            selected=next((p for p in candidates if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==MERGED),None)
            if selected is None:self.skipTest('Exact reviewed server business_view payload unavailable')
            shutil.copyfile(selected,destination)
        sources=ReconciledReelSources(self.root)
        self.assertTrue(sources.check());self.assertFalse(sources.fixture_only)
        self.assertTrue(callable(sources.get('core/production_qa.py','required_checks')))
        destination.write_bytes(destination.read_bytes()+b'\n# unauthorized drift\n')
        with self.assertRaises(Exception):sources.check()


if __name__=='__main__':unittest.main(verbosity=2)
