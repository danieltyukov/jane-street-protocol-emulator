# Vernier in ten minutes

Team Off the Clock, Daniel Tyukov

Vernier is a protocol emulator whose programs say at what time an edge has to happen, in steps of 1/256 clock. Hardware puts it there,
between two clock edges when needed. That makes the chip easy to reprogram, and it lets it measure how close to failure the device
at the other end is.

This page is the short version. Each section links to the long one.

## The problem

A protocol is a list of edges and the times they happen. On programmable I/O such as the PIO of an RP2040 an edge happens
when an instruction executes. Its position is then a whole number of clocks, and it depends on the code before it. Bit rates that do not divide the
clock need tricks, a branch has to be padded, and a change in one place moves the edges in another.

## An edge is a number

Every thread has a time T. `adv 50us` moves it, `pin 1, 1` asks for an edge at T, and the program goes on without waiting.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/edge_dark.svg">
  <img src="img/edge_light.svg" alt="An edge asked for at 2.73 clocks leaves on the falling clock edge at 2.5 and takes 17 delay steps more, so the pin changes at 2.73.">
</picture>

A register launches the edge on the last rising or falling clock edge before T, and a line of 63 delay steps with a selector adds the
rest. In the finished layout a step is 0.23 ns at the typical corner, where a clock is 16.7 ns. Three details make this work:

- **Two lines per pin, used in turn.** A line may only be retuned when no edge is inside it. A proof covers every sequence of requests.
- **The chip calibrates itself.** A step takes more than twice as long at the slow corner as at the fast one. A program sends edges
  to the chip's own edge timer and finds the length of a step, and also where the falling clock edge is, because no clock is high for exactly
  half of its period.
- **Nothing is late in silence.** An action that comes too late still happens and raises a flag, and the host can read which one it was.

Inputs work the same way in reverse: an edge arrives as the time it happened. A reply "3.2 us after the clock falls" is
`edge`, `adv 3200ns`, `pin`, and is exact however long the thread took to notice. [How it is built](architecture.md)

## What it is good for: finding the limits of a real device

Every pin has a register that shifts all its edges while the program runs unchanged. So any protocol program is also a
measurement. Move the data towards the clock until the device misreads, and you have the setup and hold time it really needs.

This is the SPI port of an audio codec, an ADAU1761, measured by the design on an FPGA with the ordinary SPI program:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/codec_spi_dark.svg">
  <img src="img/codec_spi_light.svg" alt="Map of right and wrong transfers over SPI clock rate and data timing. Transfers fail only in a band about 3 ns wide around the clock edge, at every rate from 5 to 10 MHz.">
</picture>

It fails in a band about 3 ns wide around the clock edge, at every rate. The data sheet asks for 5 ns on each side. The whole figure
is narrower than one clock of the design that measured it, so moving edges by whole clocks would show none of this.

In four seconds the chip fills in the codec's timing table. The values are the extremes of 20 runs on two builds of the FPGA:

| SPI port of the codec | Measured | Data sheet |
|---|---|---|
| Data valid before the rising clock edge | 1.9 to 3.0 ns | at least 5 ns |
| Data held after the rising clock edge | -0.9 to 0.0 ns | at least 5 ns |
| Select line low before the first rising edge | 1.8 to 2.5 ns | at least 5 ns |
| Select line low after the last rising edge | -2.7 to -1.2 ns | at least 10 ns |
| Answer after the falling clock edge | 5.6 to 7.8 ns | not in its timing table |

A negative time after the edge means that the line may change that long before the edge. The pins of the FPGA have different ways out,
so each pin first times its own edges, and the differences are taken out.

