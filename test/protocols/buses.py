# SPDX-License-Identifier: Apache-2.0
from protocols.bench import program
from protocols.devices import FussySpiTarget, I2cTarget, LpcPort, SpiTarget

BYTES = [0x9F, 0x00, 0xFF, 0x55, 0x81]
START, STOP, READ, NACK = 0x100, 0x200, 0x400, 0x800
PULSES = [(1000, 1500), (1500, 2000), (2000, 999), (1234, 600)]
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


async def margins(bench, setup, hold):
    """Finds the setup and hold time of a device from nothing but its answers, by moving the data pin while the program
    runs unchanged. Returns both in seconds."""
    rate, half = 10000000, 3 * 256
    w = await bench.open(program("spi_controller", RATE=rate), modes={2: "in"}, calibrate=True)
    FussySpiTarget(w, 0, setup, hold)

    async def works(skew):
        await w.set_skew(0, skew)
        done = len(w.words[0]) + 3
        w.send([0x55, 0xCA, 0x100])
        await w.play(10e-6 + 8 * w.latency, until=lambda: len(w.words[0]) == done)
        await w.play(1e-6)
        return w.words[0][-3:] == [0xA5, 0xAA, 0x35]

    limits = []
    for bad in (half + 40, -half - 40):
        good = 0
        assert await works(good) and not await works(bad)
        while abs(bad - good) > 1:
            middle = (good + bad) // 2
            good, bad = (middle, bad) if await works(middle) else (good, middle)
        limits.append(half - abs(good))
    assert not await w.flags()
    return [x / w.units(1) for x in limits]


async def i2c(bench, stretch=0.0, clock=60):
    w = await bench.open(program("i2c_controller", clock=clock), modes={0: "od", 1: "od"})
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


async def lpc(bench):
    w = await bench.open(program("lpc"), modes={p: "od" for p in range(4)})
    port, slow = LpcPort(w, 0x2E, 0xFF), LpcPort(w, 0x4E, 0x3C, wait=6)
    w.send([1 << 24 | 0xA5 << 16 | 0x2E, 0x2E, 0x60, 0x4E, 0x2E])
    await w.play(5 * 60e-6, until=lambda: len(w.words[0]) == 5)
    assert w.words[0] == [0, 0xA5, 0x100, 0x3C, 0xA5] and port.writes == [0xA5] and not slow.writes
    assert not await w.flags()
    return w


async def servos(bench):
    """Four at once. Every pulse has to be as long as asked, and one has to start every 20 ms."""
    w = await bench.open(program("servo"))
    edges = []
    w.watch(lambda w, t, pin, level: edges.append((pin, t, level)))
    for i, (us, us2) in enumerate(PULSES):
        w.send([3 << 16 | us, 2 << 16 | us2], thread=i)
    await w.play(0.105)
    for i, (us, us2) in enumerate(PULSES):
        mine = [(t, level) for pin, t, level in edges if pin == i and t > w.units(1e-6)]
        rises, falls = [t for t, level in mine if level], [t for t, level in mine if not level]
        assert [(b - a) / w.units(1e-6) for a, b in zip(rises, falls)] == [us] * 3 + [us2] * 2
        assert all(b - a == w.units(20e-3) for a, b in zip(rises[:2], rises[1:3])) and rises[4] - rises[3] == w.units(20e-3)
        assert not await w.flags(i)
    return w
