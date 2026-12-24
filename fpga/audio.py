#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Plays a tone through a real audio codec, records it again, and turns the volume down meanwhile. Two buses at once, three threads.

Usage: fpga/audio.py [file.bit]           the bitstream runs at 40 MHz, see fpga/README.md

programs/spi_controller.s sets the registers of the ADAU1761 on the PYNQ-Z2 and programs/i2s_analyzer.s is its audio bus, both
unchanged and at the same time. No cable is needed: the tone leaves at the headphone socket and a trace of it crosses over to the
line input, 100 dB below full scale. It is found by adding up two seconds in step with the tone. Each time the codec is told over
SPI to play softer, the recording has to become softer by the same number of decibels.

Run it before margins.py and limits.py, or switch the board off and on: writes that were mistimed on purpose also reach registers of the
codec that its data sheet does not list, and with them its converters.
"""
import cmath
import math
import sys
import time

from bench import Bench, load
from margins import CS, LAST, MISO, MODES, MOSI, SCK
from protocols.bench import source
from vernier.asm import link
from vernier.host import DMEM

MHZ, N, FULL = 40, 48, 2**23 - 1
BCLK, LRCLK, DAC, ADC = 4, 5, 6, 7
SOFTER = (0x402B, 0x402C)            # digital volume of the DAC, left and right, in steps of -0.375 dB
# Clocks on, codec at the other end of the clocks, 64 of them in a frame, line input +6 dB to the ADCs, serial data to the DACs, and the DACs
# through the mixers to the headphone and line outputs. Bits and addresses are those of the data sheet.
SETTINGS = {0x4000: 0x01, 0x40F9: 0x7F, 0x40FA: 0x03, 0x4008: 0, 0x4009: 0, 0x400A: 0x01, 0x400B: 0x07, 0x400C: 0x01, 0x400D: 0x07,
            0x400E: 0, 0x400F: 0, 0x4010: 0, 0x4011: 0, 0x4012: 0, 0x4013: 0, 0x4014: 0, 0x4015: 0, 0x4016: 0, 0x4017: 0, 0x4018: 0,
            0x4019: 0x33, 0x401A: 0, 0x401B: 0, 0x401C: 0x21, 0x401D: 0, 0x401E: 0x41, 0x401F: 0, 0x4020: 0x03, 0x4021: 0x09, 0x4022: 0,
            0x4023: 0xE7, 0x4024: 0xE7, 0x4025: 0xE6, 0x4026: 0xE6, 0x4027: 0, 0x4028: 0, 0x4029: 0x03, 0x402A: 0x03, 0x402B: 0, 0x402C: 0,
            0x402D: 0xAA, 0x402F: 0xAA, 0x4030: 0, 0x4031: 0x08, 0x4036: 0x03, 0x40F2: 0x01, 0x40F3: 0x01, 0x40F4: 0, 0x40F5: 0,
            0x40F6: 0, 0x40F7: 0, 0x40F8: 0}


class Audio:
    def __init__(self, bench):
        self.bench, self.host, self.do = bench, bench.host, bench.do
        host, do = self.host, self.do
        do(host.stop(0, 1, 2, 3))
        for pin in range(8):
            do(host.pin(pin, {**MODES, BCLK: "pp", LRCLK: "pp", DAC: "pp"}.get(pin, "in")))
        do(host.load(link(source("spi_controller", MHZ, MOSI=MOSI, SCK=SCK, MISO=MISO, CS=CS, RATE=1_000_000),
                          source("i2s_analyzer", MHZ, OUT=DAC, CLK=BCLK, SIDE=LRCLK, IN=ADC))))
        do(host.clear())
        for words in host.received:
            words.clear()
        do(host.start(0, 1, 2))
        for _ in range(3):
            self.transfer(0)                              # three uses of the select line switch the codec to SPI
        for address, value in SETTINGS.items():
            self.write(address, value)
        wrong = [hex(a) for a, v in SETTINGS.items() if self.read(a) != v]
        if wrong:
            raise RuntimeError(f"registers that did not keep their value: {wrong}")
        self.play(0)
        do(host.send(1, 0))

    def transfer(self, *data):
        words = list(data)
        words[-1] |= LAST
        return self.bench.talk(words, len(words))

    def write(self, address, value):
        self.transfer(0, address >> 8, address & 255, value)

    def read(self, address):
        return self.transfer(1, address >> 8, address & 255, 0)[3]

    def play(self, amplitude):
        wave = [round(amplitude * FULL * math.sin(2 * math.pi * i / N)) & 0xFFFFFF for i in range(N)]
        self.do(self.host.write(DMEM, *wave, wave[0]))

    def listen(self, seconds=2.0):
        """The tone in what is recorded now, left and right: amplitude in dB below full scale."""
        periods = round(seconds * 12e6 / 256 / N)
        sums = self.bench.talk([periods * N], 2 * N, thread=2, seconds=seconds + 2)
        values = [(s - ((s & 1 << 31) << 1)) / periods / FULL for s in sums]
        return [20 * math.log10(max(1e-12, abs(sum(v * cmath.exp(-2j * math.pi * i / N) for i, v in enumerate(side))) * 2 / N))
                for side in (values[:N], values[N:])]


def main():
    if len(sys.argv) > 1:
        load(sys.argv[1])
        time.sleep(0.5)
    b = Bench(MHZ)
    b.do(b.host.check())
    audio = Audio(b)
    time.sleep(2)                                         # the ADC's high-pass filter settles
    silent = audio.listen()
    audio.play(0.99)
    loud = audio.listen()
    side = 0 if loud[0] - silent[0] > loud[1] - silent[1] else 1
    print(f"tone off  {silent[side]:7.1f} dB\ntone on   {loud[side]:7.1f} dB, {'right' if side else 'left'} side")
    for steps in (8, 16, 32, 48):
        for address in SOFTER:
            audio.write(address, steps)
        time.sleep(0.1)
        print(f"softer by {steps * 0.375:4.1f} dB, recorded softer by {loud[side] - audio.listen()[side]:5.2f} dB")
    audio.play(0)
    flags = {k: v for k, v in b.do(b.host.flags()).items() if v and k != "running"}
    print("flags:", flags or "none")
    b.board.close()


if __name__ == "__main__":
    main()
