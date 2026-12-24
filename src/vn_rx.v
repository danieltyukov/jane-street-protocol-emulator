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
    input  wire        start_msb,
    input  wire        stuff_clear,
    output wire        busy,
    output reg  [31:0] data,          // the first bit received is the lowest (msb: the highest) of the top (bottom) bits
    output reg  [31:0] next,          // time of the next sample
    output reg  [5:0]  got,
    output reg         msb,
    output reg         moves,
    output wire        crc_v,
    output wire        crc_bit,
    // settings
    input  wire [23:0] period,
    input  wire [6:0]  timed,
    input  wire [2:0]  code,
    input  wire [4:0]  stuff,
    input  wire [2:0]  follow
);
  localparam integer DEPTH = 4;
  wire [23:0] view = now - 24'd4;
  wire [31:0] when = {view, 8'd0} - {24'd0, tm_ago};

  // ---- edge queue
  wire [32:0] q_in = {tm_level, when};
  reg  [32:0] q_h;
  always @(posedge clk) q_h <= q_in;
  wire [33*DEPTH-1:0] q;
  reg [1:0]  head, tail;               // oldest edge, next free place
  reg [2:0]  used, mute;
  assign edge_v     = used != 3'd0;
  assign {edge_level, edge_time} = q[33*head+:33];
  assign quiet      = flush || mute != 3'd0;
  wire take = tm_edge && timed[3] && enable && !quiet;
  wire [2:0] left = used - {2'd0, edge_pop};
  wire       room = left != DEPTH[2:0];
  vn_store #(.WORDS(DEPTH), .W(33)) u_q (.clk(clk), .rst_n(rst_n), .we(take && room ? 4'd1 << tail : 4'd0), .d(q_in), .held(q_h), .q(q));
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      used <= 3'd0; mute <= 3'd0; lost <= 1'b0; head <= 2'd0; tail <= 2'd0;
    end else begin
      used <= (clear || flush) ? 3'd0 : left + {2'd0, take && room};
      head <= (clear || flush) ? 2'd0 : head + {1'd0, edge_pop};
      tail <= (clear || flush) ? 2'd0 : tail + {1'd0, take && room};
      lost <= take && !room;
      if (flush)             mute <= 3'd5;
      else if (mute != 3'd0) mute <= mute - 3'd1;
    end

  // ---- sampler
  reg  [5:0]  todo;
  reg  [3:0]  run;
  reg         last, line;
  reg  signed [23:0] pull;             // correction from the last edge, applied a clock later
  assign busy = todo != 6'd0;
  wire        same  = timed[6:4] == timed[2:0];
  wire [31:0] d     = when - next;     // edge after the sample; negative before it
  wire [23:0] wait_c = next[31:8] - view;
  wire        due   = busy && (wait_c[23] || (wait_c == 24'd0 && next[7:0] == 8'd0));
  wire        raw   = !same ? pins[timed[6:4]] : (tm_edge && !d[31] && d != 32'd0) ? ~tm_level : tm_level;
  wire        v     = (code == 3'd1) ? raw == line : raw;
  wire        extra = (stuff[3:0] != 4'd0) && (run >= stuff[3:0]);
  wire        keep  = due && !extra;
  assign crc_v   = keep;
  assign crc_bit = v;

  // Clock recovery: how far an edge in the bit period before the sample is from the nearest place it belongs.
  wire        man  = code == 3'd2;
  wire [23:0] half = {1'b0, period[23:1]}, quarter = {2'd0, period[23:2]};
  /* verilator lint_off UNUSEDSIGNAL */
  wire [24:0] in_bit = {1'b0, d[23:0]} + {1'b0, period};           // carry: not earlier than one period
  /* verilator lint_on UNUSEDSIGNAL */
  wire [23:0] early  = d[23:0] + half;
  wire signed [23:0] err = man ? (early[23] ? early : d[23:0]) + quarter : early;
  // On its own line: inside ?: next to an unsigned value the shift would lose the sign.
  wire signed [23:0] part = err >>> (follow - 3'd1);
  wire        use_edge = busy && tm_edge && same && !quiet && follow != 3'd0 && (&d[31:24]) && in_bit[24];

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      next <= 32'd0; todo <= 6'd0; got <= 6'd0; run <= 4'd0; last <= 1'b1; line <= 1'b1; pull <= 24'd0;
      data <= 32'd0; moves <= 1'b0; msb <= 1'b0;
    end else begin
      pull <= use_edge ? part : 24'd0;
      if (start) begin
        next <= start_time; todo <= start_count; got <= 6'd0; data <= 32'd0; msb <= start_msb;
        moves <= start_only && (stuff[3:0] != 4'd0 || follow != 3'd0);
        if (!start_only && extra) begin      // `both`: the stuff bit we owed went out before this start
          run  <= {3'd0, stuff[4]};
          last <= ~last;
          line <= line ^ (code == 3'd1);
        end
      end else begin
        next <= next + {8'd0, due ? period : 24'd0} + {{8{pull[23]}}, pull};
        if (due) begin
          line <= raw;
          last <= v;
          run  <= stuff[4] ? ((!extra && v == last) ? run + 4'd1 : 4'd1) : ((v && !extra) ? run + 4'd1 : 4'd0);
        end
        if (keep) begin
          todo <= todo - 6'd1;
          got  <= got + 6'd1;
          data <= msb ? {data[30:0], v} : {v, data[31:1]};
        end
      end
      if (clear) begin todo <= 6'd0; pull <= 24'd0; end
      if (clear || stuff_clear) begin run <= 4'd0; last <= 1'b1; line <= 1'b1; end
    end
endmodule
`default_nettype wire
