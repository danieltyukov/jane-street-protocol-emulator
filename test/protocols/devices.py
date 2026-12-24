# SPDX-License-Identifier: Apache-2.0
"""Judges for the protocol tests. They see only pin waveforms in seconds and know nothing about the chip."""
import random



def level_at(wave, t):
    v = wave[0][1]
    for when, level in wave:
        if when > t:
            break
        v = level
    return v


def seconds(world, pin):
    return [(t / 256 / world.clock, v) for t, v in world.wave[pin]]


def uart_receive(wave, baud, bits=8):
    """A textbook receiver: wait for a falling edge, sample the middle of each bit, demand a stop bit.
    Returns the characters and the largest distance of any edge from its ideal place, in seconds."""
    out, worst, free, bit = [], 0.0, 0.0, 1 / baud
    for t, v in wave[1:]:
        if t < free or v:
            continue
        word = [level_at(wave, t + (i + 0.5) * bit) for i in range(bits + 2)]
        assert word[0] == 0 and word[-1] == 1, f"framing error at {t}"
        out.append(sum(b << i for i, b in enumerate(word[1:-1])))
        for e, _ in wave:
            if t <= e < t + (bits + 1.5) * bit:
                k = (e - t) / bit
                worst = max(worst, abs(k - round(k)) * bit)
        free = t + (bits + 1.5) * bit
    return out, worst


class SpiTarget:
    """Answers each byte with the complement of the byte before it (0xA5 first), in any of the four modes."""

    def __init__(self, world, mode, mosi=0, sck=1, miso=2, cs=3, delay=10e-9):
        self.w, self.cpol, self.cpha = world, mode >> 1, mode & 1
        self.mosi, self.sck, self.miso, self.cs, self.delay = mosi, sck, miso, cs, world.units(delay)
        self.active, self.got = False, []
        world.watch(self.edge)

    def _show(self, t):
        self.w.drive(self.miso, self.out >> 7 & 1, t + self.delay)
        self.out = self.out << 1 & 0xFF

    def edge(self, w, t, pin, level):
        if pin == self.cs:
            self.active = not level
            self.out, self.word, self.n = 0xA5, 0, 0
            if self.active and not self.cpha:
                self._show(t)
            if level:
                w.drive(self.miso, None, t)
                assert self.n == 0, "chip select rose inside a byte"
        elif pin == self.sck and self.active:
            leading = level != self.cpol
            if leading != bool(self.cpha):                    # the sampling edge
                self.word, self.n = self.word << 1 | w.level(self.mosi, t - 1), self.n + 1
                if self.n == 8:
                    self.got.append(self.word)
                    self.out, self.word, self.n = self.word ^ 0xFF, 0, 0
            else:
                self._show(t)


class FussySpiTarget(SpiTarget):
    """Reads a 0 or a 1 at random when its data moves less than `setup` before or `hold` after the sampling edge."""

    def __init__(self, world, mode, setup, hold):
        super().__init__(world, mode)
        self.setup, self.hold, self.moved, self.sampled = world.units(setup), world.units(hold), None, None
        self.coin = random.Random(1)

    def _misread(self):
        flip = self.coin.getrandbits(1)
        if self.n:
            self.word ^= flip
        else:
            self.out, self.got[-1] = self.out ^ flip, self.got[-1] ^ flip

    def edge(self, w, t, pin, level):
        super().edge(w, t, pin, level)
        if pin == self.mosi:
            if self.active and self.sampled is not None and t - self.sampled < self.hold:
                self._misread()
            self.moved = t
        elif pin == self.sck and self.active and (level != self.cpol) != bool(self.cpha):
            self.sampled = t
            if self.moved is not None and t - self.moved < self.setup:
                self._misread()


