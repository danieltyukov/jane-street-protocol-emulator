# Verification

A protocol engine can be wrong in two ways: the hardware does not do what its instruction set says, or it does
and the signal on the wire is still not the protocol. Both are tested, and each check has been shown to fail
when it should: the broken versions below are part of the test suite.

## What is compared with what

| Question | Method | Where |
|---|---|---|
| Does the RTL do what [isa.md](isa.md) says? | Random programs run on the RTL and on a reference model written from that page. Every finished instruction must agree in clock, thread, address, T and result, every output edge in its time, and memory and flags at the end | `test/lockstep` |
| Do both understand the page correctly? | Small programs whose answers were worked out by hand from its sentences, on the model and on the chip | `test/protocols/promises.py` |
| Is the line right in every setting? | 300 random combinations of line code, stuffing, bit order and bit period against a second description of the line, made of lists of bits | `test/model/test_line.py` |
| Are the signals really the protocol? | Judged by sigrok's decoders and by models of the other device, on the reference model and again on the chip | `test/protocols`, `test/model`, `test/test.py` |
| Does an edge land where it was asked to? | Unit benches of the edge placer and the edge timer at the step delays of the process corners, and at clock duty cycles from 33 to 67 % | `test/unit` |
| How exact is the time of an input edge? | 128 edges spread over the clock, given to the whole chip. The times it notes have to agree to within 1.4 steps of the input line, and in the finished layout to within 3 | `input_edges` in `test/test.py` |
| Does the chip measure other devices correctly? | It measures a simulated device whose setup and hold times are known, from nothing but its answers, and has to find both to within 0.45 ns | `margins` in `test/test.py` |
| Can the placer ever go wrong? | Proof, for any sequence of requests | `test/formal` |
| Are the latches safe? | Proof that the latch storage equals a register file, for any writes and any clock | `test/formal` |
| Does the mapped netlist still work? | 94 of the chip tests on the gates, also on GitHub after every layout. The 58 tests of the newest programs are left to the next row | `make test-gl` |
| Does it still work with the delays of the finished layout? | All 152 chip tests that need no RTL, on the routed netlist with the extracted delay of every cell and wire, at three corners | `make test-routed` |
| Would the tests notice a mistake? | The design is broken by rule in 2,190 places, one at a time, and each fault has to make a test fail | [`test/faults`](../test/faults/README.md) |
| Does it work outside a simulator? | The same RTL on an FPGA, talking to a chip we did not make | [`fpga/`](../fpga/README.md) |

## Random programs

`test/lockstep/run.py` writes programs that use all instructions with random operands, random settings and random
input signals. The comparison includes sub-clock times: the RTL runs with modelled delay lines, and an edge has to
be within one delay step of the time the model gives. Half of the runs also shift each pin by a random skew.

