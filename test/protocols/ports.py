# SPDX-License-Identifier: Apache-2.0
"""Debug ports and serial buses. Each judge follows the public description named above it and sees only the wire."""
from protocols.bench import program
from protocols.drawn import crc, little


class Uart:
    """The serial port of a device. Reads characters from a pin, each bit in its middle, and insists that every edge is within
    `slack` bits of its place. parity: None, or what the ones of a character and its parity bit add up to, modulo 2.
    heard(value, begin, end) gets the characters, and breaks(begin, end) what is too long to be one."""

    def __init__(self, w, pin, baud, heard, bits=8, parity=None, stops=1, slack=0.02, idle=1, breaks=None):
        self.w, self.pin, self.bit, self.heard, self.idle = w, pin, w.units(1 / baud), heard, idle
        self.breaks, self.broken, self.wrong = breaks, None, 0            # wrong: spoils the parity of what it says
        self.bits, self.parity, self.stops, self.slack, self.deaf = bits, parity, stops, slack, 0
        self.size = 1 + bits + (parity is not None) + stops
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin == self.pin and level == self.idle and self.broken is not None:
            begin, self.broken, self.deaf = self.broken, None, t
            self.breaks(begin, t)
        elif pin == self.pin and level != self.idle and t >= self.deaf and self.broken is None:
            self.deaf = t + (self.size - 0.5) * self.bit                    # the middle of the last stop bit
            w.later(self.deaf, lambda *_: self._character(t))

    def _character(self, t):
        got = [self.w.level(self.pin, t + (i + 0.5) * self.bit) ^ self.idle ^ 1 for i in range(self.size)]
        if self.breaks and not any(got):
            self.broken = t
            return
        for when, _ in self.w.wave[self.pin]:
            k = (when - t) / self.bit
            assert not 0 < k < self.size - 0.5 or abs(k - round(k)) < self.slack, f"an edge {k:.2f} bits after the start"
        assert not got[0] and all(got[-self.stops:]), "framing"
        assert self.parity is None or sum(got[1:2 + self.bits]) % 2 == self.parity, "parity"
        self.heard(sum(b << i for i, b in enumerate(got[1:1 + self.bits])), t, t + self.size * self.bit)

    def say(self, data, t, gap=0, hold=0):
        """Sends characters from t on, `gap` apart. Lets go of the wire `hold` after the last stop bit, whose end it returns."""
        for value in data:
            word = [value >> i & 1 for i in range(self.bits)]
            word += [] if self.parity is None else [(sum(word) + self.parity + self.wrong) % 2]
            for b in [0, *word] + [1] * self.stops:
                self.w.drive(self.pin, b ^ self.idle ^ 1, t)
                t += self.bit
            t += gap
        t -= gap
        self.w.drive(self.pin, None, t + hold)
        self.deaf = t
        return t


# -- Dynamixel protocol 2.0: https://emanual.robotis.com/docs/en/dxl/protocol2/ (the packets of its examples for Ping, Read and
#    Write are used here), and for the return delay time https://emanual.robotis.com/docs/en/dxl/x/xm430-w210/

HEADER = b"\xff\xff\xfd"


