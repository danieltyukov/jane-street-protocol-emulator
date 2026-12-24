# SPDX-License-Identifier: Apache-2.0
"""The whole chip: protocol programs loaded through the host port and judged at the pins.

The same scenarios run on the reference model in test/model. This file also runs on the gate-level netlist.
"""
import os
import pathlib
import random
import shutil
import sys
import tempfile

import cocotb

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent)] + [str(p / "tools") for p in HERE.parents if (p / "programs").is_dir()]
from chip import Chip  # noqa: E402
from protocols import buses, decoded, drawn, promises, targets, together, uart  # noqa: E402
from protocols.bench import assemble  # noqa: E402
from vernier.host import FIFO, MAIL  # noqa: E402


@cocotb.test()
@cocotb.parametrize(duty=[0.5, 0.37, 0.62])
async def calibration(dut, duty):
    w = await Chip(dut, duty).open(assemble("halt"), calibrate=True)
    c = w.calibration
    dut._log.info("calibration %s", c)
    assert c["worst"] < 1.5, "an edge was seen more than a step and a half from where it should be"
    assert abs(c["duty"] - duty) < 0.02
    await w.host.load(assemble("pin 1, 0\nwait 32clk\nhalt"))        # and again with the pin left low
    await w.host.start(0)
    again = await w.host.calibrate()
    assert abs(again["steps_per_clock"] - c["steps_per_clock"]) < 0.5 and again["worst"] < 1.5


@cocotb.test()
@cocotb.parametrize(duty=[0.5, 0.37, 0.62])
async def placement(dut, duty):
    """Two pins change at the same 100 moments, spread over the clock. Edges of one direction have to be on time to one step of
    the delay line and the rounding of the calibration, and a skew has to move a pin by exactly that much.

    A pin uses its two delay lines in turn, so all its rising edges take one line and all its falling edges the other. With
    the wires of a real layout that leaves a constant difference between the directions, and one between pins.

    Where the line is shorter than the longer half of the clock, edges come early by as much as is missing, and the calibration
    has to have said so."""
    w = await Chip(dut, duty).open(assemble("""
again:  pop  r0
        li   r1, 100
        li   r2, 0
        sync 64clk
next:   pin  3, r2
        adv  40clk + 7
        xor  r2, r2, 3
        sub  r1, r1, 1
        bne  r1, 0, next
        beq  r0, r0, again"""), calibrate=True)
    fixed = None
    for skew in (0, 37, 400, -300):
        await w.host.pin(1, "pp", skew)
        w.wave = [[(w.now, 1)] for _ in range(8)]
        w.send([0])
        await w.play(100e-6, until=lambda: min(len(w.wave[p]) for p in (0, 1)) == 101)
        off = {(p, v): [t - i * (40 * 256 + 7) for i, (t, x) in enumerate(w.wave[p][1:]) if x == v] for p in (0, 1) for v in (0, 1)}
        spread = max(max(o) - min(o) for o in off.values())
        mean = {k: sum(o) / len(o) for k, o in off.items()}
        rise_fall = [mean[p, 1] - mean[p, 0] for p in (0, 1)]
        apart = (mean[1, 0] + mean[1, 1] - mean[0, 0] - mean[0, 1]) / 2
        fixed = apart if fixed is None else fixed
        dut._log.info("high %.2f, skew %d: spread %.2f, rise after fall %.2f and %.2f, apart %.2f (1/256 clock)",
                      duty, skew, spread, *rise_fall, apart)
        assert spread < w.spread * 256 / w.calibration["out_steps_per_clock"] + 1 + 256 * w.calibration["short"]
        assert abs(apart - fixed - skew) < 1
        assert max(abs(x) for x in (fixed, *rise_fall)) < w.match
        assert not await w.flags()


@cocotb.test()
@cocotb.parametrize(case=list(promises.CASES))
async def promise(dut, case):
    await promises.promise(Chip(dut), case)


RTL = os.environ.get("GATES") != "yes"            # a netlist has no clock counter to move on


@cocotb.test(skip=not RTL)
@cocotb.parametrize(seconds=[0.1, 0.16, 0.2, 0.3])
async def edge_after_a_pause(dut, seconds):
    await promises.edge_after_a_pause(Chip(dut), seconds)


