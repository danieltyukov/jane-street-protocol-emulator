# SPDX-License-Identifier: Apache-2.0
"""Buses between chips, displays and cards. Each judge follows the public description named above it and sees only the wire."""
from protocols.bench import program


# -- HD44780: https://www.sparkfun.com/datasheets/LCD/HD44780.pdf, figures 24 to 26 and table 6, with the bus times for the
#    lower supply voltages, which are the longer ones. The text is the one in the data sheet's examples

class Hd44780:
    """Two lines of characters. Takes nothing while it is busy, and answers 360 ns after the rise of E."""
    RS, RW, E = 4, 5, 6

    def __init__(self, w):
        self.w, self.moved, self.rose, self.fell, self.half = w, [0] * 8, None, None, None
        self.steps, self.wide = 0, True                         # instructions so far; the interface is 8 bits wide
        self.ram, self.counter, self.entry, self.on, self.lines = {}, 0, None, False, None
        self.busy = self.counted = 0
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x - w.grid) - 2
        if pin != self.E:
            assert self.fell is None or t - self.fell >= s(20e-9 if pin >= self.RS else 5e-9), "hold time"
            assert pin < self.RS or not w.level(self.E), "RS and R/W stay while E is high"
            self.moved[pin] = t
            return
        if level:
            assert t - max(self.moved[self.RS], self.moved[self.RW]) >= s(60e-9), "address set-up time"
            assert self.rose is None or t - self.rose >= s(1000e-9), "cycle time"
            self.rose = t
            if w.level(self.RW):
                assert all(w.level(p) for p in range(4)), "the lines are left to the display"
                self._show(t)
            return
        self.fell = t
        if self.rose is None:                                   # the pins after a reset
            return
        assert t - self.rose >= s(450e-9), "width of E"
        if w.level(self.RW):
            for p in range(4):
                w.drive(p, None, t + w.units(10e-9))
        else:
            assert t - max(self.moved[:4]) >= s(195e-9), "data set-up time"
            self._take(t, sum(w.level(p) << p for p in range(4)))

    def _show(self, t):
        w = self.w
        assert self.steps > 3, "too early to look at the busy flag"
        if self.half is None:
            count = self.counter if t >= self.counted else self.counter - 1
            self.out = self.ram.get(count, 0x20) if w.level(self.RS) else (t < self.busy) << 7 | count
            assert not w.level(self.RS) or t >= self.busy
            self.half = self.out >> 4
        else:
            self.half, self.out = None, self.out & 15
            if w.level(self.RS):
                self._done(t, 37e-6, self.counter + 1)
        shown = self.out if self.half is None else self.half
        for p in range(4):
            w.drive(p, 1 - (shown >> p & 1), t + w.units(100e-9))              # not valid yet
            w.drive(p, shown >> p & 1, t + w.units(360e-9))

    def _done(self, t, seconds, counter=None):
        self.busy = t + self.w.units(seconds)
        if counter is not None:
            self.counter, self.counted = counter, self.busy + self.w.units(1.5 / 270e3)

    def _take(self, t, nibble):
        w = self.w
        assert t >= self.busy, f"busy for {(self.busy - t) / w.units(1e-6):.1f} us more, step {self.steps}, {nibble:x}, {self.half}"
        if self.wide:
            assert not w.level(self.RS) and nibble == (3 if self.steps < 3 else 2)
            self.steps, self.wide = self.steps + 1, self.steps < 3
            return self._done(t, (4.1e-3, 100e-6, 37e-6, 37e-6)[self.steps - 1])
        if self.half is None:
            self.half = nibble
            return
        byte, self.half = self.half << 4 | nibble, None
        if w.level(self.RS):
            assert self.entry == 6
            self.ram[self.counter] = byte
            return self._done(t, 37e-6, self.counter + 1)
        self.steps += 1
        if self.steps <= 8:
            assert byte & (0xF4, 0xFF, 0xFF, 0xFC)[self.steps - 5] == (0x20, 0x08, 0x01, 0x04)[self.steps - 5], "figure 24"
        if byte >= 0x80:
            return self._done(t, 37e-6, byte & 0x7F)
        if byte == 1:
            self.ram, self.counter = {}, 0
            return self._done(t, 1.52e-3)
        if byte >> 3 == 1:
            self.on = bool(byte & 4)
        elif byte >> 2 == 1:
            self.entry = byte
        elif byte >> 5 == 1:
            self.lines = 1 + (byte >> 3 & 1)
        else:
            raise AssertionError(f"instruction {byte:02x}")
        self._done(t, 37e-6)

    def text(self, start, count):
        return "".join(chr(self.ram.get(start + i, 0x20)) for i in range(count))


