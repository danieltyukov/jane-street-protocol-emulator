# SPDX-License-Identifier: Apache-2.0
"""Vehicles, machines and measuring instruments. Each judge follows the public description named above it and sees only the wire."""
from datetime import datetime, timedelta

from protocols.bench import program
from protocols.devices import level_at
from protocols.drawn import big, little, pulses


def highs(w, pin, start=0.0):
    """Every high part of the wire that begins at `start` or later and has ended: when it rose and when it fell, in seconds."""
    wave = [(t / w.units(1), v) for t, v in w.wave[pin]]
    return [(t, end) for (t, v), (end, _) in zip(wave, wave[1:]) if v and t >= start]


def bits_of(value, count):
    """The highest bit first."""
    return [value >> i & 1 for i in reversed(range(count))]


def remainder(bits, width, poly, start=0):
    """A checksum as the descriptions define it: what is left of the bits after division by the polynomial."""
    left = start
    for bit in bits:
        left = left << 1 ^ (poly if left >> width - 1 ^ bit else 0)
        left &= (1 << width) - 1
    return left


def near(value, wanted, share):
    """Within a share of what is wanted."""
    return abs(value - wanted) <= share * wanted


# -- ARINC 429: https://altadt.com/download/arinc-tutorial-and-reference (pages 3 to 6, with the table of tolerances) and
#    https://en.wikipedia.org/wiki/ARINC_429 (the order of the bits, and a word with label 260 that is printed bit by bit)

def arinc_words(w, rate, start):
    """A receiver of the bipolar signal: a pulse on either wire is a bit, four bit times of 0 V end a word."""
    bit = 1 / rate
    pulses = sorted([(*p, 1) for p in highs(w, 0, start)] + [(*p, 0) for p in highs(w, 1, start)])
    words = [[]]
    for (rise, fall, level), after in zip(pulses, pulses[1:] + [None]):
        assert near(fall - rise, bit / 2, 0.05), "time X"
        words[-1].append((rise, level))
        if after:
            assert after[0] >= fall, "both wires at once"
            if after[0] - fall > bit:
                assert after[0] - rise >= 5 * bit - w.grid - 1e-9, "a gap of four bits"
                words.append([])
            else:
                assert near(after[0] - rise, bit, 0.025), "time Y"
    for word in words:
        assert len(word) == 32 and near(word[31][0] - word[0][0], 31 * bit, 0.01), "bit rate"
        assert sum(level for _, level in word) % 2, "odd parity"
    return [[level for _, level in word] for word in words]


async def arinc429(bench, rate=100000):
    w = await bench.open(program("arinc429", RATE=rate))
    await w.play(20e-6)
    start = w.now / w.units(1)
    assert not w.level(0) and not w.level(1), "0 V between words"
    printed = "1 00 1000110001100010001 00 00001101".replace(" ", "")          # bit 32 first, bit 1 last
    word = int(printed, 2) & 0x7FFFFF00 | 0o260                               # the parity bit is left to the chip
    more = [0x60000000 | 12345 << 10 | 0o203, 0o012 | 1 << 8] if rate > 50000 else []
    w.send([word] + more)
    await w.play((1 + len(more)) * (37 / rate + 2 * w.latency) + 40e-6)
    got = arinc_words(w, rate, start)
    assert "".join(map(str, got[0]))[::-1] == printed
    if more:
        assert got[1][:8] == [1, 0, 0, 0, 0, 0, 1, 1] and got[1][29:31] == [1, 1], "label 203 with its highest bit first"
        assert sum(b << i for i, b in enumerate(got[1][10:29])) == 12345
        assert got[2] == [0, 0, 0, 0, 1, 0, 1, 0, 1] + [0] * 23, "label 012, which the description spells out, and parity 0"
    assert len(got) == 1 + len(more) and not await w.flags()
    return w


# -- SENT: https://onlinedocs.microchip.com/oxy/GUID-D6315DA4-4399-4D39-80F4-F1F66A173640-en-US-4/GUID-79285F85-F266-4CB4-95E2-A8EE7485EACC.html
#    (the frame in ticks), https://www.ti.com/lit/pdf/sprab22 (tolerances; the standard itself, SAE J2716, is not public) and
#    https://www.allegromicro.com/-/media/files/application-notes/an296177-crc-algorithms-in-sensor-communication.pdf (table 18)

SENT_CHECKSUMS = {0x53E53E: 0xF, 0x748748: 0x3, 0x4AC4AC: 0xA, 0x78F78F: 0x5, 0x91D91D: 0x6, 0x000000: 0x5}      # as printed there


def sent_frames(w, pause):
    """An engine controller: measures the first pulse of a frame, and the others in 56ths of it. Returns every finished frame as
    status, data and length in seconds."""
    falls, frames, before = [(low + high, low) for _, low, high in pulses(w, 0)], [], None
    for k in range(0, len(falls) - 9 - pause, 9 + pause):
        whole = falls[k:k + 9 + pause]
        sync = whole[0][0]
        tick = sync / 56
        assert near(tick, 3e-6, 0.2) and (not before or near(sync, before, 1 / 64)), "calibration pulse"
        before = sync
        ticks = [length / tick for length, _ in whole]
        assert all(abs(t - round(t)) < 0.1 for t in ticks) and all(near(low / tick, 5, 0.02) for _, low in whole)
        nibbles = [round(t) - 12 for t in ticks[1:9]]
        assert all(0 <= n <= 15 for n in nibbles), "12 to 27 ticks"
        assert not pause or 12 <= round(ticks[9]) <= 768, "pause pulse"
        data = sum(n << 20 - 4 * i for i, n in enumerate(nibbles[1:7]))
        assert nibbles[7] == SENT_CHECKSUMS[data], "checksum"
        frames.append((nibbles[0], data, sum(length for length, _ in whole)))
    return frames


async def sent(bench, frame=0):
    w = await bench.open(program("sent", FRAME=frame))
    told = [(0x0, 0x53E53E), (0x8, 0x748748)] if frame else [(0x0, 0x53E53E), (0x8, 0x748748), (0x3, 0x91D91D)]
    for status, data in told:
        await w.store([status << 24 | data])
        await w.play(0.95e-3 if frame else 0.7e-3)
    await w.play(0.85e-3 if frame else 0.65e-3)
    frames = sent_frames(w, bool(frame))
    order = [f for i, f in enumerate(frames) if not i or f[:2] != frames[i - 1][:2]]
    assert [f[:2] for f in order if f[:2] != (0, 0)] == told and order[0][:2] in ((0, 0), told[0])
    assert not frame or all(near(length, frame * 3e-6, 0.001) for _, _, length in frames), "a pause pulse makes all frames alike"
    assert not await w.flags()
    return w


# -- BiSS-C: https://biss-interface.com/wp-content/uploads/2024/07/BiSS_C_unidirectional_protocol_A3en.pdf (frame, times),
#    https://www.renishaw.com/media/pdf/en/31fbd77e312d424c94265cb0401f1218.pdf (an encoder: position, error, warning, checksum)
#    and https://biss-interface.com/wp-content/uploads/2025/07/BiSS_AN21_appnote_A1en.pdf (data 010011010101, checksum 1c)

class BissEncoder:
    """Samples its position at the first rising edge of MA, answers after the second, and shows a bit after every other one."""

    def __init__(self, w, count, delay, busy=3e-6, timeout=12.5e-6):
        self.w, self.count, self.delay, self.busy, self.timeout = w, count, delay, busy, timeout
        self.position, self.flags, self.flip, self.there = 0, 3, 0, True
        self.rises, self.fell, self.bits, self.frames, self.ready = [], 0, None, 0, 0
        w.watch(self.edge)

    def show(self, level, t):
        self.w.drive(1, level, t + self.w.units(self.delay))

    def edge(self, w, t, pin, level):
        if pin:
            return
        now = t / w.units(1)
        if not level:
            assert self.rises or t >= self.ready, "a request before the timeout was over"
            assert not self.rises or near(now - self.rises[-1], self.half, 0.05), "duty cycle"
            self.half, self.fell = self.half if self.rises else None, now
            return
        half = now - self.fell
        assert 50e-9 - w.grid <= half <= 12.5e-6 and (not self.rises or near(half, self.half, 0.05)), "a clock of 80 kHz to 10 MHz"
        self.half = half
        self.rises.append(now)
        if len(self.rises) == 1:
            data = bits_of(self.position << 2 | self.flags, self.count + 2)
            self.bits = [1, 0] + data + bits_of(remainder(data, 6, 0x03) ^ 0x3F ^ self.flip, 6)
        if not self.there or len(self.rises) == 1:
            pass
        elif len(self.rises) == 2:
            self.show(0, t)
        elif self.bits is None:
            raise AssertionError("more clock pulses than bits")
        elif self.bits and now - self.rises[0] > self.busy:
            self.show(self.bits.pop(0), t)
        elif not self.bits:                                           # the last pulse: no clock from here on until the timeout
            self.show(0, t)
            self.bits, self.ready = None, t + w.units(self.timeout)
            w.later(self.ready, self.over)
        if not self.there:
            count = len(self.rises)
            w.later(t + w.units(40e-6), lambda *_: self.rises.clear() if len(self.rises) == count else None)

    def over(self, t):
        self.show(1, self.ready)
        self.rises, self.frames = [], self.frames + 1


