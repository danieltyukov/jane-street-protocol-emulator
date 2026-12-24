# Vernier on an FPGA

The same RTL runs on a PYNQ-Z2 (Zynq-7020), built with open tools. The delay lines are made of one lookup table per
step, 0.45 ns, instead of the chip's delay cells, and calibrate the same way. The clock is 40 MHz: the FPGA's logic
is slower than the chip's. A program is moved to it by changing its `.clock` line. That is enough for 249 of the 351
protocol tests on the reference model. The others are written for 60 MHz, such as Ethernet and SPI at 15 MHz.

| File | What it is |
|---|---|
| `build.sh` | Yosys, nextpnr-xilinx and Project X-Ray in a container, from the source list in `info.yaml` |
| `pynq_z2/` | Top level, pins, and the feedback cut that lets the tools accept a delay line |
| `bench.py` | Loads the bitstream, calibrates, and talks to the audio codec on the board |
| `margins.py` | Finds the codec's setup and hold limits at five clock rates, in 15 seconds |
| `limits.py` | Fills in the codec's SPI timing table: data, select line and answer, in three seconds |
| `shmoo.py` | The full map, 6,656 points in four minutes |
| `audio.py` | Plays a tone through the codec, records it, and turns the volume down over SPI meanwhile |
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
data sheet. An earlier build of the FPGA gave the same map except for 35 of the 6,656 points, all of them at the edges of the band.
`margins.py`, which looks for the limits in finer steps, found them between 6 and 10 MHz at most 0.4 ns before the edge and
1.5 to 2.7 ns after it. Three runs in a row agreed to within 0.1 ns.

**The codec's timing table, filled in by the chip.** `limits.py` finds four limits by trying, and one delay by noting the
times of the edges on two pins. It takes three seconds. These are the lowest and highest values of 20 runs:

| SPI port of the codec | Measured | Data sheet |
|---|---|---|
| Data valid before the rising clock edge | -0.1 to 0.0 ns | at least 5 ns |
| Data held after the rising clock edge | 1.5 to 1.6 ns | at least 5 ns |
| Select line low before the first rising edge | 0.9 to 1.1 ns | at least 5 ns |
| Select line low after the last rising edge | 1.2 ns | at least 10 ns |
| Answer after the falling clock edge | 7.8 to 8.7 ns | not in its timing table |

The data limits (here at 8 MHz) and the answer come from `programs/spi_controller.s` as it is. For the select line a small
program puts it 50 ns from the clock edge, and the skew register does the rest. A trial in which the chip could not place
an edge where it was asked to raises a flag, and the script stops. The data sheet is Rev. F, Table 7, and
[all 20 runs](results/codec_spi_limits.csv) are in this folder.

**Two buses at once.** `audio.py` runs `programs/spi_controller.s` and `programs/i2s_analyzer.s` side by side, three threads in
all. The first sets the codec's registers, the second plays a tone of its own making over I2S and records what comes back. No
cable was plugged in: the recording is the trace of the headphone output that crosses over to the line input inside the board,
100 dB below full scale. To show that it is the tone, the codec is told over SPI to play softer, by an amount the recording then
has to show. Lowest and highest values of ten runs, none of which raised a flag:

| Told over SPI | Recorded over I2S |
|---|---|
| no tone | -159 to -144 dB of full scale |
| tone | -103.8 to -103.7 dB |
| 3 dB softer | 3.1 to 3.4 dB softer |
| 6 dB softer | 5.9 to 6.3 dB softer |
| 12 dB softer | 12.3 to 12.7 dB softer |
| 18 dB softer | 18.4 to 19.1 dB softer |

This says that both programs work with a device made by others. It says little about the codec's sound, which takes a cable.
[All ten runs](results/codec_audio.csv) are in this folder.

**A mistimed write can go anywhere.** Its address is as likely to be misread as its data. In a second run of the map the
codec stopped answering over SPI at 5.8 MHz, and that run is not used here. It was back in its I2C mode with stray values in
many registers, and ignored its select line until register 0x403D was cleared over I2C. Expect the same from other devices,
and test on one that may be switched off.

**The absolute position** of the band, and with it each value in the table, includes the difference between the two pins' paths
through the FPGA, which the calibration does not see: a nanosecond or so. The width of the band does not depend on that.

**The calibration** on all eight pins gives 60 to 61 input steps and 52 to 57 output steps per clock, and finds that the
clock is high for 41 to 43 % of its period inside the FPGA. The worst edge is 1 to 2 ns away from the fitted line,
because the wires between lookup tables differ in length from step to step. On the chip the extracted wires give
0.14 ns.

## Doing it again

```sh
fpga/build.sh 22.500                                     # 900 / 22.5 = 40 MHz
python fpga/audio.py build/fpga-22.500/vernier.bit       # before the others, or after switching the board off and on
python fpga/margins.py 40
python fpga/shmoo.py 40 fpga/results/codec_spi_shmoo.csv
python fpga/limits.py
```

Set the boot jumper to JTAG and the power jumper to USB. The codec stays in SPI mode until it loses power, so run
the I2C part first after switching on.
