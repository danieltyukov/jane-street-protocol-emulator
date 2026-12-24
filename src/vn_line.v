// SPDX-License-Identifier: Apache-2.0
// Delay line of 64 inverting steps with a tap selector.
//
// Every step inverts, so an edge alternates between rising and falling on its way and the two polarities
// see the same delay. Odd taps are inverted again before the selector: once the line has settled, all
// selector inputs carry the same level and a change of `sel` cannot reach the output.
`default_nettype none
`timescale 1ns / 1ps

// One inverting step. VN_CMOS5L: IHP cells. VN_XC7: one LUT. Otherwise a model with transport delay.
module vn_step #(parameter integer PS = 220) (input wire a, output wire x);
`ifdef VN_CMOS5L
  wire m;
  (* keep *) sg13cmos5l_dlygate4sd2_1 u_dly (.A(a), .X(m));
  (* keep *) sg13cmos5l_inv_1         u_inv (.A(m), .Y(x));
`elsif VN_XC7
  (* keep, DONT_TOUCH = "yes" *) LUT1 #(.INIT(2'b01)) u_lut (.I0(a), .O(x));
`else
  reg r;
  initial r = 1'b0;
  always @(a) r <= #(PS / 1000.0) ~a;
  assign x = r;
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
module vn_taps #(parameter integer PS = 220) (input wire a, output wire [63:0] tap);
  wire [63:0] t;
  assign t[0] = a;
  genvar i;
  generate
    for (i = 0; i < 63; i = i + 1) begin : g_step
      vn_step #(.PS(PS)) u_step (.a(t[i]), .x(t[i+1]));
    end
    for (i = 0; i < 64; i = i + 1) begin : g_tap
`ifdef VN_CMOS5L
      if (i % 2) begin : g_odd (* keep *) sg13cmos5l_inv_1 u_inv (.A(t[i]), .Y(tap[i])); end
      else       begin : g_even (* keep *) sg13cmos5l_buf_1 u_buf (.A(t[i]), .X(tap[i])); end
`else
      assign tap[i] = t[i] ^ ((i % 2) != 0);
`endif
    end
  endgenerate
endmodule

module vn_line #(parameter integer PS = 220) (input wire a, input wire [5:0] sel, output wire y);
  wire [63:0] tap;
  wire [15:0] m;
  wire [3:0]  n;
  vn_taps #(.PS(PS)) u_taps (.a(a), .tap(tap));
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
endmodule
`default_nettype wire
