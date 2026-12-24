// SPDX-License-Identifier: Apache-2.0
// Words that are written one at a time and can all be read all the time: registers, settings and queues.
//
// On the chip a bit is a latch behind a gated clock, less than half the size of a flip-flop that can keep its value.
// The gate opens for the high half of the clock after the write, when `held` has the data and does not change. The
// latch closes at the falling edge, half a clock before `held` moves on, so this needs no hold buffers.
// Seen from outside both versions are the same: a word written in one clock is there in the next.
//
// SETTLE = 1 promises that nobody looks at a word in the first clock it is there, so that what reads it has two clocks.
// signoff.sdc relies on this. With VN_SETTLE the simulation shows an unknown word in that clock, and every word ends up
// as `held` had it, as in the latches. The random programs run that way.
`default_nettype none
module vn_store #(
    parameter integer WORDS = 4,
    parameter integer W     = 32,
    /* verilator lint_off UNUSEDPARAM */
    parameter integer SETTLE = 0
    /* verilator lint_on UNUSEDPARAM */
) (
    input  wire               clk,
    input  wire               rst_n,
    input  wire [WORDS-1:0]   we,
    /* verilator lint_off UNUSEDSIGNAL */  // each version uses one of the two
    input  wire [W-1:0]       d,           // the word, together with `we`
    input  wire [W-1:0]       held,        // the same word a clock later
    /* verilator lint_on UNUSEDSIGNAL */
    output wire [WORDS*W-1:0] q
);
`ifdef VN_CMOS5L
  genvar n, b;
  generate for (n = 0; n < WORDS; n = n + 1) begin : g_word
    wire open;
    sg13cmos5l_lgcp_1 u_gate (.CLK(clk), .GATE(we[n]), .GCLK(open));
    for (b = 0; b < W; b = b + 1) begin : g_bit
      sg13cmos5l_dlhrq_1 u_bit (.D(held[b]), .GATE(open), .RESET_B(rst_n), .Q(q[n*W+b]));
    end
  end endgenerate
`else
  reg [WORDS*W-1:0] r;
  integer i;
`ifdef VN_SETTLE
  reg [WORDS-1:0] was;                 // written in the clock before
  always @(posedge clk or negedge rst_n) if (!rst_n) was <= {WORDS{1'b0}}; else was <= we;
`endif
  always @(posedge clk or negedge rst_n)
    if (!rst_n) r <= {WORDS*W{1'b0}};
    else for (i = 0; i < WORDS; i = i + 1)
`ifdef VN_SETTLE
      if (we[i]) r[i*W+:W] <= (SETTLE != 0) ? {W{1'bx}} : d;
      else if (was[i]) r[i*W+:W] <= held;
`else
      if (we[i]) r[i*W+:W] <= d;
`endif
  assign q = r;
`endif
endmodule
`default_nettype wire
