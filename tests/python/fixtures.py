"""Two independent users deliberately reuse every design-level identifier."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from mpc_macro.macro_contract import cell_name, write_json


def fixture(root: Path, uid: str, value: int, top: str = "MacroTop") -> None:
    (root / 'rtl').mkdir(parents=True)
    (root / 'tests').mkdir()
    (root / 'rtl/config.svh').write_text(f'''`ifndef CONFIG_SVH
`define CONFIG_SVH
`define VALUE 8'd{value}
`endif
''')
    (root / 'rtl/design.sv').write_text('''`include "config.svh"
`timescale 10ns/1ps
package common_pkg; localparam logic [7:0] VALUE = `VALUE; endpackage : common_pkg
module fifo(input wire [7:0] a, output wire [7:0] y);
  assign y = a ^ common_pkg::VALUE;
endmodule : fifo
module uart(input wire [7:0] a, output wire [7:0] y);
  fifo inner_fifo(.a(a), .y(y));
endmodule
module MacroTop(input wire clock, reset, input wire [108:0] io_in,
                output wire [108:0] io_out, io_oe);
  wire [7:0] fifo;
  uart u_uart(.a(io_in[15:8]), .y(fifo));
  assign io_out = {101'b0, fifo};
  assign io_oe = reset ? 109'b0 : 109'hff;
endmodule
''')
    (root / 'tests/tb.sv').write_text(f'''module MacroTb;
  timeunit 1ns; timeprecision 1ps;
  bit test_passed;
  logic clock;
  logic reset = 1;
  logic [108:0] test_io_oe = 109'hff00;
  logic [108:0] io_in = 109'h3c00;
  wire [108:0] io_out, io_oe;
  MacroTop dut(.*);
  initial clock = 0;
  always #5 clock = ~clock;
  initial begin
    #12; if (io_oe !== 0) $fatal(1, "reset");
    if ($test$plusargs("force-contention")) test_io_oe[0] = 1;
    reset = 0;
    #12; if (io_out[7:0] !== (8'h3c ^ 8'd{value}) || io_oe !== 109'hff) $fatal(1, "value");
    test_passed = 1;
    $display("ISOLATED MACRO PASS"); $finish;
  end
endmodule
''')
    for path in (root / 'rtl/design.sv', root / 'tests/tb.sv'):
        path.write_text(path.read_text().replace('MacroTop', top))
    write_json(root / 'macro.json', {
        'format': 1, 'interface': 'mpc109-v1', 'uid': uid, 'describe': f'Fixture {value}',
        'top': top, 'rtl': {'sources': ['rtl/design.sv']},
        'tests': [{'name': 'smoke', 'top': 'MacroTb', 'sources': ['tests/tb.sv']}],
        'dependencies': []})


def gate_netlist(root: Path, uid: str, value: int) -> None:
    import json
    manifest = json.loads((root / 'macro.json').read_text())
    (root / 'backend').mkdir()
    (root / 'models').mkdir()
    (root / 'models/cells.v').write_text('module XOR8(input wire [7:0] A,B, output wire [7:0] Y); assign Y=A^B; endmodule\n')
    (root / 'backend/design.v').write_text(f'''module {cell_name(manifest)}(
input wire clock, reset, input wire [108:0] io_in, output wire [108:0] io_out, io_oe);
XOR8 u_cell(.A(io_in[15:8]), .B(8'd{value}), .Y(io_out[7:0]));
assign io_out[108:8]=101'b0;
assign io_oe=reset ? 109'b0 : 109'hff;
endmodule
''')
    manifest = json.loads((root / 'macro.json').read_text())
    manifest['netlist'] = {'sources': ['backend/design.v']}
    manifest['dependencies'] = [{'name': 'test-cells', 'sources': ['models/cells.v']}]
    write_json(root / 'macro.json', manifest)
