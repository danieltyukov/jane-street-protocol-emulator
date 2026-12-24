# SPDX-License-Identifier: Apache-2.0
"""Reference model of docs/isa.md, and the simulator protocols are developed on.

Time is in 1/256 clock throughout. Pins are ideal: an edge is at the pin exactly when the program asked for it.
Outside devices attach with World.watch() and drive pins with World.drive().
"""
import heapq
from collections import deque

from . import isa
from .isa import M32, UNITS, before, signed

LEAD = 8 * UNITS       # an action must be queued this long before its time
SEEN = 6 * UNITS       # an input edge can be used by a program this long after it happened
EVENTS = 8             # actions a thread can have waiting
EDGES = 8              # edges a thread can have waiting


class Thread:
    def __init__(self, tid):
        self.id, self.pc, self.r, self.T = tid, 0, [0] * 8, 0
        self.past = True          # T lies behind the present; stays set until T is written
        self.cfg = [0] * 32
        self.running = False
        self.flags = set()
        self.late_time = None
        self.queue = deque()      # times of actions not yet at the pins
        self.edges = deque()      # (time, level)
        self.samples = []         # sample times still to be taken
        self.rx, self.rx_n, self.rx_ready = 0, 0, 0
        self.level, self.run, self.last = 1, 0, 1     # line coding state
        self.rx_run, self.rx_last = 0, 1
        self.event = False
        self.retired = 0

    @property
    def T(self):
        return self._T

    @T.setter
    def T(self, value):
        self._T, self.past = value & M32, False