The programs are also run in places that a chip reaches only after a while: with the clock counter just before it wraps, with T
moved far from the present, after waits so long that T has to be taken along (every fourth program, on a chip where that
happens after 64 clocks instead of 70 ms), and with threads stopped and started again in the middle of their work. A stored word that the
design promises not to read in its first clock is unknown in that clock ([why](architecture.md#storage-in-latches)), so a
broken promise shows up as a wrong result.

Agreement alone says little if the programs never reach the difficult situations. So 25 small mistakes are put into the
design, one at a time, and the programs have to notice each: a comparison that ignores signs, a late limit one
clock too short, a queue that does not wait when it is full, the wrong thread winning a shared pin, and so on. Five
of them went unnoticed at first, and the generator was changed until they were caught. Eight are not invented: seven are
defects this design had, and one is a repair that would not have been enough.

The longest run so far is 6,000 programs, with more than a million pin edges. All agree.

## What the random programs cannot see

The model was written from the same page as the RTL, by the same author. If a sentence was misread, both are wrong in the same way
and agree. That happened: at a time when 900 of 900 programs agreed, a second reading of the RTL against the page, sentence by
sentence and with the model put aside, found six defects, four of them in the model as well. Each became a test first, which had to
fail on the old design, and then a repair:

| Defect | When |
|---|---|
| The first bit of an answer is thrown away as a stuffed one | `recv` right after a `both` that ended with a stuffed bit |
| The first bit of the next word comes back inverted | the same with a toggling line code, when the stuffed bit is a 1 |
| Clock recovery spoils pulse-width reception | `follow` set together with `code` 3 |
| An old input edge hides the new one, or an action far too late waits another 0.14 s without a flag | a wait for the host between 0.14 and 0.28 s |
| A word for the host is lost | the host reads it in the same frame as the status, and it arrives in between |
| The time of the first late action is an old one | the host clears the flag in the clock of the next late action |

The fourth had one cause for several symptoms: T fell so far behind that it looked like the future. Now a T that is far behind is
taken along while its thread waits ([isa.md](isa.md#what-a-program-sees)). The same reading showed that `programs/can.s` acknowledged
a bit too early when a checksum ends in five equal bits, one frame in 25.

Since then there is a second description of what the bit engine puts on the line, which shares no code and no way of thinking with
the first: it writes a word down as a list of bits, inserts the stuffed ones, and only then draws the levels. The old model
fails 27 of its 300 tests.

## Faults planted by rule

The 25 small mistakes above were thought up by the author of the tests, who tends to think of what the tests can do. So a second
set is made by rule: every operator, constant, bit index, condition and assignment in the design is changed in turn, one at a time,
2,190 faults in all. 42 do not compile. Of the other 2,148, 1,848 make a test fail and 300 do not.

The faults that nothing noticed at first were looked at one by one. The 300 that are left change nothing that a program or the host could
see, mostly because a register is set again before anyone looks at it. The others showed 19 holes in the tests, which are closed now. The
chip was right each time, but no test would have said so if it had not been. For example, a program that polls memory for 0.2 s without
waiting has its time so far behind that it looks like the future. One flip-flop per thread remembers that it has passed, and without that
flip-flop all tests still passed. [The list](../test/faults/README.md) has every hole with the test that closes it, and the reason for each
of the 300.

## With the delays of the finished layout

The routed netlist is simulated with the delay of every cell and wire, extracted at the fast, typical and slow corner. The delay lines
are then 63 real cells per line, no longer a model. All 152 chip tests that can run on a netlist pass at all three corners. The
other 20 jump ahead in time by setting the clock counter, and need the RTL.

Eight tests failed at first. Two of them showed a limit at the fast corner that no document mentioned ([below](#what-the-tests-found)).
One had stopped before the answer came. In two, the model of an I2C device refused a clock that was low for 0.16 ns less
than 1.3 us, the shortest time the bus allows and exactly what the programs ask for. An edge can be off by one delay step, so the
model now allows one. The last three hold the times of input edges against the truth. They showed at the slow corner that rising
edges are seen 0.7 ns after falling ones, which is now in the [limits](architecture.md#limits), and their own limit follows the
length of an input step.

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

The unit benches have 17 broken versions of their own, listed in `test/unit/run.sh`.

## Judges we did not write

A transmitter and a receiver by the same author can share a misunderstanding. So the receiver of this project is never
the judge of its transmitter. 65 test signals go to the decoders of the
sigrok project, which were written for logic analysers and know nothing of this chip, and their readings are compared
word for word: `ACMD41 (SD_SEND_OP_COND): Send HCS info and activate the card init process` has to come out of the SD
card program's wire. Where the protocol is a conversation, a model of the other device answers and checks the rules
it can see, for example that data on I2C does not change while the clock is high.

That a judge can say no is tested too: a UART receiver 12 % off the rate must refuse the text.

The computer behind the chip can be the slow part. So the 65 newest protocol tests run with four different hosts: one that answers at
once, two that need 45 us or 0.5 ms for every word they send, and one that sends at once but takes a word only every 45 us, so that
they pile up in the chip. MIL-STD-1553 and a 3 MHz data stream bring words faster than that last host takes them, and nothing can
make the other side wait. There the chip has to raise its `lost` flag, and does.

## What the tests found

Four of the defects these methods exposed, all of them fixed:

- A transfer with stuffed bits and a clock pin that returns to rest could go on for ever. After the last bit the clock pin needs
  one more slot, and in that slot the engine still worked out whether a stuffed bit was due, from a data bit that did not exist.
  Hundreds of programs had passed before. It came to light when the generator was made stronger because of small mistakes it
  had not noticed.
- An edge that left late could go unreported. An action that had waited past its time was given the present time instead,
  and with a pin skew of almost four clocks that looked punctual again.
- The placer assumed that the clock is high for half of its period. On the FPGA it was 43 %, which moved every
  edge launched on the falling clock edge by almost 2 ns. Now the calibration measures it.
- The simulation with the finished layout's delays failed two tests at the fast corner: with a clock that is high for 37 or 62 % of the
  time, some edges came 1 ns early. There the 63 steps of a line end before the longer half of the clock does. Now the calibration
  reports how much is missing, and [architecture.md](architecture.md#calibration) says when it happens.

They also corrected the documentation. It allowed 30 loads from memory in a row on all four threads. That is right while the host
writes, but a read has only 8 idle bits to fetch its first word, enough for 14. Both limits are now given, and a test holds the
chip to them. And on the FPGA, at 40 MHz, `programs/i2c_controller.s` moved the right data and still raised the `late` flag: two
data edges came up to 14 clocks after their time. The bus allows that, but the program now leaves more room.

## Tools

All of them are open source, and `make setup` or the README says where they come from.

| Tool | What it does here |
|---|---|
| cocotb 2.1 and pytest | the tests of the chip and of the reference model |
| Icarus Verilog | simulates the RTL under the tests and the random programs. Version 13 also the netlists, and the routed one with its delays |
| Verilator | lint |
| SymbiYosys with Z3 | the proofs |
| sigrok-cli | independent protocol decoders |
| Yosys | maps the design to cells for the area report and the netlist tests |
| LibreLane 3.1 (OpenROAD, KLayout, Magic, Netgen) | the layout, its timing, the design rules, layout against netlist |
| openXC7 (Yosys, nextpnr) and openFPGALoader | build and load the FPGA version |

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
