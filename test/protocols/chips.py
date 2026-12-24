# SPDX-License-Identifier: Apache-2.0
"""Buses between chips, displays and cards. Each judge follows the public description named above it and sees only the wire."""
from protocols.bench import program
from protocols.devices import crc7
from protocols.drawn import crc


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
        assert t >= self.busy, f"still busy at step {self.steps}"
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


# -- Smart cards, ISO 7816-3: the standard is not public. ETSI TS 102 221, the one for SIM cards, says the same about characters and
#    T=0 in its chapters 5 and 7, and has the exchanges C.1.2 and C.1.3 and the first answer to reset of annex D that are played here:
#    https://www.etsi.org/deliver/etsi_ts/102200_102299/102221/17.01.00_60/ts_102221v170100p.pdf
#    That a card answers 400 to 40000 clocks after its reset is in https://en.wikipedia.org/wiki/Answer_to_reset

class SmartCard:
    """Counts its clocks, measures every bit of the reader against 0.2 etu, and does what a list says: ("in", bytes) expects these
    bytes and ("out", bytes) sends these. `spoil` numbers characters, sent or received, that go wrong the first time."""

    def __init__(self, w, answer, script, after=372, spoil=()):
        self.w, self.answer, self.script, self.after, self.spoil = w, answer, list(script), after, set(spoil)
        self.clocks, self.rose, self.fell, self.first, self.held, self.awake = 0, None, None, None, None, None
        self.etu, self.free, self.busy, self.mine, self.passed, self.repeats = 0, 0, False, 0, 0, 0
        self.edges, self.last, self.again = [], None, None
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin == 1:
            self._clock(t, level)
        elif pin == 2 and not level:
            self.held, self.awake = self.clocks, None
        elif pin == 2:
            assert self.clocks - self.held >= 400 and w.level(0), "400 clocks with RST low"
            self.awake = self.clocks
            self.etu = 372 * (self.rose - self.first) / (self.clocks - 1)
            w.later(round(t + 450 / 372 * self.etu), lambda t: self._send(self.answer, t))
        elif pin == 0 and self.awake is not None and not self.busy and t > self.mine:
            if not self.edges:
                assert not level
                assert self.last is None or t - self.last >= 11.99 * self.etu, "12 etu from character to character"
                self.last = t
                w.later(round(t + 10.5 * self.etu), self._character)
            self.edges.append((t, level))

    def _clock(self, t, level):
        w = self.w
        if level:
            assert self.rose is None or 1e6 < w.units(1) / (t - self.rose) < 5.03e6, "clock rate"
            self.clocks, self.first = self.clocks + 1, self.first if self.first is not None else t
            self.rose = t
        else:
            if self.rose is not None and self.fell is not None:
                assert 0.4 <= (t - self.rose) / (t - self.fell) <= 0.6, "duty cycle"
            self.fell = t

    def _character(self, t):
        edges, self.edges, w = self.edges, [], self.w
        for e, _ in edges:
            n = (e - self.last) / self.etu
            assert abs(n - round(n)) <= 0.2 and round(n) <= 10, f"an edge after {n:.2f} etu"
        bits = [w.level(0, self.last + (i + 0.5) * self.etu) for i in range(10)]
        assert not bits[0] and sum(bits[1:]) % 2 == 0, "parity"
        byte, number = sum(b << i for i, b in enumerate(bits[1:9])), self.passed
        if self.again is not None:
            assert byte == self.again and self.repeats, "the same character again"
        self.again = None
        if number in self.spoil:
            self.spoil.discard(number)
            self.again, self.repeats, self.busy = byte, self.repeats + 1, True
            w.drive(0, 0, t)
            w.drive(0, None, round(t + 1.5 * self.etu))
            self.last += self.etu                                              # it has to wait 2 etu from the 11th on
            w.later(round(t + 1.6 * self.etu), lambda t: setattr(self, "busy", False))
            return
        self.passed += 1
        kind, data = self.script[0]
        assert kind == "in" and byte == data[0], f"character {number} is {byte:02x}"
        self.script[0] = kind, data[1:]
        if not data[1:]:
            self.script.pop(0)
            self._next(self.last + 16 * self.etu)

    def _next(self, t):
        if self.script and self.script[0][0] == "out":
            self._send(self.script.pop(0)[1], t)

    def _send(self, data, t):
        """Sends the first character from t on, and the others after it."""
        w, self.busy, self.last = self.w, True, t
        wrong = self.passed in self.spoil
        bits = [0] + [data[0] >> i & 1 for i in range(8)]
        for i, b in enumerate(bits + [sum(bits) & 1 ^ wrong]):
            w.drive(0, None if b else 0, round(t + i * self.etu))
        w.drive(0, None, round(t + 10 * self.etu))
        self.mine = t + 10 * self.etu

        def sent(now):
            lows = [(a, b) for a, b in zip(w.wave[0], w.wave[0][1:] + [(now, 1)]) if a[0] > self.mine + 1 and not a[1]]
            if wrong:
                self.spoil.discard(self.passed)
                self.repeats += 1
                assert len(lows) == 1, "one error signal"
                (fall, _), (rise, _) = lows[0]
                assert 10.3 <= (fall - t) / self.etu <= 10.7 and 1 <= (rise - fall) / self.etu <= 2, "error signal"
                return self._send(data, now + 0.5 * self.etu)
            assert not lows, "error signal without an error"
            self.passed += 1
            if data[1:]:
                return self._send(data[1:], now)
            if data is self.answer or len(self.answer) == self.passed:
                self.etu *= self.after / 372                                   # what TA1 says holds from here on
            self.busy, self.mine = False, now - 1
            self._next(now)
        w.later(round(t + 12.5 * self.etu), sent)


async def iso7816(bench, answer=bytes.fromhex("3b90961000"), after=16, spoil=(7, 18, 31)):
    """The card names the fastest rate of TS 102 221, 16 clocks for a bit, and with TA2 says that it goes there without being asked."""
    w = await bench.open(program("iso7816"), modes={0: "od"})
    script = [("in", bytes.fromhex("00b0000000")), ("out", bytes.fromhex("6c02")),
              ("in", bytes.fromhex("00b0000002")), ("out", bytes.fromhex("b0a55a9000")),
              ("in", bytes.fromhex("00d6000003")), ("out", bytes([0x60, 0xD6 ^ 0xFF])), ("in", b"\x01"), ("out", b"\xd6"),
              ("in", b"\xfe\x80"), ("out", b"\x90\x00")]
    card = SmartCard(w, answer, script, after, spoil)
    etu = round(after * 200e-9 * w.units(1)) >> 9 << 9
    count = lambda n: (lambda: len(w.words[0]) >= n)
    w.send([0])
    await w.play((len(answer) + 3) * 13 * 74.4e-6 + 0.3e-3 + 6 * w.latency, until=count(len(answer)))
    assert bytes(w.words[0]) == answer
    w.send([0x00B00000, etu])
    await w.play(0.8e-3 * after / 16 + 4 * w.latency, until=count(len(answer) + 1))
    w.send([0x00B00000, etu | 2])
    await w.play(1e-3 * after / 16 + 6 * w.latency, until=count(len(answer) + 4))
    w.send([0x00D60000, etu | 0x100 | 3, 0x80FE01])
    await w.play(1.5e-3 * after / 16 + 5 * w.latency, until=count(len(answer) + 5))
    assert w.words[0][len(answer):] == [0x16C02, 0xA5, 0x5A, 0x19000, 0x19000] and not card.script
    assert card.repeats == len(spoil) and not card.spoil and not await w.flags() and not await w.flags(1)
    return w