class I2cTarget:
    """A 256-byte memory at one address. Checks the bus rules of fast mode and can stretch the clock."""
    LOW, HIGH, SETUP, HOLD_START = 1.3e-6, 0.6e-6, 100e-9, 0.6e-6

    def __init__(self, world, address=0x50, stretch=0.0, scl=0, sda=1):
        self.w, self.address, self.stretch, self.scl, self.sda = world, address, world.units(stretch), scl, sda
        self.mem, self.pointer, self.state, self.starts, self.stops = {}, 0, "idle", 0, 0
        self.t_scl = self.t_sda = self.t_start = -10**9
        world.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x) - 2
        if pin == self.sda:
            if w.level(self.scl):
                if level:
                    self.state, self.stops = "idle", self.stops + 1
                    assert t - self.t_scl >= s(0.6e-6), "stop set-up time"
                else:
                    self.state, self.n, self.word, self.first = "in", 0, 0, True
                    self.starts, self.t_start = self.starts + 1, t
            self.t_sda = t
            return
        if pin != self.scl or self.state == "idle":
            self.t_scl = t if pin == self.scl else self.t_scl
            return
        if level:
            assert t - self.t_scl >= s(self.LOW), "SCL low too short"
            assert t - self.t_sda >= s(self.SETUP), "SDA set-up time"
            if self.state in ("in", "in-ack", "out", "out-ack"):
                self.sampled = w.level(self.sda)
        else:
            if self.t_scl > self.t_start:
                assert t - self.t_scl >= s(self.HIGH), "SCL high too short"
            else:
                assert t - self.t_start >= s(self.HOLD_START), "start hold time"
                self.t_scl = t
                return
            self._fall(t)
        self.t_scl = t

    def _put(self, t, bit):
        self.w.drive(self.sda, None if bit else 0, t + self.w.units(120e-9))

    def _fall(self, t):
        if self.stretch:
            self.w.drive(self.scl, 0, t)
            self.w.drive(self.scl, None, t + self.stretch)
        if self.state == "in":
            self.word, self.n = self.word << 1 | self.sampled, self.n + 1
            if self.n == 8:
                if self.first and self.word >> 1 != self.address:
                    self.state = "idle"
                    return
                self._put(t, 0)
                self.state = "in-ack"
        elif self.state == "in-ack":
            self._put(t, 1)
            if self.first:
                self.reading, self.first, self.set_pointer = self.word & 1, False, True
            elif self.set_pointer:
                self.pointer, self.set_pointer = self.word, False
            else:
                self.mem[self.pointer], self.pointer = self.word, self.pointer + 1 & 255
            self.state, self.n, self.word = "in", 0, 0
            if self.reading:
                self._load(t)
        elif self.state == "out":
            self.n += 1
            if self.n == 8:
                self._put(t, 1)
                self.state = "out-ack"
            else:
                self._put(t, self.word >> (7 - self.n) & 1)
        elif self.state == "out-ack":
            if self.sampled:
                self.state = "idle"
            else:
                self._load(t)

    def _load(self, t):
        self.word, self.n, self.state = self.mem.get(self.pointer, 0xFF), 0, "out"
        self.pointer = self.pointer + 1 & 255
        self._put(t, self.word >> 7)


def sigrok(world, pins, decoder, annotation, tmp_path, start=0.0):
    """Decode the pins with sigrok, a program we did not write. pins maps channel names to pin numbers. The capture
    begins `start` seconds into the run, or right before the first edge if that is None."""
    import subprocess
    ns = lambda t: int(round(t / 256 / world.clock * 1e9))
    begin = world.wave[0][0][0] + world.units(start) if start is not None else \
        min(world.wave[p][1][0] for p in pins.values()) - world.units(50e-9)
    edges = sorted((ns(max(t, begin) - begin), i, v) for i, p in enumerate(pins.values())
                   for (t, v), after in zip(world.wave[p], world.wave[p][1:] + [(float("inf"), 0)]) if after[0] > begin)
    f = tmp_path / "pins.vcd"
    with open(f, "w") as out:
        out.write("$timescale 1 ns $end\n$scope module top $end\n")
        out.writelines(f"$var wire 1 {chr(33 + i)} {name} $end\n" for i, name in enumerate(pins))
        out.write("$upscope $end\n$enddefinitions $end\n")
        last = None
        for t, i, v in edges:
            if t != last:
                out.write(f"#{t}\n")
                last = t
            out.write(f"{v}{chr(33 + i)}\n")
        out.write(f"#{max(last + 100000, ns(world.now) - ns(begin))}\n")         # many decoders end a frame on silence
    r = subprocess.run(["sigrok-cli", "-i", str(f), "-I", "vcd:downsample=10", "-P", decoder, "-A", annotation],
                       capture_output=True, text=True, timeout=50)
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    return [line.split(": ", 1)[1] for line in r.stdout.splitlines()]


class Follower:
    """A driver outside the chip: pin `to` is pulled low while pin `of` is low."""

    def __init__(self, world, of, to):
        self.of, self.to = of, to
        world.watch(lambda w, t, pin, level: w.drive(to, None if level else 0, t + w.units(20e-9)) if pin == of else None)


