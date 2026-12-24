# SPDX-License-Identifier: Apache-2.0
"""Debug ports and serial buses. Each judge follows the public description named above it and sees only the wire."""
import struct

from protocols.bench import program
from protocols.devices import UsbHost, usb_crc
from protocols.drawn import crc, little, pulses


async def ask(w, words, count, seconds=3e-3):
    """Sends words to thread 0 and returns those that come back, of which there must be so many."""
    seen = len(w.words[0])
    w.send(words)
    await w.play(seconds + (len(words) + count) * w.latency, until=lambda: len(w.words[0]) >= seen + count)
    assert len(w.words[0]) == seen + count, f"{len(w.words[0]) - seen} words came back, not {count}"
    return w.words[0][seen:]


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


# -- UPDI: https://ww1.microchip.com/downloads/en/DeviceDoc/ATtiny417-814-816-817-DataSheet-DS40002288A.pdf, chapter 33 and
#    table 36-36. The signature 1e 92 20 of the ATtiny417 is in its table 6-4, the revision 2 of UPDI in register STATUSA

class UpdiTarget:
    """An AVR's debug port: off until it is woken up, then it carries out instructions, and after an error it does nothing
    until a BREAK. It answers after its guard time, 1 % faster than it was asked."""
    GUARD = (128, 64, 32, 16, 8, 4, 2)

    def __init__(self, w, memory, baud):
        self.w, self.memory, self.bit, self.on, self.ready, self.log = w, dict(memory), 1 / baud, False, None, []
        self.registers, self.breaks, self.free = {0: 0x20, 1: 0, 2: 0}, 0, 0
        self.port = Uart(w, 0, baud, self.byte, parity=0, stops=2, breaks=self.broke)
        self.port.deaf = 1 << 60                                            # does not listen yet
        self.reset()
        w.watch(self.edge)

    def reset(self):
        self.code, self.data, self.repeat, self.again, self.pointer, self.failed = None, b"", 0, 0, 0, False
        self.synched = False

    def edge(self, w, t, pin, level):
        if pin or self.on:
            return
        if self.ready is None and not level:                                # holds the wire while its clock starts
            self.ready = t + w.units(80e-6)
            w.drive(0, 0, t + w.units(50e-9))
            w.drive(0, None, self.ready)
        elif not level:
            assert 200 <= (t - self.ready) / w.units(1e-6) <= 14000, "time until the first SYNCH"
            self.on, self.port.deaf = True, t
            self.port.edge(w, t, pin, level)

    def broke(self, begin, end):
        assert end - begin >= 12 * self.port.bit, "a BREAK has at least 12 bits"
        self.breaks += 1
        error = self.registers[1]
        self.reset()
        self.registers = {0: 0x20, 1: error, 2: 0}

    def byte(self, value, begin, end):
        if self.failed:
            return
        assert begin - self.free >= self.port.bit, "rest before the direction changes"
        if not self.synched:
            self.synched, self.code, self.data = value == 0x55, None, b""
            if not self.synched:                                            # it cannot tell the bit rate
                self.failed, self.registers[1] = True, 4
            return
        if self.code is None:
            self.code, self.start = value, True
            self.again, self.repeat = self.repeat, 0
        else:
            self.data += bytes([value])
        self.run(end)

    def run(self, t):
        code, data, group = self.code, self.data, self.code >> 5
        wide, size = (code >> 2 & 3) + 1, (code & 3) + 1
        number = int.from_bytes(data, "little")
        if group == 5:                                                      # REPEAT
            if data:
                self.repeat, self.synched = number, False
        elif group == 4:                                                    # LDCS
            self.answer(t, bytes([self.registers[code & 15]]))
            self.registers[1] = 0 if code & 15 == 1 else self.registers[1]
            self.synched = False
        elif group == 6:                                                    # STCS
            if data:
                self.registers[code & 15], self.synched = number, False
        elif group == 0:                                                    # LDS
            if len(data) == wide:
                self.answer(t, bytes(self.memory.get(number + i, 0xFF) for i in range(size)))
                self.synched = False
        elif group == 2:                                                    # STS: the address, then the data
            if len(data) == wide:
                self.answer(t, b"\x40")
            elif len(data) == wide + size:
                self.store(int.from_bytes(data[:wide], "little"), data[wide:])
                self.answer(t, b"\x40")
                self.synched = False
        elif group == 3 and code & 8:                                       # ST to the pointer
            if len(data) == size:
                self.pointer, self.synched = number, False
                self.answer(t, b"\x40")
        elif group == 3:                                                    # ST through the pointer
            if len(data) == size:
                self.store(self.pointer, data)
                self.pointer += size * (code >> 2 & 1)
                self.answer(t, b"\x40")
                self.data, self.again, self.synched = b"", self.again - 1, self.again > 0
        else:                                                               # LD through the pointer, all in one go
            assert group == 1 and code & 12 == 4
            size *= self.again + 1
            self.answer(t, bytes(self.memory.get(self.pointer + i, 0xFF) for i in range(size)))
            self.pointer, self.synched = self.pointer + size, False

    def store(self, address, data):
        self.memory.update({address + i: b for i, b in enumerate(data)})
        self.log.append((address, bytes(data)))

    def answer(self, t, data):
        real = self.port.bit
        self.port.bit = self.w.units(self.bit / 1.01)
        self.free = self.port.say(data, t + self.GUARD[self.registers[2] & 7] * real)
        self.port.bit = real


