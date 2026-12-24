// SPDX-License-Identifier: Apache-2.0
// Single-port memories: IHP macros on the chip, block RAM or a plain model elsewhere.
// A read or a write starts at the clock edge; read data follows after it and holds until the next read.
`default_nettype none
module vn_imem (input wire clk, input wire en, input wire we, input wire [9:0] addr, input wire [31:0] din, output wire [31:0] dout);
`ifdef VN_CMOS5L
  RM_IHPSG13_1P_1024x32_c2_bm_bist u_ram (.A_CLK(clk), .A_MEN(en), .A_WEN(we), .A_REN(~we), .A_ADDR(addr), .A_DIN(din),
      .A_DLY(1'b1), .A_DOUT(dout), .A_BM(32'hffffffff), .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
      .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(10'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0));
`else
  reg [31:0] mem [0:1023];
  reg [31:0] q;
  always @(posedge clk) if (en) begin if (we) mem[addr] <= din; else q <= mem[addr]; end
  assign dout = q;
`endif
endmodule

module vn_dmem (input wire clk, input wire en, input wire we, input wire [7:0] addr, input wire [31:0] din, output wire [31:0] dout);
`ifdef VN_CMOS5L
  RM_IHPSG13_1P_256x32_c2_bm_bist u_ram (.A_CLK(clk), .A_MEN(en), .A_WEN(we), .A_REN(~we), .A_ADDR(addr), .A_DIN(din),
      .A_DLY(1'b1), .A_DOUT(dout), .A_BM(32'hffffffff), .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
      .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(8'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0));
`else
  reg [31:0] mem [0:255];
  reg [31:0] q;
  always @(posedge clk) if (en) begin if (we) mem[addr] <= din; else q <= mem[addr]; end
  assign dout = q;
`endif
endmodule
`default_nettype wire
