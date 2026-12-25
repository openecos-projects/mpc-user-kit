"""Shared functional simulation and process management."""
from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import sys
from pathlib import Path

from .macro_contract import IO_WIDTH, MacroError
from .svtools import check_test_dut, io_read_mask


def run(command: list[str], root: Path, log: Path, timeout: int) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"$ {shlex.join(command)}", flush=True)
    with log.open("w", encoding="utf-8") as stream:
        process = subprocess.Popen(command, cwd=root, stdout=stream, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            code = process.wait(timeout=timeout)
        except BaseException as exc:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            if isinstance(exc, subprocess.TimeoutExpired):
                raise MacroError(f"timeout after {timeout}s; see {log}") from exc
            raise
    if code:
        print(log.read_text(encoding="utf-8", errors="replace")[-12000:], file=sys.stderr)
        raise MacroError(f"command failed ({code}); see {log}")


def verilator_flags() -> list[str]:
    return ["--timing", "--timescale", "1ns/1ps", "--assert", "--Wall",
            "-Wno-UNUSEDSIGNAL", "-Wno-UNUSEDPARAM", "-Wno-DECLFILENAME",
            "-Wno-BLKSEQ"]


def io_lint_args(cell: str, source: str | Path, libraries=()) -> list[str]:
    """Close the pad loop one bit at a time for RTL or a returned netlist."""
    mask = io_read_mask(Path(source).read_text(), cell, [Path(lib).read_text() for lib in libraries])
    return ["--top-module", "MacroIoLint", f"-DMPC_LINT_DUT={cell}", f"-GREAD_MASK={IO_WIDTH}'h{mask:x}",
            str(Path(__file__).with_name("MacroIoLint.sv"))]


def simulate(root: Path, state: dict, prepared: Path, *, verilator: str, timeout: int,
             selected: str | None = None, trace: bool = False, view: str = "rtl") -> None:
    tests = [test for test in state["tests"] if selected is None or test["name"] == selected]
    if not tests:
        raise MacroError(f"unknown test: {selected}")
    sources = [str(prepared / ("design.sv" if view == "rtl" else "netlist.sv"))]
    sources += [dep["local_source"] for dep in state["dependencies"]]
    texts = [Path(path).read_text(encoding="utf-8") for path in sources]
    for test in tests:
        testbench = prepared / f"test-{test['name']}.sv"
        check_test_dut(testbench.read_text(encoding="utf-8"), test["top"], state["cell"], texts)
        build = root / f"build/tests/{view}-{test['name']}"
        build.mkdir(parents=True, exist_ok=True)
        hook = build / "hooks.sv"
        content = f'''module __mpc_contention_{state['uid']} (
  input wire reset, test_passed,
  input wire [{IO_WIDTH - 1}:0] external_oe, design_oe
);
  timeunit 1ns; timeprecision 1ps;
  // Sample after zero-delay combinational and nonblocking updates, even
  // while the DUT clock is stopped. Also sample a reset held from time zero.
  bit reset_seen;
  initial forever begin
    #1ps;
    if (reset) begin
      reset_seen = 1;
      if (design_oe !== '0)
        $fatal(1, "macro IO enabled during reset (io_oe=%h)", design_oe);
    end
    @(reset or design_oe);
  end
  final begin
    if (!reset_seen) $fatal(1, "boundary test did not exercise reset");
    else if (test_passed !== 1'b1) $fatal(1, "boundary test ended before test_passed");
  end
  always_comb if (|(external_oe & design_oe))
    $fatal(1, "macro IO contention: external and design output enables overlap");
endmodule
bind {test['top']} __mpc_contention_{state['uid']} monitor (
  .reset(dut.reset), .test_passed(test_passed),
  .external_oe(test_io_oe), .design_oe(dut.io_oe)
);
'''
        if trace:
            wave = root / f"build/waves/{view}-{test['name']}.fst"
            wave.parent.mkdir(parents=True, exist_ok=True)
            content += f'''module __mpc_trace_{state['uid']};
  initial begin $dumpfile({json.dumps(str(wave))}); $dumpvars(0); end
endmodule
bind {test['top']} __mpc_trace_{state['uid']} trace_hook();
'''
        hook.write_text(content, encoding="utf-8")
        # A packed tri-state bench can look cyclic even for a feed-forward
        # pin connection. The separate pin lint runs without this waiver.
        binary = "V" + test["top"]
        command = [verilator, "--cc", "--exe", "--build", *verilator_flags(), "-Wno-UNOPTFLAT",
                   "--prefix", "VMpcBoundary", "-o", binary,
                   str(Path(__file__).with_name("boundary_main.cpp")),
                   "--top-module", test["top"],
                   "--Mdir", str(build / "obj"), *sources,
                   str(testbench), str(hook)]
        if trace:
            command.append("--trace-fst")
        run(command, root, build / "compile.log", timeout)
        run([str(build / "obj" / binary)], root, build / "run.log", timeout)
        print(f"MACRO {view.upper()} TEST PASS: {test['name']}")