async def updi(bench):
    # two BREAKs of 24.6 ms on the model, short ones on the simulated chip
    w = await bench.open(program("updi", **({"BREAK": "60us"} if bench.grid else {})), modes={0: "od"})
    avr = UpdiTarget(w, {0x1100: 0x1E, 0x1101: 0x92, 0x1102: 0x20}, 225000)
    SYNCH, WAKE, BREAKS = 1 << 13, 1 << 14, 1 << 15
    say = lambda data, count=0, flags=SYNCH: [len(data) | count << 8 | flags] + little(bytes(data))

    async def expect(words, answer):
        assert await ask(w, words, len(answer), 60e-3 if words[0] & BREAKS else 3e-3) == answer

    await expect(say([0x80], 1, SYNCH | WAKE), [0x20])                         # LDCS STATUSA: revision 2
    # STCS CTRLA: only two bits of guard time from now on. Then ST pointer; REPEAT, three times; and LD *(pointer++): the signature
    await expect(say([0xC2, 6]) + say([0x69, 0x00, 0x11], 1), [0x40])
    await expect(say([0xA0, 2]) + say([0x24], 3), [0x1E, 0x92, 0x20])
    await expect(say([0x44, 0x07, 0x3F], 1) + say([0xA7], 1, 0), [0x40, 0x40]) # STS: the address, and the data
    await expect(say([0x04, 0x07, 0x3F], 1), [0xA7])                           # LDS
    await expect(say([0x69, 0x10, 0x3F], 1), [0x40])
    await expect(say([0xA0, 1]) + say([0x64, 0xFF], 1), [0x40])                # a block of two: REPEAT, ST *(pointer++)
    await expect(say([0x01], 1, 0), [0x40])
    assert avr.log == [(0x3F07, b"\xa7"), (0x3F10, b"\xff"), (0x3F11, b"\x01")]
    avr.port.wrong = 1
    await expect(say([0x04, 0x07, 0x3F], 1), [0x1A7])                          # an answer with a wrong parity bit
    avr.port.wrong = 0
    await expect(say([0x04, 0x07, 0x3F], 1, 0), [0x200])                       # no SYNCH: the chip stops listening
    await expect(say([0x80], 1), [0x200])
    await expect(say([0x81], 1, SYNCH | BREAKS), [0x04])                       # LDCS STATUSB says why
    await expect(say([0x81], 1), [0x00])
    assert avr.breaks == 2 and not await w.flags()
    return w


async def updi_nobody(bench):
    w = await bench.open(program("updi"), modes={0: "od"})
    w.send([1 | 1 << 8 | 3 << 13, 0x80])
    await w.play(1e-3 + 3 * w.latency, until=lambda: w.words[0])
    (_, low, _), = pulses(w, 0)
    assert 0.2e-6 <= low <= 1e-6, "the wake-up pulse, here not lengthened by a chip"
    assert w.words[0] == [0x200] and not await w.flags()
    return w


# -- SWIO, the debug port of the CH32V003: QingKeV2 Microprocessor Debug Manual, chapter 2 and table 3-1,
#    https://www.wch-ic.com/downloads/QingKeV2_Processor_Manual_PDF.html. The word 0x5aa50400 is the example of its section 2.4

class SwioTarget:
    """The port of a chip whose clock T is 2 % off. Takes every pulse for what the manual says and objects to all others."""

    def __init__(self, w, registers):
        self.w, self.registers, self.T, self.bits, self.log = w, registers, w.units(125e-9 * 1.02), None, []
        self.fell = self.rose = self.packet = 0
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin:
            return
        if level:
            low, self.rose = (t - self.fell) / self.T, t
            if low >= 256:
                self.registers[0x7C], self.registers["shadow"], self.bits = 0x00010001, 0, []
            elif self.bits is not None:
                assert 1 <= low <= 4 or 6 <= low <= 64, f"low for {low:.1f} T is neither 1 nor 0"
                self.bits.append(int(low <= 4))
                self.look(t)
            return
        high, self.fell = (t - self.rose) / self.T, t
        if self.bits:                                                       # inside a packet
            assert 1 <= high <= 16, f"high for {high:.1f} T between two bits"
            if len(self.bits) >= 9 and not self.bits[8] and self.output and len(self.bits) < 41:
                if not self.sending >> 40 - len(self.bits) & 1:
                    w.drive(0, 0, t)
                    w.drive(0, None, t + w.units(6.2 * 125e-9 * 1.02))

    @property
    def output(self):
        return self.registers[0x7C] >> 10 & 1

    def look(self, t):
        self.packet += 1
        packet = self.packet
        self.w.later(t + self.w.units(18 * 125e-9 * 1.02), lambda *_: self.stop() if packet == self.packet else None)
        if len(self.bits) == 9:
            self.address = int("".join(map(str, self.bits[1:8])), 2)
            self.sending = self.registers.get(self.address, 0)

    def stop(self):
        """High for 18 T."""
        bits, self.bits = self.bits, []
        assert bits[0] and len(bits) == 41, "a packet has 41 bits, or a parity bit as well, which nobody sends here"
        if bits[8]:
            value = int("".join(map(str, bits[9:])), 2)
            self.log.append((self.address, value))
            if self.address == 0x7E and value >> 16 == 0x5AA5:
                self.registers["shadow"] = value
            elif self.address == 0x7D and value >> 16 == 0x5AA5:            # takes over the bits that are set in both
                self.registers[0x7C] |= value & self.registers["shadow"] & 0x400
            elif self.address != 0x11:
                self.registers[self.address] = value


async def ch32_swio(bench):
    w = await bench.open(program("ch32_swio"), modes={0: "od"})
    chip = SwioTarget(w, {0x11: 0x000C0382, 0x7C: 0})
    words = [0x100, 0x7C, 0xFE, 0x5AA50400, 0xFD, 0x5AA50400, 0x7C, 0x90, 1, 0x84, 0xDEADBEEF, 0x04, 0x11, 0x91, 5, 0x11]
    w.send(words)
    await w.play(1.5e-3 + len(words) * w.latency, until=lambda: len(w.words[0]) == 5)
    assert w.words[0] == [0xFFFFFFFF, 0x00010401, 0xDEADBEEF, 0x000C0382, 0x000C0382]
    assert chip.log == [(0x7E, 0x5AA50400), (0x7D, 0x5AA50400), (0x10, 1), (0x04, 0xDEADBEEF), (0x11, 5)]
    await w.play(5e-6)
    assert not await w.flags()
    return w


# -- C2: "C2 Interface", revision 1.1, and application note AN127, revision 1.1, both of Silicon Laboratories, which gives them out no
#    more to everyone. Read at http://ultimaweb.free.fr/Projet%20Co/Documentation/Appnotes/ as C2specRev1_1.pdf and an127rev1_1.pdf.
#    From them: the device identity 0x04 of the C8051F30x, and the start of a flash read: keys 02 01, command 06, answer 0d