@cocotb.test(skip=not RTL)
@cocotb.parametrize(seconds=[0.1, 0.16, 0.2, 0.3], first=["", "adv 1us", "adv 1us\n sync 64clk"])
async def action_after_a_pause(dut, seconds, first):
    await promises.action_after_a_pause(Chip(dut), seconds, first)


@cocotb.test()
async def one_frame_per_word(dut):
    """A host may fetch a word and learn from the status in front of it whether it was one. None gets lost, whenever it came."""
    w = await Chip(dut).open(assemble("""
next:   pop  r0
        sync 10clk
        adv  r0
        wait 0
        push r0
        beq  r0, r0, next"""))
    late = 0
    for delay in range(0, 600, 13):
        await w.host.write(MAIL, delay * 256)
        got = []
        for _ in range(4):
            status, (word,) = await w.host._read(FIFO, 1)
            got += [word] if status.words else []
            late += not status.words
        assert got == [delay * 256], f"after {delay} clocks: {got}"
    assert late > 46, "no word came while a frame was on its way"


@cocotb.test()
async def memories_through_the_host(dut):
    """Both memories give back what was written, to their first and last words, in bursts and word by word, while a thread keeps
    data memory busy. A frame that breaks off leaves alone the word it has not finished, and the frame after it."""
    w = await Chip(dut).open(assemble(".thread 0\n li r1, 0\nagain: ld r2, [r1 + 9]\n beq r1, r1, again"))
    rng, frame = random.Random(1), w.host.frame
    for first in (0x400, 0x4F8, 0x003, 0x1F8):              # the thread's program lies in the first three words
        if first == 0x003:
            await w.host.stop(0)
        words = [rng.getrandbits(32) for _ in range(8)]
        await w.host.write(first, *words)
        assert await w.host.read(first, 8) == words
        assert [await w.host.read(first + i) for i in (7, 0, 4)] == [words[i] for i in (7, 0, 4)]
        for bits in (31, 17, 1):
            await frame((0x8000 | first) << bits | rng.getrandbits(bits), 16 + bits)
            assert await w.host.read(first) == words[0], f"{bits} bits of a word were written"
        for count in (9, 20, 24, 37, 40):                   # in the header, in the idle bits, behind them, in the word
            await frame(first + 5 << 40 >> 56 - count, count)
            assert await w.host.read(first + 1, 2) == words[1:3], f"after a frame of {count} bits"


@cocotb.test()
@cocotb.parametrize(loads=[14, 30])
async def busy_memory(dut, loads):
    """Four threads that load without a pause leave the host a turn only now and then. The limits of docs/info.md: a read is right
    behind 14 such instructions, and a write arrives behind 30, also if its frame has ended before its turn came."""
    code = "\n".join(f"        ld r{i % 4 + 1}, [r0 + {i}]" for i in range(loads))
    w = await Chip(dut).open(assemble(
        "\n".join(f".thread {t}\n        li r0, 0\n        beq r0, r0, again" for t in range(4))
        + f"\nagain:\n{code}\n        beq r0, r0, again"))
    rng, have = random.Random(2), [i * 0x01010101 for i in range(64)]
    await w.host.stop(0, 1, 2, 3)
    await w.host.write(0x440, *have)
    await w.host.start(0, 1, 2, 3)
    for i in range(24):
        await w._clocks(rng.randrange(4 * loads + 8))
        at, new = rng.randrange(60), [rng.getrandbits(32) for _ in range(1 + i % 3)]
        await w.host.write(0x440 + at, *new)
        have[at:at + len(new)] = new
        if loads == 14:
            await w._clocks(60 + rng.randrange(64))
            at = rng.randrange(60)
            assert await w.host.read(0x440 + at, 3) == have[at:at + 3], f"read {i}"
    await w._clocks(4 * loads)
    await w.host.stop(0, 1, 2, 3)
    assert await w.host.read(0x440, 64) == have