# -- Serial flash over four wires: https://www.pjrc.com/teensy/W25Q128JV.pdf, section 8.2.10 with figure 20, and the times of section 9.6

class QuadFlash:
    """A W25Q128JV with its quad enable bit set. Knows the instruction 6b. Its data are valid from 6 ns after a fall of CLK until
    1.5 ns after the next one, and wrong in between."""
    CLK, CS, WIRES = 5, 6, (0, 2, 3, 4)

    def __init__(self, w, memory):
        self.w, self.memory = w, memory
        self.moved = self.rose = self.fell = self.deselected = -10**9
        self.bits, self.reads, self.shown, self.rate = None, [], 0, []
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x - w.grid) - 2
        if pin == self.CS and not level:
            assert not w.level(self.CLK) and t - self.fell >= s(3e-9) and t - self.deselected >= s(10e-9)
            self.bits, self.deselected = [], t
        elif pin == self.CS:
            assert t - self.rose >= s(3e-9) and not w.level(self.CLK), "/CS hold time"
            if self.bits is not None:
                assert len(self.bits) >= 40 and self.shown % 2 == 1, "whole bytes, and the half that the last fall has brought"
            self.bits, self.shown, self.deselected = None, 0, t
            for p in self.WIRES:
                w.drive(p, None, t + w.units(7e-9))
        elif pin == 0 and self.bits is not None and len(self.bits) <= 32:
            assert len(self.bits) in (0, 32) or t - self.rose >= s(2e-9), "data hold time"
            self.moved = t
        elif pin == self.CLK and self.bits is not None and level:
            assert len(self.bits) >= 32 or t - self.moved >= s(1e-9), "data set-up time"
            assert t - self.deselected >= s(3e-9) and t - self.fell >= s(3.4e-9), "/CS set-up time, width of the clock"
            self.rate.append(t - self.rose)
            self.rose = t
            self.bits.append(w.level(0))
            if len(self.bits) == 8:
                assert self._number(0, 8) == 0x6B
            elif len(self.bits) == 40:
                assert not w.level(0), "IO0 is free, and the board pulls it low"
                self.address = self._number(8, 32)
                self.reads.append(self.address)
        elif pin == self.CLK and not level:
            assert self.bits is None or t - self.rose >= s(3.4e-9), "width of the clock"
            self.fell = t
            if self.bits is not None and len(self.bits) >= 40:
                byte = self.memory(self.address + self.shown // 2)
                half = byte & 15 if self.shown & 1 else byte >> 4
                self.shown += 1
                for i, p in enumerate(self.WIRES):
                    w.drive(p, 1 - (half >> i & 1), t + w.units(1.5e-9))
                    w.drive(p, half >> i & 1, t + w.units(6e-9))

    def _number(self, a, b):
        return int("".join(map(str, self.bits[a:b])), 2)


async def qspi(bench):
    w = await bench.open(program("qspi"), modes={0: "tri", 2: "in", 3: "in", 4: "in"}, low=[0])
    flash = QuadFlash(w, lambda a: (a * 0x1D ^ a >> 8 ^ a >> 13) & 0xFF)
    expect = []
    for address, blocks in ((0x123456, 3), (0xFFFFF0, 1), (0, 5)):
        expect += [int.from_bytes(bytes(flash.memory(address + i + k) for k in range(4)), "big") for i in range(0, 16 * blocks, 4)]
        w.send([address | blocks << 24])
        await w.play(80e-6 * blocks + (4 * blocks + 3) * w.latency, until=lambda: len(w.words[0]) == len(expect))
        assert w.words[0] == expect
    await w.play(1e-6)
    assert flash.reads == [0x123456, 0xFFFFF0, 0] and flash.bits is None
    burst = sorted(flash.rate)[:len(flash.rate) // 2]
    assert all(abs(x - w.units(1 / 15e6)) < w.units(w.grid) + 2 for x in burst), "15 MHz inside a block"
    assert not any([await w.flags(i) for i in range(4)])
    return w


# -- SDIO: SDIO simplified specification 3.00, https://www.sdcard.org/downloads/pls/, chapters 3 and 5 (commands and answers), and
#    physical layer simplified specification 3.01, section 4.5 (checksums with examples). The simplified versions leave out how many
#    clocks lie between things; that is table 4-24 of SanDisk's SD Card Product Manual 2.2

class SdioCard:
    """A card with a few registers. Function 0 begins with the 43 of an SDIO 3.0 card, function 1 is memory."""

    def __init__(self, w):
        self.w, self.bits, self.quiet, self.state, self.asked = w, None, 0, "idle", []
        self.lines = {0: [], 2: []}                                            # what the card sends, one entry for each clock
        self.moved, self.rose, self.fell, self.clocks = {0: 0, 2: 0}, None, None, 0
        self.memory, self.ready, self.spoil, self.receiving, self.data = {(0, 0): 0x43}, 0, 0, None, None
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x - w.grid) - 2
        if pin in self.moved:
            assert self.rose is None or t - self.rose >= s(5e-9), "hold time"
            self.moved[pin] = t
        elif pin == 1 and level:
            assert self.rose is None or t - self.rose >= s(2.5e-6), "at most 400 kHz"
            assert all(t - m >= s(5e-9) for m in self.moved.values()), "set-up time"
            self.rose, self.clocks = t, self.clocks + 1
            self._command(w.level(0))
            if self.receiving is not None and not self.lines[2]:
                self._data(w.level(2))
        elif pin == 1:
            for line, bits in self.lines.items():
                if bits:
                    bit = bits.pop(0)
                    w.drive(line, None if bit else 0, t + w.units(14e-9))

    def _command(self, bit):
        if self.lines[0]:
            assert self.bits is None
            self.quiet = 0
        elif self.bits is None:
            self.quiet += 1
            if not bit:
                assert self.clocks > 74 and self.quiet > 8, "eight clocks after everything, 74 at the start"
                self.bits = [0]
        else:
            self.bits.append(bit)
            if len(self.bits) == 48:
                bits, self.bits, self.quiet = self.bits, None, 0
                value = lambda a, b: int("".join(map(str, bits[a:b])), 2)
                assert bits[1] and bits[47] and crc7(bits[:40]) == value(40, 47), "command"
                self.asked.append(value(2, 8))
                self._answer(value(2, 8), value(8, 40))

    def _answer(self, number, a):
        """An answer begins after 2 to 64 clocks, data 2 clocks after the command or later."""
        after, name = 5, number
        if number == 5 and self.state == "idle":
            assert a in (0, 0x300000), "3.2 to 3.4 V"
            self.ready += a > 0
            name, word = 0x3F, (self.ready > 1) << 31 | 1 << 28 | 0xFF8000     # one function, 2.7 to 3.6 V
        elif number == 3 and self.ready > 1 and self.state != "command":
            self.state, word = "standby", 0x12340500
        elif number == 7 and self.state == "standby" and a >> 16 == 0x1234:
            self.state, word = "command", 0x0700
        elif number in (52, 53) and self.state == "command":
            function, at = a >> 28 & 7, a >> 9 & 0x1FFFF
            word = (0x20 if number == 53 else 0x10) << 8
            if number == 52:
                if a >> 31:
                    self.memory[function, at] = a & 0xFF ^ (0x80 if a >> 27 & 1 else 0)          # not every register reads as written
                word |= self.memory.get((function, at), 0) if not a >> 31 or a >> 27 & 1 else a & 0xFF
            else:
                assert a >> 26 & 3 == 1, "bytes, to one address after the other"
                self.place = function, at, a & 0x1FF or 512
                if a >> 31:
                    self.receiving = []
                else:
                    data = bytes(self.memory.get((function, at + i), 0) for i in range(self.place[2]))
                    check = crc(data, 16, 0x1021) ^ self.spoil
                    self.lines[2] = [1] * 9 + [0] + self._bits(data + check.to_bytes(2, "big")) + [1]
        else:
            return                                                             # not allowed now: no answer
        out = self._bits(bytes([name]) + word.to_bytes(4, "big"))
        out += [1] * 8 if name == 0x3F else [crc7(out) >> i & 1 for i in range(6, -1, -1)] + [1]
        if self.spoil and number == 52:
            out[20] ^= 1
        self.lines[0] = [1] * after + out + [1]

    @staticmethod
    def _bits(data):
        return [b >> i & 1 for b in data for i in range(7, -1, -1)]

    def _data(self, bit):
        if self.receiving or not bit:
            assert self.quiet >= 2 and not self.lines[0], "two clocks between the answer and the data"
            self.receiving.append(bit)
        function, at, count = self.place
        if len(self.receiving) == 1 + 8 * count + 16 + 1:
            bits, self.receiving = self.receiving, None
            data = int("".join(map(str, bits[1:-1])), 2).to_bytes(count + 2, "big")
            assert bits[-1], "end bit"
            good = not self.spoil and crc(data[:-2], 16, 0x1021) == int.from_bytes(data[-2:], "big")
            if good:
                self.memory.update({(function, at + i): b for i, b in enumerate(data[:-2])})
            self.lines[2] = [1, 1, 0] + ([0, 1, 0] if good else [1, 0, 1]) + [1] + [0] * 12 * good + [1]


async def sdio(bench):
    assert crc7(SdioCard._bits(bytes.fromhex("4000000000"))) == 0b1001010 and crc7(SdioCard._bits(bytes.fromhex("5100000000"))) == 0b0101010
    assert crc(b"\xff" * 512, 16, 0x1021) == 0x7FA1                            # the examples of section 4.5
    w = await bench.open(program("sdio"), modes={0: "od", 1: "od", 2: "od"})
    card, expect, block, back = SdioCard(w), [], bytes.fromhex("0123456789ab"), 1 << 31
    direct = lambda write, function, at, value=0, raw=0: write << 31 | function << 28 | raw << 27 | at << 9 | value

    async def ask(words, answer):
        w.send(words)
        expect.extend(answer)
        await w.play(0.9e-3 + (len(words) + len(answer) + 1) * w.latency, until=lambda: len(w.words[0]) == len(expect))
        assert w.words[0] == expect, card.asked

    await ask([5, 0], [0, 0x10FF8000])
    await ask([5, 0x300000], [0, 0x10FF8000])                                  # not ready yet
    await ask([5, 0x300000], [0, 0x90FF8000])
    await ask([3, 0], [0, 0x12340500])
    await ask([7, 0x12340000], [0, 0x0700])
    await ask([52, direct(0, 0, 0)], [0, 0x1043])
    await ask([52, direct(1, 1, 0x1F123, 0x5A, 1)], [0, 0x10DA])               # read after write
    await ask([back | len(block) << 8 | 53, direct(1, 1, 0x20) | 1 << 26 | len(block)], [0, 0x2000])
    await ask([0x01234567, 0x89AB0000], [0])
    assert bytes(card.memory[1, 0x20 + i] for i in range(6)) == block
    await ask([len(block) << 8 | 53, direct(0, 1, 0x20) | 1 << 26 | len(block)], [0, 0x2000, 0x01234567, 0x89AB0000, 0])
    await ask([3, 0], [1])                                                     # no answer in this state
    card.spoil = 0x0100
    await ask([52, direct(0, 0, 0)], [2, 0x1043 ^ 1 << 19])
    assert not await w.flags() and not await w.flags(1)
    return w


# -- RFFE: the MIPI specification is not public. Frames, start condition and parity:
#    https://www.prodigytechno.com/blog/device/rffe-protocol/
#    Command codes, bus park cycle and times: data sheet of onsemi's TCC-206, tables 14 and 25 to 29, figures 10 to 16,
#    https://datasheet.chipsmall.com/TCC-206A-RT/548779.pdf

class TuningController:
    """A TCC-206 at slave address 7: writes of register 0, of one register and of a group, and reads of one register."""
    DATA, CLK = 0, 2

    def __init__(self, w, registers):
        self.w, self.registers, self.bits, self.done = w, registers, None, []
        self.moved = self.rose = self.fell = -10**9
        self.start = self.sends = None
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x - w.grid) - 2
        if pin == self.DATA and not w.level(self.CLK):
            assert self.sends or t - self.fell >= s(5e-9), "hold time"
            if level and self.bits is None:
                self.start = [t]
            elif self.bits is None and self.start:
                self.start, self.bits, self.sends = self.start + [t], [], None
        if pin == self.DATA:
            self.moved = t
        elif pin == self.CLK and level:
            assert self.bits is not None, "a clock without a start condition"
            assert t - self.fell >= s(11.25e-9)
            if self.bits:
                assert s(1 / 26e6) <= t - self.rose <= w.units(1 / 32e3), "32 kHz to 26 MHz"
            self.rose = t
            if self.sends:
                bit = self.sends.pop(0)
                w.drive(self.DATA, 1 - bit, t + w.units(1e-9))                 # not yet valid
                w.drive(self.DATA, bit, t + w.units(9.11e-9))
                if not self.sends:
                    self.ending = True
        elif pin == self.CLK and self.bits is not None:
            assert t - self.rose >= s(11.25e-9) and (self.sends is not None or t - self.moved >= s(1e-9)), "set-up time"
            self.fell = t
            if not self.bits:
                (a, b), slack = self.start, 2 * w.units(w.grid) + 2
                assert abs((b - a) - (self.rose - b)) <= slack and b - a >= 2 * (t - self.rose) - slack, "one clock period each"
            self._bit(w.level(self.DATA), t)

    def _bit(self, bit, t):
        self.bits.append(bit)
        n, value = len(self.bits), lambda a, b: int("".join(map(str, self.bits[a:b])), 2)
        frames = [(0, 13)]
        command = value(4, 12) if n >= 13 else None
        if n < 13:
            return
        mine = value(0, 4) == 7
        if command >> 7:
            count = 0
        elif command >> 5 == 2 or command >> 5 == 3:                           # register write, register read
            count = 1
        else:
            assert command >> 4 == 0, "a command that the data sheet does not have"
            count = 2 + (command & 15)
        reading = command >> 5 == 3
        frames += [(13 + 9 * i + reading, 22 + 9 * i + reading) for i in range(count)]
        for a, b in frames[:1] if reading else frames:
            assert n < b or sum(self.bits[a:b]) % 2, "odd parity"
        end = frames[-1][1]
        if reading and n == 14:
            assert not bit, "bus park"
            data = self.registers.get(command & 31) if mine else None
            if data is not None:
                out = [data >> i & 1 for i in range(7, -1, -1)]
                self.sends = out + [1 - sum(out) % 2, 0]
        if n == end + 1:
            assert not bit, "bus park"
            if self.sends is not None:
                self.w.drive(self.DATA, None, t + self.w.units(5e-9))
            data = [value(a, b - 1) for a, b in frames[1:]]
            self.done.append((value(0, 4), command, data))
            if mine and command >> 7:
                self.registers[0] = command & 0x7F
            elif mine and command >> 5 == 2:
                self.registers[command & 31] = data[0]
            elif mine and not reading:
                self.registers.update({data[0] + i: x for i, x in enumerate(data[1:])})
            self.bits = self.start = None


