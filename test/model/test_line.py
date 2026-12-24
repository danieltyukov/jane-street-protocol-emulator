# SPDX-License-Identifier: Apache-2.0
"""The bit engine against a second description of the line, made of lists instead of a state machine.

wire() says what docs/isa.md promises: which bits follow each other, where a stuffed one goes, and what a line code makes of them.
Random words in random settings are sent, heard back, received from outside, and answered in the middle of a stuffed stream.
"""
import random

import pytest
from protocols.bench import World, assemble

HALT = "\n halt"


def stuffed(bits, limit, equal):
    """(bit, is it a stuffed one)"""
    out, group = [], ""
    for b in bits:
        same = group == "" or group[-1] == str(b)
        group = (group if same else "") + str(b) if equal else group + "1" if b else ""
        out.append((b, False))
        if limit and len(group) == limit:
            extra = 1 - b if equal else 0
            out.append((extra, True))
            group = str(extra) if equal else ""
    return out


def wire(bits, period, code, highs, level=1):
    """The level changes of the bits, as (time from the start of the first bit, level)."""
    changes = []
    for i, b in enumerate(bits):
        if code == 1:
            level = level if b else 1 - level
            changes.append((i * period, level))
        elif code == 2:
            changes += [(i * period, 1 - b), (i * period + period // 2, b)]
        elif code == 3:
            changes += [(i * period, 1), (i * period + highs[b], 0)]
        else:
            changes.append((i * period, b))
    return changes


def edges(changes, start, level=1):
    out = []
    for t, v in changes:
        if v != level:
            out.append((start + t, v))
            level = v
    return out


class Line:
    def __init__(self, seed, shortest=2600):
        r = self.random = random.Random(seed)
        self.code = r.randrange(4)
        self.period = r.randrange(shortest, 24000)
        self.highs = r.randrange(700, self.period // 2 - 100), r.randrange(self.period // 2 + 100, self.period - 600)
        self.limit, self.equal = r.choice([0, *range(2, 16)]), r.randrange(2)
        words = [(r.choice([0, -1, r.getrandbits(32)]) & 0xFFFFFFFF, r.randrange(1, 33), r.randrange(2)) for _ in range(4)]
        if self.limit and r.random() < 0.5:                       # one that ends exactly with a stuffed bit
            words[0] = r.choice([0, 0xFFFFFFFF]), self.limit, 0
        self.words = [(w & (1 << n) - 1, n, msb) for w, n, msb in words]
        self.source = f"""
        cfg  period, {self.period}
        cfg  code, {self.code}
        cfg  high0, {self.highs[0]}
        cfg  high1, {self.highs[1]}
        cfg  stuff, {self.limit | self.equal << 4}
        cfg  data, 0
        cfg  timed, {r.choice([0, 7])}
        li   r0, 0
        sync 100clk
        gett r1
        push r1
"""

    def order(self, count):
        return [w >> (n - 1 - i if msb else i) & 1 for w, n, msb in self.words[:count] for i in range(n)]

    def stream(self, count=4):
        return stuffed(self.order(count), self.limit, self.equal)

    def steps(self, op, words, get=True, then=""):
        lines = ""
        for w, n, msb in words:
            lines += f" recv{'m' * msb} {n}\n" if op == "recv" else f" liw r2, {w}\n {op}{'m' * msb} r2, {n}\n{then}\n"
            lines += " get r3\n push r3\n" if get else ""
        return lines


def start(world):
    while not world.to_host:
        world.run(1e-6)
    return world.to_host.popleft()[1]


def finish(world):
    got = []
    while any(t.running for t in world.threads):
        world.run(20e-6)
        got += [w for _, w in world.to_host]
        world.to_host.clear()
    assert not world.threads[0].flags
    return got


@pytest.mark.parametrize("seed", range(150))
def test_sent_and_heard_back(seed):
    line = Line(seed)
    world = World(assemble(line.source + line.steps("send", line.words, get=False) + HALT))
    at = start(world)
    finish(world)
    world.run(1e-3)
    assert [e for e in world.wave[0] if e[0] >= at] == edges(wire([b for b, _ in line.stream()], line.period, line.code, line.highs), at)
    world = World(assemble(line.source + line.steps("both", line.words, then="adv 60clk") + HALT))
    assert finish(world)[1:] == [w for w, _, _ in line.words]


@pytest.mark.parametrize("seed", range(150))
def test_received(seed):
    """From outside, and the first word from the chip itself: the other side goes on where the chip stopped."""
    line = Line(seed, shortest=15000)             # room for `get` and `push` between two words that follow without a gap
    own = line.random.randrange(2)
    world = World(assemble(line.source + line.steps("both", line.words[:own], then="pin 1, 1") + line.steps("recv", line.words[own:]) + HALT))
    world.mode[0] = "od"
    at = start(world)
    bits = [b for b, _ in line.stream()]
    begun = len(line.stream(1)) if own else 0
    for t, v in wire(bits, line.period, line.code, line.highs):
        if t >= begun * line.period:
            world.drive(0, v, at + t)
    assert finish(world) == [w for w, _, _ in line.words]


def test_the_second_description():
    """Against examples from the standards: CAN after five equal bits, USB after six ones."""
    assert [b for b, _ in stuffed([0] * 5 + [1] * 5, 5, True)] == [0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 1]
    assert [b for b, _ in stuffed([1] * 7 + [0], 6, False)] == [1] * 6 + [0, 1, 0]
    assert wire([1, 0], 10, 2, None) == [(0, 0), (5, 1), (10, 1), (15, 0)]          # IEEE 802.3: a 1 rises in the middle
