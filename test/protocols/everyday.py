# SPDX-License-Identifier: Apache-2.0
"""The examples of the RP2040's PIO, and things found at home. Each judge follows the description named above it and sees only the
wire."""
import random

from protocols.bench import program


# -- APA102: the frames are in the data sheet, https://cdn-shop.adafruit.com/datasheets/APA102.pdf. How the LEDs pass them on,
#    with half a clock of delay each, is measured in https://cpldcpu.com/2014/11/30/understanding-the-apa102-superled/.
#    Shortest clock and set-up time: https://cdn-shop.adafruit.com/product-files/2343/SK9822_SHIJI.pdf, the same LED by another maker

class Strip:
    """A chain of LEDs. Each waits for 32 zeros, keeps the 32 bits from the next 1 on for itself and passes on what follows. Its
    clock output is the inverted input, so every second LED reads on the falling edge of the first one's clock."""

    def __init__(self, w, count, data=0, clock=1):
        self.w, self.data, self.clock, self.changed, self.ticks = w, data, clock, None, []
        self.leds = [dict(zeros=0, word=None, left=0, out=0, colour=None) for _ in range(count)]
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin == self.data:
            self.changed = t
        elif pin == self.clock:
            if self.ticks:
                assert t - self.ticks[-1] >= w.units(30e-9 - w.grid), "a half of the clock is too short"
            self.ticks.append(t)
            if level:
                assert self.changed is None or t - self.changed >= w.units(10e-9 - w.grid), "set-up time of the data"
            for i in reversed(range(0 if level else 1, len(self.leds), 2)):
                self._shift(self.leds[i], self.leds[i - 1]["out"] if i else w.level(self.data, t - 1))

    @staticmethod
    def _shift(led, bit):
        led["out"] = 0
        if led["left"]:
            led["word"], led["left"] = led["word"] << 1 | bit, led["left"] - 1
            if not led["left"]:
                assert led["word"] >> 29 == 7, "an LED frame begins with three ones"
                led["colour"] = led["word"] & 0x1FFFFFFF
        elif led["zeros"] >= 32 and led["word"] is None:
            if bit:
                led["word"], led["left"] = 1, 31
        else:
            led["out"] = bit
        led["zeros"] = 0 if bit else led["zeros"] + 1
        if led["zeros"] >= 32 and not led["left"]:
            led["word"] = None


async def apa102(bench):
    w = await bench.open(program("apa102"))
    strip, short = Strip(w, 70), Strip(w, 3)                         # 70: more than the 64 for which 32 ones would do
    first = [0x1F0000FF, 0x10FF0000, 0x0100FF00, 0x00FFFFFF, 0x1F000000] + [i * 0x01030507 & 0x1FFFFFFF for i in range(5, 70)]
    w.send([70] + first)
    await w.play(0.4e-3 + 75 * w.latency, until=lambda: w.words[0])
    assert w.words[0] == [0xFFFFFFFF] and [led["colour"] for led in strip.leds] == first
    w.send([3, 0x01020304, 0x02030405, 0x1FFFFFFF])
    await w.play(50e-6 + 6 * w.latency, until=lambda: len(w.words[0]) == 2)
    assert [led["colour"] for led in short.leds] == [0x01020304, 0x02030405, 0x1FFFFFFF]
    rises = strip.ticks[::2]
    assert abs(min(b - a for a, b in zip(rises, rises[1:])) / w.units(1) - 1 / 15e6) < 2 * w.grid + 1e-10, "15 MHz"
    assert not await w.flags()
    return w


# -- Pulse width modulation: section 3.6.8 of the RP2040 data sheet, https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf,
#    and pio/pwm of the pico-examples: pulses at regular intervals, high for a fraction of the time that the host chooses

def rises(w, pin, start=0.0):
    """Every high part that begins after `start`, in seconds: when it began, how long it was, and how long until the next one."""
    wave = [(t / w.units(1), v) for t, v in w.wave[pin][1:] if t / w.units(1) > start]
    while wave and not wave[0][1]:
        wave.pop(0)
    return [(a[0], b[0] - a[0], c[0] - a[0]) for a, b, c in zip(wave[::2], wave[1::2], wave[2::2])]


async def pwm(bench):
    w = await bench.open(program("pwm"))
    unit, clock = 1 / w.units(1), 1 / 60e6
    # Periods and widths in clocks. p0: thirds, which no whole number of clocks can give. p1: a period between two clocks as well,
    # and the shortest one. p2: a pulse and a gap of a clock and a half. p3: on, off and on again
    sets = [[(100, 100 / 3), (83.7, 27.9), (400, 1.5), (60, 60)],
            [(100, 200 / 3), (91.3, 27.9), (400, 398.5), (60, 0)],
            [(75.25, 0.6 * 75.25), (54, 30.5), (200, 12.34), (60, 60)]]
    begin = []
    for k, pairs in enumerate(sets):
        await w.store([round(256 * p) for p, _ in pairs] + [round(256 * h) for _, h in pairs], 16 - k % 2 * 8)
        await w.store([16 - k % 2 * 8])
        begin.append(w.now * unit)
        await w.play(50e-6)
    begin.append(w.now * unit)
    for pin in range(3):
        pairs, turn = [(p * clock, h * clock) for p, h in (s[pin] for s in sets)], 0
        near = lambda high, period: abs(high - pairs[turn][1]) < 2 * w.grid + unit and abs(period - pairs[turn][0]) < 2 * w.grid + unit
        for _, high, period in rises(w, pin, begin[0]):
            while not near(high, period):
                turn += 1                                            # from one set to the next, and nothing in between
                assert turn < 3, f"p{pin}: {high * 1e9:.2f} ns of {period * 1e9:.2f} ns is not what the host asked for"
        for k, (p, h) in enumerate(pairs):                           # the duty cycle over many periods, once the change is over
            some = [x for x in rises(w, pin, begin[k] + 20e-6) if x[0] + x[2] < begin[k + 1]]
            duty = sum(x[1] for x in some) / sum(x[2] for x in some)
            assert len(some) >= 3 and abs(duty - h / p) < (w.grid + unit) / p, f"p{pin}: duty cycle {duty:.5f}, not {h / p:.5f}"
    settled = begin[0] + 15e-6
    edges = [(t * unit, v) for t, v in w.wave[3] if t * unit > settled]
    assert w.level(3, w.units(settled)) == 1 and [v for _, v in edges] == [0, 1], "on, off and on again, and no gap in between"
    assert all(b < t < b + 5e-6 for b, (t, _) in zip(begin[1:], edges))
    assert not await w.flags(), await w.flags()
    return w