@cocotb.test()
async def word_stays(dut):
    """A frame that breaks off in the middle of a word for the host has not taken it."""
    w = await Chip(dut).open(assemble(" li r0, 0x5a5\n push r0\n li r0, 0x17\n push r0\n halt"))
    await w._clocks(100)
    for bits in (25, 40, 55):
        await w.host.frame(FIFO << bits - 16, bits)
        assert (await w.host.status()).words == 2, f"after {bits} of 56 bits"
    assert await w.host.read(FIFO, 2) == [0x5A5, 0x17]
    assert (await w.host.status()).words == 0


@cocotb.test()
async def status_word(dut):
    """Every bit of the status, and the output pin that shows the same, before and after what it reports."""
    prog = assemble("""
.thread 0
        pop  r0
        push r0
        push r0
        halt
.thread 1
        pop  r0
        pin  2, 0
        halt
.thread 2
        pop  r0
bad:    halt
.thread 3
        pop  r0
        push r0
        halt""")
    prog.words[prog.symbols["bad"]] = 31 << 27              # an unused operation code
    w = await Chip(dut).open(prog)

    async def expect(running, words=0, thread=0, flag=0, fault=0, mail=0):
        got = await w.host.frame(0x800, 16)
        care = 0xFFFF if words else 0xFFE7                  # with no word there is no thread it comes from
        want = (words > 0) << 15 | mail << 14 | fault << 13 | flag << 12 | running << 8 | words << 5 | thread << 3 | 5
        assert got & care == want, f"status {got:016b}, not {want:016b}"
        assert int(dut.uo_out.value) >> 1 == fault << 6 | flag << 5 | running << 1 | (words > 0)

    async def mail(thread):
        await w.host.write(MAIL + thread, 0x100 + thread)
        await w._clocks(60)

    await expect(0b1111)
    await mail(1)
    await expect(0b1101, flag=1)
    await mail(2)
    await expect(0b1001, flag=1, fault=1)
    await mail(3)
    await expect(0b0001, flag=1, fault=1, words=1, thread=3)
    await mail(0)
    await expect(0b0000, flag=1, fault=1, words=3, thread=3)
    await mail(1)                                           # which has halted and does not fetch it
    await expect(0b0000, flag=1, fault=1, words=3, thread=3, mail=1)
    assert await w.host.read(FIFO) == 0x103
    await expect(0b0000, flag=1, fault=1, words=2, thread=0, mail=1)
    await w.host.poll()
    assert w.words[0] == [0x100, 0x100]
    await w.host.clear()
    await expect(0b0000, fault=1, mail=1)
    await w.host.start(2)                                   # a start clears the fault
    await expect(0b0100, mail=1)


@cocotb.test()
async def first_late_time(dut):
    """A thread that is late all the time, and a host that clears the flag at any moment: the time that comes with the flag is
    always that of the first late action since then."""
    w = await Chip(dut).open(assemble("again: sync 1clk\n pin 2, 0\n beq r0, r0, again"))
    before = None
    for wait in range(24):
        await w._clocks(60 + wait)
        await w.host.clear()
        flags = await w.host.flags()
        assert flags["late"] == 1 and flags["first_late"][0] == 0
        assert flags["first_late"][1] != before, f"cleared {wait} clocks later, the time is still the old one"
        before = flags["first_late"][1]


@cocotb.test()
async def clean_start(dut):
    """A program finds nothing of the one before it: no settings, no registers, no word that nobody took."""
    w = await Chip(dut).open(assemble(".thread 1\n cfg code, 1\n cfg stuff, 6\n cfg data, 2 | 1 << 7\n li r3, 5\n halt"))
    await w.host.write(MAIL + 1, 0x1234)
    await w.again(1, assemble("""
.thread 1
        push r3
        cfg  period, 20clk
        cfg  timed, 7
        sync 32clk
        li   r0, 0xf5
        both r0, 8
        get  r1
        push r1
        pop  r2
        push r2
        halt"""))
    await w.play(20e-6, until=lambda: len(w.words[1]) == 2)
    assert w.words[1] == [0, 0xF5], w.words[1]
    w.send([7], thread=1)
    await w.play(20e-6, until=lambda: len(w.words[1]) == 3)
    assert w.words[1] == [0, 0xF5, 7] and w.level(2) == 1


