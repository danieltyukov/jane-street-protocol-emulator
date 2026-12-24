#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Talks to the CAN, UART, I2C and SPI controllers in the processor side of the Zynq: finished silicon, made by others.

Usage: fpga/zynq.py [file.bit] [can] [sample] [uart] [i2c] [spi] [together]     without a name all of them, 20 seconds
       fpga/zynq.py [file.bit] results.csv                                      the sample point five times, every trial to a file

The bitstream is the one with fpga/pynq_z2/zynq.v at 40 MHz, see fpga/README.md.

The controllers are set up through the ARM debug port on the same JTAG cable. No processor runs. Register names and bits are those of
the Zynq-7000 reference manual (UG585).
"""
import random
import sys
import time

from bench import NACK, READ, START, STOP, Bench, load
from protocols.bench import source
from protocols.devices import can_unstuff, can_wire
from vernier.asm import assemble, link
from vernier.host import DMEM
from vernier.jtag import Board

MHZ = 40
IO_PLL = 1000e6                      # 50 MHz x 20, set up by the Zynq's own start
CPU_1X = 1250e6 / 2 / 6
SLCR, UART, I2C, SPI, CAN, GPIO = 0xF8000000, 0xE0000000, 0xE0004000, 0xE0006000, 0xE0008000, 0xE000A000


NS = 1000 / MHZ / 256                # one unit of T, 1/256 clock


class Zynq(Board):
    extra = "dap create zynq.dap -chain-position arm.tap; target create ps mem_ap -dap zynq.dap -ap-num 0;"

    def __init__(self):
        super().__init__()
        self.here = True                                                   # the FPGA's register is selected
        self.command("poll off")
        self.write(SLCR + 0x008, 0xDF0D)                                   # unlock
        self.write(SLCR + 0x12C, 0x01FFCCCD)                               # bus clocks for all controllers
        self.write(SLCR + 0x154, 20 << 8 | 1)                              # UART: 50 MHz
        self.write(SLCR + 0x158, 5 << 8 | 1)                               # SPI: 200 MHz
        self.write(SLCR + 0x15C, 1 << 20 | 25 << 8 | 1)                    # CAN: 40 MHz
        self.write(SLCR + 0x900, 0xF)                                      # wires between the two sides on
        self.write(SLCR + 0x738, 0x601)                                    # the UART listens to the FPGA, not to its own pin
        for reset, bits in (0x21C, 5), (0x220, 1), (0x224, 1), (0x228, 5):
            self.write(SLCR + reset, bits)
            self.write(SLCR + reset, 0)
        self.write(GPIO + 0x284, 3)
        self.write(GPIO + 0x288, 3)

    def write(self, address, *values):
        """Values that belong to addresses in a row."""
        self.here = False
        self.command(f"ps write_memory 0x{address:x} 32 {{{' '.join(hex(v & 0xFFFFFFFF) for v in values)}}}")

    def read(self, address, count=1):
        self.here = False
        words = [int(w, 0) for w in self.command(f"ps read_memory 0x{address:x} 32 {count}").split()]
        return words[0] if count == 1 else words

    def plug(self, number):
        self.write(GPIO + 0x048, number)

    async def _frame(self, bits, count):
        if not self.here:
            self.command("irscan fpga.tap 0x02")
            self.here = True
        return await super()._frame(bits, count)


# -- The four controllers ------------------------------------------------------------------------------------------------

class Can:
    def __init__(self, zynq):
        self.z = zynq

    def setup(self, prescale=4, before=15, after=4):
        """One bit is 1 + before + after quanta of prescale / 40 MHz, and it is sampled between `before` and `after`."""
        self.z.write(CAN, 0)
        self.z.write(CAN + 0x04, 0)
        self.z.write(CAN + 0x08, prescale - 1)
        self.z.write(CAN + 0x0C, min(after, 4) - 1 << 7 | after - 1 << 4 | before - 1)
        self.z.write(CAN, 2)

    def send(self, identifier, data):
        words = data.ljust(8, b"\0")
        self.z.write(CAN + 0x30, identifier << 21, len(data) << 28, int.from_bytes(words[:4], "big"), int.from_bytes(words[4:], "big"))

    def received(self):
        frames = []
        while True:
            self.z.write(CAN + 0x24, 0xFFF)
            if not self.z.read(CAN + 0x1C) & 0x80:
                return frames
            head, length, high, low = self.z.read(CAN + 0x50, 4)
            data = high.to_bytes(4, "big") + low.to_bytes(4, "big")
            frames.append((head >> 21, data[:length >> 28]))

    def errors(self):
        """The error counters for sending and receiving, and the kinds of errors seen."""
        count = self.z.read(CAN + 0x10)
        return count & 0xFF, count >> 8 & 0xFF, self.z.read(CAN + 0x14)


class Uart:
    def __init__(self, zynq):
        self.z = zynq

    def setup(self, baud=115200, steps=16):
        """8N1. The receiver looks `steps` times in a bit."""
        self.z.write(UART, 0x28)
        self.z.write(UART + 0x04, 4 << 3)
        self.z.write(UART + 0x18, round(IO_PLL / 20 / steps / baud))
        self.z.write(UART + 0x34, steps - 1)
        self.z.write(UART, 3)
        self.z.write(UART, 0x14)
        return IO_PLL / 20 / steps / round(IO_PLL / 20 / steps / baud)     # the rate it really has

    def send(self, data):
        for byte in data:
            self.z.write(UART + 0x30, byte)

    def received(self):
        got = []
        while not self.z.read(UART + 0x2C) & 2:
            got.append(self.z.read(UART + 0x30) & 0xFF)
        return bytes(got)


class I2c:
    def __init__(self, zynq):
        self.z = zynq

    def controller(self, rate=390e3):
        self.divide = round(CPU_1X / 22 / rate) - 1
        return CPU_1X / 22 / (self.divide + 1)

    def _go(self, address, reading, count):
        self.z.write(I2C, self.divide << 8 | 0x40 | 0x0E | reading)
        self.z.write(I2C + 0x10, 0x2FF)
        self.z.write(I2C + 0x14, count if reading else 0)

    def write(self, address, data):
        self._go(address, 0, 0)
        for byte in data:
            self.z.write(I2C + 0x0C, byte)
        self.z.write(I2C + 0x08, address)
        self._done()

    def read(self, address, count):
        self._go(address, 1, count)
        self.z.write(I2C + 0x08, address)
        self._done()
        return bytes(self.z.read(I2C + 0x0C) & 0xFF for _ in range(count))

    def _done(self):
        end = time.time() + 1
        while not (state := self.z.read(I2C + 0x10)) & 0x2FD:
            if time.time() > end:
                raise TimeoutError("the I2C controller does not finish")
        if state & 0x2FC:
            raise RuntimeError(f"I2C state {state:x}")

    def target(self, address):
        """It gives up when the clock stays low for too long. Between two words from the laptop that is a matter of its divider."""
        self.z.write(I2C, 0x0748)
        self.z.write(I2C + 0x1C, 0xFF)
        self.z.write(I2C + 0x08, address)
        self.z.write(I2C + 0x10, 0x2FF)

    def received(self):
        got = []
        while self.z.read(I2C + 0x04) & 0x20:
            got.append(self.z.read(I2C + 0x0C) & 0xFF)
        return bytes(got)

    def answer(self, data):
        """Only once it has been asked."""
        for byte in data:
            self.z.write(I2C + 0x0C, byte)


class Spi:
    def __init__(self, zynq):
        self.z = zynq

    def setup(self, controller, divide=7):
        """Mode 0. As controller at 50 MHz / 2^(divide + 1), with the first select line."""
        self.z.write(SLCR + 0x158, (20 if controller else 5) << 8 | 1)     # a target looks at its clock line with 200 MHz
        self.z.write(SPI + 0x14, 0)
        self.received()
        self.z.write(SPI, 0x3C00 | 0x4000 | divide << 3 | 1 if controller else 0)
        self.z.write(SPI + 0x24, 8)
        self.z.write(SPI + 0x14, 1)

    def select(self, on):
        self.z.write(SPI, self.z.read(SPI) & ~0x3C00 | (0x3800 if on else 0x3C00))

    def answer(self, data):
        for byte in data:
            self.z.write(SPI + 0x1C, byte)

    def received(self):
        got = []
        while self.z.read(SPI + 0x04) & 0x10:
            got.append(self.z.read(SPI + 0x20) & 0xFF)
        return bytes(got)

    def transfer(self, data):
        self.select(True)
        self.answer(data)
        got, end = b"", time.time() + 1
        while len(got) < len(data) and time.time() < end:
            got += self.received()
        self.select(False)
        return got


# -- What is tried -------------------------------------------------------------------------------------------------------

class Zbench(Bench):
    def __init__(self):
        self.board, self.mhz = Zynq(), MHZ
        self.host, self.do = self.board.host, self.board.do

    def wait(self, thread, count, seconds=1.0):
        """Until so many words have come from a thread. Returns and forgets them."""
        got, end = self.host.received[thread], time.time() + seconds
        while len(got) < count:
            self.do(self.host.poll())
            if time.time() > end:
                raise TimeoutError(f"{len(got)} of {count} words; flags {self.do(self.host.flags())}")
        words = got[:count]
        del got[:count]
        return words

    def run_text(self, text, modes, **settings):
        self.do(self.host.stop(0, 1, 2, 3))
        self.do(self.host.poll())
        for p in range(8):
            self.do(self.host.pin(p, modes.get(p, "in")))
        prog = text if not isinstance(text, str) else assemble(text, settings=settings)
        self.do(self.host.load(prog))
        self.do(self.host.clear())
        for w in self.host.received:
            w.clear()
        self.do(self.host.start(*prog.entry))

    def quiet(self):
        flags = self.do(self.host.flags())
        assert not any(flags[k] for k in ("late", "blur", "lost", "close", "fault")), flags


def frame(rng, size=None):
    return rng.randrange(0x7F0), rng.randbytes(rng.randrange(9) if size is None else size)


def words(identifier, data):
    whole = data.ljust(8, b"\0")
    return [identifier | len(data) << 16, int.from_bytes(whole[:4], "big"), int.from_bytes(whole[4:], "big")]


def can(b, rng, count=200, rounds=100):
    b.board.plug(1)
    node = Can(b.board)
    node.setup()
    node.received()
    b.run("can", {0: "od"})
    for _ in range(count):
        mine, other = frame(rng), frame(rng)
        for w in words(*mine):
            b.do(b.host.send(0, w))
        assert b.wait(0, 1) == [0] and b.wait(1, 3) == words(*mine), "a frame of the chip"
        assert node.received() == [mine]
        node.send(*other)
        assert b.wait(1, 3) == words(*other), "a frame of the controller"
    b.quiet()
    assert node.errors() == (0, 0, 0), node.errors()
    print(f"CAN at 500 kbit/s: {count} frames each way, all right and acknowledged, error counters 0")
    node.setup(prescale=64)                                               # slow enough to have both ready during another frame
    b.run("can", {0: "od"}, BIT="32us")
    lost = 0
    for _ in range(rounds):
        first, mine, other = frame(rng, 8), frame(rng), frame(rng)
        node.send(*first)                                                 # both get their next frame while this one is on the bus
        node.send(*other)
        for w in words(*mine):
            b.do(b.host.send(0, w))
        result = b.wait(0, 1)[0]
        if mine[0] < other[0]:
            assert result == 0
            order = [first, mine, other]
        else:
            bits = [f"{x[0]:011b}" for x in (mine, other)]
            assert result == 0x102 + next(i for i in range(11) if bits[0][i] != bits[1][i]), (hex(result), bits)
            order = [first, other, mine]
            lost += 1
            for w in words(*mine):
                b.do(b.host.send(0, w))
            assert b.wait(0, 1) == [0]
        got = b.wait(1, 9)
        assert [got[i:i + 3] for i in (0, 3, 6)] == [words(*x) for x in order], "the order on the bus"
        assert node.received() == [mine]
    b.quiet()
    assert node.errors()[:2] == (0, 0), node.errors()
    print(f"CAN at 31 kbit/s: {rounds} times both start in the same bit. The lower identifier won each time, {rounds - lost} times the chip's,\n"
          f"  the loser stopped at the right bit, and its frame came next")


# Plays a frame edge by edge from data memory and counts how often somebody acknowledges it. Each time it starts at another
# fraction of the time between two looks of the controller, so that all of them are equally frequent.
PLAY = f"""
.clock {MHZ}MHz
.equ EDGES 0
.equ BIT 2us
.equ LOOK 100ns                  ; between two looks of the controller
.thread 0
        sync 64clk
        pin  1, 1
