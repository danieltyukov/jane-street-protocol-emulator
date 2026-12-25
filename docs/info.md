<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

Vernier runs communication protocols from firmware. Its programs do not toggle pins; they say at what time an edge has
to happen, in steps of 1/256 clock, and hardware puts it there with calibrated delay lines. Other delay lines time
input edges, in steps of about 0.41 ns. Four threads run independently, each with a bit engine for clocks, line codes, bit
stuffing and CRC.

Because the position of an edge is a number, a register can shift all edges of a pin while a program runs
unchanged. That turns every protocol program into a measurement of the connected device: move the data closer to
the clock until the device misreads, and read off its real setup and hold time.

A host loads programs and exchanges words with them over SPI (mode 0, most significant bit first, up to a quarter
of the clock for writing and an eighth for reading). A frame is a 16-bit header, `write (1 bit), 000, address
(12 bits)`, then any number of 32-bit words. Reads have 8 idle bits after the header. While the header goes in, the
status comes out: interrupt, mailbox taken, fault, flag set, running threads (4), words waiting for the host (3), the
thread the first of them comes from (2), and `101`. A read of `804` takes out at most as many words as the status in front of it
counted; what comes after those is not a word. A word leaves with its last bit, so a frame that breaks off earlier has not taken it.

| Address | Contents |
|---|---|
| `000`-`1ff` | program memory, 512 words, reachable while a thread is stopped |
| `400`-`4ff` | data memory, 256 words |
| `800` | identity, `564e5231` ("VNR1") |
| `801` | write: bits 3:0 start threads, 7:4 stop them. Read: 3:0 running, 7:4 faulted |
| `802` | flags, cleared by writing ones: 3:0 late, 7:4 blur, 11:8 lost, 19:12 close (per pin). 21:20: the thread that was late first |
| `804` | next word from the threads |
| `805` | calibration: 7:0 four times the output steps in half a clock, 17:8 input step in 1/16384 clock, 25:18 high part of the clock in 1/256. Write it while no thread runs |
| `806` | bit 3: the edge timers listen to the output of pin 2:0, for the calibration |
| `808`-`80b` | start address of thread 0 to 3 |
| `80c`-`80f` | a word for thread 0 to 3. There is one place: a word that nobody has fetched is replaced |
| `810`-`817` | pin 0 to 7: bits 1:0 mode (0 input, 1 push-pull, 2 open drain, 3 push-pull while the neighbour pin is high), 18:8 skew, signed, in 1/256 clock |
| `818` | time of the first late action |
| `81c` | the clock counter |

In the memories the address counts up with every word; at a register it stays. The host gets the turns that the threads leave.
While all four threads load or store without any other instruction in between, that is none: after 14 such instructions in a row the
first word of a read may be an old one (at the highest clock for reading; a slower one allows more), and after 30 a write may get lost.

## How to test

1. Hold `rst_n` low for a few clocks, with a 60 MHz clock. Programs are assembled for the clock in use. A slower one works too,
   but below about 36 MHz (at the typical corner) the delay lines are shorter than half a clock, and edges between clocks lose their accuracy.
2. Read address `800`. It returns `564e5231`.
3. Calibrate. `Host.calibrate` in `tools/vernier/host.py` does it, and needs nothing connected.
4. Assemble and load a program, for example `python -m vernier.asm ../programs/uart_tx.s` in `tools`, set the pin
   modes, start the thread, and send it words. `uart_tx` sends each as a character at 115200 baud on `uio[0]`.

On the Tiny Tapeout demo board `tools/vernier/demoboard.py` does steps 1 to 4 from a PC. The board needs nothing but Tiny
Tapeout's own MicroPython firmware:

```python
from vernier.asm import assemble
from vernier.demoboard import Board
with Board("/dev/ttyACM0", mhz=60) as chip:
    host, do = chip.host, chip.do
    do(host.check())
    do(host.calibrate())
    do(host.load(assemble(open("../programs/uart_tx.s").read())))
    do(host.pin(0, "pp"))
    do(host.start(0))
    do(host.send(0, ord("V")))
```

It is tested against a stand-in for the board, because no board carries this chip yet.

`programs/` holds a program per protocol, with its pins and host words described in the first lines.

## External hardware

A host with SPI: the RP2350 of the demo board is enough. Then whatever speaks the protocol of interest, with its
usual pull-ups, line driver or level shifter. The pins are 3.3 V.