# -- Manchester code: section 3.6.5 of the RP2040 data sheet (a 1 is low, then high) and https://en.wikipedia.org/wiki/Manchester_code
#    (convention of IEEE 802.3). The words sent are those of the example there, 0, 0x0ff0a55a and 0x12345678.

def bits_of(word, n=32):
    return [word >> i & 1 for i in range(n)]


def word_of(bits):
    return sum(b << i for i, b in enumerate(bits))


def shortest_pause(w, pin, bit):
    """No code of this kind goes without a change for longer than a bit. What is longer is a pause between two words."""
    times = [t / w.units(1) for t, _ in w.wave[pin][1:]]
    return min(b - a for a, b in zip(times, times[1:]) if b - a > 1.1 * bit)


def manchester_read(w, pin, bit, start=0.0):
    """Reads frames of any length from a line that rests low. Every edge has to be in the middle or at the end of a bit, and every
    bit needs the one in its middle."""
    edges, slack, frames = [(t / w.units(1), v) for t, v in w.wave[pin][1:]], 2 * w.grid + 0.1e-9, []
    edges = [e for e in edges if e[0] > start]
    while edges and not edges[0][1]:
        edges.pop(0)
    while edges:
        begin, bits = edges[0][0], []
        at = {}
        for t, v in edges:
            k = round((t - begin) / bit * 2)
            if at and k > max(at) + 2:
                break
            assert abs(t - begin - k * bit / 2) < slack, f"edge {(t - begin) * 1e9:.2f} ns into the frame"
            at[k] = v
        edges = edges[len(at):]
        while 2 * len(bits) + 1 in at:
            bits.append(at[2 * len(bits) + 1])
        assert max(at) in (2 * len(bits) - 1, 2 * len(bits)) and not at[max(at)], "a bit without an edge in its middle"
        frames.append(bits)
    return frames


def manchester_send(w, pin, bits, t, bit, idle=0):
    """Drives the line from time t on, in seconds, and returns the time of the end."""
    for b in bits:
        w.drive(pin, 1 - b, w.units(t))
        w.drive(pin, b, w.units(t + bit / 2))
        t += bit
    w.drive(pin, idle, w.units(t))
    return t


async def manchester(bench):
    w = await bench.open(program("manchester"), modes={2: "in"}, low=[2])
    words, start, bit = [0, 0x0FF0A55A, 0x12345678, 0xFFFFFFFF, 0x55555555], [0] * 4, 100e-9
    w.send(words)
    t, heard = w.now / w.units(1) + 3e-6, []
    for rate in (1.0, 1.02, 0.98):                                  # the senders at the other end, while this one sends
        for word in words + [0xAAAAAAAA, 0x80000001]:
            t = manchester_send(w, 2, start + bits_of(word), t, bit / rate) + 1e-6 + w.latency
            heard.append(word)
    await w.play(t - w.now / w.units(1) + 20e-6 + 6 * w.latency, until=lambda: len(w.words[1]) == len(heard) and w.now / w.units(1) > t)
    assert w.words[1] == heard, [hex(x) for x in w.words[1]]
    assert shortest_pause(w, 0, bit) >= 1e-6 - w.grid - 1e-10
    assert manchester_read(w, 0, bit) == [start + bits_of(word) for word in words] and not await w.flags(0) and not await w.flags(1)
    t = manchester_send(w, 2, start + bits_of(0x600DF00D) + start + bits_of(0xBAD0BAD0), w.now / w.units(1) + 2e-6, bit)
    t = manchester_send(w, 2, start + bits_of(0x0000BEEF), t + 1e-6, bit)
    await w.play(t - w.now / w.units(1) + 5e-6 + 3 * w.latency)
    assert w.words[1][len(heard):] == [0x600DF00D, 0xBEEF], "a word without a pause before it is passed over, the next one is read"
    return w


# -- Differential Manchester code: section 3.6.6 of the RP2040 data sheet (a change at the start of every bit, one in the middle of
#    a 1), and https://en.wikipedia.org/wiki/Differential_Manchester_encoding. The first words are those of the data sheet's example.

def biphase_read(w, pin, bit, start=0.0, slack=None):
    """Reads frames of any length. Only the times of the changes count, not the levels. A lone change is a line that comes to rest."""
    edges, slack, frames = [t / w.units(1) for t, _ in w.wave[pin][1:]], slack or 2 * w.grid + 0.1e-9, []
    edges = [t for t in edges if t > start]
    while edges:
        begin, bits, i = edges[0], [], 1
        while i < len(edges) and edges[i] - edges[i - 1] < 1.25 * bit:
            here = begin + len(bits) * bit
            one = edges[i] - here < 0.75 * bit
            if one:
                assert abs(edges[i] - here - bit / 2) < slack, "a change that is not in the middle of a bit"
                i += 1
                assert i < len(edges), "no change after the last bit"
            assert abs(edges[i] - here - bit) < slack, "a bit that does not begin with a change"
            bits.append(int(one))
            i += 1
        edges = edges[i:]
        frames += [bits] if bits else []
    return frames


def biphase_send(w, pin, bits, t, bit, level):
    """Drives the line from time t on, in seconds. Returns the time of the last change and the level after it."""
    for b in bits:
        w.drive(pin, level := 1 - level, w.units(t))
        if b:
            w.drive(pin, level := 1 - level, w.units(t + bit / 2))
        t += bit
    w.drive(pin, level := 1 - level, w.units(t))
    return t, level