async def biss_c(bench, metres=2, count=26):
    w = await bench.open(program("biss_c", BITS=count), modes={1: "in"})
    dev = BissEncoder(w, count, 42.5e-9 + metres * 10e-9)
    positions = [0x2ABCDEF, 1] if count == 26 else [0b0100110101]
    answers = []
    for position, flags, flip in [(p, 3, 0) for p in positions] + [(positions[0], 1, 0), (positions[-1], 3, 0x10)]:
        dev.position, dev.flags, dev.flip = position, flags, flip
        answers += [position, flags | 4 * bool(flip)]
        w.send([0])
        await w.play(90e-6 + 4 * w.latency, until=lambda: len(w.words[0]) == len(answers))
        assert w.words[0] == answers
    assert count != 10 or remainder(bits_of(0b010011010101, 12), 6, 0x03) ^ 0x3F == 0x1C, "the published example"
    await w.play(30e-6)
    assert dev.frames == len(answers) // 2
    dev.there = False
    w.send([0])
    await w.play(0.2e-3 + 2 * w.latency, until=lambda: len(w.words[0]) > len(answers))
    assert w.words[0][len(answers):] == [0xFFFFFFFF] and not await w.flags() and not await w.flags(1)
    return w


# -- SSI: https://cdn.sick.com/media/docs/9/79/079/technical_information_ssi_interface_description_en_im0100079.pdf (figure 2,
#    table 1 with the Gray code, the multiturn format with an error bit) and
#    https://files.pepperl-fuchs.com/webcat/navi/productInfo/45/453585a.pdf (monoflop time 10 to 30 us, from the last falling edge)

GRAY = [0b0000, 0b0001, 0b0011, 0b0010, 0b0110, 0b0111, 0b0101, 0b0100, 0b1100, 0b1101, 0b1111, 0b1110, 0b1010, 0b1011, 0b1001, 0b1000]


class SsiEncoder:
    """Holds its position from the first falling edge until the clock has rested for the monoflop time."""

    def __init__(self, w, bits, monoflop, late=0.45):
        self.w, self.bits, self.monoflop, self.late = w, bits, monoflop, late
        self.position, self.error, self.there = 0, 0, True
        self.shift, self.edges, self.sequences = None, [], []
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin:
            return
        self.edges.append(t / w.units(1))
        if not level:
            if self.shift is None:
                gray, self.held = 0, self.position
                for i in reversed(range(0, self.bits + 3, 4)):         # four bits at a time from the table, joined where they meet
                    digit = GRAY[self.position >> i & 15] ^ (self.position >> i + 4 & 1) << 3
                    gray |= digit << i
                self.shift = bits_of(gray, self.bits) + [self.error]
            count = len(self.edges)
            w.later(t + w.units(self.monoflop), lambda *_: self.rest(count))
        elif self.there:
            half = self.edges[-1] - self.edges[-2]
            w.drive(1, self.shift.pop(0) if self.shift else 0, t + w.units(self.late * 2 * half))

    def rest(self, count):
        if len(self.edges) > count + 1:
            return                                                    # the clock went on
        steps = [b - a for a, b in zip(self.edges, self.edges[1:])]
        assert 0.25e-6 <= min(steps) and max(steps) <= 5e-6 and near(max(steps), min(steps), 0.05), "a clock of 100 kHz to 2 MHz"
        assert len(self.edges) == 2 * (self.bits + 1), "one pulse for each bit"
        self.sequences.append(self.held)
        self.shift, self.edges = None, []
        if self.there:
            self.w.drive(1, 1)


async def ssi(bench):
    w = await bench.open(program("ssi"), modes={1: "in"})
    dev = SsiEncoder(w, 25, 29e-6)
    dev.position, dev.error = 1234 << 13 | 5678, 0
    w.send([0, 0])                                                    # the second request comes long before the pause is over
    await w.play(0.1e-3 + 2 * w.latency, until=lambda: dev.edges)
    first, dev.position = dev.position, 0x0F1E2D3                     # the shaft turns on while the position is being sent
    await w.play(0.3e-3 + 2 * w.latency, until=lambda: len(w.words[0]) == 2)
    assert w.words[0] == [first, 0x0F1E2D3], "each of them as it was when its request began"
    await w.play(40e-6)
    dev.position, dev.error = 0x1FFFFFF, 1
    w.send([0])
    await w.play(0.2e-3 + 2 * w.latency, until=lambda: len(w.words[0]) == 3)
    assert w.words[0][2] == 0x81FFFFFF, "the error bit"
    await w.play(40e-6)
    assert dev.sequences == [first, 0x0F1E2D3, 0x1FFFFFF]
    dev.there = False
    w.send([0])
    await w.play(0.2e-3 + 2 * w.latency, until=lambda: len(w.words[0]) == 4)
    assert w.words[0][3] >> 31 and not await w.flags()
    return w


# -- DCC: https://www.nmra.org/sites/default/files/s-91-2004-07.pdf (S-9.1, the bits) and
#    https://www.nmra.org/sites/default/files/s-92-2004-07.pdf (S-9.2, the packets, with the example of figure 1)

def dcc_packets(w, start):
    """A decoder on the rails: tells ones from zeros by the length of both halves, and finds packets behind their preambles."""
    edges = [[t / w.units(1) for t, _ in w.wave[pin] if t >= start] for pin in (0, 1)]
    pairs = list(zip(edges[0][1:], edges[1]))                         # the very first edge only switches the power on
    assert len(edges[0]) == len(edges[1]) + 1 and all(abs(a - b) <= 2 * w.grid for a, b in pairs), "opposite outputs"
    halves = [b - a for a, b in zip(edges[0], edges[0][1:])]
    kinds = [1 if 55e-6 <= h <= 61e-6 else 0 if 95e-6 <= h <= 9900e-6 else None for h in halves]
    assert None not in kinds, "a half that is neither a one nor a zero"
    bits = []
    for i in range(0, len(halves) - 1, 2):
        assert kinds[i] == kinds[i + 1] and (not kinds[i] or abs(halves[i] - halves[i + 1]) <= 3e-6), "two halves of one bit"
        bits.append((kinds[i], edges[0][i], edges[0][i + 2]))
    packets, ones, i = [], 0, 0
    while i < len(bits):
        if bits[i][0]:
            ones, i = ones + 1, i + 1
            continue
        assert ones >= 14, "a preamble of 14 ones"
        begin, data = bits[i][1], []
        while i + 9 < len(bits) and not bits[i][0]:
            data.append(sum(b << 7 - k for k, (b, _, _) in enumerate(bits[i + 1:i + 9])))
            i += 9
        if i + 9 >= len(bits) and not bits[i][0]:
            break                                                     # still on its way
        ones, i = 0, i + 1
        check = 0
        for byte in data:
            check ^= byte
        assert len(data) >= 3 and not check, "error detection byte"
        packets.append((begin, bits[i - 1][2], bytes(data[:-1])))
    return packets


