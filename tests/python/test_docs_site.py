import fcntl
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from fixtures import ROOT
from prepare_docs_site import copy_published_docs, prepare_docs_site


class DocumentationSiteTest(unittest.TestCase):
    def setUp(self):
        (ROOT / 'build').mkdir(exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(prefix='export-test-', dir=ROOT / 'build'))
        self.addCleanup(shutil.rmtree, self.directory)
        self.output = self.directory / 'kit'


    def test_public_docs_and_theme_have_no_private_pages(self):
        pages = set(json.loads((ROOT / 'scripts/config/docs.json').read_text())['pages'])
        site = self.directory / 'site'
        copy_published_docs(ROOT, site)
        actual = {p.relative_to(site).as_posix() for p in site.rglob('*.md')}
        self.assertEqual(actual, pages | {f'en/{page}' for page in pages})

    def test_docs_prepare_keeps_existing_site_on_failure_and_replaces_cleanly(self):
        root = self.directory / 'docs-workspace'
        site = root / 'scripts/docs-site'
        for relative in ('.vitepress', 'public', 'node_modules'):
            (site / relative).mkdir(parents=True)
        (site / '.vitepress/config.mts').write_text('export default {}')
        output = root / 'build/docs-site'
        (output / '.vitepress').mkdir(parents=True)
        (output / '.vitepress/config.mts').write_text('export default {}')
        old = output / 'old-page.md'
        old.write_text('working preview')
        with patch('prepare_docs_site.copy_published_docs', side_effect=ValueError('invalid docs')):
            with self.assertRaisesRegex(ValueError, 'invalid docs'):
                prepare_docs_site(root, output)
        self.assertEqual(old.read_text(), 'working preview')
        (site / 'node_modules').rmdir()
        with self.assertRaisesRegex(ValueError, 'dependencies are missing'):
            prepare_docs_site(root, output)
        self.assertEqual(old.read_text(), 'working preview')
        (site / 'node_modules').mkdir()
        with patch('prepare_docs_site.copy_published_docs',
                   side_effect=lambda _, dest: (dest / 'index.md').write_text('new docs')), old.open() as reader:
            prepare_docs_site(root, output)
            self.assertEqual(reader.read(), 'working preview')
        self.assertFalse(old.exists())
        self.assertEqual((output / 'index.md').read_text(), 'new docs')
        self.assertTrue((output / 'node_modules').is_symlink())


    def test_generators_reject_unrelated_nonempty_outputs(self):
        self.output.mkdir()
        keep = self.output / 'keep.txt'
        keep.write_text('input data')
        for operation in (prepare_docs_site,):
            with self.subTest(generator=operation.__name__):
                with self.assertRaisesRegex(ValueError, 'not owned'):
                    operation(ROOT, self.output)
                self.assertEqual(keep.read_text(), 'input data')


    def test_public_page_paths_cannot_escape_allowlisted_roots(self):
        root = self.directory / 'workspace'
        config = root / 'scripts/config/docs.json'
        config.parent.mkdir(parents=True)
        for locale in ('cn', 'en'):
            (root / 'docs' / locale).mkdir(parents=True)
        secret = root / 'docs/secret.md'
        secret.write_text('private document')
        for page in ('../secret.md', str(secret.resolve())):
            config.write_text(json.dumps({'pages': [page]}))
            with self.assertRaisesRegex(ValueError, 'invalid relative path'):
                copy_published_docs(root, self.output)
            self.assertEqual(secret.read_text(), 'private document')
            self.assertFalse((self.directory / 'secret.md').exists())
        (root / 'docs/cn/index.md').symlink_to(secret)
        config.write_text(json.dumps({'pages': ['index.md']}))
        with self.assertRaisesRegex(ValueError, 'path escapes root'):
            copy_published_docs(root, self.output)


    def test_concurrent_generators_do_not_replace_each_others_output(self):
        lock = self.output.with_name(self.output.name + '.lock')
        with lock.open('w') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            for operation in (prepare_docs_site,):
                with self.assertRaisesRegex(ValueError, 'another generator'):
                    operation(ROOT, self.output)
                self.assertFalse(self.output.exists())
