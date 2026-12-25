"""Exercise the configured simulator, its C++ toolchain and the FST writer."""
from pathlib import Path
import sys
import tempfile

import pyslang

from .macro_contract import MacroError
from .simulation import io_lint_args, run, verilator_flags


def doctor(root: Path, verilator: str, timeout: int) -> None:
    print(f"Python {sys.version.split()[0]}, pyslang {pyslang.__version__}")
    if sys.version_info < (3, 11) or pyslang.__version__ != "12.2.0":
        raise MacroError("use Python 3.11+ and run make setup to install pyslang 12.2.0")
    logs = root / "build/doctor"
    logs.mkdir(parents=True, exist_ok=True)
    run([verilator, "--version"], root, logs / "version.log", timeout)
    print((logs / "version.log").read_text().strip(), "(CI baseline 5.050)")
    with tempfile.TemporaryDirectory(dir=logs) as temp:
        work = Path(temp)
        probe = work / "Probe.sv"
        probe.write_text("""module Probe;
  logic clock = 0;
  initial begin
    $dumpfile("probe.fst");
    $dumpvars(0, Probe);
    #1 clock = 1;
    #1 $finish;
  end
endmodule
""")
        try:
            run([verilator, "--binary", "--timing", "--trace-fst", "--timescale", "1ns/1ps",
                 "--top-module", "Probe", str(probe)], work, logs / "compile.log", timeout)
            run([str(work / "obj_dir/VProbe")], work, logs / "run.log", timeout)
            if not (work / "probe.fst").is_file() or not (work / "probe.fst").stat().st_size:
                raise MacroError("FST writer produced no waveform")
        except (MacroError, OSError) as exc:
            raise MacroError("FST probe failed. Check the C++ compiler, make, zlib and lz4 "
                             f"development headers and library paths. {exc}") from exc
        # Exercise a legal cross-pin path without depending on the user's RTL.
        probe.write_text("""module Probe(input wire clock, reset, input wire [108:0] io_in,
              output wire [108:0] io_out, io_oe);
  assign io_out = {101'b0, io_in[2] ? 8'hf0 : 8'h0b};
  assign io_oe = reset ? 109'b0 : 109'hfb;
endmodule
""")
        try:
            run([verilator, "--lint-only", *verilator_flags(), *io_lint_args("Probe", probe), str(probe)],
                work, logs / "pins.log", timeout)
        except MacroError as exc:
            raise MacroError("per-pin lint rejected a legal connection. "
                             f"Set VERILATOR to the 5.050 executable and retry. {exc}") from exc
    print("DOCTOR PASS: C++ build, FST waveform and per-pin lint")
