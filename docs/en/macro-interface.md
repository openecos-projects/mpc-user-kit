# Macro interface contract

[中文说明](../cn/macro-interface.md)

The `mpc109-v1` boundary has exactly these signal ports. Names, directions, widths, and ranges must match in RTL and the signal netlist. Overridable top-level value and type parameters are prohibited, whether declared in the module header or body. Fixed `localparam` declarations are allowed. Fix the hardened configuration before this boundary.

| Port | Direction | Width | Meaning |
| --- | --- | --- | --- |
| `clock` | input | 1 | Functional clock, which may be stopped externally |
| `reset` | input | 1 | Active-high reset |
| `io_in` | input | `[108:0]` | External pin inputs |
| `io_out` | output | `[108:0]` | Output data |
| `io_oe` | output | `[108:0]` | Per-bit output enable; 1 drives the pin |

Reset must establish known state; `io_oe=0` during reset is required. Drive unused outputs and enables to defined values. Do not depend on a continuously running clock while inactive, or use IO as an undeclared external clock/reset. Document the IO allocation and protocols exercised by your tests.

Three vectors represent bidirectional IO. Do not add top-level `inout` ports or pad cells. When `io_oe[n]=1`, the test environment must release that bit; equal-value simultaneous driving also counts as contention.

Optional netlist tests use the same five signal ports.

The default example uses an active-high asynchronous reset. Coordinate reset deassertion with the working clock to meet register recovery/removal requirements, or synchronize it explicitly in the user design; the tools do not insert a reset synchronizer. The example test releases reset 1 ns after a rising clock edge to model a synchronous source functionally. This test offset is not a backend timing budget and does not verify arbitrary-phase asynchronous deassertion.

## Operating clock

Connect only `clock`. The SoC provides a 50 MHz direct clock, 25 MHz bypass and seven PLL rates at 100, 150, 200, 250, 300, 350 and 400 MHz. A global controller can switch configurations over UART. The hardware mask restores the dedicated pin settings. Switching resets the slot. Allow clock stops and isolate outputs on reset. Startup includes at least two rising edges with reset asserted. The user design needs no PLL instance, configuration pins or management protocol.

The template bench uses an ideal 50 MHz clock. For frequency-sensitive logic such as a UART, agree on an operating frequency with the integrator, match the dividers and testbench period, and verify timing at that frequency. The exported package carries no clock selection.

## Pad mapping

`io_in`, `io_out` and `io_oe` use the same numbering. Bits 0–65 map to chip pads `user_io[7]` through `user_io[72]`. Bits 66–72 map to `user_io[0]` through `user_io[6]`. Bits 73–108 map directly to pads 73–108. All 109 bits are dedicated to user designs. The board has five separate slot inputs, four PLL inputs (`pll_en` and `pll_cfg[2:0]`) and three management signals. Release outputs during reset and drive only the pins needed during operation. See the [Frame board pin map](https://github.com/openecos-projects/mpc-frame/blob/main/integration/docs/en/io-map.md).
