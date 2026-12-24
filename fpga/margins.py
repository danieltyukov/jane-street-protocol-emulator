#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Measures the setup and hold time of a real chip, the audio codec of the PYNQ-Z2, in fractions of a clock.

Usage: fpga/margins.py MHZ [file.bit]

programs/spi_controller.s writes registers of the codec, unchanged, while the skew of the data pin moves all its edges
against the clock's. What was written is then read back without skew. Where the data stops arriving is the limit of
the codec, and its datasheet promises 5 ns on both sides. The pins' own delays are measured first and taken out.

The codec leaves its I2C mode with the first use of its select line and only returns to it when it loses power.
"""
import sys
import time

from bench import Bench, Codec, load

SCK, MISO, CS, MOSI = range(4)
MODES = {SCK: "pp", MISO: "in", CS: "pp", MOSI: "pp"}
LAST = 0x100
VOLUME = 0x401A                      # digital volume of the ADC, left and right: eight bits each, all of them used


class Spi:
    """The codec's registers through programs/spi_controller.s. Reading goes slower: its output needs the time."""

    def __init__(self, bench, write_rate, read_rate=2_000_000):
        self.bench, self.rates, self.rate = bench, (write_rate, read_rate), None

    def transfer(self, *data, rate=None):
        rate = rate or self.rates[1]
        if rate != self.rate:
            self.rate = rate
            self.bench.run("spi_controller", MODES, MOSI=MOSI, SCK=SCK, MISO=MISO, CS=CS, RATE=rate)
        words = list(data)
        words[-1] |= LAST
        return self.bench.talk(words, len(words))

    def write(self, address, *data):
        self.transfer(0, address >> 8, address & 255, *data)

    def read(self, address, count=1):
        return self.transfer(1, address >> 8, address & 255, *[0] * count)[3:]

    def write_skewed(self, address, *data, skew):
        """One write at full speed with the data line `skew`/256 clock late."""
        self.transfer(0, rate=self.rates[0])              # loads the program with a transfer that says nothing
        self.bench.do(self.bench.host.pin(MOSI, "pp", skew))
        self.transfer(0, address >> 8, address & 255, *data, rate=self.rates[0])
        self.bench.do(self.bench.host.pin(MOSI, "pp", 0))


def wake(bench):
    """Gets the codec out of its I2C mode for good. A mistimed write can put it back there, by hitting a register at 0x403D."""
    for device in range(0x38, 0x3C):                      # its address follows two pins that now have other uses
        bench.run("i2c_controller", {SCK: "od", MISO: "od"})
        try:
            Codec(bench, device).write(0x403D, 0)
        except RuntimeError:
            pass                                          # it leaves at once and does not acknowledge the last byte either
    spi = Spi(bench, 1_000_000)
    for _ in range(3):                                    # three uses of the select line switch it to SPI
        spi.transfer(0)
    spi.write(0x4000, 0x01)
    if arrives(spi, 0) != 4:
        raise RuntimeError("the codec does not answer any more: switch the board off and on")


def arrives(spi, units, tries=4):
    """How many of the written pairs come back right when the data line is `units`/256 clock late."""
    good = 0
    for i in range(tries):
        pair = (0x55, 0xAA) if i % 2 else (0xAA, 0x55)
        spi.write(VOLUME, *(x ^ 0xFF for x in pair))
        spi.write_skewed(VOLUME, *pair, skew=units)
        good += tuple(spi.read(VOLUME, 2)) == pair
    return good


def edge(spi, bad, tries=8):
    """The last skew that works on the way from 0 to `bad`, which must not work."""
    if arrives(spi, bad) == 4:
        raise RuntimeError(f"still works at a skew of {bad}: the limit is out of reach, use a faster clock")
    good = 0
    while abs(good - bad) > 1:
        middle = (good + bad) // 2
        if arrives(spi, middle, tries) == tries:
            good = middle
        else:
            bad = middle
    return good


def data_delay(bench):
    """How much later than the rising clock edge a data edge gets to the codec if both are asked for at the same time, in ns."""
    return sum(bench.path(MOSI)) / 2 - bench.path(SCK)[0]


def main():
    mhz = float(sys.argv[1])
    if len(sys.argv) > 2:
        load(sys.argv[2])
        time.sleep(0.5)
    b = Bench(mhz)
    b.do(b.host.check())
    c = b.do(b.host.calibrate(MOSI))
    ns = 1000 / mhz / 256                                 # one unit of skew
    behind = data_delay(b)
    print(f"one output step is {256 * ns / c['out_steps_per_clock']:.3f} ns, and the data pin is {behind:.2f} ns behind the clock pin")
    spi = Spi(b, 1_000_000)
    for _ in range(3):
        spi.transfer(0)                                   # three uses of the select line switch the codec to SPI
    spi.write(0x4000, 0x01)                               # its core clock, without which other registers do not answer
    if spi.read(0x4000) != [1]:
        raise RuntimeError("the codec does not answer")
    print("clock     data works from .. to      limit before / after the clock edge     both together")
    for rate in (6_000_000, 7_000_000, 8_000_000, 9_000_000, 10_000_000):
        half = 128 * round(256 * mhz * 1e6 / rate) // 256         # units from a change of the data to the clock edge
        spi = Spi(b, rate)
        if arrives(spi, 0) != 4:
            print(f"{rate / 1e6:4.0f} MHz  does not work without skew")
            continue
        late, early = edge(spi, min(1023, half + 128)), edge(spi, max(-1024, -half - 128))
        setup, hold = (half - late) * ns - behind, (half + early) * ns + behind
        print(f"{rate / 1e6:4.0f} MHz  {early * ns:8.2f} .. {late * ns:6.2f} ns     {setup:6.2f} / {hold:5.2f} ns"
              f"                      {setup + hold:5.2f} ns")
    spi = Spi(b, 1_000_000)
    spi.write(VOLUME, 0, 0)
    print("flags:", b.do(b.host.flags()))
    b.board.close()


if __name__ == "__main__":
    main()
