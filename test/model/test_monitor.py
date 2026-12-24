# SPDX-License-Identifier: Apache-2.0
"""fpga/monitor.py: a computer reads the chip's description of a monitor the way a graphics driver does."""
import asyncio
import sys

import pytest
from conftest import ROOT

from protocols.bench import ModelBench
from protocols.devices import I2cController

sys.path.append(str(ROOT / "fpga"))
import monitor  # noqa: E402


async def read(rate):
    w = await ModelBench.open(monitor.program(pause="1ms"), modes=monitor.MODES, low=[2])
    await w.store(list(monitor.edid()))
    await w.play(2.9e-3)
    assert not w.level(2), "unplugged first"
    await w.play(0.2e-3)
    assert w.level(2), "hot plug"
    got = []
    for _ in range(2):                          # a driver asks twice
        t = w.now / 256 / w.clock
        c = I2cController(w, 0x50, [("w", [0]), ("r", 128)], rate, t + 30e-6)
        await w.play(c.end - t)
        got += c.check()
    assert not await w.flags()
    return got


@pytest.mark.parametrize("rate", [50000, 100000])
def test_edid_over_i2c(rate):
    assert asyncio.run(read(rate)) == [list(monitor.edid())] * 2


def test_edid_is_well_formed():
    e = monitor.edid()
    assert len(e) == 128 and sum(e) % 256 == 0 and e[:8] == bytes.fromhex("00ffffffffffff00") and b"Vernier" in e
    pixels, h, v = int.from_bytes(e[54:56], "little") * 1e4, e[56] + (e[58] >> 4 << 8) + e[57] + ((e[58] & 15) << 8), e[59] + e[60]
    assert h == 800 and round(pixels / h / (v + ((e[61] >> 4) << 8) + ((e[61] & 15) << 8))) == 60
