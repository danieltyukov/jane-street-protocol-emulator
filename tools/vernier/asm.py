# SPDX-License-Identifier: Apache-2.0
"""Assembler for docs/isa.md.

    .clock 60MHz          clock the times below are converted with
    .thread 0             the next instruction is where this thread starts
    .equ NAME expression
    label:  adv 8.68us    times take ns, us, ms or clk; baud(115200) is one bit period
    top(0x1021, 16)       a 16-bit value moved to the top of a word, as CRCs are kept
    liw r1, 10ms          any 32-bit constant, as li and lih
    .data 0x20            what follows goes into data memory from this word on, until the next .thread
    name:   .word 1, 2    labels there are word addresses
    text:   .byte 'a', 0  four in a word, the first in the low bits. A label starts a new word

Usage: python -m vernier.asm program.s [-o program.json]
"""
import argparse
import ast
import json
import operator
import re

from . import isa

BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
          ast.LShift: lambda a, b: int(a) << int(b), ast.RShift: lambda a, b: int(a) >> int(b),
          ast.BitOr: lambda a, b: int(a) | int(b), ast.BitXor: lambda a, b: int(a) ^ int(b), ast.BitAnd: lambda a, b: int(a) & int(b)}


class AsmError(Exception):
    pass


class Program:
    def __init__(self, words, entry, symbols, clock, data=None):
        self.words, self.entry, self.symbols, self.clock = words, entry, symbols, clock
        self.data = data or {}           # what data memory starts with: address -> word

    def as_dict(self):
        return dict(clock=self.clock, entry=self.entry, words=self.words, data=self.data, symbols=self.symbols)


