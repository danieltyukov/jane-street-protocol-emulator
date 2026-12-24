# SPDX-License-Identifier: Apache-2.0
"""The five protocols that a lot chose (docs/drawn.md). The judges follow the public descriptions of each protocol and see
only the wire."""
import zlib

from protocols.bench import program
from protocols.devices import I2cTarget, uart_receive


def crc(data, width, poly, start=0, low_first=False):
    """A checksum bit by bit, as the descriptions define it, with the highest bit of a byte first unless told otherwise."""
    c, top = start, 1 << width - 1
    for b in data:
        for i in range(8):
            bit = b >> (i if low_first else 7 - i) & 1
            c = (c << 1 & 2 * top - 1) ^ (poly if bool(c & top) != bit else 0)
    return int(f"{c:0{width}b}"[::-1], 2) if low_first else c


def pulses(w, pin, start=0.0):
    """Every low part of the wire from `start` on: when it fell, how long it was low, and how long high after it."""
    wave = [(t / w.units(1), v) for t, v in w.wave[pin]]
    edges = [(t, v) for (t, v), (_, before) in zip(wave[1:], wave) if v != before and t >= start]
    while edges and edges[0][1]:
        edges.pop(0)
    falls, rises = edges[::2], edges[1::2]
    after = [t for t, _ in falls[1:]] + [float("inf")]
    return [(f, r - f, n - r) for (f, _), (r, _), n in zip(falls, rises, after)]


# -- GameCube and N64 controller: https://n64brew.dev/wiki/Joybus_Protocol and
#    https://jefflongo.dev/posts/gc-controller-reverse-engineering-part-1/

class Console:
    """Sends a command and its stop bit, and reads the answer 2 us after each fall, as a console does."""

    def __init__(self, w, bit):
        self.w, self.bit = w, bit

    def send(self, command, t):
        """Returns when the stop bit has been let go, and when it is over."""
        w = self.w
        for b in [c >> i & 1 for c in command for i in range(7, -1, -1)] + [1]:
            w.drive(0, 0, w.units(t))
            w.drive(0, None, w.units(t + self.bit * (0.25 if b else 0.75)))
            end, t = t + self.bit / 4, t + self.bit
        return end, t

    async def ask(self, command, answer, within=65e-6):
        w = self.w
        begin = w.now / w.units(1) + 30e-6
        end, t = self.send(command, begin)
        await w.play(t - w.now / w.units(1) + within + answer * 32e-6)
        got = [p for p in pulses(w, 0, begin) if p[0] > end + 1e-9]
        if not got:
            return None
        assert 2e-6 < got[0][0] - end < within and len(got) == 8 * answer + 1, "one stop bit after the last byte"
        for fall, low, high in got[:-1]:
            assert min(abs(low - x) for x in (1e-6, 3e-6)) < 0.05e-6 + w.grid and abs(low + high - 4e-6) < 0.05e-6 + w.grid
        assert 0.9e-6 < got[-1][1] < 2.1e-6
        bits = [w.level(0, w.units(fall + 2e-6)) for fall, _, _ in got[:-1]]
        return bytes(sum(b << 7 - k for k, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits), 8))


def big(data):
    return [int.from_bytes(data[i:i + 4].ljust(4, b"\0"), "big") for i in range(0, len(data), 4)]


def little(data):
    return [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)]


async def joybus(bench, gamecube=True):
    w = await bench.open(program("joybus", GAMECUBE=int(gamecube)), modes={0: "od"})
    kind, state = bytes.fromhex("090003" if gamecube else "050002"), bytes.fromhex("1080807f81800a0b" if gamecube else "8020f37d")
    rest = bytes([0, 0])
    await w.store((big(state) + [0])[:2])
    await w.store([int.from_bytes(rest, "big") << 16, big(kind)[0]], 2)
    console = Console(w, 5e-6 if gamecube else 4e-6)
    assert await console.ask([0x00], 3) == kind
    if gamecube:
        assert await console.ask([0x41], 10) == state + rest
        assert await console.ask([0x40, 0x03, 0x01], 8) == state
        assert await console.ask([0x01], 4) is None, "an N64's poll is not for this controller"
        assert await console.ask([0x42, 0x00, 0x00], 10) == state + rest
    else:
        assert await console.ask([0x01], 4) == state
        assert await console.ask([0x02, 0x80, 0x01], 33) is None, "nothing is plugged into this controller"
    other = bytes(255 - b for b in state)
    await w.store(big(other))                                               # other buttons, while the thread runs
    assert await console.ask([0x40, 0x03, 0x00] if gamecube else [0x01], len(other)) == other
    assert await console.ask([0xFF], 3) == kind and not await w.flags()
    return w