async def diff_manchester(bench):
    w = await bench.open(program("diff_manchester"), modes={2: "in"}, low=[2])
    words, start, bit = [0, 0x0FF0A55A, 0x12345678, 0xFFFFFFFF, 0x55555555, 0x80000000], [0] * 4, 100e-9
    w.send(words)
    t, heard, level = w.now / w.units(1) + 3e-6, [], 0
    for rate in (1.0, 1.02, 0.98):                                  # the senders at the other end, while this one sends
        for word in words + [0x7FFFFFFF]:                           # these leave the line high as often as low
            t, level = biphase_send(w, 2, start + bits_of(word), t, bit / rate, level)
            t, heard = t + 2e-6 + w.latency, heard + [word]
    await w.play(t - w.now / w.units(1) + 20e-6 + 6 * w.latency, until=lambda: len(w.words[1]) == len(heard) and w.now / w.units(1) > t)
    assert w.words[1] == heard, [hex(x) for x in w.words[1]]
    assert shortest_pause(w, 0, bit) >= 2e-6 - w.grid - 1e-10
    assert biphase_read(w, 0, bit) == [start + bits_of(word) for word in words] and not await w.flags(0) and not await w.flags(1)
    t, level = biphase_send(w, 2, (start + bits_of(0x600DF00D)) * 2, w.now / w.units(1) + 2e-6, bit, level)
    t, level = biphase_send(w, 2, start + bits_of(0x0000BEEF), t + 2e-6, bit, level)
    await w.play(t - w.now / w.units(1) + 5e-6 + 3 * w.latency)
    assert w.words[1][len(heard):] == [0x600DF00D, 0xBEEF], "a word without a pause before it is passed over, the next one is read"
    return w


# -- Clocked input: pio/clocked_input of the pico-examples, https://github.com/raspberrypi/pico-examples/tree/master/pio/clocked_input:
#    data that is read on the rising edge, like SPI in mode 0. The other side is a master with a clock and a jitter of its own.

class Master:
    """Drives data (p0), clock (p1) and valid (p7). Data and valid change up to 15 ns after a falling edge of the clock, and every
    edge of the clock is up to 2 ns off."""

    def __init__(self, w, rate, start, seed=1):
        self.w, self.period, self.t, self.random = w, 1 / rate, start, random.Random(seed)

    def cycle(self, data, valid=1):
        """One bit: the clock is low, then high. It ends when the clock falls."""
        w, t, half = self.w, self.t, self.period / 2
        for pin, level in ((0, data), (7, valid)):
            w.drive(pin, level, w.units(t + self.random.uniform(0, 15e-9)))
        w.drive(1, 1, w.units(t + half + self.random.uniform(-2e-9, 2e-9)))
        w.drive(1, 0, w.units(t + 2 * half + self.random.uniform(-2e-9, 2e-9)))
        self.t += self.period

    def word(self, value, bits):
        for i in reversed(range(bits)):
            self.cycle(value >> i & 1)

    def noise(self, cycles):
        """The clock runs on, and what is on the data wire does not count."""
        for _ in range(cycles):
            self.cycle(self.random.getrandbits(1), 0)


async def clocked_input(bench, rate=3e6, bits=32, seed=1):
    pick, sent = random.Random(seed), []
    w = await bench.open(program("clocked_input", RATE=int(rate), WIDTH=bits), modes={p: "in" for p in (0, 1, 7)}, low=[1])
    for off in (1.0, 1.01, 0.99):
        m = Master(w, rate * off, w.now / w.units(1) + 2e-6, seed)
        for gap in (0, 1, 13):
            burst = [pick.getrandbits(bits) for _ in range(3)] + [1 << bits - 1]
            for value in burst:
                m.word(value, bits)                                 # without a pause between them
            sent += burst
            if gap:
                m.noise(gap)
            m.t += pick.uniform(1e-6, 2e-6)                         # the clock stops for a while
        await w.play(m.t - w.now / w.units(1) + 20 * w.latency, until=lambda: len(w.words[0]) == len(sent) and w.now / w.units(1) > m.t)
        assert w.words[0] == sent, [hex(a ^ b) for a, b in zip(w.words[0], sent)]
    assert not await w.flags()
    return w


# -- Logic analyzer: pio/logic_analyser of the pico-examples, https://github.com/raspberrypi/pico-examples/tree/master/pio/logic_analyser.
#    That one stores the levels at a fixed rate after a trigger. This one stores times, so the times are what is judged.

class Wires:
    """Moves pins at known times, in seconds from now, and remembers when."""

    def __init__(self, w, levels):
        self.w, self.level, self.edges = w, dict(levels), []
        for pin, level in levels.items():
            w.drive(pin, level)

    def turn(self, pin, *times):
        for t in times:
            self.level[pin] ^= 1
            self.w.drive(pin, self.level[pin], self.w.units(t))
            self.edges.append((t, pin, self.level[pin]))

    def since(self, trigger, pin):
        """What the analyzer should have seen: the time after the trigger and the level of every edge from there on."""
        return [(t - trigger, v) for t, p, v in sorted(self.edges) if p == pin and t >= trigger]


