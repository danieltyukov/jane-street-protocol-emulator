# Vernier on an FPGA

The same RTL runs on a PYNQ-Z2 (Zynq-7020), built with open tools. The delay lines are made of one lookup table per
step, 0.45 ns, instead of the chip's delay cells, and calibrate the same way. The clock is 40 MHz: the FPGA's logic
is slower than the chip's, and the programs only need another `.clock`.

| File | What it is |
|---|---|
| `build.sh` | Yosys, nextpnr-xilinx and Project X-Ray in a container, from the source list in `info.yaml` |
| `pynq_z2/` | Top level, pins, and the feedback cut that lets the tools accept a delay line |
| `bench.py` | Loads the bitstream, calibrates, and talks to the audio codec on the board |
| `margins.py` | Finds the codec's setup and hold limits at five clock rates, in 15 seconds |
| `shmoo.py` | The full map, 6,656 points in four minutes |
| `figure.py` | Draws the map |
| `results/` | What was measured |

The PC reaches the chip's host port through the FPGA's JTAG cable (`tools/vernier/jtag.py`), so one USB cable is all it
takes, plus a network cable because the board takes its clock from the Ethernet chip.

## What was measured

**The device** is the board's audio codec, an ADAU1761. It listens to I2C or SPI, and nothing in it was made for this
test.

- `programs/i2c_controller.s` writes a register of the codec and reads the value back.
- `programs/spi_controller.s` does the same over SPI, writing at up to 10 MHz, the codec's limit.
- With the SPI program running unchanged, the skew register of the data pin moves the data edge in steps of 0.78 ns.
  The codec misreads when the data changes between about 1 ns before and 2.5 ns after its sampling clock edge.
  Its data sheet asks for 5 ns on each side.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/img/codec_spi_dark.svg">
  <img src="../docs/img/codec_spi_light.svg" alt="Map of right and wrong transfers over SPI clock rate and data timing. Transfers fail only in a band about 3 ns wide around the clock edge, at every rate from 5 to 10 MHz.">
</picture>

White gaps next to the clock edge were not tested. This is one codec at room temperature, and no reason to ignore its
data sheet. The map was taken with an earlier build whose pin hardware is the same. With the final build `margins.py`
found limits inside the same band at 6 to 10 MHz: at most 0.9 ns before the edge and 0.7 to 1.9 ns after it.

**A mistimed write can go anywhere.** Its address is as likely to be misread as its data. In a second run of the map with the
final build the codec fell silent at 5.8 MHz, on every register and at every rate, and stayed so until its power was removed. That run is not
used here. Expect the same from other devices, and test on one that may be switched off.

**The absolute position** of the band includes the difference between the two pins' paths through the FPGA, which the
calibration does not see: a nanosecond or so. Its width does not depend on that.

**The calibration** on all eight pins gives 52 to 54 input steps and 53 to 57 output steps per clock, and finds that the
clock is high for 42 to 43 % of its period inside the FPGA. The worst edge is 1 to 2 ns away from the fitted line,
because the wires between lookup tables differ in length from step to step. On the chip the extracted wires give
0.14 ns.

## Doing it again

```sh
fpga/build.sh 22.500                                     # 900 / 22.5 = 40 MHz
python fpga/margins.py 40 build/fpga-22.500/vernier.bit
python fpga/shmoo.py 40 fpga/results/codec_spi_shmoo.csv
```

Set the boot jumper to JTAG and the power jumper to USB. The codec stays in SPI mode until it loses power, so run
the I2C part first after switching on.