async def hd44780(bench):
    w = await bench.open(program("hd44780"), modes={0: "od", 1: "od", 2: "od", 3: "od"})
    lcd, char, read = Hd44780(w), 0x100, 0x200
    words = [char | ord(c) for c in "HITACHI"] + [0x80 | 0x40] + [char | ord(c) for c in "MICROCO"]
    w.send(words + [read, 0x80 | 0x43, char | read, read])
    await w.play(12e-3 + 20 * w.latency, until=lambda: len(w.words[0]) == 19)
    assert lcd.on and lcd.lines == 2 and lcd.text(0, 8) == "HITACHI " and lcd.text(0x40, 8) == "MICROCO "
    assert w.words[0] == [0] * 15 + [0x47, 0, ord("R"), 0x44] and not await w.flags()
    return w


# -- TM1637: https://akizukidenshi.com/goodsaffix/TM1637_V2.4_EN.PDF. Its example of a key: the one between SG1 and K1 reads as f7

class Tm1637:
    """Six digits of display memory and one key. Acknowledges with the 100 and 300 ns that the data sheet allows."""

    def __init__(self, w, key):
        self.w, self.key, self.clock, self.moved, self.deaf = w, key, 0, 0, False
        self.digits, self.light, self.pointer, self.mode, self.count = [0] * 6, None, 0, 0x40, None
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x - w.grid) - 2
        if pin == 1:
            assert t - self.clock >= s(100e-9), "data hold time"
            if w.level(0):                                                     # DIO moves while CLK is high
                if level:
                    assert self.count == 0, "stop inside a byte"
                    self.count = None
                else:
                    assert self.count is None, "start without a stop before it"
                    self.count, self.word, self.first, self.out = 0, 0, True, None
            self.moved = t
            return
        assert t - self.clock >= s(1e-6 if not level else 400e-9), "width of the clock"
        if self.out is not None and level:
            assert t - self.rose >= s(4e-6), "at most 250 kHz while the keys are read"
        if level:
            assert t - self.moved >= s(100e-9), "data set-up time"
            self.rose, self.bit = t, w.level(1)
        elif self.count is not None and self.moved < self.clock:               # not the fall that ends a start
            self._fall(t)
        elif not level:
            assert self.count == 0 and t - self.moved >= s(100e-9)
        self.clock = t

    def _fall(self, t):
        w, self.count = self.w, self.count + 1
        if self.count <= 8:
            self.word |= self.bit << self.count - 1
        if self.count == 8 and not self.deaf:
            w.drive(1, 0, t + w.units(100e-9))                                 # acknowledge, after the byte of the keys too
        elif self.count == 9:
            w.drive(1, None, t + w.units(300e-9))
            byte, self.word, self.count = self.word, 0, 0
            if self.out is None and not self.deaf:
                self._take(byte)
                if self.out is not None:
                    w.drive(1, self.out & 1, t + w.units(310e-9))
        elif self.out is not None and self.count < 8:
            w.drive(1, None if self.out >> self.count & 1 else 0, t + w.units(300e-9))

    def _take(self, byte):
        if not self.first:
            assert self.mode == 0x40 and self.pointer < 6
            self.digits[self.pointer] = byte
            self.pointer += 1
        elif byte >> 6 == 1:
            assert byte in (0x40, 0x42, 0x44)
            self.mode = byte
            self.out = self.key if byte == 0x42 else None
        elif byte >> 6 == 3:
            self.pointer = byte & 7
        else:
            assert byte >> 4 == 8
            self.light = byte & 15
        self.first = False


