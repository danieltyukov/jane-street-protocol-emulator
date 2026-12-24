#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The chip as a monitor: a computer whose HDMI output is connected to the board's HDMI IN reads its description over I2C.

Usage: fpga/monitor.py [file.bit] [--off]. The bitstream is the one with fpga/pynq_z2/pins_hdmi.xdc: p0 is the display's SCL, p1 its
SDA and p2 hot plug detect. programs/i2c_memory.s holds the 128 bytes, and a third thread says that a monitor is there.
"""
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "test"), str(ROOT / "fpga")]
from protocols.bench import source                                        # noqa: E402
from vernier.asm import link                                              # noqa: E402
from vernier.host import DMEM                                             # noqa: E402

MHZ = 40
MODES = {0: "od", 1: "od", 2: "pp"}
PRESENT = """
.clock 60MHz
.equ LEVEL 1
.equ PAUSE 100ms
.thread 0
        sync 64clk
        pin  1 << 2, 0           ; unplugged for 0.3 s, so that the computer looks again
        li   r0, 3
        liw  r1, PAUSE
off:    adv  r1
        wait 0
        sub  r0, r0, 1
        bne  r0, 0, off
        sync 64clk
        pin  1 << 2, LEVEL << 2
        halt
"""


def edid(name="Vernier"):
    """The description of a monitor (EDID 1.3) that can show 640 x 480 pixels at 60 Hz, the one format each must have."""
    maker = sum(ord(c) - 64 << s for c, s in zip("VRN", (10, 5, 0)))
    colours = bytes.fromhex("ee91a3544c99260f5054")                       # sRGB
    timing = bytes.fromhex("d5 09 80 a0 20 e0 2d 10 10 60 a2 00 00 00 00 00 00 18")    # 25.17 MHz, 640 + 160 by 480 + 45
    text = lambda kind, s: bytes([0, 0, 0, kind, 0]) + (s.encode() + b"\n").ljust(13)[:13]
    limits = bytes([0, 0, 0, 0xFD, 0, 59, 61, 31, 32, 3, 0, 10]) + b" " * 6
    block = bytes.fromhex("00ffffffffffff00") + maker.to_bytes(2, "big") + (1).to_bytes(2, "little") + (1).to_bytes(4, "little") \
        + bytes([52, 2026 - 1990, 1, 3, 0x80, 0, 0, 120, 0x0A]) + colours + bytes([0x20, 0, 0]) + b"\x01\x01" * 8 \
        + timing + text(0xFC, name) + limits + text(0xFE, "I2C by thread") + b"\0"
    assert len(block) == 127
    return block + bytes([-sum(block) % 256])


def program(clock=MHZ, present=True, pause="100ms"):
    return link(source("i2c_memory", clock), (PRESENT.replace("60MHz", f"{clock}MHz"), dict(LEVEL=int(present), PAUSE=pause)))


def main():
    from bench import Bench, load
    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    if files:
        load(files[0])
        time.sleep(1)
    b = Bench(MHZ)
    print(f"steps in half a clock {b.do(b.host.calibrate())}")
    prog = program(present="--off" not in sys.argv)
    b.do(b.host.stop(0, 1, 2, 3))
    for p in range(8):
        b.do(b.host.pin(p, MODES.get(p, "in"), 0))
    b.do(b.host.load(prog))
    b.do(b.host.write(DMEM, *edid()))
    b.do(b.host.clear())
    b.do(b.host.start(*prog.entry))
    print(f"threads {sorted(prog.entry)} run, {len(prog.words)} instructions; flags {b.do(b.host.flags())}")


if __name__ == "__main__":
    main()
