module MacroTop (
  input wire clock,
  input wire reset,
  input wire [65:0] io_in,
  output wire [65:0] io_out,
  output wire [65:0] io_oe
);
  logic heartbeat;
  always_ff @(posedge clock or posedge reset)
    if (reset) heartbeat <= 1'b0;
    else heartbeat <= ~heartbeat;
  assign io_out = {64'b0, io_in[2], heartbeat};
  assign io_oe = reset ? 66'b0 : 66'b11;
endmodule