async def logic_analyzer(bench):
    w = await bench.open(program("logic_analyzer"), modes={p: "in" for p in range(8)})
    pick, now = random.Random(3), lambda: w.now / w.units(1)

    async def compare(trigger, most=64):
        """Reads the answers of the four threads and holds them against the edges that were made."""
        before = [len(x) for x in w.words]
        want = [wires.since(trigger, pin)[:most] for pin in range(3)]
        await w.play(max(e[0] for e in wires.edges) - now() + 0.15e-3 + (sum(map(len, want)) + 6) * (w.latency + 5e-6),
                     until=lambda: all(len(w.words[k + 1]) == before[k + 1] + len(want[k]) + 1 for k in range(3)))
        levels, = w.words[0][before[0]:]
        for pin in range(3):
            count, *times = w.words[pin + 1][before[pin + 1]:]
            times = [((t + 2**31) % 2**32 - 2**31) / w.units(1) for t in times]
            assert count == len(times) == len(want[pin]), f"p{pin}: {count} edges instead of {len(want[pin])}"
            level = levels >> pin ^ sum(t < 1e-6 for t in times)    # the level before the first edge, from that after 1 us
            for t, (true, after) in zip(times, want[pin]):
                level ^= 1
                assert abs(t - true) < 1e-10 + w.reading, f"p{pin}: an edge at {true * 1e9:.2f} ns was seen at {t * 1e9:.2f}"
                assert level & 1 == after

    wires = Wires(w, {0: 0, 1: 0, 2: 1, 3: 0})
    await w.play(20e-6)
    w.send([0x00909])                                               # p0 rises while p3 is high
    await w.play(5e-6 + 3 * w.latency)
    t = now() + 2e-6
    wires.turn(0, t, t + 0.7e-6, t + 1.5e-6)                        # p3 is low
    wires.turn(3, t + 2e-6)
    wires.turn(1, *(t + k * 0.4e-6 for k in range(6)))
    wires.turn(0, t + 2.9e-6)                                       # this one falls
    trigger = t + 3.4567e-6
    wires.turn(0, trigger, *(trigger + x for x in (140e-9, 197.7e-9, 1.2345e-6, 2.5e-6)))
    wires.turn(1, *(trigger + x for x in (20.3e-9, 60e-9, 81e-9, 0.9e-6, 1.3e-6)))
    wires.turn(2, trigger + 40.4e-6)
    for pin in range(3):
        x = 45e-6
        for _ in range(12):
            wires.turn(pin, trigger + x)
            x += pick.uniform(0.3e-6, 9e-6)
    await compare(trigger)
    w.send([0x20004])                                               # p2 falls. Then one pin with more edges than fit, another with none
    wires.level[2] or wires.turn(2, now() + 1e-6)
    await w.play(5e-6 + 3 * w.latency)
    trigger = now() + 1.23e-6
    wires.turn(2, trigger)
    wires.turn(1, *(trigger + 0.5e-6 + k * 0.2713e-6 for k in range(70)))
    await compare(trigger)
    flags = [await w.flags(k) for k in range(4)]
    assert not any(flags), flags
    return w


# -- Incremental encoder: https://en.wikipedia.org/wiki/Incremental_encoder. The states come from its table of normal transitions, up
#    when A leads B. Time per step instead of steps per time, and the bound at low speed, as in the substep example of the PIO,
#    https://github.com/raspberrypi/pico-examples/tree/master/pio/quadrature_encoder_substep

class Encoder:
    """Turns by steps at known times and remembers them. A on p0, B on p1."""
    STATES = [(0, 0), (1, 0), (1, 1), (0, 1)]                       # A leads B, from left to right

    def __init__(self, w):
        self.w, self.position, self.t, self.steps = w, 0, w.now / w.units(1), []
        for pin in (0, 1):
            w.drive(pin, 0)

    def go(self, count, every):
        """abs(count) steps, `every` seconds each, the first one after that time."""
        for _ in range(abs(count)):
            self.t += every
            old = self.STATES[self.position % 4]
            self.position += 1 if count > 0 else -1
            pin = [a != b for a, b in zip(old, self.STATES[self.position % 4])].index(True)
            self.w.drive(pin, self.STATES[self.position % 4][pin], self.w.units(self.t))
            self.steps.append((self.t, self.position, pin))

    def at(self, t):
        return next((p for when, p, _ in reversed(self.steps) if when <= t), 0)

    def still(self, t):
        """How long A has been where it is."""
        return t - max(when for when, _, pin in self.steps if pin == 0 and when <= t)


async def quadrature_decoder(bench):
    w = await bench.open(program("quadrature_decoder", STILL=round(1.5e-3 * 60e6 * 256)), modes={0: "in", 1: "in"}, low=[0, 1])
    now, late = lambda: w.now / w.units(1), 2e-6                    # an edge has to be counted 2 us after it at the latest
    await w.play(5e-6)
    knob = Encoder(w)

    async def ask():
        n, before = len(w.words[0]), now()
        w.send([1])
        await w.play(1e-3 + 6 * w.latency, until=lambda: len(w.words[0]) == n + 2)
        count, step = [(x ^ 2**31) - 2**31 for x in w.words[0][n:]]
        seen = {knob.at(before - late + k * (now() - before + late) / 999) for k in range(1000)}
        assert count in seen, f"count {count}, but the knob was at {min(seen)} to {max(seen)}"
        return step / w.units(1), before

    await ask()
    assert w.words[0] == [0, 0], "it has not moved yet"
    for direction, every in ((1, 5.0123e-6), (-1, 3.3e-6), (1, 0.85e-6), (-1, 41.7e-6)):       # turning, and two extreme speeds
        knob.t = now() + 1e-6
        knob.go(direction * int(7 + (60e-6 + 16 * w.latency) / every), every)
        await w.play(5 * every + 4e-6)
        for k in range(4):
            step, _ = await ask()
            assert now() < knob.t and abs(step - direction * 2 * every) < 1e-10 + w.reading, f"{step * 1e9:.2f} ns, not twice {every * 1e9:.2f}"
            await w.play(0.37 * every)
        await w.play(knob.t - now() + 2.5 * every + 5e-6)
        step, before = await ask()                                  # it has stopped, so the speed gets less with every look
        assert knob.still(before) - late < step * direction < knob.still(now())
        assert w.words[0][-2] == knob.position % 2**32
    knob.t = now() + 1e-6
    knob.go(knob.position % 2, 5e-6)                                # from here the next step up is one of A
    for k in range(7):                                              # one step forth and back, again and again, is no way to go
        knob.go((-1) ** k, 2e-6)
    await w.play(knob.t - now() + 3e-6)
    step, _ = await ask()
    assert step == 0 and w.words[0][-2] == knob.position % 2**32, "A only trembles"
    knob.t = now()
    knob.go(6, 2e-6)
    await w.play(16e-6)
    assert (await ask())[0] > 0
    await w.play(1.6e-3)
    assert (await ask())[0] == 0, "a standstill"
    knob.t = now()
    knob.go(2, 2e-6)
    await w.play(8e-6)
    assert (await ask())[0] == 0, "the first edge after a standstill says nothing about the speed"
    assert not any([await w.flags(k) for k in range(3)])
    return w