class C2Target:
    """A chip whose own program holds the data pin low outside of frames. It shows the wrong bit until 20 ns after the clock,
    the most that the specification allows, and it is slow to answer: `waits` bits. Its register 0x20 is made up."""

    def __init__(self, w):
        self.w, self.waits, self.resets, self.flash = w, 2, 0, bytes(range(0x40, 0x80))
        self.last = self.fell = self.rose = self.ready = self.busy = 0      # times: last change of data, clock edges and so on
        self.registers, self.clock = {0x00: 0x04, 0x01: 0x03, 0x20: 0x12345678}, 2
        self.reset()
        w.drive(0, 0)
        w.watch(self.edge)

    def reset(self):
        self.address, self.bits, self.out, self.keys, self.command, self.answers = 0, None, None, [], [], []

    def edge(self, w, t, pin, level):
        ns = lambda t: t / w.units(1e-6) * 1000
        if pin == 0:
            self.last = t
        elif pin == 1 and level:
            assert w.ext[0] is None, "both ends drive the data line"
        elif pin == self.clock and not level:
            assert ns(t - self.rose) >= 20, "tCH"
            self.fell = t
        elif pin == self.clock:
            low, self.rose = ns(t - self.fell), t
            if low >= 20000:
                self.reset()
                self.resets, self.ready = self.resets + 1, t + w.units(2e-6)
                w.drive(0, 0, t)
            else:
                assert 20 <= low <= 5000, "tCL"
                self.strobe(t)

    def strobe(self, t):
        w, mine = self.w, self.w.level(1)
        if self.bits is None:                                               # START
            assert self.fell >= self.ready, "tSD"
            assert not mine, "the programmer drives the data line during START"
            self.bits, self.out = [], None
            w.drive(0, None, t)
        elif self.out is None:
            assert mine and t - self.last >= w.units(10e-9), "tDS"
            w.later(t + w.units(10e-9), lambda now: self.hold(t))
            self.bits.append(w.level(0, t))
            self.out = self.decode(t, sum(b << i for i, b in enumerate(self.bits)), len(self.bits))
        else:
            assert not mine, "the programmer drives the data line in the chip's turn or during STOP"
            if self.out:
                bit = self.out.pop(0)
                w.drive(0, 1 - bit, t)
                w.drive(0, bit, t + w.units(20e-9))
            else:                                                           # STOP
                self.bits = None
                w.drive(0, 0, t)

    def hold(self, t):
        assert self.last <= t, "tDH"

    def decode(self, t, value, n):
        """What the chip says once it has all bits of a frame."""
        lowest = lambda v, n: [v >> i & 1 for i in range(n)]
        size = 8 * ((value >> 2 & 3) + 1)
        if value & 3 == 3 and n == 10:
            self.address = value >> 2
            return []
        if value & 3 == 2 and n == 2:                                       # InBusy and OutReady
            return lowest((t < self.busy) << 1 | (t >= self.busy and bool(self.answers)), 8)
        if value & 3 == 1 and n == 4 + size:
            self.write(t, value >> 4)
            return [0] * self.waits + [1]
        if n == 4 and value & 3 == 0:
            data = self.answers.pop(0) if self.address == 0xB4 else self.registers[self.address]
            return [0] * self.waits + [1] + lowest(data, size)

    def write(self, t, value):
        if self.address == 0x02:
            self.keys.append(value)
        elif self.address == 0xB4 and self.keys == [2, 1]:                  # flash block read: 06, address, length
            self.command.append(value)
            self.busy = t + self.w.units(8e-6)
            if self.command == [6]:
                self.answers = [0x0D]
            elif len(self.command) == 4:
                at = self.command[1] << 8 | self.command[2]
                self.answers, self.command = [0x0D, *self.flash[at:at + self.command[3]]], []
        else:
            self.registers[self.address] = value


async def c2(bench):
    w = await bench.open(program("c2"), modes={0: "tri"}, low=[1])
    chip = C2Target(w)
    READ, WRITE, STATUS, SELECT, RESET = 0, 1, 2, lambda address: 3 | address << 2, 1 << 31

    async def poll(mask, wanted):
        for _ in range(9):
            if (await ask(w, [STATUS], 1))[0] & mask == wanted:
                return
        raise AssertionError("the chip stays busy")

    async def put(value):                                                   # the hand-shake of AN127
        assert await ask(w, [WRITE, value], 1) == [1]
        await poll(2, 0)

    async def take():
        await poll(1, 1)
        ready, value = await ask(w, [READ], 2)
        return value

    assert await ask(w, [RESET, READ], 2) == [1, 0x04]                      # after a reset the address is that of the identity
    assert await ask(w, [SELECT(1), READ], 2) == [1, 0x03]
    assert await ask(w, [SELECT(0x20), READ | 3 << 2, READ | 1 << 2], 4) == [1, 0x12345678, 1, 0x5678]
    assert await ask(w, [WRITE | 1 << 2, 0xBEEF, READ | 1 << 2, WRITE | 3 << 2, 0x89ABCDEF], 4) == [1, 1, 0xBEEF, 1]
    assert chip.registers[0x20] == 0x89ABCDEF
    chip.waits = 0
    assert await ask(w, [SELECT(2), WRITE, 2, WRITE, 1], 2) == [1, 1]       # the keys. A real chip then wants 20 ms
    w.send([SELECT(0xB4)])
    await put(6)
    assert await take() == 0x0D
    for value in (0x00, 0x12, 3):
        await put(value)
    assert [await take() for _ in range(4)] == [0x0D, 0x52, 0x53, 0x54]
    chip.waits = 1 << 20                                                    # a chip that never gets ready
    assert await ask(w, [WRITE, 9], 1) == [0]
    chip.waits = 5
    assert await ask(w, [RESET, READ], 2) == [1, 0x04]
    await w.play(3e-6)
    assert chip.resets == 2 and not await w.flags()
    return w


# -- PIC in-circuit serial programming: PIC16F/LF182X/PIC12F/LF1822 Memory Programming Specification, DS41390D,
#    https://ww1.microchip.com/downloads/en/DeviceDoc/41390D.pdf, sections 3.2, 4 and 8. The key and the device ID of the PIC12F1822,
#    10 0111 000 and five bits of revision at address 0x8006, are published there

