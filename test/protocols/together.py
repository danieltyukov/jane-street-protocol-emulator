# SPDX-License-Identifier: Apache-2.0
"""Several programs on one chip, each judged as if it were alone."""
from vernier.asm import link

from protocols.bench import source
from protocols.buses import BYTES, I2C
from protocols.devices import I2cTarget, SpiTarget, seconds, uart_receive

TEXT = b"four at once"
STREAM = BYTES * 8
LIGHTS = [0x102030, 0xFF0080, 0x00FF01, 0xABCDEF]


def pulses(wave):
    """(start, length) of every high pulse."""
    out, up = [], None
    for t, level in wave:
        if level and up is None:
            up = t
        elif not level and up is not None:
            out.append((up, t - up))
            up = None
    return out


async def four(bench):
    """I2C on p0 and p1, SPI on p2 to p5, a UART on p6 and a light strip on p7, with one thread each."""
    prog = link(source("i2c_controller"), source("spi_controller", RATE=10000000, MOSI=2, SCK=3, MISO=4, CS=5),
                source("uart_tx", BAUD=921600, TX=6), source("ws2812", PIN=7))
    assert sorted(prog.entry) == [0, 1, 2, 3]
    w = await bench.open(prog, modes={0: "od", 1: "od", 4: "in"})
    i2c, spi = I2cTarget(w), SpiTarget(w, 0, mosi=2, sck=3, miso=4, cs=5)
    await w.play(320e-6)                                     # the reset pause of the light strip
    w.send(I2C, 0)
    w.send(STREAM[:-1] + [STREAM[-1] | 0x100], 1)
    w.send(TEXT, 2)
    w.send(LIGHTS, 3)
    begin = w.now
    await w.play(2e-3 + 100 * w.latency, until=lambda: len(w.words[0]) == len(I2C) and len(w.words[1]) == len(STREAM)
                 and len(w.wave[7]) > 48 * len(LIGHTS))
    await w.play(150e-6)
    busy = [[t for t, _ in w.wave[pin] if t > begin] for pin in (0, 3, 6, 7)]
    assert min(x[-1] for x in busy) - max(x[0] for x in busy) > w.units(40e-6), "they ran one after the other"
    assert i2c.mem == {0x10: 0xDE, 0x11: 0xAD} and (i2c.starts, i2c.stops) == (3, 2)
    assert spi.got == STREAM and w.words[1] == [0xA5] + [x ^ 0xFF for x in STREAM[:-1]]
    got, _ = uart_receive(seconds(w, 6), 921600)
    assert bytes(got) == TEXT
    lit = pulses(seconds(w, 7))[-24 * len(LIGHTS):]
    assert [int("".join("1" if n > 0.525e-6 else "0" for _, n in lit[i:i + 24]), 2) for i in range(0, len(lit), 24)] == LIGHTS
    assert all(min(abs(n - 0.35e-6), abs(n - 0.7e-6)) < 0.02e-6 for _, n in lit)
    for thread in range(4):
        assert not await w.flags(thread)
    return w
