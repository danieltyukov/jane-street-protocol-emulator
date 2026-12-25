# SPDX-License-Identifier: Apache-2.0
"""The simulated chip behind the same interface as the reference model (test/protocols/bench.py).

Programs, words and flags go through the chip's own SPI port. Protocol pins are resolved the way a board does it: a
pull-up, whatever the chip drives and whatever the device drives, with low winning.
"""
import os

import cocotb
from cocotb.clock import Clock
from cocotb.simtime import get_sim_time
from cocotb.triggers import First, ReadOnly, ReadWrite, RisingEdge, Timer
from vernier.host import CAL, Host

PERIOD = 16666                       # ps
WRITE_HALF, READ_HALF = 2.05, 4.2    # half a period of the host's clock, in chip clocks


class Chip:
    grid = 0.25e-9 + 2e-12           # one step of the output delay line, and the simulator's resolution
    latency = 12e-6                  # what a word costs the host
    # Limits of the timing tests. Ideal lines: all alike, equal steps. The lines of a layout: neither.
    #   spread: steps between the earliest and the latest edge of one direction, against the time asked for
    #   match:  constant difference between directions, or between pins, in 1/256 clock
    #   margin: error of a measured setup or hold time
    #   seen:   input steps between the earliest and the latest of all edges the chip has timed, against the truth. In a layout
    #           rising edges are seen up to 1.3 steps after falling ones
    spread, match, margin, seen = (2.0, 9, 0.6e-9, 3.0) if "CALIBRATE" in os.environ else (1.25, 1, 0.45e-9, 1.4)
    # Off the typical corner the values after reset do not fit. Then the first test calibrates and, as on a real
    # board, the result is used from there on.
    always = "CALIBRATE" in os.environ
    known = None

    skipped = 0                                     # what `pause` has left out, in 1/256 clock

    def __init__(self, dut, duty=0.5):
        self.dut, self.clock, self.tasks, self.high = dut, 60e6, [], round(duty * PERIOD)
        self.reading = self._reading(38.2)

    def _reading(self, steps_per_clock):
        return self.seen / steps_per_clock * PERIOD * 1e-12

    async def open(self, prog, modes=None, skew=None, calibrate=False, low=()):
        dut = self.dut
        for t in self.tasks:
            t.cancel()
        dut.ena.value, dut.ui_in.value, dut.uio_in.value, dut.rst_n.value = 1, 4, 0xFF, 0
        self.tasks = [cocotb.start_soon(Clock(dut.clk, PERIOD, unit="ps", period_high=self.high).start())]
        await self._clocks(10.3)
        dut.rst_n.value = 1
        await self._clocks(10)
        self.out, self.ext, self.watchers = [None] * 8, [None] * 8, []
        self.pull = [int(p not in low) for p in range(8)]
        self.wave = [[(self.now, 1)] for _ in range(8)]
        self.tasks.append(cocotb.start_soon(self._pads()))
        self.host = Host(self._frame)
        self.words, self.queue, self.turn = self.host.received, [[] for _ in range(4)], [0, 1, 2, 3]
        await self.host.check()
        self.calibration = None
        if calibrate or self.always and not Chip.known:
            self.calibration = c = await self.host.calibrate()
            self.grid = PERIOD * 1e-12 / c["out_steps_per_clock"] + 2e-12
            if self.always and self.high * 2 == PERIOD:
                Chip.known = c, self.grid
        elif self.always:
            c, self.grid = Chip.known
            await self.host.write(CAL, c["high"] << 18 | c["step_len"] << 8 | c["half_steps"])
        if calibrate or self.always:
            self.reading = self._reading(c["steps_per_clock"])
        self.modes = modes or {}
        for p in range(8):
            await self.host.pin(p, (modes or {}).get(p, "pp"), (skew or {}).get(p, 0))
        await self.host.load(prog)
        self.wave = [[(self.now, self.wave[p][-1][1])] for p in range(8)]
        await self.host.start(*prog.entry)
        return self

    # -- time, in 1/256 clock
    @property
    def now(self):
        return get_sim_time("ps") * 256 / PERIOD

    def units(self, seconds):
        return seconds * self.clock * 256

    async def _clocks(self, n):
        await Timer(round(n * PERIOD), "ps")

    # -- pins
    def level(self, pin, time=None):
        if time is None:
            return self.wave[pin][-1][1]
        return next((v for t, v in reversed(self.wave[pin]) if t <= time), self.wave[pin][0][1])

    def watch(self, fn):
        self.watchers.append(fn)

    def drive(self, pin, value, time=None):
        async def later():
            wait = 0 if time is None else round((time - self.now) * PERIOD / 256)
            await Timer(max(wait, 1), "ps")
            self.ext[pin] = value
            self._settle(pin)
        self.tasks.append(cocotb.start_soon(later()))

    def later(self, time, fn):
        async def wait():
            await Timer(max(round((time - self.now) * PERIOD / 256), 1), "ps")
            fn(self.now)
        self.tasks.append(cocotb.start_soon(wait()))

    async def _pads(self):
        dut = self.dut
        while True:
            out, enable = int(dut.uio_out.value), int(dut.uio_oe.value)      # raises an error on X
            for p in range(8):
                self.out[p] = out >> p & 1 if enable >> p & 1 else None
                self._settle(p)
            await First(dut.uio_out.value_change, dut.uio_oe.value_change)
            await ReadWrite()

    def _settle(self, pin):
        driven = [x for x in (self.out[pin], self.ext[pin]) if x is not None]
        new = min(driven) if driven else self.pull[pin]
        if new == self.wave[pin][-1][1]:
            return
        now = self.now
        self.wave[pin].append((now, new))
        self.dut.uio_in.value = sum(w[-1][1] << p for p, w in enumerate(self.wave))
        for fn in self.watchers:
            fn(self, now, pin, new)

    # -- host
    async def _frame(self, bits, count):
        """SPI mode 0. A frame that writes may go twice as fast as one whose answer matters."""
        half = WRITE_HALF if bits >> count - 1 & 1 else READ_HALF
        got, ui = 0, self.dut.ui_in
        ui.value = 0
        await self._clocks(4)
        for i in reversed(range(count)):
            bit = bits >> i & 1
            ui.value = bit << 1
            await self._clocks(half)
            got = got << 1 | int(self.dut.uo_out.value) & 1
            ui.value = bit << 1 | 1
            await self._clocks(half)
        ui.value = 0
        await self._clocks(half)
        ui.value = 4
        await self._clocks(5)
        return got

    async def set_skew(self, pin, skew):
        await self.host.pin(pin, self.modes.get(pin, "pp"), skew)

    async def store(self, words, address=0):
        await self.host.write(0x400 + address, *words)

    def send(self, words, thread=0):
        self.queue[thread].extend(words)

    async def play(self, seconds, until=None):
        end = self.now + self.units(seconds)
        while self.now < end and not (until and until()):
            waiting = [t for t in self.turn if self.queue[t]]
            status = await self.host.poll()
            if waiting and not status.mailbox_busy:
                thread = waiting[0]                          # the threads take turns
                self.turn.remove(thread)
                self.turn.append(thread)
                await self.host.write(0x80C + thread, self.queue[thread].pop(0))
            elif not waiting:
                await self._clocks(30)

    async def pause(self, seconds):
        """A long wait, by moving the chip's clock counter on in jumps, with some ordinary clocks after each."""
        chip, left = self.dut.user_project, round(seconds * self.clock)
        while left:
            jump = min(left, 1 << 20)
            await RisingEdge(self.dut.clk)
            await ReadOnly()
            now, view = int(chip.now.value), int(chip.view.value)
            await Timer(2, "ns")
            chip.now.value, chip.view.value = now + jump & 0xFFFFFF, view + jump & 0xFFFFFF
            self.skipped += jump * 256
            await self._clocks(100)
            left -= jump

    async def again(self, thread, prog):
        """The host loads another program and starts a thread that has halted."""
        await self.host.load(prog)
        await self.host.start(thread)

    async def flags(self, thread=0):
        f = await self.host.flags()
        got = {name for name in ("late", "blur", "lost", "fault") if f[name] >> thread & 1}
        return got | ({"close"} if f["close"] else set())
