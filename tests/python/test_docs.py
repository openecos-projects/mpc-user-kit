import tempfile
import unittest
from pathlib import Path

from fixtures import ROOT
from check_docs import check_links


class DocumentationLinksTest(unittest.TestCase):
    def test_links_to_removed_files_and_outside_workspace_fail(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            page = root / 'README.md'
            page.write_text('[missing](removed.md)\n[external file](../outside.md)\n')
            errors = check_links(page, root)
            self.assertEqual(len(errors), 2)

    def test_existing_encoded_paths_external_urls_anchors_and_examples(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'a b.md').write_text('target')
            page = root / 'README.md'
            page.write_text('[local](a%20b.md#heading)\n[anchor](#heading)\n'
                            '[web](https://example.com/doc)\n'
                            '```markdown\n[example](not-a-file.md)\n```\n')
            self.assertEqual(check_links(page, root), [])