class PicTarget:
    """A chip that lets the programmer in after the key, and carries out commands. It answers as late as it may."""
    KEY = int("01001101010000110100100001010000", 2)

    def __init__(self, w, slow):
        self.w, self.slow, self.memory, self.log = w, slow, {0x8006: 0b10_0111_000_00101}, []
        self.last = self.rose = self.fell = self.free = 0
        self.mode, self.bits, self.command, self.latch, self.address = "off", [], None, 0, 0
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        ns = lambda t: t / w.units(1e-6) * 1000
        if pin == 0:
            self.last = t
        elif pin == 1 and level:
            assert w.ext[0] is None, "both ends drive the data line"
        elif pin == 3:
            assert w.level(2) == 0 and (level or w.level(0) == 0 and ns(t - max(self.last, self.fell)) >= 100), "TENTS"
            self.mode, self.bits, self.command, self.address = "off" if level else "key", [], None, 0
            self.free = t + w.units(250e-6)                                 # TENTH
        elif pin == 2 and self.mode != "off":
            if level:
                assert ns(t - self.fell) >= 100, "TCKL"
                assert t >= self.free, "a clock too early: TENTH, TDLY, or the chip was still programming"
                self.rose = t
                if self.command in (4, 5) and self.bits:                    # reading: the bit after this edge
                    bit = (self.sent << 1) >> len(self.bits) & 1
                    w.drive(0, 1 - bit, t)
                    w.drive(0, bit, t + w.units(80e-9))
            else:
                assert ns(t - self.rose) >= 100, "TCKH"
                self.fell = t
                self.bit(t)

    def bit(self, t):
        """A falling edge."""
        w = self.w
        if self.command in (4, 5):
            assert not w.level(1), "the programmer drives the data line while it reads"
            self.bits.append(0)
            if len(self.bits) == 1:
                w.drive(0, 1, t)
            elif len(self.bits) == 16:
                w.drive(0, None, t)
                self.done(t)
            return
        assert w.level(1) and t - self.last >= w.units(100e-9), "TDS"
        w.later(t + w.units(100e-9), lambda now: self.hold(t))
        self.bits.append(w.level(0, t))
        value, n = sum(b << i for i, b in enumerate(self.bits)), len(self.bits)
        if self.mode == "key":
            if n == 33:
                self.mode, self.bits = "on" if value & 0xFFFFFFFF == self.KEY else "off", []
                self.free = t + w.units(1e-6)
        elif self.command is None and n == 6:
            self.start(t, value & 31)
        elif self.command is not None and n == 16:
            assert value & 0x8001 == 0, "data has a zero at each end"
            self.latch = value >> 1
            self.done(t)

    def hold(self, t):
        assert self.last <= t, "TDH"

    def done(self, t, busy=0.0):
        self.command, self.bits, self.free = None, [], t + self.w.units(1e-6 + busy)

    def start(self, t, command):
        self.log.append(command)
        self.done(t)
        if command == 0:
            self.address = 0x8000
        if command in (0, 2, 3, 4, 5):
            self.command, self.sent = command, self.memory.get(self.address, 0x3FFF)
        elif command == 0x06:
            self.address += 1
        elif command == 0x16:
            self.address = 0
        elif command == 0x08:                                               # programs the latches, up to 2.5 ms
            self.memory[self.address] = self.memory.get(self.address, 0x3FFF) & self.latch
            self.done(t, self.slow)
        elif command == 0x09:                                               # erases, up to 5 ms
            self.memory = {a: v for a, v in self.memory.items() if a >= 0x8000}
            self.done(t, 2 * self.slow)
        else:
            raise AssertionError(f"command {command:#x}")


async def pic_icsp(bench):
    w = await bench.open(program("pic_icsp"), modes={0: "tri", 3: "od"}, low=[1, 2])
    slow = 200e-6 if bench.grid else 2.5e-3                                 # on the simulated chip, the flash is fast
    pic, ENTER, LEAVE = PicTarget(w, slow), 0x40, 0x80
    pause = int(slow / 68e-6) + 1
    LOAD, READ, NEXT, HOME, WRITE, ERASE = lambda v: 0x02 | v << 8, 0x04, 0x06, 0x16, 0x08 | pause << 24, 0x09 | 2 * pause << 24
    (word,) = await ask(w, [ENTER, 0x00 | 0x3FFF << 8] + 6 * [NEXT] + [READ], 1)
    assert word >> 5 == 0b10_0111_000 and word & 31 == 5, "device ID"
    words = [HOME, LOAD(0x2A5C), WRITE, NEXT, LOAD(0x0001), WRITE, HOME, READ, NEXT, READ, NEXT, READ]
    assert await ask(w, words, 3, 10e-3) == [0x2A5C, 0x0001, 0x3FFF]
    assert await ask(w, [LEAVE, ENTER, READ, ERASE, READ], 2, 10e-3) == [0x2A5C, 0x3FFF]
    w.send([LEAVE])
    await w.play(10e-6 + 2 * w.latency)
    assert w.level(3) == 1 and not w.level(1) and pic.log.count(8) == 2 and not await w.flags()
    return w


# -- Spy-Bi-Wire: "MSP430 Programming With the JTAG Interface", https://www.ti.com/lit/ug/slau320aj/slau320aj.pdf, sections 2.2.2,
#    2.2.3 and 2.3.1. From there: the shift of 0x158b with 0x55aa coming back (figure 2-4), that of 0x12568 (figure 2-5), and the
#    identity 0x91 of the MSP430FR5739 (table 2-16). Times: data sheet of the MSP430F5529, https://www.ti.com/lit/ds/symlink/msp430f5529.pdf

