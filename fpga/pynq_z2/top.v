// SPDX-License-Identifier: Apache-2.0
// Vernier on a TUL PYNQ-Z2 (xc7z020clg400-1), exactly the RTL of the chip apart from the delay cells.
//
// Host port: JTAG user register 1, so the board's own USB cable is all it takes (tools/vernier/jtag.py).
// All eight protocol pins go to the ADAU1761 audio codec on the board, so nothing needs to be wired up:
//
//   p0  SCL,  or CCLK in SPI mode         p4  BCLK
//   p1  SDA,  or COUT (data from it)      p5  LRCLK
//   p2  ADDR0, or CLATCH (select)         p6  DAC_SDATA (to the codec)
//   p3  ADDR1, or CDATA (data to it)      p7  ADC_SDATA (from the codec)
//
// With VN_ZYNQ they go to controllers of the Zynq's processor side instead, which are finished silicon: see zynq.v.
`default_nettype none
`ifndef OUT_DIV
`define OUT_DIV 15.000
`endif
module top (
    input  wire       clk125,        // from the Ethernet PHY
`ifndef VN_ZYNQ
    inout  wire       codec_scl,
    inout  wire       codec_sda,
    output wire       codec_mclk,
    inout  wire       codec_bclk,
    inout  wire       codec_lrclk,
    inout  wire       codec_dac,
    inout  wire       codec_adc,
    inout  wire [1:0] codec_addr,
`endif
    output wire [3:0] led
);
  // 125 MHz / 5 * 36 = 900 MHz; / OUT_DIV for the chip (15.000 is 60 MHz), / 75 = 12 MHz for the codec
  wire fb, clk_raw, mclk_raw, clk, mclk, locked;
  MMCME2_ADV #(.BANDWIDTH("OPTIMIZED"), .COMPENSATION("ZHOLD"), .CLKIN1_PERIOD(8.000), .DIVCLK_DIVIDE(5),
               .CLKFBOUT_MULT_F(36.000), .CLKOUT0_DIVIDE_F(`OUT_DIV), .CLKOUT1_DIVIDE(75), .REF_JITTER1(0.010)) u_mmcm (
      .CLKIN1(clk125), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fb), .CLKFBOUT(fb), .CLKOUT0(clk_raw), .CLKOUT1(mclk_raw),
      .PSCLK(1'b0), .PSEN(1'b0), .PSINCDEC(1'b0), .DCLK(1'b0), .DEN(1'b0), .DWE(1'b0), .DADDR(7'd0), .DI(16'd0),
      .PWRDWN(1'b0), .RST(1'b0), .LOCKED(locked));
  BUFG u_clk  (.I(clk_raw), .O(clk));
  BUFG u_mclk (.I(mclk_raw), .O(mclk));
`ifndef VN_ZYNQ
  assign codec_mclk = mclk;
`endif

  wire sel, shift, tck, tdi, miso;
  BSCANE2 #(.JTAG_CHAIN(1)) u_jtag (.SEL(sel), .SHIFT(shift), .TCK(tck), .TDI(tdi), .TDO(miso), .CAPTURE(), .DRCK(),
                                    .RESET(), .RUNTEST(), .TMS(), .UPDATE());
  // The ARM debug port sits before the FPGA in the chain, so the first bit of every scan is its bypass bit and is
  // skipped. SHIFT changes on the falling edge of TCK: it is looked at on the rising one, and the select follows on
  // the next falling one, while the chip's SCK is low.
  reg        seen = 1'b0, begun = 1'b0;
  always @(posedge tck) seen  <= sel && shift;
  always @(negedge tck) begun <= seen;
  wire       cs_n = !(sel && shift && begun);
  wire [7:0] uo, uio_in, uio_out, uio_oe;
  tt_um_danieltyukov_protocol_emulator u_chip (.ui_in({5'd0, cs_n, tdi, tck && !cs_n}), .uo_out(uo), .uio_in(uio_in),
      .uio_out(uio_out), .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(locked));
  assign miso = uo[0];

`ifdef VN_ZYNQ
  zynq u_zynq (.level(uio_out | ~uio_oe), .bus(uio_in));
`else
  IOBUF u_p0 (.I(uio_out[0]), .T(!uio_oe[0]), .O(uio_in[0]), .IO(codec_scl));
  IOBUF u_p1 (.I(uio_out[1]), .T(!uio_oe[1]), .O(uio_in[1]), .IO(codec_sda));
  IOBUF u_p2 (.I(uio_out[2]), .T(!uio_oe[2]), .O(uio_in[2]), .IO(codec_addr[0]));
  IOBUF u_p3 (.I(uio_out[3]), .T(!uio_oe[3]), .O(uio_in[3]), .IO(codec_addr[1]));
  IOBUF u_p4 (.I(uio_out[4]), .T(!uio_oe[4]), .O(uio_in[4]), .IO(codec_bclk));
  IOBUF u_p5 (.I(uio_out[5]), .T(!uio_oe[5]), .O(uio_in[5]), .IO(codec_lrclk));
  IOBUF u_p6 (.I(uio_out[6]), .T(!uio_oe[6]), .O(uio_in[6]), .IO(codec_dac));
  IOBUF u_p7 (.I(uio_out[7]), .T(!uio_oe[7]), .O(uio_in[7]), .IO(codec_adc));
`endif
  assign led = {uo[7], uo[6], uo[2], locked};
endmodule
`default_nettype wire
