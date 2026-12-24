#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Random programs on the chip and on the model, compared instruction by instruction.

Every finished instruction has to match in clock, thread, address, T and result; every output edge has to be where the
model puts it, to one delay step; memory and flags have to agree at the end. The model takes its inputs from what the
chip's edge timers reported, so their rounding does not count as a difference; their accuracy has its own bench.

The simulation uses a delay-line model with one event per edge. The first --detailed programs also run with every delay
step modelled on its own, and the two traces must be the same.

    run.py [--seeds N] [--first N] [--cycles N] [--jobs N] [--src DIR]
"""
import argparse
import heapq
import pathlib
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from vernier import isa  # noqa: E402
from vernier.asm import assemble  # noqa: E402
from vernier.model import World  # noqa: E402


NEAR = 13                                     # 32 clocks instead of 35 ms
RESTARTED = 1 << 20                           # seeds from here on: all threads start again in the middle of a receive


def thread_source(rng, tid, length, shared):
    """A thread that mixes everything. r7 is kept as a time limit, r6 as a loop counter."""
    pins = [tid, tid + 4]                    # threads share pins now and then, to test who goes first
    if shared is not None:
        pins[0] = shared                     # all threads on one pin, so that they often want it in the same clock
    if rng.random() < 0.3:
        pins.append(rng.randrange(8))
    if rng.random() < 0.5:
        pins[:2] = pins[1::-1]               # data and clock on either half of the pins
    mask = sum({1 << p for p in pins})
    reg = lambda: f"r{rng.randrange(6)}"
    L = [f".thread {tid}"]
    if rng.random() < 0.15:                  # a transfer as the very first instruction
        L.append(rng.choice(["send r0, ", "recv "]) + str(rng.randrange(1, 20)))
    L.append(f"li r7, {rng.randrange(20, 400)}clk")
    L += [f"li r{i}, {rng.randrange(-1 << 23, 1 << 23)}" for i in range(6)]
    label = 0

    def setup():
        period = rng.choice([rng.randrange(1024, 3000), rng.randrange(1024, 20000)])
        code = rng.choice([0, 0, 1, 2, 3])
        if code == 2:
            period = max(period, 1536)
        two = f"{pins[0]} | {pins[1]} << 4 | {rng.randrange(2) << 7}"
        clock = rng.choice([0, 0, 8 | pins[1] | rng.randrange(4) << 4]) if code in (0, 1) else 0
        stuff = rng.choice([0, 0, 5 | 16, 6, 3, 2 | 16])
        same = rng.random() < 0.6
        timer = rng.randrange(8)
        yield f"cfg period, {period}"
        yield f"cfg data, {two if not clock else pins[0]}"
        yield f"cfg clock, {clock}"
        yield f"cfg code, {code}"
        yield f"cfg high0, {rng.randrange(600, max(601, period // 2))}"
        yield f"cfg high1, {rng.randrange(600, max(601, period - 520))}"
        yield f"cfg stuff, {stuff}"
        sampled = pins[0] if rng.random() < 0.4 else timer if same else rng.randrange(8)     # often what the thread sends
        yield f"cfg timed, {timer | 8 | sampled << 4}"
        yield f"cfg follow, {rng.choice([0, 0, 1, 2, 3])}"
        width = rng.choice([5, 8, 15, 16, 32])
        yield f"liw r0, top({rng.getrandbits(width) | 1}, {width})"
        yield "cfg poly, r0"
        yield f"cfg crc, {rng.choice(['r0', '0'])}"
        yield f"cfg feed, {rng.randrange(3)}"
        yield f"sync {rng.randrange(20, 80)}clk"
    def hasty():
        """Now and then a setting right behind a transfer, which has to wait until the bits are out or in."""
        return [rng.choice([x for x in setup() if x.startswith("cfg")])] if rng.random() < 0.3 else []

    def checksum():
        return ["li r4, 0", f"ld {reg()}, [r4 + 0x100]"] if rng.random() < 0.3 else []

    if rng.random() < 0.3:                   # with what a run before left behind, if the thread is started again
        L += ["sync 60clk", f"{rng.choice(['send', 'both'])} {reg()}, {rng.randrange(1, 20)}"]
    L += list(setup())
    while len(L) < length:
        if rng.random() <0.02:              # T anywhere in its range, and back
            away = rng.choice([rng.randrange(1 << 31), rng.randrange(1 << 12, 1 << 20)]) * rng.choice([1, -1])
            L += ["now r4", f"liw r3, {away & 0xFFFFFFFF}", "add r4, r4, r3", "sett r4"]
            L += [f"xor {reg()}, {reg()}, {reg()}" for _ in range(rng.randrange(8))]
            if away < 0:                     # what would wait for ever if it lay in the future
                L += rng.sample([f"in {reg()}", f"wait {rng.randrange(-4000, 500)}", f"pin {mask}, {rng.randrange(256)}"], rng.randrange(3))
            L += [f"sync {rng.randrange(4, 60)}clk", f"gett {reg()}", "now r4", "sett r4", f"sync {rng.randrange(20, 60)}clk"]
            continue
        if rng.random() < 0.04:              # an action queued behind a later one, so that its time passes while it waits
            L += [f"sync {rng.randrange(32, 48)}clk", f"adv {rng.randrange(256)}", "gett r4", f"add r3, r4, {rng.randrange(256, 15000)}", "sett r3",
                  f"pin {1 << pins[0]}, {rng.randrange(256)}", "sett r4", f"pin {rng.choice([mask, 1 << pins[1]])}, {rng.randrange(256)}", "sett r3"]
            continue
        if rng.random() < 0.05:              # a word that ends with a stuffed bit, and what comes after it
            limit = rng.choice([2, 3, 5, 6])
            L += [f"cfg period, {rng.randrange(1024, 1800)}", f"cfg data, {pins[0]}", f"cfg code, {rng.randrange(2)}",
                  f"cfg clock, {rng.choice([0, 8 | pins[1]])}", f"cfg timed, {pins[0] << 4 | rng.choice([0, 8]) | rng.choice([pins[0], 7])}",
                  f"cfg stuff, {limit | rng.choice([0, 16])}", f"sync {rng.randrange(20, 60)}clk", f"li r0, {rng.randrange(-1, 1)}",
                  f"both r0, {limit * rng.randrange(1, 3)}", f"{rng.choice(['both r1,', 'recv'])} {rng.randrange(1, 12)}", "get r2", "cfg clock, 0"]
            continue
        k = rng.random()
        if k < 0.30:
            op = rng.choice(isa.ALU)
            L.append(f"{op} {reg()}, {reg()}, {rng.choice([reg(), str(rng.randrange(-131072, 131072))])}")
        elif k < 0.36:
            L.append(f"st {reg()}, [r{rng.randrange(6)}]" if rng.random() < 0.5 else f"ld {reg()}, [r{rng.randrange(6)}]")
        elif k < 0.40:
            L.append(f"{rng.choice(isa.COND)} {reg()}, {rng.choice([reg(), str(rng.randrange(-512, 512))])}, s{tid}_{label}")
            L.append(f"xor {reg()}, {reg()}, {reg()}")
            L.append(f"s{tid}_{label}: add r5, r5, 1")
            label += 1
        elif k < 0.52:
            v = rng.randrange(256)
            L.append(f"pin {rng.choice([mask, 1 << pins[0]])}, {rng.choice([str(v), reg()])}")
            L.append(f"adv {rng.randrange(512, 6000)}")
        elif k < 0.58:
            L += rng.choice([[f"sync {rng.randrange(4, 60)}clk"], [f"wait {rng.randrange(-4000, 500)}"], [f"now {reg()}"], [f"gett {reg()}"],
                             [f"sync {rng.randrange(12, 60)}clk", f"wait {rng.randrange(-2000, 2000)}", f"now {reg()}"]])
        elif k < 0.70:
            if rng.random() < 0.3:
                L.append(f"li r0, {rng.randrange(-1, 1)}")                # nothing but equal bits, which runs into stuffing
            L.append(f"{rng.choice(['send', 'both', 'sendm', 'bothm'])} {rng.choice(['r0', reg()])}, {rng.randrange(1, 33)}")
            L += hasty() or checksum()
        elif k < 0.76:
            L.append(f"{rng.choice(['recv', 'recvm'])} {rng.randrange(1, 33)}")
            L += hasty() or checksum()
        elif k < 0.82:
            L.append(f"get {reg()}")
        elif k < 0.90:
            L.append(f"edge {reg()}, {rng.choice(list(isa.KIND))}, r7, s{tid}_{label}")
            L.append(f"add r5, r5, {rng.randrange(1, 100)}")               # skipped if no edge came
            L.append(f"s{tid}_{label}: xor {reg()}, {reg()}, {reg()}")
            label += 1
        elif k < 0.93:
            L.append(f"in {reg()}")
        elif k < 0.95:
            L.append(f"signal {rng.randrange(16)}")
            if rng.random() < 0.5:
                L += [f"signal {1 << tid}", "await"]
            if rng.random() < 0.3:
                L.append("await")            # until another thread signals, which may be never
        elif k < 0.96:
            L += list(setup())
        elif k < 0.97:
            L += [f"push {reg()}" for _ in range(rng.choice([1, 1, 7]))]      # the queue holds four
        elif k < 0.98:
            L += [f"pop {reg()}" for _ in range(rng.choice([1, 2]))]
            if rng.random() < 0.5:           # T after the wait
                L += rng.choice([[f"gett {reg()}"], [f"adv {rng.randrange(4000)}", f"pin {mask}, {rng.randrange(256)}"],
                                 [f"edge {reg()}, either, r7, s{tid}_{label}", f"s{tid}_{label}: gett {reg()}"]])
                label += 1
        elif k < 0.985:
            L += ["gett r4", f"add r4, r4, {rng.randrange(-300, 3000)}", "sett r4"]
        elif k < 0.99:
            L.append(f"jal r6, sub{tid}")
        else:
            L += [f"li r6, {rng.randrange(1, 4)}", f"l{tid}_{label}: add r1, r1, r6", "sub r6, r6, 1",
                  f"bne r6, 0, l{tid}_{label}"]
            label += 1
    return L + ["halt", f"sub{tid}: add r5, r5, r6", "jr r6"]


def restarted_source(rng, tid):
    """A thread that is nearly always receiving with clock recovery, and whose first instruction asks for T. Started again in the
    middle of a receive, it shows whether a correction from before the start still arrives."""
    return [f".thread {tid}", "get r1", f"cfg period, {rng.randrange(1024, 6000)}", f"cfg timed, {tid | 8 | tid << 4}", "cfg code, 0",
            f"cfg follow, {rng.randrange(1, 4)}", "sync 32clk", f"again{tid}:", "recv 32", "get r2", f"beq r0, r0, again{tid}"]


def stimulus(rng, cycles, busy=False):
    out = []
    quiet = 0 if busy else rng.choice([0, 0, 0x0F, 0xF0])     # pins that nothing outside touches, so that a thread hears itself
    for p in (x for x in range(8) if not quiet >> x & 1):
        t, v = rng.randrange(6000, 20000), 1
        gap = 1500 if busy else rng.choice([1500, 4000, 20000, 200000])
        while t < cycles * 256:
            v ^= 1
            out.append((t, p, v))
            t += rng.randrange(700, gap)
    return sorted(out)


def compare(seed, cycles, exe, keep, detailed=None):
    rng = random.Random(seed)
    who = rng.choice([1, 15, 15, rng.randrange(1, 16)])
    shared = rng.choice([None, None, None, rng.randrange(8)])
    src = "\n".join("\n".join(thread_source(rng, t, rng.randrange(30, 90), shared)) for t in range(4) if who >> t & 1)
    if seed >= RESTARTED:
        who, src = 15, "\n".join("\n".join(restarted_source(rng, t)) for t in range(4))
    prog = assemble(src)
    for name, at in prog.symbols.items():
        if name.startswith("sub") and rng.random() < 0.3:     # end with an operation code that does not exist
            prog.words[at - 1] = rng.randrange(max(isa.OPNAME) + 1, 32) << 27
    with tempfile.TemporaryDirectory() as tmp:
        d = pathlib.Path(keep or tmp)
        d.mkdir(exist_ok=True)
        (d / "prog.s").write_text(src)
        words = prog.words + [0] * (isa.IMEM_WORDS - len(prog.words))
        (d / "prog.hex").write_text("\n".join(f"{w:08x}" for w in words))
        data = [rng.getrandbits(32) for _ in range(256)]
        (d / "data.hex").write_text("\n".join(f"{w:08x}" for w in data))
        (d / "stim.txt").write_text("".join(f"{t} {p} {v}\n" for t, p, v in stimulus(rng, cycles, seed >= RESTARTED)))
        apart = random.Random(f"skew {seed}")                     # every other program runs with skewed pins
        skew = [apart.choice([apart.randrange(-1024, 1024), apart.randrange(-1024, 1024), -1024, 1023]) if seed % 2 else 0 for _ in range(8)]
        entry = sum(pc << 9 * t for t, pc in prog.entry.items())
        near = seed % 4 == 3                                      # these run on a chip with a short memory for a T long gone
        exe, detailed = (x and f"{x}_near" if near else x for x in (exe, detailed))
        again = random.Random(f"restart {seed}")                  # and two of three have threads stopped and started
        t_stop, stops, t_start, starts = 0, 0, 0, 0
        base = again.choice([0, (1 << 24) - again.randrange(20, cycles), again.randrange(1 << 24)]) & ~3    # of the clock counter
        if seed % 3:
            t_stop, t_start = again.randrange(200, cycles * 2 // 3), again.randrange(200, cycles * 2 // 3)
            stops, starts = again.randrange(16), again.randrange(1, 16) & who
        if seed >= RESTARTED:
            stops, t_start, starts = 0, again.randrange(400, cycles - 200), 15
        for sim, name in ((exe, "trace"), (detailed, "trace_detailed")):
            if sim:
                r = subprocess.run(["vvp", "-n", sim, f"+prog={d}/prog.hex", f"+data={d}/data.hex", f"+stim={d}/stim.txt",
                                    f"+trace={d}/{name}.txt", f"+cycles={cycles}", f"+base={base}", f"+entry={entry:x}", f"+who={who:x}",
                                    f"+t_stop={t_stop}", f"+stops={stops:x}", f"+t_start={t_start}", f"+starts={starts:x}",
                                    f"+pins={sum(((s & 0x7FF) << 2 | 1) << 13 * p for p, s in enumerate(skew)):x}"],
                                   capture_output=True, text=True, timeout=300)
                if r.returncode:
                    return f"seed {seed}: simulator: {(r.stdout + r.stderr)[-300:]}", {}
        if detailed and (d / "trace.txt").read_text() != (d / "trace_detailed.txt").read_text():
            return f"seed {seed}: the two delay-line models differ", {}
        lines = [x.split() for x in (d / "trace.txt").read_text().splitlines()]
    for x in lines:                                               # the bench counts from the start, the model as the chip does
        if x[0] not in "FM":
            x[1] = str(int(x[1]) + base * (256 if x[0] == "Y" else 1))
    cycles, t_stop, t_start = cycles + base, t_stop + base, t_start + base
    edges = [(int(a), int(b), int(c, 16), int(v)) for k, a, b, c, v in (x for x in lines if x[0] == "E")]
    pins = [(int(x[1]), int(x[2], 16)) for x in lines if x[0] == "P"]
    mail = [(int(x[1]) + 1, int(x[2]), int(x[3], 16)) for x in lines if x[0] == "W"]
    out = [(int(x[1]) + 1, int(x[2]), int(x[3], 16)) for x in lines if x[0] == "O"]
    w = World(prog, replay=dict(edges=edges, pins=pins, mail=mail, taken=[c for c, _, _ in out]), start=base + 20)
    for t in range(4):
        if stops >> t & 1:
            w.stop(t, t_stop)
        if starts >> t & 1:
            w.start(t, prog.entry[t], t_start)
    w.dmem, w.skew = data, skew
    w.far = 1 << NEAR if near else w.far
    w.trace, w.now = [], base * 256
    end = cycles * 256
    w.at(end, lambda: None)
    while w._heap and w._heap[0][0] < end:
        w.now, _, _, fn, args = heapq.heappop(w._heap)
        fn(*args)
    ours = [x for x in w.trace if x[0] < cycles]
    theirs = [x for x in lines if x[0] == "R" and int(x[1]) < cycles]
    for i in range(max(len(ours), len(theirs))):
        a = ours[i] if i < len(ours) else None
        b = theirs[i] if i < len(theirs) else None
        same = a and b and a[:3] == tuple(map(int, b[1:4])) and a[3] == int(b[4], 16) and (b[5] == "-" or a[4] == int(b[5], 16))
        if not same:
            pc = int(b[3] if b else a[2])
            name = isa.OPNAME.get(prog.words[pc] >> 27) if pc < len(prog.words) else "behind the program"
            m = a and f"clock {a[0]} thread {a[1]} pc {a[2]} T {a[3]:08x} r {a[4]:08x}"
            return f"seed {seed}: instruction {i} ({name}): model {m}, chip {' '.join(b[1:]) if b else None}", {}
    if w.taken != [(t, v) for c, t, v in out if c < cycles]:
        return f"seed {seed}: the words for the host differ", {}
    # edges at the pins
    flagged_edges = slipped = 0
    for p in range(8):
        want = [e for e in w.wave[p][1:] if e[0] < end - 2048]
        have = [(int(x[1]), int(x[3])) for x in lines if x[0] == "Y" and int(x[2]) == p and int(x[1]) < end - 2048]
        flagged = [int(x[1]) for x in lines if x[0] == "C" and int(x[2]) == p]     # edges the chip says it could not place
        for a, b in zip(want, have):
            if a[1] == b[1] and -3 <= b[0] - a[0] <= 3:
                continue
            if a[1] != b[1] or not any(0 <= a[0] // 256 - c <= 8 for c in flagged):
                return f"seed {seed}: pin {p}: model {a}, chip {b}", {}
            flagged_edges += 1
        if abs(len(want) - len(have)) > 1:                   # one may fall on either side of the end
            return f"seed {seed}: pin {p}: model has {len(want)} edges, chip {len(have)}", {}
        slips = [int(x[1]) for x in lines if x[0] == "S" and int(x[2]) == p]
        if slips != [c for c in w.slips[p] if c < cycles]:
            return f"seed {seed}: pin {p}: late edges in clocks {w.slips[p][:4]} in the model, {slips[:4]} on the chip", {}
        slipped += len(slips)
    mem = [int(x[2], 16) for x in lines if x[0] == "M"]
    if mem != w.dmem:
        return f"seed {seed}: data memory differs", {}
    flags = next(x for x in lines if x[0] == "F")
    for i, name in enumerate(("late", "lost", "fault")):
        if int(flags[1 + i], 16) != sum(1 << t.id for t in w.threads if name in t.flags):
            return f"seed {seed}: flag {name} differs", {}
    seen = {}
    for x in theirs:
        n = isa.OPNAME.get(prog.words[int(x[3])] >> 27, "no instruction")
        seen[n] = seen.get(n, 0) + 1
    seen["words to the host"], seen["threads halted"] = len(w.taken), sum(not t.running for t in w.threads)
    seen["pin edges"] = sum(len(x) - 1 for x in w.wave)
    seen["flagged edges"], seen["late edges"] = flagged_edges, slipped
    seen["late programs"] = int(int(flags[1], 16) != 0)
    return None, seen


def judged(seed, *rest):
    try:
        return compare(seed, *rest)
    except ValueError as e:                                       # an x where the chip should have had a number
        return f"seed {seed}: unknown value: {e}", {}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--seeds", type=int, default=40)
    a.add_argument("--first", type=int, default=1)
    a.add_argument("--cycles", type=int, default=6000)
    a.add_argument("--jobs", type=int, default=5)
    a.add_argument("--src", default=str(ROOT / "src"))
    a.add_argument("--detailed", type=int, default=8)
    a.add_argument("--keep", help="folder for one seed's files")
    a = a.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        exe = f"{tmp}/sim"
        src = [str(x) for x in sorted(pathlib.Path(a.src).glob("*.v"))]
        for out, flags in ((f"{exe}{d}{n}", ["-DVN_SETTLE", *f, *g]) for d, f in (("", ["-DVN_FAST"]), ("_detailed", []))
                           for n, g in (("", []), ("_near", [f"-DFAR={NEAR}"]))):
            subprocess.run(["iverilog", "-g2012", *flags, "-o", out, str(ROOT / "test/lockstep/tb.v"), *src], check=True)
        total, bad = {}, []
        with ThreadPoolExecutor(a.jobs) as pool:
            for err, seen in pool.map(lambda s: judged(s, a.cycles, exe, a.keep, exe + "_detailed" if s < a.first + a.detailed else None), range(a.first, a.first + a.seeds)):
                if err:
                    bad.append(err)
                for k, v in seen.items():
                    total[k] = total.get(k, 0) + v
    print("\n".join(bad[:12]))
    print(f"{a.seeds - len(bad)} of {a.seeds} programs agree; " + ", ".join(f"{k} {v}" for k, v in sorted(total.items(), key=lambda x: str(x[0]))))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
