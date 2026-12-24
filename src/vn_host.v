// SPDX-License-Identifier: Apache-2.0
// Host port: an SPI target, mode 0, most significant bit first. Writes at up to a quarter of the clock, reads at
// up to an eighth, because MISO follows the falling edge of SCK three to four clocks later.
//
// A frame is 16 bits of header {write, 3'b0, address[11:0]}, then 32-bit words. A read has 8 idle bits between
// header and data. In the memories the address counts up with every word; at a register it stays.
// While the header goes in, the chip's status comes out, so a frame that stops after 16 bits is a quick poll.
//   0x000 - 0x1ff program memory (reachable while at least one thread is stopped)
//   0x400 - 0x4ff data memory
//   0x800 - 0x81f registers, see docs/info.md
`default_nettype none
module vn_host (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        sck,
    input  wire        mosi,
    input  wire        cs_n,
    output reg         miso,
    output reg         mem_req,        // held until mem_gnt
    output reg         mem_we,
    output wire [10:0] mem_addr,
    output reg  [31:0] wdata,
    input  wire        mem_gnt,
    input  wire        mem_rvalid,
    input  wire [31:0] mem_rdata,
    output reg         reg_we,
    output wire [4:0]  reg_addr,
    input  wire [31:0] reg_rdata,
    output reg         reg_read,       // a register has been read to its last bit
    output wire        between,        // no frame: the status is still being followed
    input  wire [15:0] status
);
  reg [2:0] k;
  reg [1:0] m, c;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin k <= 3'd0; c <= 2'b11; m <= 2'd0; end
    else        begin k <= {k[1:0], sck}; c <= {c[0], cs_n}; m <= {m[0], mosi}; end
  wire rise = k[2:1] == 2'b01 && !c[1], fall = k[2:1] == 2'b10 && !c[1], idle = c[1];

  assign between = idle;

  reg        head, write, gap;         // in the header; a write frame; in the idle byte
  reg [4:0]  n;
  reg [11:0] addr;
  reg [30:0] sh;
  reg [31:0] out, buffer;
  wire       is_reg = addr[11];
  assign mem_addr = addr[10:0];
  assign reg_addr = addr[4:0];
  wire [31:0] word = {sh, m[1]};
  wire [31:0] load = is_reg ? reg_rdata : buffer;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      head <= 1'b1; write <= 1'b0; gap <= 1'b0; n <= 5'd0; addr <= 12'd0; sh <= 31'd0; out <= 32'd0; buffer <= 32'd0;
      miso <= 1'b0; mem_req <= 1'b0; mem_we <= 1'b0; wdata <= 32'd0; reg_we <= 1'b0; reg_read <= 1'b0;
    end else begin
      reg_we <= 1'b0;
      reg_read <= 1'b0;
      if (mem_gnt) begin
        mem_req <= 1'b0;
        if (!is_reg) addr <= addr + 12'd1;
      end
      if (mem_rvalid) buffer <= mem_rdata;
      if (idle) begin
        head <= 1'b1; gap <= 1'b0; n <= 5'd0; miso <= status[15]; out <= {status[14:0], 17'd0};
        if (!mem_we) mem_req <= 1'b0;
      end else if (rise) begin
        sh <= word[30:0];
        n  <= n + 5'd1;
        if (head) begin
          if (n == 5'd15) begin
            head <= 1'b0; n <= 5'd0; write <= word[15]; gap <= !word[15]; addr <= word[11:0];
            mem_we <= word[15]; mem_req <= !word[15] && !word[11];
          end
        end else if (gap) begin
          if (n == 5'd7) begin gap <= 1'b0; n <= 5'd0; end
        end else begin
          if (write && n == 5'd31) begin wdata <= word; reg_we <= is_reg; mem_req <= !is_reg; end
          if (!write && n == 5'd31) reg_read <= is_reg;
          if (!write && n == 5'd15) mem_req <= !is_reg;      // the next word, half a word early
        end
      end else if (fall && (head || (!gap && !write))) begin
        miso <= (n == 5'd0 && !head) ? load[31] : out[31];
        out  <= (n == 5'd0 && !head) ? {load[30:0], 1'b0} : {out[30:0], 1'b0};
      end
    end
endmodule
`default_nettype wire