async def dcc(bench):
    w = await bench.open(program("dcc"))
    example, other, idle = bytes([0x37, 0x74]), bytes([0xC1, 0x23, 0x3F, 0x85]), bytes([0xFF, 0x00])
    place = lambda data: [int.from_bytes(data.ljust(4, b"\0"), "big"), len(data)]
    await w.play(10e-6)
    start = w.now
    assert not w.level(0) and not w.level(1), "no power yet"
    await w.store(place(example))                                     # locomotive 55 forward at step 6, as in figure 1
    w.send([0])
    packets = lambda: dcc_packets(w, start)
    if w.grid:                                                        # the simulated chip needs a minute for every packet
        await w.play(6.4e-3)
        assert [p[2] for p in packets()] == [example] and not await w.flags()
        return w
    await w.play(25e-3 + w.latency)
    await w.store(place(other), 6)                                    # another one with a long address, in the fourth place
    await w.play(45e-3)
    await w.store([0], 1)                                             # and the first one leaves
    await w.play(40e-3)
    seen = packets()
    assert [p[2] for p in seen[:4]] == [example, idle] * 2 and other in [p[2] for p in seen[4:7]]
    assert {p[2] for p in seen[-4:]} == {other, idle}
    for one, two in zip(seen, seen[1:]):
        assert two[0] - one[0] < 30e-3 and idle in (one[2], two[2])
    for data in (example, other):
        times = [(begin, end) for begin, end, d in seen if d == data]
        assert len(times) >= 3 and all(b[0] - a[1] >= 5e-3 for a, b in zip(times, times[1:])), "5 ms for the decoder"
    assert not await w.flags()
    return w


# -- HDLC: https://www.rfc-editor.org/rfc/rfc1662.txt (chapter 5 and appendix C) and appendix I of ITU-T X.25,
#    https://www.itu.int/rec/dologin_pub.asp?lang=e&id=T-REC-X.25-199610-I!!PDF-E&type=items, with four frames bit by bit

X25_FRAMES = {(0x03, 0x3F): "11000000 111110100 1101101000110111", (0x01, 0x73): "10000000 11001110 1100000111101010",
              (0x01, 0x3F): "10000000 111110100 11010111110111011", (0x03, 0x73): "11000000 11001110 1100110000100110"}
FLAG = "01111110"


def low_first(data):
    return [b >> i & 1 for b in data for i in range(8)]


def hdlc_frame(data, wrong=0):
    """What goes between two flags: data, checksum, and a 0 after every five ones. The first bit of the checksum is its highest."""
    fcs = remainder(low_first(data), 16, 0x1021, 0xFFFF) ^ 0xFFFF ^ wrong
    return "".join(map(str, low_first(data) + bits_of(fcs, 16))).replace("11111", "111110")


def hdlc_line(w, pin, rate, start):
    """The bits of an NRZI line from its first change on: a change is a 0. After a rest of 15 bits or more the raster may begin anew."""
    times = [t / w.units(1) for t, _ in w.wave[pin] if t >= start]
    bits = "0"
    for a, b in zip(times, times[1:]):
        steps = (b - a) * rate
        assert abs(steps - round(steps)) < 0.01 or steps > 16, "a change of level between two bits"
        bits += "1" * (round(steps) - 1) + "0"
    return bits


async def hdlc(bench, rate=500000):
    w = await bench.open(program("hdlc"), modes={1: "in"})
    await w.play(5e-6)
    start, level, t = w.now, 1, 0

    def say(bits, t, faster=1.0):
        """The other station, with a clock of its own. Returns when its last bit is over."""
        nonlocal level
        for bit in bits:
            if bit == "0":
                level ^= 1
                w.drive(1, level, t)
            t += w.units(1 / rate / faster)
        return t

    told = [bytes(f) for f in X25_FRAMES] + [bytes([0x03, 0x00, 0x7E, 0xFF, 0xFF, 0x1F, 0xF8, 0x00])]
    w.send([word for data in told for word in [len(data)] + little(data)])
    heard = [bytes([0x01, 0x73]), bytes([0x03, 0x10, 0, 0, 0, 0, 0xFF, 0x7E, 0xFE]), bytes([0x01, 0x32, 0x55])]
    seal = lambda data, wrong=0: FLAG + hdlc_frame(data, wrong)
    t = say(FLAG + seal(heard[0]) + hdlc_frame(heard[1]).join([FLAG, FLAG]) + "1" * 20, start + w.units(20e-6), 1.005)
    cut_off, extra = seal(heard[2])[:45] + "1" * 12, seal(heard[2]) + "101"
    t = say(seal(heard[2], 0x40) + FLAG + "1" * 9 + cut_off + extra + seal(heard[2]) + FLAG, t, 0.995)
    await w.play(1.3e-3 + 13 * w.latency)
    # what the chip sent
    line = hdlc_line(w, 0, rate, start).split(FLAG)
    assert not line[0] and all("1" * 15 in idle for idle in line[2:-1:2]), "at rest between frames"
    frames = line[1::2]
    assert frames == [hdlc_frame(data) for data in told]
    assert frames[:4] == [bits.replace(" ", "") for bits in X25_FRAMES.values()], "as printed in X.25"
    # what it heard
    fcs = lambda data, wrong=0: bytes(int(f"{b:08b}"[::-1], 2) for b in
                                      (remainder(low_first(data), 16, 0x1021, 0xFFFF) ^ 0xFFFF ^ wrong).to_bytes(2, "big"))
    words = lambda data: [0x100 | b for b in data]
    whole = lambda data: words(data + fcs(data)) + [1]
    cut = words(heard[2] + fcs(heard[2]))[:4]
    got = w.words[2]
    damaged = words(heard[2] + fcs(heard[2], 0x40)) + [2] + cut + [2] + whole(heard[2])[:-1] + [2]
    assert got == whole(heard[0]) + whole(heard[1]) + damaged + whole(heard[2]), "a wrong checksum, an abort, three bits too many"
    assert not any([await w.flags(i) for i in range(3)])
    return w


# -- VAN: https://github.com/morcibacsi/VanAnalyzer, VAN-BUS-FORMAT.md, with a captured frame slot by slot (identifier 8c4, command c,
#    data 8a 21 40, checksum 3d54, not acknowledged). The standard, ISO 11519-3, is not public

VAN_CAPTURE = "00001 11101 10001 11001 01001 11001 10001 10101 00101 00010 01001 00001 00110 11010 01010 01000 11 11111111"


def van_slots(identifier, command, data):
    """A frame up to the end of its data, as levels of 8 us."""
    bits = bits_of(identifier << 4 | command, 16) + [b for byte in data for b in bits_of(byte, 8)]
    bits += bits_of(remainder(bits, 15, 0x0F9D, 0x7FFF) ^ 0x7FFF, 15)
    slots = "0000111101"
    for i, bit in enumerate(bits):
        slots += str(bit) + (str(1 - bit) if i % 4 == 3 else "")
    return slots + "00"


class VanNode:
    """Follows the frames slot by slot, checks them, acknowledges those it is asked to, or sends a frame of its own at the same time."""
    SLOT = 8e-6

    def __init__(self, w):
        self.w, self.answers, self.rival = w, False, ""
        self.slots, self.begun, self.frames, self.quiet, self.end = None, 0, [], None, None
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin:
            return
        if self.slots is None:
            assert not level and (self.quiet is None or t - self.quiet >= w.units(16 * self.SLOT - w.grid) - 2), "a busy bus"
            self.slots, self.begun = "", t
            for i, bit in enumerate(self.rival):
                w.drive(0, None if bit == "1" else 0, t + w.units(i * self.SLOT) + 1)
            if self.rival:
                w.drive(0, None, t + w.units(len(self.rival) * self.SLOT))
            w.later(t + w.units(self.SLOT / 2), self.sample)
        else:
            k = (t - self.begun) / w.units(self.SLOT)
            assert abs(k - round(k)) < 0.01, "slots of 8 us"
        if level:
            self.quiet = t

    def sample(self, t):
        w, n = self.w, len(self.slots)
        self.slots += str(w.level(0, t))
        ended = self.end is None and n >= 49 and n % 5 == 4 and self.slots[-2:] == "00"     # where a bit and its opposite belong
        if ended and self.answers and self.slots[26] == "1":
            w.drive(0, 0, self.begun + w.units((n + 2) * self.SLOT))
            w.drive(0, None, self.begun + w.units((n + 3) * self.SLOT))
        if ended:
            self.end = n + 10
        if n == self.end:
            self.frames.append(self.slots)
            self.slots, self.end, self.quiet = None, None, self.begun + w.units((n - 7) * self.SLOT)
            return
        w.later(self.begun + w.units((n + 1.5) * self.SLOT), self.sample)


