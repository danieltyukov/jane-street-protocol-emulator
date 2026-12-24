#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Measures the setup and hold time of a real chip, the audio codec of the PYNQ-Z2, in fractions of a clock.

Usage: fpga/margins.py MHZ [file.bit]

programs/spi_controller.s writes registers of the codec, unchanged, while the skew of the data pin moves all its edges
against the clock's. What was written is then read back without skew. Where the data stops arriving is the limit of
the codec, and its datasheet promises 5 ns on both sides.

The codec leaves its I2C mode with the first use of its select line and only returns to it when it loses power.
"""
import sys
import time

from bench import Bench, load

SCK, MISO, CS, MOSI = range(4)
MODES = {SCK: "pp", MISO: "in", CS: "pp", MOSI: "pp"}
LAST = 0x100
VOLUME = 0x401A                      # digital volume of the ADC, left and right: eight bits each, all of them used


class Spi:
    def __init__(self, bench, rate):
        self.bench = bench
        bench.run("spi_controller", MODES, MOSI=MOSI, SCK=SCK, MISO=MISO, CS=CS, RATE=rate)

    def transfer(self, *data):
        words = list(data)
        words[-1] |= LAST
        return self.bench.talk(words, len(words))

    def write(self, address, *data):
        self.transfer(0, address >> 8, address & 255, *data)

    def read(self, address, count=1):
        return self.transfer(1, address >> 8, address & 255, *[0] * count)[3:]

    def skew(self, units):
        self.bench.do(self.bench.host.pin(MOSI, "pp", units))


def arrives(spi, units, tries=4):
    """How many of the written pairs come back right when the data line is `units`/256 clock late."""
    good = 0
    for i in range(tries):
        pair = (0x55, 0xAA) if i % 2 else (0xAA, 0x55)
        spi.write(VOLUME, *(x ^ 0xFF for x in pair))
        spi.skew(units)
        spi.write(VOLUME, *pair)
        spi.skew(0)
        good += tuple(spi.read(VOLUME, 2)) == pair
    return good


def edge(spi, good, bad, tries):
    """Bisection between a skew that works and one that does not."""
    while abs(good - bad) > 1:
        middle = (good + bad) // 2
        if arrives(spi, middle, tries) == tries:
            good = middle
        else:
            bad = middle
    return good


def main():
    mhz = float(sys.argv[1])
    if len(sys.argv) > 2:
        load(sys.argv[2])
        time.sleep(0.5)
    b = Bench(mhz)
    b.do(b.host.check())
    c = b.do(b.host.calibrate(MOSI))
    ns = 1000 / mhz
    print(f"one output step is {ns / c['out_steps_per_clock']:.3f} ns, one input step {ns / c['steps_per_clock']:.3f} ns")
    rate = 5_000_000
    spi = Spi(b, rate)
    for _ in range(3):
        spi.transfer(0)              # three uses of the select line switch the codec to SPI
    spi.write(0x4000, 0x01)          # its core clock, without which the other registers do not answer
    print("clock register:", [hex(x) for x in spi.read(0x4000)], "skew 0:", arrives(spi, 0), "of 4")
    half = 1e9 / rate / 2
    late, early = edge(spi, 0, 1023, 8), edge(spi, 0, -1024, 8)
    print(f"works from {early * ns / 256:.2f} to {late * ns / 256:.2f} ns of skew at {rate / 1e6} MHz")
    print(f"setup time {half - late * ns / 256:.2f} ns, hold time {half + early * ns / 256:.2f} ns")
    print("flags:", b.do(b.host.flags()))
    b.board.close()


if __name__ == "__main__":
    main()
