#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One-token faults in the design, made by rule and not by choice.

    faults.py list                  every fault: number, file, line, rule, the line before and after
    faults.py apply N OUT           a copy of src/ with fault N
    faults.py run OUT [--jobs J] [--chip] [--only A-B]
                                    runs the tests on each and writes OUT/results.tsv; a second call continues

A fault is caught if a test fails. The tests are tried from quick to slow: the unit benches of the two timing blocks,
up to 224 random programs against the model, and with --chip the protocol programs at the pins (test/test.py). What none
of them notices is either a fault without any effect or a hole in the tests, and is looked at by hand: README.md here
has the verdicts.
"""
import argparse
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[2]
FILES = ["vn_core.v", "vn_pins.v", "vn_rx.v", "vn_host.v", "vn_placer.v", "vn_timer.v", "project.v"]
DEFINED = {"VN_FAST"}


def constant(m, step):
    width, base, digits = m[1], m[2], m[3]
    radix = {"d": 10, "h": 16, "b": 2}[base]
    value = (int(digits, radix) + step) % (1 << int(width))
    text = {"d": f"{value}", "h": f"{value:x}", "b": f"{value:0{len(digits)}b}"}[base]
    return f"{width}'{base}{text}"


# name, pattern, replacement. Every match on a line is a fault of its own.
RULES = [
    ("and to or", r"&&", "||"), ("or to and", r"\|\|", "&&"),
    ("equal to unequal", r"==", "!="), ("unequal to equal", r"!=", "=="),
    ("less to less or equal", r"(?<![<=])<(?![<=])", "<="), ("less to greater", r"(?<![<=])<(?![<=])", ">"),
    ("greater to greater or equal", r"(?<![>=])>(?![>=])", ">="), ("greater or equal to greater", r">=", ">"),
    ("plus to minus", r"(?<=[\w)\]}] )\+(?= )", "-"), ("minus to plus", r"(?<=[\w)\]}] )-(?= )", "+"),
    ("bitwise and to or", r"(?<=[\w)\]}] )&(?= )", "|"), ("bitwise or to and", r"(?<=[\w)\]}] )\|(?= )", "&"),
    ("xor to or", r"(?<=[\w)\]}] )\^(?= )", "|"),
    ("negation dropped", r"(?<![\w)\]])!(?=[\w(])", ""), ("inversion dropped", r"(?<![\w)\]])~(?=[\w({])", ""),
    ("condition inverted", r"\bif \((?!!rst)", "if (!"),
    ("constant one higher", r"(?<![\w'])(\d+)'([dhb])([0-9a-f]+)\b", lambda m: constant(m, 1)),
    ("constant one lower", r"(?<![\w'])(\d+)'([dhb])([0-9a-f]+)\b", lambda m: constant(m, -1)),
    ("bit index one higher", r"(?<=\w)\[(\d+)\]", lambda m: f"[{int(m[1]) + 1}]"),
    ("bit index one lower", r"(?<=\w)\[([1-9]\d*)\]", lambda m: f"[{int(m[1]) - 1}]"),
    ("assignment removed", r"(?<=[ (])[\w\[\]{}, :+*.]+? *<= [^;]+;", ";"),
    ("choice swapped", None, None),
]


def swapped(line):
    """x ? a : b becomes x ? b : a, for choices without brackets or further choices inside."""
    for m in re.finditer(r"\? ([\w'\[\]:.+*]+?) : ([\w'\[\].+*]+)", line):
        yield m.start(), line[:m.start()] + f"? {m[2]} : {m[1]}" + line[m.end():]


def lines(text):
    """The numbers of the lines that are logic in a simulation, not declarations, comments or another technology."""
    active, header, comment = [], False, False
    for i, line in enumerate(text.split("\n")):
        s = line.strip()
        if comment or s.startswith("/*"):
            comment = "*/" not in s
            continue
        if m := re.match(r"`(ifdef|ifndef|else|endif)\s*(\w*)", s):
            if m[1] == "endif": active.pop()
            elif m[1] == "else": active[-1] = not active[-1]
            else: active.append((m[2] in DEFINED) == (m[1] == "ifdef"))
            continue
        if re.match(r"module\b", s): header = True
        if header:
            header = not s.endswith(");")
            continue
        if not all(active) or not s or s.startswith(("`", "//", "for ", "genvar", "integer", "function", "parameter")):
            continue
        yield i, line.split("//")[0].rstrip()


def faults():
    out = []
    for name in FILES:
        text = (ROOT / "src" / name).read_text()
        for i, line in lines(text):
            # in a declaration only what follows the first = is logic
            start = line.index("=") + 1 if re.match(r"\s*(wire|reg|localparam)\b", line) and "=" in line else 0
            if re.match(r"\s*(wire|reg)\b", line) and "=" not in line: continue
            for rule, pattern, to in RULES:
                if pattern is None:
                    found = [x for x in swapped(line) if x[0] >= start]
                else:
                    found = []
                    for m in re.finditer(pattern, line):
                        if m.start() < start or (rule.startswith("bit") and re.search(r"\b(wire|reg)\s*$", line[:m.start()])): continue
                        new = to(m) if callable(to) else to
                        if rule == "condition inverted":
                            # the condition ends where its bracket closes
                            depth, k = 1, m.end()
                            while k < len(line) and depth:
                                depth += {"(": 1, ")": -1}.get(line[k], 0)
                                k += 1
                            if depth: continue
                            found.append((m.start(), f"{line[:m.end()]}!({line[m.end():k - 1]})){line[k:]}"))
                            continue
                        found.append((m.start(), line[:m.start()] + new + line[m.end():]))
                out += [(name, i, rule, line, new) for _, new in found if new != line]
    return list({(f[0], f[1], f[4]): f for f in reversed(out)}.values())[::-1]      # two rules can make the same fault


def apply(fault, to):
    shutil.copytree(ROOT / "src", to, dirs_exist_ok=True)
    if fault is None:
        return
    name, i, _, _, new = fault
    text = (ROOT / "src" / name).read_text().split("\n")
    text[i] = new
    (pathlib.Path(to) / name).write_text("\n".join(text))


BENCHES = [("placer", 220, "DUTY=42"), ("placer", 220, "DUTY=67"), ("placer", 150, "DUTY=67"), ("placer", 150, "MIN=1"), ("placer", 350, "MIN=2"),
           ("timer", 436, "PULSE=0"), ("timer", 436, "PULSE=1"), ("timer", 300, "PULSE=0"), ("timer", 671, "PULSE=0"),
           ("timer", 407, "PULSE=0"), ("timer", 436, "ODD=1")]
PROOFS = ("vn_placer", "vn_store")               # these need sby and z3

# Short tests of the pins, the host port and what the random programs cannot judge, before the many minutes of all.
QUICK = ("'spi/mode=0|uart_receive/error=0.0|lpc|one_frame|first_late|status_word|memories|busy_memory|word_stays|answer|promise/case=[0-4]|"
         "every_|one_thread_stopped|after_a_reset|words_not_counted'")


def run(command, timeout, **where):
    """Like subprocess.run, but a command that takes too long ends together with everything it has started."""
    p = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, **where)
    try:
        out, err = p.communicate(timeout=timeout)
    except BaseException:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        raise
    return subprocess.CompletedProcess(command, p.returncode, out, err)


def tail(text):
    words = [x for x in text.strip().split("\n") if x.strip()]
    return (words[-1] if words else "")[:120].replace("\t", " ")


def check(fault, chip):
    """Returns (verdict, by what). Without a fault it tries the tests on the design as it is."""
    with tempfile.TemporaryDirectory(prefix="vernier-fault-") as d:
        src = pathlib.Path(d) / "src"
        apply(fault, src)
        design = [str(src / f) for f in re.findall(r'^    - "(.*)"', (ROOT / "info.yaml").read_text(), re.M)]
        built = subprocess.run(["iverilog", "-g2012", "-DVN_FAST", "-s", "tt_um_danieltyukov_protocol_emulator", "-o", f"{d}/x",
                                *design], capture_output=True, text=True)
        if built.returncode:
            return "invalid", tail(built.stderr)
        try:
            for block, ps, extra in [x for x in BENCHES if fault is None or fault[0] == f"vn_{x[0]}.v"]:
                subprocess.run(["iverilog", "-g2012", "-P", f"tb_{block}.PS={ps}", "-P", f"tb_{block}.{extra}", "-o", f"{d}/u",
                                str(src / "vn_line.v"), str(src / f"vn_{block}.v"), str(ROOT / f"test/unit/tb_{block}.v")], check=True,
                               capture_output=True)
                r = run(["vvp", "-n", f"{d}/u"], 120)
                if not re.search(r"^PASS", r.stdout, re.M):
                    return "caught", f"unit bench, {ps} ps {extra}"
            if shutil.which("sby") and (fault is None or fault[0][:-2] in PROOFS):
                for block in [x for x in PROOFS if fault is None or fault[0] == f"{x}.v"]:
                    r = run([str(ROOT / "test/formal/run.sh"), str(src), block], 900)
                    if r.returncode == 2:                                 # sby has a counterexample
                        return "caught", "proof"
                    if r.returncode and fault is None:                    # with a fault, the other tests go on
                        return "error", f"the proof did not run: {tail(r.stdout + r.stderr)}"
            subprocess.run(["iverilog", "-g2012", "-DVN_FAST", "-P", "tb_pause.JUMPS=5", "-s", "tb_pause", "-o", f"{d}/w", *design,
                            str(ROOT / "test/unit/tb_pause.v")], check=True, capture_output=True)
            r = run(["vvp", "-n", f"{d}/w"], 120)
            if not re.search(r"^PASS", r.stdout, re.M):
                return "caught", "a long pause"
            work = pathlib.Path(d) / "chip"
            if chip:
                shutil.copytree(ROOT / "test", work, ignore=shutil.ignore_patterns("sim_build", "__pycache__"))
                for folder in ("tools", "programs"):                      # the tests look for these above themselves
                    (pathlib.Path(d) / folder).symlink_to(ROOT / folder)
            # quick ones first, whichever kind they are
            for step in ((1, 4), (5, 20), (1 << 20, 12), (QUICK, 1800), (25, 200), ("", 10800)):
                if isinstance(step[0], int):
                    first, seeds = step
                    r = run([sys.executable, str(ROOT / "test/lockstep/run.py"), "--src", str(src), "--first", str(first), "--seeds",
                             str(seeds), "--cycles", "3000" if seeds < 25 else "6000", "--detailed", "0", "--jobs", "1"], 1800)
                    if r.returncode and "programs agree" not in r.stdout:
                        return "error", f"the random programs did not run: {tail(r.stderr)}"
                    if r.returncode:
                        return "caught", f"random programs {first} to {first + seeds - 1}"
                elif chip:
                    some, limit = step
                    r = run(["make", "-f", "Makefile", f"PWD={work}", f"SRC_DIR={src}"], limit, cwd=work,
                            env={**os.environ, "COCOTB_TEST_FILTER": some, "COCOTB_MAX_FAILURES": "1"})
                    failed = re.findall(r"\*\* (?:test\.)?(\S+)\s+FAIL", r.stdout + r.stderr)
                    if failed or r.returncode or "TESTS=" not in r.stdout + r.stderr:
                        return "caught", "chip: " + (", ".join(failed)[:200] or "no result")
        except subprocess.TimeoutExpired:
            return "caught", "the simulation does not end"
    return "not caught", ""


def main():
    a = argparse.ArgumentParser()
    a.add_argument("what", choices=["list", "apply", "run"])
    a.add_argument("args", nargs="*")
    a.add_argument("--jobs", type=int, default=5)
    a.add_argument("--chip", action="store_true")
    a.add_argument("--only", help="numbers, as 3,7,20-40")
    a = a.parse_args()
    every = faults()
    if a.what == "list":
        for n, (name, i, rule, old, new) in enumerate(every):
            print(f"{n}\t{name}:{i + 1}\t{rule}\t{old.strip()}\t{new.strip()}")
        return
    if a.what == "apply":
        apply(every[int(a.args[0])], a.args[1])
        return
    out = pathlib.Path(a.args[0])
    out.mkdir(parents=True, exist_ok=True)
    table = out / "results.tsv"
    rows = [x.split("\t") for x in table.read_text().splitlines()] if table.exists() else []
    done = {int(r[0]) for r in rows if r[1] != "error"}
    wanted = set(range(len(every)))
    if a.only:
        wanted = {k for r in a.only.split(",") for k in range(int(r.split("-")[0]), int(r.split("-")[-1]) + 1)}

    def one(n):
        try:
            verdict, by = check(every[n], a.chip)
        except Exception as e:                       # one that is not caught here would cancel all that still wait
            verdict, by = "error", tail(f"{type(e).__name__}: {e}")
        name, i, rule, old, new = every[n]
        with table.open("a") as f:
            f.write(f"{n}\t{verdict}\t{by}\t{name}:{i + 1}\t{rule}\t{old.strip()}\t{new.strip()}\n")
    if not shutil.which("sby"):
        print("sby is not installed: the proofs are left out")
    verdict, by = check(None, a.chip)                # first: if the design as it is fails, no verdict means anything
    if verdict != "not caught":
        sys.exit(f"the design as it is fails, so nothing was tried: {by}")
    print("the design as it is passes", flush=True)
    with ThreadPoolExecutor(a.jobs) as pool:
        list(pool.map(one, sorted(wanted - done)))
    rows = [x.split("\t") for x in table.read_text().splitlines()]
    last = {r[0]: r[1] for r in rows}                # an error is tried again in the next run
    print({v: sum(x == v for x in last.values()) for v in ("caught", "not caught", "invalid", "error")})


if __name__ == "__main__":
    main()
