// SPDX-License-Identifier: Apache-2.0
// A thread waits for a word from the host for longer than two times can be told apart, 0.14 s, and longer than the clock
// counter takes to run over, 0.28 s. `sync` must still see that T has passed. The bench moves the counter instead of waiting.
//
//        sync 20clk
//        pin 1, 0
//        pop r1
//        sync 20clk
//        pin 1, 1
//        halt
`timescale 1ns / 1ps
module tb_pause;
  parameter integer JUMPS = 1;                     // of an eighth of the counter's range, one in each of the thread's turns
  reg clk = 0, rst_n = 0;
  wire [7:0] uo, out, oe;
  integer i, after = 0;
  tt_um_danieltyukov_protocol_emulator dut (.ui_in(8'h04), .uo_out(uo), .uio_in(8'hff), .uio_out(out), .uio_oe(oe),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));
  always #8.333 clk = ~clk;
  initial begin
    dut.u_imem.mem[0] = 32'h60001400; dut.u_imem.mem[1] = 32'h78000100; dut.u_imem.mem[2] = 32'hd1000000;
    dut.u_imem.mem[3] = 32'h60001400; dut.u_imem.mem[4] = 32'h78000101; dut.u_imem.mem[5] = 32'h00000000;
    #50 rst_n = 1;
    repeat (20) @(posedge clk);
    #1 dut.start = 4'd1;
    repeat (100) @(posedge clk);
    if (dut.y[0] !== 1'b0) $display("FAIL the pin did not fall");
    for (i = 0; i < JUMPS; i = i + 1) begin
      repeat (4) @(posedge clk);
      #1 dut.now = dut.now + 24'h200000; dut.view = dut.view + 24'h200000;
    end
    repeat (8) @(posedge clk);
    #1 dut.mail_v = 4'd1;
    while (after < 60 && dut.y[0] === 1'b0) begin @(posedge clk); #1 after = after + 1; end
    $display("%s after a pause of %0d/8 of the counter's range the pin rises %0d clocks after the word",
             after > 20 && after < 40 ? "PASS" : "FAIL", JUMPS, after);
    $finish;
  end
endmodule
