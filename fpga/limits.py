#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fills in the SPI timing table of a real chip, the audio codec of the PYNQ-Z2: four limits found by trying, and one delay.

Usage: fpga/limits.py [file.bit]          the bitstream runs at 40 MHz, see fpga/README.md

- Data: programs/spi_controller.s runs unchanged, and the skew register moves the data against the clock until a write is lost.
- Select line: SELECT below makes the same write slowly, with the select line 50 ns before the first or 50 ns after the last
  rising clock edge, from where its skew register moves it.
- The codec's answer: programs/spi_controller.s reads, while two more threads note when the clock and the answer change. They
  swap pins halfway, which takes out the difference between their timers.

The pins' own delays are measured first and taken out of the four limits.
"""
import sys
import time

from bench import Bench, load
from margins import CS, MISO, MODES, MOSI, SCK, VOLUME, Spi
from protocols.bench import source
from vernier.asm import assemble, link
from vernier.host import DMEM

MHZ = 40
NS = 1000 / MHZ / 256                # one unit of skew, 1/256 clock

# One write of 40 bits at 250 kHz
SELECT = f"""
.clock {MHZ}MHz
.equ BEFORE 1us                  ; from the select line to the first rising clock edge
.thread 0
        sync 64clk
        pin  1 << {CS} | 1 << {SCK} | 1 << {MOSI}, 1 << {CS}
start:  pop  r0                  ; bits 39 to 8, highest first
        pop  r1                  ; bits 7 to 0, in the top bits
        li   r3, 40
        sync 64clk
        shr  r4, r0, 31 - {MOSI}
        pin  1 << {MOSI}, r4
        adv  1us
        pin  1 << {CS}, 0
        adv  BEFORE
bit:    pin  1 << {SCK}, 1 << {SCK}
        sub  r3, r3, 1
        beq  r3, 0, last
        shl  r0, r0, 1
        bne  r3, 8, same
        add  r0, r1, 0
same:   shr  r4, r0, 31 - {MOSI}
        adv  2us
        pin  1 << {SCK}, 0
        pin  1 << {MOSI}, r4
        adv  2us
        beq  r0, r0, bit
last:
"""
RISES = f"        pin  1 << {CS}, 1 << {CS}\n"
FALLS = f"        pin  1 << {SCK}, 0\n"
SOON = "        adv  50ns\n" + RISES + "        adv  2us\n" + FALLS
LATER = "        adv  2us\n" + FALLS + "        adv  1us\n" + RISES
END = """        adv  1us
        wait 0
        push r3
        beq  r0, r0, start
"""

# Notes the times of all edges on one pin in data memory, and returns how many there were.
NOTE = f"""
.clock {MHZ}MHz
.equ PIN 0
.equ PLACE 0
.thread 0
start:  pop  r0
        liw  r7, 50ms            ; the laptop sends the bytes one by one, and may take its time
        li   r2, PLACE
        cfg  timed, 8 | PIN
        sync 0
next:   edge r1, either, r7, end
        st   r1, [r2]
        add  r2, r2, 1
        beq  r0, r0, next
end:    cfg  timed, 0
        sub  r1, r2, PLACE
        push r1
        beq  r0, r0, start