async def rffe(bench):
    w = await bench.open(program("rffe"), modes={0: "tri"}, low=[0])
    part = TuningController(w, {0x1A: 0x00, 0x1D: 0x23, 0x1E: 0x2E, 0x1F: 0x17})
    say = lambda command, send=0, read=0: 7 << 8 | command | send << 16 | read << 24
    w.send([say(0x80 | 0x48),                                                  # register 0
            say(0x42, 1), 0x95000000,                                          # register 2
            say(0x03, 5), 0x01551122, 0x33000000,                              # table 27: four registers from 1 on
            say(0x7A, 0, 1), say(0x7E, 0, 1), say(0x62, 0, 1),                 # table 29: the status register; then two others
            say(0x7E, 0, 1) ^ 1 << 8,                                          # nobody has the address 6
            say(0x5C, 1), 0x40000000])
    await w.play(80e-6 + 18 * w.latency, until=lambda: len(part.done) == 8 and len(w.words[0]) == 4)
    await w.play(1e-6)
    assert w.words[0] == [0, 0x2E, 0x11, 0xFFFFFFFF], w.words
    assert [d[:2] for d in part.done] == [(7, 0xC8), (7, 0x42), (7, 3), (7, 0x7A), (7, 0x7E), (7, 0x62), (6, 0x7E), (7, 0x5C)], part.done
    assert [part.registers[i] for i in (0, 1, 2, 3, 4, 0x1C)] == [0x48, 0x55, 0x11, 0x22, 0x33, 0x40] and part.bits is None
    assert not w.level(0) and not await w.flags()
    return w


