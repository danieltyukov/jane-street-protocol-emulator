#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Brings the chip up on a PYNQ-Z2 and talks to the audio codec on the board. Usage: fpga/bench.py MHZ [file.bit]

With a bitstream it is loaded first (openFPGALoader). Everything after that is the chip's normal host interface.
"""
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "test")]
from protocols.bench import program                                       # noqa: E402
from vernier.asm import assemble                                         # noqa: E402
from vernier.host import DMEM                                            # noqa: E402
from vernier.jtag import Board                                           # noqa: E402

START, STOP, READ, NACK = 0x100, 0x200, 0x400, 0x800
CODEC = 0x3B                         # ADAU1761 with both address pins high


def load(path):
    subprocess.run(["openFPGALoader", "-b", "pynq_z2", str(path)], check=True, capture_output=True)


# Times 64 rising and 64 falling edges of a pin with the pin's own input, at every fourth fraction of a clock.
PATH = """
.clock 40MHz
.equ PIN 0
.thread 0
        cfg  timed, 8 | PIN
        liw  r7, 64clk
        li   r5, 0
        li   r6, 0
        sync 64clk
        pin  1 << PIN, 0
        wait 40clk
next:   sync 64clk
        adv  r5
        pin  1 << PIN, 1 << PIN
        gett r1
        edge r2, rise, r7, none
        sub  r2, r2, r1
        st   r2, [r6]
        sett r1
        adv  40clk
        pin  1 << PIN, 0
        gett r1
        edge r2, fall, r7, none
        sub  r2, r2, r1
        st   r2, [r6 + 64]
        add  r5, r5, 4
        add  r6, r6, 1
        blt  r6, 64, next
        sync 64clk
        pin  1 << PIN, 1 << PIN
none:   cfg  timed, 0
        push r6
        halt
"""


class Bench:
    def __init__(self, mhz):
        self.board, self.mhz = Board(), mhz
        self.host, self.do = self.board.host, self.board.do

    def run(self, name, modes, skew=None, threads=None, **settings):
        prog = program(name, clock=self.mhz, **settings)
        self.do(self.host.stop(0, 1, 2, 3))
        self.do(self.host.poll())                             # words left over from the program before
        for p in range(8):
            self.do(self.host.pin(p, modes.get(p, "in"), (skew or {}).get(p, 0)))
        self.do(self.host.load(prog))
        self.do(self.host.clear())
        for w in self.host.received:
            w.clear()
        self.do(self.host.start(*(threads or prog.entry)))
        return prog

    def talk(self, words, answers, thread=0, seconds=2.0):
        """Sends the words and waits for so many answers."""
        got, end = self.host.received[thread], time.time() + seconds
        first = len(got)
        for w in words:
            self.do(self.host.send(thread, w))
        while len(got) < first + answers:
            self.do(self.host.poll())
            if time.time() > end:
                raise TimeoutError(f"{len(got) - first} of {answers} answers; flags {self.do(self.host.flags())}")
        return got[first:]


    def path(self, pin):
        """How long an edge takes from the edge placer to the pad and back in, in ns: rising, falling.

        What is outside sees a pin early or late by the way out. The difference between two pins is this one's, if their ways in
        are equally long. In an FPGA it can be several ns and is another one in every build."""
        self.do(self.host.stop(0, 1, 2, 3))
        self.do(self.host.pin(pin, "pp"))
        self.do(self.host.load(assemble(PATH, settings=dict(PIN=pin))))
        self.do(self.host.clear())
        self.do(self.host.start(0))
        if self.talk([], 1) != [64]:
            raise RuntimeError(f"p{pin} does not follow its own output")
        times = [w - (w >> 31 << 32) for w in self.do(self.host.read(DMEM, 128))]
        return tuple(sum(x) / 64 / 256 * 1000 / self.mhz for x in (times[:64], times[64:]))


class Codec:
    """Registers of the ADAU1761 through programs/i2c_controller.s on p0 and p1."""

    def __init__(self, bench, device=CODEC):
        self.bench, self.device = bench, device

    def write(self, address, *data):
        words = [START | self.device << 1, address >> 8, address & 255, *data]
        words[-1] |= STOP
        got = self.bench.talk(words, len(words))
        if any(w & 1 for w in got):
            raise RuntimeError(f"not acknowledged: {[hex(w) for w in got]}")

    def read(self, address, count=1):
        words = [START | self.device << 1, address >> 8, address & 255, START | self.device << 1 | 1] + [READ] * count
        words[-1] |= NACK | STOP
        got = self.bench.talk(words, len(words))
        if any(w & 1 for w in got[:4]):
            raise RuntimeError(f"not acknowledged: {[hex(w) for w in got]}")
        return [w >> 1 for w in got[4:]]


def main():
    if len(sys.argv) > 2:
        load(sys.argv[2])
        time.sleep(0.5)
    b = Bench(float(sys.argv[1]))
    b.do(b.host.check())
    print("chip answers over JTAG")
    for pin in range(8):
        c = b.do(b.host.calibrate(pin))
        print(f"p{pin}: {c['steps_per_clock']:.1f} input steps and {c['out_steps_per_clock']:.1f} output steps in a clock, "
              f"clock high {100 * c['duty']:.1f} %, worst edge off by {c['worst']:.2f} input steps")
    b.run("i2c_controller", {0: "od", 1: "od"})
    codec = Codec(b)
    codec.write(0x4000, 0x01)        # core clock on, so that the other registers can be reached
    print("codec registers 4000 to 4002:", [hex(codec.read(0x4000 + i)[0]) for i in (0, 9, 10)])
    codec.write(0x401C, 0x5A)
    print("codec register 401c written with 5a, read back:", hex(codec.read(0x401C)[0]))
    print("flags:", b.do(b.host.flags()))
    b.board.close()


if __name__ == "__main__":
    main()
