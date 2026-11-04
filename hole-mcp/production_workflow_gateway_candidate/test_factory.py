"""No-effect activation and type boundaries; full factory flow is composition."""
from pathlib import Path
import tempfile
import unittest

from .factory import compose_workflow

ROOT=Path(__file__).resolve().parent.parent


class FactoryPolicyTests(unittest.TestCase):
    def arguments(self,root):
        return dict(access=None,engine=None,native_originals=None,admission=lambda:None,
            review_database=root/'not-created.sqlite',inspection_database=root/'not-created-inspection.sqlite',
            source_guard=lambda:(_ for _ in ()).throw(AssertionError('no source read before activation/type checks')),
            public_origin='https://example.test',ffprobe_binary=root/'absent',ffprobe_sha256='0'*64)
    def test_disabled_factory_is_identity_without_native_source_or_filesystem_work(self):
        with tempfile.TemporaryDirectory(prefix='fp-',dir=ROOT) as directory:
            root=Path(directory);self.assertIsNone(compose_workflow(object(),**self.arguments(root)))
            self.assertEqual(list(root.iterdir()),[])
    def test_wrong_types_or_non_https_origin_deny_before_any_storage_creation(self):
        with tempfile.TemporaryDirectory(prefix='fp-',dir=ROOT) as directory:
            root=Path(directory);args=self.arguments(root)
            with self.assertRaisesRegex(ValueError,'actual_private_workflow_services_required'):
                compose_workflow(object(),**args,enabled=True)
            args['public_origin']='http://unapproved.example'
            with self.assertRaisesRegex(Exception,'https_review_origin_required'):
                compose_workflow(object(),**args,enabled=True)
            self.assertEqual(list(root.iterdir()),[])
    def test_integer_activation_flag_cannot_enable_private_composition(self):
        with self.assertRaisesRegex(ValueError,'explicit_workflow_composition_flag_required'):
            compose_workflow(object(),**self.arguments(ROOT),enabled=1)


if __name__=='__main__':unittest.main(verbosity=2)
