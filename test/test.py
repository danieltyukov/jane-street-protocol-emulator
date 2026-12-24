# SPDX-License-Identifier: Apache-2.0
"""The whole chip: protocol programs loaded through the host port and judged at the pins.

The same scenarios run on the reference model in test/model. This file also runs on the gate-level netlist.
"""
import pathlib
import sys

import cocotb

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent)] + [str(p / "tools") for p in HERE.parents if (p / "programs").is_dir()]
from chip import Chip  # noqa: E402
from protocols import buses, uart  # noqa: E402
from protocols.bench import assemble  # noqa: E402


@cocotb.test()
async def calibration(dut):
    w = await Chip(dut).open(assemble("halt"), calibrate=True)
    c = w.calibration
    dut._log.info("calibration %s", c)
    assert c["worst"] < 1.5, "an edge was seen more than a step and a half from where it should be"
    assert 0.48 < c["duty"] < 0.52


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