class Servo:
    """A servo with its control table. It answers only what is addressed to it and has the right length and CRC."""

    def __init__(self, w, number, baud, table, delay):
        self.w, self.number, self.table, self.delay, self.spoil = w, number, table, delay, 0
        self.packets, self.wire, self.end = [], b"", 0                      # all that was said to anybody
        self.port = Uart(w, 0, baud, self.byte)

    def byte(self, value, begin, end):
        w = self.w
        assert w.level(1, begin) and w.level(1, begin - w.units(50e-9)), "the line driver has to be on before the first bit"
        assert not self.wire or begin - self.end < w.units(1.5e-3), "pause inside a packet"
        self.wire, self.end = self.wire + bytes([value]), end
        assert HEADER.startswith(self.wire[:3]) and self.wire[3:4] in (b"", b"\0"), "header"
        size = 7 + int.from_bytes(self.wire[5:7], "little") if len(self.wire) > 6 else 0
        if not size or len(self.wire) < size:
            return
        packet, self.wire = self.wire, b""
        self.packets.append(packet)
        assert crc(packet[:-2], 16, 0x8005) == int.from_bytes(packet[-2:], "little"), "CRC"
        w.later(end + w.units(20e-9), lambda *_: self.released())
        body = packet[7:-2]
        assert HEADER not in body.replace(HEADER + b"\xfd", b""), "a header inside a packet"
        body = body.replace(HEADER + b"\xfd", HEADER)
        if packet[4] == self.number:
            self.run(body[0], body[1:], end + w.units(self.delay))

    def released(self):
        assert not self.w.level(1), "the line driver has to be off after the last stop bit"

    def run(self, instruction, data, t):
        error, answer, at = 0, b"", int.from_bytes(data[:2], "little")
        if instruction == 1 and not data:
            answer = bytes([*self.table[0:2], self.table[6]])                # model number and firmware version
        elif instruction == 2 and len(data) == 4:
            answer = bytes(self.table[at:at + int.from_bytes(data[2:], "little")])
        elif instruction == 3 and len(data) > 2:
            self.table[at:at + len(data) - 2] = data[2:]
        else:
            error = 2
        body = (bytes([0x55, error]) + answer).replace(HEADER, HEADER + b"\xfd")
        packet = HEADER + bytes([0, self.number]) + (len(body) + 2).to_bytes(2, "little") + body
        self.answer = packet + (crc(packet, 16, 0x8005) ^ self.spoil).to_bytes(2, "little")
        self.port.say(self.answer, t)


async def dynamixel(bench, baud=1000000):
    w = await bench.open(program("dynamixel", BAUD=baud), modes={0: "tri", 1: "pp"})
    table = bytearray(147)
    table[0:2], table[6], table[132:136] = b"\x06\x04", 38, (166).to_bytes(4, "little")          # as in the examples
    servo = Servo(w, 1, baud, table, 20e-6 if baud > 1e5 else 508e-6)
    say = lambda number, instruction, data=b"": [number | instruction << 8 | len(data) << 16] + little(data)
    seen = 0

    async def ask(words, answer):
        nonlocal seen
        w.send(words)
        await w.play(5e-3 + (len(words) + len(answer)) * w.latency, until=lambda: len(w.words[0]) >= seen + len(answer))
        assert w.words[0][seen:] == answer
        seen += len(answer)

    await ask(say(1, 1), [1, 0, 0x06, 0x04, 0x26, 0x100])
    assert servo.packets == [bytes.fromhex("fffffd00010300 01194e")]
    assert servo.answer == bytes.fromhex("fffffd00010700 55000604 26655d")
    if baud > 1e5:
        await ask(say(1, 2, bytes([132, 0, 4, 0])), [1, 0, 166, 0, 0, 0, 0x100])
        assert servo.packets[1] == bytes.fromhex("fffffd00010700 0284000400 1d15")
        assert servo.answer == bytes.fromhex("fffffd00010800 5500a6000000 8cc0")
        await ask(say(1, 3, bytes([116, 0, 0, 2, 0, 0])), [1, 0, 0x100])
        assert servo.packets[2] == bytes.fromhex("fffffd00010900 0374000002 0000 ca89")
        assert servo.answer == bytes.fromhex("fffffd00010400 5500 a10c") and table[116:120] == b"\0\2\0\0"
        likely = b"\xfd" + HEADER + HEADER + b"\xfd\xff"                                         # two headers in the data
        await ask(say(1, 3, b"\x54\0" + likely), [1, 0, 0x100])
        assert table[84:84 + len(likely)] == likely and len(servo.packets[3]) == 8 + 2 + 9 + 2 + 2
        await ask(say(1, 2, bytes([84, 0, 9, 0])), [1, 0, *likely, 0x100])
        servo.spoil = 0x0100
        await ask(say(1, 1), [1, 0, 0x06, 0x04, 0x26, 0x200])
        servo.spoil = 0
        await ask(say(2, 1), [0x300])                                                            # nobody has this number
        await ask(say(1, 9), [1, 2, 0x100])                                                      # an unknown instruction
    await w.play(5e-6)
    assert not await w.flags()
    return w


# -- SDI-12: https://www.sdi-12.org/specification, version 1.4, sections 3.1, 4.1, 4.4 and 7. The answers "0+3.14OqZ" and
#    "00001", and that of 0!, are from its examples. All times of the standard scale with the bit, 1/1200 s