class CanRival:
    """Starts a frame together with the chip and wins the arbitration at bit `at` (0 is the start bit)."""

    def __init__(self, world, at, baud, pin=0):
        def edge(w, t, p, level):
            if p == pin and not level and not self.seen:
                self.seen = True
                w.drive(pin, 0, t + w.units(at / baud))
                w.drive(pin, None, t + w.units((at + 1) / baud))
        self.seen = False
        world.watch(edge)


class OneWireSlave:
    """A 1-Wire thermometer that answers the reset and READ ROM (0x33) with its eight-byte number."""

    def __init__(self, world, rom, pin=0):
        self.w, self.pin, self.fell = world, pin, None
        self.out = [b >> i & 1 for b in rom for i in range(8)]
        self.bits, self.reading, self.resets = [], False, 0
        world.watch(self.edge)

    def edge(self, w, t, pin, level):
        us = lambda x: w.units(x * 1e-6)
        if pin != self.pin:
            return
        if not level:
            self.fell = t
            if self.reading and self.out and not self.out.pop(0):
                w.drive(pin, 0, t + us(1))
                w.drive(pin, None, t + us(30))
            return
        low = t - self.fell
        if low >= us(479):
            self.resets, self.bits, self.reading = self.resets + 1, [], False
            w.drive(pin, 0, t + us(30))
            w.drive(pin, None, t + us(150))
        elif not self.reading and low < us(120) and self.resets:
            self.bits.append(int(low < us(15)))                # written bits are sampled 15 to 60 us into the slot
            if len(self.bits) == 8:
                self.reading = sum(b << i for i, b in enumerate(self.bits)) == 0x33


class SwdTarget:
    """Answers OK to every request, returns `value` to reads and remembers writes."""

    def __init__(self, world, value, dio=0, clk=2):
        self.w, self.value, self.dio, self.clk = world, value, dio, clk
        self.bits, self.queue, self.writes, self.skip = [], [], [], 0
        self.ones = 0
        world.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin != self.clk or not level:
            return
        bit = w.level(self.dio, t - 1)
        if self.queue:
            step = self.queue.pop(0)
            if step == "in":
                self.bits.append(bit)
                if len(self.bits) == 33:
                    word = sum(b << i for i, b in enumerate(self.bits[:32]))
                    assert self.bits[32] == bin(word).count("1") % 2, "parity of a write"
                    self.writes.append(word)
                    self.bits = []
            else:
                w.drive(self.dio, step, t + w.units(15e-9))
            return
        self.bits = (self.bits + [bit])[-8:]
        if bit:
            self.ones += 1
        else:
            self.locked, self.ones = self.ones < 50, 0
            if self.ones == 0 and not self.locked:
                self.bits = []
        b = self.bits
        if len(b) == 8 and b[0] and not b[6] and b[7] and b[5] == b[1] ^ b[2] ^ b[3] ^ b[4]:
            self.bits = []
            ok = [1, 0, 0]
            if b[2]:
                data = [self.value >> i & 1 for i in range(32)]
                self.queue = ok + data + [sum(data) & 1, None, None]
            else:
                self.queue = ok + [None, None] + ["in"] * 33


class Phy:
    """Ethernet PHY registers behind MDIO: answers reads of any register with `value`."""

    def __init__(self, world, value, mdio=0, mdc=2):
        self.value, self.mdio, self.mdc, self.bits, self.ones, self.out = value, mdio, mdc, [], 0, []
        world.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin != self.mdc or not level:
            return
        if self.out:
            w.drive(self.mdio, self.out.pop(0), t + w.units(30e-9))
            return
        bit = w.level(self.mdio, t - 1)
        if not self.bits and bit:
            self.ones += 1
        elif self.bits or self.ones >= 32:
            self.bits.append(bit)
            if len(self.bits) == 14 and self.bits[2:4] == [1, 0]:
                self.out = [0] + [self.value >> i & 1 for i in reversed(range(16))] + [None]
                self.bits, self.ones = [], 0
            elif len(self.bits) == 32:
                self.bits, self.ones = [], 0


