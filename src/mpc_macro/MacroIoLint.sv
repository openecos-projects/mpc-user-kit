// Lint only. Resolve each driven bit back to its own input, leaving all
// other bits independent. Preserve same-pin and cross-pin feedback warnings.
module MacroIoLint (
  input wire clock, reset,
  input wire [93:0] external_in,
  output wire [93:0] resolved
);
  wire [93:0] io_in  /* verilator split_var */;
  wire [93:0] io_out /* verilator split_var */;
  wire [93:0] io_oe  /* verilator split_var */;
  `MPC_LINT_DUT dut (.*);
  for (genvar i = 0; i < 94; ++i) begin : g_pin
    assign io_in[i] = io_oe[i] ? io_out[i] : external_in[i];
  end
  assign resolved = io_in;
endmodule
