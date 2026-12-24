// SPDX-License-Identifier: Apache-2.0
// Receive side of one thread: the queue of timed edges, and the sampler behind recv, both and get.
//
// Everything here looks at the pins as they were at clock now - 4, when the edge timer has its answer.
`default_nettype none
module vn_rx (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clear,         // the thread starts
    input  wire [23:0] now,
    // the thread's edge timer, and all pins at the same moment
    input  wire        tm_edge,
    input  wire        tm_level,
    input  wire [7:0]  tm_ago,
    input  wire [7:0]  pins,
    // edges for the `edge` instruction
    input  wire [31:0] cursor,
    input  wire        enable,        // the thread runs
    input  wire        flush,         // the timer was given another pin
    output wire        quiet,         // and may still report the change of pin as an edge
    input  wire        edge_pop,
    output wire        edge_v,
    output wire        edge_level,
    output wire [31:0] edge_time,
    output reg         lost,
    // sampler
    input  wire        start,
    input  wire [31:0] start_time,
    input  wire [5:0]  start_count,
    input  wire        start_only,    // recv, not both
    input  wire        stuff_clear,
    output wire        busy,
    output reg  [31:0] data,
    output wire [31:0] after,
    output reg         moves,
    output wire        crc_v,
    output wire        crc_bit,
    // settings
    input  wire [23:0] period,
    input  wire [6:0]  timed,
    /* verilator lint_off UNUSEDSIGNAL */
    input  wire [4:0]  code,
    /* verilator lint_on UNUSEDSIGNAL */
    input  wire [19:0] high0,
    input  wire [19:0] high1,
    input  wire [4:0]  stuff,
    input  wire [2:0]  follow
);
  function is_before(input [31:0] a, input [31:0] b);
    /* verilator lint_off UNUSEDSIGNAL */ reg [31:0] d; /* verilator lint_on UNUSEDSIGNAL */
    begin d = a - b; is_before = d[31]; end
  endfunction

  wire [31:0] view = {now - 24'd4, 8'd0};
  wire [31:0] when = view - {24'd0, tm_ago};

  // ---- edge queue, four deep, oldest in q0
  reg [32:0] q [0:3];
  reg [2:0]  used;
  assign edge_v     = used != 3'd0 && !stale;
  assign edge_level = q[0][32];
  assign edge_time  = q[0][31:0];
  wire stale = used != 3'd0 && is_before(edge_time, cursor - 32'd256);
  wire drop  = edge_pop || stale;
  reg  [2:0] mute;
  assign quiet = flush || mute != 3'd0;
  always @(posedge clk or negedge rst_n)
    if (!rst_n)            mute <= 3'd0;
    else if (flush)        mute <= 3'd5;
    else if (mute != 3'd0) mute <= mute - 3'd1;
  wire take  = tm_edge && timed[3] && enable && !quiet;
  wire [2:0] left = used - {2'd0, drop};
  integer i;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      used <= 3'd0; lost <= 1'b0;
    end else begin
      lost <= 1'b0;
      if (clear || flush) used <= 3'd0;
      else begin
        used <= left + {2'd0, take && !left[2]};
        lost <= take && left[2];
      end
    end
  always @(posedge clk) begin
    for (i = 0; i < 4; i = i + 1) begin
      if (take && left == i[2:0]) q[i] <= {tm_level, when};
      else if (drop && i < 3)     q[i] <= q[i < 3 ? i + 1 : 3];
    end
  end

  // ---- sampler
  reg  [31:0] next;                    // time of the next sample
  reg  [5:0]  todo, got;
  reg  [3:0]  run;
  reg         last, line;
  reg  [23:0] pull;                    // correction from the last edge, applied a clock later
  assign busy = todo != 6'd0;
  wire same  = timed[6:4] == timed[2:0];
  wire due   = busy && !is_before(view, next);
  wire raw   = !same ? pins[timed[6:4]] : (tm_edge && is_before(next, when)) ? ~tm_level : tm_level;
  wire v     = (code[2:0] == 3'd1) ? raw == line : raw;
  wire extra = (stuff[3:0] != 4'd0) && (run >= stuff[3:0]);
  wire keep  = due && !extra;
  assign crc_v   = keep;
  assign crc_bit = v;

  wire [31:0] half = {9'd0, period[23:1]}, quarter = {10'd0, period[23:2]};
  /* verilator lint_off UNUSEDSIGNAL */
  wire [20:0] highs = {1'b0, high0} + {1'b0, high1};
  /* verilator lint_on UNUSEDSIGNAL */
  wire [31:0] mid = (code[2:0] == 3'd2) ? half + quarter : (code[2:0] == 3'd3) ? {12'd0, highs[20:1]} : half;
  assign after = next - mid;

  // Clock recovery: distance of an edge from the nearest place where one is expected.
  wire [31:0] d = when - next;         // negative before the sample
  wire        man = code[2:0] == 3'd2;
  /* verilator lint_off UNUSEDSIGNAL */
  wire [31:0] err = !d[31] ? d - (man ? quarter : half)
                  : !man   ? d + half
                  : is_before(d, 32'd0 - half) ? d + half + quarter : d + quarter;
  /* verilator lint_on UNUSEDSIGNAL */
  // On its own line: inside ?: next to an unsigned value the shift would lose the sign.
  wire signed [23:0] part = $signed(err[23:0]) >>> (follow - 3'd1);
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      next <= 32'd0; todo <= 6'd0; got <= 6'd0; run <= 4'd0; last <= 1'b1; line <= 1'b1; pull <= 24'd0;
      data <= 32'd0; moves <= 1'b0;
    end else begin
      pull <= (busy && tm_edge && same && !quiet && follow != 3'd0) ? part : 24'd0;
      if (start) begin
        next <= start_time; todo <= start_count; got <= 6'd0; data <= 32'd0;
        moves <= start_only && (stuff[3:0] != 4'd0 || follow != 3'd0);
      end else begin
        next <= next + (due ? {8'd0, period} : 32'd0) + {{8{pull[23]}}, pull};
        if (due) begin
          line <= raw;
          last <= v;
          run  <= stuff[4] ? ((!extra && v == last) ? run + 4'd1 : 4'd1) : ((v && !extra) ? run + 4'd1 : 4'd0);
        end
        if (keep) begin
          todo <= todo - 6'd1;
          got  <= got + 6'd1;
          if (code[4]) data <= {data[30:0], v};
          else         data[got[4:0]] <= v;
        end
      end
      if (clear) begin todo <= 6'd0; line <= 1'b1; pull <= 24'd0; end
      if (clear || stuff_clear) begin run <= 4'd0; last <= 1'b1; end
    end
endmodule
`default_nettype wire