class ShiftRegister:
    """JTAG device reduced to a TAP with its 32-bit IDCODE, as after reset."""
    NEXT = {"reset": ("idle", "reset"), "idle": ("idle", "drs"), "drs": ("capture", "irs"), "irs": ("ircap", "reset"),
            "capture": ("shift", "exit1"), "shift": ("shift", "exit1"), "exit1": ("pause", "update"),
            "pause": ("pause", "exit2"), "exit2": ("shift", "update"), "update": ("idle", "drs")}

    def __init__(self, world, idcode, tdi=0, tck=1, tdo=2, tms=3):
        self.id, self.state, self.reg, self.got = idcode, "reset", 0, []
        self.tdi, self.tck, self.tdo, self.tms = tdi, tck, tdo, tms
        world.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin != self.tck:
            return
        if level:
            if self.state == "capture":
                self.reg = self.id
            elif self.state == "shift":
                self.reg = self.reg >> 1 | w.level(self.tdi, t - 1) << 31
            self.state = self.NEXT[self.state][w.level(self.tms, t - 1)]
        else:
            w.drive(self.tdo, self.reg & 1 if self.state == "shift" else 1, t + w.units(20e-9))


def ethernet_frames(wave, bit=100e-9):
    """Manchester receiver of its own: samples a quarter bit after each mid-bit edge. Returns frames without preamble."""
    frames, edges, i = [], [t for t, _ in wave], 1
    while i < len(edges):
        t, bits = edges[i], []                         # the first edge of the preamble is the middle of a 1... or a 0
        while True:
            bits.append(level_at(wave, t + bit / 4))
            near = [e for e in edges[i:i + 4] if 0.6 * bit < e - t < 1.4 * bit]
            if not near:
                break
            t = near[0]
            while edges[i] < t:
                i += 1
        text = "".join(map(str, bits))
        start = text.find("10101011")
        assert start >= 0, "no start of frame"
        text = text[start + 8:]
        frames.append(bytes(int(text[k:k + 8][::-1], 2) for k in range(0, len(text) - 7, 8)))
        i += 1
        while i < len(edges) and edges[i] - t < 5 * bit:
            i += 1
    return frames


class I2cController:
    """Plays a list of transfers against the chip: ("w", bytes) and ("r", count). A read follows with a repeated start,
    a write after a stop. Does not support clock stretching. Results are read off the pins later."""

    def __init__(self, world, address, transfers, rate=400000, start=20e-6, scl=0, sda=1):
        self.w, self.scl, self.sda, self.acks, self.reads = world, scl, sda, [], []
        self.low, self.high = (0.65, 0.35) if rate > 100000 else (0.5, 0.5)
        self.bit, self.t = 1 / rate, start
        for i, (kind, what) in enumerate(transfers):
            if i and kind == "w":
                self._stop()
                self.t += 3 * self.bit
            elif i:
                self._at(sda, None, 0.4)                 # repeated start
                self._at(scl, None, self.low)
                self.t += (self.low + 0.4) * self.bit
            self._at(sda, 0, 0)
            self._at(scl, 0, 0.4)
            self.t += 0.4 * self.bit
            self._byte(address << 1 | (kind == "r"))
            if kind == "w":
                for b in what:
                    self._byte(b)
            else:
                self.reads.append([self._byte(None, last=k == what - 1) for k in range(what)])
        self._stop()
        self.end = self.t + 3 * self.bit

    def _stop(self):
        self._at(self.sda, 0, 0.3)
        self._at(self.scl, None, self.low)
        self._at(self.sda, None, self.low + 0.4)

    def _at(self, pin, value, bits):
        self.w.drive(pin, value, self.w.units(self.t + bits * self.bit))

    def _byte(self, value, last=False):
        """Starts and ends right after a fall of SCL. Returns the moments at which to look at SDA."""
        looks = []
        for i in range(9):
            drive = (value >> 7 - i & 1) if value is not None and i < 8 else int(last) if value is None and i == 8 else 1
            self._at(self.sda, None if drive else 0, 0.2)
            self._at(self.scl, None, self.low)
            self._at(self.scl, 0, 1.0)
            looks.append(self.t + (self.low + 0.9 * self.high) * self.bit)
            self.t += self.bit
        if value is not None:
            self.acks.append(looks[8])
        return looks[:8]

    def check(self):
        look = lambda t: self.w.level(self.sda, self.w.units(t))
        assert not any(look(t) for t in self.acks), "a byte was not acknowledged"
        return [[sum(look(t) << 7 - i for i, t in enumerate(b)) for b in r] for r in self.reads]


