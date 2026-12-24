![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# Reprogrammable protocol emulator ASIC

An entry in progress for the Jane Street
[protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/):
an open-source chip that runs hardware protocols from firmware, so that new protocols can be added
after fabrication. It targets IHP's 130 nm CMOS5L process through Tiny Tapeout.

Status: scaffold only. The top module still contains the Tiny Tapeout template's placeholder logic.

## Constraints

| Item | Value |
| --- | --- |
| Deadline | 18 January 2027, 23:59 AoE (19 January 2027, 12:59 in Amsterdam) |
| Area | 8x4 tiles, a die of 1724.16 x 710.64 um (1.225 mm2), roughly 1K logic cells per tile |
| Pins | 8 inputs, 8 outputs, 8 bidirectional, plus clock and reset |
| Clock | No target. 60 MHz from the demo board is confirmed to work |
| Output rate | About 66 MHz maximum, estimated by Tiny Tapeout and not yet measured |
| Supply | 1.2 V only, no analog pads |
| Protocols | UART, SPI and I2C first. Low-speed USB and 10 Mbit Ethernet are stretch goals |

## Submission checklist

- [ ] RTL and tests
- [ ] Passing GDS and precheck from the Tiny Tapeout flow, run on the final commit
- [ ] Architecture and instruction set documentation
- [ ] Assembler or toolchain, with example programs for each supported protocol
- [ ] Write-up of the verification approach
- [ ] Repository made public
- [ ] Link sent through the final submission form on the competition page

## Local checks

Needs `uv`, Yosys, Verilator and Icarus Verilog 13
([Tiny Tapeout's build](https://github.com/TinyTapeout/iverilog/releases/tag/v13.0); version 12 leaves
the CMOS5L flip-flops unknown). Set `IVERILOG13` if it is not in `~/.local/opt/iverilog-13/bin`.

```sh
make setup       # once: support tools, Python environment, CMOS5L cells
make -j4 check   # lint, RTL tests, synthesis with area, tests on the mapped netlist
make docs        # the datasheet check, fails until the pinout is filled in
```

The layout is built by the `gds` workflow, started with `gh workflow run gds` or by pushing a `gds-*`
tag.

## Repository

- `src/`: RTL and the LibreLane configuration
- `scripts/`: setup and synthesis, used by the `Makefile`
- `test/`: cocotb testbench, see [test/README.md](test/README.md)
- `docs/info.md`: Tiny Tapeout datasheet page
- `info.yaml`: tile size, top module, source list and pinout

## License

Apache-2.0, see [LICENSE](LICENSE).
