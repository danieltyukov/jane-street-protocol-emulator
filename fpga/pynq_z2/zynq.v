// SPDX-License-Identifier: Apache-2.0
// The other end of the wires for VN_ZYNQ: the CAN, UART, I2C and SPI controllers in the processor side of the Zynq. They
// are finished silicon by others, set up through the ARM debug port (fpga/zynq.py). No processor runs.
//
//   plug 0   p0 SCL, p1 SDA                                 plug 1   p0 the CAN bus, where every node hears itself
//   plug 2   the Zynq is the SPI controller:  p0 data to the chip, p1 clock, p2 data from it, p4 select
//   always   p2 UART to the Zynq, p3 UART from it (not with plug 2)
//            p5 SPI data to the Zynq, p6 clock, p7 select, p4 data from it (not with plug 2)
//
// Two bits of the Zynq's general-purpose port choose the plug. A wire that nobody drives is high.
`default_nettype none
`ifdef VN_ZYNQ
module zynq (
    input  wire [7:0] level,   // what the chip puts on its pins, 1 where it does not drive
    output wire [7:0] bus      // what is on the wires
);
  wire [63:0] gpio;
  wire can_tx, uart_tx, scl_o, scl_en, sda_o, sda_en, mosi, mosi_en, sck, sck_en, miso, miso_en, cs_en;
  wire [2:0] cs;
  wire [1:0] plug = gpio[1:0];
  wire i2c = plug == 2'd0, can = plug == 2'd1, master = plug == 2'd2;

  assign bus[0] = level[0] & (i2c ? scl_o | !scl_en : can ? can_tx : master ? mosi | !mosi_en : 1'b1);
  assign bus[1] = level[1] & (i2c ? sda_o | !sda_en : master ? sck | !sck_en : 1'b1);
  assign bus[2] = level[2];
  assign bus[3] = level[3] & (master | uart_tx);
  assign bus[4] = level[4] & (master ? cs[0] | !cs_en : miso | !miso_en);
  assign bus[7:5] = level[7:5];

  (* keep *) PS7 u_ps (
      .EMIOGPIOO(gpio),
      .EMIOCAN0PHYTX(can_tx), .EMIOCAN0PHYRX(!can | bus[0]),
      .EMIOUART0TX(uart_tx), .EMIOUART0RX(master | bus[2]),
      .EMIOUART0CTSN(1'b0), .EMIOUART0DSRN(1'b0), .EMIOUART0DCDN(1'b0), .EMIOUART0RIN(1'b1),
      .EMIOI2C0SCLO(scl_o), .EMIOI2C0SCLTN(scl_en), .EMIOI2C0SCLI(!i2c | bus[0]),
      .EMIOI2C0SDAO(sda_o), .EMIOI2C0SDATN(sda_en), .EMIOI2C0SDAI(!i2c | bus[1]),
      .EMIOSPI0MO(mosi), .EMIOSPI0MOTN(mosi_en), .EMIOSPI0MI(bus[2]),
      .EMIOSPI0SCLKO(sck), .EMIOSPI0SCLKTN(sck_en), .EMIOSPI0SCLKI(!master & bus[6]),
      .EMIOSPI0SO(miso), .EMIOSPI0STN(miso_en), .EMIOSPI0SI(bus[5]),
      .EMIOSPI0SSON(cs), .EMIOSPI0SSNTN(cs_en), .EMIOSPI0SSIN(master | bus[7]));
endmodule
`endif
`default_nettype wire