# -- I3C Basic: MIPI gives the specification out on request only. Frames and the example with an LSM6DSO: ST's application note AN5879,
#    https://www.st.com/resource/en/application_note/an5879-introduction-to-i3c-for-stm32-mcus-stmicroelectronics.pdf, chapters 2, 8, 9
#    Times of the controller: tables 6-45 and 6-46 of https://www.ti.com/lit/ds/symlink/am68a.pdf
#    Times of a target, and how a read ends: table 6.6 and figures 6-1 to 6-3 of https://www.ti.com/lit/ds/symlink/tmp139.pdf

class I3cBus:
    """Targets on one bus. numbers: identity, BCR and DCR of each, 64 bits. They have registers like those of an LSM6DSO."""
    SDA, DRIVEN, SCL = 0, 1, 2

    def __init__(self, w, numbers):
        self.w, self.numbers, self.address = w, numbers, {}                    # address: the number of the target that has it
        self.registers = {n: {0x0F: 0x6C} for n in numbers}
        self.bits = self.sends = self.code = None                              # sends: a level for each fall of SCL, None to let go
        self.rose = self.fell = self.moved = self.began = self.ended = -10**9
        self.open_drain, self.log, self.periods = False, [], []
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x - w.grid) - 2
        if pin == self.SDA and w.level(self.SCL):
            assert t - self.rose >= s(19.2e-9), "SCL is high for a while before a start or a stop"
            again, self.sends = self.bits is not None, None
            if level:
                self.bits, self.code, self.ended = None, None, t
                self.log.append("P")
            else:
                assert again or t - self.ended >= s(500e-9), "bus free time"
                self.began, self.fell, self.header = t, t, not again
                self._next(self._address, open_drain=not again)
                self.log.append("Sr" if again else "S")
        elif pin == self.SDA:
            assert self.sends is not None or self.bits is None or t - self.fell >= s(3e-9), "hold time"
            self.moved = t
        elif pin == self.SCL and level:
            if self.bits is not None:
                assert t - self.fell >= s(200e-9 if self.open_drain else 35e-9), "SCL low"
                assert t - self.moved >= s(8e-9) and t - self.rose >= s(80e-9), "set-up time, 12.5 MHz"
                self.periods.append(t - self.rose)
                self.bits.append(w.level(self.SDA))
                self.stage(len(self.bits), self._number(), w.level(self.DRIVEN), t)
            self.rose = t
        elif pin == self.SCL:
            assert t - self.rose >= s(35e-9) and t - self.began >= s(38.4e-9), "SCL high"
            assert self.bits is None or t - self.fell <= w.units(100e-6), "10 kHz"
            self.fell = t
            if self.sends:
                bit = self.sends.pop(0)
                if self.stage == self._read:
                    w.drive(self.SDA, 1 - bit, t + w.units(0.5e-9))             # not yet valid
                w.drive(self.SDA, bit, t + w.units(12e-9))
            elif self.sends is not None:
                w.drive(self.SDA, None, t + w.units(12e-9))
                self.sends = None

    def _number(self):
        return int("".join(map(str, self.bits)), 2)

    def _next(self, stage, open_drain=False):
        self.bits, self.stage, self.open_drain = [], stage, open_drain

    def _address(self, n, value, driven, t):
        if n <= 8:
            assert not (driven and self.bits[-1]) if self.open_drain else driven, "open drain after a start, then push-pull"
        if n == 8:
            assert not self.header or value == 0xFC, "a transfer begins with 7e"
            self.log.append(f"{value >> 1:02x}{'WR'[value & 1]}")
            self.count, then = 0, []
            if value == 0xFC:
                self.target = self.numbers[0]
            elif value == 0xFD:
                assert self.code == 7
                self.target = min(set(self.numbers) - set(self.address.values()), default=None)          # the lowest wins the arbitration
                then = [None if self.target >> i & 1 else 0 for i in range(63, -1, -1)] if self.target else []
            else:
                self.target = self.address.get(value >> 1)
                if value & 1 and self.target:
                    data = self._reply()
                    then = [x for i, b in enumerate(data) for x in SdioCard._bits([b]) + [int(i < len(data) - 1)]]
            self.sends = [0, *then] if self.target else None
        elif n == 9:
            assert not driven and value & 1 == (self.target is None), "acknowledge"
            if self.target:
                self._next(self._written if not value & 2 else self._identity if value >> 1 == 0xFD else self._read, value >> 1 == 0xFD)
            else:
                self._next(self._nothing)

    def _nothing(self, n, value, driven, t):
        """Until the next start or stop. The clock rises once before it."""
        assert n == 1

    def _written(self, n, value, driven, t):
        assert driven, "push-pull"
        if n < 9:
            return
        assert value.bit_count() % 2, "odd parity"
        byte = value >> 1
        if self.log[-1] == "7eW":
            assert self.count == 0
            self.code = byte
            if byte == 6:
                self.address.clear()
        else:
            assert self.code is None
            if self.count:
                self.registers[self.target][self.pointer] = byte
            self.pointer = byte if self.count == 0 else self.pointer + 1
        self.log.append(f"{byte:02x}")
        self.count += 1
        self._next(self._written)

    def _reply(self):
        """All registers from the last address on, or what the command code asks for."""
        n = self.target
        if self.code is None:
            return [self.registers[n].get(a, 0) for a in range(self.pointer, 0x80)]
        return list({0x8D: (n >> 16).to_bytes(6, "big"), 0x8E: [n >> 8 & 0xFF], 0x8F: [n & 0xFF]}[self.code])

    def _read(self, n, value, driven, t):
        assert not driven
        if n == 9:
            self.log.append(f"{value >> 1:02x}'")
            self.w.drive(self.SDA, None, t + self.w.units(12e-9))              # lets go of T while SCL is high
            self._next(self._read if value & 1 else self._nothing)

    def _identity(self, n, value, driven, t):
        assert not driven
        if n == 64:
            assert value == self.target
            self._next(self._assign, open_drain=True)

    def _assign(self, n, value, driven, t):
        if n <= 8:
            assert not (driven and self.bits[-1]), "open drain"
        if n == 8:
            assert value.bit_count() % 2, "odd parity"
            self.sends, self.address[value >> 1] = [0], self.target
            self.log.append(f"{value:02x}")
        elif n == 9:
            assert not driven and not value & 1
            self._next(self._nothing)


