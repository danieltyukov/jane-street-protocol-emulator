// SPDX-License-Identifier: Apache-2.0
// A delay line without its delay: formal tools reason about clocks, not about picoseconds.
module vn_line #(parameter integer PS = 220) (input wire a, input wire [5:0] sel, output wire y);
  assign y = a;
  wire _unused = &sel;
endmodule
