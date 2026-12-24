# SPDX-License-Identifier: Apache-2.0
"""The chip as the device: something else gives the clock and asks."""
from protocols.bench import program
from protocols.devices import I2cController, SpiController


async def i2c_memory(bench, rate=400000):
    w = await bench.open(program("i2c_memory"), modes={0: "od", 1: "od"})
    await w.store([0x40 + i for i in range(16)])
    t = w.now / 256 / w.clock
    c = I2cController(w, 0x50, [("w", [0x02, 0xDE, 0xAD]), ("w", [0x01]), ("r", 4)], rate, t + 30e-6)
    await w.play(c.end - t)
    assert c.check() == [[0x41, 0xDE, 0xAD, 0x44]]
    # another address is left alone, and the memory still answers afterwards
    t = w.now / 256 / w.clock
    other = I2cController(w, 0x51, [("w", [0x02, 0x00])], rate, t + 30e-6)
    await w.play(other.end - t)
    assert all(w.level(1, w.units(x)) for x in other.acks)
    t = w.now / 256 / w.clock
    c = I2cController(w, 0x50, [("w", [0x02]), ("r", 1)], rate, t + 30e-6)
    await w.play(c.end - t)
    assert c.check() == [[0xDE]] and not await w.flags()
    return w


async def spi_flash(bench, rate=400000):
    w = await bench.open(program("spi_flash"), modes={0: "in", 1: "in", 2: "tri", 3: "pp", 4: "in"})
    await w.store([0x03020100, 0x07060504, 0x0B0A0908])
    t = w.now / 256 / w.clock
    c = SpiController(w, [[0x9F, 0, 0, 0], [0x05, 0], [0x03, 0, 0, 3, 0, 0, 0, 0], [0xAB, 0], [0x03, 0, 0, 0, 0]],
                      rate, t + 30e-6)
    await w.play(c.end - t)
    got = c.answers()
    assert got[0][1:] == [0xEF, 0x40, 0x16] and got[1][1:] == [0] and got[2][4:] == [3, 4, 5, 6] and got[4][4:] == [0]
    assert got[3] == [0xFF, 0xFF], "the output must stay off for a command it does not know"
    assert not await w.flags()
    return w