# -- SMBus with packet error checking: System Management Bus specification 3.2, sections 4.2 and 6.4. The examples with
#    their codes, 30 and 48, are in the data sheet of the MLX90614, a thermometer that answers at address 0x5a

class SmbusTarget(I2cTarget):
    """Registers of two bytes at one address, with a code after them. Does not acknowledge a wrong code."""
    LOW, HIGH, SETUP, HOLD_START = 4.7e-6, 4.0e-6, 250e-9, 4.0e-6

    def __init__(self, world, registers, wrong=0, **kw):
        super().__init__(world, 0x5A, **kw)
        self.registers, self.wrong, self.seen, self.refused = registers, wrong, [], 0
        self.since_stop = 0

    def edge(self, w, t, pin, level):
        if pin == self.sda and w.level(self.scl):
            if level:
                assert t - self.t_scl >= w.units(4.0e-6 - w.grid) - 2, "stop set-up time"
                self.seen, self.since_stop = [], t
            elif self.seen:
                assert t - self.t_scl >= w.units(4.7e-6 - w.grid) - 2, "set-up time of a repeated start"
            else:
                assert not self.since_stop or t - self.since_stop >= w.units(4.7e-6 - w.grid) - 2, "pause between messages"
        super().edge(w, t, pin, level)

    def _fall(self, t):
        if self.stretch:
            self.w.drive(self.scl, 0, t)
            self.w.drive(self.scl, None, t + self.stretch)
        if self.state in ("in", "out"):
            self.word, self.n = self.word << 1 & 0xFF | self.sampled, self.n + 1
            if self.n < 8:
                if self.state == "out":
                    self._put(t, self.sending >> 7 - self.n & 1)
                return
            self.seen.append(self.word)
            if self.state == "out":
                self._put(t, 1)
                self.state = "out-ack"
            elif self.first and self.word >> 1 != self.address:
                self.state = "idle"
            elif len(self.seen) == 5 and not self.seen[0] & 1:
                if crc(self.seen, 8, 0x07):
                    self.refused, self.state = self.refused + 1, "idle"
                else:
                    self.registers[self.seen[1]] = self.seen[2] | self.seen[3] << 8
                    self._put(t, 0)
                    self.state = "in-ack"
            else:
                self._put(t, 0)
                self.state = "in-ack"
        elif self.state == "in-ack":
            self._put(t, 1)
            self.state, self.n, self.word, self.first = "in", 0, 0, False
            if self.seen[-1] == self.address << 1 | 1 and len(self.seen) == 3:
                self._next(t)
        elif self.state == "out-ack":
            self.state = "idle" if self.sampled else self.state
            if self.state != "idle":
                self._next(t)

    def _next(self, t):
        value, sent = self.registers[self.seen[1]], len(self.seen) - 3
        self.sending = (value >> 8 * sent & 0xFF) if sent < 2 else crc(self.seen, 8, 0x07) ^ self.wrong
        self.state, self.n, self.word = "out", 0, 0
        self._put(t, self.sending >> 7)


async def smbus(bench, stretch=0.0):
    start, stop, read, last, code = 0x100, 0x200, 0x400, 0x800, 0x1000
    get = [start | 0xB4, 0x07, start | 0xB5, read, read, read | last | code | stop]
    w = await bench.open(program("smbus"), modes={0: "od", 1: "od"})
    dev = SmbusTarget(w, {0x07: 0x3AD2, 0x22: 0}, stretch=stretch)
    ok = lambda data, answer=0: [b << 1 | a for b, a in zip(data, [0] * (len(data) - 1) + [answer])]
    count = lambda n: (lambda: len(w.words[0]) >= n)
    w.send(get)
    await w.play(2e-3 + 12 * w.latency, until=count(6))
    assert w.words[0] == ok(bytes.fromhex("b407b5d23a30"), 1), "read word, with the code from the data sheet"
    w.send([start | 0xB4, 0x22, 0x07, 0xC8, code | stop])
    await w.play(2e-3 + 12 * w.latency, until=count(11))
    assert w.words[0][6:] == ok(bytes.fromhex("b42207c848")) and dev.registers[0x22] == 0xC807 and not dev.refused
    dev.wrong = 0x04                                       # one wrong bit in the code
    w.send(get)
    await w.play(2e-3 + 12 * w.latency, until=count(17))
    assert w.words[0][11:16] == ok(bytes.fromhex("b407b5d23a")) and w.words[0][16] == 0x200 | 0x34 << 1 | 1
    dev.wrong = 0
    w.send(get + [start | stop | 0x42])                    # it recovers, and nobody has the last address
    await w.play(3e-3 + 14 * w.latency, until=count(24))
    assert w.words[0][17:23] == ok(bytes.fromhex("b407b5d23a30"), 1) and w.words[0][23] == 0x42 << 1 | 1
    await w.play(30e-6)
    assert not await w.flags()
    return w


