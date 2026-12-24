// SPDX-License-Identifier: Apache-2.0
// From queued actions to edges on eight pins.
//
// Every thread has a queue of three entries. Shortly before its time an entry moves on to the pins it names,
// where the pin's skew is added. Each pin holds up to four coming changes and hands them to its edge placer.
`default_nettype none
`timescale 1ns / 1ps
module vn_pins #(parameter integer PS = 220) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire [23:0]  now,
    input  wire [3:0]   clear,
    input  wire [1:0]   thread,
    input  wire         act_v,
    input  wire [31:0]  act_time,
    input  wire [7:0]   act_mask,
    input  wire [7:0]   act_value,
    input  wire         act_two,
    input  wire         act_bit,
    output wire [3:0]   full,
    output wire [3:0]   empty,
    input  wire [95:0]  s_period,
    input  wire [31:0]  s_data,
    input  wire [23:0]  s_clock,
    input  wire [11:0]  s_code,
    input  wire [79:0]  s_high0,
    input  wire [79:0]  s_high1,
    input  wire [87:0]  skew,           // signed, 1/256 clock, 11 bits per pin
    input  wire [7:0]   half_steps,
    input  wire [7:0]   high,
    output wire [7:0]   y,
    output wire [7:0]   slip,           // an edge leaves later than it was asked to
    output wire [7:0]   close           // an edge follows too soon for its delay line to be set
);
  localparam integer DEPTH = 3;
  localparam [23:0] AHEAD = 24'd9;      // clocks before its time an action leaves the thread's queue
  localparam [4:0]  PLACE = 5'd3;       // clocks from the placer's request to the edge

  wire [3:0]  want;                     // thread has an action for the pins now
  wire [31:0] w_mask, w_value;
  wire [51:0] w_time;                   // 5 bits of clocks and 8 of fraction are enough this close
  wire [7:0]  pin_full;
  reg  [3:0]  grant;

  genvar g, p;
  generate for (g = 0; g < 4; g = g + 1) begin : g_thread
    reg [49:0] q [0:DEPTH-1];
    reg [1:0]  used;
    reg        second;                  // the first half of the head entry is out
    wire       push = act_v && thread == g[1:0];
    wire [31:0] h_time;
    wire [7:0]  h_mask, h_value;
    wire        h_two, h_bit;
    assign {h_time, h_mask, h_value, h_two, h_bit} = q[0];
    wire [2:0] code   = s_code[3*g+:3];
    /* verilator lint_off UNUSEDSIGNAL */
    wire [7:0] dat    = s_data[8*g+:8];
    wire [23:0] period = s_period[24*g+:24];
    /* verilator lint_on UNUSEDSIGNAL */
    wire [5:0] sck    = s_clock[6*g+:6];
    wire [7:0] m_data = 8'd1 << dat[2:0], m_not = dat[7] ? 8'd1 << dat[6:4] : 8'd0;
    wire [7:0] m_sck  = sck[3] ? 8'd1 << sck[2:0] : 8'd0;
    wire       man = code == 3'd2, pwm = code == 3'd3;
    wire [31:0] off = pwm ? {12'd0, h_bit ? s_high1[20*g+:20] : s_high0[20*g+:20]} : {9'd0, period[23:1]};
    wire       lv = man & h_bit;
    /* verilator lint_off UNUSEDSIGNAL */
    wire [31:0] at = second ? h_time + off : h_time;
    wire [23:0] gap = at[31:8] - now;
    /* verilator lint_on UNUSEDSIGNAL */
    wire       near = gap[23] || gap <= AHEAD;
    assign want[g]           = used != 2'd0 && near;
    // An action whose clock has passed goes out at once. Its true time would not fit the pin queue's five bits.
    assign w_time[13*g+:13]  = {gap[23] ? now[4:0] : at[12:8], at[7:0]};
    assign w_mask[8*g+:8]    = !second ? h_mask : (m_sck | ((man || pwm) ? m_data | m_not : 8'd0));
    assign w_value[8*g+:8]   = !second ? h_value : (lv ? m_data : m_not) | ((sck[4] ^ sck[5]) ? 8'd0 : m_sck);
    assign full[g]  = used == DEPTH[1:0];
    assign empty[g] = used == 2'd0;
    wire pop = grant[g] && (second || !h_two);
    wire [1:0] left = used - {1'd0, pop};
    integer i;
    always @(posedge clk or negedge rst_n)
      if (!rst_n) begin used <= 2'd0; second <= 1'b0; end
      else if (clear[g]) begin used <= 2'd0; second <= 1'b0; end
      else begin
        used <= left + {1'd0, push};
        if (grant[g]) second <= h_two && !second;
      end
    always @(posedge clk or negedge rst_n)
      if (!rst_n) for (i = 0; i < DEPTH; i = i + 1) q[i] <= 50'd0;
      else for (i = 0; i < DEPTH; i = i + 1)
        if (push && left == i[1:0])   q[i] <= {act_time, act_mask, act_value, act_two, act_bit};
        else if (pop && i < DEPTH-1)  q[i] <= q[i < DEPTH-1 ? i + 1 : i];
  end endgenerate

  // A thread's action goes to all its pins at once, or waits if a lower thread wants one of them or one is full.
  reg [7:0] taken;
  integer   n;
  always @* begin
    taken = pin_full;
    for (n = 0; n < 4; n = n + 1) begin
      grant[n] = want[n] && ((w_mask[8*n+:8] & taken) == 8'd0);
      if (want[n]) taken = taken | w_mask[8*n+:8];
    end
  end

  generate for (p = 0; p < 8; p = p + 1) begin : g_pin
    reg         in_v, in_val;
    reg  [12:0] in_time;
    integer     k;
    always @* begin
      in_v = 1'b0; in_val = 1'b0; in_time = 13'd0;
      for (k = 0; k < 4; k = k + 1)
        if (grant[k] && w_mask[8*k+p]) begin
          in_v = 1'b1; in_val = in_val | w_value[8*k+p]; in_time = in_time | w_time[13*k+:13];
        end
    end
    wire [12:0] shifted = in_time + {{2{skew[11*p+10]}}, skew[11*p+:11]};
    reg  [13:0] f [0:3];
    reg  [2:0]  cnt;
    wire [4:0]  togo = f[0][13:9] - now[4:0] - PLACE;
    wire        fire = cnt != 3'd0 && (togo[4] || togo == 5'd0);
    wire [2:0]  rest = cnt - {2'd0, fire};
    assign pin_full[p] = cnt[2];
    reg         was;                 // a late action that changes nothing is no late edge
    assign slip[p] = fire && togo[4] && f[0][0] != was;
    integer j;
    always @(posedge clk or negedge rst_n)
      if (!rst_n) begin cnt <= 3'd0; was <= 1'b1; end
      else begin cnt <= rest + {2'd0, in_v}; if (fire) was <= f[0][0]; end
    always @(posedge clk or negedge rst_n)
      if (!rst_n) for (j = 0; j < 4; j = j + 1) f[j] <= 14'd0;
      else for (j = 0; j < 4; j = j + 1)
        if (in_v && rest == j[2:0]) f[j] <= {shifted, in_val};
        else if (fire && j < 3)     f[j] <= f[j < 3 ? j + 1 : 3];
    vn_placer #(.PS(PS)) u_pl (.clk(clk), .rst_n(rst_n), .ev(fire), .val(f[0][0]), .frac(f[0][8:1]),
                               .half_steps(half_steps), .high(high), .y(y[p]), .close(close[p]));
  end endgenerate
endmodule
`default_nettype wire
