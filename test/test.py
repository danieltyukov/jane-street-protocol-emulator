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
from cocotb.triggers import RisingEdge, Timer

HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent)] + [str(p / "tools") for p in HERE.parents if (p / "programs").is_dir()]
from chip import PERIOD, Chip  # noqa: E402
from protocols import buses, decoded, drawn, more, promises, targets, together, uart  # noqa: E402
from protocols.bench import assemble  # noqa: E402
from vernier.host import CAL, ENTRY, FLAGS, FIFO, IMEM, LATE, LOOP, MAIL, NOW, RUN  # noqa: E402
from vernier.isa import CFG  # noqa: E402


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
async def input_edges(dut):
    """Somebody else's edges, 128 of them spread over the clock, and the times the chip notes for them."""
    w = await Chip(dut).open(assemble("""
        cfg  timed, 8
        liw  r7, 100us
        li   r2, 0
        li   r3, 128
        sync 0
next:   edge r1, either, r7, over
        st   r1, [r2]
        add  r2, r2, 1
        bne  r2, r3, next
        li   r2, 0
tell:   ld   r1, [r2]
        push r1
        add  r2, r2, 1
        bne  r2, r3, tell
over:   halt"""), modes={0: "in"}, calibrate=True)
    begin, true = w.now + 64 * 256, []
    for k in range(128):
        true.append(begin + k * (40 * 256 + 75))                        # falling and rising in turn
        w.drive(0, k & 1, true[-1])
    await w.play(5e-3, until=lambda: len(w.words[0]) == 128)
    off = [(seen - t + 2**31) % 2**32 - 2**31 for seen, t in zip(w.words[0], true)]
    ways = off[0::2], off[1::2]
    spread, apart = [max(x) - min(x) for x in ways], sum(ways[1]) / 64 - sum(ways[0]) / 64
    step, ns = 256 / w.calibration["steps_per_clock"], PERIOD * 1e-3 / 256
    dut._log.info("an input step is %.3f ns, falling edges spread %.2f ns, rising %.2f, rise after fall %.2f, all %.2f",
                  step * ns, *(x * ns for x in spread), apart * ns, (max(off) - min(off)) * ns)
    assert len(off) == 128 and not await w.flags()
    assert max(spread) < w.spread * step + 1 and (max(off) - min(off)) * ns < w.reading * 1e9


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
async def words_not_counted(dut):
    """A frame takes no more words than the status in front of it has counted, also when the next one arrives in between."""
    w = await Chip(dut).open(assemble("""
        li   r0, 0x100
next:   pop  r1
        push r0
        add  r0, r0, 1
        sync 32clk
        adv  1250clk
        wait 0
        push r0
        add  r0, r0, 1
        beq  r0, r0, next"""))
    h, first = w.host, 0x100
    for ask in (2, 3, 4):
        await h.write(MAIL, 0)
        await w._clocks(600)
        assert (await h.status()).words == 1
        got = await h.read(FIFO, ask)                       # the next word comes while this one leaves
        assert got[0] == first and (await h.status()).words == 1, f"asked for {ask}"
        assert await h.read(FIFO) == first + 1
        assert (await h.status()).words == 0
        assert (await h.read(FIFO, 2)) and (await h.status()).words == 0
        first += 2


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
async def every_flag(dut):
    """Every bit of the flag register is set by what it stands for and by nothing else, and is cleared alone."""
    w = await Chip(dut).open(assemble("".join(f"""
.thread {t}
next{t}:  pop  r0
        beq  r0, 1, late{t}
        beq  r0, 2, near{t}
        beq  r0, 3, far{t}
        cfg  timed, 8 | {t}
        beq  r0, r0, next{t}
late{t}:  sync 1clk
        gett r1
        pin  1 << {t}, 0
        push r1
        beq  r0, r0, next{t}
near{t}:  sync 64clk                   ; two edges of one pin at the same moment
        pin  1 << {t}, 1 << {t}
        adv  20clk
        pin  1 << {t}, 0
        pin  1 << {t}, 1 << {t}
        beq  r0, r0, next{t}
far{t}:   sync 64clk
        pin  16 << {t}, 16 << {t}
        adv  20clk
        pin  16 << {t}, 0
        pin  16 << {t}, 16 << {t}
        beq  r0, r0, next{t}""" for t in range(4))))
    h = w.host

    async def flags(late=0, blur=0, lost=0, close=0, who=None):
        await w._clocks(40)
        await h.write(0x803, 0xFFFFFFFF)                    # an address without a register: nothing may come of it
        got, want = await h.read(FLAGS), close << 12 | lost << 8 | blur << 4 | late
        assert got & 0xFFCFFFFF == want and who in (None, got >> 20 & 3), f"flags {got:08x}, not {want:08x} from {who}"
        assert int(dut.uo_out.value) >> 6 & 1 == (want != 0)

    await flags()
    first = None                                            # the first late action, whoever is late after it
    seen = 0
    for t in (2, 1, 3, 0):
        await h.send(t, 1)
        await w.play(5e-6, until=lambda: w.words[t])
        first = first or w.words[t][0]
        seen |= 1 << t
        await flags(late=seen, who=2)
        assert await h.read(LATE) == first
    for t in (0, 2, 3, 1):
        await h.write(FLAGS, 1 << t)
        seen &= ~(1 << t)
        await flags(late=seen)

    for p in range(8):
        await h.send(p & 3, 2 + (p >> 2))
        await w._clocks(120)
        await flags(close=1 << p)
        await h.write(FLAGS, 0xFFFFF & ~(1 << 12 + p))      # all the others
        await flags(close=1 << p)
        await h.write(FLAGS, 1 << 12 + p)
        await flags()

    for p in range(8):
        await h.pin(p, "in")
    for t in range(4):
        await h.send(t, 4)
    await w._clocks(60)
    await h.clear()
    for flag in ("blur", "lost"):
        for t in range(4):
            if flag == "blur":                              # comes and goes between two looks at the pin
                for phase in (3000, 5000, 7000, 9000, 11000):
                    await RisingEdge(dut.clk)
                    await Timer(phase, "ps")
                    w.drive(t, 0)
                    await Timer(5000, "ps")
                    w.drive(t, None)
                    await w._clocks(20)
                    if (await h.flags())["blur"]:
                        break
            else:                                           # and nobody fetches these
                for i in range(20):
                    w.drive(t, i & 1)
                    await w._clocks(5)
                w.drive(t, None)
            await flags(**{flag: 1 << t})
            await h.write(FLAGS, 0xFFFFF & ~(1 << {"blur": 4, "lost": 8}[flag] + t))
            await flags(**{flag: 1 << t})
            await h.write(FLAGS, 1 << {"blur": 4, "lost": 8}[flag] + t)
            await flags()