next:   pop  r0
        li   r5, 0
        li   r6, 0
frame:  sync 64clk
        adv  r6
        liw  r3, LOOK * 618 / 1000
        add  r6, r6, r3
        liw  r3, LOOK
        blt  r6, r3, ready
        sub  r6, r6, r3
ready:
        li   r1, 0
        li   r2, 0
edges:  ld   r3, [r1]
        adv  r3
        pin  1, r2
        xor  r2, r2, 1
        add  r1, r1, 1
        blt  r1, EDGES, edges
        ld   r3, [r1]
        adv  r3
        wait 0                   ; the middle of the acknowledge slot
        in   r3
        and  r3, r3, 1
        xor  r3, r3, 1
        add  r5, r5, r3
        adv  30 * BIT
        wait 0
        sub  r0, r0, 1
        bne  r0, 0, frame
        push r5
        beq  r0, r0, next
"""


def sample_frame():
    """A frame with a rising edge that can move through a whole bit: misread, it is a frame with a wrong checksum and nothing worse,
    and no other edge comes before it that the controller could follow."""
    for ident in range(0x100, 0x200):
        wire = can_wire(ident, b"") + "1"
        for k in range(2, 6):
            if wire[:k] == "0" * k and wire[k:k + 3] == "111":
                bad = wire[:k] + "0" + wire[k + 1:-1]
                try:
                    if len(can_unstuff(bad) or "") == len(can_unstuff(wire[:-1]) or "x"):
                        return wire, k
                except AssertionError:
                    pass
    raise LookupError("no such frame")


def sample(b, rng, tries=55, step=5, runs=1, file=None):
    """Finds out when the controller looks at a bit, from outside, for thirteen settings of its registers.

    By the CAN specification a bit starts with the quantum in which the controller sees the edge of the start bit. So it reads the
    line up to one quantum earlier than its registers say, half a quantum on average."""
    b.board.plug(1)
    node = Can(b.board)
    wire, k = sample_frame()
    at = [i for i in range(len(wire)) if wire[i] != ("1" + wire)[i]]       # the bits that begin with an edge
    moved = at.index(k)
    bit = 2000
    times = [i * bit for i in at] + [(len(wire) + 0.5) * bit]              # in ns; the last one is the middle of the acknowledge slot
    found, loaded = {}, None
    for run in range(runs):
        for look, before in [(100, n) for n in range(11, 17)] + [(125, n) for n in range(7, 14)]:
            if loaded != look:
                b.run_text(PLAY, {0: "od"}, EDGES=len(at), LOOK=f"{look}ns")
                loaded = look
            node.setup(look // 25, before, bit // look - 1 - before)
            point = (1 + before) * look
            shifts = range(point - look - 30, point + 31, step)
            good = []
            for shift in shifts:
                t = [round(x / NS) for x in times]
                t[moved] = round((k * bit + shift) / NS)
                b.do(b.host.write(DMEM, *[y - x for x, y in zip([0] + t, t)]))
                good += b.talk([tries], 1)
                if file:
                    file.write(f"{run + 1},{look},{point},{shift},{good[-1]}\n")
            assert good[0] == tries and good[-1] == 0, good
            found.setdefault((look, point), []).append(shifts[0] - step / 2 + step * sum(good) / tries)
    b.quiet()
    print("CAN sample point, in ns after the start of a bit\n  quantum   registers   expected   measured")
    for (look, point), middles in found.items():
        print(f"  {look:4d} {point:11d} {point - look / 2:12.1f}   {min(middles):7.1f}" + (f" to {max(middles):.1f}" if runs > 1 else ""))
    print(f"  never more than {max(abs(m - point + look / 2) for (look, point), ms in found.items() for m in ms):.1f} ns off")


def uart(b, rng, count=40):
    b.board.plug(1)
    node = Uart(b.board)
    rate = node.setup()
    b.run("uart_tx", {2: "pp"}, TX=2)
    for _ in range(count):
        data = rng.randbytes(16)
        for x in data:
            b.do(b.host.send(0, x))
        time.sleep(0.002)
        assert node.received() == data
    b.quiet()
    b.run("uart_rx", {}, RX=3)
    for _ in range(count):
        data = rng.randbytes(16)
        for i in range(0, 16, 4):                                         # as many as the chip can keep for the laptop
            node.send(data[i:i + 4])
            assert bytes(b.wait(0, 4)) == data[i:i + 4]
    b.quiet()
    print(f"UART at {rate:.0f} baud: {16 * count} bytes each way, all right")
    good = []
    for permille in range(-80, 81, 5):
        b.run("uart_tx", {2: "pp"}, TX=2, BAUD=round(rate * (1 + permille / 1000)))
        node.received()
        data = bytes(rng.randrange(256) for _ in range(32))
        b.board.write(UART + 0x14, 0xFFFF)
        for x in data:
            b.do(b.host.send(0, x))
        time.sleep(0.004)
        if node.received() == data and not b.board.read(UART + 0x14) & 0x40:
            good.append(permille)
    assert good == list(range(good[0], good[-1] + 1, 5)), good
    print(f"  it still understands the chip from {good[0] / 10:+.1f} % to {good[-1] / 10:+.1f} % off its rate")


def i2c(b, rng, rounds=60):
    b.board.plug(0)
    node = I2c(b.board)
    rate = node.controller(195e3)
    b.run("i2c_memory", {0: "od", 1: "od"})
    time.sleep(0.01)
    memory = {}
    for _ in range(rounds):
        at, data = rng.randrange(112), rng.randbytes(rng.randrange(1, 13))
        node.write(0x50, bytes([at]) + data)
        memory.update((at + i, x) for i, x in enumerate(data))
        at = rng.choice([a for a in memory if all(a + i in memory for i in range(len(data)))])
        node.write(0x50, bytes([at]))
        assert node.read(0x50, len(data)) == bytes(memory[at + i] for i in range(len(data)))
    assert all(b.do(b.host.read(DMEM + a)) & 0xFF == x for a, x in memory.items())
    b.quiet()
    print(f"I2C, the chip as memory, {rate / 1000:.0f} kHz: {rounds} times written and read back by the controller, all right")
    b.run("i2c_controller", {0: "od", 1: "od"})
    for _ in range(rounds):
        address, data, answer = rng.randrange(8, 0x78), rng.randbytes(3), rng.randbytes(3)
        node.target(address)
        got = b.talk([START | address << 1, *data[:-1], data[-1] | STOP], 4)
        assert got == [x << 1 for x in (address << 1, *data)], "not acknowledged"
        time.sleep(0.001)
        assert node.received() == data
        node.target(address)
        got = b.talk([START | address << 1 | 1], 1)
        assert got == [(address << 1 | 1) << 1]
        node.answer(answer)
        assert bytes(x >> 1 for x in b.talk([READ, READ, READ | NACK | STOP], 3)) == answer
    assert b.talk([START | (address ^ 1) << 1 | STOP], 1)[0] & 1, "an address that nobody has"
    b.quiet()
    print(f"I2C, the chip as controller: {rounds} targets with random addresses written to and read, all right")


def spi(b, rng, rounds=60):
    node = Spi(b.board)
    pins = dict(MOSI=5, SCK=6, MISO=4, CS=7)
    b.board.plug(1)
    for rate in 1_000_000, 4_000_000:
        node.setup(False)
        b.run("spi_controller", {5: "pp", 6: "pp", 7: "pp"}, RATE=rate, **pins)
        for _ in range(rounds):
            out, back = rng.randbytes(8), rng.randbytes(8)
            node.answer(back)
            got = b.talk([*out[:-1], out[-1] | 0x100], 8)
            assert bytes(got) == back and node.received() == out, (bytes(got).hex(), back.hex())
    b.quiet()
    print(f"SPI, the chip as controller at 1 and 4 MHz: {2 * rounds} transfers of 8 bytes both ways, all right")
    b.run("spi_flash", {2: "pp", 3: "pp"})
    content = rng.randbytes(256)
    for i in range(0, 256, 4):
        b.do(b.host.write(DMEM + i // 4, int.from_bytes(content[i:i + 4], "little")))
    b.board.plug(2)
    node.setup(True, divide=6)
    for _ in range(rounds):
        assert node.transfer(b"\x9f\0\0\0")[1:] == b"\xef\x40\x16"
        at = rng.randrange(240)
        assert node.transfer(bytes([3, 0, 0, at]) + bytes(12))[4:] == content[at:at + 12]
    b.quiet()
    print(f"SPI, the chip as flash memory at 391 kHz: {rounds} times identified and read, all right")


def together(b, rng, rounds=150):
    """A CAN node, a UART transmitter and an SPI controller in the four threads, all busy at the same time."""
    b.board.plug(1)
    bus, line, port = Can(b.board), Uart(b.board), Spi(b.board)
    bus.setup()
    bus.received()
    rate = line.setup()
    port.setup(False)
    prog = link(source("can", MHZ), source("uart_tx", MHZ, TX=2, BAUD=round(rate)),
                source("spi_controller", MHZ, MOSI=5, SCK=6, MISO=4, CS=7, RATE=1_000_000))
    b.run_text(prog, {0: "od", 2: "pp", 5: "pp", 6: "pp", 7: "pp"})
    for _ in range(rounds):
        mine, other, text, out, back = frame(rng), frame(rng), rng.randbytes(4), rng.randbytes(4), rng.randbytes(4)
        port.answer(back)
        jobs = [[(0, w) for w in words(*mine)], [(2, x) for x in text], [(3, x | (i == 3) << 8) for i, x in enumerate(out)]]
        for i in range(4):
            for job in jobs:
                if i < len(job):
                    b.do(b.host.send(*job[i]))
            if i == 1:
                bus.send(*other)
        assert b.wait(0, 1) == [0] and bytes(b.wait(3, 4)) == back
        got = b.wait(1, 6)
        assert sorted([got[:3], got[3:]]) == sorted([words(*mine), words(*other)])
        assert bus.received() == [mine] and port.received() == out
        time.sleep(0.0004)
        assert line.received() == text
    b.quiet()
    assert bus.errors()[:2] == (0, 0)
    print(f"CAN node, UART and SPI controller at the same time: {rounds} rounds, all right")


PARTS = can, sample, uart, i2c, spi, together


def main():
    names = [a for a in sys.argv[1:] if "." not in a]
    for path in sys.argv[1:]:
        if path.endswith(".bit"):
            load(path)
            time.sleep(0.5)
    b = Zbench()
    b.do(b.host.check())
    c = b.do(b.host.calibrate(5))                                         # a wire where no controller answers
    print(f"one output step is {1000 / MHZ / c['out_steps_per_clock']:.3f} ns")
    if sys.argv[1:] and sys.argv[-1].endswith(".csv"):
        with open(sys.argv[-1], "w") as file:
            file.write("run,quantum_ns,sample_point_ns,edge_ns,read_as_1_of_55\n")
            sample(b, None, runs=5, file=file)
    else:
        for part in PARTS:
            if not names or part.__name__ in names:
                part(b, random.Random(part.__name__))
    b.board.close()


if __name__ == "__main__":
    main()
