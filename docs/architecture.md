# Vernier: architecture

Status: design of 24 December 2026. Nothing below is built yet unless it says so. Numbers marked
"pre-layout" come from the cell library's timing models without wires.

## The idea

A protocol is a list of edges and the times they happen. On most programmable I/O engines time is a side
effect: an edge happens when an instruction executes, so its position is a whole number of clock cycles and
depends on the code around it.

On Vernier time is a number. A program says "drive this pin low at time T", where T counts clock cycles in
1/256 steps. The request waits in a queue, and hardware places the edge at T, between clock edges when
needed. Inputs work the same way in reverse: an edge arrives as a number, the time it happened.

Two things follow:

1. **Any bit rate, without accumulated error.** 115200 baud at 60 MHz is 520.83 cycles per bit. The program
   adds 520.83, not 521.
2. **The chip can measure the device it talks to.** Every pin has a skew register that shifts all its edges.
   Sweeping it while an unchanged program runs shows how much setup and hold time the other device really
   needs, for any protocol, in steps well below a clock cycle.

## Blocks

| Block | What it does |
|---|---|
| Four threads | One pipeline, one instruction per thread every four clocks. 32-bit registers, times in 24.8 fixed point |
| Program memory | One 1024 x 32 SRAM macro, shared, loaded by the host |
| Data memory | One 256 x 32 SRAM macro for buffers and results |
| Event queues | One per thread. Each entry is a time and a pin action |
| Bit engine | One per thread. Shifts bits out or in at a fractional period, with line coding, bit stuffing and a programmable CRC |
| Edge placer | One per protocol pin. Turns the fraction of T into a delay |
| Edge timer | Four, each connectable to any protocol pin. Turns an input edge into a time |
| Host port | SPI target: load, start, stop, read results, set skew |

Pins: the eight bidirectional pins are the protocol pins. Three inputs and two outputs form the host port with
its interrupt. The remaining five inputs and six outputs are ordinary pins at clock resolution.

## How a thread keeps time

Each thread has a time cursor T.

- `adv d` moves T forward by d. It does not wait.
- `pin` queues a pin action at T. The thread continues at once and waits only if the queue is full.
- `edge` waits for an input edge, returns its time, and can set T to it. A reply "3.2 us after the clock
  falls" is then exact, however long the thread took to notice the edge.
- `send` and `recv` hand a word to the bit engine, starting at T, and move T past it.

If an action is queued too late to happen on time, it is never done late in silence: the thread's late flag is
set and the host can read which action it was.

## Placing an edge between clock cycles

A register launches the edge on the nearest earlier rising or falling clock edge. A line of 64 delay steps and a
selector add the rest, less than half a clock.

| Corner | Mean step | Line span | Half a clock at 60 MHz |
|---|---|---|---|
| fast, 1.32 V, -40 C | 0.15 ns | 9.4 ns | 8.3 ns |
| typical, 1.20 V, 25 C | 0.22 ns | 13.9 ns | 8.3 ns |
| slow, 1.08 V, 125 C | 0.35 ns | 21.8 ns | 8.3 ns |

(Pre-layout, static timing analysis.)

- **Every step inverts.** With non-inverting steps a rising and a falling edge drift apart by about 1 ns along
  the line at the typical corner. With inverting steps each edge alternates polarity and the difference stays
  within 0.13 ns.
- **Odd taps are inverted again before the selector**, so all selector inputs agree once the line has settled
  and changing the selection does not disturb the pin. To be confirmed at transistor level.
- **Two lines per pin, used in turn and combined with XOR**, because a line can only be retuned when no edge is
  travelling through it.

## Timing an input edge

The input runs down the same kind of line, and 64 registers sample every step at once. The number of steps the
edge has passed is the time since it arrived.

## Calibration

The step delay varies more than two to one with voltage, temperature and process, so no fixed table would do.
The chip times its own clock through each line and derives the number of steps per clock period. Host software
can refine this per step from many edges at random phases.

The output path outside the design adds a delay we cannot control. Tiny Tapeout estimates about 10 ns for the
round trip and a few ns of jitter on outputs, with no measured silicon yet. A fixed delay cancels when two pins
are compared; jitter is reduced by averaging repeated measurements. What remains will be measured and
reported, not assumed.

## How it will be verified

- A reference model written from this document, compared with the RTL on random programs.
- Protocol tests judged by independent decoders and device models, not by our own receiver.
- Formal proofs for the claims that matter most: events leave in order, none is late without the flag, and a
  line is never retuned while an edge is inside it.
- Transistor-level simulation of the delay line and selector.
- The full test suite again on the routed netlist, with extracted delays.
- An FPGA build of the same RTL on a PYNQ-Z2, driving the board's audio codec over I2C as the first real device.
- After the design is frozen, protocols picked by a public random draw and written without changing the hardware.