class SbwTarget:
    """The two-wire logic and the JTAG state machine behind it."""
    # state: where a TMS of 0 leads, and where a 1 does
    STEP = {"reset": ("idle", "reset"), "idle": ("idle", "select dr"),
            "select dr": ("capture dr", "select ir"), "select ir": ("capture ir", "reset")}
    for x in ("dr", "ir"):
        STEP |= {f"capture {x}": (f"shift {x}", f"exit1 {x}"), f"shift {x}": (f"shift {x}", f"exit1 {x}"),
                 f"exit1 {x}": (f"pause {x}", f"update {x}"), f"pause {x}": (f"pause {x}", f"exit2 {x}"),
                 f"exit2 {x}": (f"shift {x}", f"update {x}"), f"update {x}": ("idle", "select dr")}

    def __init__(self, w, registers):
        self.w, self.registers, self.on, self.slot, self.state, self.code = w, registers, False, 0, "pause dr", 0xFF
        self.fell = self.rose = self.changed = self.lows = 0
        self.ones, self.resets, self.chain = 0, [], []
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        us = lambda t: t / w.units(1e-6)
        if pin == 0:
            self.changed = t
        elif pin == 1 and level:
            assert w.ext[0] is None, "both ends drive the data line"
        elif pin == 2 and level:
            low, self.rose = us(t - self.fell), t
            if low >= 100:
                self.on, self.slot = True, -1                               # the next clock chooses the mode
                return
            assert self.on and 0.025 <= low <= 7, f"the clock was low for {low:.2f} us"
            if self.slot == 2:
                w.drive(0, None, t)
                self.clock()
            self.slot = (self.slot + 1) % 3
        elif pin == 2:
            self.fell = t
            if not self.on:
                return
            assert us(t - self.rose) >= (1 if self.slot < 0 else 0.025), "clock high"
            if self.slot < 2:                                               # no times given for the data: 20 ns before
                assert w.level(1) and us(t - self.changed) >= 0.02, "the programmer sends in this slot"
                bit = w.level(0, t)
                assert self.slot >= 0 or bit, "four wires chosen"
                if self.slot == 0:
                    self.tms = bit
                elif self.slot == 1:
                    self.tdi = bit
            else:
                assert not w.level(1), "the programmer must let the data line go for TDO"
                w.drive(0, self.chain[0] if self.state[:5] == "shift" else 1, t + w.units(25e-9))
            w.later(t + w.units(100e-6), lambda now: self.off(t))

    def off(self, fell):
        if self.fell == fell and not self.w.level(2):
            self.on, self.state = False, "pause dr"                         # anything but reset, for the programmer to do

    def clock(self):
        """The end of the three slots: one clock of JTAG."""
        before, after = self.state, self.STEP[self.state][self.tms]
        self.ones = self.ones + 1 if self.tms else 0
        if after == "reset" and self.ones >= 6:
            self.resets.append(self.ones)
        if "idle" in (before, after):
            assert self.tdi, "TDI is the clock of the CPU in this state"
        if before == "capture ir":                                          # the identity, highest bit first
            self.chain = [0x91 >> i & 1 for i in range(7, -1, -1)]
        elif before == "capture dr":
            size, value = self.registers.get(self.code, (1, 0))
            self.chain = [value >> i & 1 for i in range(size - 1, -1, -1)]
        elif before[:5] == "shift":
            self.chain = self.chain[1:] + [self.tdi]
        elif before == "update ir":                                         # came in lowest bit first
            self.code = sum(b << i for i, b in enumerate(self.chain))
        elif before == "update dr" and self.code in self.registers:
            self.registers[self.code] = len(self.chain), int("".join(map(str, self.chain)), 2)
        self.state = after


async def spy_bi_wire(bench):
    w = await bench.open(program("spy_bi_wire"), modes={0: "tri"}, low=[1, 2])
    ADDRESS, DATA, CAPTURE, BYPASS = 0x83, 0x41, 0x14, 0xFF                 # table 2-5
    # the address register gives its bits 15 to 0 first and 19 to 16 last
    chip = SbwTarget(w, {ADDRESS: (20, 0x55AAA), DATA: (16, 0x55AA), CAPTURE: (16, 0x0301)})
    code = lambda value: [0x40 | 8, int(f"{value:08b}"[::-1], 2)]
    assert await ask(w, [0x100, *code(CAPTURE), 16, 0], 2) == [0x91, 0x0301]
    assert await ask(w, [*code(DATA), 16, 0x158B], 2) == [0x91, 0x55AA]
    assert await ask(w, [*code(ADDRESS), 20, 0x12568], 2) == [0x91, 0x55AAA]
    assert await ask(w, [*code(BYPASS), 32, 0x89ABCDEF], 2) == [0x91, 0x89ABCDEF >> 1]
    await w.play(10e-6)
    assert chip.registers[DATA] == (16, 0x158B) and chip.registers[ADDRESS] == (20, 0x12568) and chip.state == "idle"
    assert await ask(w, [0x200, 0x100, *code(BYPASS)], 1) == [0x91]         # off, and on again
    w.send([0x200])
    await w.play(130e-6 + w.latency)
    assert not chip.on and chip.resets == [6, 6] and w.level(0) and not await w.flags()
    return w


# -- CryptoAuthentication's single wire: ATSHA204A data sheet, DS40002025A, sections 5, 7.3 and 8.1,
#    https://ww1.microchip.com/downloads/en/DeviceDoc/ATSHA204A-Data-Sheet-40002025A.pdf. The answer 04 11 33 43 after a wake-up is
#    the example of its table 5-3, and 01 23 are the first two bytes of every serial number

class CryptoChip:
    """An ATSHA204A that only knows Read, and only the serial number. slow: its own pulses are as long as they may be, or as short."""

    def __init__(self, w, high, busy):
        self.w, self.high, self.busy, self.slow, self.spoil, self.awake = w, high, busy, True, 0, False
        self.fell = self.rose = self.start = self.ready = self.quiet = 0    # ready: may be spoken to. quiet: talks itself until then
        self.second, self.bits, self.flag, self.log, self.answer = False, [], None, [], b""
        w.watch(self.edge)

    @staticmethod
    def block(data):
        data = bytes([len(data) + 3]) + data
        check = int(f"{crc(data, 16, 0x8005, low_first=True):016b}"[::-1], 2)
        return data + check.to_bytes(2, "little")

    def edge(self, w, t, pin, level):
        us = lambda t: t / w.units(1e-6)
        if pin or t < self.quiet:
            return
        if level:
            low, self.rose = us(t - self.fell), t
            if not self.awake:
                if low >= 60:
                    self.awake, self.ready = True, t + w.units(self.high)
                    self.bits, self.flag, self.answer = [], None, self.block(b"\x11")
            else:
                assert 4.10 <= low <= 4.56, f"low for {low:.2f} us: tSTART, tZLO, or a wake-up of a chip that is awake"
            return
        self.fell = t
        if not self.awake:
            return
        if us(t - self.start) < 30:
            assert 4.10 <= us(t - self.rose) <= 4.56 and not self.second, "tZHI"
            self.second = True
        else:
            assert us(t - self.start) >= 37 and t >= self.ready, "tBIT, tWHI, tEXEC, or the rest after an answer"
            self.start, self.second = t, False
            w.later(t + w.units(30e-6), lambda now: self.bit(t))

    def bit(self, start):
        self.bits.append(int(not self.second))
        if len(self.bits) % 8:
            return
        data = bytes(sum(b << i for i, b in enumerate(self.bits[k:k + 8])) for k in range(0, len(self.bits), 8))
        if self.flag is None:
            self.bits = []
            assert data[0] in (0x77, 0x88, 0xBB, 0xCC), "not a flag"
            if data[0] == 0x77:
                self.flag = 0x77
            elif data[0] == 0x88:
                self.say(start)
            else:
                self.awake = False
            self.log.append(data[0])
        elif len(data) == data[0]:
            self.bits, self.flag = [], None
            right = data == self.block(data[1:-2])
            self.answer = self.block(b"\xff" if not right else b"\x01\x23\x0a\x5c" if data[1:-2] == b"\x02\0\0\0" else b"\x03")
            self.ready = start + self.w.units(self.busy)

    def say(self, start):
        pulse, step, turn = (8.6e-6, 78e-6, 131e-6) if self.slow else (4.6e-6, 41e-6, 64e-6)
        u, t = self.w.units, start + self.w.units(turn)
        data = self.answer[:-1] + bytes([self.answer[-1] ^ self.spoil])
        for b in data:
            for i in range(8):
                self.w.drive(0, 0, t)
                self.w.drive(0, None, t + u(pulse))
                if not b >> i & 1:
                    self.w.drive(0, 0, t + 2 * u(pulse))
                    self.w.drive(0, None, t + 3 * u(pulse))
                t += u(step)
        self.quiet, self.ready = t, t + u(93e-6)


