/*
 * Copyright (c) 2026 Daniel Tyukov
 * SPDX-License-Identifier: Apache-2.0
 *
 * Vernier: a protocol engine that places and times edges between clock cycles. See docs/architecture.md.
 */
`default_nettype none
`timescale 1ns / 1ps

module tt_um_danieltyukov_protocol_emulator (
    input  wire [7:0] ui_in,    // 0 host SCK, 1 host MOSI, 2 host CS (active low)
    output wire [7:0] uo_out,   // 0 host MISO, 1 interrupt, 5:2 thread running, 6 a flag is set, 7 a thread faulted
    input  wire [7:0] uio_in,   // protocol pins
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
  localparam integer STEP_OUT = 220, STEP_IN = 436;    // ps, used by the simulation model of the delay steps
  genvar g;

  // Reset starts at once and ends in step with the clock.
  reg [1:0] awake;
  wire      rst = awake[1];
  always @(posedge clk or negedge rst_n) if (!rst_n) awake <= 2'd0; else awake <= {awake[0], 1'b1};

  reg [23:0] now;
  reg [23:0] view;                     // now - 4: the pins are known as they were then
  always @(posedge clk or negedge rst) if (!rst) now <= 24'd0; else now <= now + 24'd1;
  always @(posedge clk or negedge rst) if (!rst) view <= 24'hfffffc; else view <= view + 24'd1;

  // ---- memories, shared with the host
  wire        h_req, h_we, h_gnt, h_idle, reg_we, reg_read, imem_busy, d_en, d_we;
  wire [10:0] h_addr;
  wire [31:0] h_wdata, reg_wdata, imem_q, dmem_q, d_wdata;
  wire [4:0]  reg_addr;
  reg  [31:0] reg_rdata;
  wire [8:0]  i_addr;
  wire [7:0]  d_addr;
  wire        h_imem = h_req && !h_addr[10] && !imem_busy, h_dmem = h_req && h_addr[10] && !d_en;
  reg  [1:0]  h_rd;
  assign h_gnt = h_imem || h_dmem;
  assign reg_wdata = h_wdata;
  always @(posedge clk or negedge rst) if (!rst) h_rd <= 2'd0; else h_rd <= {h_dmem && !h_we, h_imem && !h_we};
  vn_imem u_imem (.clk(clk), .en(imem_busy || h_imem), .we(h_imem && h_we), .addr(imem_busy ? i_addr : h_addr[8:0]),
                  .din(h_wdata), .dout(imem_q));
  vn_dmem u_dmem (.clk(clk), .en(d_en || h_dmem), .we(d_en ? d_we : h_we && h_dmem), .addr(d_en ? d_addr : h_addr[7:0]),
                  .din(d_en ? d_wdata : h_wdata), .dout(dmem_q));

  // ---- registers
  wire [35:0] entry;
  reg  [3:0]  start, stop, late, blur, lost, mail_v;
  reg  [7:0]  close;
  wire [31:0] mail;                    // one word on its way to a thread
  reg  [31:0] late_time;               // T of the first late action
  reg  [1:0]  late_who;
  wire [15:0] mode;
  wire [87:0] skew;
  wire [7:0]  half_steps;
  wire [7:0]  high;
  wire [9:0]  step_len;
  wire [3:0]  loop;                    // bit 3: the edge timers listen to the placer of pin 2:0 instead of the pads
  wire [135:0] out_q;                  // words for the host, with the thread they come from
  reg  [1:0]  out_head, out_tail;
  reg  [2:0]  out_n;

  wire [3:0]  running, fault, act_full, act_empty, rx_busy, rx_moves, rx_msb_was, edge_v, edge_level, set_timed, set_stuff, crc_v, crc_bit;
  wire [1:0]  x_t, r_t, rx_t;          // the threads that execute now, next, and now
  wire        act_v, act_two, act_bit, act_late, rx_start, rx_only, rx_gone, rx_msb, edge_pop, push_v, mail_take;
  wire [31:0] act_time, rx_first, push_data;
  wire [7:0]  act_mask, act_value;
  wire [5:0]  rx_count;
  wire [31:0] cursor;
  wire [127:0] rx_data, rx_left, edge_time;
  wire [23:0] rx_got;
  wire [95:0] s_period;
  wire [31:0] s_data;
  wire [23:0] s_clock;
  wire [27:0] s_timed;
  wire [11:0] s_code;
  wire [19:0] s_stuff;
  wire [79:0] s_high0, s_high1;
  wire [11:0] s_follow;
  wire [7:0]  y, slip_now, close_now, od, pp;
  wire [33:0] out;                     // the oldest word for the host, with its thread

  vn_host u_host (.clk(clk), .rst_n(rst), .sck(ui_in[0]), .mosi(ui_in[1]), .cs_n(ui_in[2]), .miso(uo_out[0]),
                  .mem_req(h_req), .mem_we(h_we), .mem_addr(h_addr), .wdata(h_wdata), .mem_gnt(h_gnt),
                  .mem_rvalid(|h_rd), .mem_rdata(h_rd[1] ? dmem_q : imem_q),
                  .reg_we(reg_we), .reg_addr(reg_addr), .reg_rdata(reg_rdata), .reg_read(reg_read), .between(h_idle),
                  .status({uo_out[1], mail_v != 4'd0, uo_out[7:6], running, out_n, out[33:32], 3'b101}));

  wire [3:0]  tm_edge, tm_level, tm_blur, lost_now, quiet;
  wire [31:0] tm_ago;

  // ---- pins as they were, in step with the edge timers
  reg [47:0] seen;                     // newest in the low byte
  always @(posedge clk or negedge rst) if (!rst) seen <= 48'hffffffffffff; else seen <= {seen[39:0], uio_in};
  wire [7:0] pins4 = seen[39:32], pins5 = seen[47:40];

  vn_core u_core (.clk(clk), .rst_n(rst), .now(now), .view(view), .imem_addr(i_addr), .imem_busy(imem_busy), .imem_word(imem_q),
      .dmem_en(d_en), .dmem_we(d_we), .dmem_addr(d_addr), .dmem_wdata(d_wdata), .dmem_rdata(dmem_q),
      .start(start), .stop(stop), .entry(entry), .running(running), .fault(fault),
      .ex_thread(x_t), .act_v(act_v), .act_time(act_time), .act_mask(act_mask), .act_value(act_value), .act_two(act_two),
      .act_bit(act_bit), .act_late(act_late), .act_full(act_full), .act_empty(act_empty),
      .rx_start(rx_start), .rx_first(rx_first), .rx_count(rx_count), .rx_busy(rx_busy), .rx_only(rx_only), .rx_gone(rx_gone),
      .rx_msb(rx_msb), .rx_thread(rx_t), .rx_data(rx_data[32*rx_t+:32]), .rx_left(rx_left[32*rx_t+:32]), .rx_moves(rx_moves[rx_t]),
      .rx_got(rx_got[6*rx_t+:5]), .rx_msb_was(rx_msb_was[rx_t]), .set_timed(set_timed), .set_stuff(set_stuff),
      .cursor(cursor), .rd_thread(r_t), .next_edge_v(edge_v[r_t]), .next_edge_level(edge_level[r_t]),
      .next_edge_time(edge_time[32*r_t+:32]), .edge_pop(edge_pop), .pins(pins5),
      .s_period(s_period), .s_data(s_data), .s_clock(s_clock), .s_timed(s_timed), .s_code(s_code), .s_high0(s_high0),
      .s_high1(s_high1), .s_stuff(s_stuff), .s_follow(s_follow), .crc_rx_v(crc_v), .crc_rx_bit(crc_bit),
      .push_v(push_v), .push_data(push_data), .push_full(out_n[2]), .mail_v(mail_v), .mail_data(mail), .mail_take(mail_take));

  vn_pins #(.PS(STEP_OUT)) u_pins (.clk(clk), .rst_n(rst), .now(now), .clear(start), .thread(x_t), .act_v(act_v),
      .act_time(act_time), .act_mask(act_mask), .act_value(act_value), .act_two(act_two), .act_bit(act_bit),
      .full(act_full), .empty(act_empty), .s_period(s_period), .s_data(s_data), .s_clock(s_clock), .s_code(s_code),
      .s_high0(s_high0), .s_high1(s_high1), .skew(skew), .half_steps(half_steps), .high(high), .y(y), .slip(slip_now), .close(close_now));

  generate for (g = 0; g < 4; g = g + 1) begin : g_rx
    wire d = loop[3] ? y[loop[2:0]] : uio_in[s_timed[7*g+:3]];
    vn_timer #(.PS(STEP_IN)) u_timer (.clk(clk), .rst_n(rst), .d(d), .step_len(step_len), .edge_v(tm_edge[g]),
        .edge_val(tm_level[g]), .ago(tm_ago[8*g+:8]), .blur(tm_blur[g]));
    vn_rx u_rx (.clk(clk), .rst_n(rst), .clear(start[g]), .view(view), .tm_edge(tm_edge[g]), .tm_level(tm_level[g]),
        .tm_ago(tm_ago[8*g+:8]), .pins(pins4), .enable(running[g]), .flush(set_timed[g]),
        .quiet(quiet[g]),
        .edge_pop(edge_pop && x_t == g[1:0]), .next_edge_v(edge_v[g]), .next_edge_level(edge_level[g]), .next_edge_time(edge_time[32*g+:32]),
        .lost(lost_now[g]), .start(rx_start && x_t == g[1:0]), .start_left(rx_first), .start_count(rx_count),
        .start_only(rx_only), .start_gone(rx_gone), .start_msb(rx_msb), .stuff_clear(set_stuff[g]), .busy(rx_busy[g]), .data(rx_data[32*g+:32]),
        .left(rx_left[32*g+:32]), .got(rx_got[6*g+:6]), .msb(rx_msb_was[g]), .moves(rx_moves[g]), .crc_v(crc_v[g]), .crc_bit(crc_bit[g]),
        .period(s_period[24*g+:24]), .timed(s_timed[7*g+:7]), .code(s_code[3*g+:3]),
        .stuff(s_stuff[5*g+:5]), .follow(s_follow[3*g+:3]));
  end endgenerate

  // A word leaves only if the status in front of the same frame has counted it, or the host could not know that it is one.
  reg  [2:0] told;
  wire out_pop = reg_read && reg_addr == 5'h04 && told != 3'd0;
  always @(posedge clk or negedge rst)
    if (!rst)         told <= 3'd0;
    else if (h_idle)  told <= out_n;
    else if (out_pop) told <= told - 3'd1;
  reg  [33:0] out_h;
  always @(posedge clk) out_h <= {x_t, push_data};
  vn_store #(.W(34)) u_out (.clk(clk), .rst_n(rst), .we(push_v ? 4'd1 << out_tail : 4'd0), .d({x_t, push_data}), .held(out_h), .q(out_q));
  assign out = out_q[34*out_head+:34];

  // ---- what the host sets. The host port's data register does not change for many clocks after a write.
  localparam [25:0] TYPICAL = {8'd128, 10'd429, 8'd152};    // the typical corner at 60 MHz, until calibrated
  wire [25:0] cal;
  wire [103:0] pin_set;
  wire is_entry = reg_we && reg_addr[4:2] == 3'b010, is_mail = reg_we && reg_addr[4:2] == 3'b011, is_pin = reg_we && reg_addr[4:3] == 2'b10;
  assign {high, step_len, half_steps} = cal ^ TYPICAL;
  vn_store #(.WORDS(1), .W(26), .SETTLE(1)) u_cal   (.clk(clk), .rst_n(rst), .we(reg_we && reg_addr == 5'h05), .d(reg_wdata[25:0] ^ TYPICAL),
      .held(reg_wdata[25:0] ^ TYPICAL), .q(cal));
  vn_store #(.WORDS(1), .W(4))  u_loop  (.clk(clk), .rst_n(rst), .we(reg_we && reg_addr == 5'h06), .d(reg_wdata[3:0]), .held(reg_wdata[3:0]), .q(loop));
  vn_store #(.WORDS(4), .W(9))  u_entry (.clk(clk), .rst_n(rst), .we(is_entry ? 4'd1 << reg_addr[1:0] : 4'd0), .d(reg_wdata[8:0]),
      .held(reg_wdata[8:0]), .q(entry));
  vn_store #(.WORDS(1), .W(32)) u_mail  (.clk(clk), .rst_n(rst), .we(is_mail), .d(reg_wdata), .held(reg_wdata), .q(mail));
  vn_store #(.WORDS(8), .W(13)) u_pin   (.clk(clk), .rst_n(rst), .we(is_pin ? 8'd1 << reg_addr[2:0] : 8'd0),
      .d({reg_wdata[18:8], reg_wdata[1:0]}), .held({reg_wdata[18:8], reg_wdata[1:0]}), .q(pin_set));
  generate for (g = 0; g < 8; g = g + 1) begin : g_set
    assign {skew[11*g+:11], mode[2*g+:2]} = pin_set[13*g+:13];
  end endgenerate

  wire [3:0] late_kept = late & ~(reg_we && reg_addr == 5'h02 ? reg_wdata[3:0] : 4'd0);
  always @(posedge clk or negedge rst)
    if (!rst) begin
      start <= 4'd0; stop <= 4'd0; late <= 4'd0; blur <= 4'd0; lost <= 4'd0; close <= 8'd0; mail_v <= 4'd0;
      late_time <= 32'd0; late_who <= 2'd0; out_n <= 3'd0; out_head <= 2'd0; out_tail <= 2'd0;
    end else begin
      start <= 4'd0;
      stop  <= 4'd0;
      out_n    <= out_n - {2'd0, out_pop} + {2'd0, push_v};
      out_head <= out_head + {1'd0, out_pop};
      out_tail <= out_tail + {1'd0, push_v};
      if (mail_take) mail_v[x_t] <= 1'b0;
      if (act_late && late_kept == 4'd0) begin late_time <= cursor; late_who <= x_t; end
      if (reg_we) casez (reg_addr)
        5'h01: begin start <= reg_wdata[3:0]; stop <= reg_wdata[7:4]; end
        5'b011??: mail_v <= 4'd1 << reg_addr[1:0];
        default: ;
      endcase
      late  <= late_kept | ({3'd0, act_late} << x_t);
      blur  <= (blur  & ~(reg_we && reg_addr == 5'h02 ? reg_wdata[7:4]   : 4'd0)) | (tm_blur & running & ~quiet & {s_timed[24], s_timed[17], s_timed[10], s_timed[3]});
      lost  <= (lost  & ~(reg_we && reg_addr == 5'h02 ? reg_wdata[11:8]  : 4'd0)) | lost_now;
      close <= (close & ~(reg_we && reg_addr == 5'h02 ? reg_wdata[19:12] : 8'd0)) | close_now | slip_now;
    end

  always @* casez (reg_addr)
    5'h00:    reg_rdata = 32'h564e5231;                 // "VNR1"
    5'h01:    reg_rdata = {24'd0, fault, running};
    5'h02:    reg_rdata = {10'd0, late_who, close, lost, blur, late};
    5'h04:    reg_rdata = out[31:0];
    5'h05:    reg_rdata = {6'd0, high, step_len, half_steps};
    5'h06:    reg_rdata = {28'd0, loop};
    5'b10???: reg_rdata = {13'd0, skew[11*reg_addr[2:0]+:11], 6'd0, mode[2*reg_addr[2:0]+:2]};
    5'h18:    reg_rdata = late_time;
    5'h1c:    reg_rdata = {8'd0, now};
    default:  reg_rdata = 32'd0;
  endcase

  // ---- pads. Mode 0: input, 1: push-pull, 2: open drain, 3: push-pull while the neighbour's output is high
  generate for (g = 0; g < 8; g = g + 1) begin : g_pad
    assign pp[g] = mode[2*g] && (!mode[2*g+1] || y[g ^ 1]);
    assign od[g] = mode[2*g+:2] == 2'd2;
    assign uio_out[g] = y[g] & ~od[g];
    assign uio_oe[g]  = pp[g] | (od[g] & ~y[g]);
  end endgenerate
  assign uo_out[1]   = out_n != 3'd0;
  assign uo_out[5:2] = running;
  assign uo_out[6]   = {close, lost, blur, late} != 20'd0;
  assign uo_out[7]   = fault != 4'd0;

  wire _unused = &{ena, ui_in[7:3], h_addr[9], 1'b0};
endmodule
