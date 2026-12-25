# Simulation and waveforms

[中文说明](../cn/simulation-regression.md)

## Standalone example

Run `make bare` or `make bare-verilator` in the Kit root with make and the chosen simulator toolchain. Both targets compile only `rtl/MacroTop.sv` and `tests/MacroTb.sv`. They skip `macro.json` and require no Python, frame, PLL or PDK. The default test prints `MACRO SMOKE PASS` on success. You can also run either command pair directly.

```sh
iverilog -g2012 -s MacroTb -o smoke.vvp rtl/MacroTop.sv tests/MacroTb.sv
vvp smoke.vvp

verilator --binary --timing --assert --top-module MacroTb rtl/MacroTop.sv tests/MacroTb.sv
./obj_dir/VMacroTb
```

Standalone commands omit manifest dependencies, per-pin feedback checks and the external drive monitor. Run the full checks before submission.

## Design validation

`make check` prepares RTL, checks its interface, runs Verilator lint, and executes every boundary test. `make check TEST=smoke` selects one test. Each test compiles and runs separately.

`make lint`, `make check`, `make trace` and `make export` resolve each pad separately to check combinational feedback through output data and enables. A path from input 2 to output 1 is valid. Break same-pin or multi-pin cycles or insert a register. `make netlist-check` checks the returned netlist the same way. Look for `MacroIoLint.io_in[n]` in `build/io-lint.log` to locate the pin.

The check uses the elaborated design to identify possible input reads. Dynamic indices, whole-bus connections and unresolved selects keep all pins in the check.

Each test top must instantiate the macro directly as `dut`. The tools elaborate the actual design and check that `dut` resolves to the module named by `top` in `macro.json` (default `MacroTop`). Update the testbench whenever the design top changes. Export and import repeat this check. It applies to both RTL and netlist simulation.

`make trace` generates `build/waves/rtl-<test>.fst`; `make wave TEST=smoke` opens it in GTKWave. Tests do not need their own `$dumpfile`.

Declare `bit test_passed;` in each test top and leave it at its initial zero. Assert `dut.reset` and run the checks. After the last successful check, execute `test_passed = 1;` followed by `$finish;`. Use `$fatal` on failure. An early exit, an exhausted event queue or a process timeout fails validation. Macro RTL and returned netlists must not call `$finish`, `$finish_and_return`, `$stop` or `$exit` because these tasks can end the entire chip simulation.

The monitor rejects any overlap in `test_io_oe & dut.io_oe`. At startup and after changes to reset or output enables it allows 1 ps for zero-delay logic to settle. While reset is asserted, all 109 bits of `dut.io_oe` must be zero, even with a stopped clock. Each test must provide at least one sample with reset asserted. The same rules apply to RTL and returned netlists. Cover functionality and IO protocols in your tests. Two-state simulation does not establish four-state or electrical correctness.

After RTL verification, run `make export` and submit the exported RTL to the team's backend tools.

To optionally test a returned signal netlist, add the following fields to `macro.json` and run `make netlist-check`:

```json
{
  "netlist": {"sources": ["netlist/macro.v"]},
  "dependencies": [{"name": "process-cells", "sources": ["models/cells.v"]}]
}
```

Preserve the exported top name and five boundary ports. Synthesis may flatten or rename internal logic. `dependencies` supplies external Verilog functional models such as standard cells. The same boundary tests run against the netlist; use `TEST=smoke` to select one. These are functional tests, not a formal equivalence proof. Netlist testing is not required before RTL export.

Netlists use their own `netlist.defines`. If the default expansion differs from `SYNTHESIS=1`, confirm the intended signal netlist, add `"SYNTHESIS": 1` to `netlist.defines` and rerun `make netlist-check`. Supply the same configuration to the integration team.

Logs are in `build/lint.log` and `build/tests/<rtl|netlist>-<test>/{compile,run}.log`. Each compilation/runtime process has a default timeout of 180 seconds; change it with `TIMEOUT=600`. `make clean-dry-run` previews cleanup. `make clean` removes build and Python caches in tool/test directories while preserving macro.json, source files, dist exports, and installed tools. Stop running simulations before cleaning. Make entry points disable Python bytecode cache writes by default.
