# Vernier: architecture

## The idea

A protocol is a list of edges and the times they happen. On the programmable I/O of a
microcontroller, such as the PIO of an RP2040, time is a side effect: an edge happens when an instruction executes, so its
position is a whole number of clock cycles and depends on the code around it.

On Vernier time is a number. A program says "drive this pin low at time T", where T counts clock cycles in steps
of 1/256. The request waits in a queue, and hardware places the edge at T, between two clock edges when
needed. Inputs work the same way in reverse: an edge arrives as a number, the time it happened.

Two things follow:

1. **Bit rates need not divide the clock.** 115200 baud at 60 MHz is 520.83 cycles per bit. The program
   adds 520.83, not 521, which leaves the rate 2.5 parts per million off.
2. **The chip can measure the device it talks to.** Every pin has a skew register that shifts all its edges.
   Sweeping it while an unchanged program runs shows how much setup and hold time the other device really
   needs, for any protocol, in steps well below a clock cycle.

## Blocks

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="img/blocks_dark.svg">
  <img src="img/blocks_light.svg" alt="Block diagram. Programs in instruction memory run on four threads. Their timed actions go through the pin stage to eight edge placers and the pins. Four edge timers send the times of input edges back to the threads.">
</picture>

| Block | File | What it does |
|---|---|---|
| Four threads | `vn_core.v` | One pipeline that takes the threads in turn, so each runs one instruction every four clocks and none can disturb another's timing. Only a pin they share can hold one up, and that raises a flag |
| Bit engine, sending | `vn_core.v`, `vn_pins.v` | Turns `send` into one timed action per bit: line codes, a clock pin, bit stuffing, CRC |
| Bit engine, receiving | `vn_rx.v` | Samples at computed times, follows the sender's clock, removes stuffed bits, feeds the CRC. Holds the queue of timed edges |
| Pin stage | `vn_pins.v` | A queue of three actions per thread, merged into one queue of four edges per pin, where the skew is added |
| Edge placer | `vn_placer.v`, `vn_line.v` | One per pin. Turns the fraction of T into a clock edge and a delay |
| Edge timer | `vn_timer.v` | One per thread, connectable to any pin. Turns an input edge into a time |
| Storage | `vn_store.v` | Registers, settings and queues, in latches behind gated clocks |
| Memories | `vn_mem.v` | 512 instructions and 256 data words of 32 bits, two SRAM macros |
| Host port | `vn_host.v` | SPI target: load, start, stop, exchange words, set skew, read flags |

The host is whatever loads the programs: a microcontroller, the demo board's RP2350, or a PC. The chip does the
protocol; the host decides what to say. The port holds one word for the threads at a time, so a word that waits for a busy
thread also holds up the words behind it. A host that serves several threads asks which of them has room first.

## How a thread keeps time

Each thread has a time cursor T.

- `adv d` moves T forward by d. It does not wait.
- `pin` queues a pin action at T. The thread continues at once and waits only if the queue is full.
- `edge` waits for an input edge, returns its time and sets T to it. A reply "3.2 us after the clock
  falls" is then exact, however long the thread took to notice the edge.
- `send` and `recv` hand a word to the bit engine, starting at T, and move T past it.

If an action reaches the pin stage too late to happen on time, it still happens, but never in silence: the
thread's late flag is set and the host can read which action it was. [isa.md](isa.md) has every instruction.

## One instruction in four clocks

The threads take turns, so between two instructions of one thread lie three clocks of the others. The pipeline uses them:

| Clock | What happens |
|---|---|
| 1 | the instruction word is read from memory |
| 2 | it is held |
| 3 | registers are read, and with them all that only this thread can change: T, its settings and the state of its bits. T is already compared with the clock |
| 4 | the instruction executes, or finds that it has to wait and tries again in the thread's next turn |

At 60 MHz a clock is short in this process: at 1.08 V and 125 C there is no room for two 32-bit additions in a row and the
decision that follows them. Reading T in clock 3 saves one of the two. The one thing that can still change after
that is the queue of input edges. An edge that arrives in clock 3 is handed on past the queue, so `edge` sees it as early
as it would have without the shortcut.

The receiver uses a similar trick. It does not store when the next sample is due but how long that is from now, and counts down.
Whether a sample is due is then the sign of a register, and the distance between an input edge and the sample is one short
addition, with no subtraction of the present time in either.

## Placing an edge between clock cycles

A register launches the edge on the last rising or falling clock edge before T. A line of 64 delay steps and a
selector add the rest, less than half a clock.

