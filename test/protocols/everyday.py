# SPDX-License-Identifier: Apache-2.0
"""The examples of the RP2040's PIO, and things found at home. Each judge follows the public description named above it and sees only the wire."""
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


CASES = {"apa102": apa102}
