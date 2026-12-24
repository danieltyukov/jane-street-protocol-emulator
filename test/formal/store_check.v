// SPDX-License-Identifier: Apache-2.0
// src/vn_store.v as it is on the chip next to a plain register file. Whoever reads them at a clock edge must not be
// able to tell them apart. Time here is the solver's own steps, and the clock may rise and fall at any of them.
`default_nettype none
module sg13cmos5l_lgcp_1 (output wire GCLK, input wire CLK, GATE);
  reg on;
  always @* if (!CLK) on = GATE;
  assign GCLK = CLK & on;
endmodule
module sg13cmos5l_dlhrq_1 (output reg Q, input wire D, GATE, RESET_B);
  always @* if (!RESET_B) Q = 1'b0; else if (GATE) Q = D;
endmodule

module store_check (input wire clk, input wire [2:0] any_we, input wire [1:0] any_d);
  (* gclk *) reg tick;
  reg        rst_n = 1'b0;
  reg  [2:0] we = 3'd0;
  reg  [1:0] d = 2'd0, held = 2'd0;
  reg  [5:0] ref = 6'd0;
  wire [5:0] q;
  integer    i;
  vn_store #(.WORDS(3), .W(2)) dut (.clk(clk), .rst_n(rst_n), .we(we), .d(d), .held(held), .q(q));

  always @(posedge clk) begin
    rst_n <= 1'b1;
    we    <= rst_n ? any_we : 3'd0;        // several words at once is allowed too
    d     <= any_d;
    held  <= d;
    for (i = 0; i < 3; i = i + 1) if (rst_n && we[i]) ref[2*i+:2] <= d;
  end

  initial assume (!clk);
  always @(posedge clk) if (rst_n) a_same: assert (q == ref);
`ifndef FORMAL_CLAIMS
  // Helpers for the induction. They agree at every moment, not only when somebody looks; an open gate belongs to the
  // word written last, and that word is still on `held`. vn_store.sby connects `on` to the memory of the clock gates.
  (* keep *) wire [2:0] on;
  reg  [2:0] last = 3'd0;
  always @(posedge clk) last <= we;
  always @(posedge tick) begin
    if (rst_n) a_always: assert (q == ref);
    else a_start: assert (we == 3'd0 && ref == 6'd0);
    if (clk) a_gate: assert (on == last);
    a_held: assert ((!last[0] || ref[1:0] == held) && (!last[1] || ref[3:2] == held) && (!last[2] || ref[5:4] == held));
  end
`endif
endmodule
`default_nettype wire
