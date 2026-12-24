// SPDX-License-Identifier: Apache-2.0
// Edge timer: says when an input changed, to a fraction of a clock.
//
// The input runs down a delay line and every clock samples all 64 taps at once. Tap k shows the input as it
// was k steps ago, so an edge that arrived k steps before the clock shows as k taps with the new level.
// The line is longer than a clock at every corner: 64 steps of 0.30 ns are 19 ns at the fast one.
//
// Whether there was an edge is decided by tap 0 alone, compared with its own value one clock earlier. An edge
// that hits the sampling moment is therefore seen in this clock or the next, never twice and never not at all.
//
// edge_v    one pulse per edge, a fixed number of clocks after the sample that saw it
// edge_val  the level after the edge
// ago       how long before that sample the edge arrived, in 1/256 clock
// blur      a pulse shorter than a clock came and went between two samples: two edges that are not reported
// Three edges between two samples are reported as one.
`default_nettype none
`timescale 1ns / 1ps
module vn_timer #(parameter integer PS = 436) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       d,
    input  wire [9:0] step_len,    // one step in 1/256 clock, times 64 (calibration)
    output reg        edge_v,
    output reg        edge_val,
    output reg  [7:0] ago,
    output reg        blur,
    output reg  [6:0] steps        // the same distance in raw steps, for calibration
);
  wire [63:0] tap;
  vn_taps #(.PS(PS), .WIDE(1)) u_taps (.a(d), .tap(tap));

  // Clocks 1 and 2: sample, and give a tap caught in the middle of its change a clock to settle.
  reg [63:0] s0, s1;
  // Clock 3: length of the run of taps equal to tap 0, first within each group of eight.
  // One odd tap inside the run is a tap that settled the wrong way, and is filled in.
  wire [63:0] same = ~(s1 ^ {64{s1[0]}});
  wire [63:0] run  = same | ({same[62:0], 1'b1} & {1'b0, same[63:1]});
  reg  [7:0]  full;
  reg  [23:0] part;
  reg         now3, was3;
  function [2:0] ones8(input [7:0] x);   // ones before the first zero, 0 to 7
    casez (x)
      8'b???????0: ones8 = 3'd0;
      8'b??????01: ones8 = 3'd1;
      8'b?????011: ones8 = 3'd2;
      8'b????0111: ones8 = 3'd3;
      8'b???01111: ones8 = 3'd4;
      8'b??011111: ones8 = 3'd5;
      8'b?0111111: ones8 = 3'd6;
      default:     ones8 = 3'd7;
    endcase
  endfunction
  // Clock 4: the first group that is not full gives the total.
  reg  [6:0] n, n4;
  reg        now4, was4;
  integer    g;
  always @* begin
    n = 7'd64;
    for (g = 7; g >= 0; g = g - 1) if (!full[g]) n = {1'b0, g[2:0], part[3*g+:3]};
  end
  // Clock 5: steps to time.
  /* verilator lint_off UNUSEDSIGNAL */
  wire [16:0] scaled = n4 * step_len;
  /* verilator lint_on UNUSEDSIGNAL */
  wire [10:0] units = scaled[16:6];

  integer k;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      s0 <= 64'd0; s1 <= 64'd0;
      full <= 8'hff; part <= 24'd0; now3 <= 1'b0; was3 <= 1'b0;
      n4 <= 7'd64; now4 <= 1'b0; was4 <= 1'b0;
      edge_v <= 1'b0; edge_val <= 1'b0; ago <= 8'd0; blur <= 1'b0; steps <= 7'd0;
    end else begin
      s0 <= tap;
      s1 <= s0;
      for (k = 0; k < 8; k = k + 1) begin
        full[k]      <= &run[8*k+:8];
        part[3*k+:3] <= ones8(run[8*k+:8]);
      end
      now3 <= s1[0];
      was3 <= now3;
      n4   <= n;
      now4 <= now3;
      was4 <= was3;

      edge_v   <= now4 != was4;
      edge_val <= now4;
      ago      <= (units > 11'd255) ? 8'd255 : units[7:0];
      steps    <= n4;
      // No change at tap 0, yet a boundary well inside the last clock. The margin of 24/256 clock keeps an
      // edge already reported in the previous sample from counting as one.
      blur     <= (now4 == was4) && !n4[6] && (units < 11'd232);
    end
  end
endmodule
`default_nettype wire
