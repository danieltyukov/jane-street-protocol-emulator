# Vernier on an FPGA

The same RTL runs on a PYNQ-Z2 (Zynq-7020), built with open tools. The delay lines are made of one lookup table per
step, 0.45 to 0.49 ns, instead of the chip's delay cells, and calibrate the same way. The clock is 40 MHz: the FPGA's logic
is slower than the chip's. A program is moved to it by changing its `.clock` line. That is enough for 296 of the 420
protocol tests on the reference model. The others are written for 60 MHz, such as Ethernet and SPI at 15 MHz.

| File | What it is |
|---|---|
| `build.sh` | Yosys, nextpnr-xilinx and Project X-Ray in a container, from the source list in `info.yaml` |
| `pynq_z2/` | Top level, pins, and the feedback cut that lets the tools accept a delay line |
| `bench.py` | Loads the bitstream, calibrates, and talks to the audio codec on the board |
| `margins.py` | Finds the codec's setup and hold limits at five clock rates, in 15 seconds |
| `limits.py` | Fills in the codec's SPI timing table: data, select line and answer, in four seconds |
| `shmoo.py` | The full map, 6,656 points in five minutes |
| `audio.py` | Plays a tone through the codec, records it, and turns the volume down over SPI meanwhile |
| `zynq.py` | CAN, UART, I2C and SPI with the controllers in the processor side of the Zynq, in 20 seconds |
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
  The codec misreads when the data changes between about 3 ns before and 0.5 ns after its sampling clock edge.
  Its data sheet asks for 5 ns on each side.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/img/codec_spi_dark.svg">
  <img src="../docs/img/codec_spi_light.svg" alt="Map of right and wrong transfers over SPI clock rate and data timing. Transfers fail only in a band about 3 ns wide around the clock edge, at every rate from 5 to 10 MHz.">
</picture>

White gaps were not tested. This is one codec at room temperature, and no reason to ignore its
data sheet. In the map transfers fail from 2.8 ns before the edge to 0.5 ns after it. [Another build](results/codec_spi_shmoo_2.csv)
of the FPGA, measured from 5.0 to 6.6 MHz, gives 3.0 ns before to 0.9 ns after. `margins.py`, which looks for the limits in finer
steps at five clock rates, found the first one 1.8 to 3.0 ns before the edge and the second between 1.1 ns before and 0.6 ns after it,
on both builds.

**The codec's timing table, filled in by the chip.** `limits.py` finds four limits by trying, and one delay by noting the
times of the edges on two pins. These are the lowest and highest values of 20 runs:

| SPI port of the codec | Measured | Data sheet |
|---|---|---|
| Data valid before the rising clock edge | 1.9 to 3.0 ns | at least 5 ns |
| Data held after the rising clock edge | -0.9 to 0.0 ns | at least 5 ns |
| Select line low before the first rising edge | 1.8 to 2.5 ns | at least 5 ns |
| Select line low after the last rising edge | -2.7 to -1.2 ns | at least 10 ns |
| Answer after the falling clock edge | 5.6 to 7.8 ns | not in its timing table |

A negative time after the edge means that the line may change that long before the edge and the codec still reads what was there.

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

**A mistimed write can go anywhere.** Its address is as likely to be misread as its data. It can hit the register that switches
the codec's SPI port off, and then every later point of the map would fail for no fault of its timing. So `shmoo.py` writes
without skew after each clock rate. If that fails, it brings the codec back over I2C and measures the rate again. With the second
build that worked twice. The third time the codec answered on neither bus, which is why that map ends at 6.6 MHz. Expect the same
from other devices, and test on one that may be switched off.

**The way out of the FPGA** is longer for one pin than for another, by up to 2.6 ns and by another amount in every build. The
calibration cannot see that. So the scripts first have each pin time its own edges, out over the pad and back in, and take the
differences out of the results. The table holds ten runs each of two builds, in which the data pin is 2.0 ns ahead of the clock
pin and 0.9 ns behind it. No value differs by more than 1.5 ns between them. What stays in is the difference between the ways in,
which the chip cannot tell from the ways out.

**The calibration** on all eight pins gives 51 to 58 input steps and 51 to 56 output steps per clock in the two builds, and finds that
the clock is high for 41 to 43 % of its period inside the FPGA. The worst edge is 1.2 to 3.0 ns away from the fitted line,
because the wires between lookup tables differ in length from step to step. On the chip the extracted wires give
0.14 ns.

## Four more controllers, and a known answer

