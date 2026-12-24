// SPDX-License-Identifier: Apache-2.0
// Edges at random moments into the edge timer. Each must be reported once, with the right level, and at a
// time within one step of when it happened. With PULSE = 1, pulses shorter than a clock are mixed in:
// each must be reported either as two edges or as a blur, and the count must come out even. With ODD = 1, one tap between
// tap 0 and the edge settles the wrong way in every sample, which must change nothing.
`timescale 1ns / 1ps
module tb_timer;
  parameter integer PS = 436;
  parameter integer PULSE = 0;
  parameter integer ODD = 0;
  localparam real TCK = 16.667;
  reg clk = 0, rst_n = 0, d = 0;
  wire edge_v, edge_val, blur;
  wire [7:0] ago;
 
  localparam integer SL = (PS * 256 * 64 + 8333) / 16667;
  wire [9:0] step_len = SL;
  vn_timer #(.PS(PS)) dut (.clk(clk), .rst_n(rst_n), .d(d), .step_len(step_len), .edge_v(edge_v),
                           .edge_val(edge_val), .ago(ago), .blur(blur));
  always #(TCK / 2.0) clk = ~clk;

  real at [0:8191]; reg lv [0:8191];
  integer nw = 0, nr = 0, bad = 0, blurs = 0, pulses = 0, odd = 0, i, k, seed = 7, seed2 = 8;
  real t, err, lo = 1e9, hi = -1e9;
  always @(posedge clk) if (rst_n) begin
    #0.1;
    if (blur) blurs = blurs + 1;
    if (edge_v) begin
      if (PULSE == 0) begin
        if (nr >= nw) begin bad = bad + 1; $display("edge that was never made"); end
        else begin
          t   = $realtime - 0.1 - TCK * ago / 256.0;
          err = t - at[nr];
          if (edge_val !== lv[nr]) bad = bad + 1;
          if (err < lo) lo = err;
          if (err > hi) hi = err;
        end
      end
      nr = nr + 1;
    end
  end
  always @(posedge clk) if (rst_n && ODD != 0) begin
    #0.2 k = 1 + $unsigned($random(seed2)) % 62;
    if (dut.s0[k] == dut.s0[0] && dut.s0[k-1] == dut.s0[k] && dut.s0[k+1] == dut.s0[k]) begin dut.s0[k] = ~dut.s0[k]; odd = odd + 1; end
  end
  initial begin
    #90 rst_n = 1;
    #200;
    for (i = 0; i < 3000; i = i + 1) begin
      // more than a clock apart, so at most one edge between two samples
      #(17.0 + ($unsigned($random(seed)) % 50000) / 1000.0) d = ~d;
      at[nw] = $realtime; lv[nw] = d; nw = nw + 1;
      if (PULSE != 0) begin
        #(3.0 + ($unsigned($random(seed)) % 9000) / 1000.0) d = ~d;
        nw = nw + 1; pulses = pulses + 1;
      end
    end
    #300;
    if (PULSE == 0) begin
      if (nr != nw) begin bad = bad + 1; $display("edges: made %0d, reported %0d", nw, nr); end
      if (blurs != 0) begin bad = bad + 1; $display("blur reported %0d times without a short pulse", blurs); end
      if (ODD != 0 && odd < 1000) begin bad = bad + 1; $display("only %0d odd taps", odd); end
      if (hi - lo > 2.0 * PS / 1000.0) begin bad = bad + 1; $display("spread too large"); end
      $display("%s step %0d ps: %0d edges, latency %0.2f ns, spread %0.0f ps", bad ? "FAIL" : "PASS", PS, nr, lo, (hi - lo) * 1000.0);
    end else begin
      if (nr + 2 * blurs != nw || blurs == 0 || nr == 0) bad = bad + 1;
      $display("%s step %0d ps: %0d short pulses, %0d edges and %0d blurs", bad ? "FAIL" : "PASS", PS, pulses, nr, blurs);
    end
    $finish;
  end
endmodule