async def swi_atmel(bench):
    high = 200e-6 if bench.grid else 2.5e-3                                 # the simulated chip does not wait so long
    w = await bench.open(program("swi_atmel", WAKE_HIGH=f"{high * 1.04e6:.0f}us"), modes={0: "od"})
    chip = CryptoChip(w, high, 0)
    assert chip.block(b"\x11") == bytes.fromhex("04 11 33 43")
    WAKE, FETCH, SLEEP = 0, 0x88, 0xCC
    assert await ask(w, [WAKE, FETCH], 2, 8e-3) == [0x11, 0x100]
    chip.slow, chip.spoil = False, 0x10
    assert await ask(w, [FETCH], 2) == [0x11, 0x101]
    assert await ask(w, [SLEEP, FETCH], 1) == [0x200]
    assert chip.log == [0x88, 0x88, 0xCC] and not await w.flags()
    return w


async def swi_atmel_read(bench):
    """Reads the first word of the configuration, which is in every chip."""
    high, busy = (200e-6, 400e-6) if bench.grid else (2.5e-3, 4e-3)
    w = await bench.open(program("swi_atmel", WAKE_HIGH=f"{high * 1.04e6:.0f}us"), modes={0: "od"})
    chip = CryptoChip(w, high, busy)
    chip.slow = False
    pause = int(busy / 273e-6) + 1
    assert await ask(w, [0, 0x77 | 4 << 8 | pause << 24, 0x00000002, 0x88], 5, 20e-3) == [0x01, 0x23, 0x0A, 0x5C, 0x100]
    w.send([0xBB])
    await w.play(0.5e-3 + w.latency)
    assert not chip.awake and not await w.flags()
    return w


# -- Sensirion SHT1x: data sheet, version 5, section 3 and table 3,
#    https://sensirion.com/media/documents/BD45ECB5/61642783/Sensirion_Humidity_Sensors_SHT1x_Datasheet.pdf, and the application note
#    "CRC Checksum Calculation", https://sensirion.com/media/documents/1B24FE07/6167DA16/ (Sensirion_AppNotes_..._CRC_Calculation.pdf).
#    From the note: humidity 0931 has the checksum 1a, and a status register of 01 the checksum 3d

class HumiditySensor:
    """Starts in the middle of a command that somebody broke off. Puts its data out 250 ns after the clock has gone low."""

    def __init__(self, w, takes):
        self.w, self.takes, self.status, self.value, self.spoil, self.log = w, takes, 0, 0x0931, 0, []
        self.bits, self.start, self.out = [0, 0, 0], 0, []
        self.data = self.fell = self.rose = self.ready = self.ones = self.moved = 0
        self.state = "command"
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        ns = lambda t: t / w.units(1e-6) * 1000
        if pin == 0:
            self.data, mine = t, ns(abs(t - self.moved)) < 5                 # moved: when the sensor itself last did
            if w.level(1) and not mine:                                # only a transmission start does that
                assert self.start == (3 if level else 0) and self.state == "idle", "data changes while the clock is high"
                self.start = 1
                if level:                                                   # 4: the clock is still high
                    self.state, self.bits, self.start = "command", [], 4
            elif not mine:
                assert ns(t - self.fell) >= 15, "THO"
        elif pin == 1 and level:
            assert ns(t - self.fell) >= 100 and ns(t - self.rose) >= 1000, "TSCKL, FSCK"
            self.rose = t
            self.start = 3 if self.start == 2 else 0
            if not self.start:
                assert ns(t - self.data) >= 150, "TSU"
                self.ones = self.ones + 1 if w.level(0) else 0
        elif pin == 1:
            assert ns(t - self.rose) >= 100, "TSCKH"
            self.fell = t
            if self.start == 4:
                self.start = 0
            elif self.start:
                assert self.start == 1, "transmission start"
                self.start = 2
            elif self.ones >= 9:
                self.state = "idle"
                self.put(None)
            else:
                self.clock(t, w.level(0))

    def put(self, bit):
        """The data line from TV on: None lets it go."""
        def now(t):
            self.moved = t
            self.w.drive(0, 0 if bit == 0 else None, t)
        self.w.later(self.fell + self.w.units(250e-9), now)

    def clock(self, t, bit):
        """The clock has gone low, and `bit` was on the wire."""
        assert t >= self.ready, "a clock before the data is ready"
        if self.state in ("command", "status"):
            self.bits.append(bit)
            if len(self.bits) == 8:
                self.byte = int("".join(map(str, self.bits)), 2)
                self.known = self.state == "status" or self.byte in (3, 5, 6, 7, 0x1E)
                self.put(0 if self.known else None)
            elif len(self.bits) == 9:
                self.put(None)
                state, self.state, self.bits = self.state, "idle", []
                if self.known:
                    self.log.append(self.byte)
                    self.carry_out(t, state)
        elif self.state == "out":
            self.bits.append(bit)
            if len(self.bits) % 9 == 8:
                self.put(None)                                              # the controller acknowledges
            elif len(self.bits) % 9 == 0 and (bit or not self.out):
                self.state = "idle"
                self.put(None)
            else:
                self.put(self.out.pop(0))

    def carry_out(self, t, state):
        if state == "status":
            self.status = self.byte
        elif self.byte == 6:
            self.state = "status"
        elif self.byte == 0x1E:
            self.status, self.ready = 0, t + self.w.units(11e-3)
        else:
            data = bytes([self.status]) if self.byte == 7 else self.value.to_bytes(2, "big")
            start = int(f"{self.status & 15:04b}"[::-1], 2) << 4
            check = int(f"{crc(bytes([self.byte]) + data, 8, 0x31, start):08b}"[::-1], 2) ^ self.spoil
            self.state, self.bits = "out", []
            self.out = [b >> i & 1 for b in data + bytes([check]) for i in range(7, -1, -1)]
            if self.byte == 7:
                self.put(self.out.pop(0))
            else:                                                           # pulls the line low when it is ready, which is also bit 15
                self.ready = t + self.w.units(self.takes)
                self.out.pop(0)
                self.w.later(self.ready, self.finished)

    def finished(self, t):
        self.fell = t - self.w.units(250e-9)
        self.put(0)


