# Verification

A protocol engine can be wrong in two ways: the hardware does not do what its instruction set says, or it does
and the signal on the wire is still not the protocol. Both are tested, and each check has been shown to fail
when it should: the broken versions below are part of the test suite.

## What is compared with what

| Question | Method | Where |
|---|---|---|
| Does the RTL do what [isa.md](isa.md) says? | Random programs run on the RTL and on a reference model written from that page. Every finished instruction must agree in clock, thread, address, T and result, every output edge in its time, and memory and flags at the end | `test/lockstep` |
| Are the signals really the protocol? | Judged by sigrok's decoders and by models of the other device, on the reference model and again on the chip | `test/protocols`, `test/model`, `test/test.py` |
| Does an edge land where it was asked to? | Unit benches of the edge placer and the edge timer at the step delays of the process corners, and at clock duty cycles from 33 to 67 % | `test/unit` |
| Does the chip measure other devices correctly? | It measures a simulated device whose setup and hold times are known, from nothing but its answers, and has to find both to within 0.45 ns | `margins` in `test/test.py` |
| Can the placer ever go wrong? | Proof, for any sequence of requests | `test/formal` |
| Are the latches safe? | Proof that the latch storage equals a register file, for any writes and any clock | `test/formal` |
| Does the mapped netlist still work? | The same chip tests on the gates | `make test-gl` |
| Does it work outside a simulator? | The same RTL on an FPGA, talking to a chip we did not make | [`fpga/`](../fpga/README.md) |

## Random programs

`test/lockstep/run.py` writes programs that use all instructions with random operands, random settings and random
input signals. The comparison includes sub-clock times: the RTL runs with modelled delay lines, and an edge has to
be within one delay step of the time the model gives. Half of the runs also shift each pin by a random skew.

The programs are also run in places that a chip reaches only after hours: with the clock counter just before it wraps, with T
moved far from the present, and with threads stopped and started again in the middle of their work. A stored word that the
design promises not to read in its first clock is unknown in that clock ([why](architecture.md#storage-in-latches)), so a
broken promise shows up as a wrong result.

Agreement alone says little if the programs never reach the difficult situations. So 18 small mistakes are put into the
design, one at a time, and the programs have to notice each: a comparison that ignores signs, a late limit one
clock too short, a queue that does not wait when it is full, the wrong thread winning a shared pin, and so on. Three
of them went unnoticed at first, and the generator was changed until they were caught. The last two are not invented: they
are defects this design had.

## Proofs

The edge placer has two delay lines per pin and must never retune a line while an edge is inside it. Proved for
any sequence of requests, by induction:

- an edge comes out exactly where it was asked to be, or the `close` flag is raised,
- the selector of a line does not move while an edge travels through it,
- two edges never share a line within the time one needs to leave it.

The storage (`vn_store`) is proved to be the same as a plain register file, with models of the latch and
of the clock gate and a clock that may rise and fall at any moment.

A proof is only as good as its ability to fail, so six broken versions are proved wrong in the same run:

| Broken version | Caught by |
|---|---|
| a line is reused one clock too soon | `a_close` |
| a line is retuned while busy | `a_still1` |
| an edge that is not exact raises no flag | `a_exact` |
| both edges of a pulse use the same line | `a_close` |
| the latches take their data a clock early | `a_same` |
| the latches open while the clock is low | `a_same` |

The unit benches of the placer and the timer have 15 broken versions of their own, listed in `test/unit/run.sh`.

## Judges we did not write

A transmitter and a receiver by the same author can share a misunderstanding. So the receiver of this project is never
the judge of its transmitter. 55 test signals go to the decoders of the
sigrok project, which were written for logic analysers and know nothing of this chip, and their readings are compared
word for word: `ACMD41 (SD_SEND_OP_COND): Send HCS info and activate the card init process` has to come out of the SD
card program's wire. Where the protocol is a conversation, a model of the other device answers and checks the rules
it can see, for example that data on I2C does not change while the clock is high.

That a judge can say no is tested too: a UART receiver 12 % off the rate must refuse the text.

## What the tests found

Some of the defects these methods exposed, all of them fixed:

- A transfer with stuffed bits and a clock pin that returns to rest could go on for ever. After the last bit the clock pin needs
  one more slot, and in that slot the engine still worked out whether a stuffed bit was due, from a data bit that did not exist.
  A word that ended one bit short of the limit then never ended. Hundreds of programs had passed before. It came to light
  when the generator was made stronger because of small mistakes it had not noticed.
- An edge that left late could go unreported. An action that had waited past its time was given the present time instead,
  and with a pin skew of almost four clocks that looked punctual again.
- The placer assumed that the clock is high for half of its period. On the FPGA it was 43 %, which moved every
  edge launched on the falling clock edge by almost 2 ns. Now the calibration measures it.
- The decoder for the SD card stayed silent because the program read the card without giving it clock pulses.
- The Ethernet receiver looked one word too far when a frame was bad. In the simulated chip that word had never been
  written and was unknown, which the reference model, whose memory starts with zeros, could not show.
- The calibration left an edge timer connected to pin 0, so the first program that timed edges on another pin saw those of
  pin 0. Only the chip tests that calibrate first and then receive could notice.
- The reference model lost an input edge that arrived in the very clock in which its thread stopped, and the chip did not. One
  of 300 random programs did that.
- The first S/PDIF program could not prepare its samples in time on one thread. The `late` flag said so before any
  decoder did. It now uses two threads.

## What is not verified

- **The delay lines in silicon.** Their numbers come from the timing models of the cells and the extracted wires. The
  spread between neighbouring steps in a real chip is unknown until it is measured.
- **The jitter of the output path** through Tiny Tapeout's multiplexer and pads.
- **Protocol conformance.** The tests show correct signals for the cases listed in [protocols.md](protocols.md). They
  are not a USB or CAN compliance test.

## Running it

```sh
make setup       # once
make -j4 check   # lint, unit benches, proofs, reference model, random programs, chip tests, synthesis
make test-gl     # the chip tests on the mapped netlist, about an hour
```
