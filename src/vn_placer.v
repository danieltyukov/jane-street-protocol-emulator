// SPDX-License-Identifier: Apache-2.0
// Edge placer: drives one pin so that a level change happens a fraction of a clock after a clock edge.
//
// Two delay lines take turns and are combined with XOR, because a line may only be retuned when no edge is
// inside it. An edge starts on the rising or the falling clock edge, so a line covers half a clock.
//
// ev/val/frac: at this clock, change the pin to `val` at `frac`/256 of a clock later, plus a fixed latency.
// half_steps:  delay steps in half a clock, times 4 (calibration).
// close:       this edge follows too soon after the one before last. It is made, but its position is not
//              guaranteed: the line keeps its old setting instead of being changed under a moving edge.
`default_nettype none
`timescale 1ns / 1ps
module vn_placer #(
    parameter integer PS  = 220,
    parameter integer GAP = 4      // clocks between two settings of the same line
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       ev,
    input  wire       val,
    input  wire [7:0] frac,
    input  wire [7:0] half_steps,
    output wire       y,
    output reg        close
);
  // clock 1: fraction to tap, rounded to the nearest step
  /* verilator lint_off UNUSEDSIGNAL */  // the bits below half a step only matter for rounding
  wire [14:0] prod = frac[6:0] * half_steps;
  /* verilator lint_on UNUSEDSIGNAL */
  wire [6:0]  near = {1'b0, prod[14:9]} + {6'd0, prod[8]};
  reg         e1, v1, h1;
  reg  [5:0]  tap1;

  // clock 2: choose the line and set it. clock 3: start the edge.
  reg         level, turn, go, half, line;
  reg  [5:0]  sel0, sel1;
  reg  [2:0]  busy0, busy1;
  reg  [1:0]  pos, neg_d, neg;
  wire        change = e1 && (v1 != level);
  wire        taken  = turn ? (busy1 != 3'd0) : (busy0 != 3'd0);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      {e1, v1, h1, tap1} <= 9'd0;
      level <= 1'b1;                       // a pin rests high, which in open-drain mode is released
      {turn, go, half, line, close} <= 5'd0;
      sel0 <= 6'd0; sel1 <= 6'd0; busy0 <= 3'd0; busy1 <= 3'd0;
      pos <= 2'd0; neg_d <= 2'd0;
    end else begin
      e1   <= ev;
      v1   <= val;
      h1   <= frac[7];
      tap1 <= near[6] ? 6'd63 : near[5:0];

      go    <= change;
      close <= change && taken;
      if (busy0 != 3'd0) busy0 <= busy0 - 3'd1;
      if (busy1 != 3'd0) busy1 <= busy1 - 3'd1;
      if (change) begin
        level <= v1;
        half  <= h1;
        line  <= turn;
        turn  <= ~turn;
        if (!turn) begin busy0 <= GAP[2:0] - 3'd1; if (!taken) sel0 <= tap1; end
        else       begin busy1 <= GAP[2:0] - 3'd1; if (!taken) sel1 <= tap1; end
      end

      if (go && !half) pos[line]   <= ~pos[line];
      if (go &&  half) neg_d[line] <= ~neg_d[line];
    end
  end

  always @(negedge clk or negedge rst_n)
    if (!rst_n) neg <= 2'd0;
    else        neg <= neg_d;

  wire y0, y1;
  vn_line #(.PS(PS)) u_line0 (.a(pos[0] ^ neg[0]), .sel(sel0), .y(y0));
  vn_line #(.PS(PS)) u_line1 (.a(pos[1] ^ neg[1]), .sel(sel1), .y(y1));
  assign y = ~(y0 ^ y1);
endmodule
`default_nettype wire