async def van(bench):
    w = await bench.open(program("van"), modes={0: "od"})
    dev = VanNode(w)
    capture = VAN_CAPTURE.replace(" ", "")
    assert van_slots(0x8C4, 0xC, bytes.fromhex("8a2140")) == capture[:-10]
    answered = lambda n: (lambda: len(w.words[0]) == n)
    w.send([3 << 16 | 0x8C4C, 0x8A214000])
    await w.play(1.2e-3 + 2 * w.latency, until=answered(1))
    await w.play(80e-6)
    assert w.words[0] == [1] and dev.frames == [capture], "the captured frame, which nobody acknowledged"
    dev.answers = True
    w.send([1 << 16 | 0x5E4C, 0x55000000, 0x5E4C])
    await w.play(0.8e-3 + 2 * w.latency, until=answered(2))
    dev.rival = van_slots(0x564, 0x8, b"")                             # begins with the chip and has the lower identifier
    await w.play(0.8e-3 + 3 * w.latency, until=answered(3))
    dev.rival = ""
    w.send([0x5E4C])                                                   # again, while the other frame is still on the bus
    await w.play(1.2e-3 + w.latency, until=answered(4))
    await w.play(80e-6)
    assert w.words[0] == [1, 0, 2, 0]
    mine, other = van_slots(0x5E4, 0xC, b"") + "1011111111", van_slots(0x564, 0x8, b"") + "1111111111"
    assert dev.frames[1:] == [van_slots(0x5E4, 0xC, b"\x55") + "1011111111", other, mine]
    assert not await w.flags()
    return w


# -- CAN FD: Bosch, CAN with Flexible Data-Rate, version 1.0, for the frame and the change of rate,
#    https://web.archive.org/web/2014/http://www.bosch-semiconductors.de/media/pdf_1/canliteratur/can_fd_spec.pdf; the later ISO 11898-1
#    adds the stuff count and a first 1 in the checksum: https://can-cia.org/can-knowledge/cyclic-redundancy-check-crc-in-can-frames,
#    https://www.bosch-semiconductors.com/media/ip_modules/pdf_2/papers/icc_2015_mutter_1.pdf.
#    Captured frames of a PEAK PCAN-USB Pro FD, identifier 42, data counting up from 0: sigrok-dumps, can/can_fd/arbitrary_traffic,
#    can_fd_std_brs_8.sr and can_fd_std_brs_64.sr, from the start bit to the last bit of the checksum

FD_CAPTURE_8 = f"{0x308a8208220a098304a0e0b9bab5bd:0123b}"
FD_CAPTURE_64 = format(int("6115e0820c1413060941c1708248506c305a1c1f08244484c506a2c2e30591a1b1c1e8f0f88242444648"
                           "4a4c4e50692a2b2c2d2e2f305899199a1a9b1b9c1e4e8ecf0f4f87d36b5ecb5", 16), "0592b")
FD_LENGTHS = [*range(9), 12, 16, 20, 24, 32, 48, 64]


def fd_checksum(bits, size):
    return remainder(bits, 17, 0x1685B, 1 << 16) if size <= 16 else remainder(bits, 21, 0x102899, 1 << 20)


def fd_frame(identifier, data):
    """A frame up to its checksum, and the place of its bit rate switch."""
    raw = [0] + bits_of(identifier, 11) + [0, 0, 1, 0, 1, 0] + bits_of(FD_LENGTHS.index(len(data)), 4) + \
        [b for byte in data for b in bits_of(byte, 8)]
    out, stuffed, switch = [], 0, 0
    for i, bit in enumerate(raw):
        if out[-5:] in ([0] * 5, [1] * 5):
            out.append(1 - out[-1])
            stuffed += 1
        if i == 16:
            switch = len(out)
        out.append(bit)
    count = bits_of(stuffed % 8 ^ stuffed % 8 >> 1, 3)
    count.append(sum(count) % 2)
    end = count + bits_of(fd_checksum(out + count, len(data)), 17 if len(data) <= 16 else 21)
    for i in range(0, len(end), 4):
        out += [1 - out[-1]] + end[i:i + 4]
    return "".join(map(str, out)), switch


class FdNode:
    """A node that takes frames apart bit by bit, checks them and acknowledges, or begins a frame of its own together with the chip."""
    SLOW, FAST, POINT = 2e-6, 0.5e-6, 0.8                              # the rate changes at the sampling point

    def __init__(self, w):
        self.w, self.answers, self.rival = w, True, None
        self.frames, self.at, self.quiet, self.edges = [], None, None, []
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin:
            return
        if self.at is None:
            assert not level and (self.quiet is None or t - self.quiet >= w.units(11 * self.SLOW - w.grid) - 2), "a busy bus"
            self.at, self.bits, self.raw, self.stuffed, self.rate, self.end = t, "", [], 0, self.SLOW, None
            if self.rival:
                bits, switch = fd_frame(*self.rival)
                fast = switch * self.SLOW + self.turn(self.SLOW, self.FAST)      # where the first whole fast bit begins
                for i, bit in enumerate(bits + "1"):
                    place = i * self.SLOW if i <= switch else fast + (i - switch - 1) * self.FAST
                    w.drive(0, None if bit == "1" else 0, t + 1 + w.units(place))
            w.later(t + w.units(self.POINT * self.SLOW), self.sample)
        self.edges.append(t)
        if level:
            self.quiet = t

    def turn(self, before, after):
        return self.POINT * before + (1 - self.POINT) * after          # the length of the bit in which the rate changes

    def sample(self, t):
        w, bit, last = self.w, self.w.level(0, t), self.bits[-1:]
        assert all(abs(e - self.at) <= w.units(w.grid) + 4 for e in self.edges), "a level that changes inside a bit"
        self.edges, width = [], self.rate
        self.bits += str(bit)
        n = len(self.bits)
        if self.end is None:
            if self.bits[-6:-1] in ("00000", "11111"):
                assert str(bit) != last, "six equal bits"
                self.stuffed += 1
            else:
                self.raw.append(bit)
                if len(self.raw) == 17:
                    assert self.raw[0] == 0 and self.raw[12:] == [0, 0, 1, 0, 1], "a basic CAN FD frame that changes its rate"
                    self.rate, width = self.FAST, self.turn(self.SLOW, self.FAST)
                if len(self.raw) >= 22:
                    self.size = FD_LENGTHS[int("".join(map(str, self.raw[18:22])), 2)]
                    if len(self.raw) == 22 + 8 * self.size:
                        self.end, self.body = n + (27 if self.size <= 16 else 32), self.bits
        elif n == self.end:
            tail = self.bits[len(self.body):]
            assert all(a != b for a, b in zip((self.body[-1] + tail)[::5], tail[::5])), "fixed bits"
            tail = "".join(b for i, b in enumerate(tail) if i % 5)
            assert int(tail[:3], 2) == self.stuffed % 8 ^ self.stuffed % 8 >> 1 and tail[:4].count("1") % 2 == 0, "stuff count"
            assert int(tail[4:], 2) == fd_checksum([int(b) for b in self.body + tail[:4]], self.size), "checksum"
        elif n == self.end + 1:
            assert bit, "delimiter"
            self.rate, width = self.SLOW, self.turn(self.FAST, self.SLOW)
            if self.answers:
                w.drive(0, 0, self.at + w.units(width))
                w.drive(0, None, self.at + w.units(width + self.SLOW))
        elif n == self.end + 10:
            assert self.bits[-9:] == ("0" if self.answers else "1") + "1" * 8, "end of frame"
            data = bytes(int("".join(map(str, self.raw[i:i + 8])), 2) for i in range(22, len(self.raw), 8))
            self.frames.append((int("".join(map(str, self.raw[1:12])), 2), data, self.bits[:self.end]))
            self.at, self.quiet = None, self.at - w.units(7 * self.SLOW)
            return
        self.at += w.units(width)
        w.later(self.at + w.units(self.POINT * self.rate), self.sample)


