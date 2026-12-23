import tempfile
import unittest
from pathlib import Path

from fixtures import fixture
from mpc_macro.macro import prepare, export_rtl
from mpc_macro.macro_contract import MacroError, read_json, write_json
from mpc_macro.macro_package import seal, unpack, verify


class ClockTest(unittest.TestCase):
    def test_single_clock_is_supplied_by_the_soc(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root, "b" * 32, 10)
            folder = root / "unpacked"
            prepared = prepare(root)
            meta = unpack(export_rtl(root, *prepared), folder)
            self.assertEqual(meta["format"], 3)
            for data in (prepared[0], meta, read_json(folder / "source/macro.json")):
                self.assertNotIn("clock", data)
            meta.pop("content_sha256")
            seal(folder, {**meta, "clock": {"source": "pll"}})
            with self.assertRaisesRegex(MacroError, "clock"):
                verify(folder)
            path = root / "macro.json"
            for source in ("board", "pll"):
                write_json(path, {**read_json(path), "clock": {"source": source}})
                with self.assertRaisesRegex(MacroError, "clock"):
                    prepare(root)