async def tm1637(bench):
    w = await bench.open(program("tm1637"), modes={0: "od", 1: "od"})
    dev, start, stop = Tm1637(w, 0xF7), 0x100, 0x200
    digits = [0x3F, 0x06, 0x5B, 0xCF, 0x66, 0x6D]                              # 012 3. 45
    words = [start | stop | 0x40, start | 0xC0, *digits[:5], stop | digits[5], start | stop | 0x8B, start | 0x42, stop | 0xFF]
    w.send(words)
    await w.play(1.6e-3 + 12 * w.latency, until=lambda: len(w.words[0]) == 11)
    assert w.words[0] == [x & 0xFF for x in words[:-1]] + [0xF7], "all acknowledged, and the key"
    assert dev.digits == digits and dev.light == 0xB, "on, with 10/16 of the light"
    await w.play(20e-6)
    dev.deaf = True
    w.send([start | stop | 0x88])
    await w.play(0.3e-3 + 2 * w.latency, until=lambda: len(w.words[0]) == 12)
    assert w.words[0][11] == 0x188
    await w.play(20e-6)
    assert w.level(0) and w.level(1) and dev.count is None and not await w.flags()
    return w


# -- HX711: https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/73/HX711.pdf

class Hx711:
    """Gives its values one after another, much faster than the 80 a second of the real one, and remembers what the pulses chose:
    all of them count until the next value is ready."""

    def __init__(self, w, values, every=40e-6):
        self.w, self.values, self.every = w, [v & 0xFFFFFF for v in values], w.units(every)
        self.pulses, self.chosen, self.moved, self.ready, self.off = 0, [], w.now, None, 0
        w.watch(self.edge)
        self._convert(w.now)

    def _convert(self, t):
        self.ready = None
        self.w.later(t + self.every, self._done)

    def _done(self, t):
        if self.pulses:
            self.chosen.append(self.pulses)
            self.values.pop(0)
        self.ready, self.pulses = t, 0
        self.w.drive(1, 0)

    def edge(self, w, t, pin, level):
        if pin:
            return
        s = lambda x: w.units(x - w.grid) - 2
        long, self.moved = t - self.moved, t
        if level:
            assert long >= s(0.2e-6), "PD_SCK low"
            assert self.ready is None or t - self.ready >= s(0.1e-6), "time after DOUT fell"
            assert self.ready is not None or self.pulses, "a pulse while there is nothing to read"
            self.pulses += 1
            assert self.pulses <= 27, "too many pulses"
            w.drive(1, self.values[0] >> 24 - self.pulses & 1 if self.pulses < 25 else 1, t + w.units(0.1e-6))
            if self.pulses == 25:
                self._convert(t)
        elif long > w.units(60e-6):
            assert self.pulses == 1, "turned off before the last choice was kept"
            self.off, self.pulses = self.off + 1, 0
            w.drive(1, 1)
            self._convert(t)
        elif self.pulses:
            assert s(0.2e-6) <= long <= w.units(50e-6), "PD_SCK high"


async def hx711(bench):
    w = await bench.open(program("hx711"), modes={1: "in"})
    values = [0x123456, -0x800000, 0x7FFFFF, -1, 0]
    w.drive(1, 1)
    await w.play(1e-6)
    dev = Hx711(w, values)
    w.send([26, 27, 25])
    await w.play(0.5e-3 + 4 * w.latency, until=lambda: len(w.words[0]) == 3)
    w.send([0, 25, 25])
    await w.play(0.6e-3 + 4 * w.latency, until=lambda: len(w.words[0]) == 5)
    await w.play(50e-6)
    assert w.words[0] == [v & 0xFFFFFFFF for v in values] and dev.chosen == [26, 27, 25, 25, 25] and dev.off == 1
    assert not await w.flags()
    return w


CASES = {"hd44780": hd44780, "tm1637": tm1637, "hx711": hx711}