class Assembler:
    def __init__(self, clock=60e6):
        self.clock, self.symbols, self.entry, self.lines = clock, {}, {}, []

    # -- expressions
    def value(self, text):
        text = re.sub(r"(?<![\w.])(\d+(?:\.\d+)?)(ns|us|ms|clk)\b", r"\2(\1)", text.strip())
        try:
            v = self._eval(ast.parse(text, mode="eval").body)
        except (SyntaxError, KeyError, TypeError, ZeroDivisionError) as err:
            raise AsmError(f"cannot evaluate '{text}': {err}") from None
        return int(round(v))

    def _eval(self, n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) == 1:
            return ord(n.value)
        if isinstance(n, ast.Name):
            if n.id not in self.symbols:
                raise AsmError(f"unknown name '{n.id}'")
            return self.symbols[n.id]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return self._eval(n.operand) * (-1 if isinstance(n.op, ast.USub) else 1)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Invert):
            return ~int(self._eval(n.operand))
        if isinstance(n, ast.BinOp) and type(n.op) in BINARY:
            return BINARY[type(n.op)](self._eval(n.left), self._eval(n.right))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "top" and len(n.args) == 2:
            return int(self._eval(n.args[0])) << 32 - int(self._eval(n.args[1]))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and len(n.args) == 1:
            x, per = self._eval(n.args[0]), self.clock * isa.UNITS
            f = dict(ns=lambda: x * 1e-9 * per, us=lambda: x * 1e-6 * per, ms=lambda: x * 1e-3 * per,
                     clk=lambda: x * isa.UNITS, baud=lambda: per / x).get(n.func.id)
            if f:
                return f()
        raise AsmError("unsupported expression")

    # -- operands
    @staticmethod
    def reg(text):
        m = re.fullmatch(r"r([0-7])", text.strip())
        if not m:
            raise AsmError(f"'{text}' is not a register")
        return int(m[1])

    @staticmethod
    def is_reg(text):
        return re.fullmatch(r"r[0-7]", text.strip()) is not None

    def ranged(self, text, bits, is_signed=False):
        v = self.value(text)
        lo, hi = (-(1 << bits - 1), (1 << bits - 1) - 1) if is_signed else (0, (1 << bits) - 1)
        if not lo <= v <= hi:
            raise AsmError(f"{text} = {v} is outside {lo}..{hi}")
        return v & ((1 << bits) - 1)

    def address(self, text):
        m = re.fullmatch(r"\[\s*(r[0-7])\s*(?:([+-].*))?\]", text.strip())
        if not m:
            raise AsmError(f"'{text}' is not an address")
        return self.reg(m[1]), self.ranged(m[2] or "0", 18, True)

    # -- one instruction
    def instruction(self, name, a):
        E, n = isa.encode, len(a)

        def need(k):
            if n != k:
                raise AsmError(f"{name} takes {k} operands, got {n}")
        if name in isa.ALU:
            need(3)
            fn = isa.ALU.index(name)
            if self.is_reg(a[2]):
                return E("alu", self.reg(a[0]), self.reg(a[1]), self.reg(a[2]), fn)
            return E("alui", self.reg(a[0]), self.reg(a[1]), fn, self.ranged(a[2], 18, True))
        if name in isa.COND:
            need(3)
            t = self.ranged(a[2], 9)
            if self.is_reg(a[1]):
                return E("br", isa.COND.index(name), self.reg(a[0]), self.reg(a[1]), t)
            k = self.ranged(a[1], 10, True)
            return E("br", isa.COND.index(name), self.reg(a[0]), k >> 7, (k & 0x7F) << 11 | 1 << 10 | t)
        if name in ("li", "lih"):
            need(2)
            v = self.ranged(a[1], 24, True) if name == "li" else self.ranged(a[1], 8)
            r = self.reg(a[0])
            return isa.OP[name] << 27 | r << 24 | (r << 21 if name == "lih" else 0) | v
        if name in ("ld", "st"):
            need(2)
            ra, imm = self.address(a[1])
            return E("ld", self.reg(a[0]), ra, 0, imm) if name == "ld" else E("st", 0, ra, self.reg(a[0]), imm)
        if name == "adv":
            need(1)
            return E("advr", 0, self.reg(a[0])) if self.is_reg(a[0]) else isa.OP["adv"] << 27 | self.ranged(a[0], 27)
        if name in ("gett", "now"):
            need(1)
            return E("time", self.reg(a[0]), imm=name == "now")
        if name == "pin":
            need(2)
            mask = self.ranged(a[0], 8)
            if self.is_reg(a[1]):
                return E("pinr", 0, self.reg(a[1]), 0, mask << 8)
            return E("pin", imm=mask << 8 | self.ranged(a[1], 8))
        if name == "edge":
            need(4)
            if a[1] not in isa.KIND:
                raise AsmError(f"'{a[1]}' is not rise, fall or either")
            return E("edge", self.reg(a[0]), self.reg(a[2]), 0, isa.KIND[a[1]] << 10 | self.ranged(a[3], 9))
        if name == "cfg":
            need(2)
            if a[0] not in isa.CFG:
                raise AsmError(f"unknown setting '{a[0]}'")
            i = isa.CFG.index(a[0])
            if self.is_reg(a[1]):
                return E("cfg", 0, self.reg(a[1]), 0, i)
            return isa.OP["cfgi"] << 27 | i << 22 | self.ranged(a[1], 22)
        if name in ("send", "both", "sendm", "bothm"):       # m: most significant bit first
            need(2)
            return E(name[:4], 0, self.reg(a[0]), 0, self.count(a[1]) | (len(name) - 4) << 6)
        one = dict(jr=lambda: E("jr", 0, self.reg(a[0])), sett=lambda: E("time", 0, self.reg(a[0]), 0, 2),
                   sync=lambda: E("sync", imm=self.ranged(a[0], 18)),
                   wait=lambda: E("wait", imm=self.ranged(a[0], 18, True)),
                   get=lambda: E("get", self.reg(a[0])), pop=lambda: E("pop", self.reg(a[0])),
                   push=lambda: E("push", 0, self.reg(a[0])), recv=lambda: E("recv", imm=self.count(a[0])),
                   recvm=lambda: E("recv", imm=self.count(a[0]) | 64),
                   signal=lambda: E("signal", imm=self.ranged(a[0], 4)))
        one["in"] = lambda: E("input", self.reg(a[0]))
        if name in one:
            need(1)
            return one[name]()
        if name == "jal":
            need(2)
            return E("jal", self.reg(a[0]), imm=self.ranged(a[1], 9))
        if name in ("halt", "await"):
            need(0)
            return E("halt" if name == "halt" else "wfs")
        raise AsmError(f"unknown instruction '{name}'")

    def count(self, text):
        v = self.value(text)
        if not 1 <= v <= 32:
            raise AsmError(f"{v} bits: must be 1 to 32")
        return v

    # -- whole file
    def assemble(self, text):
        code, stored, place = [], [], None       # place: the next byte in data memory, or None in a thread
        for no, line in enumerate(text.splitlines(), 1):
            line = re.split(r"[;#]", line)[0].strip()
            try:
                while m := re.match(r"(\w+):\s*", line):
                    if m[1] in self.symbols:
                        raise AsmError(f"'{m[1]}' is defined twice")
                    if place is not None:
                        place = place + 3 & ~3
                    self.symbols[m[1]] = len(code) if place is None else place >> 2
                    line = line[m.end():]
                if not line:
                    continue
                name, _, rest = line.partition(" ")
                if name == ".clock":
                    m = re.fullmatch(r"\s*([\d.]+)\s*MHz\s*", rest)
                    if not m:
                        raise AsmError(".clock takes a frequency such as 60MHz")
                    self.clock = float(m[1]) * 1e6
                elif name == ".equ":
                    key, _, expr = rest.strip().partition(" ")
                    self.symbols[key] = self.value(expr)
                elif name == ".thread":
                    self.entry[self.ranged(rest, 2)], place = len(code), None
                elif name == ".data":
                    place = self.ranged(rest or "0", 8) * 4
                elif name in (".word", ".byte") and place is not None:
                    size = 4 if name == ".word" else 1
                    place = place + size - 1 & -size
                    for x in re.split(r",(?![^(]*\))", rest):
                        stored.append((no, place, size, x))
                        place += size
                elif name.startswith("."):
                    raise AsmError(f"unknown directive '{name}'")
                else:
                    args = [x.strip() for x in re.split(r",(?![^(]*\))", rest)] if rest.strip() else []
                    if name == "liw":            # any 32-bit constant, as two instructions
                        if len(args) != 2:
                            raise AsmError("liw takes 2 operands")
                        code.append((no, "li", [args[0], f"((({args[1]}) & 0xffffff) ^ 0x800000) - 0x800000"]))
                        name, args = "lih", [args[0], f"(({args[1]}) >> 24) & 0xff"]
                    code.append((no, name, args))
            except AsmError as err:
                raise AsmError(f"line {no}: {err}") from None
        if len(code) > isa.IMEM_WORDS:
            raise AsmError(f"{len(code)} instructions do not fit in {isa.IMEM_WORDS}")
        words = []
        for no, name, args in code:
            try:
                words.append(self.instruction(name, args))
            except AsmError as err:
                raise AsmError(f"line {no}: {err}") from None
        data = {}
        for no, place, size, text in stored:
            try:
                v = self.value(text)
                if not -(1 << 8 * size - 1) <= v < 1 << 8 * size:
                    raise AsmError(f"{text.strip()} = {v} does not fit")
                if place >> 2 >= isa.DMEM_WORDS:
                    raise AsmError(f"data memory has {isa.DMEM_WORDS} words")
            except AsmError as err:
                raise AsmError(f"line {no}: {err}") from None
            data[place >> 2] = data.get(place >> 2, 0) | (v & (1 << 8 * size) - 1) << 8 * (place & 3)
        return Program(words, self.entry or {0: 0}, dict(self.symbols), self.clock, data)


def assemble(text, clock=60e6):
    return Assembler(clock).assemble(text)


def main():
    p = argparse.ArgumentParser(description="Assemble a Vernier program")
    p.add_argument("source")
    p.add_argument("-o", "--output", help="JSON file (default: a listing on the screen)")
    a = p.parse_args()
    with open(a.source) as f:
        try:
            prog = assemble(f.read())
        except AsmError as err:
            raise SystemExit(f"{a.source}: {err}")
    if a.output:
        with open(a.output, "w") as f:
            json.dump(prog.as_dict(), f)
    else:
        for i, w in enumerate(prog.words):
            print(f"{i:4d}  {w:08x}")


if __name__ == "__main__":
    main()