The processor side of the board's Zynq has CAN, UART, I2C and SPI controllers. They are finished silicon, made by others and used
in products. `zynq.py` sets their registers through the ARM debug port on the same USB cable, and no processor runs. The wires
between them and Vernier are inside the Zynq ([`zynq.v`](pynq_z2/zynq.v)), so this tests the protocols and their timing, not
cables or pads. All programs run unchanged at 40 MHz:

| Program | What happened |
|---|---|
| `can` at 500 kbit/s | 200 random frames each way, all right and all acknowledged, the controller's error counters stayed at 0 |
| `can` at 31 kbit/s | 100 times both started in the same bit. The lower identifier won each time, the loser stopped at the right bit, and its frame came next |
| `uart_tx`, `uart_rx` | 640 bytes each way at 115,741 baud, the controller's nearest rate. It still understands the chip when that is 4.5 % slower or 5.5 % faster |
| `i2c_controller` | 60 targets with random addresses written to and read |
| `i2c_memory` at 197 kHz | the controller wrote and read back 60 times |
| `spi_controller` at 1 and 4 MHz | 120 transfers of 8 bytes, both ways |
| `spi_flash` at 391 kHz | the controller identified and read it 60 times |
| `can`, `uart_tx`, `spi_controller` together | 150 rounds with all three running at once in the chip's four threads |

**Measuring something whose answer is known.** Nobody can say what the codec's true limits are. A CAN controller can: its registers say
when in a bit it looks at the bus. `zynq.py` finds the same moment from outside. It sends the controller frames in which one edge
moves step by step through its bit, and sees from the acknowledge which value was read. By the rules of CAN, a bit starts with the
time quantum in which the controller notices the edge, so it looks up to one quantum early and half a quantum early on average. That gives the
expected value. For 13 settings of the registers, each measured five times:

| Quantum | Set in the registers | Expected from outside | Measured |
|---|---|---|---|
| 100 ns | 1,200 ns | 1,150.0 ns | 1,150.6 to 1,153.3 ns |
| 100 ns | 1,300 ns | 1,250.0 ns | 1,250.1 to 1,252.9 ns |
| 100 ns | 1,400 ns | 1,350.0 ns | 1,350.6 to 1,352.9 ns |
| 100 ns | 1,500 ns | 1,450.0 ns | 1,450.1 to 1,452.9 ns |
| 100 ns | 1,600 ns | 1,550.0 ns | 1,550.1 to 1,553.3 ns |
| 100 ns | 1,700 ns | 1,650.0 ns | 1,650.1 to 1,652.9 ns |
| 125 ns | 1,000 ns | 937.5 ns | 938.2 to 939.6 ns |
| 125 ns | 1,125 ns | 1,062.5 ns | 1,063.3 to 1,064.3 ns |
| 125 ns | 1,250 ns | 1,187.5 ns | 1,188.8 to 1,189.7 ns |
| 125 ns | 1,375 ns | 1,312.5 ns | 1,313.2 to 1,314.0 ns |
| 125 ns | 1,500 ns | 1,437.5 ns | 1,438.7 to 1,439.5 ns |
| 125 ns | 1,625 ns | 1,562.5 ns | 1,563.7 to 1,564.4 ns |
| 125 ns | 1,750 ns | 1,687.5 ns | 1,688.1 to 1,689.3 ns |
No measurement is more than 3.3 ns off, an eighth of the 25 ns clock period of the design that made it. Each comes from trying the edge
in steps of 5 ns, 55 times each. [All 2,320 steps](results/can_sample_point.csv) are in this folder.

## Doing it again

```sh
fpga/build.sh 22.500                                     # 900 / 22.5 = 40 MHz
python fpga/audio.py build/fpga-22.500/vernier.bit       # before the others, or after switching the board off and on
python fpga/margins.py 40
python fpga/shmoo.py 40 fpga/results/codec_spi_shmoo.csv
python fpga/limits.py

DEFS=-DVN_ZYNQ XDC=fpga/pynq_z2/pins_zynq.xdc fpga/build.sh 22.500
python fpga/zynq.py build/fpga-22.500-pins_zynq/vernier.bit
python fpga/zynq.py fpga/results/can_sample_point.csv
```

Set the boot jumper to JTAG and the power jumper to USB. The codec stays in SPI mode until it loses power, so run
the I2C part first after switching on.

`build.sh` keeps each 4-way selector of the delay lines in one lookup table. Left to itself the synthesis merges them with their
neighbours, and then a pin can show a pulse of a few ns when its line is set for the next edge. The chip noticed that itself: its
inputs saw the pulses and raised the `blur` flag. With whole selectors 12,000 edges raise none. The chip's own layout has a
ready-made selector cell there.
