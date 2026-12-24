# Layout

IHP SG13CMOS5L, 8x4 Tiny Tapeout tiles, 1724 x 711 um, LibreLane 3.1.0 through the `ttihp27a` action. The settings are in
[`src/config.json`](../src/config.json). This page explains the ones that differ from the Tiny Tapeout SRAM example,
because each of them cost at least one failed layout.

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

## Two sets of constraints

A latch lets data through while it is open. Timing analysis follows each of those paths, which is right for the final check
and made every step of the timing repair 25 times slower. So there are two files:

- [`vernier.sdc`](../src/vernier.sdc) for placement and routing. A latch is only an end and a start of paths: data has to
  arrive within 4 ns of the clock edge, and whoever reads a latch gets 3 ns less than a clock.
- [`signoff.sdc`](../src/signoff.sdc) for the final check, with every path through the latches.

The first is stricter than the second, so what the first accepts should pass the second. The second decides.
