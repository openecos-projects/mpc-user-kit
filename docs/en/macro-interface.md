# Macro interface contract

[中文说明](../cn/macro-interface.md)

The `mpc73-v1` boundary has exactly these signal ports. Names, directions, widths, and ranges must match in RTL and the signal netlist. Overridable top-level value and type parameters are prohibited, whether declared in the module header or body. Fixed `localparam` declarations are allowed. Fix the hardened configuration before this boundary.

| Port | Direction | Width | Meaning |
| --- | --- | --- | --- |
| `clock` | input | 1 | Functional clock, which may be stopped externally |
| `reset` | input | 1 | Active-high reset |
| `io_in` | input | `[72:0]` | External pin inputs |
| `io_out` | output | `[72:0]` | Output data |
| `io_oe` | output | `[72:0]` | Per-bit output enable; 1 drives the pin |

Reset must establish known state; `io_oe=0` during reset is recommended. Drive unused outputs and enables to defined values. Do not depend on a continuously running clock while inactive, or use IO as an undeclared external clock/reset. Document the IO allocation and protocols exercised by your tests.

Three vectors represent bidirectional IO. Do not add top-level `inout` ports or pad cells. When `io_oe[n]=1`, the test environment must release that bit; equal-value simultaneous driving also counts as contention.

Optional netlist tests use the same five signal ports.

The default example uses an active-high asynchronous reset. Coordinate reset deassertion with the working clock to meet register recovery/removal requirements, or synchronize it explicitly in the user design; the tools do not insert a reset synchronizer. The example test releases reset 1 ns after a rising clock edge to model a synchronous source functionally. This test offset is not a backend timing budget and does not verify arbitrary-phase asynchronous deassertion.

## Operating clock

The SoC selects the clock during reset. Connect only `clock`. No source configuration or extra pins are required. Ignore `io_in[72:53]` during reset while the SoC samples those pads. All 73 bits are available in operation. Allow reset to isolate outputs even when the clock stops. At startup the design receives at least two rising edges under reset.

The template bench uses an ideal 50 MHz clock. For frequency-sensitive logic such as a UART, agree on an operating frequency with the integrator, match the dividers and testbench period, and verify timing at that frequency. The exported package carries no clock selection.

## Pad mapping

`io_in`, `io_out` and `io_oe` use the same numbering. Bits 0–65 map to chip pads `user_io[7]` through `user_io[72]`. Bits 66–72 map to `user_io[0]` through `user_io[6]`. During reset, bits 53–65 configure the clock and bits 66–72 select the slot. Disable all outputs during reset and drive only application pins during operation. External configuration drivers must release the pins before the chip starts driving.
