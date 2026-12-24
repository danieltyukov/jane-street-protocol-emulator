# SPDX-License-Identifier: Apache-2.0
"""Sentences of docs/isa.md that no protocol test depends on, each as a program with an answer worked out by hand.

The random programs of test/lockstep compare the chip with the model and so cannot find a mistake that both make. These can.
"""
from .bench import assemble


# Thread 1 plays the device: it answers on the same pin, six bits after thread 0 has begun.
ANSWER = """
.thread 0
        cfg  period, 20clk
        cfg  data, 0
        cfg  timed, {timed}
        cfg  code, {code}
        cfg  stuff, {stuff}
        cfg  clock, {clock}
        li   r7, 0
        sync 100clk
        gett r2
        st   r2, [r7]
        signal 2
        li   r0, {word}
        both r0, 5
        recv 8
        get  r1
        push r1
        halt
.thread 1
        cfg  period, 20clk
        cfg  data, 0
        cfg  code, {code}
        li   r7, 0
        await
        ld   r2, [r7]
        sett r2
        adv  6 * 20clk
        li   r1, {answer}
        send r1, 8
        halt
"""

ECHO = """
        cfg  period, {period}
        cfg  code, {code}
        cfg  high0, 0.35us
        cfg  high1, 0.7us
        cfg  stuff, {stuff}
        cfg  data, 0
        cfg  timed, {timed}
        cfg  follow, {follow}
        sync 100clk
        li   r0, {first}
        both r0, 5
        li   r0, 0x5a3c96
        both r0, 24
        get  r1
        push r1
        halt
"""

# name: (source, words for the host)
CASES = {
    # A stuffed bit that the chip sent behind the last bit of a `both` is not taken out of the answer.
    "answer after a stuffed bit, equal bits": (ANSWER.format(clock=0, timed=7, code=0, stuff=16 | 5, word=0, answer=0xB2), [0xB2]),
    "answer after a stuffed bit, ones": (ANSWER.format(clock=0, timed=7, code=0, stuff=5, word=31, answer=0xB2), [0xB2]),
    "answer after a stuffed bit, timed pin": (ANSWER.format(clock=0, timed=0, code=0, stuff=16 | 5, word=31, answer=0x4D), [0x4D]),
    "answer after a stuffed bit, with a clock": (ANSWER.format(clock="8 | 1", timed=7, code=0, stuff=16 | 5, word=0, answer=0xB2), [0xB2]),
    # The same bits come back in every code, also when the stuffed bit does not toggle the line.
    "toggling code, five zeros stuffed": (ECHO.format(period="20clk", code=1, stuff=16 | 5, timed=7, follow=0, first=0), [0x5A3C96]),
    "toggling code, five ones stuffed": (ECHO.format(period="20clk", code=1, stuff=16 | 5, timed=7, follow=0, first=31), [0x5A3C96]),
    "toggling code, ones counted": (ECHO.format(period="20clk", code=1, stuff=5, timed=7, follow=0, first=31), [0x5A3C96]),
}
# Clock recovery has no meaning for pulse widths, and must not harm them.
for follow in range(8):
    CASES[f"pulse widths, follow {follow}"] = (ECHO.format(period="1.25us", code=3, stuff=0, timed=0, follow=follow, first=21), [0x5A3C96])


async def promise(bench, name):
    source, words = CASES[name]
    w = await bench.open(assemble(source))
    await w.play(100e-6, until=lambda: len(w.words[0]) >= len(words))
    assert w.words[0] == words, f"{name}: {[hex(x) for x in w.words[0]]}, not {[hex(x) for x in words]}"
    assert not await w.flags()


PAUSES = [0, 0.1, 0.139, 0.141, 0.2, 0.3]        # s; half the range of the clock counter is 0.14


async def edge_after_a_pause(bench, seconds):
    """A pulse during a long wait for the host is old when the program goes on, however long the wait was."""
    w = await bench.open(assemble("""
        cfg  timed, 8 | 3
        sync 10clk
        pop  r0
        sync 0
        li   r7, 100us
        edge r1, fall, r7, none
        now  r2
        sub  r2, r2, r1
        push r2
        halt
none:   push r7
        halt"""), modes={3: "in"})
    w.drive(3, 0, w.now + w.units(1e-6))
    w.drive(3, 1, w.now + w.units(2e-6))
    await w.play(4e-6)
    await w.pause(seconds)
    w.send([0])
    await w.play(5e-6 + 2 * w.latency)
    assert not w.words[0], "the old edge was used, or hid the new one until the limit"
    w.drive(3, 0)
    await w.play(120e-6, until=lambda: w.words[0])
    assert w.words[0] and w.words[0][0] < 40 * 256, f"after {seconds} s the edge was not seen: {w.words[0]}"
    assert not await w.flags()


