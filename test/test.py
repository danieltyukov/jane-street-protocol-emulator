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
@cocotb.parametrize(duty=[0.5, 0.37, 0.62])
async def calibration(dut, duty):
    w = await Chip(dut, duty).open(assemble("halt"), calibrate=True)
    c = w.calibration
    dut._log.info("calibration %s", c)
    assert c["worst"] < 1.5, "an edge was seen more than a step and a half from where it should be"
    assert abs(c["duty"] - duty) < 0.02
    await w.host.load(assemble("pin 1, 0\nwait 32clk\nhalt"))        # and again with the pin left low
    await w.host.start(0)
    again = await w.host.calibrate()
    assert abs(again["steps_per_clock"] - c["steps_per_clock"]) < 0.5 and again["worst"] < 1.5


@cocotb.test()
@cocotb.parametrize(duty=[0.5, 0.37, 0.62])
async def placement(dut, duty):
    """Two pins change at the same 100 moments, spread over the clock. Edges of one direction have to be on time to one step of
    the delay line and the rounding of the calibration, and a skew has to move a pin by exactly that much.

    A pin uses its two delay lines in turn, so all its rising edges take one line and all its falling edges the other. With
    the wires of a real layout that leaves a constant difference between the directions, and one between pins."""
    w = await Chip(dut, duty).open(assemble("""
again:  pop  r0
        li   r1, 100
        li   r2, 0
        sync 64clk
next:   pin  3, r2
        adv  40clk + 7
        xor  r2, r2, 3
        sub  r1, r1, 1
        bne  r1, 0, next
        beq  r0, r0, again"""), calibrate=True)
    fixed = None
    for skew in (0, 37, 400, -300):
        await w.host.pin(1, "pp", skew)
        w.wave = [[(w.now, 1)] for _ in range(8)]
        w.send([0])
        await w.play(100e-6, until=lambda: min(len(w.wave[p]) for p in (0, 1)) == 101)
        off = {(p, v): [t - i * (40 * 256 + 7) for i, (t, x) in enumerate(w.wave[p][1:]) if x == v] for p in (0, 1) for v in (0, 1)}
        spread = max(max(o) - min(o) for o in off.values())
        mean = {k: sum(o) / len(o) for k, o in off.items()}
        rise_fall = [mean[p, 1] - mean[p, 0] for p in (0, 1)]
        apart = (mean[1, 0] + mean[1, 1] - mean[0, 0] - mean[0, 1]) / 2
        fixed = apart if fixed is None else fixed
        dut._log.info("high %.2f, skew %d: spread %.2f, rise after fall %.2f and %.2f, apart %.2f (1/256 clock)",
                      duty, skew, spread, *rise_fall, apart)
        assert spread < w.spread * 256 / w.calibration["out_steps_per_clock"] + 1
        assert abs(apart - fixed - skew) < 1
        assert max(abs(x) for x in (fixed, *rise_fall)) < w.match
        assert not await w.flags()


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
@cocotb.parametrize(limits=[(4.1e-9, 2.6e-9), (0.9e-9, 6.3e-9)])
async def margins(dut, limits):
    """The chip measures a device whose setup and hold times are known, and has to find them."""
    found = await buses.margins(Chip(dut), *limits)
    dut._log.info("setup and hold in ns: %s, measured %s", *([round(x * 1e9, 2) for x in y] for y in (limits, found)))
    assert all(abs(a - b) < Chip.margin for a, b in zip(limits, found))


@cocotb.test()
async def i2c(dut):
    await buses.i2c(Chip(dut), stretch=5e-6)


@cocotb.test()
async def lpc(dut):
    """Writes, wait states, and an address where nobody answers."""
    await buses.lpc(Chip(dut))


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
    chip = Chip(dut)
    chip.always = True          # after a calibration, which times edges on the pin that sends here and has to stop doing so
    await decoded.ethernet(chip)


@cocotb.test()
async def can_arbitration(dut):
    await decoded.can_arbitration(Chip(dut))


@cocotb.test()
async def i2c_memory(dut):
    await targets.i2c_memory(Chip(dut))


@cocotb.test()
async def spi_flash(dut):
    await targets.spi_flash(Chip(dut))


@cocotb.test()
async def usb_mouse(dut):
    """A computer finds the mouse, gives it an address, reads what it is and asks for movements."""
    await targets.usb_mouse(Chip(dut))


@cocotb.test()
async def ethernet_rx(dut):
    await targets.ethernet_rx(Chip(dut), sizes=(60, 61), rate=10.001e6, jitter=10e-9)