# -- Apple Desktop Bus: https://www.lopaciuk.eu/2021/03/26/apple-adb-protocol.html with the table of times from Apple's "Guide to the
#    Macintosh Family Hardware", which is not on the net itself, and Microchip's AN591,
#    https://ww1.microchip.com/downloads/en/AppNotes/00591b.pdf. Its example is the command 0010 1100: device 2, Talk, register 0.

class AdbDevice:
    """A keyboard or mouse. It checks the computer's pulses, obeys commands to its address, and when it has something to say while
    another is asked, it holds the stop bit. Its own clock may be up to 30 % off."""

    def __init__(self, w, address, registers, cell=100e-6, wants=False):
        self.w, self.address, self.registers, self.cell, self.wants = w, address, registers, cell, wants
        self.fell = self.rose = None
        self.state, self.bits, self.quiet, self.held, self.bus = "idle", [], 0, 0, [self]     # held: until when it holds the wire
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        t /= w.units(1)
        if pin or t < self.quiet:
            return
        near = lambda x, nominal, part: abs(x - nominal) <= part * nominal + 2 * w.grid
        if level:
            low, self.rose = t - self.fell, t
            if self.state != "data" and near(low, 800e-6, 0.03):
                assert self.before > 97e-6, "the last bit before was cut off"
                self.state, self.bits = "sync", []
            elif self.state in ("command", "data"):
                stop = len(self.bits) == (8 if self.state == "command" else 17)
                asked = stop and any(abs(d.held - t) < 1e-8 for d in self.bus)
                right = near(low, 70e-6, 0.03) or asked if stop else near(low, 65e-6, 0.05) or near(low, 35e-6, 0.05)
                assert right, f"low for {low * 1e6:.1f} us"
                if stop and self.state == "command":
                    self._obey(t)
                elif stop:
                    self._store()
                else:
                    self.bits.append(int(low < 50e-6))
            return
        if self.state == "sync":
            assert near(t - self.rose, 65e-6, 0.03), "sync"
            self.state = "command"
        elif self.state == "wait":
            assert 140e-6 <= t - self.rose <= 260e-6, "time from stop to start"
            self.state = "data"
        elif self.state in ("command", "data"):
            assert near(t - self.fell, 100e-6, 0.03), "a bit"
            if self.state == "command" and len(self.bits) == 8 and self.wants and word_of(self.bits[3::-1]) != self.address:
                w.drive(0, 0, w.units(t + 2e-6))
                self.held = t + 3 * self.cell
                w.drive(0, None, w.units(self.held))
        self.fell, self.before = t, t - self.fell if self.fell else 1

    def _obey(self, t):
        address, kind, register = word_of(self.bits[3::-1]), word_of(self.bits[5:3:-1]), word_of(self.bits[7:5:-1])
        self.state, self.bits, self.register = "idle", [], register
        if address == self.address and kind == 3 and register in self.registers:
            t += 2 * self.cell
            for b in [1] + bits_of(self.registers[register], 16)[::-1] + [0]:
                self.w.drive(0, 0, self.w.units(t))
                self.w.drive(0, None, self.w.units(t + self.cell * (0.35 if b else 0.65)))
                t += self.cell
            self.quiet, self.wants = t, False
        elif address == self.address and kind == 2:
            self.state = "wait"

    def _store(self):
        assert self.bits[0] == 1, "a start bit is a 1"
        self.registers[self.register] = value = word_of(self.bits[:0:-1])
        self.state = "idle"
        if self.register == 3:
            self.address = value >> 8 & 15


async def adb(bench):
    w = await bench.open(program("adb"), modes={0: "od"})
    keyboard = AdbDevice(w, 2, {0: 0x00FF, 3: 0x6202}, cell=72e-6, wants=True)              # a has been pressed; fast
    mouse = AdbDevice(w, 3, {3: 0x6301}, cell=128e-6)                                       # has not moved; slow
    keyboard.bus = mouse.bus = [keyboard, mouse]
    w.send([0x3C])
    await w.play(4e-3 + 2 * w.latency, until=lambda: w.words[0])
    assert w.words[0] == [0x20000], "the mouse has nothing new, the keyboard asks for service"
    w.send([0x2C])
    await w.play(6e-3 + 2 * w.latency, until=lambda: len(w.words[0]) == 2)
    assert w.words[0][1:] == [0x100FF] and not await w.flags()
    if w.grid:                                                                              # enough for the simulated chip
        return w
    w.send([0x68FE012B, 0x2C, 0x8F, 0x3F])                                                  # register 3: from now on at address 8
    await w.play(20e-3 + 5 * w.latency, until=lambda: len(w.words[0]) == 6)
    assert keyboard.address == 8 and mouse.address == 3
    assert w.words[0][2:] == [0, 0, 0x168FE, 0x16301], [hex(x) for x in w.words[0]]
    assert not await w.flags()
    return w


# -- PlayStation controller: https://psx-spx.consoledev.net/controllersandmemorycards/, "Controller and Memory Card Signals" and
#    "Standard Controllers". The identities 5A41h and 5A73h and the order of the buttons are from its tables.

