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

  reg [23:0] now;
  always @(posedge clk or negedge rst_n) if (!rst_n) now <= 24'd0; else now <= now + 24'd1;

  // ---- memories, shared with the host
  wire        h_req, h_we, h_gnt, reg_we, reg_read, imem_busy, d_en, d_we;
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
  always @(posedge clk or negedge rst_n) if (!rst_n) h_rd <= 2'd0; else h_rd <= {h_dmem && !h_we, h_imem && !h_we};
  vn_imem u_imem (.clk(clk), .en(imem_busy || h_imem), .we(h_imem && h_we), .addr(imem_busy ? i_addr : h_addr[8:0]),
                  .din(h_wdata), .dout(imem_q));
  vn_dmem u_dmem (.clk(clk), .en(d_en || h_dmem), .we(d_en ? d_we : h_we && h_dmem), .addr(d_en ? d_addr : h_addr[7:0]),
                  .din(d_en ? d_wdata : h_wdata), .dout(dmem_q));
  vn_host u_host (.clk(clk), .rst_n(rst_n), .sck(ui_in[0]), .mosi(ui_in[1]), .cs_n(ui_in[2]), .miso(uo_out[0]),
                  .mem_req(h_req), .mem_we(h_we), .mem_addr(h_addr), .wdata(h_wdata), .mem_gnt(h_gnt),
                  .mem_rvalid(|h_rd), .mem_rdata(h_rd[1] ? dmem_q : imem_q),
                  .reg_we(reg_we), .reg_addr(reg_addr), .reg_rdata(reg_rdata), .reg_read(reg_read));

  // ---- registers
  reg  [35:0] entry;
  reg  [3:0]  start, stop, late, blur, lost, mail_v;
  reg  [7:0]  close;
  reg  [31:0] mail, late_time;         // one word on its way to a thread; T of the first late action
  reg  [1:0]  late_who;
  reg  [15:0] mode;
  reg  [87:0] skew;
  reg  [7:0]  half_steps;
  reg  [9:0]  step_len;
  reg  [1:0]  cal_src, cal_timer;      // what the timers listen to; which timer is averaged
  reg  [2:0]  cal_pin;
  reg  [8:0]  cal_n;
  reg  [15:0] cal_sum;
  reg  [33:0] out_q [0:3];             // words for the host, with the thread they come from
  reg  [2:0]  out_n;

  wire [3:0]  running, fault, act_full, act_empty, rx_busy, rx_moves, rx_msb_was, edge_v, edge_level, set_timed, set_stuff, crc_v, crc_bit;
  wire [1:0]  x_t;
  wire        act_v, act_two, act_bit, act_late, rx_start, rx_only, rx_msb, edge_pop, push_v, mail_take;
  wire [31:0] act_time, rx_time, push_data;
  wire [7:0]  act_mask, act_value;
  wire [5:0]  rx_count;
  wire [31:0] cursor;
  wire [127:0] rx_data, rx_next, edge_time;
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
  wire [3:0]  tm_edge, tm_level, tm_blur, lost_now, quiet;
  wire [31:0] tm_ago;
  wire [27:0] tm_steps;

  // ---- pins as they were, in step with the edge timers
  reg [47:0] seen;                     // newest in the low byte
  always @(posedge clk or negedge rst_n) if (!rst_n) seen <= 48'hffffffffffff; else seen <= {seen[39:0], uio_in};
  wire [7:0] pins4 = seen[39:32], pins5 = seen[47:40];

  vn_core u_core (.clk(clk), .rst_n(rst_n), .now(now), .imem_addr(i_addr), .imem_busy(imem_busy), .imem_word(imem_q),
      .dmem_en(d_en), .dmem_we(d_we), .dmem_addr(d_addr), .dmem_wdata(d_wdata), .dmem_rdata(dmem_q),
      .start(start), .stop(stop), .entry(entry), .running(running), .fault(fault),
      .ex_thread(x_t), .act_v(act_v), .act_time(act_time), .act_mask(act_mask), .act_value(act_value), .act_two(act_two),
      .act_bit(act_bit), .act_late(act_late), .act_full(act_full), .act_empty(act_empty),
      .rx_start(rx_start), .rx_time(rx_time), .rx_count(rx_count), .rx_busy(rx_busy), .rx_only(rx_only),
      .rx_msb(rx_msb), .rx_data(rx_data[32*x_t+:32]), .rx_next(rx_next[32*x_t+:32]), .rx_moves(rx_moves[x_t]),
      .rx_got(rx_got[6*x_t+:5]), .rx_msb_was(rx_msb_was[x_t]), .set_timed(set_timed), .set_stuff(set_stuff),
      .cursor(cursor), .edge_v(edge_v[x_t]), .edge_level(edge_level[x_t]), .edge_time(edge_time[32*x_t+:32]), .edge_pop(edge_pop), .pins(pins5),
      .s_period(s_period), .s_data(s_data), .s_clock(s_clock), .s_timed(s_timed), .s_code(s_code), .s_high0(s_high0),
      .s_high1(s_high1), .s_stuff(s_stuff), .s_follow(s_follow), .crc_rx_v(crc_v), .crc_rx_bit(crc_bit),
      .push_v(push_v), .push_data(push_data), .push_full(out_n[2]), .mail_v(mail_v), .mail_data(mail), .mail_take(mail_take));

  vn_pins #(.PS(STEP_OUT)) u_pins (.clk(clk), .rst_n(rst_n), .now(now), .clear(start), .thread(x_t), .act_v(act_v),
      .act_time(act_time), .act_mask(act_mask), .act_value(act_value), .act_two(act_two), .act_bit(act_bit),
      .full(act_full), .empty(act_empty), .s_period(s_period), .s_data(s_data), .s_clock(s_clock), .s_code(s_code),
      .s_high0(s_high0), .s_high1(s_high1), .skew(skew), .half_steps(half_steps), .y(y), .slip(slip_now), .close(close_now));

  // Calibration: a signal that changes exactly at every eighth clock edge, or a pin's own placer.
  reg [3:0] beat;
  always @(posedge clk or negedge rst_n) if (!rst_n) beat <= 4'd0; else beat <= beat + 4'd1;

  generate for (g = 0; g < 4; g = g + 1) begin : g_rx
    wire d = cal_src[1] ? y[cal_pin] : cal_src[0] ? beat[3] : uio_in[s_timed[7*g+:3]];
    vn_timer #(.PS(STEP_IN)) u_timer (.clk(clk), .rst_n(rst_n), .d(d), .step_len(step_len), .edge_v(tm_edge[g]),
        .edge_val(tm_level[g]), .ago(tm_ago[8*g+:8]), .blur(tm_blur[g]), .steps(tm_steps[7*g+:7]));
    vn_rx u_rx (.clk(clk), .rst_n(rst_n), .clear(start[g]), .now(now), .tm_edge(tm_edge[g]), .tm_level(tm_level[g]),
        .tm_ago(tm_ago[8*g+:8]), .pins(pins4), .enable(running[g]), .flush(set_timed[g]),
        .quiet(quiet[g]),
        .edge_pop(edge_pop && x_t == g[1:0]), .edge_v(edge_v[g]), .edge_level(edge_level[g]), .edge_time(edge_time[32*g+:32]),
        .lost(lost_now[g]), .start(rx_start && x_t == g[1:0]), .start_time(rx_time), .start_count(rx_count),
        .start_only(rx_only), .start_msb(rx_msb), .stuff_clear(set_stuff[g]), .busy(rx_busy[g]), .data(rx_data[32*g+:32]),
        .next(rx_next[32*g+:32]), .got(rx_got[6*g+:6]), .msb(rx_msb_was[g]), .moves(rx_moves[g]), .crc_v(crc_v[g]), .crc_bit(crc_bit[g]),
        .period(s_period[24*g+:24]), .timed(s_timed[7*g+:7]), .code(s_code[3*g+:3]),
        .stuff(s_stuff[5*g+:5]), .follow(s_follow[3*g+:3]));
  end endgenerate

  wire out_pop = reg_read && reg_addr == 5'h04 && out_n != 3'd0;
  wire [2:0] out_left = out_n - {2'd0, out_pop};
  integer i;
  always @(posedge clk)
    for (i = 0; i < 4; i = i + 1)
      if (push_v && out_left == i[2:0]) out_q[i] <= {x_t, push_data};
      else if (out_pop && i < 3)        out_q[i] <= out_q[i < 3 ? i + 1 : 3];

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      entry <= 36'd0; start <= 4'd0; stop <= 4'd0; late <= 4'd0; blur <= 4'd0; lost <= 4'd0; close <= 8'd0; mail_v <= 4'd0;
      mail <= 32'd0; late_time <= 32'd0; late_who <= 2'd0; mode <= 16'd0; skew <= 88'd0; out_n <= 3'd0;
      half_steps <= 8'd152; step_len <= 10'd429;        // the typical corner at 60 MHz, until calibrated
      cal_src <= 2'd0; cal_timer <= 2'd0; cal_pin <= 3'd0; cal_n <= 9'd256; cal_sum <= 16'd0;
    end else begin
      start <= 4'd0;
      stop  <= 4'd0;
      out_n <= out_left + {2'd0, push_v};
      if (mail_take) mail_v[x_t] <= 1'b0;
      if (tm_edge[cal_timer] && !cal_n[8]) begin cal_n <= cal_n + 9'd1; cal_sum <= cal_sum + {9'd0, tm_steps[7*cal_timer+:7]}; end
      if (act_late && late == 4'd0) begin late_time <= cursor; late_who <= x_t; end
      if (reg_we) casez (reg_addr)
        5'h01: begin start <= reg_wdata[3:0]; stop <= reg_wdata[7:4]; end
        5'h05: begin half_steps <= reg_wdata[7:0]; step_len <= reg_wdata[17:8]; end
        5'h06: begin {cal_pin, cal_timer, cal_src} <= reg_wdata[6:0]; cal_n <= 9'd0; cal_sum <= 16'd0; end
        5'b010??: entry[9*reg_addr[1:0]+:9] <= reg_wdata[8:0];
        5'b011??: begin mail <= reg_wdata; mail_v <= 4'd1 << reg_addr[1:0]; end
        5'b10???: begin mode[2*reg_addr[2:0]+:2] <= reg_wdata[1:0]; skew[11*reg_addr[2:0]+:11] <= reg_wdata[18:8]; end
        default: ;
      endcase
      late  <= (late  & ~(reg_we && reg_addr == 5'h02 ? reg_wdata[3:0]   : 4'd0)) | ({3'd0, act_late} << x_t);
      blur  <= (blur  & ~(reg_we && reg_addr == 5'h02 ? reg_wdata[7:4]   : 4'd0)) | (tm_blur & running & ~quiet & {s_timed[24], s_timed[17], s_timed[10], s_timed[3]});
      lost  <= (lost  & ~(reg_we && reg_addr == 5'h02 ? reg_wdata[11:8]  : 4'd0)) | lost_now;
      close <= (close & ~(reg_we && reg_addr == 5'h02 ? reg_wdata[19:12] : 8'd0)) | close_now | slip_now;
    end

  always @* casez (reg_addr)
    5'h00:    reg_rdata = 32'h564e5231;                 // "VNR1"
    5'h01:    reg_rdata = {24'd0, fault, running};
    5'h02:    reg_rdata = {10'd0, late_who, close, lost, blur, late};
    5'h03:    reg_rdata = {23'd0, mail_v, out_q[0][33:32], out_n};
    5'h04:    reg_rdata = out_q[0][31:0];
    5'h05:    reg_rdata = {14'd0, step_len, half_steps};
    5'h07:    reg_rdata = {7'd0, cal_n, cal_sum};
    5'b10???: reg_rdata = {13'd0, skew[11*reg_addr[2:0]+:11], 6'd0, mode[2*reg_addr[2:0]+:2]};
    5'h18:    reg_rdata = late_time;
    5'h1c:    reg_rdata = {8'd0, now};
    default:  reg_rdata = 32'd0;
  endcase

  // ---- pads. Mode 0: input, 1: push-pull, 2: open drain
  generate for (g = 0; g < 8; g = g + 1) begin : g_pad
    assign pp[g] = mode[2*g+:2] == 2'd1;
    assign od[g] = mode[2*g+:2] == 2'd2;
    assign uio_out[g] = y[g] & ~od[g];
    assign uio_oe[g]  = pp[g] | (od[g] & ~y[g]);
  end endgenerate
  assign uo_out[1]   = out_n != 3'd0 || fault != 4'd0;
  assign uo_out[5:2] = running;
  assign uo_out[6]   = {close, lost, blur, late} != 20'd0;
  assign uo_out[7]   = fault != 4'd0;

  wire _unused = &{ena, ui_in[7:3], h_addr[9], 1'b0};
endmodule
