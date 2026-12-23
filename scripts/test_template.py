#!/usr/bin/env python3
"""Exercise the template in a disposable project without editing user sources."""
from __future__ import annotations
import argparse
import shutil
import sys
import tempfile
from pathlib import Path
from mpc_macro.simulation import run
from mpc_macro.macro_package import unpack
from mpc_macro.macro_contract import clock_config, read_json, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verilator', default='verilator')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    logs = root / 'build/template-test'
    logs.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='mpc-user-kit-') as temp:
        work = Path(temp)
        for name in ('Makefile', 'macro.json.in', 'rtl', 'tests/MacroTb.sv'):
            source, target = root / name, work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        command = ['make', f'PYTHON={sys.executable}', f'VERILATOR={args.verilator}']
        run([*command, 'init', 'doctor', 'check', 'trace', 'export'], work, logs / 'template.log', 600)
        assert (work / 'build/waves/rtl-smoke.fst').stat().st_size > 0
        archive = next((work / 'dist').glob('*.tar'))
        manifest = unpack(archive, work / 'relocated')
        assert manifest['cell'] == 'MacroTop' and set(manifest['views']) == {'rtl'}
        assert 'clock' not in manifest and clock_config(manifest) == {'source': 'board', 'frequency_mhz': 50}
        path = work / 'macro.json'
        write_json(path, {**read_json(path), 'clock': {'source': 'pll', 'frequency_mhz': 100}})
        run([*command, 'trace', 'export'], work, logs / 'pll.log', 600)
        pll_archive, = set((work / 'dist').glob('*.tar')) - {archive}
        pll = unpack(pll_archive, work / 'relocated-pll')
        assert pll['clock'] == {'source': 'pll', 'frequency_mhz': 100}
        assert pll['uid'] == manifest['uid'] and pll['rtl_sha256'] == manifest['rtl_sha256']
        assert "500 / 100" in (work / 'relocated-pll/tests/smoke.sv').read_text()
        run([*command, 'clean'], work, logs / 'clean.log', 30)
        assert not (work / 'build').exists()
        assert archive.is_file() and (work / 'macro.json').is_file()
    print('USER KIT TEMPLATE PASS: init, check, trace, export, relocation, 50/100 MHz, clean')


if __name__ == '__main__':
    main()