class Pad:
    """Shifts on the falling edge, reads on the rising one, and asks for each further byte with a pulse on /ACK."""

    def __init__(self, w, answer, delay=8e-6, cmd=0, clk=1, dat=2, sel=3, ack=4):
        self.w, self.answer, self.delay = w, answer, delay
        self.cmd, self.clk, self.dat, self.sel, self.ack = cmd, clk, dat, sel, ack
        self.got, self.polls, self.bits, self.fell, self.ready, self.changed = [], [], [], None, 0, 0
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        t /= w.units(1)
        if pin == self.sel:
            if level and (self.got or self.bits):
                assert not self.bits, "the pad was let go within a byte"
                self.polls.append(bytes(self.got))
            self.got, self.bits, self.ready = [], [], t
            w.drive(self.dat, None)
        elif pin == self.cmd:
            self.changed = t
        elif pin == self.clk and not w.level(self.sel):
            if level:
                assert abs(t - self.fell - 2e-6) < 0.1e-6 and t - self.changed > 1.5e-6
                self.bits.append(w.level(self.cmd))
                if len(self.bits) == 8:
                    self._byte(t)
                return
            assert t > self.ready and (not self.bits or abs(t - self.fell - 4e-6) < 0.1e-6), "250 kHz, and not before the end of /ACK"
            self.fell = t
            if self.got and self.answer:
                bit = self.answer[len(self.got) - 1] >> len(self.bits) & 1
                w.drive(self.dat, None if bit else 0, w.units(t + 0.4e-6))

    def _byte(self, t):
        self.got.append(word_of(self.bits))
        self.bits, last = [], len(self.got) > len(self.answer or b"")
        if self.got[0] == 1 and self.answer and not last:
            self.ready = t + self.delay + 3e-6
            self.w.drive(self.ack, 0, self.w.units(t + self.delay))
            self.w.drive(self.ack, None, self.w.units(self.ready))
        else:
            self.ready = t + 1                                       # no clock may come any more
        self.w.drive(self.dat, None, self.w.units(t + 2e-6))


async def psx_pad(bench):
    w = await bench.open(program("psx_pad"), modes={2: "in", 4: "in"})
    pad = Pad(w, bytes.fromhex("415af7bf"))                          # digital: start and cross are pressed
    w.send([0])
    await w.play(0.6e-3 + 2 * w.latency, until=lambda: len(w.words[0]) == 2 and pad.polls)
    assert w.words[0] == [0x5A41, 0xBFF7] and pad.polls == [bytes.fromhex("0142000000")]
    pad.answer, pad.delay = bytes.fromhex("735aeffd80017fc3"), 60e-6                          # with sticks, and slow: up and R2
    w.send([0xFF01])
    await w.play(1.2e-3 + 2 * w.latency, until=lambda: len(w.words[0]) == 6 and len(pad.polls) == 2)
    assert w.words[0][2:] == [0x5A73, 0xFDEF, 0x0180, 0xC37F]
    assert pad.polls[1] == bytes.fromhex("01420001ff00000000"), "the motors are after 01 42 00"
    pad.answer = None                                               # unplugged
    w.send([0])
    await w.play(0.4e-3 + 2 * w.latency, until=lambda: len(pad.polls) == 3)
    assert w.words[0][6:] == [0xFFFFFFFF] and pad.polls[2] == b"\x01" and w.level(3) == 1
    pad.answer = bytes.fromhex("415afffe")
    w.send([0])
    await w.play(0.6e-3 + 2 * w.latency, until=lambda: len(w.words[0]) == 9)
    assert w.words[0][7:] == [0x5A41, 0xFEFF] and not await w.flags()
    return w


# -- S.BUS: Futaba publishes no description. This follows three that agree with one another:
#    https://github.com/uzh-rpg/rpg_quadrotor_control/wiki/SBUS-Protocol, https://sigrok.org/wiki/Protocol_decoder:Sbus_futaba and
#    https://github.com/bolderflight/sbus. The channels of the first frame and their 22 bytes are the example of
#    https://github.com/johnelliott/go-sbus (whose flags are the other way round, so they are not taken from there).

SBUS_CHANNELS = [0, 0, 0x7FF, 0, 0, 0, 0, 0x400, 0, 0, 0x720, 0, 0, 0xFF, 0, 0]
SBUS_BYTES = bytes([0, 0, 0b11000000, 0b11111111, 1, 0, 0, 0, 0, 0, 0b10000000, 0, 0, 0, 0b11001000, 1, 0, 0b10000000, 0b1111111, 0, 0, 0])


def sbus_frame(channels, flags):
    """Channel 1 first, lowest bit first, without gaps."""
    bits = sum((bits_of(c, 11) for c in channels), [])
    return bytes([0x0F, *(word_of(bits[i:i + 8]) for i in range(0, 176, 8)), flags, 0])


def sbus_words(channels, flags):
    return [a | b << 11 for a, b in zip(channels[::2], channels[1::2])] + [flags]


def sbus_read(w, pin, start):
    """The frame that begins with the first rising edge after start: 25 characters without a pause, all edges within 1 % of a bit."""
    wave = [(t / w.units(1), v) for t, v in w.wave[pin]]
    first = next(t for t, v in wave if t > start and v)
    edges = [t for t, _ in wave if first <= t < first + 3e-3 - 1e-6]
    assert all(abs((t - first) / 1e-5 - round((t - first) / 1e-5)) < 0.01 for t in edges), "100,000 baud"
    level = [[v for t, v in wave if t <= first + (i + 0.5) * 1e-5][-1] for i in range(300)]
    data = []
    for i in range(0, 300, 12):
        bits = [1 - v for v in level[i:i + 12]]                                             # high is a 0
        assert bits[0] == 0 and bits[10:] == [1, 1] and sum(bits[1:10]) % 2 == 0, "start bit, even parity and two stop bits"
        data.append(word_of(bits[1:9]))
    return first, bytes(data)


def sbus_send(w, pin, data, t, bit=1e-5, wrong=None, tail=None):
    """Draws the characters from t on. Number wrong ends with tail, or with the wrong parity bit."""
    for n, byte in enumerate(data):
        parity = bin(byte).count("1") & 1
        for b in [0, *bits_of(byte, 8), *([parity, 1, 1] if n != wrong else tail or [1 - parity, 1, 1])]:
            w.drive(pin, 1 - b, w.units(t))
            t += bit
    w.drive(pin, 0, w.units(t))
    return t


