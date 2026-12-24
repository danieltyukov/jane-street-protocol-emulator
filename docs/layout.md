# Layout

IHP SG13CMOS5L, 8x4 Tiny Tapeout tiles, 1724 x 711 um, LibreLane 3.1.0 through the `ttihp27a` action. The settings are in
[`src/config.json`](../src/config.json). This page explains the ones that differ from the Tiny Tapeout SRAM example,
because each of them cost at least one failed layout.

| The finished layout | |
|---|---|
| Cells | 47,558, of them 6,871 flip-flops and latches and 196 antenna diodes; two memories |
| Area used | 72 % |
| Wire | 2.18 m, 345,654 vias, no design rule errors |
| Setup, 1.08 V and 125 C | met at 60 MHz, with 1.55 ns to spare into flip-flops and 1.09 ns into latches under the [stricter constraints](#two-sets-of-constraints) |
| Hold, 1.32 V and -40 C | met, with 0.11 ns to spare |
| Signals slower than the library recommends | 2, at the slow corner |
| Layout against netlist | equal |
| Tiny Tapeout's precheck | all 10 checks pass |
| Power, estimated | 19 mW |

[GitHub built it](https://github.com/danieltyukov/jane-street-protocol-emulator/actions/runs/51597085213) in four and a half hours. A second
run on another computer gave the same netlist and, but for the date stamps, the same layout. The tests with real delays ran on that one.

The [project's page](https://danieltyukov.github.io/jane-street-protocol-emulator/) shows it, down to the transistors of one delay line, and which
of its cells switch when while four protocols run. That is recorded from the [simulation with its delays](verification.md#with-the-delays-of-the-finished-layout)
and drawn by [`scripts/switching.py`](../scripts/switching.py).

## The one scarce thing is horizontal wire

The process has four routing layers for a tile, and Metal1 is mostly taken by the cells. Metal2 and Metal4 run vertically,
Metal3 runs horizontally, and the tile is 2.4 times as wide as it is high. Whatever has to go across the chip goes on
Metal3. Every layout that failed did so on that layer.

| Attempt | Change | Result |
|---|---|---|
| Registers in flip-flops | | 65 % cell area, 5.3 m of wire, not routable |
| Registers in latches | [`vn_store`](architecture.md#storage-in-latches) | 56 % cell area |
| Data memory in the top left corner | | sits under the pins: 3,608 overflowing tracks |
| Both memories side by side at the bottom left | | 458, all in a band through the register file |
| The same in the middle of the bottom edge | | 1,057 |
| One memory in each bottom corner | | 2,423 |
| Bottom left, placement density 70 to 62 % | | **0** |

The band is the read side of the register file: 1,056 latches and the multiplexers that pick from them, with about 1,400
wires across it. A lower density spreads exactly that spot, and there was room for it.

Two more settings give tracks back. `GRT_ADJUSTMENT` 0.1 lets global routing plan with 90 % of the tracks instead of 70 %, and
`CTS_APPLY_NDR` none routes the clock at normal spacing. With 159 gated clocks, double spacing had to be
given up net by net anyway.

## Delay lines

The delays of the 20 lines, two for each pin and one for each edge timer, are the point of the design, so the tools must not improve them.

- The delay cells and inverters of a line carry `keep`, and `RSZ_DONT_TOUCH_RX` keeps the timing repair away from them.
- A buffer of its own (`vn_into`) stands in front of each line. Without it the tool wants to strengthen the wire into the
  line, may not touch what is behind it, and stops with an error.
- Paths through a line are not timed (`set_false_path`), since a line is longer than a clock by design. That an edge has left
  it in time is proved in [`test/formal`](verification.md#proofs) instead.
- Nothing asks the placer to keep a line in one place, and the chip does not rely on it: it measures the length of its lines
  after reset.

## Timing at the slow corner

The first layout that could be routed met 60 MHz while it was being made and missed it by 11.2 ns in the final check, at 1.08 V
and 125 C. Four things were wrong, and only the last is about the design:

- **The wires were too light.** The process kit gives no wire loads for this metal stack (`LAYERS_RC` is empty), and the tools fall
  back on 0.092 fF per um. Extracted from that first layout: 0.148 on Metal2, 0.213 on Metal3 and 0.174 on Metal4. These
  numbers are now in `LAYERS_RC`.
- **The repair looked at the typical corner only.** `RSZ_CORNERS` names the slow and the fast one.
- **Synthesis had built chains of small buffers** behind signals with many loads, up to 26 in a row, before anything had a place.
- **Too much was decided in one clock.** An instruction compared its T with the clock, found the setting it needed and decided
  whether it may go on, all in the clock in which it executes. Now all that only its own thread can change is
  [read and compared a clock earlier](architecture.md#one-instruction-in-four-clocks), the receiver counts down
  instead of comparing times, and the bit that is sent next is chosen ahead.

## The supply check

`RUN_IRDROP_REPORT` is off because that step stops with a short circuit that does not exist. The abstract of the memories
(their LEF file) says there is Metal4 between the two supply pins of a column. The stripe that joins the pins crosses that spot,
and the tool calls it a short. The layout of the memory has no metal there.

Switching a check off leaves a hole, so [`scripts/power_grid.py`](../scripts/power_grid.py) does the same work: it looks into the
memory's layout, drops an obstruction from its own copy of the abstract only where the layout is empty, and then has every
shape of both supply nets checked for a connection. The chip itself is made with the files as they come.

The finished layout passes: all shapes of `VPWR` and `VGND` are connected, the memories included, and the comparison of layout and
netlist covers the supplies as well. The build's own report still lists 13,136 power grid violations. They are counted when the supply
stripes have just been drawn. The next step extends the stripes over the memories
([`odb_stripes.py`](../odb_stripes.py)), and the number is not counted again after it.

The same script computes the voltage drop from the supply pins of the tile, at the switching activity that OpenROAD assumes by
default. The worst spot loses 0.4 mV.

Three more switches in `config.json` are off, for the memories' sake. They are the ones that
[Tiny Tapeout's memory example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example) turns off:

| Switch | What it would stop on | What covers it |
|---|---|---|
| `ERROR_ON_PDN_VIOLATIONS` | the 13,136 above | `power_grid.py`, layout against netlist |
| `ERROR_ON_ILLEGAL_OVERLAPS` | 94 places where Magic sees supply stripes cross Metal4 of a memory, which is only in the abstract. All 94 are inside the two memories | `power_grid.py` finds no metal under any of those obstructions |
| `RUN_MAGIC_DRC` | errors inside the memories | KLayout's full rule deck on the finished layout, in the precheck |

## Two sets of constraints

A latch lets data through while it is open. Timing analysis follows each of those paths, which is right for the final check
and made every step of the timing repair 25 times slower. So there are two files:

- [`vernier.sdc`](../src/vernier.sdc) for placement and routing. A latch is only an end and a start of paths: data has to
  arrive within 4 ns of the clock edge, and whoever reads a latch gets 3 ns less than a clock. Words that are
  [never read in their first clock](architecture.md#storage-in-latches) get two clocks and no such deduction.
- [`signoff.sdc`](../src/signoff.sdc) for the final check, with every path through the latches.

The first is meant to be the stricter one. The second decides. In the finished layout no latch borrows more than 4.5 ns of the 8.3 ns
for which it is open.

## The last tenth of a nanosecond

The first layout with all of this met every setup time and had 0.005 ns of hold margin at the fast corner, 25 signals slower than the
library recommends, and no room for bad luck. Five settings were tried side by side:

| Setup margin asked for, placement / routing | Density | Repair of slow signals | Hold margin asked for | Result |
|---|---|---|---|---|
| 1.0 / 1.0 ns | 64 % | as usual | 0.1 / 0.05 ns | 8 routing conflicts left after 1 h 50 min |
| 1.0 / 1.0 | 64 | 40 % below the limit | 0.2 / 0.15 | 93 left |
| 1.0 / 1.0 | 64 | as usual, then again after global routing, 30 % below the limit | 0.2 / 0.15 | 15 left |
| 2.5 / 2.0 | 66 | as usual | 0.1 / 0.05 | routed; one path misses hold by 0.0009 ns |
| **2.5 / 2.0** | **66** | **40 % below the limit** | **0.2 / 0.15** | **routed; everything met** |

The two that asked for more setup margin are the ones that could be routed. They were also a little denser, so which of the two changes
helped is not known.
