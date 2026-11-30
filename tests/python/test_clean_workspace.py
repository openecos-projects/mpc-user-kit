import tempfile
import unittest
from pathlib import Path

from fixtures import ROOT
from mpc_macro.clean import clean_generated


class CleanupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'project'
        self.root.mkdir()


    def file(self, name, content='keep'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path


    def test_public_cleanup_preserves_design_and_export(self):
        keep = [self.file(name) for name in ('macro.json', 'rtl/MacroTop.sv', 'dist/revision.tar')]
        cache = self.file('scripts/__pycache__/macro.pyc')
        self.file('build/prepared/design.sv')
        clean_generated(self.root, ('build',), ('scripts', 'tests'))
        self.assertTrue(all(path.exists() for path in keep))
        self.assertFalse(cache.exists())
        self.assertFalse((self.root / 'build').exists())


    def test_unsafe_explicit_paths_are_rejected(self):
        for name in ('..', '.', '/tmp'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                clean_generated(self.root, (name,), ())
