// SPDX-License-Identifier: Apache-2.0
// Edge placer: drives one pin so that a level change happens a fraction of a clock after a clock edge.
//
// Two delay lines take turns and are combined with XOR, because a line may only be retuned when no edge is
// inside it. An edge starts on the rising or the falling clock edge, so a line covers the longer half of a clock.
//
// ev/val/frac: at this clock, change the pin to `val` at `frac`/256 of a clock later, plus a fixed latency.
// half_steps:  delay steps in half a clock, times 4 (calibration).
// high:        where in the clock the falling edge is, in 1/256 clock (calibration). A clock that was divided by three,
//              or that crossed a few unequal buffers, is not high for half of the time.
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
    input  wire [7:0] high,
    output wire       y,
    output reg        close
);
  // clock 1: fraction to clock edge and tap, rounded to the nearest step
  wire        fall = frac >= high;
  wire [7:0]  rest = fall ? frac - high : frac;
  /* verilator lint_off UNUSEDSIGNAL */  // the bits below half a step only matter for rounding
  wire [15:0] prod = rest * half_steps;
  /* verilator lint_on UNUSEDSIGNAL */
  wire [7:0]  near = {1'b0, prod[15:9]} + {7'd0, prod[8]};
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
      h1   <= fall;
      tap1 <= near[7:6] != 2'd0 ? 6'd63 : near[5:0];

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

`ifdef FORMAL
  always @* neg = neg_d;               // the half clock in between is accounted for in the properties below
`else
  always @(negedge clk or negedge rst_n)
    if (!rst_n) neg <= 2'd0;
    else        neg <= neg_d;
`endif

  wire y0, y1;
  vn_line #(.PS(PS)) u_line0 (.a(pos[0] ^ neg[0]), .sel(sel0), .y(y0));
  vn_line #(.PS(PS)) u_line1 (.a(pos[1] ^ neg[1]), .sel(sel1), .y(y1));
  assign y = ~(y0 ^ y1);

`ifdef FORMAL
  // Proved for any sequence of requests (test/formal).
  //
  // still:  a line is set again only when no edge has entered it for three clocks. An edge on the falling clock edge
  //         enters later, which leaves 2.5 clocks, 41 ns at 60 MHz, or 2.3 clocks, 38 ns, if the clock is high for two
  //         thirds of the time. The whole line spans 23 ns at most.
  // level:  the two lines together always say the level last asked for, and only one of them moves in a clock.
  // exact:  an edge that is not flagged `close` leaves with the delay and on the clock edge that were asked for.
  // close:  the flag is raised exactly when the change before last was less than GAP clocks ago.
  reg        past = 1'b0;
  reg  [1:0] age0, age1, lines;          // clocks since an edge entered each line
  reg  [2:0] gap1, gap2;                 // clocks since the last change and since the one before it
  reg  [5:0] sel0_q, sel1_q, tap_q;
  reg        level_q, half_q;
  initial assume (!rst_n);
  always @(posedge clk) begin
    past <= 1'b1;
    if (past) assume (rst_n);
    lines   <= pos ^ neg_d;
    sel0_q  <= sel0;
    sel1_q  <= sel1;
    level_q <= level;
    tap_q   <= tap1;
    half_q  <= h1;
  end
  wire       moved0 = pos[0] ^ neg_d[0] ^ lines[0], moved1 = pos[1] ^ neg_d[1] ^ lines[1];
  wire [2:0] next1  = (gap1 == GAP) ? gap1 : gap1 + 3'd1, next2 = (gap2 == GAP) ? gap2 : gap2 + 3'd1;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin age0 <= 2'd3; age1 <= 2'd3; gap1 <= GAP; gap2 <= GAP; end
    else begin
      age0 <= moved0 ? 2'd1 : (age0 == 2'd3) ? 2'd3 : age0 + 2'd1;
      age1 <= moved1 ? 2'd1 : (age1 == 2'd3) ? 2'd3 : age1 + 2'd1;
      gap1 <= change ? 3'd1 : next1;
      gap2 <= change ? next1 : next2;
    end
  always @(posedge clk) if (rst_n && past) begin
    a_still0: assert (sel0 == sel0_q || (!moved0 && age0 == 2'd3));
    a_still1: assert (sel1 == sel1_q || (!moved1 && age1 == 2'd3));
    a_one:    assert (!(moved0 && moved1));
    a_level:  assert (^(pos ^ neg_d) == ~(go ? level_q : level));
    a_exact:  assert (!go || close || (line ? sel1 : sel0) == tap_q);
    a_half:   assert (!go || half == half_q);
    a_close:  assert (!change || taken == (gap2 < GAP));
`ifndef FORMAL_CLAIMS
    // the counters that make the induction close
    a_busy2:  assert ((turn ? busy1 : busy0) == GAP - gap2);
    a_busy1:  assert ((turn ? busy0 : busy1) == GAP - gap1);
    a_order:  assert (gap1 < gap2 || gap1 == GAP);
    a_line:   assert (!go || (line != turn && gap1 == 3'd1));
`endif
  end
`endif
endmodule
`default_nettype wire
