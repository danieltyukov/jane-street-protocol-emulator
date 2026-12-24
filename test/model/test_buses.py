# SPDX-License-Identifier: Apache-2.0
import pytest
from conftest import needs_sigrok
from devices import I2cTarget, SpiTarget, sigrok
from vernier.model import World

BYTES = [0x9F, 0x00, 0xFF, 0x55, 0x81]


def drain(w):
    got = []
    return got, lambda: got.extend(w.to_host.popleft() for _ in range(len(w.to_host)))


def spi(program, mode, rate):
    w = World(program("spi_controller", MODE=mode, RATE=rate))
    dev = SpiTarget(w, mode)
    w.from_host.extend(BYTES[:-1] + [BYTES[-1] | 0x100])
    got, poll = drain(w)
    w.run(60 / rate + 30e-6, until=poll)
    return w, dev, got


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
@pytest.mark.parametrize("rate", [1000000, 4000000, 15000000])
def test_spi(program, mode, rate):
    w, dev, got = spi(program, mode, rate)
    assert dev.got == BYTES
    assert got == [0xA5] + [x ^ 0xFF for x in BYTES[:-1]]
    assert not w.threads[0].flags and w.level(3) == 1


@needs_sigrok
@pytest.mark.parametrize("mode", [0, 3])
def test_spi_sigrok(program, tmp_path, mode):
    w, _, _ = spi(program, mode, 1000000)
    got = sigrok(w, dict(clk=1, mosi=0, miso=2, cs=3),
                 f"spi:clk=clk:mosi=mosi:miso=miso:cs=cs:cpol={mode >> 1}:cpha={mode & 1}", "spi=mosi-data", tmp_path)
    assert [int(x, 16) for x in got] == BYTES


START, STOP, READ, NACK = 0x100, 0x200, 0x400, 0x800
I2C = [START | 0xA0, 0x10, 0xDE, STOP | 0xAD, START | 0xA0, 0x10, START | 0xA1, READ, READ | NACK | STOP]


def i2c(program, words, **kw):
    w = World(program("i2c_controller"))
    w.mode[0] = w.mode[1] = "od"
    dev = I2cTarget(w, **kw)
    w.from_host.extend(words)
    got, poll = drain(w)
    w.run(1.2e-3, until=poll)
    return w, dev, got


@pytest.mark.parametrize("stretch", [0.0, 5e-6])
def test_i2c(program, stretch):
    w, dev, got = i2c(program, I2C, stretch=stretch)
    assert dev.mem == {0x10: 0xDE, 0x11: 0xAD}
    assert got[-2:] == [0xDE << 1, 0xAD << 1 | 1]
    assert [x & 1 for x in got[:-1]] == [0] * 8
    assert (dev.starts, dev.stops) == (3, 2) and not w.threads[0].flags


def test_i2c_nobody_home(program):
    _, _, got = i2c(program, [START | STOP | 0x42])
    assert got == [0x42 << 1 | 1]


@needs_sigrok
def test_i2c_sigrok(program, tmp_path):
    w, _, _ = i2c(program, I2C)
    got = sigrok(w, dict(scl=0, sda=1), "i2c:scl=scl:sda=sda", "i2c=data-write:data-read", tmp_path)
    assert [int(x.split()[-1], 16) for x in got] == [0x10, 0xDE, 0xAD, 0x10, 0xDE, 0xAD]
