# SPDX-License-Identifier: Apache-2.0
"""Host side of the chip: loads programs, starts threads, moves words and calibrates the delay lines.

Everything goes through one coroutine, frame(bits, count), which sends `count` bits to the chip's SPI port, first bit
first, and returns the bits that came back. It is a simulated SPI port in test/, JTAG on the FPGA, and a real SPI port
on the demo board. Where frame() never waits, sync() runs a method like an ordinary function.
"""
import itertools

from .asm import assemble
from .isa import CFG

IMEM, DMEM, REGS = 0x000, 0x400, 0x800
ID, RUN, FLAGS, FIFO, CAL, LOOP, ENTRY, MAIL, PIN, LATE, NOW = (REGS + x for x in (
    0x00, 0x01, 0x02, 0x04, 0x05, 0x06, 0x08, 0x0C, 0x10, 0x18, 0x1C))
IDENTITY = 0x564E5231
MODE = {"in": 0, "pp": 1, "od": 2, "tri": 3}


def sync(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    raise RuntimeError("the transport waited")


class Status:
    """What the chip says during every header."""

    def __init__(self, bits):
        if bits & 7 != 5:
            raise RuntimeError(f"no chip: the status word is {bits:04x}")
        self.mailbox_busy, self.fault, self.flag = bits >> 14 & 1, bits >> 13 & 1, bits >> 12 & 1
        self.running, self.words, self.thread = bits >> 8 & 15, bits >> 5 & 7, bits >> 3 & 3


class Host:
    def __init__(self, frame):
        self.frame = frame
        self.received = [[] for _ in range(4)]          # words from each thread

    async def write(self, address, *words):
        bits = 0x8000 | address
        for w in words:
            bits = bits << 32 | w & 0xFFFFFFFF
        await self.frame(bits, 16 + 32 * len(words))     # may go too fast for the answer to be right

    async def _read(self, address, count):
        n = 24 + 32 * count
        got = await self.frame(address << (n - 16), n)
        return Status(got >> n - 16), [got >> 32 * (count - 1 - i) & 0xFFFFFFFF for i in range(count)]

    async def read(self, address, count=1):
        _, words = await self._read(address, count)
        return words if count > 1 else words[0]

    async def status(self):
        return Status(await self.frame(REGS, 16))

    # -- set-up
    async def check(self):
        got = await self.read(ID)
        if got != IDENTITY:
            raise RuntimeError(f"no chip: identity is {got:08x}")

    async def load(self, program):
        """Stops all threads and loads a program, which then finds registers and settings as they are after a reset. The
        levels of the pins and what data memory holds stay as they are."""
        await self.write(RUN, 0xF0)                         # program memory can only be reached while a thread is stopped
        await self.write(IMEM, *CLEAN.words)
        await self.write(ENTRY, CLEAN.entry[0])
        for t in (1, 2, 3):
            await self.write(ENTRY + t, CLEAN.entry[1])
        await self.write(MAIL, 0)                           # takes the place of a word that nobody fetched
        await self.write(RUN, 0x0F)
        while (await self.status()).running:
            pass
        await self.write(IMEM, *program.words)
        for address in sorted(program.data):
            if address - 1 not in program.data:
                run = itertools.takewhile(lambda a: a in program.data, itertools.count(address))
                await self.write(DMEM + address, *(program.data[a] for a in run))
        for t, pc in program.entry.items():
            await self.write(ENTRY + t, pc)

    async def pin(self, number, mode="pp", skew=0):
        """skew: 1/256 clock, from -1024 to 1023."""
        await self.write(PIN + number, (skew & 0x7FF) << 8 | MODE[mode])

    async def start(self, *threads):
        await self.write(RUN, sum(1 << t for t in threads))

    async def stop(self, *threads):
        await self.write(RUN, sum(16 << t for t in threads))

    # -- words
    async def poll(self):
        """Fetches the words waiting in the chip and returns its status."""
        s = await self.status()
        while s.words:
            s, (word,) = await self._read(FIFO, 1)
            self.received[s.thread].append(word)
            s.words -= 1
        return s

    async def send(self, thread, word):
        """One word can be on its way at a time."""
        while (await self.poll()).mailbox_busy:
            pass
        await self.write(MAIL + thread, word)

    # -- flags
    async def flags(self):
        f = await self.read(FLAGS)
        run = await self.read(RUN)
        return dict(late=f & 15, blur=f >> 4 & 15, lost=f >> 8 & 15, close=f >> 12 & 255, fault=run >> 4 & 15,
                    running=run & 15, first_late=(f >> 20 & 3, await self.read(LATE)) if f & 15 else None)

    async def clear(self):
        await self.write(FLAGS, 0xFFFFF)

    # -- calibration
    async def calibrate(self, pin=0):
        """Measures both kinds of delay step against the clock, inside the chip, and writes the result to it.

        A thread places 128 edges over one clock on one pin and times each with an input line that is set to report
        raw steps. While the pins are still inputs, as after reset, none of this can be seen outside.

        `short` in the result is usually 0. A fast chip with an uneven clock can have delay lines that end before the longer half
        of the clock does. Edges in that last part, `short` clocks long, leave when the line ends, so up to `short` too early."""
        await self.load(assemble(SWEEP.replace("PIN", str(pin))))
        await self.write(CAL, 128 << 18 | 256 << 8 | 252)   # 4 units per input step; tap = fraction * 252 / 512
        await self.write(LOOP, 8 | pin)
        self.received[0].clear()
        await self.start(0)
        while (await self.poll()).running:
            pass
        await self.poll()
        await self.write(LOOP, 0)
        sweep = self.received[0][:]
        self.received[0].clear()
        if len(sweep) != 128:
            raise RuntimeError(f"calibration saw {len(sweep)} of 128 edges")
        result = fit(sweep)
        await self.write(CAL, result["high"] << 18 | result["step_len"] << 8 | result["half_steps"])
        await self.clear()
        return result


CLEAN = assemble(".thread 0\n pop r0\n .thread 1\n" + "".join(f" cfg {x}, 0\n" for x in CFG)
                 + "".join(f" li r{i}, 0\n" for i in range(8)) + " halt")
SWEEP = """
.thread 0
        cfg  timed, 8 | PIN
        li   r7, 40clk
        li   r1, 0               ; fraction of a clock to place the edge at
        li   r2, 0               ; level after the edge
        sync 32clk
        pin  1 << PIN, 1 << PIN  ; whatever the pin was left at, the first edge goes down
        wait 32clk
next:   sync 100clk
        gett r5
        and  r5, r5, -256        ; T on a whole clock
        sett r5
        adv  r1
        pin  1 << PIN, r2
        edge r4, either, r7, lost
        sub  r4, r4, r5
        shl  r4, r4, 8
        or   r4, r4, r1
        push r4
        xor  r2, r2, 1 << PIN
        add  r1, r1, 2
        blt  r1, 256, next
lost:   cfg  timed, 0            ; or the edges of what runs next fill a queue that nobody reads
        halt
"""


def fit(sweep):
    """From the words of SWEEP to the calibration settings.

    An edge leaves `half` half-clocks and `tap` output steps after a clock edge and is caught `clocks` clocks later,
    when it has gone `steps` input steps down the line. The time in between is the same for every edge, so
        steps = a * clocks - b * half - c * tap + d
    with a the input steps in a clock, b those in the high half of the clock, and c the ratio of the two steps."""
    rows = []
    for w in sweep:
        fraction, seen = w & 0xFF, (w >> 8 ^ 0x800000) - 0x800000
        ago = -seen & 0xFF
        rows.append(((seen + ago >> 8, -(fraction >> 7), -((fraction & 127) * 252 + 256 >> 9), 1), ago / 4))
    n = range(4)
    m = [[sum(x[i] * x[j] for x, _ in rows) for j in n] + [sum(x[i] * y for x, y in rows)] for i in n]
    for i in n:
        if abs(m[i][i]) < 1e-9:
            raise RuntimeError("calibration: the sweep does not span a clock")
        for k in n:
            if k != i:
                f = m[k][i] / m[i][i]
                m[k] = [p - f * q for p, q in zip(m[k], m[i])]
    a, b, c, d = (m[i][4] / m[i][i] for i in n)
    worst = max(abs(y - sum(p * q for p, q in zip(x, (a, b, c, d)))) for x, y in rows)
    return dict(step_len=round(64 * 256 / a), half_steps=min(255, round(2 * a / c)),
                high=max(1, min(255, round(256 * b / a))), steps_per_clock=a,
                out_steps_per_clock=a / c, duty=b / a, short=max(0.0, max(b / a, 1 - b / a) - 63 * c / a), worst=worst)
