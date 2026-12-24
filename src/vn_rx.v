// SPDX-License-Identifier: Apache-2.0
// Receive side of one thread: the queue of timed edges, and the sampler behind recv, both and get.
//
// Everything here looks at the pins as they were at clock now - 4, when the edge timer has its answer.
`default_nettype none
module vn_rx (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        clear,         // the thread starts
    input  wire [23:0] view,          // now - 4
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
    output wire        next_edge_v,   // the oldest edge as it is after this clock, unless it is taken now
    output wire        next_edge_level,
    output wire [31:0] next_edge_time,
    output reg         lost,
    // sampler
    input  wire        start,
    input  wire [31:0] start_left,    // `left` in the next clock
    input  wire [5:0]  start_count,
    input  wire        start_only,    // recv, not both
    input  wire        start_gone,    // the stuffed bit that the last word ran into will not come any more
    input  wire        start_msb,
    input  wire        stuff_clear,
    output wire        busy,
    output reg  [31:0] data,          // the first bit received is the lowest (msb: the highest) of the top (bottom) bits
    output reg  [31:0] left,          // time of the next sample minus `view`: counts down, and on when all is done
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
  wire [31:0] when = {view, 8'd0} - {24'd0, tm_ago};

  // ---- edge queue
  wire [32:0] q_in = {tm_level, when};
  reg  [32:0] q_h;
  always @(posedge clk) q_h <= q_in;
  wire [33*DEPTH-1:0] q;
  reg [1:0]  head, tail;               // oldest edge, next free place
  reg [2:0]  used, mute;
  assign quiet      = flush || mute != 3'd0;
  wire take = tm_edge && timed[3] && enable && !quiet;
  assign next_edge_v = used != 3'd0 || take;
  assign {next_edge_level, next_edge_time} = (used != 3'd0) ? q[33*head+:33] : q_in;
  wire [2:0] rest = used - {2'd0, edge_pop};
  wire       room = rest != DEPTH[2:0];
  vn_store #(.WORDS(DEPTH), .W(33)) u_q (.clk(clk), .rst_n(rst_n), .we(take && room ? 4'd1 << tail : 4'd0), .d(q_in), .held(q_h), .q(q));
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      used <= 3'd0; mute <= 3'd0; lost <= 1'b0; head <= 2'd0; tail <= 2'd0;
    end else begin
      used <= (clear || flush) ? 3'd0 : rest + {2'd0, take && room};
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
  reg  signed [23:0] pull;             // correction from an edge, applied two clocks after it
  assign busy = todo != 6'd0;
  wire        same  = timed[6:4] == timed[2:0];
  wire [31:0] d     = left + {24'd0, tm_ago};           // how long the edge came before the sample; negative after it
  wire        due   = busy && (left[31] || left == 32'd0);
  wire        raw   = !same ? pins[timed[6:4]] : (tm_edge && d[31]) ? ~tm_level : tm_level;
  wire        v     = (code == 3'd1) ? raw == line : raw;
  wire        extra = (stuff[3:0] != 4'd0) && (run >= stuff[3:0]);
  wire        keep  = due && !extra;
  assign crc_v   = keep;
  assign crc_bit = v;

  // Clock recovery: how far an edge in the bit period before the sample is from the nearest place it belongs.
  wire        man  = code == 3'd2;
  wire [23:0] half = {1'b0, period[23:1]}, quarter = {2'd0, period[23:2]};
  reg         near;
  reg  [23:0] early;                                               // d of an edge that may count
  wire        in_bit = early <= period;
  wire        first  = early > half;
  wire signed [23:0] err = (!man ? half : first ? half + quarter : quarter) - early;
  // On its own line: inside ?: next to an unsigned value the shift would lose the sign.
  wire signed [23:0] part = err >>> (follow - 3'd1);

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      left <= 32'd0; near <= 1'b0; early <= 24'd0; todo <= 6'd0; got <= 6'd0; run <= 4'd0; last <= 1'b1; line <= 1'b1; pull <= 24'd0;
      data <= 32'd0; moves <= 1'b0; msb <= 1'b0;
    end else begin
      near   <= busy && tm_edge && same && !quiet && follow != 3'd0 && code != 3'd3 && d[31:24] == 8'd0 && d[23:0] != 24'd0;
      early <= d[23:0];
      pull   <= (near && in_bit && !start) ? part : 24'd0;
      if (start) begin
        left <= start_left; todo <= start_count; got <= 6'd0; data <= 32'd0; msb <= start_msb;
        moves <= start_only && (stuff[3:0] != 4'd0 || follow != 3'd0);
        if (start_gone && extra) begin
          run  <= {3'd0, stuff[4]};
          last <= ~last;
          line <= line ^ (code == 3'd1 && last);           // a stuffed 0 toggles the line, a stuffed 1 does not
        end
      end else begin
        left <= left - 32'd256 + {8'd0, due ? period : 24'd0} + {{8{pull[23]}}, pull};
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
      if (clear) begin todo <= 6'd0; near <= 1'b0; pull <= 24'd0; end
      if (clear || stuff_clear) begin run <= 4'd0; last <= 1'b1; line <= 1'b1; end
    end
endmodule
`default_nettype wire
