# SPDX-License-Identifier: Apache-2.0
"""Reference model of docs/isa.md, and the simulator protocols are developed on.

The model keeps the chip's schedule to the clock: a thread steps when clock % 4 is its number, and queues fill and
drain when the hardware's do. Pins are ideal: an edge is at the pin exactly when it was asked for. Time is in
1/256 clock. Outside devices attach with World.watch() and drive pins with World.drive().
"""
import heapq
from collections import deque
from functools import partial

from . import isa
from .isa import M32, UNITS, before, signed

LEAD = 10        # clocks an action must be queued ahead of its time
SEEN = 5         # clocks from an input edge, rounded up to a clock, until a program can use it
AHEAD = 9        # clocks before its time an action leaves the thread's queue
PLACE = 3        # clocks from a pin's queue to the edge
ACTIONS = 3      # entries in a thread's queue
DEPTH = 4        # entries in every other queue
MUTE = 7         # clocks after `cfg timed` in which edges are ignored

# Order of what happens in one clock. Everything before STEP is what the slot of this clock can see.
PINS, TIMER, SAMPLE, PULL, HOST, TICK, STEP, LOAD = range(8)


def ceil_clock(t):
    return -(-t // UNITS)


class Thread:
    def __init__(self, tid):
        self.id, self.pc, self.r, self.T = tid, 0, [0] * 8, 0
        self.past = self.was_past = True          # T lies behind the present; stays set until T is written
        self.cfg = [0] * 32
        self.running, self.event, self.flags, self.late_time = False, False, set(), None
        self.slots, self.waits = 1, None          # instruction slots until the next step; since when it waits for a word
        self.actions, self.second = deque(), False       # entries (time, mask, value, two, bit); first half is out
        self.edges = deque()                             # (time, level)
        self.n, self.run, self.last, self.level = 0, 0, 1, 1                      # sending
        self.next, self.todo, self.got, self.data, self.moves = 0, 0, 0, 0, False    # sampling
        self.rx_run, self.rx_last, self.rx_line, self.plan = 0, 1, 1, 0
        self.muted, self.popped, self.started, self.halted = -1, -1, -1, -1        # clocks
        self.msb, self.was_full = 0, -1
        self.sent_on = False                             # the stuffed bit after the last `both` has been sent
        self.seen_edge = (-1, 0, 1)                      # last edge of its timer: (clock, time, level)
        self.was = (-1, 0, 0)                            # sampler before the latest change: (clock, next, todo)

    @property
    def T(self):
        return self._T

    @T.setter
    def T(self, value):
        self._T, self.past = value & M32, False

    def sampler(self, clock, next=None, todo=None):
        """Changes the sampler as of this clock, keeping what it was in the clock before."""
        if self.was[0] != clock:
            self.was = (clock, self.next, self.todo)
        self.next = self.next if next is None else next & M32
        self.todo = self.todo if todo is None else todo

    def stale(self):
        return bool(self.edges) and before(self.edges[0][0], self.T - isa.EARLY & M32)


class Mailbox(deque):
    """The words for one thread. A thread that waits for one takes no steps until it is there."""

    def __init__(self, arrived):
        super().__init__()
        self.arrived = arrived

    def append(self, word):
        super().append(word)
        self.arrived()

    def extend(self, words):
        super().extend(words)
        self.arrived()


class World:
    def __init__(self, program, clock=None, replay=None, start=-4):
        """replay: input side recorded from the hardware, as {"edges": [(clock, thread, time, level)],
        "pins": [(clock, levels)], "mail": [(clock, thread, word)], "taken": [clock]}, clocks being those at which a
        program can first use them, or notice that the host took a word.
        start: the clock in which the host's start pulse is active."""
        self.imem = list(program.words) + [0] * (isa.IMEM_WORDS - len(program.words))
        self.dmem = [program.data.get(i, 0) for i in range(isa.DMEM_WORDS)]
        self.clock = clock or program.clock
        self.now, self._heap, self._seq = 0, [], 0
        self.far = 1 << 29                             # a waiting thread's T is at most twice this behind
        self.threads = [Thread(i) for i in range(4)]
        self.mail = [Mailbox(partial(self._arrived, t)) for t in self.threads]
        self.from_host, self.to_host = self.mail[0], deque()
        self.taken = []                                # words a replayed host took
        self.mode = ["pp"] * 8                         # pp, od, in, or tri: driven while pin ^ 1 is high
        self.skew = [0] * 8
        self.out = [1] * 8                             # what the chip drives
        self.ext = [None] * 8                          # what an outside device drives: 0, 1 or None
        self.pull = [1] * 8
        self.wave = [[(0, 1)] for _ in range(8)]       # every level change of every pin
        self.pin_queue = [deque() for _ in range(8)]   # (clock to leave, fraction, value)
        self.sent = [1] * 8                            # the last level that left each queue
        self.slips = [[] for _ in range(8)]            # clocks in which an edge left later than asked
        self.watchers = []
        self.trace = None                              # list of finished instructions, if set to []
        self._next_tick = None
        self.replay = replay
        if replay:
            for clock_, tid, when, level in replay["edges"]:
                self.at(clock_ * UNITS, self._timer, self.threads[tid], when, level, phase=TIMER)
            for clock_, tid, word in replay.get("mail", ()):
                self.at(clock_ * UNITS, self._post, tid, word, phase=TIMER)
            for clock_ in replay.get("taken", ()):
                self.at(clock_ * UNITS, lambda: self.taken.append(self.to_host.popleft() if self.to_host else None), phase=TIMER)
        for tid, pc in program.entry.items():
            self._start(self.threads[tid], pc, start)

    # -- the host starts and stops threads
    def start(self, tid, pc, clock):
        """The host's start pulse is active in this clock. The thread keeps its registers, its settings and T, and
        everything it had queued or half done is gone."""
        self.at((clock + 1) * UNITS, self._start, self.threads[tid], pc, clock, phase=HOST)

    def stop(self, tid, clock):
        """The host's stop pulse is active in this clock. What the thread has queued still happens."""
        self.at((clock + 1) * UNITS, lambda: setattr(self.threads[tid], "running", False), phase=HOST)

    def _start(self, t, pc, clock):
        self._heap = [e for e in self._heap if not (e[3] in (self._step, self._pull) and e[4][0] is t)]
        heapq.heapify(self._heap)
        t.pc, t.running, t.past, t.event, t.waits, t.slots = pc, True, True, False, None, 1
        t.flags.discard("fault")
        t.n, t.run, t.last, t.level = 0, 0, 1, 1
        t.actions.clear()
        t.edges.clear()
        t.second, t.todo, t.plan = False, 0, t.plan + 1
        t.rx_run, t.rx_last, t.rx_line = 0, 1, 1
        fetch = clock + 1 + (t.id - clock) % 4                # the first fetch slot after the pulse
        self.at((fetch + 3) * UNITS, self._step, t, phase=STEP)

    def _post(self, tid, word):
        """The chip has one mailbox: a new word replaces one that nobody took."""
        for m in self.mail:
            m.clear()
        self.mail[tid].append(word)

    # -- time
    def units(self, seconds):
        return int(round(seconds * self.clock * UNITS))

    @property
    def cycle(self):
        return self.now // UNITS

    def at(self, time, fn, *args, phase=PINS):
        self._seq += 1
        heapq.heappush(self._heap, (time, phase, self._seq, fn, args))

    def run(self, seconds=None, until=None):
        end = self.now + self.units(seconds) if seconds is not None else None
        while not (until and until()):
            if not self._heap or end is not None and self._heap[0][0] > end:
                self.now = self.now if end is None else end
                return
            self.now, _, _, fn, args = heapq.heappop(self._heap)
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

    def _pins_at(self, clock):
        """All pins as sampled by the given clock edge."""
        if self.replay:
            v = 255
            for c, levels in self.replay["pins"]:
                if c - SEEN > clock:
                    break
                v = levels
            return v
        return sum(self.level(p, clock * UNITS) << p for p in range(8))

    def watch(self, fn):
        """fn(world, time, pin, level) is called on every level change."""
        self.watchers.append(fn)

    def later(self, time, fn):
        """Calls fn(time) at that time."""
        self.at(time, fn, time)

    def drive(self, pin, value, time=None):
        """An outside device drives a pin (0, 1) or lets go of it (None)."""
        self.at(self.now if time is None else time, self._drive, pin, value)

    def set_pull(self, pin, level):
        """Where the pin goes when nobody drives it."""
        self.pull[pin] = level
        self._settle(pin)

    def _drive(self, pin, value):
        self.ext[pin] = value
        self._settle(pin)

    def _settle(self, pin):
        ours = {"pp": self.out[pin], "od": None if self.out[pin] else 0, "in": None,
                "tri": self.out[pin] if self.out[pin ^ 1] else None}[self.mode[pin]]
        both = [x for x in (ours, self.ext[pin]) if x is not None]
        new = min(both) if both else self.pull[pin]
        if new == self.wave[pin][-1][1]:
            return
        self.wave[pin].append((self.now, new))
        if not self.replay:
            for t in self.threads:
                if t.cfg[3] & 7 == pin:
                    self._see(t, pin, self.now, new)
        for fn in self.watchers:
            fn(self, self.now, pin, new)

    def _see(self, t, pin, when, level):
        self.at((ceil_clock(when) + SEEN) * UNITS, self._timer, t, when & M32, level, pin, phase=TIMER)

    # -- actions: thread queue, then pin queues, then the edge
    def _wake(self, clock):
        if self._next_tick is None or clock < self._next_tick:
            self._next_tick = clock
            self.at(clock * UNITS, self._tick, phase=TICK)

    def _depth(self, t):
        """Entries in the thread's queue at the start of this clock."""
        return len(t.actions) + (t.popped == self.cycle)

    def _head(self, t):
        """Time, mask and value of the action a thread has to deliver next."""
        time, mask, value, two, bit = t.actions[0]
        if not t.second:
            return time, mask, value
        data, sck, code = t.cfg[1], t.cfg[2], t.cfg[4] & 7
        dm, cm = 1 << (data & 7), 1 << (data >> 4 & 7) if data >> 7 & 1 else 0
        km = 1 << (sck & 7) if sck >> 3 & 1 else 0
        off = (t.cfg[6] if bit else t.cfg[5]) if code == 3 else t.cfg[0] // 2
        mask = km | (dm | cm if code in (2, 3) else 0)
        value = (dm if code == 2 and bit else cm) | (0 if (sck >> 4 ^ sck >> 5) & 1 else km)
        return time + off & M32, mask, value

    def _tick(self):
        """One clock of the way to the pins."""
        if self.cycle != self._next_tick:
            return                                  # an earlier one took its place
        c, busy = self.cycle, sum(1 << p for p in range(8) if len(self.pin_queue[p]) >= DEPTH)
        for p in range(8):
            q = self.pin_queue[p]
            if q and signed(q[0][0] - c, 24) <= 0:
                when, frac, v = q.popleft()
                if when != c & 0xFFFFFF and v != self.sent[p]:
                    self.slips[p].append(c)
                self.sent[p] = v
                self.at((c + PLACE) * UNITS + frac, self._apply, p, v)
        later = []
        for t in self.threads:
            if not t.actions:
                continue
            time, mask, value = self._head(t)
            wait = signed((time >> 8) - c, 24)
            if wait > AHEAD:
                later.append(c + wait - AHEAD)
                continue
            if not mask & busy:
                for p in range(8):
                    if mask >> p & 1:
                        s = time + self.skew[p] & M32
                        self.pin_queue[p].append(((s >> 8) - PLACE & 0xFFFFFF, s & 255, value >> p & 1))
                if t.actions[0][3] and not t.second:
                    t.second = True
                else:
                    t.actions.popleft()
                    t.second, t.popped = False, c
            busy |= mask
            later.append(c + 1)
        if any(self.pin_queue):
            later.append(c + 1)
        self._next_tick = None
        if later:
            self._wake(max(min(later), c + 1))

    def _apply(self, pin, value):
        self.out[pin] = value
        self._settle(pin)
        if self.mode[pin ^ 1] == "tri":
            self._settle(pin ^ 1)

    def _push_action(self, t, mask, value, two=False, bit=0):
        time, soonest = t.T, (self.cycle + LEAD) * UNITS & M32
        if t.past or before(time, soonest):
            if "late" not in t.flags:
                t.late_time = time
            t.flags.add("late")
            time = soonest
        t.actions.append((time, mask, value & mask, two, bit))
        self._wake(self.cycle + 1)

    # -- receive side
    def _timer(self, t, when, level, pin=None):
        """The thread's edge timer reports an edge. This runs when programs can first see it."""
        if pin is not None and pin != t.cfg[3] & 7:
            return
        t.seen_edge = (self.cycle, when, level)
        if self.cycle <= t.muted:
            if t.was_full == self.cycle:                 # it arrived together with `cfg timed`, at a full queue
                t.flags.add("lost")
            return
        if t.cfg[3] >> 3 & 1 and (t.running or t.halted == self.cycle - 1):     # it still ran when the edge came in
            if len(t.edges) >= DEPTH:
                t.flags.add("lost")
            else:
                t.edges.append((when, level))
        follow, c = t.cfg[11] & 7, t.cfg[3]
        _, nxt, todo = t.was if t.was[0] == self.cycle else (0, t.next, t.todo)
        if follow and todo and c & 7 == c >> 4 & 7 and t.cfg[4] & 7 != 3:
            half, quarter, man = t.cfg[0] // 2, t.cfg[0] // 4, t.cfg[4] & 7 == 2
            d = signed(when - nxt)
            if -t.cfg[0] <= d < 0:
                early = d + half
                err = (early if early < 0 else d) + quarter if man else early
                self.at(self.now + 2 * UNITS, self._pull, t, err >> (follow - 1), phase=PULL)

    def _pull(self, t, by):
        if t.started < self.cycle - 1:                   # a new start in the same clock or the one before wins
            t.sampler(self.cycle, next=t.next + by)
            if t.todo:
                self._plan(t, self.cycle + 1)

    def _mid(self, t):
        code, period = t.cfg[4] & 7, t.cfg[0]
        return {2: period // 2 + period // 4, 3: (t.cfg[5] + t.cfg[6]) // 2}.get(code, period // 2)

    def _plan(self, t, earliest):
        t.plan += 1
        due = self.now + signed(t.next - self.now)
        self.at(max(ceil_clock(due) + SEEN, earliest) * UNITS, self._sample, t, t.plan, phase=SAMPLE)

    def _sample(self, t, plan):
        if plan != t.plan or not t.todo:
            return
        pin = t.cfg[3] >> 4 & 7
        if pin == t.cfg[3] & 7:                          # the timer's pin: known to a fraction of a clock
            clock, when, raw = t.seen_edge
            if clock == self.cycle and before(t.next, when):
                raw ^= 1
        else:
            raw = self._pins_at(self.cycle - SEEN) >> pin & 1
        v = int(raw == t.rx_line) if t.cfg[4] & 7 == 1 else raw
        stuff, equal = t.cfg[7] & 15, t.cfg[7] >> 4 & 1
        extra = stuff and t.rx_run >= stuff
        if equal:
            t.rx_run = t.rx_run + 1 & 15 if not extra and v == t.rx_last else 1
        else:
            t.rx_run = t.rx_run + 1 & 15 if v and not extra else 0
        t.rx_line, t.rx_last = raw, v
        if not extra:
            t.data = t.data << 1 & M32 | v if t.msb else t.data | v << (t.got & 31)
            t.got += 1
            self._crc(t, v, 2)
        t.sampler(self.cycle, next=t.next + t.cfg[0], todo=t.todo - (not extra))
        if t.todo:
            self._plan(t, self.cycle + 1)

    # -- bit engine
    def _crc(self, t, bit, source):
        if t.cfg[10] == source:
            t.cfg[9] = t.cfg[9] << 1 & M32 ^ (t.cfg[8] if t.cfg[9] >> 31 ^ bit else 0)

    def _bits(self, t, word, count, tx, rx, msb):
        """One slot of send, recv or both. Returns whether the instruction is done."""
        if rx and t.n == 0 and t.todo or tx and self._depth(t) >= ACTIONS:
            return False
        stuff, equal = t.cfg[7] & 15, t.cfg[7] >> 4 & 1
        data, sck, code = t.cfg[1], t.cfg[2], t.cfg[4] & 7
        owed, over = bool(tx and stuff and t.run >= stuff), t.n == count
        if rx and t.n == 0:
            t.sampler(self.cycle + 1, next=t.T + self._mid(t), todo=count)
            t.got, t.data, t.msb, t.started = 0, 0, msb, self.cycle + 1
            t.moves = bool(not tx and (stuff or t.cfg[11] & 7))
            if (tx or t.sent_on) and stuff and t.rx_run >= stuff:   # the stuff bit we owed went out before this start
                t.rx_line ^= code == 1 and t.rx_last                # a 0 toggles the line, a 1 does not
                t.rx_run, t.rx_last = int(equal), t.rx_last ^ 1
            t.sent_on = False
            self._plan(t, self.cycle + 2)
        parks = tx and sck >> 3 & 1 and not sck >> 5 & 1
        km = 1 << (sck & 7) if sck >> 3 & 1 else 0
        if over and not owed:                                      # the clock returns to idle after the last bit
            self._push_action(t, km, km if sck >> 4 & 1 else 0)
            return True
        if tx:
            if owed:
                t.sent_on |= rx and over
                bit = 1 - t.last if equal else 0
            else:
                bit = word >> (count - 1 - t.n if msb else t.n) & 1
                self._crc(t, bit, 1)
            t.run = (t.run + 1 & 15 if bit == t.last else 1) if equal else (t.run + 1 & 15 if bit else 0)
            t.level = t.level ^ 1 - bit if code == 1 else bit
            t.last = bit
            first = {2: 1 - bit, 3: 1}.get(code, t.level)
            dm, cm = 1 << (data & 7), 1 << (data >> 4 & 7) if data >> 7 & 1 else 0
            value = (dm if first else cm) | (km if (sck >> 4 ^ sck >> 5) & 1 else 0)
            self._push_action(t, dm | cm | km, value, bool(km or code in (2, 3)), bit)
        t.T = t.T + t.cfg[0]
        if not owed:
            t.n += 1
        return t.n == count and not (tx and stuff and t.run >= stuff) and not parks

    def _arrived(self, t):
        if self.mail[t.id] and t.waits is not None:
            since, t.waits = t.waits, None
            slot = since + ((self.now - since) // (4 * UNITS) + 1) * 4 * UNITS
            T = since + signed(t.T - since)                        # as a number that does not wrap
            while T + 2 * self.far < slot - 4 * UNITS:             # what `_follow` did in the slots before
                s = since + ((T + 2 * self.far - since) // (4 * UNITS) + 1) * 4 * UNITS
                if s >= slot:
                    break
                T = s - self.far
            t.past = t.past or T <= slot
            t._T = T & M32
            self.at(slot, self._step, t, phase=STEP)

    def _follow(self, t):
        """Waiting for others can take any time, and half the range behind the present T would look like the future."""
        ahead = signed(t.T - self.now)
        if (t.was_past or ahead < 0) and not -2 * self.far <= ahead < 0:
            t._T = self.now - self.far & M32

    # -- instructions
    def _step(self, t):
        if not t.running:
            return
        t.was_past = t.past
        if not before(self.now & M32, t.T):
            t.past = True
        pc, stale, first = t.pc, t.stale(), t.edges[0] if t.edges else None
        nxt = self._execute(t)
        if stale and t.edges and t.edges[0] is first:             # one old edge leaves in every slot
            t.edges.popleft()
        if nxt is not None:
            t.pc, t.n = nxt, 0
            if self.trace is not None:
                rd = self.imem[pc] >> 24 & 7
                self.trace.append((self.cycle, t.id, pc, t.T, t.r[rd]))
        if t.waits is None:
            self.at(self.now + t.slots * 4 * UNITS, self._step, t, phase=STEP)
        t.slots = 1

    def _load_crc(self, t, rd):
        t.r[rd] = t.cfg[9]

    def _execute(self, t):
        """Returns the next program counter, or None if the instruction has to wait."""
        op, rd, ra, rb, imm = isa.fields(self.imem[t.pc])
        name, r, now = isa.OPNAME.get(op), t.r, self.now & M32
        word, a, nxt = self.imem[t.pc], r[ra], t.pc + 1 & 511
        if name == "alu":
            r[rd] = isa.alu(imm & 7, a, r[rb])
        elif name == "alui":
            r[rd] = isa.alu(rb, a, signed(imm, 18) & M32)
        elif name == "li":
            r[rd] = signed(word, 24) & M32
        elif name == "lih":
            r[rd] = a & 0xFFFFFF | (word & 0xFF) << 24
        elif name == "br":
            b = signed(rb << 7 | imm >> 11, 10) & M32 if imm >> 10 & 1 else r[rb]
            if rd < 6 and isa.taken(rd, a, b):
                nxt = imm & 511
        elif name == "jal":
            r[rd], nxt = nxt, imm & 511
        elif name == "jr":
            nxt = a & 511
        elif name == "ld":
            at = a + signed(imm, 18)
            if at >> 8 & 1:                                        # the CRC as it is a clock later
                self.at(self.now + UNITS, self._load_crc, t, rd, phase=LOAD)
            else:
                r[rd] = self.dmem[at & 255]
        elif name == "st":
            self.dmem[a + imm & 255] = r[rb]
        elif name == "adv":
            t.T = t.T + (word & 0x7FFFFFF)
        elif name == "advr":
            t.T = t.T + a
        elif name == "sync":
            if t.past or before(t.T, now + imm & M32):
                t.T = now + imm
        elif name == "time":
            if imm & 3 == 2:
                t.T = a
            else:
                r[rd] = now if imm & 3 else t.T
        elif name == "wait":
            left = signed(t.T + signed(imm, 18) - now)
            if left > 0:
                if not t.edges and not t.cfg[3] >> 3 & 1:         # nothing can happen to the thread until then
                    t.slots = (left - 1) // (4 * UNITS) + 1
                return None
        elif name in ("pin", "pinr"):
            if self._depth(t) >= ACTIONS:
                return None
            self._push_action(t, imm >> 8 & 255, imm & 255 if name == "pin" else a)
        elif name == "edge":
            limit = t.T + a & M32
            if t.stale():
                return None
            if t.edges and before(t.edges[0][0], limit):
                when, level = t.edges.popleft()
                if not imm >> 10 & (1 if level else 2):
                    return None
                t.T = r[rd] = when
            elif not before(now - SEEN * UNITS & M32, limit):
                nxt = imm & 511
            else:
                return None
        elif name == "input":
            if before(now - SEEN * UNITS & M32, t.T):
                return None
            wanted = self.cycle - signed((now - t.T & M32) // UNITS, 24)
            r[rd] = self._pins_at(max(wanted, self.cycle - SEEN - 4))
        elif name in ("cfg", "cfgi"):
            i, v = (imm & 31, a) if name == "cfg" else (word >> 22 & 31, word & 0x3FFFFF)
            idle = not t.todo
            if (i <= 2 or 4 <= i <= 7) and not (idle and not self._depth(t)) or (i == 3 or i >= 8) and not idle:
                return None                                        # actions or samples still use the old value
            t.was_timed = t.cfg[3]
            t.cfg[i] = v & {0: 0xFFFFFF, 1: 255, 2: 63, 3: 127, 4: 7, 5: 0xFFFFF, 6: 0xFFFFF, 7: 31, 10: 3, 11: 7}.get(i, M32)
            if i == 3:
                t.was_full = self.cycle + 1 if t.was_timed >> 3 & 1 and len(t.edges) - t.stale() >= DEPTH else -1
                t.edges.clear()
                t.muted = self.cycle + MUTE
                if not self.replay:
                    p = v & 7
                    t.seen_edge = (-1, 0, self._pins_at(self.cycle - SEEN) >> p & 1)
                    for when, level in self.wave[p][1:]:
                        if ceil_clock(when) + SEEN > self.cycle:
                            self._see(t, p, when, level)
            elif i == 7:
                t.run, t.last, t.level = 0, 1, 1
                t.rx_run, t.rx_last, t.rx_line = 0, 1, 1
        elif name in ("send", "both", "recv"):
            if not self._bits(t, a, imm & 63, name != "recv", name != "send", imm >> 6 & 1):
                return None
        elif name == "get":
            if t.todo:
                return None
            r[rd] = t.data
            if t.moves:
                t.T = t.next - self._mid(t)
        elif name == "push":
            self._follow(t)
            if len(self.to_host) >= DEPTH:
                return None
            self.to_host.append((t.id, a))
        elif name == "pop":
            self._follow(t)
            if not self.mail[t.id]:
                if not (self.replay or t.edges or t.cfg[3] >> 3 & 1):
                    t.waits = self.now
                return None
            r[rd] = self.mail[t.id].popleft()
        elif name == "signal":
            for o in self.threads:
                o.event |= bool(imm >> o.id & 1)
        elif name == "wfs":
            self._follow(t)
            if not t.event:
                return None
            t.event = False
        else:
            t.running, t.halted = False, self.cycle
            if name != "halt":
                t.flags.add("fault")
        return nxt