- **Every step inverts.** With non-inverting steps a rising and a falling edge drift apart by about 1 ns along
  the line at the typical corner. With inverting steps each edge changes polarity at every step, and the
  difference no longer grows with the length.
- **Odd taps are inverted again before the selector**, so all selector inputs agree once the line has settled
  and changing the selection does not disturb the pin.
- **Two lines per pin, used in turn and combined with XOR**, because a line can only be retuned when no edge is
  travelling through it. That this is always respected is proved, see [verification.md](verification.md).

## Timing an input edge

The input runs down a line of the same kind with larger steps, because this line has to outlast a whole clock at every corner, and
64 registers sample every step at once. The number of steps the edge has passed is the time since it arrived. The samples get a
full clock to settle before they are counted, and a single wrong one inside a run of equal ones is ignored.

## Calibration

The delay of a step varies more than two to one with voltage, temperature and process, so no fixed table would
do. The chip measures itself, with nothing connected:

1. The edge timer listens to the placer of a pin, inside the chip.
2. A small program on the chip sends edges at 128 fractions of a clock and returns the measured times.
3. The host fits three numbers and writes them back: output steps per half clock, the length of an input step,
   and **where the falling clock edge is**. The last one matters because a clock is rarely symmetrical, least of all one
   divided by three, and the placer uses both of its edges.

In simulation the result is within one delay step at clock duty cycles of 37, 50 and 62 %.

A line has 63 steps and has to cover the longer half of the clock. At the typical and the slow corner it does so for any of these
duty cycles. At the fast corner (1.32 V, -40 C) the steps are so short that the whole line lasts 9.4 ns, enough at 60 MHz for a clock that is
high between 44 and 56 % of the time. Beyond that, edges due after the end of the line leave at its end, for example up to 0.9 ns early at 62 %. The
calibration knows both numbers and reports what is missing as `short`; a faster clock removes it.

What the chip cannot calibrate is the path outside it. Tiny Tapeout estimates about 10 ns for the
round trip through multiplexer and pads and a few ns of jitter on outputs, with no measured silicon yet. A fixed
delay cancels when two pins are compared; jitter is reduced by repeating a measurement. How much remains will
be known when the chip is back.

## Storage in latches

About 3,600 bits of registers, settings and queues can be read at any time. As flip-flops that keep their value
they need 67 um2 a bit, and the first layouts had to route 5.3 m of wire on 65 % cell area, which failed. `vn_store`
keeps them in latches of 27 um2, each word behind its own gated clock: the gate opens for the high half of
the clock after a write, while the data is held still, so hold time is met by construction. The rest of the
design cannot tell the difference, and this is proved as well.

Registers, T and nearly all settings are never looked at in the first clock after they were written, because the thread that
wrote them has its next turn three clocks later. So the paths that read them have two clocks, and the timing constraints say so.
Such a statement is a promise that no timing tool checks. Here the simulation does: the random programs run with a version of
the storage that is unknown in that first clock, and one early look would spoil the result.

## Limits

| | At 60 MHz |
|---|---|
| Resolution of T | 65 ps |
| Delay step in the finished layout, wires included | 0.15 ns at the fast corner, 0.23 typical, 0.36 slow |
| Step of the line that times input edges, likewise | 0.28 ns at the fast corner, 0.41 typical, 0.64 slow |
| Hundred edges spread over the clock, earliest to latest against the time asked for | 0.3 ns at the fast corner, 0.4 typical, 0.5 slow, in simulation with the layout's delays |
| The same for 128 input edges | 0.5 ns at the fast corner, 1.0 typical, 1.4 slow. About half of it is constant: rising edges are seen 0.2, 0.5 and 0.7 ns after falling ones |
| Instructions | 15 million a second per thread |
| Distance between two actions of a thread, sustained | 4 clocks per instruction, one instruction per word with `send` |
| Lead a program needs before the time of its action | 10 clocks |
| From a pin change to the first instruction that knows about it | 6 to 10 clocks |
| Longest interval that can be compared | 0.14 s, longer ones are made of several |

The last two but one decide how fast the chip can answer: as an I2C or SPI target the chip follows a controller at 400 kHz,
while as a controller it reaches 15 MHz.

## What it does not do

- High-speed serial links. The fastest signals tested are SPI at 15 MHz and Ethernet at 10 Mbit/s.
- Analog levels. RS-485, CAN or USB signals need their usual transceiver or resistors.
- Audio or video streams from its own memory: 256 words are little. They come from the host.
