// SPDX-License-Identifier: Apache-2.0
// The library cells that src/ names, as far as a linter needs to know them.
/* verilator lint_off DECLFILENAME */
module sg13cmos5l_inv_1 (output wire Y, input wire A); assign Y = ~A; endmodule
module sg13cmos5l_buf_1 (output wire X, input wire A); assign X = A; endmodule
module sg13cmos5l_buf_2 (output wire X, input wire A); assign X = A; endmodule
module sg13cmos5l_mux4_1 (output wire X, input wire A0, A1, A2, A3, S0, S1);
  assign X = S1 ? (S0 ? A3 : A2) : (S0 ? A1 : A0);
endmodule
// Written with clock edges, so that a linter does not take the way through an open latch for a loop.
module sg13cmos5l_lgcp_1 (output wire GCLK, input wire CLK, GATE);
  reg on;
  always @(negedge CLK) on <= GATE;
  assign GCLK = CLK & on;
endmodule
module sg13cmos5l_dlhrq_1 (output reg Q, input wire D, GATE, RESET_B);
  always @(posedge GATE or negedge RESET_B) if (!RESET_B) Q <= 1'b0; else Q <= D;
endmodule
