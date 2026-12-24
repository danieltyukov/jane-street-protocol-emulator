// SPDX-License-Identifier: Apache-2.0
// Delay line of 64 inverting steps with a tap selector.
//
// Every step inverts, so an edge alternates between rising and falling on its way and the two polarities
// see the same delay. Odd taps are inverted again before the selector: once the line has settled, all
// selector inputs carry the same level and a change of `sel` cannot reach the output.
`default_nettype none
`timescale 1ns / 1ps

// One inverting step. WIDE = 1 takes the slower delay cell, for the edge timer. VN_CMOS5L: IHP cells. VN_XC7: one LUT. Otherwise a model with transport delay.
/* verilator lint_off UNUSEDPARAM */  // each variant below uses one of the two
module vn_step #(parameter integer PS = 220, parameter integer WIDE = 0) (input wire a, output wire x);
`ifdef VN_CMOS5L
  wire m;
  generate
    if (WIDE != 0) begin : g_wide (* keep *) sg13cmos5l_dlygate4sd3_1 u_dly (.A(a), .X(m)); end
    else           begin : g_fine (* keep *) sg13cmos5l_dlygate4sd2_1 u_dly (.A(a), .X(m)); end
  endgenerate
  (* keep *) sg13cmos5l_inv_1         u_inv (.A(m), .Y(x));
`elsif VN_XC7
  (* keep, DONT_TOUCH = "yes" *) LUT1 #(.INIT(2'b01)) u_lut (.I0(a), .O(x));
`else
  // Evaluated once at the start as well, so that a constant input settles the line before the first edge.
  reg r;
  always begin r <= #(PS / 1000.0) ~a; @(a); end
  assign x = r;
`endif
endmodule
/* verilator lint_on UNUSEDPARAM */

// In front of a line. The layout tool must leave the cells of a line alone, so it cannot put a buffer on a long wire
// that ends there. This one ends at a cell it may change.
module vn_into (input wire a, output wire x);
`ifdef VN_CMOS5L
  (* keep *) sg13cmos5l_buf_2 u_buf (.A(a), .X(x));
`else
  assign x = a;
`endif
endmodule

module vn_mux4 (input wire [3:0] a, input wire [1:0] s, output wire x);
`ifdef VN_CMOS5L
  (* keep *) sg13cmos5l_mux4_1 u_mux (.A0(a[0]), .A1(a[1]), .A2(a[2]), .A3(a[3]), .S0(s[0]), .S1(s[1]), .X(x));
`else
  assign x = a[s];
`endif
endmodule

// Tap k is the input after k steps, in the input's polarity.
module vn_taps #(parameter integer PS = 220, parameter integer WIDE = 0) (input wire a, output wire [63:0] tap);
  wire [63:0] t;
`ifdef VN_FAST
  // Simulation only: all taps scheduled by the input edge itself. test/lockstep/run.py --detailed checks it.
  integer k;
  reg [63:0] f;
  initial begin #0 f = {64{a}}; end
  always @(a) begin f[0] = a; for (k = 1; k < 64; k = k + 1) f[k] <= #(k * PS / 1000.0) a; end
  assign tap = f;
`else
`ifdef VN_XC7
  vn_xc7_cut u_cut (.a(a), .x(t[0]));      // fpga/pynq_z2/cut.v
`else
  assign t[0] = a;
`endif
  genvar i;
  generate
    for (i = 0; i < 63; i = i + 1) begin : g_step
      vn_step #(.PS(PS), .WIDE(WIDE)) u_step (.a(t[i]), .x(t[i+1]));
    end
    for (i = 0; i < 64; i = i + 1) begin : g_tap
`ifdef VN_CMOS5L
      if (i % 2 != 0) begin : g_odd (* keep *) sg13cmos5l_inv_1 u_inv (.A(t[i]), .Y(tap[i])); end
      else       begin : g_even (* keep *) sg13cmos5l_buf_1 u_buf (.A(t[i]), .X(tap[i])); end
`else
      assign tap[i] = t[i] ^ ((i % 2) != 0);
`endif
    end
  endgenerate
`endif
endmodule

module vn_line #(parameter integer PS = 220) (input wire a, input wire [5:0] sel, output wire y);
`ifdef VN_FAST
  reg r;
  initial begin #0 r = a; end
  always @(a) r <= #(sel * PS / 1000.0) a;
  assign y = r;
`else
  wire [63:0] tap;
  wire [15:0] m;
  wire [3:0]  n;
  wire        at_line;
  vn_into u_into (.a(a), .x(at_line));
  vn_taps #(.PS(PS)) u_taps (.a(at_line), .tap(tap));
  genvar i;
  generate
    for (i = 0; i < 16; i = i + 1) begin : g_m0
      vn_mux4 u_mux (.a(tap[4*i+:4]), .s(sel[1:0]), .x(m[i]));
    end
    for (i = 0; i < 4; i = i + 1) begin : g_m1
      vn_mux4 u_mux (.a(m[4*i+:4]), .s(sel[3:2]), .x(n[i]));
    end
  endgenerate
  vn_mux4 u_out (.a(n), .s(sel[5:4]), .x(y));
`endif
endmodule
`default_nettype wire
