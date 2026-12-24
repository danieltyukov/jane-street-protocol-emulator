// SPDX-License-Identifier: Apache-2.0
// The two delay cells of the delay lines, with the typical delay of a whole step (delay cell and inverter, wires
// not included) so that a gate-level run has edges between clocks.
`timescale 1ns / 1ps
module sg13cmos5l_dlygate4sd2_1 (output wire X, input wire A);
  assign #0.220 X = A;
endmodule
module sg13cmos5l_dlygate4sd3_1 (output wire X, input wire A);
  assign #0.436 X = A;
endmodule
