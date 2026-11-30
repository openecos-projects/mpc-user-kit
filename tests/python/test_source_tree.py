import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fixtures import ROOT
from check_source_tree import check_index


class SourceTreeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git('init', '-q')
        shutil.copy2(ROOT / '.gitignore', self.root / '.gitignore')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args])

    def file(self, name, text='test input\n'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def test_user_manifest_is_versioned_and_build_outputs_are_ignored(self):
        for name in ('macro.json', 'macro.json.in', 'rtl/Top.sv'):
            self.file(name)
        for name in ('build/run.v', 'dist/macro.tar', 'src/mpc_macro.egg-info/PKG-INFO',
                     'scripts/docs-site/node_modules/runtime.js'):
            self.file(name)
        self.git('add', '-A')
        count, errors = check_index(self.root)
        self.assertEqual(errors, [])
        self.assertEqual(count, 4)

    def test_forced_generated_files_are_rejected(self):
        names = ('build/run.v', 'dist/macro.tar', 'src/mpc_macro.egg-info/PKG-INFO',
                 'scripts/docs-site/node_modules/runtime.js', 'tests/trace.fst')
        for name in names:
            self.file(name)
        self.git('add', '-f', '--', *names)
        _, errors = check_index(self.root)
        for name in names:
            self.assertTrue(any(error.startswith(name + ':') for error in errors), name)

    def test_new_ignore_rules_and_external_symlinks_are_enforced(self):
        self.file('.gitignore', 'local-only.txt\n')
        self.file('local-only.txt')
        (self.root / 'tool').symlink_to('/external/tool')
        self.git('add', '-f', '.gitignore', 'local-only.txt', 'tool')
        _, errors = check_index(self.root)
        self.assertTrue(any('local-only.txt: tracked despite' in error for error in errors))
        self.assertTrue(any('tool: source must be a regular file' in error for error in errors))
