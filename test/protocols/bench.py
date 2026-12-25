# SPDX-License-Identifier: Apache-2.0
"""One interface to the reference model and to the simulated chip, so that every protocol is judged on both.

A bench offers what the device models need (wave, level, watch, drive, units, in 1/256 clock) and what a host does
(send words to a thread, look at the words that came back). The chip's version is test/chip.py.
"""
import pathlib
import re
import sys

ROOT = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "programs").is_dir())
sys.path.insert(0, str(ROOT / "tools"))
from vernier.asm import assemble  # noqa: E402
from vernier.model import World  # noqa: E402


def source(name, clock=60, **settings):
    """An example program for a chip clock in MHz, with other values for some of its .equ settings."""
    path = ROOT / "programs" / f"{name}.s"
    return re.sub(r"(?m)^\.clock .*$", f".clock {clock}MHz", path.read_text() if path.exists() else name), settings


def program(name, clock=60, **settings):
    text, settings = source(name, clock, **settings)
    return assemble(text, settings=settings)


class ModelBench(World):
    grid = 0.0                       # how far an edge may be from where it was asked for, in seconds
    reading = 0.0                    # how far apart two edges of an input may seem, against the truth, in seconds
    latency = 0.0                    # what a word costs the host, in seconds

    def __init__(self, prog, modes=None, skew=None, calibrate=False, low=()):
        """low: the pins that are pulled down instead of up."""
        super().__init__(prog)
        for pin, mode in (modes or {}).items():
            self.mode[pin] = mode
        for pin, s in (skew or {}).items():
            self.skew[pin] = s
        for pin in low:
            self.set_pull(pin, 0)
        self.words = [[] for _ in range(4)]

    skipped = 0                                    # the model waits out every pause

    @classmethod
    async def open(cls, prog, **kw):
        return cls(prog, **kw)

    def send(self, words, thread=0):
        self.mail[thread].extend(words)

    async def set_skew(self, pin, skew):
        self.skew[pin] = skew

    async def store(self, words, address=0):
        """The host fills data memory."""
        self.dmem[address:address + len(words)] = words

    def _collect(self):
        while self.to_host:
            thread, word = self.to_host.popleft()
            self.words[thread].append(word)

    async def play(self, seconds, until=None):
        def done():
            self._collect()
            return bool(until and until())
        self.run(seconds, until=done)
        self._collect()

    async def pause(self, seconds):
        await self.play(seconds)

    async def again(self, thread, prog):
        """The host loads another program and starts a thread that has halted."""
        self.imem[:len(prog.words)] = prog.words
        self.start(thread, prog.entry[thread], self.cycle + 1)

    async def flags(self, thread=0):
        return self.threads[thread].flags | ({"close"} if any(self.slips) else set())
