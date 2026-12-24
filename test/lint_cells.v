// SPDX-License-Identifier: Apache-2.0
// The library cells that src/vn_line.v names, as far as a linter needs to know them.
/* verilator lint_off DECLFILENAME */
module sg13cmos5l_inv_1 (output wire Y, input wire A); assign Y = ~A; endmodule
module sg13cmos5l_buf_1 (output wire X, input wire A); assign X = A; endmodule
module sg13cmos5l_mux4_1 (output wire X, input wire A0, A1, A2, A3, S0, S1);
  assign X = S1 ? (S0 ? A3 : A2) : (S0 ? A1 : A0);
endmodule
