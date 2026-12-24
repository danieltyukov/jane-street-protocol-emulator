# SPDX-License-Identifier: Apache-2.0
"""The chip as the device: something else gives the clock and asks."""
import random
import zlib

from protocols.bench import program
from protocols.devices import I2cController, SpiController, UsbHost, ethernet_send


async def i2c_memory(bench, rate=400000):
    w = await bench.open(program("i2c_memory"), modes={0: "od", 1: "od"})
    await w.store([0x40 + i for i in range(16)])
    t = w.now / 256 / w.clock
    c = I2cController(w, 0x50, [("w", [0x02, 0xDE, 0xAD]), ("w", [0x01]), ("r", 4)], rate, t + 30e-6)
    await w.play(c.end - t)
    assert c.check() == [[0x41, 0xDE, 0xAD, 0x44]]
    # another address is left alone, and the memory still answers afterwards
    t = w.now / 256 / w.clock
    other = I2cController(w, 0x51, [("w", [0x02, 0x00])], rate, t + 30e-6)
    await w.play(other.end - t)
    assert all(w.level(1, w.units(x)) for x in other.acks)
    t = w.now / 256 / w.clock
    c = I2cController(w, 0x50, [("w", [0x02]), ("r", 1)], rate, t + 30e-6)
    await w.play(c.end - t)
    assert c.check() == [[0xDE]] and not await w.flags()
    return w


async def spi_flash(bench, rate=400000):
    w = await bench.open(program("spi_flash"), modes={0: "in", 1: "in", 2: "tri", 3: "pp", 4: "in"})
    await w.store([0x03020100, 0x07060504, 0x0B0A0908])
    t = w.now / 256 / w.clock
    c = SpiController(w, [[0x9F, 0, 0, 0], [0x05, 0], [0x03, 0, 0, 3, 0, 0, 0, 0], [0xAB, 0], [0x03, 0, 0, 0, 0]],
                      rate, t + 30e-6)
    await w.play(c.end - t)
    got = c.answers()
    assert got[0][1:] == [0xEF, 0x40, 0x16] and got[1][1:] == [0] and got[2][4:] == [3, 4, 5, 6] and got[4][4:] == [0]
    assert got[3] == [0xFF, 0xFF], "the output must stay off for a command it does not know"
    assert not await w.flags()
    return w


def request(kind, code, value=0, index=0, length=0):
    return ("control", bytes([kind, code]) + b"".join(x.to_bytes(2, "little") for x in (value, index, length)))


async def usb_mouse(bench, rate=1.5e6):
    """A computer finds the mouse, gives it an address, reads what it is and asks for movements."""
    w = await bench.open(program("usb_mouse"), modes={0: "tri", 2: "tri"}, low=[0])
    descriptor = lambda number, length, kind=0x80: request(kind, 6, number, 0x409 if number >> 8 == 3 else 0, length)
    host = UsbHost(w, [
        ("reset",), ("alive",), descriptor(0x100, 64), ("reset",), request(0, 5, 42), ("alive",), descriptor(0x100, 18),
        descriptor(0x200, 9), descriptor(0x200, 255), descriptor(0x300, 255), descriptor(0x301, 255), request(0, 9, 1),
        request(0x21, 10), descriptor(0x2200, 50, 0x81), descriptor(0x600, 10), request(0x80, 0, 0, 0, 2),
        ("alive",), ("interrupt", 1, None)], rate)
    await w.play(6e-3, until=lambda: host.done)
    assert host.done, (host.stage, len(host.results))
    answers = [r for r in host.results if r is not None]
    first, address, device, short, config, languages, name, _, _, usage, unknown, status, idle = answers
    assert first == device and len(device) == 18 and device[:2] == b"\x12\x01" and address == b""
    assert len(config) == 34 == int.from_bytes(config[2:4], "little") and short == config[:9]
    assert languages == b"\x04\x03\x09\x04" and name[2:].decode("utf-16le") == "Vernier" and name[0] == len(name)
    assert usage[:2] == b"\x05\x01" and usage[-1] == 0xC0 and len(usage) == 50 == config[25]
    assert (unknown, status, idle) == ("stall", b"\0\0", "nak")
    for buttons, x, y in ((1, 5, -3), (0, -120, 100), (4, 0, 1)):
        report = bytes([buttons, x & 255, y & 255])
        w.send([int.from_bytes(report, "little")], thread=2)
        await w.play(10e-6 + 4 * w.latency)
        host.more(("alive",), ("interrupt", 1, 8), ("interrupt", 1, None))
        await w.play(200e-6, until=lambda: host.done)
        assert host.results[-2:] == [report, "nak"]
    assert not await w.flags()
    return w


async def ethernet_rx(bench, sizes=(60, 61, 99), seed=1, **line):
    """Frames from another station, with a link pulse, a frame with a wrong bit and noise in between."""
    coin = random.Random(seed)
    w = await bench.open(program("ethernet_rx"), modes={2: "in"}, low=[2])
    w.drive(2, 0)
    seal = lambda data: data + zlib.crc32(data).to_bytes(4, "little")
    for i, size in enumerate(sizes):
        frame = coin.randbytes(size)
        w.drive(2, 1, w.now + w.units(10e-6))                       # a link pulse
        w.drive(2, 0, w.now + w.units(10.1e-6))
        await w.play(60e-6)
        spoiled = bytearray(seal(frame))
        spoiled[coin.randrange(size)] ^= 1 << coin.randrange(8)
        await w.play(ethernet_send(w, 1e-6, bytes(spoiled), seed=seed + i, **line) + 2.2e-6 * size + 10e-6)
        assert not w.words[2]
        await w.play(ethernet_send(w, 1e-6, seal(frame), seed=seed + i, **line) + 2.2e-6 * size + 10e-6 + size / 4 * w.latency,
                     until=lambda: len(w.words[2]) == 1 + (size + 3) // 4)
        length, *words = w.words[2]
        assert length == size and b"".join(x.to_bytes(4, "little") for x in words)[:size] == frame
        w.words[2].clear()
    assert not await w.flags()
    return w