# -- SDQ: https://nyansatan.github.io/lightning/ (the times, and the request 74 00 02 with its CRC 1f)

class Accessory:
    """Measures every pulse against the least and the most in the table, and answers a request with the right CRC."""

    def __init__(self, w, answers, wrong=0):
        self.w, self.answers, self.wrong, self.requests, self.fell = w, answers, wrong, [], None
        self.bits, self.woken, self.deaf, self.rose = None, 0, 0, None
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin or t < self.deaf:
            return
        if not level:
            if self.rose is not None and self.bits is not None:
                assert t - self.rose >= w.units(2.5e-6 - w.grid), "recovery"
            self.fell = t
            return
        low, self.rose = (t - self.fell) / w.units(1), t
        if low > 20e-6:
            assert 22e-6 <= low <= 27e-6
            self.woken += 1
        elif low > 10e-6:
            assert 12e-6 <= low <= 16e-6
            if self.bits:
                assert len(self.bits) % 8 == 0
                data = bytes(sum(b << i for i, b in enumerate(self.bits[k:k + 8])) for k in range(0, len(self.bits), 8))
                self.requests.append(data)
                self.bits = None
                if not crc(data[:-1], 8, 0x31, 0xFF, True) ^ data[-1] and data[0] in self.answers:
                    self._answer(self.answers[data[0]], t + w.units(5e-6))
            else:
                self.bits = []
        elif self.bits is not None:
            assert 1e-6 <= low <= 2.5e-6 or 6e-6 <= low <= 8e-6
            self.bits.append(int(low < 4e-6))

    def _answer(self, data, t):
        for byte in data + bytes([crc(data, 8, 0x31, 0xFF, True) ^ self.wrong]):
            for i in range(8):
                low, high = (1.7e-6, 8.5e-6) if byte >> i & 1 else (7e-6, 3e-6)
                self.w.drive(0, 0, t)
                self.w.drive(0, None, t + self.w.units(low))
                t += self.w.units(low + high)
            t += self.w.units(12.5e-6)
        self.deaf = t


async def sdq(bench):
    w = await bench.open(program("sdq"), modes={0: "od"})
    cable = bytes.fromhex("75100c00000000")                                       # a charging cable
    dev = Accessory(w, {0x74: cable, 0x76: bytes(range(0x77, 0x82))})
    pack = lambda data: [len(data)] + little(data)
    w.send([0] + pack(bytes.fromhex("740002")))
    await w.play(5e-3 + 12 * w.latency, until=lambda: len(w.words[0]) == 9)
    assert dev.woken == 1 and dev.requests == [bytes.fromhex("7400021f")], "the CRC of the published example"
    assert w.words[0] == [*cable, crc(cable, 8, 0x31, 0xFF, True), 0x100]
    w.send(pack(bytes([0x76])) + pack(bytes.fromhex("7000001122")))              # the second has no answer
    await w.play(8e-3 + 20 * w.latency, until=lambda: len(w.words[0]) == 23)
    assert bytes(w.words[0][9:20]) == dev.answers[0x76] and w.words[0][21:] == [0x100, 0x300]
    assert dev.requests[2][:-1] == bytes.fromhex("7000001122") and not crc(dev.requests[2], 8, 0x31, 0xFF, True)
    dev.wrong = 0x10
    w.send(pack(bytes.fromhex("740002")))
    await w.play(5e-3 + 12 * w.latency, until=lambda: len(w.words[0]) == 32)
    assert w.words[0][-1] == 0x200 and not await w.flags()
    return w


# -- PJON: https://github.com/gioblu/PJON, specifications of PJON v4.0 and of PJDL v5.0, mode 1