async def can_fd(bench):
    count = lambda n: (0x42, bytes(range(n)))
    assert fd_frame(*count(8))[0] == FD_CAPTURE_8 and fd_frame(*count(64))[0] == FD_CAPTURE_64
    w = await bench.open(program("can_fd"), modes={0: "od"})
    dev = FdNode(w)
    words = lambda frame: [FD_LENGTHS.index(len(frame[1])) << 16 | frame[0]] + big(frame[1])
    # five equal bits before the checksum, where the first fixed bit takes the place of a stuffed one; an odd number of stuffed bits
    sent = [count(8), (0x7FF, bytes([0xFF] * 11 + [0xE0])), (0x004, b"")]
    w.send([word for frame in sent for word in words(frame)])
    await w.play(1e-3 + 9 * w.latency, until=lambda: len(w.words[0]) == 3)
    await w.play(30e-6)                                                # the end of the frame
    mine, dev.rival = (0x5A3, b"\x01\x80"), (0x5A2, bytes(range(0xC0, 0xD0)))
    w.send(words(mine))
    await w.play(0.5e-3 + 3 * w.latency, until=lambda: len(w.words[0]) == 4)
    dev.rival = None
    w.send(words(mine))                                                # again, and ready before the other frame is over
    await w.play(0.5e-3 + 3 * w.latency, until=lambda: len(w.words[0]) == 5)
    await w.play(30e-6)
    dev.answers = False
    w.send(words(count(64)))
    await w.play(1.5e-3 + 18 * w.latency, until=lambda: len(w.words[0]) == 6)
    await w.play(30e-6)
    assert w.words[0] == [0, 0, 0, 2, 0, 1], "acknowledged three times, another node was faster, acknowledged, not acknowledged"
    assert [frame[:2] for frame in dev.frames] == [*sent, (0x5A2, bytes(range(0xC0, 0xD0))), mine, count(64)]
    assert dev.frames[0][2] == FD_CAPTURE_8 and dev.frames[5][2] == FD_CAPTURE_64
    assert not await w.flags()
    return w


# -- M-Bus for meters: https://m-bus.com/documentation-wired/05-data-link-layer and 06-application-layer (its two example answers).
#    EN 13757 itself is not public; the page is the text of the M-Bus user group from which it was made

MBUS_FIXED = bytes.fromhex("68 13 13 68 08 05 73 78 56 34 12 0a 00 e9 7e 01 00 00 00 35 01 00 00 3c 16")
MBUS_VARIABLE = bytes.fromhex("68 1f 1f 68 08 02 72 78 56 34 12 24 40 01 07 55 00 00 00 "
                              "03 13 15 31 00 da 02 3b 13 01 8b 60 04 37 18 02 18 16")


class Meters:
    """Meters on an M-Bus: they understand the short frames on p0 and answer on p1, each with a clock and a delay of its own."""

    def __init__(self, w, baud, answers):
        self.w, self.bit, self.answers = w, 1 / baud, answers          # answers: address -> (bytes, delay in bits, speed, wrong parity at)
        self.frames, self.got, self.begun, self.free = [], [], None, 0
        w.watch(self.edge)

    def edge(self, w, t, pin, level):
        if pin:
            return
        if self.begun is None:
            assert not level and t >= self.free - w.units(w.grid) - 2, "a request while an answer is under way"
            if self.got:
                assert abs(t - self.next) < w.units(0.01 * self.bit), "no pause inside a frame"
            self.begun, self.bits = t, []
            w.later(t + w.units(self.bit / 2), self.sample)
        k = (t - self.begun) / w.units(self.bit)
        assert abs(k - round(k)) < 0.01, "baud rate"

    def sample(self, t):
        self.bits.append(self.w.level(0, t))
        if len(self.bits) < 11:
            return self.w.later(self.begun + self.w.units((len(self.bits) + 0.5) * self.bit), self.sample)
        assert self.bits[0] == 0 and self.bits[10] == 1 and sum(self.bits[1:10]) % 2 == 0, "start bit, stop bit, even parity"
        self.got.append(sum(b << i for i, b in enumerate(self.bits[1:9])))
        self.next, self.begun = self.begun + self.w.units(11 * self.bit), None
        if len(self.got) == 5:
            start, control, address, total, stop = self.got
            assert (start, total, stop) == (0x10, control + address & 0xFF, 0x16), "a short frame"
            self.frames.append((control, address))
            self.got, self.ended = [], self.next
            reply = b"\xe5" if control == 0x40 else self.answers[address][0]
            if reply:
                self.say(self.next, reply, *self.answers[address][1:])

    def say(self, t, data, delay, speed, flaw=None):
        w, bit = self.w, self.w.units(self.bit / speed)
        t += w.units(delay * self.bit)
        for i, byte in enumerate(data):
            for k, b in enumerate([0, *low_first([byte]), byte.bit_count() % 2 ^ (i == flaw), 1]):
                w.drive(1, b, t + (11 * i + k) * bit)
        self.free = t + 11 * len(data) * bit


async def mbus_meter(bench):
    assert all(sum(f[4:-2]) & 0xFF == f[-2] and f[1] == len(f) - 6 for f in (MBUS_FIXED, MBUS_VARIABLE))
    if not bench.grid:                                                 # 2400 baud take too long on a simulated chip
        await mbus_talk(bench, 2400, [0x4005, 0x7B05])
        await mbus_talk(bench, 38400, [0x5B02, 0x7B07, 0x7B03, 0x7B04, 0x7B06, 0x7B08])
    return await mbus_talk(bench, 38400, [0x7B09])


async def mbus_talk(bench, baud, told):
    w = await bench.open(program("mbus_meter", BAUD=baud), modes={1: "in"})
    short = bytes.fromhex("68 03 03 68 08 09 70 81 16")                # no user data
    limit = 330 + 0.05 * baud                                          # in bits: a meter may take so long, the master has to wait so long
    dev = Meters(w, baud, {5: (MBUS_FIXED, 11.5, 1.01), 2: (MBUS_VARIABLE, limit - 1, 0.99), 9: (short, 12, 0.99), 7: (b"", 0, 1),
                           3: (MBUS_FIXED[:-2] + b"\x3d\x16", 20, 1), 4: (MBUS_FIXED, 20, 1, 9), 6: (MBUS_FIXED[:20], 20, 1),
                           8: (short[:2] + b"\x04" + short[3:], 20, 1)})
    words = lambda data, end: [0x100 | b for b in data] + [end]
    want = {0x4005: words(b"\xe5", 0), 0x7B05: words(MBUS_FIXED, 0), 0x5B02: words(MBUS_VARIABLE, 0), 0x7B09: words(short, 0),
            0x7B07: [1],                                               # nobody there
            0x7B03: words(MBUS_FIXED[:-2] + b"\x3d", 2),               # a wrong sum
            0x7B04: words(MBUS_FIXED[:9], 2),                          # a wrong parity bit in the tenth character
            0x7B06: words(MBUS_FIXED[:20], 2),                         # the end is missing
            0x7B08: words(b"\x68\x03\x04", 2)}                        # two lengths that differ
    for word in told:
        before = len(w.words[0])
        w.send([word])
        await w.play(0.8 + w.latency, until=lambda: len(w.words[0]) > before and w.words[0][-1] < 0x100)
        assert w.words[0][before:] == want[word], hex(word)
        if want[word] == [1]:
            assert w.now >= dev.ended + w.units(limit / baud), "a meter may take 330 bits and 50 ms"
    assert dev.frames == [(word >> 8, word & 0xFF) for word in told]
    assert not await w.flags()
    return w


# -- MBus, between chips: MBus Specification of the University of Michigan, chapters 2, 3, 5 and 9, figures 4 and 5,
#    https://github.com/mbus/mbus/blob/master/m3_mbus_releases/r04p2g/doc/MBus_Specification.pdf

