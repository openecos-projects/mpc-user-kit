#!/usr/bin/env python3
"""Exercise the template in a disposable project without editing user sources."""
from __future__ import annotations
import argparse
from contextlib import redirect_stderr
import io
import json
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
    source.write_text(good.replace("107'b0, io_in[2], heartbeat", "101'b0, io_in[2] ? 8'hf0 : 8'h0b")
                          .replace("109'b11", "109'hfb"))
    run([*command, 'lint'], work, logs / 'one-way-mux.log', 90)
    for target, bit, bad in [
        ('check', 1, good.replace('io_in[2]', 'io_in[3] ? ~io_in[1] : io_in[2]')),
        ('export', 108, good.replace("107'b0", "~io_in[108], 106'b0")
                          .replace("109'b11", "{1'b1, 108'b11}")),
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


def check_boundary_failures(work, command, logs, archive):
    rtl = work / 'rtl/MacroTop.sv'
    tb = work / 'tests/MacroTb.sv'
    design, bench = rtl.read_text(), tb.read_text()
    original = archive.read_bytes()
    # A truncated test can run out of events without reaching any assertion.
    no_watchdog = bench.replace('  initial begin #1000; $fatal(1, "test timed out"); end', '')
    partial = bench.replace('io_oe !== 0', 'io_oe[1:0] !== 0')
    guarded = bench.replace("    if (io[1:0] !== 2'b10)", "`ifndef SYNTHESIS\n    if (io[1:0] !== 2'b10)")
    guarded = guarded.replace("    if (io_oe !== 109", "`endif\n    if (io_oe !== 109")
    cases = [
        ('synthesis-assertion', design.replace("io_in[2], heartbeat", "1'b0, heartbeat"),
         guarded, 'loopback mismatch'),
        ('dut-finish', design.replace('  logic heartbeat;', '  initial #2 $finish;\n  logic heartbeat;'),
         bench, '$finish is not allowed in macro RTL'),
        ('early-finish', design, bench.replace('    test_io_out[2] = 1;', '    $finish;'),
         'boundary test ended before test_passed'),
        ('no-clock', design, no_watchdog.replace('always #10 clock = ~clock;', ''),
         'ended without $finish'),
        ('stopped-clock', design, no_watchdog.replace('always #10 clock = ~clock;',
                                                       'initial #10 clock = 1;'),
         'ended without $finish'),
        ('reset-output', design.replace("109'b0 : 109'b11", "(109'b1 << 108) : 109'b11"),
         partial, 'macro IO enabled during reset'),
        ('no-reset', design, bench.replace('logic reset = 1;', 'logic reset = 0;')
         .replace('repeat (3) @(posedge clock);', '#2; $finish;'),
         'boundary test did not exercise reset'),
    ]
    config = work / 'macro.json'
    original_config = config.read_text()
    for name, source, test, reason in cases:
        manifest = json.loads(original_config)
        if name == 'synthesis-assertion':
            manifest['rtl']['defines'] = {'SYNTHESIS': 1}
        config.write_text(json.dumps(manifest))
        rtl.write_text(source)
        tb.write_text(test)
        log = logs / f'{name}.log'
        try:
            with redirect_stderr(io.StringIO()):
                run([*command, 'export'], work, log, 180)
        except MacroError:
            if reason not in log.read_text():
                print(log.read_text()[-4000:], file=sys.stderr)
                raise
        else:
            raise AssertionError(f'export accepted {name}')
        assert list(archive.parent.glob('*.tar')) == [archive]
        assert archive.read_bytes() == original
    config.write_text(original_config)
    rtl.write_text(design)
    tb.write_text(bench)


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
        assert manifest["interface"] == "mpc109-v1"
        assert "clock" not in manifest
        check_feedback(work, command, logs, archive)
        check_boundary_failures(work, command, logs, archive)
        run([*command, 'clean'], work, logs / 'clean.log', 30)
        assert not (work / 'build').exists()
        assert archive.is_file() and (work / 'macro.json').is_file()
    print('USER KIT TEMPLATE PASS: init, check, trace, export, relocation, IO feedback, clean')


if __name__ == '__main__':
    main()
