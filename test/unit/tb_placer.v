// SPDX-License-Identifier: Apache-2.0
// Random edges into the placer. Each output edge must come at the requested time to within one delay step,
// with no edge missing and none extra. MIN is the smallest spacing in clocks. From 2 up, no edge may be
// reported as too close. With MIN = 1 the report must appear, every edge must still come out, and every
// edge that was not reported must still be on time. Where a line is too short for its part of the clock, as it is for
// fast delay steps and an uneven clock, the edge comes after the whole line and not at some other place.
`timescale 1ns / 1ps
module tb_placer;
  parameter integer PS = 220;
  parameter integer SEED = 1;
  parameter integer MIN = 2;
  parameter integer DUTY = 50;         // percent of the clock that it is high
  localparam real TCK = 16.667;
  reg clk = 0, rst_n = 0, ev = 0, val = 1;
  reg [7:0] frac = 0;
  wire y, close;
  // steps in half a clock, times 4, and the falling edge's place, rounded: what calibration will deliver
  localparam integer HS = (8333 * 4 + PS / 2) / PS;
  localparam integer HI = (256 * DUTY + 50) / 100;
  wire [7:0] hs = HS > 255 ? 8'd255 : HS[7:0];
  vn_placer #(.PS(PS)) dut (.clk(clk), .rst_n(rst_n), .ev(ev), .val(val), .frac(frac),
                            .half_steps(hs), .high(HI[7:0]), .y(y), .close(close));
  always begin #(TCK * (100 - DUTY) / 100.0) clk = 1; #(TCK * DUTY / 100.0) clk = 0; end
  real tclk = 0;                       // the clock edge an event is counted from
  always @(posedge clk) tclk = $realtime;

  real want [0:8191];
  reg     flagged [0:8191];
  integer nw = 0, nr = 0, bad = 0, i, gap, seed, closes = 0, k = 0, short = 0;
  real err, lo = 1e9, hi = -1e9, first = 0, part;
  localparam real LINE = 63 * PS / 1000.0;
  always @(y) if (rst_n && $realtime > 100) begin
    if (nr >= nw) begin bad = bad + 1; $display("extra edge at %0.3f", $realtime); end
    else begin
      err = $realtime - want[nr];
      if (!flagged[nr]) begin
        if (err < lo) lo = err;
        if (err > hi) hi = err;
      end
      nr = nr + 1;
    end
  end
  // the report comes a fixed two clocks after the event, before the edge reaches the pin
  reg [1:0] evd = 0;
  always @(posedge clk) begin
    evd <= {evd[0], ev};
    if (evd[1]) begin flagged[k] = close; k = k + 1; end
    if (close) closes = closes + 1;
  end

  initial begin
    seed = SEED;
    #90 rst_n = 1;
    repeat (8) @(posedge clk);
    for (i = 0; i < 4000; i = i + 1) begin
      gap = MIN + ($unsigned($random(seed)) % 5);
      repeat (gap - 1) @(posedge clk);
      #1 ev = 1; val = ~val; frac = $random(seed);
      want[nw] = tclk + TCK * frac / 256.0;
      part = TCK * (frac >= HI ? frac - HI : frac) / 256.0;
      if (part > LINE) begin want[nw] = want[nw] - (part - LINE); short = short + 1; end
      nw = nw + 1;
      @(posedge clk) #1 ev = 0;
    end
    repeat (12) @(posedge clk);
    if (nr != nw) begin bad = bad + 1; $display("edges: asked %0d, seen %0d", nw, nr); end
    if (k != nw) begin bad = bad + 1; $display("reports out of step"); end
    if ((closes != 0) != (MIN < 2)) begin bad = bad + 1; $display("close reported %0d times", closes); end
    // one step, a quarter for the rounded step count, and half of 1/256 clock for the rounded place of the falling edge
    if (hi - lo > 1.25 * PS / 1000.0 + TCK / 512.0) begin bad = bad + 1; $display("spread too large"); end
    $display("%s step %0d ps, clock high %0d %%, spacing from %0d: %0d edges, latency %0.2f ns, spread %0.0f ps, close %0d",
             bad ? "FAIL" : "PASS", PS, DUTY, MIN, nr, lo, (hi - lo) * 1000.0, closes);
    if (short != 0) $display("  the line was too short for %0d of them", short);
    $finish;
  end
endmodule