@cocotb.test()
async def action_without_a_time(dut):
    await promises.action_without_a_time(Chip(dut))


@cocotb.test(skip=not RTL)
async def slow_bits_followed(dut):
    await promises.slow_bits_followed(Chip(dut))


@cocotb.test(skip=not RTL)
@cocotb.parametrize(seconds=[0.1, 0.2])
async def action_after_a_busy_wait(dut, seconds):
    await promises.action_after_a_busy_wait(Chip(dut), seconds)


@cocotb.test(skip=not RTL)
async def action_far_ahead(dut):
    await promises.action_far_ahead(Chip(dut), 0.1)


@cocotb.test()
async def event_before_a_start(dut):
    await promises.event_before_a_start(Chip(dut))


@cocotb.test()
@cocotb.parametrize(baud=[1000000, 3000000])
async def uart_transmit(dut, baud):
    await uart.transmit(Chip(dut), baud)


@cocotb.test()
@cocotb.parametrize(error=[0.0, 0.03, -0.03])
async def uart_receive(dut, error):
    await uart.receive(Chip(dut), 1000000, error)


@cocotb.test()
@cocotb.parametrize(mode=[0, 1, 2, 3])
async def spi(dut, mode):
    await buses.spi(Chip(dut), mode, 15000000 if mode in (0, 3) else 4000000)


@cocotb.test()
@cocotb.parametrize(limits=[(4.1e-9, 2.6e-9), (0.9e-9, 6.3e-9)])
async def margins(dut, limits):
    """The chip measures a device whose setup and hold times are known, and has to find them."""
    found = await buses.margins(Chip(dut), *limits)
    dut._log.info("setup and hold in ns: %s, measured %s", *([round(x * 1e9, 2) for x in y] for y in (limits, found)))
    assert all(abs(a - b) < Chip.margin for a, b in zip(limits, found))


@cocotb.test()
async def i2c(dut):
    await buses.i2c(Chip(dut), stretch=5e-6)


@cocotb.test()
async def lpc(dut):
    """Writes, wait states, and an address where nobody answers."""
    await buses.lpc(Chip(dut))


@cocotb.test()
async def four_at_once(dut):
    """I2C, SPI, a UART and a light strip on one chip, one thread each and all eight pins in use."""
    await together.four(Chip(dut))


SHORT = [c for c in decoded.CASES if not c.slow]


@cocotb.test()
@cocotb.parametrize(case=[c.name for c in SHORT])
async def sigrok(dut, case):
    """Judged by sigrok's decoders where they are installed, and by the device models in any case."""
    case = next(c for c in SHORT if c.name == case)
    w = await decoded.run(Chip(dut), case)
    if shutil.which("sigrok-cli"):
        with tempfile.TemporaryDirectory() as tmp:
            assert decoded.decode(w, case, pathlib.Path(tmp)) == case.expect


@cocotb.test()
async def ethernet(dut):
    chip = Chip(dut)
    chip.always = True          # after a calibration, which times edges on the pin that sends here and has to stop doing so
    await decoded.ethernet(chip)


@cocotb.test()
async def can_stuffed_ends(dut):
    await decoded.can_stuffed_ends(Chip(dut))


@cocotb.test()
async def can_arbitration(dut):
    await decoded.can_arbitration(Chip(dut))


@cocotb.test()
async def i2c_memory(dut):
    await targets.i2c_memory(Chip(dut))


@cocotb.test()
async def spi_flash(dut):
    await targets.spi_flash(Chip(dut))


@cocotb.test()
async def usb_mouse(dut):
    """A computer finds the mouse, gives it an address, reads what it is and asks for movements."""
    await targets.usb_mouse(Chip(dut))


@cocotb.test()
async def ethernet_rx(dut):
    await targets.ethernet_rx(Chip(dut), sizes=(60, 61), rate=10.001e6, jitter=10e-9)


@cocotb.test()
@cocotb.parametrize(case=list(drawn.CASES))
async def drawn_by_lot(dut, case):
    """The five protocols of docs/drawn.md."""
    await drawn.CASES[case](Chip(dut))
