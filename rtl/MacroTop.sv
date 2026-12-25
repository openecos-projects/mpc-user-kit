module MacroTop (
  input wire clock,
  input wire reset,
  input wire [72:0] io_in,
  output wire [72:0] io_out,
  output wire [72:0] io_oe
);
  timeunit 1ns; timeprecision 1ps;
  logic heartbeat;
  always_ff @(posedge clock or posedge reset)
    if (reset) heartbeat <= 1'b0;
    else heartbeat <= ~heartbeat;
  assign io_out = {71'b0, io_in[2], heartbeat};
  assign io_oe = reset ? 73'b0 : 73'b11;
endmodule