async def sbus(bench):
    w = await bench.open(program("sbus", PERIOD=round(4e-3 * 60e6 * 256)), modes={2: "in"}, low=[2])     # 4 ms, to be done sooner
    rng = random.Random(8)
    assert sbus_frame(SBUS_CHANNELS, 0) == b"\x0f" + SBUS_BYTES + b"\0\0", "the judge itself"
    second = [rng.randrange(2048) for _ in range(16)]
    sticks = [rng.randrange(192, 1793) for _ in range(16)]
    w.send(sbus_words(SBUS_CHANNELS, 0b1001) + sbus_words(second, 0b0110))
    here = w.now / w.units(1)
    sbus_send(w, 2, b"\x0f" + sbus_frame(sticks, 0b0101)[14:], here + 50e-6)                 # joined where a byte looks like a header
    end = sbus_send(w, 2, sbus_frame(sticks, 0b0101), here + 2.2e-3, 1.015e-5)
    sent = lambda: any(v and t > w.units(1e-6) and w.now > t + w.units(3e-3) for t, v in w.wave[0])
    await w.play(5.6e-3 + 20 * w.latency, until=lambda: len(w.words[1]) == 9 and sent())
    assert w.words[1] == sbus_words(sticks, 0b0101) and w.now / w.units(1) > end - 0.2e-3
    first, data = sbus_read(w, 0, here)
    assert data == b"\x0f" + SBUS_BYTES + b"\x09\0"
    if w.grid:                                                                              # enough for the simulated chip
        assert not await w.flags() and not await w.flags(1)
        return w
    await w.play(8e-3 + 20 * w.latency)
    again, data = sbus_read(w, 0, first + 3.01e-3)
    assert data == sbus_frame(second, 0b0110) and (abs(again - first - 4e-3) < 1e-6 or w.latency), "one frame every PERIOD"
    good, bad = sbus_frame(second, 0b1000), sbus_frame(second, 0b0011)
    for data, options in ((bad, {"wrong": 20}), (bad, {"wrong": 24, "tail": [0, 0, 0]}), (bad, {"wrong": 24, "tail": [0, 1, 0]}),
                          (b"\x0e" + bad[1:], {}), (bad[:-1] + b"\x04", {}), (bad[:24], {}), (good, {"bit": 0.985e-5})):
        end = sbus_send(w, 2, data, w.now / w.units(1) + 50e-6, **options)
        await w.play(end - w.now / w.units(1) + 4e-3)
    await w.play(10 * w.latency, until=lambda: len(w.words[1]) == 18)
    assert w.words[1][9:] == sbus_words(second, 0b1000), "only whole and faultless frames"
    assert not await w.flags() and not await w.flags(1)
    return w


# -- Linear time code: https://tech.ebu.ch/docs/tech/tech3097.pdf (EBU Tech. 3097), sections 2, 3, 4.5, 5.3 and 6. It has no example
#    of a whole code word. https://en.wikipedia.org/wiki/Linear_timecode has the same bits, and the rising edge at the start.

def time_codes(w, pin, bit, start):
    """The code words from the first rising edge on, as time and user bits. Every change is within 2.5 us of its place in a clock
    period of 500 us, or 0.5 % of any other period, counted from the start of its code word."""
    edges = [(t / w.units(1), v) for t, v in w.wave[pin] if t / w.units(1) > start]
    while not edges[0][1]:
        edges.pop(0)
    origin, words = edges[0][0], []
    slack = 0.005 * bit + 2 * w.grid
    while w.now / w.units(1) > origin + 80.5 * bit:
        here = [(t - origin, v) for t, v in edges if -slack <= t - origin < 80 * bit - slack]
        assert abs(here[0][0]) <= slack and here[0][1] == 1, "a picture starts with a rising edge"
        bits = []
        for i in range(80):
            t, _ = here.pop(0)
            assert abs(t - i * bit) <= slack, "a change at the start of every bit"
            bits.append(int(bool(here) and here[0][0] < (i + 1) * bit - slack))
            if bits[-1]:
                assert abs(here.pop(0)[0] - (i + 0.5) * bit) <= slack, "a change in the middle of a 1"
        assert not here and bits.count(0) % 2 == 0, "bit 59 makes the number of zeros even"
        assert bits[64:] == [0, 0] + [1] * 12 + [0, 1], "synchronising word"
        assert not any(bits[i] for i in (10, 11, 27, 43, 58)), "flags and unassigned bits"
        digits = [word_of(bits[i:i + n]) for i, n in ((56, 2), (48, 4), (40, 3), (32, 4), (24, 3), (16, 4), (8, 2), (0, 4))]
        words.append(("{}{}:{}{}:{}{}:{}{}".format(*digits), word_of(sum((bits[i:i + 4] for i in range(4, 64, 8)), []))))
        origin += 80 * bit
    return words


async def ltc(bench):
    async def run(first, pictures, user, then=None, real=False):                            # a hundred times faster than real
        half = 250e-6 if real else 2.5e-6
        w = await bench.open(program("ltc") if real else program("ltc", HALF=round(half * 60e6 * 256)))
        await w.store([user])
        here = w.now / w.units(1)
        w.send([first])
        await w.play(1e-3 + 2 * w.latency, until=lambda: len(w.wave[0]) > 3)
        if then is not None:                                                                # other user bits, within picture 2
            await w.play(240 * half)
            await w.store([then])
            pictures -= 1.5
        await w.play((pictures * 160 + 4) * half)
        assert not await w.flags()
        return w, time_codes(w, 0, 2 * half, here)

    w, got = await run(0x23595923, 3, 0x8421F06E, then=0x18)
    assert got == [("23:59:59:23", 0x8421F06E), ("23:59:59:24", 0x8421F06E), ("00:00:00:00", 0x18)]
    if w.grid:                                                                              # enough for the simulated chip
        return w
    for first, user, second in ((0x09595924, 1, "10:00:00:00"), (0x00090908, 0, "00:09:09:09"), (0x19092924, 3, "19:09:30:00"),
                                (0x01295924, 0xFFFFFFFF, "01:30:00:00"), (0x20103019, 0x70000000, "20:10:30:20")):
        _, got = await run(first, 2, user)
        assert got[0][0].replace(":", "") == f"{first:08x}" and got[1] == (second, user)
    _, got = await run(0x10203004, 1, 0x12345678, real=True)
    assert got == [("10:20:30:04", 0x12345678)]
    return w


# -- PS/2, computer side: http://www.burtonsys.com/ps2_chapweske.htm (A. Chapweske, "The PS/2 Mouse/Keyboard Protocol") and the times
#    T1 to T9 of https://www.networktechinc.com/ps2-prots.html. The scan code 15h of Q is the example of the first. What is said here,
#    AA, ED, FA, 02, FA, is from the dialog between a computer and its keyboard that the same author recorded:
#    https://web.archive.org/web/2016/http://www.computer-engineering.org/ps2keyboard/

