import tempfile
import unittest
from pathlib import Path

from fixtures import fixture
from mpc_macro.macro import prepare, export_rtl
from mpc_macro.macro_contract import MacroError, clock_config, read_json, write_json
from mpc_macro.macro_package import seal, unpack, verify


class ClockTest(unittest.TestCase):
    def test_clock_contract(self):
        self.assertEqual(clock_config({}), {"source": "board", "frequency_mhz": 50})
        self.assertEqual(clock_config({"clock": {"source": "pll"}})["frequency_mhz"], 100)
        for bad in [None, "pll", {}, {"source": "other"}, {"source": "board", "frequency_mhz": 100},
                    {"source": "pll", "frequency_mhz": 50}, {"source": "pll", "frequency_mhz": 100.0},
                    {"source": "pll", "frequency_mhz": True}, {"source": "pll", "divider": 2}]:
            with self.subTest(clock=bad), self.assertRaises(MacroError):
                clock_config({"clock": bad})

    def test_board_exports_use_the_default_format_3_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root, "b" * 32, 10)
            path = root / "macro.json"
            original = read_json(path)
            for i, config in enumerate(({}, {"clock": {"source": "board", "frequency_mhz": 50}})):
                write_json(path, {**original, **config})
                folder = root / f"board-{i}"
                meta = unpack(export_rtl(root, *prepare(root)), folder)
                self.assertEqual(meta["format"], 3)
                self.assertNotIn("clock", meta)
                self.assertEqual(clock_config(meta), {"source": "board", "frequency_mhz": 50})
                self.assertEqual(read_json(folder / "source/macro.json")["clock"], clock_config(meta))

    def test_clock_is_bound_to_preparation_export_and_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture(root, "a" * 32, 9)
            manifest = root / "macro.json"
            data = read_json(manifest)
            rtl = root / "rtl/design.sv"
            rtl.write_text(rtl.read_text().replace("module fifo(", "module fifo #(parameter int MHZ = `MPC_CLOCK_MHZ)("))
            tb = root / "tests/tb.sv"
            tb.write_text(tb.read_text().replace("always #5", "always #(500 / `MPC_CLOCK_MHZ)"))
            board = prepare(root)
            self.assertIn("MHZ = 50", (board[1] / "design.sv").read_text())
            write_json(manifest, {**data, "clock": {"source": "pll"}})
            with self.assertRaisesRegex(MacroError, "after prepare"):
                export_rtl(root, *board)
            prepared = prepare(root)
            folder = root / "unpacked"
            meta = unpack(export_rtl(root, *prepared), folder)
            self.assertEqual(meta["clock"], {"source": "pll", "frequency_mhz": 100})
            self.assertIn("MHZ = 100", (folder / "rtl/design.sv").read_text())
            self.assertIn("500 / 100", (folder / "tests/smoke.sv").read_text())
            meta.pop("clock")
            meta.pop("content_sha256")
            seal(folder, meta)
            with self.assertRaisesRegex(MacroError, "artifact clock"):
                verify(folder)
            data["rtl"]["defines"] = {"MPC_CLOCK_MHZ": 40}
            write_json(manifest, data)
            with self.assertRaisesRegex(MacroError, "MPC_CLOCK_MHZ"):
                prepare(root)
