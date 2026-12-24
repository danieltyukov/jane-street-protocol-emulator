// SPDX-License-Identifier: Apache-2.0
// Runs one program on the chip and writes down what happens, for run.py to compare with the model.
`timescale 1ns / 1ps
module tb;
  localparam real TCK = 16.668;
  reg clk = 0, rst_n = 0;
  wire [7:0] uo_out, uio_out, uio_oe;
  reg  [7:0] ext = 8'hff;
  wire [7:0] pad;
  genvar g;
  generate for (g = 0; g < 8; g = g + 1) assign pad[g] = uio_oe[g] ? uio_out[g] & ext[g] : ext[g]; endgenerate
  tt_um_danieltyukov_protocol_emulator dut (.ui_in(8'h04), .uo_out(uo_out), .uio_in(pad), .uio_out(uio_out),
      .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));

`ifdef FAR
  defparam dut.u_core.FAR = `FAR;                  // a short memory for a T long gone, so that short programs see it
`endif

  real zero = 0;                                   // when clock was 0
  reg  [23:0] base;                                // the chip's clock counter starts here, so that it can run over
  wire [23:0] clock = dut.now - base;
  always #(TCK / 2.0) clk = ~clk;

  reg [8*200-1:0] prog, stim, trace, data;
  integer f, s, i, cycles, got, w_pin, w_val, n;
  real    w_at;
  reg [35:0] entry;
  reg [3:0]  who;
  reg [103:0] pins;                                // per pin, from the lowest: skew (11 bits) and mode (2)
  integer    t_stop, t_start;                      // clocks in which the host stops some threads and starts some again
  reg [3:0]  stops, starts;
  function [31:0] units(input real t); units = $rtoi((t - zero) / TCK * 256.0 + 0.5); endfunction

  initial begin
    if (!$value$plusargs("prog=%s", prog) || !$value$plusargs("stim=%s", stim) || !$value$plusargs("trace=%s", trace)
        || !$value$plusargs("data=%s", data) || !$value$plusargs("cycles=%d", cycles)
        || !$value$plusargs("entry=%h", entry) || !$value$plusargs("who=%h", who)
        || !$value$plusargs("pins=%h", pins) || !$value$plusargs("t_stop=%d", t_stop)
        || !$value$plusargs("base=%d", base) || !$value$plusargs("stops=%h", stops) || !$value$plusargs("t_start=%d", t_start) || !$value$plusargs("starts=%h", starts)) $fatal(1, "missing argument");
    $readmemh(prog, dut.u_imem.mem);
    $readmemh(data, dut.u_dmem.mem);
    f = $fopen(trace, "w");
    #40 @(negedge clk) rst_n = 1;
    wait (dut.rst);
    @(posedge clk) zero = $realtime - TCK;         // clock became 1
    #1 dut.now = dut.now + base; dut.view = dut.view + base;
    dut.u_entry.r = entry; dut.u_pin.r = pins;
    while (clock != 24'd20) @(posedge clk) #1;
    dut.start = who;                               // cleared by the design at the next clock
    while (clock < cycles) begin
      @(posedge clk) #1;
      if (clock == t_stop)  dut.stop  = stops;
      if (clock == t_start) dut.start = starts;
    end
    $fwrite(f, "F %h %h %h %h\n", dut.late, dut.lost, dut.fault, dut.running);
    for (i = 0; i < 256; i = i + 1) $fwrite(f, "M %0d %h\n", i, dut.u_dmem.mem[i]);
    $fclose(f);
    $finish;
  end

  // The host leaves a word for some thread every 48 clocks, whether or not the last one was taken, and takes a word
  // out halfway between.
  reg         f_we = 0, f_read = 0;
  reg  [4:0]  f_addr = 0;
  reg  [31:0] f_word = 32'h2545f491;
  initial begin force dut.reg_we = f_we; force dut.reg_read = f_read; force dut.reg_addr = f_addr; force dut.h_wdata = f_word; end
  always @(posedge clk) if (zero > 0) begin
    #1 f_we = 0; f_read = 0;
    if (clock > 30 && clock % 48 == 0) begin
      f_word = f_word ^ f_word << 13; f_word = f_word ^ f_word >> 17; f_word = f_word ^ f_word << 5;
      f_we = 1; f_addr = {3'b011, f_word[9:8]};
      $fwrite(f, "W %0d %0d %h\n", clock, f_word[9:8], f_word);
    end
    if (clock % 48 == 24 && dut.told != 0) begin
      f_read = 1; f_addr = 5'h04;
      $fwrite(f, "O %0d %0d %h\n", clock, dut.out[33:32], dut.out[31:0]);
    end
  end

  initial begin                                    // outside levels: time in 1/256 clock, pin, level
    wait (zero > 0);
    s = $fopen(stim, "r");
    got = 3;
    while (got == 3) begin
      got = $fscanf(s, "%f %d %d", w_at, w_pin, w_val);
      if (got == 3) begin
        if (zero + w_at / 256.0 * TCK > $realtime) #(zero + w_at / 256.0 * TCK - $realtime);
        ext[w_pin] = w_val[0];
      end
    end
  end

  always @(negedge clk) if (zero > 0) begin
    if (dut.u_core.go)
      if (dut.u_core.op == 5'd8) $fwrite(f, "R %0d %0d %0d %h -\n", clock, dut.u_core.t, dut.u_core.pc[dut.u_core.t], dut.u_core.T);
      else $fwrite(f, "R %0d %0d %0d %h %h\n", clock, dut.u_core.t, dut.u_core.pc[dut.u_core.t],
                   dut.u_core.t_we ? dut.u_core.t_n : dut.u_core.T,
                   dut.u_core.w_en ? dut.u_core.w_d : dut.u_core.regs[32*{dut.u_core.t, dut.u_core.rd}+:32]);
    for (n = 0; n < 4; n = n + 1) if (dut.tm_edge[n])
      $fwrite(f, "E %0d %0d %h %b\n", clock + 1, n, {dut.now - 24'd4, 8'd0} - dut.tm_ago[8*n+:8], dut.tm_level[n]);
    if (dut.pins4 !== dut.pins5) $fwrite(f, "P %0d %h\n", clock + 1, dut.pins4);
  end
  always @(negedge clk) if (zero > 0) for (n = 0; n < 8; n = n + 1)
    begin
      if (dut.close_now[n]) $fwrite(f, "C %0d %0d\n", clock, n);
      if (dut.slip_now[n])  $fwrite(f, "S %0d %0d\n", clock, n);
    end
  generate for (g = 0; g < 8; g = g + 1) begin : g_y
    always @(dut.y[g]) if (zero > 0) $fwrite(f, "Y %0d %0d %b\n", units($realtime), g, dut.y[g]);
  end endgenerate
endmodule