class Keyboard:
    """Makes the clock in both directions, waits when the computer holds it low, and sends again what was cut off."""

    def __init__(self, w, half=30e-6, setup=25e-6, dat=0, clk=1):
        self.w, self.half, self.setup, self.dat, self.clk = w, half, setup, dat, clk           # setup is T1, 5 to 25 us
        self.queue, self.got, self.option, self.acks, self.asleep, self.delay = [], [], False, True, False, 0.2e-3
        self._run(self._live())

    def _run(self, steps):
        wait = next(steps)
        self.w.later(self.w.now + self.w.units(wait), lambda t: self._run(steps))

    def _live(self):
        high = 0
        while True:
            yield 10e-6
            high = high + 10e-6 if self.w.level(self.clk) else 0
            if high and not self.asleep and not self.w.level(self.dat):
                yield from self._listen()
                high = 0
            elif high > 50e-6 and self.queue and not self.asleep:
                yield from self._talk(self.queue[0])
                high = 0

    def _talk(self, item):
        """A plain byte, or a byte with a fault: "parity", "start", "stop", or the number of the bit after which the clock stops."""
        byte, fault = item if isinstance(item, tuple) else (item, None)
        parity = 1 - bin(byte).count("1") % 2
        bits = [int(fault == "start"), *bits_of(byte, 8), parity ^ (fault == "parity"), int(fault != "stop")]
        for n, b in enumerate(bits):
            if n == fault:
                yield 0.5e-3
                break
            self.w.drive(self.dat, None if b else 0)
            yield self.setup
            if not self.w.level(self.clk):                                                  # the computer wants the line
                self.w.drive(self.dat, None)
                return
            self.w.drive(self.clk, 0)
            yield self.half
            self.w.drive(self.clk, None)
            yield self.half - self.setup
        self.w.drive(self.dat, None)
        self.queue.pop(0)

    def _listen(self):
        w, s = self.w, self.w.units(1)
        (fell, _), (rose, _) = w.wave[self.clk][-2:]
        assert (rose - fell) / s >= 99.99e-6 and fell < w.wave[self.dat][-1][0] < rose, "clock low for 100 us, data low, clock high"
        yield self.delay
        bits = []
        for _ in range(10):
            w.drive(self.clk, 0)
            yield self.half
            w.drive(self.clk, None)
            rose = w.now
            yield self.half
            assert w.wave[self.dat][-1][0] <= rose + w.units(1e-6), "data may change only while the clock is low"
            bits.append(w.level(self.dat))
        assert bits[9] == 1, "stop bit"
        if self.acks:
            w.drive(self.dat, 0)
        yield 5e-6
        w.drive(self.clk, 0)
        yield self.half
        w.drive(self.clk, None)
        w.drive(self.dat, None)
        byte = word_of(bits[:8])
        if sum(bits[:9]) % 2 == 0:
            self.queue.append(0xFE)                                                         # say that again
        elif self.acks:
            self.got.append(byte)
            self.queue.extend([0xEE] if byte == 0xEE and not self.option else [0xFA])
            self.option = byte == 0xED


async def ps2_host(bench):
    w = await bench.open(program("ps2_host"), modes={0: "od", 1: "od"})

    async def hears(words, seconds):
        w.words[0].clear()
        await w.play(seconds + 6 * w.latency, until=lambda: len(w.words[0]) >= len(words))
        assert w.words[0] == words, [hex(x) for x in w.words[0]]

    keyboard = Keyboard(w)
    keyboard.queue += [0xAA]                                                                 # its test after power up has passed
    await hears([0xAA], 1.5e-3)
    w.send([0xED], 1)                                                                       # set the lights
    await hears([0x200, 0xFA], 3e-3)
    keyboard.queue += [(0x1C, "parity")]
    await hears([0x11C], 1.5e-3)
    assert keyboard.got == [0xED] and not await w.flags()
    if w.grid:                                                                              # enough for the simulated chip
        return w
    keyboard.half, keyboard.setup = 50e-6, 5e-6                                             # 10 kHz
    keyboard.delay = 14.7e-3                                                                # the first clock may take 15 ms
    w.send([0x02], 1)                                                                       # num lock on
    await hears([0x200, 0xFA], 19e-3)
    keyboard.delay = 0.2e-3
    keyboard.queue += [0x15, 0xF0, 0x15, (0x15, "start"), (0xF0, "stop"), (0x15, 5), 0x5A]
    await hears([0x15, 0xF0, 0x15, 0x115, 0x1F0, 0x100, 0x5A], 12e-3)
    assert keyboard.got == [0xED, 0x02]
    for k in range(8):                                                                      # both begin at almost the same time
        await w.play(0.4e-3)
        keyboard.queue += [0x1C]
        await w.play(k * 25e-6)
        w.send([0xEE], 1)                                                                   # echo
        w.words[0].clear()
        await w.play(5e-3 + 4 * w.latency, until=lambda: len(w.words[0]) == 3)
        assert w.words[0] in ([0x1C, 0x200, 0xEE], [0x200, 0x1C, 0xEE], [0x200, 0xEE, 0x1C]), [hex(x) for x in w.words[0]]
    keyboard.acks = False
    w.send([0xF4], 1)
    await hears([0x300], 3e-3)
    keyboard.asleep = True
    w.send([0xF4], 1)
    await hears([0x300], 16e-3)
    await w.play(0.2e-3)
    assert w.level(0) == w.level(1) == 1 and not await w.flags() and not await w.flags(1)
    return w


CASES = {"apa102": apa102, "pwm": pwm, "manchester": manchester, "diff_manchester": diff_manchester, "clocked_input": clocked_input,
         "logic_analyzer": logic_analyzer, "quadrature_decoder": quadrature_decoder, "adb": adb, "psx_pad": psx_pad, "sbus": sbus,
         "ltc": ltc, "ps2_host": ps2_host}
