# SPDX-License-Identifier: Apache-2.0
"""An audio codec at the other end of an I2S bus."""
import random

from protocols.bench import program


class I2sCodec:
    """Follows the timing of the I2S bus specification (word select and data are taken on the rising clock edge, the first bit comes one
    clock after word select has changed) and the numbers of the ADAU1761's data sheet: 5 ns before and after that edge, and an answer
    up to 25 ns after the falling one. What it plays comes back `delay` frames later, the left side at a quarter and the right side
    upside down at an eighth."""

    def __init__(self, w, out=0, clock=1, side=2, back=3, delay=3):
        self.w, self.out, self.clock, self.side, self.back = w, out, clock, side, back
        self.changed, self.rose, self.now, self.bits = {}, None, None, None
        self.sending, self.frames, self.starts, self.played = [], 0, [], [[], []]
        self.queue = [[0] * delay, [0] * delay]
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin in (self.out, self.side):
            self.changed[pin] = t
            assert self.rose is None or t - self.rose >= w.units(5e-9 - w.grid), "changed too soon after the clock edge"
        elif pin == self.clock and level:
            for p, when in self.changed.items():
                assert t - when >= w.units(5e-9 - w.grid), "changed too late before the clock edge"
            self.rose = t
            self.take(t, w.level(self.side, t - 1), w.level(self.out, t - 1))
        elif pin == self.clock and self.sending:
            w.drive(self.back, self.sending.pop(0), t + w.units(25e-9))

    def take(self, t, side, bit):
        if self.bits is not None:
            self.bits.append(bit)
        if side == self.now:
            return
        if self.now is not None and self.bits is not None:           # this bit still belongs to the side that ends
            assert len(self.bits) == 32, "32 clocks on each side"
            word = int("".join(map(str, self.bits)), 2)
            assert word & 0xFF == 0, "24 bits, highest first, and zeros after them"
            self.played[self.now].append(word >> 8)
        if side == 0:
            self.starts.append(t)
        if self.now is not None:
            self.bits = []
            if len(self.starts) and self.played[side]:
                sample = self.played[side][-1]
                sample -= (sample & 1 << 23) << 1
                self.queue[side].append(sample >> 2 if side == 0 else -sample >> 3)
                word = self.queue[side].pop(0) & 0xFFFFFF
                self.sending = [word >> 23 - i & 1 for i in range(24)] + [0] * 8
        self.now = side


async def i2s_analyzer(bench, clock=60):
    """At 60 MHz a bit is 20 clocks. At 40 MHz, as on the FPGA, it is 13 1/3, and the rest of a frame is made up at its end."""
    w = await bench.open(program("i2s_analyzer", clock=clock), modes={0: "pp", 1: "pp", 2: "pp", 3: "in"})
    codec, rng = I2sCodec(w), random.Random(48)
    wave = [0x7FFFFF, 0x800000, 1, 0xFFFFFF] + [rng.randrange(1 << 24) for _ in range(44)]
    await w.store(wave + wave[:1])
    w.send([0])
    await w.play(1.3e-3)
    w.send([96], thread=1)
    await w.play(2.5e-3 + 100 * w.latency, until=lambda: len(w.words[1]) == 96)
    played = codec.played
    for side in (0, 1):                                              # nothing missing and nothing twice
        first = 1 - side                                             # the very first word has no edge of word select before it
        assert len(played[side]) > 96 and played[side] == [wave[(i + first) % 48] for i in range(len(played[side]))]
    assert all(abs(t - codec.starts[1] - w.units(i * 256 / 12e6)) <= w.units(2 * w.grid) + 16 for i, t in enumerate(codec.starts[1:]))
    signed = [s - ((s & 1 << 23) << 1) for s in wave]
    # the device keeps a sample until its next frame, and then for `delay` more
    left = [2 * (signed[(i - 4) % 48] >> 2) for i in range(48)]
    right = [2 * (-signed[(i - 4) % 48] >> 3) for i in range(48)]
    assert [s - ((s & 1 << 31) << 1) for s in w.words[1]] == left + right
    assert not await w.flags() and not await w.flags(1)
    return w


CASES = {"i2s_analyzer": i2s_analyzer}