@cocotb.test()
async def every_register(dut):
    """What the host reads from all registers after a reset and after writing ones, unused bits and addresses included."""
    w = await Chip(dut).open(assemble(".thread 3\n sync 1clk\n pin 1, 0\n halt"))
    h, usual = w.host, 128 << 18 | 429 << 8 | 152
    await w._clocks(200)
    assert await h.read(LATE) and await h.read(FLAGS) == 3 << 20 | 8
    dut.rst_n.value = 0
    await w._clocks(5)
    dut.rst_n.value = 1
    await w._clocks(10)

    async def check(**known):
        want = {0x800: 0x564E5231, CAL: usual, **{int(k[1:], 16): v for k, v in known.items()}}
        for a in range(0x800, 0x820):
            got = await h.read(a)
            if a == NOW:
                assert got >> 24 == 0 and (await h.read(a) - got) % (1 << 24) in range(1, 2000)
            else:
                assert got == want.get(a, 0), f"{a:03x} reads {got:08x}, not {want.get(a, 0):08x}"

    await check()
    pins = {f"x{0x810 + p:x}": (0x123 * (p + 1) & 0x7FF) << 8 | p & 3 for p in range(8)}
    for p in range(8):
        await h.write(0x810 + p, 0xFFF80000 | 0xFC | pins[f"x{0x810 + p:x}"])
    await h.write(LOOP, 0xFFFFFFFA)
    await h.write(CAL, 0xFFFFFFFF)
    await check(x806=0xA, x805=0x3FFFFFF, **pins)
    await h.write(CAL, 0xFC000000)
    await check(x806=0xA, x805=0, **pins)
    await h.write(CAL, 0xFFFFFFFF)
    dut.rst_n.value = 0                                     # and a reset clears it all
    await w._clocks(5)
    dut.rst_n.value = 1
    await w._clocks(10)
    await check()
    await h.write(MAIL, 0x89ABCDEF)                         # a word waits for its thread, whatever else is written
    await h.write(LOOP, 0)
    await h.write(IMEM, *assemble(" pop r0\n push r0\n halt").words)
    await h.write(ENTRY, 0)
    await h.start(0)
    await w.play(5e-6, until=lambda: w.words[0])
    assert w.words[0] == [0x89ABCDEF]