async def action_after_a_pause(bench, seconds, first):
    """An action at a time long gone happens at once and is flagged; `sync` opens a lead whatever `adv` did before."""
    w = await bench.open(assemble(f"""
        sync 10clk
        pop  r0
        {first}
        pin  1, 0
        gett r1
        now  r2
        sub  r1, r1, r2
        push r1
        halt"""))
    await w.play(4e-6)
    await w.pause(seconds)
    w.send([0])
    await w.play(20e-6, until=lambda: w.words[0] and w.level(0) == 0)
    assert w.level(0) == 0, f"after {seconds} s the pin did not move"
    if "sync" in first:
        assert not await w.flags() and 0 < w.words[0][0] <= 64 * 256, f"T was {w.words[0][0] / 256} clocks ahead"
    elif seconds:
        assert await w.flags() == {"late"}


async def slow_bits_followed(bench):
    """Clock recovery at 1333 bit/s: an edge 0.4 bit early moves the next sample by as much, and no further."""
    bit = 750e-6
    w = await bench.open(assemble("""
        cfg  timed, 8 | 3 << 4 | 3
        liw  r1, 750us
        cfg  period, r1
        cfg  follow, 1
        sync 10clk
        li   r7, 100us
        edge r1, fall, r7, none
        recv 2
        get  r0
        push r0
none:   halt"""), modes={3: "in"})
    begin = w.now + w.units(10e-6)
    for at, level in ((0, 0), (0.6, 1), (1.3, 0)): w.drive(3, level, begin + w.units(at * bit))
    await w.play(2.7 * bit, until=lambda: w.words[0])
    assert w.words[0] == [2], f"read {w.words[0]}"
    assert not await w.flags()


async def action_after_a_busy_wait(bench, seconds):
    """A program that asks the memory over and over never waits, so nothing takes its T along. Its next action is late all the same."""
    w = await bench.open(assemble("""
.thread 0
        li   r1, 0
        sync 10clk
again:  ld   r0, [r1 + 5]
        beq  r0, 0, again
        pin  1, 0
        halt
.thread 1
        li   r1, 0
        pop  r0
        st   r0, [r1 + 5]
        halt
        .data 5
        .word 0"""))
    await w.play(4e-6)
    await w.pause(seconds)
    assert w.level(0) == 1 and not await w.flags()
    w.send([1], 1)
    await w.play(20e-6, until=lambda: w.level(0) == 0)
    assert w.level(0) == 0, f"after {seconds} s the pin did not move"
    assert await w.flags() == {"late"}


async def action_far_ahead(bench, seconds):
    """An action waits for its time however far ahead it is, up to half the range of T, and a wait for the host does not change that."""
    w = await bench.open(assemble(f"""
        sync 100clk
        pin  1, 0
        li   r0, {round(seconds * 1000)}
next:   adv  1ms
        sub  r0, r0, 1
        bne  r0, 0, next
        pop  r1
        pin  1, 1
        halt"""))
    await w.play(40e-6)
    w.send([0])
    await w.play(20e-6)
    assert w.level(0) == 0 and not await w.flags(), "the action a long way ahead happened at once"
    await w.pause(seconds - 200e-6)
    await w.play(300e-6, until=lambda: w.level(0))
    (fall, _), (rise, level) = w.wave[0][-2:]
    assert level == 1 and not await w.flags()
    late = (rise - fall + w.skipped - w.units(seconds)) / 256
    assert abs(late) < 0.1, f"the action came {late:.2f} clocks after its time"


async def event_before_a_start(bench):
    """A thread that starts has no event of its past: `await` waits for a new one."""
    w = await bench.open(assemble(".thread 0\n sync 300clk\n wait 0\n signal 2\n halt\n .thread 1\n halt"))
    await w.play(12e-6)
    assert not await w.flags()
    await w.again(1, assemble(".thread 1\n await\n push r0\n halt"))
    await w.play(20e-6)
    assert not w.words[1], "a signal from before the start was still there"


async def action_without_a_time(bench):
    """Until a program sets T, T counts as passed: an action happens at once, with the flag, wherever T was left."""
    w = await bench.open(assemble("""
.thread 0
        now  r1
        liw  r2, 100ms
        add  r1, r1, r2
        sett r1
        halt
.thread 1
        halt"""))
    await w.play(3e-6)
    await w.again(0, assemble("pin 1, 0\n halt"))
    await w.play(3e-6)
    assert w.level(0) == 0 and await w.flags() == {"late"}