class Sdi12Sensor:
    """Sleeps until a break. Checks how long the break and the pauses are and who holds the wire. `wait` and `gap`, in ms, are
    how long it takes to answer and how far apart its characters are."""

    def __init__(self, w, number, answers, speed):
        self.w, self.number, self.answers, self.ms = w, number, answers, lambda n: w.units(n * 1e-3 / speed)
        self.awake, self.end, self.text, self.calls, self.wait, self.gap, self.busy = False, 0, "", [], 8.33, 0, 0
        w.watch(self.edge)
        self.port = Uart(w, 0, 1200 * speed, self.character, bits=7, parity=0, idle=0, breaks=self.wake)

    def edge(self, w, t, pin, level):
        assert pin != 1 or not level or t >= self.busy, "both ends drive the wire"

    def wake(self, begin, end):
        assert end - begin >= self.ms(12), "break"
        self.awake, self.end, self.text = True, end, ""
        self.calls.append("break")

    def character(self, value, begin, end):
        w, pause = self.w, (begin - self.end) / self.ms(1)
        assert w.level(1, begin) and w.level(1, end - 1), "the recorder has to drive the wire"
        assert not self.text or pause <= 1.66, "pause between two characters"
        assert self.text or not self.calls or self.calls[-1] != "break" or pause >= 8.33, "pause after the break"
        self.awake = self.awake and pause < 100
        self.text, self.end = self.text + chr(value), end
        assert " " <= self.text[-1] <= "~", "only printable characters"
        if not self.text.endswith("!"):
            return
        text, self.text = self.text, ""
        w.later(end + self.ms(7.9), lambda *_: self.released())
        self.awake = self.awake and text[0] in (self.number, "?")
        if self.awake:
            self.calls.append(text)
            self.end = self.port.say(self.answers[text].encode() + b"\r\n", end + self.ms(self.wait), self.ms(self.gap), self.ms(7.5))
            self.busy = self.end + self.ms(7.5)

    def released(self):
        assert not self.w.level(1), "the recorder has to let go of the wire within 7.5 ms, and 0.4 ms of tolerance"


async def sdi12(bench):
    # the true 1200 baud on the model with a quick host. This takes 0.4 s, too long for the simulated chip, so there the
    # wire is 100 times as fast, the sensor's times with it
    speed = 100 if bench.grid else 10 if bench.latency else 1
    w = await bench.open(program("sdi12", BAUD=1200 * speed), modes={0: "tri", 1: "pp"}, low=[0])
    code = crc(b"0+3.14", 16, 0x8005, low_first=True)
    code = "".join(chr(0x40 | code >> s & 0x3F) for s in (12, 6, 0))
    dev = Sdi12Sensor(w, "0", {"0!": "0", "?!": "0", "0MC!": "00001", "0D0!": "0+3.14" + code}, speed)
    assert dev.answers["0D0!"] == "0+3.14OqZ"
    seen = 0

    async def ask(text, answer, wake=0):
        nonlocal seen
        w.send([len(text) | wake << 8] + little(text.encode()))
        await w.play(0.2 / speed + 14 * w.latency, until=lambda: len(w.words[0]) >= seen + len(answer))
        assert w.words[0][seen:] == answer
        seen += len(answer)

    good = lambda text: [*text.encode(), 13, 10, 0x100]
    await ask("0!", [0x300])                                 # still asleep
    await ask("0!", good("0"), 1)
    dev.wait = 8.33 - 0.40                                   # the earliest
    await ask("0MC!", good("00001"))
    dev.wait, dev.gap = 15 + 0.40, 1.66                      # the latest, with the longest pauses
    await ask("0D0!", good("0+3.14OqZ"))
    dev.port.wrong, dev.gap = 1, 0
    await ask("?!", [c | 0x80 for c in b"0\r\n"] + [0x200])
    dev.port.wrong = 0
    await ask("1!", [0x300], 1)                              # nobody has this address
    assert dev.calls == ["break", "0!", "0MC!", "0D0!", "?!", "break"] and not await w.flags()
    return w


# -- DSHOT: https://brushlesswhoop.com/dshot-and-bidirectional-dshot/ (the frame 1000001011000110, its inverted variant with
#    the checksum 1001, the groups 11010100101111010110 of an answer, and the coding of 1010...10, are its examples). It names no
#    tolerances. The pulses here have to be right to 2 %, and the answers begin 25 to 35 us after a frame, 2 % slow or fast