class SpiController:
    """Mode 0. Sends each list of bytes with its own select and reads what comes back, right at the clock's rise."""

    def __init__(self, world, transfers, rate, start=20e-6, mosi=0, sck=1, miso=2, cs=4):
        self.w, self.miso, self.looks = world, miso, []
        at = lambda pin, value, t: world.drive(pin, value, world.units(t))
        at(sck, 0, 1e-6)
        t, bit = start, 1 / rate
        for data in transfers:
            at(cs, 0, t)
            t += bit
            looks = []
            for i in range(8 * len(data)):
                at(mosi, data[i // 8] >> 7 - i % 8 & 1, t)
                at(sck, 1, t + bit / 2)
                at(sck, 0, t + bit)
                looks.append(t + bit / 2)
                t += bit
            self.looks.append(looks)
            at(cs, 1, t + bit)
            t += 6 * bit
        self.end = t

    def answers(self):
        bits = [[self.w.level(self.miso, self.w.units(t)) for t in looks] for looks in self.looks]
        return [[sum(b << 7 - k for k, b in enumerate(x[i:i + 8])) for i in range(0, len(x), 8)] for x in bits]


class CecFollower:
    """Acknowledges every byte of a message by stretching the low part of its tenth bit."""

    def __init__(self, world, pin=0):
        self.w, self.pin, self.fall, self.n = world, pin, 0, None
        world.watch(self.edge)

    def edge(self, w, t, pin, level):
        low = (t - self.fall) / 256 / w.clock
        if not level:
            self.fall = t
            if self.n is not None and self.n % 10 == 9:
                w.drive(self.pin, 0, t + w.units(50e-6))
                w.drive(self.pin, None, t + w.units(1.5e-3))
        elif low > 3e-3:
            self.n = 0
        elif self.n is not None:
            self.n += 1


def crc7(bits):
    crc = 0
    for b in bits:
        crc = (crc << 1 ^ (0x09 if (crc >> 6 & 1) ^ b else 0)) & 0x7F
    return crc


class SdCard:
    """Identification in native mode: CMD0, 8, 55 with ACMD41, 2 and 3. Ignores a command whose checksum is wrong."""
    CID = bytes.fromhex("03534453433332478012345678015a")

    def __init__(self, world, cmd=0, clk=1):
        self.w, self.cmd, self.clk, self.bits, self.out, self.app = world, cmd, clk, None, [], False
        self.asked = []
        world.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin != self.clk:
            return
        if level and not self.out:                                       # takes a bit at the rise
            bit = w.level(self.cmd)
            if self.bits is None:
                self.bits = [0] if not bit else None
            else:
                self.bits.append(bit)
                if len(self.bits) == 48:
                    self.out = self.answer(self.bits)
                    self.bits = None
        elif not level and self.out:                                     # gives one after the fall
            bit = self.out.pop(0)
            w.drive(self.cmd, None if bit else 0, t + w.units(14e-9))

    def answer(self, bits):
        value = lambda a, b: int("".join(map(str, bits[a:b])), 2)
        number, argument = value(2, 8), value(8, 40)
        self.asked.append((number, argument))
        if bits[1] != 1 or bits[47] != 1 or crc7(bits[:40]) != value(40, 47):
            return []
        app, self.app = self.app, number == 55
        body = {8: (8, argument), 55: (55, 0x120), 3: (3, 0x12340500), 41: (63, 0xC0FF8000)}.get(number)
        as_bits = lambda v, n: [v >> i & 1 for i in range(n - 1, -1, -1)]
        if number == 2:
            cid = as_bits(int.from_bytes(self.CID, "big"), 120)
            out = as_bits(0x3F, 8) + cid + as_bits(crc7(cid), 7) + [1]
        elif body is None or (number == 41 and not app):
            return []
        else:
            out = as_bits(body[0], 8) + as_bits(body[1], 32)
            out += (as_bits(crc7(out), 7) if number != 41 else [1] * 7) + [1]
        return [1] * 5 + out + [1]


class GameConsole:
    """Latches the controller and clocks eight bits out of it, every `every` seconds."""

    def __init__(self, world, every, latch=0, clock=1, data=2):
        self.w, self.seen = world, []
        at = lambda s: world.now + world.units(s)
        world.drive(latch, 0)
        world.drive(clock, 1)
        for n in range(3):
            start = (n + 1) * every
            world.drive(latch, 1, at(start))
            world.drive(latch, 0, at(start + 12e-6))
            for i in range(8):
                world.drive(clock, 0, at(start + 18e-6 + i * 12e-6))
                world.drive(clock, 1, at(start + 24e-6 + i * 12e-6))
