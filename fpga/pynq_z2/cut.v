// SPDX-License-Identifier: Apache-2.0
// One bit through a DSP block without registers: P = C.
//
// nextpnr-xilinx has no timing exceptions and would hold the whole design to the 63 steps of a delay line in a row.
// It ends timing paths at a DSP block, so one of these in front of every line leaves the paths that matter.
// All it does to the signal is a constant delay, which the calibration takes out with the rest of the latency.
`default_nettype none
module vn_xc7_cut (input wire a, output wire x);
  /* verilator lint_off UNUSEDSIGNAL */
  wire [47:0] p;
  /* verilator lint_on UNUSEDSIGNAL */
  (* keep *) DSP48E1 #(.ACASCREG(0), .ADREG(0), .ALUMODEREG(0), .AREG(0), .BCASCREG(0), .BREG(0), .CARRYINREG(0),
      .CARRYINSELREG(0), .CREG(0), .DREG(0), .INMODEREG(0), .MREG(0), .OPMODEREG(0), .PREG(0), .USE_MULT("NONE")) u_dsp (
      .A(30'd0), .B(18'd0), .C({47'd0, a}), .D(25'd0), .P(p), .OPMODE(7'b0110000), .ALUMODE(4'd0), .INMODE(5'd0),
      .CARRYINSEL(3'd0), .CARRYIN(1'b0), .CARRYCASCIN(1'b0), .MULTSIGNIN(1'b0), .ACIN(30'd0), .BCIN(18'd0), .PCIN(48'd0),
      .CLK(1'b0), .CEA1(1'b0), .CEA2(1'b0), .CEAD(1'b0), .CEALUMODE(1'b0), .CEB1(1'b0), .CEB2(1'b0), .CEC(1'b0),
      .CECARRYIN(1'b0), .CECTRL(1'b0), .CED(1'b0), .CEINMODE(1'b0), .CEM(1'b0), .CEP(1'b0), .RSTA(1'b0),
      .RSTALLCARRYIN(1'b0), .RSTALUMODE(1'b0), .RSTB(1'b0), .RSTC(1'b0), .RSTCTRL(1'b0), .RSTD(1'b0), .RSTINMODE(1'b0),
      .RSTM(1'b0), .RSTP(1'b0));
  assign x = p[0];
endmodule
`default_nettype wire