class World:
    def __init__(self, program, clock=None):
        self.imem = list(program.words) + [0] * (isa.IMEM_WORDS - len(program.words))
        self.dmem = [0] * isa.DMEM_WORDS
        self.clock = clock or program.clock
        self.now, self._heap, self._seq = 0, [], 0
        self.threads = [Thread(i) for i in range(4)]
        self.to_host, self.from_host = deque(), deque()
        self.mode = ["pp"] * 8                         # pp, od or in
        self.out = [1] * 8                             # what the chip drives
        self.ext = [None] * 8                          # what an outside device drives: 0, 1 or None
        self.pull = [1] * 8
        self.wave = [[(0, 1)] for _ in range(8)]       # every level change of every pin
        self.actions = []                              # (time, thread, mask, value)
        self.watchers = []
        for tid, pc in program.entry.items():
            t = self.threads[tid]
            t.pc, t.running = pc, True
            self.at(tid * UNITS, self._step, t)

    # -- time
    def units(self, seconds):
        return int(round(seconds * self.clock * UNITS))

    def at(self, time, fn, *args):
        self._seq += 1
        heapq.heappush(self._heap, (time, self._seq, fn, args))

    def run(self, seconds=None, until=None):
        end = self.now + self.units(seconds) if seconds is not None else None
        while self._heap and not (until and until()):
            if end is not None and self._heap[0][0] > end:
                self.now = end
                return
            self.now, _, fn, args = heapq.heappop(self._heap)
            fn(*args)

    # -- pins
    def level(self, pin, time=None):
        w = self.wave[pin]
        if time is None:
            return w[-1][1]
        for t, v in reversed(w):
            if t <= time:
                return v
        return w[0][1]

    def watch(self, fn):
        """fn(world, time, pin, level) is called on every level change."""
        self.watchers.append(fn)

    def drive(self, pin, value, time=None):
        """An outside device drives a pin (0, 1) or lets go of it (None)."""
        self.at(self.now if time is None else time, self._drive, pin, value)

    def _drive(self, pin, value):
        self.ext[pin] = value
        self._settle(pin)

    def _settle(self, pin):
        ours = {"pp": self.out[pin], "od": None if self.out[pin] else 0, "in": None}[self.mode[pin]]
        both = [x for x in (ours, self.ext[pin]) if x is not None]
        new = min(both) if both else self.pull[pin]
        if new != self.wave[pin][-1][1]:
            self.wave[pin].append((self.now, new))
            for t in self.threads:
                if t.running and t.cfg[3] & 15 == 8 | pin:
                    if len(t.edges) >= EDGES:
                        t.flags.add("lost")
                    else:
                        t.edges.append((self.now, new))
            for fn in self.watchers:
                fn(self, self.now, pin, new)

    # -- actions
    def _entry(self, t, base, acts):
        """One queue entry holds up to two actions, and is free again after the last."""
        for i, (off, mask, value) in enumerate(acts):
            self._act(t, mask, value, base + off & M32, last=i == len(acts) - 1)

    def _act(self, t, mask, value, time32, last=True):
        """Queue a pin action. Times are 32 bits on the chip and unbounded here."""
        time = self.now + signed(time32 - self.now)
        if time < self.now + LEAD:
            t.flags.add("late")
            if t.late_time is None:
                t.late_time = time32
            time = self.now + LEAD
        if last:
            t.queue.append(time)
        self.at(time, self._apply, t, mask, value, last)

    def _apply(self, t, mask, value, last):
        if last:
            t.queue.popleft()
        self.actions.append((self.now, t.id, mask, value & mask))
        for p in range(8):
            if mask >> p & 1:
                self.out[p] = value >> p & 1
        for p in range(8):
            if mask >> p & 1:
                self._settle(p)

    # -- bit engine
    def _crc(self, t, bit, source):
        width, feed = t.cfg[10] & 63, t.cfg[10] >> 6 & 3
        if width and feed == source:
            top = t.cfg[9] >> (width - 1) & 1
            t.cfg[9] = (t.cfg[9] << 1 ^ (t.cfg[8] if top ^ bit else 0)) & ((1 << width) - 1)

    def _send_bit(self, t, bit):
        """One bit period on the line. Returns the actions as (offset, mask, value)."""
        period, data, clk, code = t.cfg[0], t.cfg[1], t.cfg[2], t.cfg[4] & 7
        dm = 1 << (data & 7)
        cm = 1 << (data >> 4 & 7) if data >> 7 & 1 else 0
        line = lambda v: dm if v else cm
        a = []
        if code == 0:
            t.level = bit
            a.append([0, dm | cm, line(bit)])
        elif code == 1:
            t.level ^= 1 - bit
            a.append([0, dm | cm, line(t.level)])
        elif code == 2:
            a += [[0, dm | cm, line(1 - bit)], [period // 2, dm | cm, line(bit)]]
        elif code == 3:
            a += [[0, dm | cm, line(1)], [t.cfg[6] if bit else t.cfg[5], dm | cm, line(0)]]
        if clk >> 3 & 1:
            km, idle, phase = 1 << (clk & 7), clk >> 4 & 1, clk >> 5 & 1
            first, second = (1 - idle, idle) if phase else (idle, 1 - idle)
            a[0][1] |= km
            a[0][2] |= km if first else 0
            if len(a) == 1:
                a.append([period // 2, 0, 0])
            a[1][1] |= km
            a[1][2] |= km if second else 0
        return a

    def _sample_offset(self, t):
        code, period = t.cfg[4] & 7, t.cfg[0]
        return {2: period * 3 // 4, 3: (t.cfg[5] + t.cfg[6]) // 2}.get(code, period // 2)

    def _order(self, t, word, n):
        msb = t.cfg[4] >> 4 & 1
        return [word >> (n - 1 - i if msb else i) & 1 for i in range(n)]

    def _engine(self, t, word, n, tx, rx):
        """Generator: one step per thread slot, one line bit per step."""
        period, stuff, same = t.cfg[0], t.cfg[7] & 15, t.cfg[7] >> 4 & 1
        if rx:
            yield from self._until(t, lambda: not t.samples)
            t.rx, t.rx_n, t.rx_ready = 0, 0, n
        bits, i, clocked = self._order(t, word, n) if tx else None, 0, t.cfg[2] >> 3 & 1
        while i < n:
            extra = False
            if tx:
                if stuff and t.run >= stuff:
                    bit, extra = (1 - t.last if same else 0), True
                else:
                    bit = bits[i]
                    self._crc(t, bit, 1)
                t.run = (t.run + 1 if bit == t.last else 1) if same else (t.run + 1 if bit else 0)
                t.last = bit
                entries = [self._send_bit(t, bit)]
                if clocked and t.cfg[2] >> 5 & 1 == 0 and i == n - 1:      # park the clock after the last bit
                    km = 1 << (t.cfg[2] & 7)
                    entries.append([[period, km, km if t.cfg[2] >> 4 & 1 else 0]])
                yield from self._until(t, lambda: len(t.queue) + len(entries) <= EVENTS)
                for acts in entries:
                    self._entry(t, t.T, acts)
            if rx:
                when = self.now + signed(t.T + self._sample_offset(t) - self.now)
                t.samples.append(when)
                self.at(max(when + SEEN, self.now), self._sample, t, when)
            t.T = t.T + period & M32
            i += not extra
            yield
        if tx and stuff and t.run >= stuff:                                 # a stuffed bit owed after the last one
            bit = 1 - t.last if same else 0
            t.run, t.last = 1 if same else 0, bit
            yield from self._until(t, lambda: len(t.queue) < EVENTS)
            self._entry(t, t.T, self._send_bit(t, bit))
            t.T = t.T + period & M32
            yield

    def _sample(self, t, when):
        t.samples.remove(when)
        pin = t.cfg[3] >> 4 & 7
        v = self.level(pin, when if pin == t.cfg[3] & 7 else (when + UNITS // 2) // UNITS * UNITS)
        if t.cfg[4] & 7 == 1:
            v, t.rx_level = int(v == getattr(t, "rx_level", 1)), v
        n, i = t.rx_ready, t.rx_n
        t.rx |= v << (n - 1 - i if t.cfg[4] >> 4 & 1 else i)
        t.rx_n += 1
        self._crc(t, v, 2)

    # -- instructions
    def _until(self, t, ready):
        while not ready():
            yield

    def _step(self, t):
        """One slot of a thread. An instruction that has to wait is a generator resumed at each slot."""
        if not t.running:
            return
        if not before(self.now & M32, t.T):
            t.past = True
        while t.edges and before(t.edges[0][0] & M32, t.T - isa.EARLY & M32):
            t.edges.popleft()
        g = getattr(t, "busy", None)
        if g is None:
            g = t.busy = self._execute(t)
        try:
            next(g)
        except StopIteration:
            t.busy = None
            t.retired += 1
        self.at(self.now + 4 * UNITS, self._step, t)

    def _execute(self, t):
        op, rd, ra, rb, imm = isa.fields(self.imem[t.pc])
        name, r, pc = isa.OPNAME.get(op), t.r, t.pc
        word, a, nxt = self.imem[pc], r[ra], pc + 1 & 1023
        if name == "alu":
            r[rd] = isa.alu(imm & 7, a, r[rb])
        elif name == "alui":
            r[rd] = isa.alu(rb, a, signed(imm, 18) & M32)
        elif name == "li":
            r[rd] = signed(word, 24) & M32
        elif name == "lih":
            r[rd] = r[rd] & 0xFFFFFF | (word & 0xFF) << 24
        elif name == "br":
            b = signed(rb << 7 | imm >> 11, 10) & M32 if imm >> 10 & 1 else r[rb]
            if rd < 6 and isa.taken(rd, a, b):
                nxt = imm & 1023
        elif name == "jal":
            r[rd], nxt = nxt, imm & 1023
        elif name == "jr":
            nxt = a & 1023
        elif name == "ld":
            at = a + imm & 0x1FF
            r[rd] = t.cfg[9] if at == isa.CRC_ADDRESS else self.dmem[at & 255]
        elif name == "st":
            self.dmem[a + imm & 255] = r[rb]
        elif name == "adv":
            t.T = t.T + (word & 0x7FFFFFF) & M32
        elif name == "advr":
            t.T = t.T + a & M32
        elif name == "sync":
            lead = self.now + imm & M32
            if t.past or before(t.T, lead):
                t.T = lead
        elif name == "time":
            if imm & 3 == 2:
                t.T = a
            else:
                r[rd] = self.now & M32 if imm & 3 else t.T
        elif name == "wait":
            yield from self._until(t, lambda: not before(self.now & M32, t.T + signed(imm, 18) & M32))
        elif name in ("pin", "pinr"):
            yield from self._until(t, lambda: len(t.queue) < EVENTS)
            self._act(t, imm >> 8 & 255, imm & 255 if name == "pin" else a, t.T)
        elif name == "edge":
            nxt = yield from self._edge(t, rd, imm >> 10 & 3, t.T + a & M32, nxt, imm & 1023)
        elif name == "input":
            yield from self._until(t, lambda: not before(self.now - SEEN & M32, t.T))
            when = self.now + signed(t.T - self.now)
            r[rd] = sum(self.level(p, when) << p for p in range(8))
        elif name in ("cfg", "cfgi"):
            i, v = (imm & 31, a) if name == "cfg" else (word >> 22 & 31, word & 0x3FFFFF)
            t.cfg[i] = v
            if i == 3:
                t.edges.clear()
        elif name in ("send", "both", "recv"):
            t.pc = pc
            yield from self._engine(t, a, imm & 63, name != "recv", name != "send")
        elif name == "get":
            yield from self._until(t, lambda: t.rx_n >= t.rx_ready)
            r[rd] = t.rx
        elif name == "push":
            yield from self._until(t, lambda: len(self.to_host) < 4)
            self.to_host.append(a)
        elif name == "pop":
            yield from self._until(t, lambda: self.from_host)
            r[rd] = self.from_host.popleft()
        elif name == "signal":
            for o in self.threads:
                o.event |= bool(imm >> o.id & 1)
        elif name == "wfs":
            yield from self._until(t, lambda: t.event)
            t.event = False
        else:
            t.running = False
            if name != "halt":
                t.flags.add("fault")
            return
        t.pc = nxt

    def _edge(self, t, rd, kind, limit, nxt, target):
        while True:
            while t.edges and t.edges[0][0] + SEEN <= self.now:
                when, level = t.edges[0]
                if before(when & M32, t.T - isa.EARLY & M32):
                    t.edges.popleft()
                    continue
                if not before(when & M32, limit):
                    break
                t.edges.popleft()
                if kind & (1 if level else 2):
                    t.T = t.r[rd] = when & M32
                    return nxt
            if not before(self.now - SEEN & M32, limit):
                return target
            yield
