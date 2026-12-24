# SPDX-License-Identifier: Apache-2.0
"""The whole chip: protocol programs loaded through the host port and judged at the pins.

The same scenarios run on the reference model in test/model. This file also runs on the gate-level netlist.
"""
import pathlib
import shutil
import sys
import tempfile

import cocotb

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent)] + [str(p / "tools") for p in HERE.parents if (p / "programs").is_dir()]
from chip import Chip  # noqa: E402
from protocols import buses, decoded, targets, uart  # noqa: E402
from protocols.bench import assemble  # noqa: E402


@cocotb.test()
async def calibration(dut):
    w = await Chip(dut).open(assemble("halt"), calibrate=True)
    c = w.calibration
    dut._log.info("calibration %s", c)
    assert c["worst"] < 1.5, "an edge was seen more than a step and a half from where it should be"
    assert 0.48 < c["duty"] < 0.52
    await w.host.load(assemble("pin 1, 0\nwait 32clk\nhalt"))        # and again with the pin left low
    await w.host.start(0)
    again = await w.host.calibrate()
    assert abs(again["steps_per_clock"] - c["steps_per_clock"]) < 0.5 and again["worst"] < 1.5


@cocotb.test()
@cocotb.parametrize(baud=[1000000, 3000000])
async def uart_transmit(dut, baud):
    await uart.transmit(Chip(dut), baud)


@cocotb.test()
@cocotb.parametrize(error=[0.0, 0.03, -0.03])
async def uart_receive(dut, error):
    await uart.receive(Chip(dut), 1000000, error)


@cocotb.test()
@cocotb.parametrize(mode=[0, 1, 2, 3])
async def spi(dut, mode):
    await buses.spi(Chip(dut), mode, 15000000 if mode in (0, 3) else 4000000)


@cocotb.test()
async def i2c(dut):
    await buses.i2c(Chip(dut), stretch=5e-6)


SHORT = [c for c in decoded.CASES if not c.slow]


@cocotb.test()
@cocotb.parametrize(case=[c.name for c in SHORT])
async def sigrok(dut, case):
    """Judged by sigrok's decoders where they are installed, and by the device models in any case."""
    case = next(c for c in SHORT if c.name == case)
    w = await decoded.run(Chip(dut), case)
    if shutil.which("sigrok-cli"):
        with tempfile.TemporaryDirectory() as tmp:
            assert decoded.decode(w, case, pathlib.Path(tmp)) == case.expect


@cocotb.test()
async def ethernet(dut):
    await decoded.ethernet(Chip(dut))


@cocotb.test()
async def can_arbitration(dut):
    await decoded.can_arbitration(Chip(dut))


@cocotb.test()
async def i2c_memory(dut):
    await targets.i2c_memory(Chip(dut))


@cocotb.test()
async def spi_flash(dut):
    await targets.spi_flash(Chip(dut))