"""


def pair(i):
    return (0x55, 0xAA) if i % 2 else (0xAA, 0x55)


class Table:
    def __init__(self, bench):
        self.bench, self.host, self.do = bench, bench.host, bench.do
        self.slow = Spi(bench, 1_000_000)

    def on_time(self):
        """A trial whose edges were not where they were asked to be says nothing."""
        flags = self.do(self.host.flags())
        if flags["close"] or flags["late"]:
            raise RuntimeError(f"the chip could not place the edges: {flags}")

    def begin(self, program, *threads):
        self.do(self.host.load(program))
        self.do(self.host.clear())
        for w in self.host.received:
            w.clear()
        self.do(self.host.start(*threads))

    def data(self, spi, units, tries):
        """How many writes arrive when the data is `units`/256 clock later than it should be."""
        good = 0
        for i in range(tries):
            spi.write(VOLUME, *(x ^ 0xFF for x in pair(i)))
            spi.write_skewed(VOLUME, *pair(i), skew=units)
            self.on_time()
            good += tuple(spi.read(VOLUME, 2)) == pair(i)
        return good

    def select(self, units, tries, start):
        """The same for the select line, at the start or at the end of a write."""
        good, program = 0, assemble(SELECT + (LATER if start else SOON) + END, settings=dict(BEFORE="50ns") if start else {})
        for i in range(tries):
            self.slow.write(VOLUME, *(x ^ 0xFF for x in pair(i)))
            self.do(self.host.stop(0, 1, 2, 3))
            self.do(self.host.pin(CS, "pp", units))
            self.begin(program, 0)
            high, low = pair(i)
            self.bench.talk([VOLUME << 8 | high, low << 24], 1)
            self.on_time()
            self.do(self.host.pin(CS, "pp", 0))
            self.slow.rate = None                         # its program is gone
            good += tuple(self.slow.read(VOLUME, 2)) == pair(i)
        return good

    def answer(self, clock, data, rate=250_000):
        """Times in ns from a falling clock edge to the change of the codec's output that follows it. `clock` and `data` are the
        threads that note them."""
        self.slow.write(VOLUME, 0x55, 0x55)
        self.do(self.host.stop(0, 1, 2, 3))
        self.begin(link(source("spi_controller", MHZ, MOSI=MOSI, SCK=SCK, MISO=MISO, CS=CS, RATE=rate),
                        *[(NOTE, dict(PIN=SCK, PLACE=0) if t == clock else dict(PIN=MISO, PLACE=128)) for t in (1, 2)]), 0, 1, 2)
        self.slow.rate = None
        for t in (1, 2):
            self.do(self.host.send(t, 0))
        got = self.bench.talk([1, VOLUME >> 8, VOLUME & 255, 0, 0x100], 5)
        end = time.time() + 2
        while not (self.host.received[1] and self.host.received[2]):
            self.do(self.host.poll())
            if time.time() > end:
                raise TimeoutError("the edges were not noted")
        clocks, answers = self.host.received[clock][0], self.host.received[data][0]
        if got[3:] != [0x55, 0x55] or clocks != 80 or answers < 2 or self.do(self.host.flags())["lost"]:
            raise RuntimeError(f"not a clean transfer: {got}, {clocks} and {answers} edges")
        falls = self.do(self.host.read(DMEM, clocks))[1::2]
        since = [min((t - f) % 2**32 for f in falls) * NS for t in self.do(self.host.read(DMEM + 128, answers))]
        return [s for s in since if s < 150]              # the others belong to the select line, which rises 200 ns after the last


def last_good(trial, bad):
    """The last whole number on the way from 0 to `bad` with which every write arrives. With `bad` itself some must be lost."""
    if trial(bad, 4) == 4:
        raise RuntimeError(f"still works at {bad}: the limit is out of reach")
    good = 0
    while abs(good - bad) > 1:
        middle = (good + bad) // 2
        if trial(middle, 8) == 8:
            good = middle
        else:
            bad = middle
    return good


def main():
    if len(sys.argv) > 1:
        load(sys.argv[1])
        time.sleep(0.5)
    b = Bench(MHZ)
    b.do(b.host.check())
    b.do(b.host.calibrate(MOSI))
    table = Table(b)
    for _ in range(3):
        table.slow.transfer(0)                            # three uses of the select line switch the codec to SPI
    table.slow.write(0x4000, 0x01)
    if table.slow.read(0x4000) != [1]:
        raise RuntimeError("the codec does not answer")
    fast, half, gap = Spi(b, 8_000_000), 640, 512         # in units: half a clock period, and 50 ns
    clock, select, data = b.path(SCK)[0], b.path(CS), sum(b.path(MOSI)) / 2
    table.slow.rate = None
    print(f"behind the rising clock edge: data {data - clock:.2f} ns, select line {select[1] - clock:.2f} (falling) and {select[0] - clock:.2f} ns")
    for name, sheet, trial, sign, room, late in (
            ("data before the rising clock edge", 5, lambda u, n: table.data(fast, u, n), 1, half, data),
            ("data after the rising clock edge", 5, lambda u, n: table.data(fast, u, n), -1, half, data),
            ("select low before the first rising edge", 5, lambda u, n: table.select(u, n, True), 1, gap, select[1]),
            ("select low after the last rising edge", 10, lambda u, n: table.select(u, n, False), -1, gap, select[0])):
        limit = (room - sign * last_good(trial, sign * (room + 256))) * NS - sign * (late - clock)
        print(f"{name:41} {limit:6.2f} ns, data sheet {sheet} ns", flush=True)
    one, two = ([t for _ in range(3) for t in table.answer(*x)] for x in ((1, 2), (2, 1)))
    apart = (sum(one) / len(one) - sum(two) / len(two)) / 2
    times = [t - apart for t in one] + [t + apart for t in two]
    print(f"answer after the falling clock edge       {min(times):6.2f} to {max(times):.2f} ns, {len(times)} edges, not in the data sheet's table")
    table.slow.write(VOLUME, 0, 0)
    b.board.close()


if __name__ == "__main__":
    main()