async def i3c(bench):
    hold = {0: 77, 1: 77}                                                      # 5 ns, in 1/256 clock
    w = await bench.open(program("i3c"), modes={0: "tri"}, skew=hold)
    first = 0x0208006C100B << 16 | 0x0744                                      # AN5879, table 13: an LSM6DSO
    second = 0x0208006C200B << 16 | 0x0744                                     # and one with another instance number
    bus, expect = I3cBus(w, [second, first]), []

    async def ask(words, answer, seen):
        expect.extend(answer)
        w.send(words)
        await w.play(100e-6 + (len(words) + len(answer)) * w.latency, until=lambda: len(w.words[0]) == len(expect))
        await w.play(1e-6)
        assert w.words[0] == expect and " ".join(bus.log) == seen, (w.words, bus.log)
        bus.log.clear()

    say = lambda address, write=0, read=0, code=0: read << 24 | code << 16 | write << 8 | address
    await ask([say(0x32, code=0x07)], [16, first >> 32, first & 0xFFFFFFFF, second >> 32, second & 0xFFFFFFFF],
              "S 7eW 07 Sr 7eR 64 Sr 7eR 67 Sr 7eR P")                         # 9.6.2: the address 32 with parity 0
    assert bus.address == {0x32: first, 0x33: second}
    await ask([say(0x32, read=8, code=0x8F)], [1, 0x44], "S 7eW 8f Sr 32R 44' P")                        # 9.7: the target ends it
    await ask([say(0x32, 1, 1), 0x0F000000], [1, 0x6C], "S 7eW Sr 32W 0f Sr 32R 6c' Sr P")               # 9.8: the controller does
    await ask([say(0x33, 6), 0x10A55A00, 0xFF3C0000], [0], "S 7eW Sr 33W 10 a5 5a 00 ff 3c P")
    await ask([say(0x33, 1, 6), 0x10000000], [6, 0xA55A00FF, 0x3C00], "S 7eW Sr 33W 10 Sr 33R a5' 5a' 00' ff' 3c' 00' Sr P")
    await ask([say(0x34, 0, 2)], [0xFFFFFFFF], "S 7eW Sr 34R P")               # nobody has this address
    await ask([say(0x34, 1), 0x0F000000], [0xFFFFFFFF], "S 7eW Sr 34W P")
    await ask([say(0x00, code=0x06)], [0], "S 7eW 06 P")                       # all of them lose their address
    assert not bus.address and w.level(0) and w.level(2) and not w.level(1)
    assert abs(min(bus.periods) - w.units(1 / 12e6)) < w.units(w.grid) + 2
    assert not await w.flags()
    return w