async def sht1x(bench):
    w = await bench.open(program("sht1x"), modes={0: "od"}, low=[1])
    sensor = HumiditySensor(w, 100e-6 if bench.grid or w.latency else 80e-3) # 80 ms is the most for 12 bits
    assert await ask(w, [0x05], 1, 90e-3) == [0x0931]
    assert await ask(w, [0x06 | 0x01 << 24, 0x07 | 0x80 << 8], 2) == [0, 0x01]
    sensor.value, sensor.takes = 0x0431, 100e-6
    assert await ask(w, [0x05 | 0x80 << 8], 1) == [0x0431]
    sensor.spoil = 0x20
    assert await ask(w, [0x03 | 0x80 << 8], 1) == [0x10431]
    assert await ask(w, [0x1F], 1) == [0x20000]                             # no such command
    sensor.spoil = 0
    assert await ask(w, [0x1E], 1) == [0] and sensor.status == 0
    if not bench.grid:                                                      # the simulated chip does not wait 11 ms for this
        assert await ask(w, [0x03], 1, 20e-3) == [0x0431]
    assert sensor.log[:7] == [5, 6, 1, 7, 5, 3, 0x1E] and not await w.flags()
    return w


async def sht1x_stuck(bench):
    """A sensor that acknowledges and then never finishes."""
    w = await bench.open(program("sht1x", LONG="50us"), modes={0: "od"}, low=[1])
    HumiditySensor(w, 1e-3)
    assert await ask(w, [0x05], 1) == [0x40000]
    assert not await w.flags()
    return w


# -- TX-2B and RX-2B: data sheet of Silan Semiconductors, revision 1.0, "Code format" on pages 5 and 6 and the decoding tolerance of
#    20 % on page 3, https://www.hobbielektronika.hu/forum/getfile.php?id=41350. Realtek's own sheet of the TX2 and RX2 has no such
#    page. The numbers of pulses for each function are those of its table

async def rc_tx2(bench):
    unit = 5e-6 if bench.grid else 100e-6 if bench.latency else 500e-6      # 100 times as fast on the simulated chip
    w = await bench.open(program("rc_tx2", UNIT=f"{unit * 1e6:.0f}us"), modes={1: "in"}, low=[0, 1])
    FORWARD, TURBO, RIGHT, END = 10, 22, 64, 4
    await w.play(20e-6)
    begin = w.now
    assert not w.level(0)
    w.send([FORWARD | 2 << 8, END | 1 << 8])
    await w.play((2 * (16 + 20) + 16 + 8 + 4) * unit + 4 * w.latency)
    wave = [(t / w.units(unit), level) for t, level in w.wave[0] if t >= begin]
    edges = [(b, level) for (_, before), (b, level) in zip([(0, 0)] + wave, wave) if before != level]
    assert edges[0][1] == 1 and edges[-1][1] == 0
    times = [b - a for (a, _), (b, _) in zip(edges, edges[1:])]             # high, low, high and so on, the last low left out
    pulses_sent = ""
    for high, low in zip(times[::2], times[1::2] + [1]):
        between = low > 1 and pulses_sent.count("S") == 19                  # the host may be late with its second word
        assert abs(low - 1) < 0.01 or between, "low part"
        assert abs(high - 1) < 0.01 or abs(high - 3) < 0.01, f"high for {high:.2f} units"
        pulses_sent += "L" if high > 2 else "S"
    assert pulses_sent == 2 * ("LLLL" + 10 * "S") + "LLLL" + 4 * "S"

    def transmit(t, speed, *counts):
        """What a transmitter sends whose oscillator is off."""
        for n in counts:
            for high in 4 * [3] + n * [1]:
                w.drive(1, 1, w.units(t))
                w.drive(1, 0, w.units(t + high * unit / speed))
                t += (high + 1) * unit / speed
        return t

    now = lambda: w.now / w.units(1e-3) * 1e-3
    for speed, function in (1.0, RIGHT), (0.8, TURBO), (1.2, FORWARD):
        t = now() + 5 * unit
        seen = len(w.words[1])
        end = transmit(t, speed, TURBO, function, END)
        await w.play(end - now() + 5 * unit + 3 * w.latency)
        assert w.words[1][seen:] == [TURBO, function, 0x100 | END], f"speed {speed}"
    seen = len(w.words[1])                                                  # three long pulses are no start, nor is a pulse of 1 ms
    t = now() + 5 * unit
    for high in 3 * [3] + 10 * [1] + [3, 2, 3, 3] + 10 * [1]:
        w.drive(1, 1, w.units(t))
        w.drive(1, 0, w.units(t + high * unit))
        t += (high + 1) * unit
    await w.play(t - now() + 5 * unit + 3 * w.latency)
    assert len(w.words[1]) == seen and not await w.flags() and not await w.flags(1)
    return w


# -- USB at full speed: Universal Serial Bus Specification 2.0, https://www.pjrc.com/tmp/usb20.pdf (a copy of the one at usb.org):
#    7.1.7.5 reset, 7.1.9 bit stuffing, 7.1.11 data rate, 7.1.18.1 the pause between packets, chapters 8 and 9 packets and requests

