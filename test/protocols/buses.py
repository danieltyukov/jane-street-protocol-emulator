# SPDX-License-Identifier: Apache-2.0
from protocols.bench import program
from protocols.devices import I2cTarget, SpiTarget

BYTES = [0x9F, 0x00, 0xFF, 0x55, 0x81]
START, STOP, READ, NACK = 0x100, 0x200, 0x400, 0x800
I2C = [START | 0xA0, 0x10, 0xDE, STOP | 0xAD, START | 0xA0, 0x10, START | 0xA1, READ, READ | NACK | STOP]


async def spi(bench, mode, rate):
    w = await bench.open(program("spi_controller", MODE=mode, RATE=rate), modes={2: "in"})
    dev = SpiTarget(w, mode)
    w.send(BYTES[:-1] + [BYTES[-1] | 0x100])
    await w.play(60 / rate + 60e-6 + 2 * len(BYTES) * w.latency, until=lambda: len(w.words[0]) == len(BYTES))
    await w.play(1e-6)
    assert dev.got == BYTES
    assert w.words[0] == [0xA5] + [x ^ 0xFF for x in BYTES[:-1]]
    assert not await w.flags() and w.level(3) == 1
    return w


async def i2c(bench, stretch=0.0):
    w = await bench.open(program("i2c_controller"), modes={0: "od", 1: "od"})
    dev = I2cTarget(w, stretch=stretch)
    w.send(I2C)
    await w.play(1.2e-3 + 2 * len(I2C) * w.latency, until=lambda: len(w.words[0]) == len(I2C))
    await w.play(20e-6)                                   # the last stop follows the last word
    got = w.words[0]
    assert dev.mem == {0x10: 0xDE, 0x11: 0xAD}
    assert got[-2:] == [0xDE << 1, 0xAD << 1 | 1]
    assert [x & 1 for x in got[:-1]] == [0] * 8
    assert (dev.starts, dev.stops) == (3, 2) and not await w.flags()
    return w


async def i2c_nobody_home(bench):
    w = await bench.open(program("i2c_controller"), modes={0: "od", 1: "od"})
    w.send([START | STOP | 0x42])
    await w.play(1e-4, until=lambda: w.words[0])
    assert w.words[0] == [0x42 << 1 | 1]
    return w
