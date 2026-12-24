// SPDX-License-Identifier: Apache-2.0
// Four threads on one pipeline: docs/isa.md.
//
// A thread executes when now[1:0] is its number. The three clocks before that fetch the word, latch it and
// read the registers, so an instruction has finished before the same thread's next one starts.
// An instruction that cannot finish leaves the program counter alone and runs again in its next slot.
// `send`, `recv` and `both` use this to work on one bit per slot.
`default_nettype none
module vn_core #(parameter integer LEAD = 10) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire [23:0]  now,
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
    output wire [31:0]  rx_time,
    output wire [5:0]   rx_count,
    input  wire [3:0]   rx_busy,
    output wire         rx_only,
    output wire         rx_msb,         // first bit received is the most significant
    input  wire [31:0]  rx_data,        // of the thread in execute, like everything up to rx_msb_was
    input  wire [31:0]  rx_next,        // time of the sample that would follow the last one
    input  wire         rx_moves,       // `get` sets T: recv with bit stuffing or clock recovery
    input  wire [4:0]   rx_got,
    input  wire         rx_msb_was,
    output reg  [3:0]   set_timed,      // pulses: these settings were written
    output reg  [3:0]   set_stuff,
    output wire [31:0]  cursor,         // T
    input  wire         edge_v,
    input  wire         edge_level,
    input  wire [31:0]  edge_time,
    output wire         edge_pop,
    input  wire [7:0]   pins,           // levels at clock now - SEEN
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
  localparam [23:0] SEEN = 24'd5;

  // ---- state per thread
  reg [8:0]  pc     [0:3];
  reg [31:0] t_cur  [0:3];
  reg [3:0]  past;
  reg [3:0]  event_f;
  reg [5:0]  step   [0:3];          // bits done by a running send, recv or both
  reg [3:0]  run    [0:3];          // equal bits or ones in a row, for bit stuffing
  reg [3:0]  last, level;
  reg [31:0] regs   [0:31];
  reg [23:0] c_period [0:3];
  reg [7:0]  c_data   [0:3];
  reg [5:0]  c_clock  [0:3];
  reg [6:0]  c_timed  [0:3];
  reg [2:0]  c_code   [0:3];
  reg [19:0] c_high0  [0:3];
  reg [19:0] c_high1  [0:3];
  reg [4:0]  c_stuff  [0:3];
  reg [31:0] c_poly   [0:3];          // CRC and polynomial are kept at the top of their words
  reg [31:0] c_crc    [0:3];
  reg [1:0]  c_feed   [0:3];
  reg [2:0]  c_follow [0:3];

  // ---- fetch, latch, read
  wire [1:0] f_t = now[1:0] - 2'd1, r_t = now[1:0] + 2'd1;
  assign imem_addr = pc[f_t];
  assign imem_busy = running[f_t];
  reg  [31:0] ir, x_ir, x_a, x_b;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      ir <= 32'd0; x_ir <= 32'd0; x_a <= 32'd0; x_b <= 32'd0;
    end else begin
      ir   <= imem_word;
      x_ir <= ir;
      x_a  <= regs[{r_t, ir[23:21]}];
      x_b  <= regs[{r_t, ir[20:18]}];
    end

  // ---- execute
  wire [1:0]  t   = now[1:0];
  reg  [3:0]  fetched;                         // the word in execute belongs to this run of the thread
  wire        on  = running[t] && fetched[t];
  wire [4:0]  op  = x_ir[31:27];
  wire [2:0]  rd  = x_ir[26:24], rb = x_ir[20:18];
  wire [17:0] imm = x_ir[17:0];
  wire [31:0] simm = {{14{imm[17]}}, imm};
  wire [31:0] T   = t_cur[t];
  wire [31:0] now32 = {now, 8'd0};
  assign ex_thread = t;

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

  // time: how far T lies ahead of the present, and T moved on by what the instruction asks for
  wire [31:0] ahead   = {T[31:8] - now, T[7:0]};
  wire        is_past = past[t] || ahead[31] || (ahead == 32'd0);
  wire        behind_lead = ahead[31] || (ahead[30:18] == 13'd0 && ahead[17:0] < imm);
  wire        bits    = (op == SEND) || (op == BOTH) || (op == RECV);
  wire [23:0] period  = c_period[t];
  wire [31:0] by      = bits ? {8'd0, period} : (op == ADV) ? {5'd0, x_ir[26:0]} : (op == WAIT) ? simm : x_a;
  wire [31:0] moved   = T + by;
  /* verilator lint_off UNUSEDSIGNAL */
  wire [31:0] since   = {now - ((op == EDGE) ? SEEN : 24'd0), 8'd0} - moved;
  wire [31:0] e_diff  = edge_time - T, e_left = edge_time - moved;
  /* verilator lint_on UNUSEDSIGNAL */
  wire        reached = !since[31];
  // An edge more than a clock before T is dropped, one in every slot, and `edge` does not decide while there is one.
  wire        stale   = edge_v && e_diff[31] && !(&e_diff[30:8]);
  wire        e_in    = edge_v && !stale && e_left[31];
  wire        e_hit   = e_in && (edge_level ? imm[10] : imm[11]);
  wire        e_none  = !stale && !e_in && reached;

  // bit engine, one bit per slot
  /* verilator lint_off UNUSEDSIGNAL */  // bit 3 is spare
  wire [7:0]  data   = c_data[t];
  /* verilator lint_on UNUSEDSIGNAL */
  wire [5:0]  sck    = c_clock[t];
  wire [2:0]  code   = c_code[t];
  wire [4:0]  stuff  = c_stuff[t];
  wire [5:0]  count  = imm[5:0], n = step[t];
  wire        msb    = imm[6];
  wire        tx = (op == SEND) || (op == BOTH), rx = (op == RECV) || (op == BOTH);
  wire        owed  = tx && (stuff[3:0] != 4'd0) && (run[t] >= stuff[3:0]);
  wire        over  = n == count;                            // only a stuffed bit or the clock's return is left
  wire        park  = over && !owed;
  wire [4:0]  index = msb ? count[4:0] - 5'd1 - n[4:0] : n[4:0];
  wire        b     = owed ? (stuff[4] & ~last[t]) : x_a[index];
  wire [3:0]  run_n = stuff[4] ? ((b == last[t]) ? run[t] + 4'd1 : 4'd1) : (b ? run[t] + 4'd1 : 4'd0);
  wire        owes  = tx && (stuff[3:0] != 4'd0) && (run_n >= stuff[3:0]);
  wire        lvl_n = (code == 3'd1) ? level[t] ^ ~b : b;
  wire        first = (code == 3'd2) ? ~b : (code == 3'd3) ? 1'b1 : lvl_n;
  wire [5:0]  n_n   = (owed || over) ? n : n + 6'd1;
  wire        parks = tx && sck[3] && !sck[5];               // this clock ends a word in its active half
  wire        rx_wait = rx && (n == 6'd0) && rx_busy[t];
  wire        bit_ok  = !rx_wait && !(tx && act_full[t]);
  wire        bit_end = (n_n == count) && !owes && (park || !parks);
  wire [7:0]  m_data = 8'd1 << data[2:0], m_not = data[7] ? 8'd1 << data[6:4] : 8'd0, m_sck = sck[3] ? 8'd1 << sck[2:0] : 8'd0;
  wire [31:0] half   = {9'd0, period[23:1]};
  /* verilator lint_off UNUSEDSIGNAL */
  wire [20:0] highs  = {1'b0, c_high0[t]} + {1'b0, c_high1[t]};
  /* verilator lint_on UNUSEDSIGNAL */
  wire [31:0] mid    = (code == 3'd2) ? half + {10'd0, period[23:2]} : (code == 3'd3) ? {12'd0, highs[20:1]} : half;

  // pin actions
  wire        is_pin = (op == PIN) || (op == PINR);
  wire [23:0] soonest = now + LEAD[23:0];
  assign act_late  = act_v && (ahead[31] || ahead[30:8] < LEAD[22:0]);
  assign act_time  = act_late ? {soonest, 8'd0} : T;
  assign act_v     = on && !act_full[t] && (is_pin || (tx && bit_ok));
  assign act_mask  = is_pin ? imm[15:8] : park ? m_sck : m_data | m_not | m_sck;
  assign act_value = (op == PIN) ? imm[7:0] : (op == PINR) ? x_a[7:0] : park ? (sck[4] ? m_sck : 8'd0)
                   : (first ? m_data : m_not) | ((sck[4] ^ sck[5]) ? m_sck : 8'd0);
  assign act_two   = !is_pin && !park && (sck[3] || code == 3'd2 || code == 3'd3);
  assign act_bit   = b;

  assign rx_start  = on && rx && bit_ok && (n == 6'd0);
  assign rx_time   = T + mid;
  assign rx_count  = count;
  assign rx_only   = op == RECV;
  assign rx_msb    = msb;

  wire is_set   = (op == CFG) || (op == CFGI);
  wire [4:0]  c_i = (op == CFG) ? imm[4:0] : x_ir[26:22];
  wire [31:0] c_v = (op == CFG) ? x_a : {10'd0, x_ir[21:0]};
  // settings that waiting actions and samples still use
  wire set_wait = ((c_i <= 5'd2) || (c_i >= 5'd4 && c_i <= 5'd7)) && !(act_empty[t] && !rx_busy[t])
               || (c_i == 5'd3 || c_i >= 5'd8) && rx_busy[t];

  wire [23:0] age = 24'd0 - SEEN - ahead[31:8] - {23'd0, |ahead[7:0]};    // clocks since `in`'s moment was seen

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
      GET:     begin t_n = rx_next - mid; t_we = go && rx_moves; end      // start of the bit after the last one
      default: begin t_n = T; t_we = 1'b0; end
    endcase
  end

  // register result
  reg        w_en;
  reg [31:0] w_d;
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
  reg  [31:0] hist;                              // pins at now - SEEN - 1 .. - 4
  wire [7:0]  in_level = (age == 24'd0) ? pins : (age == 24'd1) ? hist[7:0] : (age == 24'd2) ? hist[15:8]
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

  integer i, w;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) for (w = 0; w < 32; w = w + 1) regs[w] <= 32'd0;
    else begin
      if (w_en) regs[{t, rd}] <= w_d;
      if (ld_v) regs[ld_r] <= ld_crc ? c_crc[ld_r[4:3]] : dmem_rdata;
    end

  function [31:0] crc_next(input [31:0] c, input [31:0] poly, input d);
    crc_next = {c[30:0], 1'b0} ^ ((c[31] ^ d) ? poly : 32'd0);
  endfunction

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      set_timed <= 4'd0; set_stuff <= 4'd0; fetched <= 4'd0;
      running <= 4'd0; fault <= 4'd0; past <= 4'hf; event_f <= 4'd0; last <= 4'hf; level <= 4'hf;
      for (i = 0; i < 4; i = i + 1) begin
        pc[i] <= 9'd0; t_cur[i] <= 32'd0; step[i] <= 6'd0; run[i] <= 4'd0;
        c_period[i] <= 24'd0; c_data[i] <= 8'd0; c_clock[i] <= 6'd0; c_timed[i] <= 7'd0; c_code[i] <= 3'd0;
        c_high0[i] <= 20'd0; c_high1[i] <= 20'd0; c_stuff[i] <= 5'd0; c_poly[i] <= 32'd0; c_crc[i] <= 32'd0;
        c_feed[i] <= 2'd0; c_follow[i] <= 3'd0;
      end
    end else begin
      set_timed <= {3'd0, go && is_set && c_i == 5'd3} << t;
      set_stuff <= {3'd0, go && is_set && c_i == 5'd7} << t;
      if (running[f_t]) fetched[f_t] <= 1'b1;
      if (on) begin
        past[t] <= t_we ? 1'b0 : is_past;
        if (t_we) t_cur[t] <= t_n;
        if (go) begin
          pc[t]   <= pc_n;
          step[t] <= 6'd0;
          if (op == WFS) event_f[t] <= 1'b0;
          if (op == HALT || op > WFS) running[t] <= 1'b0;
          if (op > WFS) fault[t] <= 1'b1;
          if (is_set) case (c_i)
            5'd0:  c_period[t] <= c_v[23:0];
            5'd1:  c_data[t]   <= c_v[7:0];
            5'd2:  c_clock[t]  <= c_v[5:0];
            5'd3:  c_timed[t]  <= c_v[6:0];
            5'd4:  c_code[t]   <= c_v[2:0];
            5'd5:  c_high0[t]  <= c_v[19:0];
            5'd6:  c_high1[t]  <= c_v[19:0];
            5'd7:  begin c_stuff[t] <= c_v[4:0]; run[t] <= 4'd0; last[t] <= 1'b1; level[t] <= 1'b1; end
            5'd8:  c_poly[t]   <= c_v;
            5'd10: c_feed[t]   <= c_v[1:0];
            5'd11: c_follow[t] <= c_v[2:0];
            default: ;
          endcase
        end
        if (bits && bit_ok) begin
          if (!go) step[t] <= n_n;
          if (tx && !park) begin run[t] <= run_n; last[t] <= b; level[t] <= lvl_n; end
        end
      end
      for (i = 0; i < 4; i = i + 1) begin
        if (go && is_set && c_i == 5'd9 && t == i[1:0]) c_crc[i] <= c_v;
        else if (c_feed[i][1] ? crc_rx_v[i] : c_feed[i][0] && on && tx && bit_ok && !owed && !over && t == i[1:0])
          c_crc[i] <= crc_next(c_crc[i], c_poly[i], c_feed[i][1] ? crc_rx_bit[i] : b);
        if (go && op == SIGNAL && imm[i]) event_f[i] <= 1'b1;
        if (start[i]) begin
          running[i] <= 1'b1; fetched[i] <= 1'b0; pc[i] <= entry[9*i+:9]; past[i] <= 1'b1; fault[i] <= 1'b0; step[i] <= 6'd0;
          event_f[i] <= 1'b0; run[i] <= 4'd0; last[i] <= 1'b1; level[i] <= 1'b1;
        end
        if (stop[i]) running[i] <= 1'b0;
      end
    end
  end

  genvar g;
  generate for (g = 0; g < 4; g = g + 1) begin : g_out
    assign s_period[24*g+:24] = c_period[g];
    assign s_data[8*g+:8]     = c_data[g];
    assign s_clock[6*g+:6]    = c_clock[g];
    assign s_timed[7*g+:7]    = c_timed[g];
    assign s_code[3*g+:3]     = c_code[g];
    assign s_high0[20*g+:20]  = c_high0[g];
    assign s_high1[20*g+:20]  = c_high1[g];
    assign s_stuff[5*g+:5]    = c_stuff[g];
    assign s_follow[3*g+:3]   = c_follow[g];
  end endgenerate
endmodule
`default_nettype wire