class FastUsbHost(UsbHost):
    """The computer of the low-speed mouse at 12 Mbit/s. There D+ and D- change places, and a start of frame takes the place of
    the keep-alive signal."""

    def __init__(self, world, transfers, rate=12e6, gap=3):
        super().__init__(world, [], rate, dp=2, dm=0, gap=gap)
        self.theirs, self.frame = world.units(1 / 12e6), 0x7F5
        self.more(*transfers)

    def _next(self, t):
        while self.todo and self.todo[0] == ("alive",):
            self.todo.pop(0)
            self.frame = self.frame + 1 & 0x7FF
            t = self._packet(t + self.gap * self.bit, (0xA5, 8), (self.frame, 11), (usb_crc((self.frame, 11), 5, 5), 5))
        super()._next(t)

    async def silent(self, *packets):
        """Sends packets that must stay without an answer, each a list of (value, bits), and listens for 30 bits after them."""
        w = self.w
        t = w.now + w.units(1e-6)
        for parts in packets:
            t = self._packet(int(t) + self.gap * self.bit, *parts)
        await w.play((t - w.now) / w.units(1) + 30 / 12e6)
        late = [x for pin in (0, 2) for x, _ in w.wave[pin] if x > t + self.bit / 2]
        assert not late, "an answer that nobody asked for"


def usb_token(name, address, endpoint=0, flip=0):
    what = (address | endpoint << 7, 11)
    return [(name, 8), what, (usb_crc(what, 5, 5) ^ flip, 5)]


def usb_data(name, data, flip=0):
    return [(name, 8), *((b, 8) for b in data), (usb_crc(data, 16, 0x8005) ^ flip, 16)]


async def usb_fs(bench, rate=12e6, gap=3):
    """A computer finds the mouse, gives it an address, reads what it is and asks for movements. In between it talks to other
    devices and sends damaged packets."""
    w = await bench.open(program("usb_fs"), modes={0: "tri", 2: "tri"}, low=[2])
    SETUP, IN, OUT, DATA0, DATA1 = 0x2D, 0x69, 0xE1, 0xC3, 0x4B
    ask = lambda number, length, kind=0x80: ("control", struct.pack("<BBHHH", kind, 6, number, 0x409 if number >> 8 == 3 else 0, length))
    plain = lambda kind, code, value=0, length=0: ("control", struct.pack("<BBHHH", kind, code, value, 0, length))
    host = FastUsbHost(w, [
        ("reset",), ("alive",), ask(0x100, 64), ("reset",), plain(0, 5, 42), ("alive",), ask(0x100, 18), ask(0x200, 9),
        ask(0x200, 255), ask(0x300, 255), ask(0x301, 255), plain(0, 9, 1), plain(0x21, 10), ask(0x2200, 50, 0x81), ask(0x600, 10),
        plain(0x80, 0, 0, 2), ("alive",), ("interrupt", 1, None)], rate, gap)
    await w.play(2e-3, until=lambda: host.done)
    assert host.done, (host.stage, len(host.results))
    answers = [r for r in host.results if r is not None]
    first, address, device, short, config, languages, name, _, _, usage, unknown, status, idle = answers
    assert first == device and len(device) == 18 and device[:2] == b"\x12\x01" and address == b""
    assert len(config) == 34 == int.from_bytes(config[2:4], "little") and short == config[:9]
    assert languages == b"\x04\x03\x09\x04" and name[2:].decode("utf-16le") == "Vernier" and name[0] == len(name)
    assert usage[:2] == b"\x05\x01" and usage[-1] == 0xC0 and len(usage) == 50 == config[25]
    assert (unknown, status, idle) == ("stall", b"\0\0", "nak")

    request = ask(0x100, 18)[1]
    await host.silent(usb_token(SETUP, 42), usb_data(DATA0, request, flip=0x100))          # a wrong checksum in the data
    await host.silent(usb_token(SETUP, 42, flip=4), usb_data(DATA0, request))              # and in the token
    await host.silent(usb_token(SETUP, 43), usb_data(DATA0, request))                      # another device, and another endpoint
    await host.silent(usb_token(OUT, 42), usb_data(DATA1, b"", flip=1))
    await host.silent(usb_token(IN, 0))
    await host.silent(usb_token(IN, 42, 2))
    await host.silent(usb_token(OUT, 7), usb_data(DATA0, bytes(40) + b"\xff" * 8 + bytes(range(16))))
    seen = len(host.results)
    host.more(ask(0x100, 18), ("alive",), ("interrupt", 1, None))                           # and it still works
    await w.play(300e-6, until=lambda: host.done)
    assert host.results[seen:] == [device, "nak"]

    for buttons, x, y in ((1, 5, -3), (0, -120, 100), (7, -1, -1)):
        report = bytes([buttons, x & 255, y & 255])
        w.send([int.from_bytes(report, "little")], thread=2)
        await w.play(10e-6 + 4 * w.latency)
        if x == y:                                                                         # asked for twice without a good ACK
            for answer in (0xD3, 8), None:
                end = host._packet(int(w.now) + w.units(1e-6), *usb_token(IN, 42, 1))
                if answer:                                                                 # the report takes 65 bits and 6 before it
                    host._packet(end + 76 * host.bit, answer)
                await w.play(14e-6)
        host.more(("alive",), ("interrupt", 1, 8), ("interrupt", 1, None))
        await w.play(200e-6, until=lambda: host.done)
        assert host.results[-2:] == [report, "nak"]
    host.more(("reset",), ask(0x100, 18))                                                  # back to address 0
    await w.play(100e-6, until=lambda: host.done)
    assert host.results[-1] == device
    for thread in range(4):                                                                # the long packet for others floods thread 0
        assert not await w.flags(thread) - ({"lost"} if thread == 0 else set())
    return w


CASES = {"dynamixel": dynamixel, "dynamixel_57600": lambda bench: dynamixel(bench, 57600), "sdi12": sdi12,
         "updi": updi, "ch32_swio": ch32_swio, "c2": c2, "pic_icsp": pic_icsp,
         "spy_bi_wire": spy_bi_wire, "swi_atmel": swi_atmel, "swi_atmel_read": swi_atmel_read,
         "sht1x": sht1x, "sht1x_stuck": sht1x_stuck, "rc_tx2": rc_tx2, "usb_fs": usb_fs,
         "updi_nobody": updi_nobody,
         "dshot": lambda bench: dshot(bench, 600000), "dshot_bidirectional": lambda bench: dshot(bench, 600000, True),
         "dshot300_bidirectional": lambda bench: dshot(bench, 300000, True)}