class SpeedController:
    """An ESC. Measures every pulse and every bit, checks the checksum and, if the levels are upside down, answers."""
    GROUPS = dict(zip(range(16), (0x19, 0x1B, 0x12, 0x13, 0x1D, 0x15, 0x16, 0x17, 0x1A, 0x09, 0x0A, 0x0B, 0x1E, 0x0D, 0x0E, 0x0F)))

    def __init__(self, w, rate, both):
        self.w, self.rate, self.both, self.frames, self.rises, self.bits = w, rate, both, [], [], []
        self.deaf, self.answers = 0, []
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin or t <= self.deaf or not self.rises and level == self.both:
            return
        bit = w.units(1 / self.rate)
        if level != self.both:
            assert not self.rises or abs((t - self.rises[-1]) / bit - 1) < 0.02, "length of a bit"
            assert self.rises or not self.frames or t - self.over > 1.5 * bit, "pause between two frames"
            self.rises.append(t)
            return
        high = (t - self.rises[-1]) / bit
        self.bits.append(int(high > 0.5625))
        assert abs(high / (0.75 if self.bits[-1] else 0.375) - 1) < 0.02, "length of a pulse"
        if len(self.bits) == 16:
            self.over, frame = self.rises[0] + 16 * bit, "".join(map(str, self.bits))
            self.frames.append(frame)
            self.rises, self.bits = [], []
            groups = [int(frame[i:i + 4], 2) for i in (0, 4, 8, 12)]
            assert groups[0] ^ groups[1] ^ groups[2] ^ groups[3] == 15 * self.both, "checksum"
            if self.answers:
                self.answer(t, *self.answers.pop(0))

    @staticmethod
    def levels(groups):
        """21 bits: a 0, and then a change of level for each 1."""
        out = "0"
        for g in groups:
            out += str(int(out[-1]) ^ int(g))
        return out

    def answer(self, t, value, after, speed, spoil=0):
        w, value = self.w, value << 4 | (value ^ value >> 4 ^ value >> 8) & 15
        self.groups = "".join(f"{self.GROUPS[value >> s & 15]:05b}" for s in (12, 8, 4, 0))
        t += w.units(after)
        for i, b in enumerate(self.levels(self.groups)):
            w.drive(0, int(b) ^ (i == spoil > 0), t)
            t += w.units(0.8 / self.rate / speed)
        w.drive(0, None, t)
        self.deaf = t


async def dshot(bench, rate, both=False):
    w = await bench.open(program("dshot", RATE=rate, BIDIRECTIONAL=int(both)), modes={0: "od" if both else "pp"})
    if not both:
        await w.play(1e-6)
    esc = SpeedController(w, rate, both)
    assert esc.levels("10101010101010101010") == "011001100110011001100"
    if not both:
        w.send([1046 << 1, 2047 << 1 | 1, 0])
        await w.play(3 * 17 / rate + 40e-6 + 3 * w.latency, until=lambda: len(esc.frames) == 3)
        assert esc.frames == ["1000001011000110", "1111111111111111", "0000000000000000"] and not await w.flags()
        return w
    esc.answers = [(0x82C, 30e-6, 1), (0xFFF, 25e-6, 1.02), (0x155, 35e-6, 0.98), (0x82C, 30e-6, 1, 7)]
    for i, (value, answer) in enumerate([(1046, 0x82C), (48, 0xFFF), (2047, 0x155), (100, 0x1000), (0, 0x2000)]):
        w.send([value << 1])
        await w.play(200e-6 + 2 * w.latency, until=lambda: len(w.words[0]) > i)
        assert w.words[0][i:] == [answer]
        assert i or esc.frames == ["1000001011001001"] and esc.groups == "11010100101111010110"
    assert [int(f[:11], 2) for f in esc.frames] == [1046, 48, 2047, 100, 0] and not await w.flags()
    return w


CASES = {"dynamixel": dynamixel, "dynamixel_57600": lambda bench: dynamixel(bench, 57600), "sdi12": sdi12,
         "dshot": lambda bench: dshot(bench, 600000), "dshot_bidirectional": lambda bench: dshot(bench, 600000, True),
         "dshot300_bidirectional": lambda bench: dshot(bench, 300000, True)}
