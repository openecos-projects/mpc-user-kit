module MacroTb;
  timeunit 1ns; timeprecision 1ps;
  logic clock;
  logic reset = 1;
  wire [65:0] io_out, io_oe;
  tri [65:0] io;
  logic [65:0] test_io_out = 0;
  logic [65:0] test_io_oe = 66'b100;
  MacroTop dut (.clock(clock), .reset(reset), .io_in(io), .io_out(io_out), .io_oe(io_oe));
  for (genvar i = 0; i < 66; i++) begin : pads
    assign io[i] = test_io_oe[i] ? test_io_out[i] : 1'bz;
    assign io[i] = io_oe[i] ? io_out[i] : 1'bz;
  end
  initial clock = 0;
  localparam int HALF_PERIOD_NS = 500 / `MPC_CLOCK_MHZ;
  always #(HALF_PERIOD_NS) clock = ~clock;
  initial begin
    repeat (3) @(posedge clock);
    #1;
    if (io_oe !== 0) $fatal(1, "outputs must be disabled during reset");
    // Model a source register releasing reset after a rising clock edge.
    // This functional offset is not a backend recovery/removal constraint.
    reset = 0;
    @(posedge clock);
    @(negedge clock);
    if (io[1:0] !== 2'b01) $fatal(1, "heartbeat or loopback mismatch");
    test_io_out[2] = 1;
    @(negedge clock);
    if (io[1:0] !== 2'b10) $fatal(1, "loopback mismatch");
    if (io_oe !== 66'b11 || io_out[65:2] !== 0)
      $fatal(1, "unexpected output drive outside the example pins");
    // Reassert between clock edges: reset must disable drive and clear state
    // without waiting for another clock, including in the mapped netlist.
    #1 reset = 1;
    #1;
    if (io_oe !== 0 || io_out[0] !== 0)
      $fatal(1, "asynchronous reset did not isolate the outputs");
    @(posedge clock);
    #1;
    test_io_out[2] = 0;
    reset = 0;
    @(posedge clock);
    @(negedge clock);
    if (io[1:0] !== 2'b01 || io_oe !== 66'b11)
      $fatal(1, "restart after reset failed");
    $display("MACRO SMOKE PASS");
    $finish;
  end
  initial begin #1000; $fatal(1, "test timed out"); end
endmodule