class RingMember:
    """A member of the ring. It passes data and clock on after 8 ns, except where the specification has it drive them itself."""
    DELAY = 8e-9

    def __init__(self, w, prefix, room=99, priority=False):
        self.w, self.prefix, self.room, self.priority, self.after = w, prefix, room, priority, None
        self.din = self.cin = self.data = self.clock = 1
        self.hold = self.mine = None                                   # what it drives instead of passing on: clock and data
        self.state, self.messages, self.pulses, self.fallen = "idle", [], 0, 0
        self.moved = False

    def out(self, t):
        data, clock = self.din if self.mine is None else self.mine, self.cin if self.hold is None else self.hold
        if (data, clock) != (self.data, self.clock):
            self.data, self.clock = data, clock
            self.w.later(t + self.w.units(self.DELAY), lambda t: self.after(t, data, clock))

    def input(self, t, data, clock):
        fell, rose = self.cin and not clock, clock and not self.cin
        if clock and self.cin and data != self.din:                    # data moves while the clock is high
            self.moved = True
            self.pulses += data
            if self.pulses == 3 and self.state != "control":
                self.state, self.edges, self.mine, self.hold = "control", 0, None, None
                self.control, self.moved = [], False
        self.din, self.cin = data, clock
        if fell:
            self.fallen, self.pulses = t, 0
            self.fall()
        if rose:
            assert t - self.fallen >= self.w.units(1.25e-6 - self.w.grid) - 2, "400 kHz"
            self.rise(t)
        self.out(t)

    def fall(self):
        assert self.state != "bits" or not self.moved, "data may change only while the clock is low, except for three pulses or more"
        self.moved = False
        if self.state == "idle":
            self.state, self.edges, self.bits, self.overrun = "begin", 0, [], False
        elif self.state == "begin" and self.edges == 1 and self.priority:
            self.mine = 1                                              # asks with priority and does not pass the 0 on
        elif self.state == "bits" and self.priority:
            self.mine = 0
        elif self.state == "control":
            if self.edges == 1 and self.overrun:
                self.mine = 0                                          # not the end of the message, but an error
            elif self.edges == 2:
                self.mine = 1 if self.overrun else 0 if self.addressed() and self.control == [1] else None
            elif self.edges == 3:
                self.mine = None

    def rise(self, t):
        self.edges += self.state != "idle"
        if self.state == "begin":
            if self.edges == 1:
                assert t - self.fallen >= self.w.units(2 * 1.25e-6), "time to wake up"
                assert not self.din, "the mediator asks for the bus"
            elif self.edges == 3:
                self.state = "bits"
        elif self.state == "bits":
            self.bits.append(self.din)
            if self.addressed() and self.prefix and len(self.bits) >= max(8 * (self.room + 1) + 3, 41):
                self.overrun, self.hold = True, 1
        elif self.state == "control":
            if self.edges in (2, 3):
                self.control.append(self.din)
            elif self.edges == 4:
                assert self.din, "the bus at rest"
                n = len(self.bits)
                assert self.control[0] == 0 or n % 8 == 0, "whole bytes behind the sender"
                whole = self.bits[:n // 8 * 8]
                self.messages.append((bytes(int("".join(map(str, whole[i:i + 8])), 2) for i in range(0, len(whole), 8)), *self.control))
                self.state = "idle"

    def addressed(self):
        first = lambda i, k: int("".join(map(str, self.bits[i:i + k])), 2)
        if len(self.bits) < 8 or first(0, 4) != 15:
            return len(self.bits) >= 8 and first(0, 4) in (0, self.prefix)
        return len(self.bits) >= 32 and first(8, 20) in (0, 0xABC00 + self.prefix)


async def mbus(bench):
    w = await bench.open(program("mbus"), modes={2: "in", 3: "in"})
    ring = [RingMember(w, 2), RingMember(w, 3, room=5), RingMember(w, 4)]
    for a, b in zip(ring, ring[1:]):
        a.after = b.input
    whole = True

    def back(t, data, clock):
        w.drive(2, data if whole else 1, t)
        w.drive(3, clock, t)

    def wire(w, t, pin, level):
        if pin < 2:
            ring[0].input(t, level if pin == 0 else w.level(0, t), level if pin == 1 else w.level(1, t))
    ring[-1].after = back
    w.watch(wire)

    async def ask(message, answer):
        n = len(w.words[0])
        w.send([len(message)] + big(message))
        await w.play(len(message) * 25e-6 + 100e-6 + 5 * w.latency, until=lambda: len(w.words[0]) > n)
        await w.play(5e-6)
        assert w.words[0][n:] == [answer], message.hex()
    query, write, long = bytes([0x47]), bytes([0x25, 0x01, 0xFE, 0x5A]), bytes([0x31, *range(0x80, 0x90)])
    full, nobody, everybody = bytes.fromhex("f0abc041 99"), bytes([0x51, 0x80]), bytes([0x08, 0x33])
    received = 2
    for message in (query, write, full, everybody):
        await ask(message, len(message) * 8 << 8 | received)
    await ask(nobody, 16 << 8 | 3)
    for member in ring:
        assert member.messages == [(m, 1, 0) for m in (query, write, full, everybody)] + [(nobody, 1, 1)]
        member.messages.clear()
    await ask(long, 52 << 8 | 1)                                       # five bytes have room, and the third bit of the sixth stops it
    assert ring[1].messages[0][1:] == ring[2].messages[0][1:] == (0, 1) and ring[1].messages[0][0] == long[:6]
    ring[1].priority = True                                            # the one behind it sees only the pulses that it passes on
    await ask(write, 4)
    ring[1].priority = False
    assert all(member.messages[1][1:] == (0, 0) for member in ring)
    await ask(write, 4 * 8 << 8 | received)
    whole = False
    await ask(write, 5)
    assert not await w.flags()
    return w


# -- MIL-STD-1553B: the standard with a commentary on every paragraph,
#    https://www.milstd1553.com/wp-content/uploads/2012/12/MIL-STD-1553B.pdf, 4.3.3 and 4.4.
#    One message with all its words as an example: https://en.wikipedia.org/wiki/MIL-STD-1553 (1c21, answered by 1800 and 0002)

class RemoteTerminals:
    """The terminals of a bus, and the transceiver of the controller. Checks every half bit it sends, and answers."""
    STATUS, DATA = "000111", "111000"                                  # the sync as RXN shows it, in half bits

    def __init__(self, w, answers):
        self.w, self.answers = w, answers                              # answers: command -> (response time, speed, words as half bits)
        self.start, self.ended, self.messages = None, None, []
        w.watch(self.edge)

    @classmethod
    def word(cls, value, sync=DATA, flaw=0):
        bits = bits_of(value, 16)
        return sync + "".join("01" if b else "10" for b in bits + [1 - sum(bits) % 2 ^ flaw])

    def edge(self, w, t, pin, level):
        if pin > 1:
            return
        if pin == 1:
            w.drive(2, level, t + w.units(100e-9))                     # a receiver hears its own transmitter
        if self.start is None:
            if not level:
                return                                                 # to rest after the reset
            self.start = t
            if self.ended is not None:
                assert t + w.units(1.5e-6) - self.ended >= w.units(4e-6 - w.grid) - 2, "4 us between two messages"
        k = (t - self.start) / w.units(0.5e-6)
        assert abs(k - round(k)) < 0.002 + w.grid / 0.5e-6, "1 Mbit/s within 0.1 %"
        if not w.level(0, t) and not w.level(1, t):
            w.later(t + w.units(0.4e-6), lambda now: self.over(t))

    def over(self, end):
        w, at = self.w, lambda pin, k: level_at(w.wave[pin], self.start + w.units((k + 0.5) * 0.5e-6))
        if self.start is None or w.level(0, end) or w.level(1, end) or any(t > end for t, _ in w.wave[0][-2:] + w.wave[1][-2:]):
            return
        halves = [(at(0, k), at(1, k)) for k in range(round((end - self.start) / w.units(0.5e-6)))]
        assert len(halves) % 40 == 0 and all(a != b for a, b in halves), "whole words without a pause, on two opposite lines"
        words = []
        for i in range(0, len(halves), 40):
            row = "".join(str(b) for a, b in halves[i:i + 40])
            value = int("".join("1" if row[k:k + 2] == "01" else "0" for k in range(6, 38, 2)), 2)
            assert row == self.word(value, self.DATA if i else self.STATUS), "sync, Manchester code or odd parity"
            words.append(value)
        command, count = words[0], words[0] & 31
        if command >> 5 & 31 in (0, 31):                               # a mode code: from 16 on with one data word
            count = count >> 4
        else:
            count = count or 32
        assert len(words) - 1 == (0 if command >> 10 & 1 else count), "as many words as the command says"
        self.messages.append(words)
        self.start, self.ended = None, end - w.units(0.5e-6)           # the middle of the last bit
        if command in self.answers:
            self.say(*self.answers[command])

    def say(self, response, speed, halves):
        w, step, before, turn = self.w, self.w.units(0.5e-6 / speed), "0", 0
        begin = self.ended + w.units(response) - 3 * step              # the middle of the first sync counts
        for k, level in enumerate(halves + "0"):
            if level != before:
                w.drive(2, int(level), begin + k * step + turn % 2 * w.units(140e-9))         # crossings may be 150 ns off
                before, turn = level, turn + 1
        self.ended = begin + (len(halves) - 1) * step


async def mil1553(bench):
    w = await bench.open(program("mil1553"), modes={2: "in"}, low=[2])
    word, status = RemoteTerminals.word, RemoteTerminals.STATUS
    many = [i * 0x0421 ^ 0x8000 for i in range(32)]
    ask = lambda terminal, count: terminal << 11 | 1 << 10 | 1 << 5 | count
    said = lambda terminal, *data: word(terminal << 11, status) + "".join(map(word, data))
    broken = said(12, 0x1234)[:50] + "00" + said(12, 0x1234)[52:]      # a bit without a crossing in its middle
    answers = {0x1C21: (8e-6, 1, said(3, 2)),
               0x2843: (4.02e-6, 0.999, said(5)), 0x2FE2: (11.9e-6, 1.001, said(5)), ask(6, 0): (6e-6, 0.999, said(6, *many)),
               ask(7, 1): (12.4e-6, 1, said(7, 9)), ask(8, 1): (3.6e-6, 1, said(8, 9)),
               ask(9, 1): (5e-6, 1, word(9 << 11, status) + word(9, flaw=1)), ask(10, 2): (5e-6, 1, said(10, 1)),
               ask(11, 1): (5e-6, 1, said(11, 1, 2)), ask(12, 1): (5e-6, 1, broken), ask(13, 1): (5e-6, 1, said(14, 1)),
               ask(15, 1): (5e-6, 1, word(15 << 11, status) + word(7, status)), ask(16, 1): (5e-6, 1, word(16 << 11) + word(7))}
    dev = RemoteTerminals(w, answers)
    # command, data to send, what has to come back, result
    talk = [(0x1C21, [], [0x1800, 2], 0),
            (0x2843, [0x0000, 0xFFFF, 0xA5C3], [0x2800], 0),           # the shortest response time
            (0xF841, [0x1234], [], 0),                                 # a broadcast, which nobody answers
            (0x2FE2, [], [0x2800], 0),                                 # mode code 2, and the longest response time
            (ask(6, 0), [], [0x3000, *many], 0),
            (ask(7, 1), [], [0x3800, 9], 3), (ask(8, 1), [], [0x4000, 9], 3),            # too late, too early
            (ask(30, 1), [], [0, 0], 1),                               # not there
            (ask(9, 1), [], [0x4800, 9], 2), (ask(10, 2), [], [0x5000, 1, 0], 2), (ask(11, 1), [], [0x5800, 1], 2),
            (ask(12, 1), [], [0x6000], 2), (ask(13, 1), [], [0x7000], 2),
            (ask(15, 1), [], [0x7800], 2), (ask(16, 1), [], [], 2)]
    for command, data, back, result in talk:
        before, count = len(w.words[0]), 1 + (command & 31 or 32) if command >> 10 & 1 else 1
        count = 0 if command >> 11 == 31 else 1 if command == 0x2FE2 else count
        w.send([count << 24 | len(data) << 16 | command] + data)
        await w.play(1e-3 + 5 * w.latency, until=lambda: len(w.words[0]) > before and w.words[0][-1] >= 0x10000)
        told = w.now
        await w.play(1e-6)
        got, end = w.words[0][before:-1], w.words[0][-1]
        assert dev.messages.pop() == [command, *data] and not dev.messages
        assert end & 0xFFFFF == 0x10000 | result, f"{command:x}"
        if result != 1:
            assert got == back[:len(got)] and (result == 2 or got == back), f"{command:x}"
        else:
            assert not got and told >= dev.ended + w.units(14e-6), "no answer may be assumed after 14 us"
        if result in (0, 3) and back:
            assert abs(end / 2 ** 20 / 60e6 - answers[command][0]) < 0.02e-6, "the response time"
    before = len(w.words[0])
    w.send([1 << 16 | 0xF841, 0x8000, 2 << 24 | 0x1C21])               # without waiting for the first to end, for the pause between two
    await w.play(0.2e-3 + 4 * w.latency, until=lambda: len(w.words[0]) == before + 4)
    assert dev.messages == [[0xF841, 0x8000], [0x1C21]] and w.words[0][before:before + 3] == [0x10000, 0x1800, 2]
    assert not await w.flags()
    return w


# -- KNX TP1: EN 50090-5-2 is not public. Bits, pulses and the pins of a transceiver: STKNX data sheet, 5.1,
#    https://www.st.com/resource/en/datasheet/stknx.pdf. Pauses before a telegram, a character and an acknowledge: KNX standard 03_03_02,
#    data link layer general, table 1. Control field, repeat flag and acknowledge characters: Siemens TP-UART data sheet, 3.2.3,
#    https://busware.de/files/tpuart.pdf. Parity and bit order: https://petsymposium.org/2014/papers/Mundt.pdf, 2.2.
#    Recorded telegram, 1.1.204 to 12/0/0, with its checksum: https://www.dehof.de/eib/pdfs/EMI-FT12-Message-Format.pdf

KNX_RECORDED = bytes.fromhex("bc11cc6000e100809f")


def knx_telegram(text):
    data = bytes.fromhex(text)
    check = 0xFF
    for byte in data:
        check ^= byte
    return data + bytes([check])


class KnxLine:
    """The bus, a transceiver and the other devices. Every telegram on the bus is taken apart, and whoever loses it has to be silent."""

    def __init__(self, w, bit):
        self.w, self.bit = w, bit
        self.answers, self.rivals = [], []                             # for the next telegrams: (byte, wrong parity) or None, who joins in
        self.telegrams, self.pauses = [], []                           # (bytes, sent by the chip to the end), silence before it in bits
        self.others, self.bus, self.own = 0, [], []                    # pulses of others now, and where those of all and of the chip begin
        self.tx = self.level = 0
        self.begun, self.quiet = None, w.now                           # start of the telegram, end of the last character
        w.drive(1, 0)
        w.watch(self.edge)

    def units(self, bits):
        return self.w.units(bits * self.bit)

    def say(self, start, data, flip=0):
        for i, byte in enumerate(data):
            for k, bit in enumerate([0] + [byte >> n & 1 for n in range(8)] + [byte.bit_count() % 2 ^ flip]):
                if not bit:
                    self.w.later(start + self.units(13 * i + k), lambda t: self.show(t, 1))
                    self.w.later(start + self.units(13 * i + k + 0.336), lambda t: self.show(t, -1))

    def edge(self, w, t, pin, level):
        if pin or level == self.tx:
            return
        self.tx, slack = level, 0.002 + 2 * w.grid / self.bit
        if level:
            self.own.append(t)
            if self.begun is None and self.rivals and (rival := self.rivals.pop(0)):
                self.say(t + self.units(0.05), rival)
            k = (t - (self.begun or t)) / self.units(1)
            assert abs(k - round(k)) < slack and round(k) % 13 < 10, "9600 bit/s, 13 bits for a character"
        else:
            assert abs((t - self.own[-1]) / self.units(1) - 0.336) < slack, "pulses of 35 us"
        self.show(t)

    def show(self, t, others=0):
        self.others += others
        level = int(self.tx or self.others > 0)
        if level == self.level:
            return
        self.level = level
        self.w.drive(1, level, t + self.units(0.01))
        if level:
            self.bus.append(t)
            if self.begun is None:
                self.begun, self.data, self.lost, self.pause = t, b"", False, (t - self.quiet) / self.units(1)
                self.w.later(t + self.units(10.5), self.character)

    def character(self, t):
        first = self.begun + self.units(13 * len(self.data))
        places = [{round((p - first) / self.units(1)) for p in starts} for starts in (self.bus, self.own)]
        bus, own = ([int(n not in pulses) for n in range(11)] for pulses in places)
        for a, b in zip(bus, own):
            assert b or not self.lost, "the chip sends while the bus belongs to another device"
            self.lost |= a < b
        byte = sum(bit << n for n, bit in enumerate(bus[1:9]))
        self.data += bytes([byte])
        self.quiet = first + self.units(11)
        if self.pause < 16:                                            # an acknowledge
            self.begun = None
            return
        assert not bus[0] and bus[10] and bus[9] == byte.bit_count() % 2, "start bit, even parity, stop bit"
        if len(self.data) < 6 or len(self.data) < 8 + (self.data[5] & 15):
            self.w.later(first + self.units(23.5), self.character)
            return
        assert self.pause > (53 if self.data[0] & 0x24 == 0x24 else 50) - 0.05, "the bus was not free for long enough"
        self.telegrams.append((self.data, not self.lost))
        self.pauses.append(self.pause)
        self.begun = None
        if self.answers and (answer := self.answers.pop(0)):
            self.say(self.quiet + self.units(15), [answer[0]], answer[1])


async def knx(bench):
    baud = 192000 if bench.grid else 9600                              # the simulated chip runs 20 times as fast
    w = await bench.open(program("knx", BAUD=baud), modes={1: "in"}, low=[1])
    line = KnxLine(w, 1 / baud)
    ack, nack, busy = (0xCC, 0), (0x0C, 0), (0xC0, 0)
    first = knx_telegram("b011c06001e10081")                           # of higher priority
    lower = knx_telegram("bc11c06001e10081")                           # differs in the source address
    again = knx_telegram("9c11cc6000e10080")
    long = knx_telegram("bc11050a03ef0080" + bytes(range(0x91, 0x9F)).hex())
    alarm = knx_telegram("b811cc6000e10081")
    jobs = [(KNX_RECORDED, [first], [ack, nack, ack], [(first, False), (KNX_RECORDED, True), (again, True)], 0x1CC),
            (alarm, [], [ack], [(alarm, True)], 0x0CC)]
    if not bench.grid:
        jobs += [(KNX_RECORDED, [lower], [None, ack], [(lower, False), (KNX_RECORDED, True)], 0x0CC),
                 (long, [], [ack], [(long, True)], 0x0CC),
                 (KNX_RECORDED, [], [busy] * 4, [(KNX_RECORDED, True)] + [(again, True)] * 3, 0x3C0),
                 (KNX_RECORDED, [], [None, (0xCC, 1), nack], [(KNX_RECORDED, True)] + [(again, True)] * 3, 0x301)]
    for telegram, line.rivals, line.answers, wanted, result in jobs:
        line.telegrams, line.pauses, before = [], [], len(w.words[0])
        w.send([len(telegram) - 1, *big(telegram[:-1])])
        await w.play((330 * len(wanted) + 200) / baud + 9 * w.latency, until=lambda: len(w.words[0]) > before)
        assert line.telegrams == wanted and w.words[0][before:] == [result], f"{result:x}"
        assert all(p < 70 for p in line.pauses[1:]), "the next attempt comes soon, also when it waited in vain for an acknowledge"
    if not bench.grid:
        w.send([8, *big(alarm[:-1])])
        line.telegrams, line.answers = [], [None, ack]
        line.say(w.now + w.units(40 / baud), first)                    # the bus is taken while the chip still waits for it
        await w.play(600 / baud + 9 * w.latency, until=lambda: len(w.words[0]) > len(jobs))
        assert line.telegrams == [(first, False), (alarm, True)] and w.words[0][-1] == 0xCC
    assert not await w.flags()
    return w


# -- IRIG-B: IRIG Standard 200-04, 3.2 for frames and markers, table 6-5 for the bits, table 6-8 for the pulses,
#    https://www.irigb.com/pdf/wp-irig-200-04.pdf. Its figure 6-2 draws a whole frame, day 173 of 2003 at 21:18:42: here pulse by pulse,
#    P for 8 ms, 1 for 5 ms and 0 for 2 ms, from the reference marker on

IRIG_FIGURE = ("P01000001P 000101000P 100000100P 110001110P 100000000P "
               "110000000P 000000000P 000000000P 010011011P 101010010P").replace(" ", "")


def irig_fields(when, control=0):
    """The bits between the markers of a frame, first bit lowest."""
    bcd = lambda n: n % 10 | n // 10 << 5
    day, seconds = when.timetuple().tm_yday, when.hour * 3600 + when.minute * 60 + when.second
    return [bcd(when.second), bcd(when.minute), bcd(when.hour), bcd(day % 100), day // 100, bcd(when.year % 100),
            control & 511, control >> 9, seconds & 511, seconds >> 9]


def irig_frame(when, control=0):
    tenths = [f"{field:09b}"[::-1] + "P" for field in irig_fields(when, control)]
    return "P" + tenths[0][:8] + "P" + "".join(tenths[1:])


class IrigClock:
    """Gives the edges of a clock and reads the frames that belong to them."""

    def __init__(self, w, bit):
        self.w, self.bit, self.seconds = w, bit, []
        w.drive(1, 0)

    def tick(self, t, wire=True):
        """A second begins at t. wire: whether the chip gets to see it."""
        self.seconds.append(t / self.w.units(1))
        if wire:
            self.w.drive(1, 1, t)
            self.w.drive(1, 0, t + self.w.units(20 * self.bit))

    def frame(self, k, late, count=100):
        """The pulses of second k. late: how much after the edge they may begin."""
        pulses = [p for p in highs(self.w, 0) if 0 <= p[0] - self.seconds[k] < (count - 0.5) * self.bit]
        assert len(pulses) == count, "100 pulses in a second"
        assert 0 < pulses[0][0] - self.seconds[k] < late, "on time"
        text = ""
        for i, (rise, end) in enumerate(pulses):
            assert abs(rise - pulses[0][0] - i * self.bit) < 0.001 * self.bit + 2 * self.w.grid, "a pulse every 10 ms"
            width = (end - rise) / self.bit
            kind = min((0.2, 0.5, 0.8), key=lambda wanted: abs(width - wanted))
            assert abs(width - kind) < 0.001 + 2 * self.w.grid / self.bit, "2, 5 or 8 ms"
            text += {0.2: "0", 0.5: "1", 0.8: "P"}[kind]
        return text


async def irig_start(bench, bit, when):
    w = await bench.open(program("irig_b", BIT=f"{bit * 1e6:.0f}us"), modes={1: "in"}, low=[1])
    clock = IrigClock(w, bit)
    w.send(irig_fields(when))
    await w.play(5e-6 + 11 * w.latency)
    return w, clock, w.now + w.units(1e-6)


async def irig_b(bench, bit=10e-6):
    """A thousand times as fast, so that a frame lasts a millisecond. The model also sends the first 21 pulses at the true rate."""
    step, late, drawn = timedelta(seconds=1), 2.1e-6, datetime(2003, 6, 22, 21, 18, 42)
    assert irig_frame(drawn) == IRIG_FIGURE
    if not bench.grid:
        w, clock, start = await irig_start(bench, 10e-3, drawn)
        clock.tick(start)
        await w.play(0.22)
        assert clock.frame(0, late, 21) == IRIG_FIGURE[:21]
    w, clock, start = await irig_start(bench, bit, drawn)
    at = lambda k: start + w.units(k * 100 * bit * 1.00005)            # the clock runs 50 ppm slower than the chip
    reach = lambda k: w.play((at(k) - w.now) / w.units(1))
    # one edge is missing, and in the middle of that second the host sets another time and control bits
    for k in range(5 if bench.grid else 41):
        clock.tick(at(k), k != 2 and k < 35)
    await reach(2.5)
    await w.store(irig_fields(datetime(2004, 12, 31, 23, 59, 58), 0x2A5A5))
    await reach(5.01)
    assert clock.frame(0, late) == IRIG_FIGURE, "as drawn in the standard"
    assert clock.frame(1, late) == irig_frame(drawn + step)
    clock.frame(2, late + 0.01 * bit)
    assert clock.frame(3, late) == irig_frame(datetime(2004, 12, 31, 23, 59, 59), 0x2A5A5)
    assert clock.frame(4, late) == irig_frame(datetime(2005, 1, 1), 0x2A5A5)
    if not bench.grid:                                                 # every kind of carry, each with a time set two seconds before
        times = [datetime(*day, 23, 59, 59) for day in ((2003, 12, 31), (2004, 12, 30), (2099, 12, 31), (2026, 4, 9), (2026, 7, 18))]
        times += [datetime(2026, 1, 1, *t) for t in ((9, 59, 59), (19, 59, 59), (0, 8, 31), (12, 34, 9), (18, 12, 15))]
        for n, when in enumerate(times):
            k = 5 + 3 * n
            await reach(k + 0.5)
            await w.store(irig_fields(when - step))
            await reach(k + 3.01)
            assert clock.frame(k + 1, late) == irig_frame(when), when
            assert clock.frame(k + 2, late) == irig_frame(when + step), when
        await reach(41.01)                                             # the clock is gone, which must not add up
        for k in range(35, 41):
            assert clock.frame(k, late + 0.01 * bit) == irig_frame(when + (k - 33) * step)
    assert not await w.flags()
    return w


CASES = {"arinc429": arinc429, "arinc429_slow": lambda bench: arinc429(bench, 12500),
         "sent": sent, "sent_pause": lambda bench: sent(bench, 300),
         "biss_c": biss_c, "biss_c_long_line": lambda bench: biss_c(bench, 100, 10), "ssi": ssi, "dcc": dcc,
         "hdlc": hdlc, "van": van, "can_fd": can_fd,
         "mbus_meter": mbus_meter, "mbus": mbus, "mil1553": mil1553, "knx": knx, "irig_b": irig_b}
