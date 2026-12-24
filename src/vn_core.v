// SPDX-License-Identifier: Apache-2.0
// Four threads on one pipeline: docs/isa.md.
//
// A thread executes when now[1:0] is its number. The three clocks before that fetch the word, latch it and
// read the registers, so an instruction has finished before the same thread's next one starts.
// All that only the thread itself changes is read in that third clock too: T, its settings and the state of its bits.
// An instruction that cannot finish leaves the program counter alone and runs again in its next slot.
// `send`, `recv` and `both` use this to work on one bit per slot.
`default_nettype none
module vn_core #(parameter integer LEAD = 10, FAR = 29) (   // FAR: see `far`; the tests make it small
    input  wire         clk,
    input  wire         rst_n,
    input  wire [23:0]  now,
    input  wire [23:0]  view,           // now - 4
    // program memory: address now, word one clock later
    output wire [8:0]   imem_addr,
    output wire         imem_busy,      // the fetching thread runs, so the host has to wait
    input  wire [31:0]  imem_word,
    // data memory
    output wire         dmem_en,
    output wire         dmem_we,
    output wire [7:0]   dmem_addr,
    output wire [31:0]  dmem_wdata,
    input  wire [31:0]  dmem_rdata,
    // control
    input  wire [3:0]   start,
    input  wire [3:0]   stop,
    input  wire [35:0]  entry,
    output reg  [3:0]   running,
    output reg  [3:0]   fault,
    // pin actions
    output wire [1:0]   ex_thread,
    output wire         act_v,
    output wire [31:0]  act_time,
    output wire [7:0]   act_mask,
    output wire [7:0]   act_value,
    output wire         act_two,        // a second action follows, derived from the settings
    output wire         act_bit,
    output wire         act_late,
    input  wire [3:0]   act_full,
    input  wire [3:0]   act_empty,
    // receive side
    output wire         rx_start,
    output wire [31:0]  rx_first,       // time of the first sample, minus `view` as it is in the next clock
    output wire [5:0]   rx_count,
    input  wire [3:0]   rx_busy,
    output wire         rx_only,
    output wire         rx_gone,         // the stuffed bit that the last word ran into has been sent already
    output wire         rx_msb,         // first bit received is the most significant
    output wire [1:0]   rx_thread,      // the thread in execute, whose receiver is asked for the following
    input  wire [31:0]  rx_data,
    input  wire [31:0]  rx_left,        // time of the sample that would follow the last one, minus `view`
    input  wire         rx_moves,       // `get` sets T: recv with bit stuffing or clock recovery
    input  wire [4:0]   rx_got,
    input  wire         rx_msb_was,
    output reg  [3:0]   set_timed,      // pulses: these settings were written
    output reg  [3:0]   set_stuff,
    output wire [31:0]  cursor,         // T
    output wire [1:0]   rd_thread,      // the thread that executes in the next clock, for the edge below
    input  wire         next_edge_v,    // its oldest edge, as it will be then
    input  wire         next_edge_level,
    input  wire [31:0]  next_edge_time,
    output wire         edge_pop,
    input  wire [7:0]   pins,           // levels at clock now - 5
    // settings used elsewhere
    output wire [95:0]  s_period,
    output wire [31:0]  s_data,
    output wire [23:0]  s_clock,
    output wire [27:0]  s_timed,
    output wire [11:0]  s_code,
    output wire [79:0]  s_high0,
    output wire [79:0]  s_high1,
    output wire [19:0]  s_stuff,
    output wire [11:0]  s_follow,
    // CRC bits from the receive side
    input  wire [3:0]   crc_rx_v,
    input  wire [3:0]   crc_rx_bit,
    // mailboxes
    output wire         push_v,
    output wire [31:0]  push_data,
    input  wire         push_full,
    input  wire [3:0]   mail_v,
    input  wire [31:0]  mail_data,
    output wire         mail_take
);
  localparam [4:0] HALT = 0, ALU = 1, ALUI = 2, LI = 3, LIH = 4, BR = 5, JAL = 6, JR = 7, LD = 8, ST = 9,
      ADV = 10, ADVR = 11, SYNC = 12, TIME = 13, WAIT = 14, PIN = 15, PINR = 16, EDGE = 17, IN = 18,
      CFG = 19, CFGI = 20, SEND = 21, RECV = 22, BOTH = 23, GET = 24, PUSH = 25, POP = 26, SIGNAL = 27, WFS = 28;

  // ---- state per thread
  reg [8:0]  pc     [0:3];
  reg [3:0]  past;
  reg [3:0]  event_f;
  reg [5:0]  step   [0:3];          // bits done by a running send, recv or both
  reg [3:0]  run    [0:3];          // equal bits or ones in a row, for bit stuffing
  reg [3:0]  last, level;
  reg [31:0] c_crc  [0:3];          // CRC and polynomial are kept at the top of their words
  wire [1023:0] regs;                 // registers, time cursors and settings, thread 0 lowest
  wire [127:0]  t_cur, c_poly;
  wire [7:0]    c_feed;

  // ---- whose turn it is: now[1:0] and its neighbours, each in a register because they select so much
  reg [1:0] f_t, r_t, t;                       // the threads that fetch, read and execute
  reg [1:0] T_t;                               // equal to r_t and used only for T, which goes on through an adder
  reg [1:0] rx_t;                              // equal to t and used only for the words from the receivers
  reg [3:0] me;                                // the one that executes, one bit each
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin f_t <= 2'd3; r_t <= 2'd1; T_t <= 2'd1; t <= 2'd0; rx_t <= 2'd0; me <= 4'd1; end
    else        begin f_t <= f_t + 2'd1; r_t <= r_t + 2'd1; T_t <= T_t + 2'd1; t <= t + 2'd1; rx_t <= rx_t + 2'd1; me <= {me[2:0], me[3]}; end
  assign rd_thread = r_t;
  assign ex_thread = t;
  assign rx_thread = rx_t;

  // ---- fetch, latch, read
  assign imem_addr = pc[f_t];
  assign imem_busy = running[f_t];
  reg  [31:0] ir, x_ir, x_a, x_b;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      ir <= 32'd0; x_ir <= 32'd0; x_a <= 32'd0; x_b <= 32'd0;
    end else begin
      ir   <= imem_word;
      x_ir <= ir;
      x_a  <= regs[32*{r_t, ir[23:21]}+:32];
      x_b  <= regs[32*{r_t, ir[20:18]}+:32];
    end

  // The settings of the thread that executes next, and how far its T lies ahead of its slot or, for the instructions that
  // look back, behind it. `in` and `edge` look at the pins as they were five clocks before their slot.
  wire [31:0] r_T      = t_cur[32*T_t+:32];
  wire        r_look   = (ir[31:27] == IN) || (ir[31:27] == EDGE);
  wire [23:0] r_period = s_period[24*r_t+:24];
  wire [2:0]  r_code   = s_code[3*r_t+:3];
  wire [5:0]  r_n      = step[r_t];
  /* verilator lint_off UNUSEDSIGNAL */
  wire [20:0] r_highs  = {1'b0, s_high0[20*r_t+:20]} + {1'b0, s_high1[20*r_t+:20]};
  /* verilator lint_on UNUSEDSIGNAL */
  reg  [31:0] T, ahead, ago;
  reg  [23:0] period, mid;                     // mid: where in a bit the sample lies
  /* verilator lint_off UNUSEDSIGNAL */        // bit 3 is spare
  reg  [7:0]  data;
  /* verilator lint_on UNUSEDSIGNAL */
  reg  [5:0]  sck, n;                          // n: bits done by a running send, recv or both
  reg  [4:0]  index;                           // the bit of the word that is next
  reg         over, final_bit;                 // all bits are done; this one is the last
  reg  [4:0]  stuff;
  reg  [3:0]  run_was;
  reg  [2:0]  code;
  reg         last_was, level_was, past_was;
  reg         edge_v, edge_level;
  reg  [31:0] edge_time;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      T <= 32'd0; ahead <= 32'd0; ago <= 32'd0; period <= 24'd0; mid <= 24'd0; data <= 8'd0; sck <= 6'd0; stuff <= 5'd0;
      code <= 3'd0; n <= 6'd0; index <= 5'd0; over <= 1'b0; final_bit <= 1'b0; run_was <= 4'd0; last_was <= 1'b1; level_was <= 1'b1; past_was <= 1'b1;
      edge_v <= 1'b0; edge_level <= 1'b0; edge_time <= 32'd0;
    end else begin
      T      <= r_T;
      ahead  <= {r_T[31:8] + ~now, r_T[7:0]};                       // T - (now + 1)
      ago    <= {r_look ? view : now + 24'd1, 8'd0} - r_T;          // view is five clocks before the slot
      period <= r_period;
      code   <= r_code;
      mid    <= (r_code == 3'd2) ? {1'b0, r_period[23:1]} + {2'd0, r_period[23:2]}
              : (r_code == 3'd3) ? {4'd0, r_highs[20:1]} : {1'b0, r_period[23:1]};
      data   <= s_data[8*r_t+:8];
      sck    <= s_clock[6*r_t+:6];
      stuff  <= s_stuff[5*r_t+:5];
      n         <= r_n;
      index     <= ir[6] ? ir[4:0] - 5'd1 - r_n[4:0] : r_n[4:0];
      over      <= r_n == ir[5:0];
      final_bit <= r_n + 6'd1 == ir[5:0];
      {run_was, last_was, level_was, past_was} <= {run[r_t], last[r_t], level[r_t], past[r_t]};
      {edge_v, edge_level, edge_time} <= {next_edge_v, next_edge_level, next_edge_time};
    end

  // ---- execute
  reg  [3:0]  fetched;                         // the word in execute belongs to this run of the thread
  wire        on  = (running & fetched & me) != 4'd0;
  wire [4:0]  op  = x_ir[31:27];
  wire [2:0]  rd  = x_ir[26:24], rb = x_ir[20:18];
  wire [17:0] imm = x_ir[17:0];
  wire [31:0] simm = {{14{imm[17]}}, imm};
  wire [31:0] now32 = {now, 8'd0};

  // arithmetic and conditions: one adder and one shifter
  wire        is_alu = (op == ALU) || (op == ALUI), is_br = (op == BR), is_get = (op == GET);
  wire [2:0]  fn  = !is_alu ? 3'd0 : (op == ALUI) ? rb : imm[2:0];
  wire [31:0] y   = (op == ALU || (is_br && !imm[10])) ? x_b : is_br ? {{22{rb[2]}}, rb, imm[17:11]} : simm;
  wire        neg = is_br || (fn == 3'd1);
  wire [32:0] sum = {1'b0, x_a} + {1'b0, neg ? ~y : y} + {32'd0, neg};
  wire [31:0] differ = x_a ^ y;
  wire        eq = differ == 32'd0, ltu = !sum[32], lt = differ[31] ? x_a[31] : ltu;
  reg         taken;
  always @* case (rd)
    3'd0: taken = eq;
    3'd1: taken = !eq;
    3'd2: taken = lt;
    3'd3: taken = !lt;
    3'd4: taken = ltu;
    3'd5: taken = !ltu;
    default: taken = 1'b0;
  endcase

  // The shifter only shifts right; a shift to the left goes through it backwards. `get` uses it to bring a word
  // received least significant bit first down from the top.
  function [31:0] reversed(input [31:0] v);
    integer k;
    begin for (k = 0; k < 32; k = k + 1) reversed[k] = v[31 - k]; end
  endfunction
  wire        left   = fn == 3'd5;
  wire [31:0] sh_in  = is_get ? rx_data : left ? reversed(x_a) : x_a;
  wire [4:0]  sh_by  = !is_get ? y[4:0] : rx_msb_was ? 5'd0 : 5'd0 - rx_got;
  /* verilator lint_off UNUSEDSIGNAL */
  wire signed [32:0] sh_wide = $signed({(fn == 3'd7) & x_a[31], sh_in}) >>> sh_by;
  /* verilator lint_on UNUSEDSIGNAL */
  wire [31:0] shifted = left ? reversed(sh_wide[31:0]) : sh_wide[31:0];
  reg  [31:0] alu;
  always @* case (fn)
    3'd2:    alu = x_a & y;
    3'd3:    alu = x_a | y;
    3'd4:    alu = differ;
    3'd5, 3'd6, 3'd7: alu = shifted;
    default: alu = sum[31:0];
  endcase

  // time: T moved on by what the instruction asks for
  wire        is_past = past_was || ahead[31] || (ahead == 32'd0);
  // T passed long ago. Half the range behind now it would look like the future, so where a thread waits for others,
  // which can take any time, T is taken along.
  wire        far     = (past_was || ahead[31]) && !(&ahead[31:FAR+1]);
  wire        behind_lead = ahead[31] || (ahead[30:18] == 13'd0 && ahead[17:0] < imm);
  wire        bits    = (op == SEND) || (op == BOTH) || (op == RECV);
  wire [31:0] by      = bits ? {8'd0, period} : (op == ADV) ? {5'd0, x_ir[26:0]} : x_a;
  wire [31:0] moved   = T + by;
  /* verilator lint_off UNUSEDSIGNAL */
  wire [31:0] since   = ago - ((op == WAIT) ? simm : x_a);
  wire [31:0] e_diff  = edge_time - T, e_left = edge_time - (T + x_a);
  /* verilator lint_on UNUSEDSIGNAL */
  wire        reached = !since[31];
  // An edge more than a clock before T is dropped, one in every slot, and `edge` does not decide while there is one.
  wire        stale   = edge_v && e_diff[31] && !(&e_diff[30:8]);
  wire        e_in    = edge_v && !stale && e_left[31];
  wire        e_hit   = e_in && (edge_level ? imm[10] : imm[11]);
  wire        e_none  = !stale && !e_in && reached;

  // bit engine, one bit per slot
  wire [5:0]  count  = imm[5:0];
  wire        msb    = imm[6];
  wire        tx = (op == SEND) || (op == BOTH), rx = (op == RECV) || (op == BOTH);
  wire        owed  = tx && (stuff[3:0] != 4'd0) && (run_was >= stuff[3:0]);
  wire        park  = over && !owed;                         // only the clock's return is left
  wire        b     = owed ? (stuff[4] & ~last_was) : x_a[index];
  wire [3:0]  run_n = stuff[4] ? ((b == last_was) ? run_was + 4'd1 : 4'd1) : (b ? run_was + 4'd1 : 4'd0);
  wire        owes  = tx && (stuff[3:0] != 4'd0) && (run_n >= stuff[3:0]);
  wire        lvl_n = (code == 3'd1) ? level_was ^ ~b : b;
  wire        first = (code == 3'd2) ? ~b : (code == 3'd3) ? 1'b1 : lvl_n;
  wire [5:0]  n_n   = (owed || over) ? n : n + 6'd1;
  wire        parks = tx && sck[3] && !sck[5];               // this clock ends a word in its active half
  wire        rx_wait = rx && (n == 6'd0) && rx_busy[t];
  wire        bit_ok  = !rx_wait && !(tx && act_full[t]);
  wire        bit_end = park || ((over || (final_bit && !owed)) && !owes && !parks);
  wire [7:0]  m_data = 8'd1 << data[2:0], m_not = data[7] ? 8'd1 << data[6:4] : 8'd0, m_sck = sck[3] ? 8'd1 << sck[2:0] : 8'd0;

  // pin actions
  wire        is_pin = (op == PIN) || (op == PINR);
  wire [23:0] soonest = now + LEAD[23:0];
  assign act_late  = act_v && (past_was || ahead[31] || ahead[30:8] < LEAD[22:0]);
  assign act_time  = act_late ? {soonest, 8'd0} : T;
  assign act_v     = on && !act_full[t] && (is_pin || (tx && bit_ok));
  assign act_mask  = is_pin ? imm[15:8] : park ? m_sck : m_data | m_not | m_sck;
  assign act_value = (op == PIN) ? imm[7:0] : (op == PINR) ? x_a[7:0] : park ? (sck[4] ? m_sck : 8'd0)
                   : (first ? m_data : m_not) | ((sck[4] ^ sck[5]) ? m_sck : 8'd0);
  assign act_two   = !is_pin && !park && (sck[3] || code == 3'd2 || code == 3'd3);
  assign act_bit   = b;

  assign rx_start  = on && rx && bit_ok && (n == 6'd0);
  assign rx_first  = ahead + {8'd0, mid} + 32'h300;
  assign rx_count  = count;
  assign rx_only   = op == RECV;
  assign rx_msb    = msb;
  // `both` sends the bit that its last one makes necessary, and nobody samples that bit.
  reg  [3:0]  sent_on;
  assign rx_gone   = tx || sent_on[t];
  always @(posedge clk or negedge rst_n)
    if (!rst_n)                                  sent_on <= 4'd0;
    else if (rx_start)                           sent_on[t] <= 1'b0;
    else if (on && tx && rx && bit_ok && owed && over) sent_on[t] <= 1'b1;

  wire is_set   = (op == CFG) || (op == CFGI);
  wire [4:0]  c_i = (op == CFG) ? imm[4:0] : x_ir[26:22];
  wire [31:0] c_v = (op == CFG) ? x_a : {10'd0, x_ir[21:0]};
  // settings that waiting actions and samples still use
  wire set_wait = ((c_i <= 5'd2) || (c_i >= 5'd4 && c_i <= 5'd7)) && !(act_empty[t] && !rx_busy[t])
               || (c_i == 5'd3 || c_i >= 5'd8) && rx_busy[t];

  wire [23:0] age = ago[31:8];                               // clocks since `in`'s moment was seen

  // does the instruction finish in this slot?
  reg ok;
  always @* case (op)
    WAIT:             ok = reached;
    PIN, PINR:        ok = !act_full[t];
    EDGE:             ok = e_hit || e_none;
    IN:               ok = !age[23];
    CFG, CFGI:        ok = !set_wait;
    SEND, RECV, BOTH: ok = bit_ok && bit_end;
    GET:              ok = !rx_busy[t];
    PUSH:             ok = !push_full;
    POP:              ok = mail_v[t];
    WFS:              ok = event_f[t];
    default:          ok = 1'b1;
  endcase
  wire go = on && ok;

  wire [8:0] pc1 = pc[t] + 9'd1;
  wire [8:0] pc_n = (op == BR && taken) || op == JAL || (op == EDGE && !e_hit) ? imm[8:0] : (op == JR) ? x_a[8:0] : pc1;

  // T moves
  reg         t_we;
  reg  [31:0] t_n;
  always @* begin
    t_we = go;
    case (op)
      ADV, ADVR: t_n = moved;
      SYNC:    begin t_n = now32 + {14'd0, imm}; t_we = go && (is_past || behind_lead); end
      TIME:    begin t_n = x_a; t_we = go && (imm[1:0] == 2'd2); end
      EDGE:    begin t_n = edge_time; t_we = go && e_hit; end
      SEND, RECV, BOTH: begin t_n = moved; t_we = on && bit_ok && !park; end
      GET:     begin t_n = {view, 8'd0} + rx_left - {8'd0, mid}; t_we = go && rx_moves; end      // start of the bit after the last one
      PUSH, POP, WFS: begin t_n = now32 - (32'd1 << FAR); t_we = on && far; end
      default: begin t_n = T; t_we = 1'b0; end
    endcase
  end

  // register result
  reg        w_en;
  reg [31:0] w_d;
  wire [7:0]  in_level;                          // the pins as `in` sees them
  always @* begin
    w_en = go;
    case (op)
      ALU, ALUI: w_d = alu;
      LI:        w_d = {{8{x_ir[23]}}, x_ir[23:0]};
      LIH:       w_d = {x_ir[7:0], x_a[23:0]};     // the assembler names rd as ra too
      JAL:       w_d = {23'd0, pc1};
      TIME:      begin w_d = (imm[1:0] == 2'd0) ? T : now32; w_en = go && (imm[1:0] != 2'd2); end
      EDGE:      begin w_d = edge_time; w_en = go && e_hit; end
      IN:        w_d = {24'd0, in_level};
      GET:       w_d = shifted;
      POP:       w_d = mail_data;
      default:   begin w_d = alu; w_en = 1'b0; end
    endcase
  end

  // `in` waits for its moment; the level is taken from a short history because slots are four clocks apart
  reg  [31:0] hist;                              // pins at now - 6 .. now - 9
  assign      in_level = (age == 24'd0) ? pins : (age == 24'd1) ? hist[7:0] : (age == 24'd2) ? hist[15:8]
                       : (age == 24'd3) ? hist[23:16] : hist[31:24];
  always @(posedge clk or negedge rst_n) if (!rst_n) hist <= 32'd0; else hist <= {hist[23:0], pins};

  // data memory; the word read arrives a clock later, while another thread executes
  assign dmem_en    = go && (op == LD || op == ST) && !(op == LD && sum[8]);
  assign dmem_we    = op == ST;
  assign dmem_addr  = sum[7:0];
  assign dmem_wdata = x_b;
  reg        ld_v, ld_crc;
  reg [4:0]  ld_r;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) {ld_v, ld_crc, ld_r} <= 7'd0;
    else        {ld_v, ld_crc, ld_r} <= {go && op == LD, sum[8], t, rd};

  assign edge_pop  = on && (stale || (op == EDGE && e_in));    // too old, used, or of the wrong kind
  assign cursor    = T;
  assign push_v    = go && (op == PUSH);
  assign push_data = x_a;
  assign mail_take = go && (op == POP);

  // Every result waits a clock, so that it takes its turn with the words read from memory. It is in its register
  // two clocks after the instruction, one before the thread reads its registers again.
  reg         w_v;
  reg  [31:0] w_q, r_h;
  wire [31:0] r_d = !ld_v ? w_q : ld_crc ? c_crc[ld_r[4:3]] : dmem_rdata;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin w_v <= 1'b0; w_q <= 32'd0; end
    else        begin w_v <= w_en; w_q <= w_d; end
  always @(posedge clk) r_h <= r_d;
  vn_store #(.WORDS(32), .W(32), .SETTLE(1)) u_regs (.clk(clk), .rst_n(rst_n), .we((w_v || ld_v) ? 32'd1 << ld_r : 32'd0), .d(r_d), .held(r_h), .q(regs));

  wire [11:0] set = go && is_set && c_i < 5'd12 ? 12'd1 << c_i[3:0] : 12'd0;
  reg  [31:0] t_h, c_h;
  always @(posedge clk) begin t_h <= t_n; c_h <= c_v; end
  vn_store #(.W(32), .SETTLE(1)) u_time   (.clk(clk), .rst_n(rst_n), .we(on && t_we ? me : 4'd0), .d(t_n), .held(t_h), .q(t_cur));
  vn_store #(.W(24), .SETTLE(1)) u_period (.clk(clk), .rst_n(rst_n), .we(set[0]  ? me : 4'd0), .d(c_v[23:0]), .held(c_h[23:0]), .q(s_period));
  vn_store #(.W(8), .SETTLE(1))  u_data   (.clk(clk), .rst_n(rst_n), .we(set[1]  ? me : 4'd0), .d(c_v[7:0]),  .held(c_h[7:0]),  .q(s_data));
  vn_store #(.W(6), .SETTLE(1))  u_clock  (.clk(clk), .rst_n(rst_n), .we(set[2]  ? me : 4'd0), .d(c_v[5:0]),  .held(c_h[5:0]),  .q(s_clock));
  vn_store #(.W(7))  u_timed  (.clk(clk), .rst_n(rst_n), .we(set[3]  ? me : 4'd0), .d(c_v[6:0]),  .held(c_h[6:0]),  .q(s_timed));
  vn_store #(.W(3), .SETTLE(1))  u_code   (.clk(clk), .rst_n(rst_n), .we(set[4]  ? me : 4'd0), .d(c_v[2:0]),  .held(c_h[2:0]),  .q(s_code));
  vn_store #(.W(20), .SETTLE(1)) u_high0  (.clk(clk), .rst_n(rst_n), .we(set[5]  ? me : 4'd0), .d(c_v[19:0]), .held(c_h[19:0]), .q(s_high0));
  vn_store #(.W(20), .SETTLE(1)) u_high1  (.clk(clk), .rst_n(rst_n), .we(set[6]  ? me : 4'd0), .d(c_v[19:0]), .held(c_h[19:0]), .q(s_high1));
  vn_store #(.W(5), .SETTLE(1))  u_stuff  (.clk(clk), .rst_n(rst_n), .we(set[7]  ? me : 4'd0), .d(c_v[4:0]),  .held(c_h[4:0]),  .q(s_stuff));
  vn_store #(.W(32), .SETTLE(1)) u_poly   (.clk(clk), .rst_n(rst_n), .we(set[8]  ? me : 4'd0), .d(c_v),       .held(c_h),       .q(c_poly));
  vn_store #(.W(2), .SETTLE(1))  u_feed   (.clk(clk), .rst_n(rst_n), .we(set[10] ? me : 4'd0), .d(c_v[1:0]),  .held(c_h[1:0]),  .q(c_feed));
  vn_store #(.W(3), .SETTLE(1))  u_follow (.clk(clk), .rst_n(rst_n), .we(set[11] ? me : 4'd0), .d(c_v[2:0]),  .held(c_h[2:0]),  .q(s_follow));
  integer i;

  function [31:0] crc_next(input [31:0] c, input [31:0] poly, input d);
    crc_next = {c[30:0], 1'b0} ^ ((c[31] ^ d) ? poly : 32'd0);
  endfunction

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      set_timed <= 4'd0; set_stuff <= 4'd0; fetched <= 4'd0;
      running <= 4'd0; fault <= 4'd0; past <= 4'hf; event_f <= 4'd0; last <= 4'hf; level <= 4'hf;
      for (i = 0; i < 4; i = i + 1) begin
        pc[i] <= 9'd0; step[i] <= 6'd0; run[i] <= 4'd0; c_crc[i] <= 32'd0;
      end
    end else begin
      set_timed <= {3'd0, set[3]} << t;
      set_stuff <= {3'd0, set[7]} << t;
      if (running[f_t]) fetched[f_t] <= 1'b1;
      if (on) begin
        past[t] <= t_we ? 1'b0 : is_past;
        if (go) begin
          pc[t]   <= pc_n;
          step[t] <= 6'd0;
          if (op == WFS) event_f[t] <= 1'b0;
          if (op == HALT || op > WFS) running[t] <= 1'b0;
          if (op > WFS) fault[t] <= 1'b1;
          if (set[7]) begin run[t] <= 4'd0; last[t] <= 1'b1; level[t] <= 1'b1; end
        end
        if (bits && bit_ok) begin
          if (!go) step[t] <= n_n;
          if (tx && !park) begin run[t] <= run_n; last[t] <= b; level[t] <= lvl_n; end
        end
      end
      for (i = 0; i < 4; i = i + 1) begin
        if (set[9] && t == i[1:0]) c_crc[i] <= c_v;
        else if (c_feed[2*i+1] ? crc_rx_v[i] : c_feed[2*i] && on && tx && bit_ok && !owed && !over && t == i[1:0])
          c_crc[i] <= crc_next(c_crc[i], c_poly[32*i+:32], c_feed[2*i+1] ? crc_rx_bit[i] : b);
        if (go && op == SIGNAL && imm[i]) event_f[i] <= 1'b1;
        if (start[i]) begin
          running[i] <= 1'b1; fetched[i] <= 1'b0; pc[i] <= entry[9*i+:9]; past[i] <= 1'b1; fault[i] <= 1'b0; step[i] <= 6'd0;
          event_f[i] <= 1'b0; run[i] <= 4'd0; last[i] <= 1'b1; level[i] <= 1'b1;
        end
        if (stop[i]) running[i] <= 1'b0;
      end
    end
  end
endmodule
`default_nettype wire
