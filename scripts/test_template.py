#!/usr/bin/env python3
"""Exercise the template in a disposable project without editing user sources."""
from __future__ import annotations
import argparse
from contextlib import redirect_stderr
import io
import shutil
import sys
import tempfile
from pathlib import Path
from mpc_macro.macro_contract import MacroError
from mpc_macro.simulation import run
from mpc_macro.macro_package import unpack


def check_feedback(work, command, logs, archive):
    source = work / 'rtl/MacroTop.sv'
    good = source.read_text()
    original = archive.read_bytes()
    for target, bit, bad in [
        ('check', 1, good.replace('io_in[2]', 'io_in[3] ? ~io_in[1] : io_in[2]')),
        ('export', 72, good.replace("71'b0", "~io_in[72], 70'b0")
                          .replace("73'b11", "{1'b1, 72'b11}")),
        ('lint', 1, good.replace('io_in[2], heartbeat', '~io_in[0], io_in[1]')),
    ]:
        source.write_text(bad)
        log = logs / f'feedback-{target}.log'
        try:
            with redirect_stderr(io.StringIO()):
                run([*command, target], work, log, 90)
        except MacroError:
            detail = log.read_text()
            if 'UNOPTFLAT' not in detail or f'MacroIoLint.io_in[{bit}]' not in detail:
                print(detail[-4000:], file=sys.stderr)
                raise
        else:
            raise AssertionError(f'{target} accepted feedback on pin {bit}')
        assert list(archive.parent.glob('*.tar')) == [archive]
        assert archive.read_bytes() == original
    source.write_text(good)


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
        assert manifest["interface"] == "mpc73-v1"
        assert "clock" not in manifest
        check_feedback(work, command, logs, archive)
        run([*command, 'clean'], work, logs / 'clean.log', 30)
        assert not (work / 'build').exists()
        assert archive.is_file() and (work / 'macro.json').is_file()
    print('USER KIT TEMPLATE PASS: init, check, trace, export, relocation, IO feedback, clean')


if __name__ == '__main__':
    main()