Nobody can say what the codec's true limits are, so the method was also tried where the answer is known. A CAN controller's registers say
when in a bit it looks at the bus. The chip finds that moment from outside, by moving one edge until the controller reads the other value.
It did so for 13 register settings, five times each, and was never more than 3.3 ns off. The controller is one of four in the processor side of the
FPGA's own Zynq. The chip has also exchanged CAN frames, UART characters, I2C and SPI transfers with them, as controller and as target.
In 100 arbitrations with the CAN controller the lower identifier won each time. [How](../fpga/README.md#four-more-controllers-and-a-known-answer)

The same codec has also been used for what it is made for. Two programs run at once, one on its SPI port and one on its I2S port, and the chip
plays a tone, records it again and turns the volume down meanwhile. Told to play 3, 6, 12 and 18 dB softer, the codec comes back 3.1 to 3.4,
5.9 to 6.3, 12.3 to 12.7 and 18.4 to 19.1 dB softer in ten runs. [Both measurements](../fpga/README.md#what-was-measured)

## Can it speak a protocol it was not designed for?

The hardware knows line codes, bit stuffing and checksums, and no protocol. There are 115 programs, from UART to a USB mouse at full speed, 10BASE-T
Ethernet and CAN FD with arbitration, and three facts say more than their number:

- The last 82 were written without changing the hardware for them.
- Five were not chosen by the author. The rules and the state of the hardware were committed first, then a public random number drew them
  from someone else's list. All five run in simulation, and so do the other 23 on that list. [The page about them](drawn.md) says what each leaves out.
- The programs are small. The middle one has 55 instructions, and 88 of the 115 need only one of the four threads.

[All programs, and who judges them](protocols.md)

## Why believe any of it

A test by the author of a design shares the author's mistakes. Most of the work went into tests that do not:

| Method | What it adds | What it found |
|---|---|---|
| Random programs on the RTL and on a model written from the instruction set page | 6,000 programs with a million edges, compared in clock, T, result and the time of every edge | a transfer that never ended, and a late edge that raised no flag |
| A second reading of the RTL against the page, without the model | model and RTL can misread the same sentence and agree | six defects while all random programs agreed, four of them in the model too |
| Decoders of the sigrok project | they know nothing of this chip | 65 signals have to read back word for word |
| Proofs of the edge placer and the latch storage | every sequence of requests, not a sample | six planted faults that no simulation noticed |
| The finished layout, with the delay of every cell and wire | the delay lines are real cells and no longer a model | a limit at the fast corner that no document mentioned |
| An FPGA and a chip made by others | no simulator | the clock was high for 43 % of its period, which moved edges by 2 ns |

Then the tests themselves were tested. A script broke the design in 2,190 places, one at a time: every operator, constant, condition and
assignment. Nobody chose the places, so nobody could choose easy ones. 42 do not compile, 1,848 make a test fail, and
300 change nothing that a program or the host could see, each with its reason written down. On the way this showed 19 holes in the tests. The chip was right
in all 19 cases, but no test would have said so if it had not been. [How it was verified](verification.md)

## What it cannot do

- **The steps in silicon are not known yet.** 0.23 ns is what the layout's extracted wires and the timing models give. The chip calibrates the length
  of a step, but not differences between neighbouring steps.
- **Tiny Tapeout's output path may jitter by a few ns**, more than a step. That is their estimate, and there is no measured silicon yet. A constant
  delay cancels when two pins are compared, and jitter averages out over repeated measurements, but a single edge at the pad will be less exact than
  inside the chip. The measurement above was made on an FPGA without that path.
- Bits shorter than about four clocks do not fit, nor buses of more than eight wires. The fastest signals tested are SPI at 15 MHz,
  USB at 12 Mbit/s and Ethernet at 10 Mbit/s, in simulation.
- I2C, SPI and I2S have met one real device outside the FPGA, the codec. CAN, UART, I2C and SPI have met the controllers of the Zynq, over wires inside
  that chip. Every other protocol is judged in simulation.

## The layout

It fills 8x4 tiles with 47,558 cells and two memories, meets 60 MHz at 1.08 V and 125 C, and passes all of Tiny Tapeout's checks.
What was scarce was horizontal wire. [The layout page](layout.md) tells which attempts failed and why.

## Try it

[The project's page](https://danieltyukov.github.io/jane-street-protocol-emulator/) places an edge on the real layout, lifts the metal off a delay line, and
runs all the programs in the browser. Change one, and shift an edge until the device misreads.
