# Tests

[docs/verification.md](../docs/verification.md) says what is tested and why. This page says where it is.

| Folder or file | Contents | Run with |
|---|---|---|
| `test.py`, `chip.py`, `tb.v` | The whole chip through its pins, with cocotb and Icarus Verilog. This is what the Tiny Tapeout workflow runs | `make test`, `make test-gl` |
| `protocols/` | The other side of each protocol: device models, sigrok's decoders, and the cases. Shared by the chip tests and the model tests | |
| `model/` | Every protocol program on the reference model | `make model` |
| `lockstep/` | Random programs on the RTL and the model | `make lockstep` |
| `unit/` | The edge placer and the edge timer alone, and broken versions of them | `make unit` |
| `formal/` | Proofs, and broken versions for which they fail | `make formal` |
| `lint_cells.v`, `delay_cells.v` | Stand-ins for library cells, for lint and for simulation with delays | |

One chip test: `COCOTB_TEST_FILTER='test.i2c' make test`. Set `FST=` to run without a waveform file.

`GATES=yes` runs the same tests on `gate_level_netlist.v`, the netlist of a finished layout.