@cocotb.test()
async def every_pin_mode(dut):
    """What each mode does with each pin, whatever level the program and its neighbour give it."""
    w = await Chip(dut).open(assemble("next: pop r0\n sync 32clk\n pin 0xff, r0\n beq r0, r0, next"))
    for mode in ("in", "pp", "od", "tri"):
        for p in range(8):
            await w.host.pin(p, mode)
        for y in (0x00, 0xFF, 0x55, 0xAA, 0x33, 0xCC, 0x1B, 0xE4):
            await w.host.send(0, y)
            await w._clocks(100)
            beside = (y & 0x55) << 1 | (y & 0xAA) >> 1
            enable = {"in": 0, "pp": 0xFF, "od": ~y & 0xFF, "tri": beside}[mode]
            assert int(dut.uio_oe.value) == enable, (mode, y)
            assert int(dut.uio_out.value) & enable == (0 if mode == "od" else y & enable), (mode, y)


@cocotb.test()
async def one_thread_stopped(dut):
    """The host stops one thread, and the other three go on. A start lets it begin again."""
    w = await Chip(dut).open(assemble("".join(f"""
.thread {t}
        sync 64clk
        push r7
loop{t}:  adv  40clk
        pin  1 << {t}, 0
        adv  40clk
        pin  1 << {t}, 1 << {t}
        beq  r0, r0, loop{t}""" for t in range(4))))
    await w.play(5e-6)
    for t in range(4):
        await w.host.stop(t)
        await w._clocks(200)                                # what was in its queue has left
        before = [len(x) for x in w.wave[:4]]
        await w._clocks(400)
        moved = [len(x) > n for x, n in zip(w.wave, before)]
        assert moved == [x != t for x in range(4)] and (await w.host.status()).running == 15 & ~(1 << t), (t, moved)
        assert await w.host.read(RUN) == 15 & ~(1 << t)
        await w.host.start(t)
        await w.play(5e-6, until=lambda: len(w.words[t]) == 2)
        assert w.words[t] == [0, 0] and await w.host.read(RUN) == 15


@cocotb.test()
async def after_a_reset(dut):
    """A program that a host loads without clearing anything: all registers are 0, all settings 0 and the line is high."""
    prog = assemble("".join(f"""
.thread {t}
{"".join(f" push r{i}{chr(10)}" for i in range(8))}
        ld   r1, [r0 + 0x100]
        push r1
        cfg  period, 20clk
        cfg  data, {t}
        cfg  timed, {t} << 4 | {t}
        cfg  code, 1
        sync 64clk
        li   r1, 0b0110
        both r1, 4
        get  r2
        push r2
        halt""" for t in range(4)))
    # the chip before the reset: ones in every register and setting, events set, an action waiting, and all threads running
    before = "".join(f"""
.thread {t}
{"".join(f" li r{i}, -1{chr(10)}" for i in range(8))}
{"".join(f" cfg {x}, r0{chr(10)}" for x in CFG)}
        signal 15
        sync 64clk
        adv  100us
        pin  1 << {t}, 0
busy{t}:  beq  r0, r0, busy{t}""" for t in range(4))
    w = await Chip(dut).open(assemble(before))
    await w._clocks(400)
    assert await w.host.read(RUN) == 15
    dut.rst_n.value = 0
    await w._clocks(5)
    dut.rst_n.value = 1
    await w._clocks(10)
    for p in range(8):
        await w.host.pin(p)
    if w.always:
        c, _ = Chip.known
        await w.host.write(CAL, c["high"] << 18 | c["step_len"] << 8 | c["half_steps"])
    await w.host.write(IMEM, *prog.words)
    for t in range(4):
        await w.host.write(ENTRY + t, prog.entry[t])
        begin = len(w.wave[t])
        await w.host.start(t)
        await w.play(20e-6, until=lambda: len(w.words[t]) == 10)
        assert w.words[t] == [0] * 9 + [0b0110], (t, w.words[t])
        assert [v for _, v in w.wave[t][begin:]] == [0, 1] and not await w.flags(t), w.wave[t][begin:]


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
async def can_lengths(dut):
    await decoded.can_lengths(Chip(dut))


@cocotb.test()
async def can_odd_frames(dut):
    await decoded.can_odd_frames(Chip(dut))


@cocotb.test()
async def can_alone(dut):
    await decoded.can_alone(Chip(dut))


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


if more.CASES:
    # They add programs and no new use of the hardware, so the plain netlist is spared them. With the delays of a layout they run too.
    @cocotb.test(skip=not RTL and "ROUTED" not in os.environ)
    @cocotb.parametrize(case=list(more.CASES))
    async def another(dut, case):
        """The protocols of industry.py, chips.py, ports.py and everyday.py."""
        await more.CASES[case](Chip(dut))


@cocotb.test()
@cocotb.parametrize(case=list(drawn.CASES))
async def drawn_by_lot(dut, case):
    """The five protocols of docs/drawn.md."""
    await drawn.CASES[case](Chip(dut))