class PjonDevice:
    """Finds pads by their length, samples the bits after them, checks the packet and acknowledges it."""
    PAD, BIT = 110e-6, 44e-6

    def __init__(self, w, number, answers=True):
        self.w, self.number, self.answers = w, number, answers
        self.packets, self.busy, self.rose, self.pads, self.data, self.deaf = [], 0, None, [], None, 0
        self.until = None                                                         # the end of the byte that is arriving
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin or t < self.deaf:
            return
        if self.until is not None:
            if t < self.until - w.units(1e-6):
                self.rose = t if level else self.rose
                return
            self.rose = max(self.rose, self.until)                                # a last bit of 1 runs into the next pad
            self._byte()
        if level:
            self.rose = t
            return
        high = (t - self.rose) / w.units(1) if self.rose is not None else 0
        if self.PAD - 5e-6 < high < self.PAD + 17e-6:
            self.pads.append(t)
            if self.data is None and len(self.pads) == 4:                         # three to begin, and that of the first byte
                gaps = [b - a for a, b in zip(self.pads, self.pads[1:])]
                assert all(abs(g / w.units(1) - self.PAD - self.BIT) < 5e-6 for g in gaps)
                self.data = []
            if self.data is not None:
                self.until = t + w.units(9 * self.BIT)
        elif abs(high - 11e-6) < 5e-6:
            self.busy += 1
            if self.data:
                self._end(t)

    def _byte(self):
        start, w, self.until = self.pads[-1], self.w, None
        look = lambda i: w.level(0, start + w.units((i + 0.5) * self.BIT))
        assert not look(0), "a pad ends with a low bit"
        self.data.append(sum(look(i + 1) << i for i in range(8)))

    def finish(self):
        """After a packet that asks for no acknowledge, nothing but silence says that it is over."""
        if self.until is not None:
            self._byte()
        self._packet()

    def _packet(self):
        data, self.data, self.pads = bytes(self.data), None, []
        assert len(data) == data[2] and crc(data[:3], 8, 0xE9, 0, True) == data[3]
        if data[1] & 0x20:
            assert zlib.crc32(data[:-4]) == int.from_bytes(data[-4:], "big")
            body = data[4:-4]
        else:
            assert len(data) <= 15 and crc(data[:-1], 8, 0xE9, 0, True) == data[-1]
            body = data[4:-1]
        self.packets.append((data[0], data[1], body))

    def _end(self, t):
        self._packet()
        if self.answers and self.packets[-1][0] == self.number:
            w, t = self.w, t + self.w.units(8e-6)
            for level, length in [(1, self.PAD), (0, self.BIT)] * 2 + [(6 >> i & 1, self.BIT) for i in range(8)]:
                w.drive(0, level, t)
                t += w.units(length)
            w.drive(0, None, t)
            self.deaf = t + 1


async def pjon(bench, everything=False):
    w = await bench.open(program("pjon"), modes={0: "tri", 1: "pp"}, low=[0])
    dev = PjonDevice(w, 12)
    pack = lambda to, header, data: [to | header << 8 | len(data) << 16] + little(data)
    w.send(pack(12, 0x04, b"@"))                                                  # the example of the specification
    await w.play(8e-3 + 4 * w.latency, until=lambda: len(w.words[0]) == 1)
    assert w.words[0] == [0] and dev.packets == [(12, 0x04, b"@")] and dev.busy == 1
    text = b"sixteen data bytes, or more" if everything else b"!"                 # the host can ask for a CRC-32 too
    w.drive(0, 1, w.now + w.units(300e-6))                                        # somebody else talks first
    w.drive(0, None, w.now + w.units(800e-6))
    quiet = w.now + w.units(800e-6)
    w.send(pack(12, 0x04 if everything else 0x24, text))
    await w.play(24e-3 + 10 * w.latency, until=lambda: len(w.words[0]) == 2)
    assert w.words[0][1] == 0 and dev.packets[1] == (12, 0x24, text)
    begun = next(t for t, v in w.wave[0] if v and t > quiet)
    assert (begun - quiet) / w.units(1) > 110e-6 + 9 * 44e-6 + 13e-6, "the wire has to be free for a byte first"
    if not everything:
        assert not await w.flags()
        return w
    w.send(pack(13, 0x04, b"ten bytes."))                                         # nobody there
    await w.play(12e-3 + 5 * w.latency, until=lambda: len(w.words[0]) == 3)
    assert w.words[0][2] == 1 and dev.packets[2] == (13, 0x04, b"ten bytes.") and dev.busy > 5
    w.send(pack(0, 0x00, b"all"))                                                 # to everybody: no acknowledge
    await w.play(9e-3 + 3 * w.latency, until=lambda: len(w.words[0]) == 4)
    await w.play(0.6e-3)
    dev.finish()
    assert w.words[0][3] == 0 and dev.packets[3] == (0, 0x00, b"all") and not await w.flags()
    return w


# -- Luos: https://github.com/Luos-io/luos_engine, engine/core/inc/struct_luos.h and network/robus_network

def luos_message(mode, target, source, command, data):
    head = [target << 4 & 0xFF, target >> 4, mode | source << 4 & 0xF0, source >> 4, command]
    return bytes(head) + len(data).to_bytes(2, "little") + data


