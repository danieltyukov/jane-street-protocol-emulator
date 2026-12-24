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

  real zero = 0;                                   // when now was 0
  always #(TCK / 2.0) clk = ~clk;

  reg [8*200-1:0] prog, stim, trace, data;
  integer f, s, i, cycles, got, w_pin, w_val, n;
  real    w_at;
  reg [35:0] entry;
  reg [3:0]  who;
  reg [103:0] pins;                                // per pin, from the lowest: skew (11 bits) and mode (2)
  function [31:0] units(input real t); units = $rtoi((t - zero) / TCK * 256.0 + 0.5); endfunction

  initial begin
    if (!$value$plusargs("prog=%s", prog) || !$value$plusargs("stim=%s", stim) || !$value$plusargs("trace=%s", trace)
        || !$value$plusargs("data=%s", data) || !$value$plusargs("cycles=%d", cycles)
        || !$value$plusargs("entry=%h", entry) || !$value$plusargs("who=%h", who)
        || !$value$plusargs("pins=%h", pins)) $fatal(1, "missing argument");
    $readmemh(prog, dut.u_imem.mem);
    $readmemh(data, dut.u_dmem.mem);
    f = $fopen(trace, "w");
    #40 @(negedge clk) rst_n = 1;
    wait (dut.rst);
    @(posedge clk) zero = $realtime - TCK;         // now became 1
    #1 dut.u_entry.r = entry; dut.u_pin.r = pins;
    while (dut.now != 24'd20) @(posedge clk) #1;
    dut.start = who;                               // cleared by the design at the next clock
    while (dut.now < cycles) @(posedge clk) #1;
    $fwrite(f, "F %h %h %h %h\n", dut.late, dut.lost, dut.fault, dut.running);
    for (i = 0; i < 256; i = i + 1) $fwrite(f, "M %0d %h\n", i, dut.u_dmem.mem[i]);
    $fclose(f);
    $finish;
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
      if (dut.u_core.op == 5'd8) $fwrite(f, "R %0d %0d %0d %h -\n", dut.now, dut.u_core.t, dut.u_core.pc[dut.u_core.t], dut.u_core.T);
      else $fwrite(f, "R %0d %0d %0d %h %h\n", dut.now, dut.u_core.t, dut.u_core.pc[dut.u_core.t],
                   dut.u_core.t_we ? dut.u_core.t_n : dut.u_core.T,
                   dut.u_core.w_en ? dut.u_core.w_d : dut.u_core.regs[32*{dut.u_core.t, dut.u_core.rd}+:32]);
    for (n = 0; n < 4; n = n + 1) if (dut.tm_edge[n])
      $fwrite(f, "E %0d %0d %h %b\n", dut.now + 1, n, {dut.now - 24'd4, 8'd0} - dut.tm_ago[8*n+:8], dut.tm_level[n]);
    if (dut.pins4 !== dut.pins5) $fwrite(f, "P %0d %h\n", dut.now + 1, dut.pins4);
  end
  always @(negedge clk) if (zero > 0) for (n = 0; n < 8; n = n + 1)
    begin
      if (dut.close_now[n]) $fwrite(f, "C %0d %0d\n", dut.now, n);
      if (dut.slip_now[n])  $fwrite(f, "S %0d %0d\n", dut.now, n);
    end
  generate for (g = 0; g < 8; g = g + 1) begin : g_y
    always @(dut.y[g]) if (zero > 0) $fwrite(f, "Y %0d %0d %b\n", units($realtime), g, dut.y[g]);
  end endgenerate
endmodule
