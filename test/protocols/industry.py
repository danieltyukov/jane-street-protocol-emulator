# SPDX-License-Identifier: Apache-2.0
"""Vehicles, machines and measuring instruments. Each judge follows the public description named above it and sees only the wire."""
from protocols.bench import program
from protocols.drawn import pulses


def highs(w, pin, start=0.0):
    """Every high part of the wire that begins at `start` or later and has ended: when it rose and when it fell, in seconds."""
    wave = [(t / w.units(1), v) for t, v in w.wave[pin]]
    return [(t, end) for (t, v), (end, _) in zip(wave, wave[1:]) if v and t >= start]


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


CASES = {"arinc429": arinc429, "arinc429_slow": lambda bench: arinc429(bench, 12500),
         "sent": sent, "sent_pause": lambda bench: sent(bench, 300)}