# -- DisplayPort AUX: VESA's standard is for members only. Frame and limits of the timing: TI's SDAA295, table 3-1 and chapter 4,
#    https://www.ti.com/lit/pdf/SDAA295 . Bytes of request and reply, 300 us and 400 us: chapter 8.4.5.2.1 of TI's SN65DSI86 data sheet,
#    https://www.ti.com/lit/ds/symlink/sn65dsi86.pdf . Which level comes first in a bit: figures 1-2 and 5-3 of TI's SLLA680,
#    https://www.ti.com/lit/pdf/SLLA680

class AuxSink:
    """A sink with its registers (DPCD). It also is the comparator on the pair, which drives p4."""
    PLUS, MINUS, LINE = 0, 2, 4
    MARK = [1, 1, 1, 1, 0, 0, 0, 0]                                            # in half bits: end of sync, and stop

    def __init__(self, w, registers):
        self.w, self.registers, self.edges, self.requests = w, registers, [], []
        self.unit, self.wobble, self.drift, self.mood, self.busy, self.asked = 0.5e-6, 0, 0, "", False, False
        w.drive(self.LINE, 0)
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin in (self.PLUS, self.MINUS) and w.level(self.PLUS) != w.level(self.MINUS):
            w.drive(self.LINE, w.level(self.PLUS), t + w.units(8e-9))
        if self.busy:
            assert not (w.level(1) or w.level(3)), "one side at a time"
        elif pin in (1, 3) and w.level(1) == w.level(3):
            if not level and self.asked:                                       # the pair is driven after the reset too: no request
                self._request(t)
            self.edges, self.asked = [], bool(level)
        elif pin == self.PLUS and self.asked:
            self.edges.append((t, level))

    def _request(self, end):
        w, edges = self.w, self.edges
        self.busy = True
        for (t, level), (u, _) in zip(w.wave[self.PLUS][-len(edges):], w.wave[self.MINUS][-len(edges):]):
            assert abs(t - u) <= w.units(w.grid) + 2, "the two wires change together"
        times, half, slack = [t for t, _ in edges] + [end], w.units(0.5e-6), w.units(w.grid) + 2
        lengths = [b - a for a, b in zip(times, times[1:])]
        counts = [round(x / half) for x in lengths]
        assert all(abs(x - n * half) <= 0.04 * half + slack for x, n in zip(lengths, counts)), "jitter of a sender"
        halves = [0] + [level for (_, level), n in zip(edges, counts) for _ in range(n)]              # the first one is low, like the pause
        start = "".join(map(str, halves)).index("011111") + 2
        assert start % 2 == 0 and halves[:start] == [0, 1] * (start // 2) and 26 <= start // 2 <= 32, "10 to 16 zeros, and 16 more"
        assert halves[start:start + 8] == self.MARK == halves[-8:]
        data = halves[start + 8:-8]
        assert len(data) % 16 == 0 and all(a != b for a, b in zip(data[::2], data[1::2])), "whole bytes in Manchester code"
        data = int("".join(map(str, data[::2])), 2).to_bytes(len(data) // 16, "big")
        self.requests.append(data.hex())
        address, count = int.from_bytes(data[:3], "big") & 0xFFFFF, data[3] + 1
        assert data[0] >> 4 in (8, 9) and count <= 16
        reply = bytes([0])
        if self.mood == "defer":
            reply = bytes([0x20])
        elif data[0] >> 4 == 9:
            assert len(data) == 4
            reply += bytes(self.registers.get(address + i, 0) for i in range(count))
        else:
            assert len(data) == 4 + count
            self.registers.update({address + i: b for i, b in enumerate(data[4:])})
        if self.mood != "silent":
            self._reply(reply, end + w.units(20e-6))
        else:
            self.busy = False

    def _reply(self, data, t):
        """At the sink's own rate. The wobble moves every second edge, the drift changes the rate after the preamble."""
        w, bits = self.w, [0] * 26 + ["mark"] + SdioCard._bits(data) + ["mark"]
        halves = [x for b in bits for x in (self.MARK if b == "mark" else [b, 1 - b])]
        if self.mood == "torn":
            halves[-14:-12] = [1, 1]                                           # a bit without its edge
        for i, level in enumerate(halves):
            at = round(t + w.units((i + self.wobble * (i % 2) + self.drift * max(0, i - 60)) * self.unit))
            w.drive(self.PLUS, level, at)
            w.drive(self.MINUS, 1 - level, at)
        t = round(at + w.units(self.unit))
        w.drive(self.PLUS, None, t)
        w.drive(self.MINUS, None, t)
        w.later(t, lambda *_: setattr(self, "busy", False))


async def dp_aux(bench):
    w = await bench.open(program("dp_aux"), modes={0: "tri", 2: "tri", 4: "in"}, low=[0])
    receiver = bytes.fromhex("120a840100010001")
    sink = AuxSink(w, {**dict(enumerate(receiver)), **{0x202 + i: b for i, b in enumerate(bytes.fromhex("777781000000"))}})
    expect, asked = [], []

    async def ask(words, answer, seen):
        w.send(words)
        expect.extend(answer)
        asked.append(seen)
        await w.play(0.5e-3 + (len(words) + len(answer)) * w.latency, until=lambda: len(w.words[0]) == len(expect))
        assert w.words[0] == expect and sink.requests == asked, (w.words, sink.requests)

    await ask([0x90000000], [2, 0x0012], "90000000")                           # the request that SLLA680 shows in figure 5-4
    sink.unit, sink.wobble, sink.drift = 0.57e-6, 0.05, 0.05                   # nearly as slow, and as unsteady, as it may be
    await ask([0x90000007], [9, 0x00120A84, 0x01000100, 0x01], "90000007")     # the example of the SN65DSI86
    sink.unit, sink.wobble, sink.drift = 0.43e-6, -0.05, -0.05                 # and as fast
    await ask([0x90020205], [7, 0x00777781, 0], "90020205")                    # SDAA295, figure 4-8
    sink.unit, sink.wobble, sink.drift = 0.5e-6, 0, 0
    await ask([0x80010100, 0x84000000], [1, 0], "8001010084")                 # figure 4-9: four lanes
    assert sink.registers[0x101] == 0x84
    sink.mood = "defer"
    await ask([0x90000000], [1, 0x20], "90000000")
    sink.mood = "torn"
    await ask([0x90000000], [0xFFFFFFFE], "90000000")
    sink.mood = "silent"
    t = w.now
    await ask([0x90000000], [0xFFFFFFFF], "90000000")
    assert w.now - t >= w.units(400e-6) and not w.level(1) and not w.level(3)
    assert not await w.flags()
    return w


# -- MIPI DSI in low-power mode: MIPI's standards are for members only. Escape mode, spaced one-hot code, packets and data types:
#    chapters 3.2 and 3.3 of ST's AN4860,
#    https://www.st.com/resource/en/application_note/an4860-introduction-to-dsi-host-on-stm32-mcus-and-mpus-stmicroelectronics.pdf
#    50 ns for a line state: table 46 of https://www.st.com/resource/en/datasheet/stm32f469ni.pdf
#    Parity equations of the ECC: https://www.eevblog.com/forum/microcontrollers/calculate-ecc-byte-for-mipi-dsi-header/

class LowPowerLane:
    """The display's side of data lane 0. Follows the line states and keeps the bytes of every transmission."""
    # Each bit of the header flips three or five bits of the ECC: the numbers with three ones in rising order, then those with five.
    ECC = [n for ones in (3, 5) for n in range(64) if n.bit_count() == ones][:24]

    def __init__(self, w):
        self.w, self.state, self.since = w, (1, 1), None
        self.entry, self.bits, self.packets, self.marks = [(1, 1)], None, [], []
        w.watch(self.edge)

    def edge(self, w, t, pin, _):
        if pin > 1:
            return
        old, new = self.state, (w.level(0), w.level(1))
        assert sum(a != b for a, b in zip(old, new)) == 1, "one wire at a time"
        assert self.since is None or t - self.since >= w.units(50e-9 - w.grid) - 2, "a line state lasts 50 ns or more"
        self.state, self.since = new, t
        if self.bits is None:
            self.entry.append(new)
            if len(self.entry) == 5:
                assert self.entry == [(1, 1), (1, 0), (0, 0), (0, 1), (0, 0)], "escape mode entry"
                self.bits = []
        elif new == (1, 1):
            assert old == (1, 0) and self.bits.pop() == 1, "leaves with a mark 1"
            self._transmission("".join(map(str, self.bits)))
            self.entry, self.bits = [(1, 1)], None
        elif new != (0, 0):
            self.bits.append(new[0])
            self.marks.append(t)

    def _transmission(self, bits):
        assert bits[:8] == "11100001", "low-power data transmission"
        bits = bits[8:]
        assert bits and len(bits) % 8 == 0, "whole bytes"
        data = bytes(int(bits[i:i + 8][::-1], 2) for i in range(0, len(bits), 8))
        while data:                                                            # there may be several packets in one transmission
            flips = 0
            for i in range(24):
                flips ^= self.ECC[i] if data[i // 8] >> i % 8 & 1 else 0
            assert data[3] == flips, "ECC"
            size = 4
            if data[0] & 15 > 8:                                               # table 7: 09 to 39 and 0c to 3e are long, 08 is not
                size = 6 + data[1] + 256 * data[2]
                assert int.from_bytes(data[size - 2:size], "little") == self.checksum(data[4:size - 2]), "checksum"
            assert len(data) >= size
            self.packets.append(data[:size].hex(" "))
            data = data[size:]

    @staticmethod
    def checksum(data):
        """x^16 + x^12 + x^5 + 1 from all ones, low bit first."""
        value = 0xFFFF
        for b in data:
            value ^= b
            for _ in range(8):
                value = value >> 1 ^ (0x8408 if value & 1 else 0)
        return value


async def mipi_dsi_lp(bench):
    w = await bench.open(program("mipi_dsi_lp"))
    lane, back, sent = LowPowerLane(w), [], []
    long = bytes(range(0xF5, 0xFF)) + bytes([0, 0x55, 0xAA])
    for header, data, packet in [
            ("29 01 00", "01", "29 01 00 06 01 0e 1e"),                        # AN4860, figure 29, with ECC and checksum
            ("21 00 00", "", "21 00 00 12"),                                   # H sync start, its ECC is in the source above
            ("39 03 00", "44 02 15", None),                                    # AN4860, figure 57: the tearing signal at line 533
            ("05 11 00", "", None), ("08 0f 0f", "", None), ("d5 ff ff", "", None), ("23 aa 55", "", None),
            ("39 00 00", "", None), ("39 0d 00", long.hex(" "), None)]:
        head, data = bytes.fromhex(header), bytes.fromhex(data)
        words = [int.from_bytes(x, "little") for x in [head] + [data[i:i + 4] for i in range(0, len(data), 4)]]
        w.send(words)
        await w.play(60e-6 + (len(words) + 1) * w.latency, until=lambda: len(w.words[0]) == len(sent) + 1)
        await w.play(1e-6)
        sent.append(head + data)
        assert len(lane.packets) == len(sent), "a packet for each request"
        got = bytes.fromhex(lane.packets[-1])
        assert got[:3] == head and got[4:4 + len(data)] == data and len(got) == 4 + (len(data) + 2 if head[0] & 15 > 8 else 0)
        assert packet in (None, lane.packets[-1]), lane.packets[-1]
        back.append(int.from_bytes(got[:4], "little"))
        assert w.words[0] == back
    eight = [b - a for a, b in zip(lane.marks, lane.marks[7:])]
    assert min(eight) <= w.units(705e-9), "10 Mbit/s within a byte"
    assert not await w.flags()
    return w


# -- Anybus CompactCom 40 in SPI mode, by HMS. Frame, control and status byte, repeating, messages, CRC: chapters 6 and 10 and
#    appendix H of the software design guide HMSI-216-125, https://hmsnetworks.blob.core.windows.net/nlw/docs/default-source/
#    products/anybus/manuals-and-guides---manuals/hms-hmsi-216-125.pdf . Times: chapter 3.4.3 of the hardware guide,
#    hms-hmsi-216-126.pdf in the same place, with the longer ones of the older firmware

def compact_crc(data):
    return (crc(data, 32, 0x04C11DB7, 0xFFFFFFFF) ^ 0xFFFFFFFF).to_bytes(4, "big")


class CompactCom:
    """The module: keeps the process data, and answers one command, Get_Attribute for the module type."""
    MOSI, MISO, SCK, SS = range(4)

    def __init__(self, w):
        self.w, self.inside, self.frames, self.sent = w, False, [], []
        self.rose = self.fell = self.moved = self.selected = -1e12
        self.toggle, self.written, self.answers, self.last = None, None, [], b""
        self.spoil_in, self.spoil_out = None, None                             # a bit to damage on the way in, or out
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x - w.grid) - 2
        if pin == self.SS and not level:
            assert not w.level(self.SCK), "mode 0: the clock rests low"
            self.inside, self.bits, self.out, self.selected = True, [], bytearray(), t
            self._drive(t)
        elif pin == self.SS and self.inside:
            assert t - self.rose >= s(20e-9) and not w.level(self.SCK)
            self.inside = False
            w.drive(self.MISO, None, t + w.units(20e-9))
            self._frame()
        elif not self.inside:
            return
        elif pin == self.MOSI:
            assert t - self.rose >= s(10e-9), "data hold time"
            self.moved = t
        elif pin == self.SCK and level:
            assert t - self.rose >= s(50e-9) and t - self.fell >= s(20e-9) and t - self.selected >= s(20e-9), "20 MHz at most"
            assert t - self.moved >= s(10e-9), "data setup time"
            self.bits.append(w.level(self.MOSI) ^ (len(self.bits) == self.spoil_in))
            self.rose = t
        elif pin == self.SCK:
            assert t - self.rose >= s(20e-9)
            self.fell = t
            self._drive(t)

    def _drive(self, t):
        """The next bit, as late as allowed."""
        i, n = divmod(len(self.bits), 8)
        if n == 0:
            self._more(i)
        if i < len(self.out):
            self.w.drive(self.MISO, self.out[i] >> 7 - n & 1 ^ (len(self.bits) == self.spoil_out), t + self.w.units(20e-9))

    def _data(self):
        return bytes(int("".join(map(str, self.bits[i:i + 8])), 2) for i in range(0, len(self.bits) - 7, 8))

    def _more(self, i):
        """Adds to the answer what the module knows when byte i begins."""
        got = self._data()
        if i == 0:
            self.out += bytes([0, 0, 0x05, 0x00])                              # LEDs 1A and 2A are on
        elif i == 4:
            repeated = self.toggle is not None and got[0] >> 7 == self.toggle
            self.message = self.last if repeated else self.answers.pop(0) if self.answers else b""
            self.last = self.message
            self.out += bytes([0x0C, 0b10 | (0x18 if self.message else 0)])    # PROCESS_ACTIVE, supervised; one command is welcome
            self.out += (0x12345678).to_bytes(4, "little")                     # network time
        elif i == 10:
            room, size = (2 * int.from_bytes(got[k:k + 2], "little") for k in (2, 4))
            assert len(self.message) <= room
            self.size = room + size
            self.out += self.message.ljust(room, b"\0") + bytes(range(0xA1, 0xA1 + size))
            self.out += compact_crc(self.out)
        if i >= 12 and i == 12 + self.size and not self._valid(got):
            self.out[-2] ^= 0xFF                                               # tells the host that its frame was damaged

    def _valid(self, got):
        return got[8 + self.size:12 + self.size] == compact_crc(got[:8 + self.size])

    def _frame(self):
        got = self._data()
        assert len(self.bits) % 8 == 0 and len(got) == len(self.out) == 14 + self.size, "14 bytes and the two fields"
        self.frames.append(got)
        self.sent.append(bytes(self.out))
        if not self._valid(got) or got[0] >> 7 == self.toggle:
            return
        assert self.toggle is not None or got[0] >> 7, "the first frame has its toggle bit set"
        self.toggle, room = got[0] >> 7, 2 * int.from_bytes(got[2:4], "little")
        if got[0] & 1:
            self.written = got[8 + room:8 + self.size]
        if got[0] & 0x08:
            message = got[8:8 + room]
            assert got[0] & 0x10 and message[8] == 0x41 and message[5:8] == b"\1\1\0" and message[10] == 1, "Get_Attribute 1, object 1"
            self.answers.append(bytes([2, 0, 0, 0, message[4], 1, 1, 0, 1, 0, 1, 0, 0x03, 0x04]))       # 0403h: CompactCom 40


async def anybus(bench):
    for data, value in ("0102030405060708", "ebf47227"), ("0055aaff0f5aa5f0", "bea73a2d"), ("0102040810204080", "9af64b49"):
        assert compact_crc(bytes.fromhex(data)).hex() == value                 # the examples in appendix H
    w = await bench.open(program("anybus"), modes={1: "in"})
    module, back = CompactCom(w), []

    async def transfer(control, message, process, room, good=1):
        """One frame, as the host's driver would lay it out."""
        frame = bytes([control, 0]) + room.to_bytes(2, "little") + (len(process) // 2).to_bytes(2, "little") + bytes([0, 0x03])
        frame += message.ljust(2 * room, b"\0") + process
        padded = frame + bytes(-len(frame) % 4)
        size = len(frame) + 6
        w.send([int.from_bytes(padded[i:i + 4], "big") for i in range(0, len(padded), 4)])
        back.append((size + 3) // 4 + 1)
        await w.play(0.2e-3 + (len(padded) // 4 + back[-1]) * w.latency, until=lambda: len(w.words[1]) == sum(back))
        words, count = w.words[1][-back[-1]:], len(module.frames)
        assert len(w.words[1]) == sum(back) and count == len(back) and words[-1] == good, (words, count)
        got = b"".join(x.to_bytes(4, "big") for x in words[:-1])[:size]
        if good or module.spoil_in is not None:
            assert got == module.sent[-1]
        if module.spoil_in is None:
            assert module.frames[-1][:-2] == frame + compact_crc(frame)              # and a word of padding, of any value
        module.spoil_in = module.spoil_out = None
        return got

    ask = bytes([0, 0, 0, 0, 0x5A, 1, 1, 0, 0x41, 0, 1, 0])                    # which type of module are you?
    await transfer(0x80 | 0x18 | 0x02 | 1, ask, bytes.fromhex("c0de1234"), 7)
    assert module.written == bytes.fromhex("c0de1234") and module.answers
    module.spoil_out = 100
    await transfer(0x02, b"", b"\0\0", 7, good=0)
    got = await transfer(0x02, b"", b"\0\0", 7)                                # again, with the same toggle bit
    assert got[5] & 0x18 == 0x18 and got[10:24].hex() == "020000005a01010001000100" + "0304" and got[24:26] == b"\xa1\xa2"
    module.spoil_in = 75
    await transfer(0x82 | 1, b"", bytes.fromhex("beef"), 0, good=0)
    assert module.written == bytes.fromhex("c0de1234")
    await transfer(0x82 | 1, b"", bytes.fromhex("beef"), 0)
    assert module.written == bytes.fromhex("beef")
    got = await transfer(0x02, b"", b"", 0)                                    # the shortest frame
    assert got[:10].hex() == "000005000c0278563412"
    assert not await w.flags() and not await w.flags(1)
    return w


CASES = {"hd44780": hd44780, "tm1637": tm1637, "hx711": hx711, "iso7816": iso7816, "qspi": qspi, "sdio": sdio, "rffe": rffe, "i3c": i3c,
         "dp_aux": dp_aux, "mipi_dsi_lp": mipi_dsi_lp, "anybus": anybus}