async def luos(bench):
    BIT = 1e-6
    w = await bench.open(program("luos"), modes={0: "od"})
    seal = lambda m: m + crc(m, 16, 0x0007, 0xFFFF).to_bytes(2, "little")

    def talk(data, t):
        """Another node. Returns when its last stop bit is over."""
        for byte in data:
            for i, b in enumerate([0] + [byte >> k & 1 for k in range(8)] + [1]):
                w.drive(0, None if b else 0, t + w.units(i * BIT))
            t += w.units(10 * BIT)
        return t

    def heard(since):
        wave = [(t / w.units(1), v) for t, v in w.wave[0]]
        return bytes(uart_receive([(since, 1)] + [(t, v) for t, v in wave if t >= since], 1 / BIT)[0])

    now = lambda: w.now / w.units(1)
    pack = lambda m: [len(m)] + little(m)
    # without an acknowledge
    first, t0 = luos_message(3, 0xFFF, 0x001, 40, b"to everybody"), now()
    w.send(pack(first))
    await w.play(0.6e-3 + 7 * w.latency, until=lambda: w.words[0])
    assert w.words[0] == [0] and heard(t0) == seal(first) and not w.words[1], "a node does not listen to itself"
    # with one, from a node that needs 3 us for it
    second, t1 = luos_message(1, 0x123, 0x002, 41, bytes([1, 2, 3])), now()
    state = {"sent": False}

    def ack(w, t, pin, level):
        if not level or state["sent"] or t < w.units(t1):
            return
        falls = [x for x, v in w.wave[0] if not v and x >= w.units(t1)]
        size = len(seal(second))
        if falls and t - falls[0] > w.units((10 * size - 6) * BIT):             # inside the last byte
            state["sent"] = True

            def answer(*_):
                if heard(t1) == seal(second):
                    talk(b"\x0f", w.now + w.units(3e-6))
            w.later(t + w.units(12 * BIT), answer)

    w.watch(ack)
    w.send(pack(second))
    await w.play(0.4e-3 + 6 * w.latency, until=lambda: len(w.words[0]) == 2)
    assert w.words[0][1] == 0 and heard(t1) == seal(second) + b"\x0f"
    # nobody answers
    third = luos_message(6, 0x005, 0x002, 41, b"")
    w.send(pack(third))
    await w.play(0.4e-3 + 6 * w.latency, until=lambda: len(w.words[0]) == 3)
    assert w.words[0][2] == 2
    # messages from others: for this service, for another one, for this node, and one with a wrong bit
    for mode, target, wrong, answer in ((1, 2, 0, b"\x0f"), (1, 3, 0, b""), (6, 1, 0, b"\x0f"), (0, 2, 0, b""),
                                        (1, 2, 1, b"\x1f"), (4, 77, 0, b"")):
        m, before, t2 = luos_message(mode, target, 9, 50, bytes([target, 0xFF, 0])), len(w.words[1]), now() + 40e-6
        sealed = seal(m)
        sealed = sealed[:-3] + bytes([sealed[-3] ^ wrong]) + sealed[-2:]
        end = talk(sealed, w.units(t2)) / w.units(1)
        await w.play(end - now() + 40e-6 + (len(m) + 3) * w.latency)
        assert heard(t2 - 1e-6) == sealed + answer, (mode, target, wrong)
        expect = [len(m), *m] if answer != b"\x1f" and (target != 3) else []
        assert w.words[1][before:] == expect
    # a collision: the other node pulls the wire low while this one sends a 1
    t3 = now()
    w.send(pack(first))
    while not any(not v and t > w.units(t3) for t, v in w.wave[0]):
        await w.play(5e-6)
    fell = next(t for t, v in w.wave[0] if not v and t > w.units(t3))
    w.drive(0, 0, fell + w.units(12.2 * BIT))
    w.drive(0, None, fell + w.units(19 * BIT))
    await w.play(0.2e-3 + 3 * w.latency, until=lambda: len(w.words[0]) == 4)
    assert w.words[0][3] == 1 and w.now - fell < w.units(120e-6) + 8 * w.units(w.latency), "it stops after the first bytes"
    assert not await w.flags() and not await w.flags(1)
    return w


CASES = {"joybus": joybus, "n64": lambda bench: joybus(bench, False), "smbus": smbus,
         "smbus_stretched": lambda bench: smbus(bench, 12e-6), "sdq": sdq, "pjon": pjon, "luos": luos}
LONG = {"pjon_long": lambda bench: pjon(bench, True)}                             # 40 ms: on the reference model only
