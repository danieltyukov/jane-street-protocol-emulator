# SPDX-License-Identifier: Apache-2.0
"""The demo board's transport, against a stand-in for the board and for the chip's SPI port as docs/info.md describes it."""
import contextlib
import io
import re
import sys
import types

import pytest
from vernier.demoboard import Board
from vernier.host import DMEM, IDENTITY, IMEM, PIN


class Port:
    """The chip's pins: SPI mode 0, header, eight idle bits before the answer to a read, words that count up in memory."""

    def __init__(self):
        self.memory, self.pins, self.out, self.resets, self.hertz = {0x800: IDENTITY}, 4, 0, 0, None
        self.begin()

    def begin(self):
        self.taken, self.n = 0, 0
        self.answer = [int(x) for x in f"{0b101:016b}"]       # the status word: nothing runs, no words

    def set(self, value):
        before, self.pins = self.pins, value
        if value & 4:
            self.begin()
        elif before & 4 or (before & 1 and not value & 1):    # selected, or a falling clock: the next bit goes out
            self.out = self.answer[self.n] if self.n < len(self.answer) else 0
        elif value & 1 and not before & 1:
            self.taken, self.n = self.taken << 1 | value >> 1 & 1, self.n + 1
            if self.n == 16:
                self.write, self.address = self.taken >> 15, self.taken & 0xFFF
                self.answer += [0] * 8
            if not self.write_now() and self.n >= 24 and (self.n - 24) % 32 == 0:
                self.answer += [int(x) for x in f"{self.memory.get(self.next(), 0):032b}"]
                self.address = self.next(1)

    def next(self, by=0):
        return self.address + (by if self.address < 0x800 else 0)

    def write_now(self):
        if self.n < 16 or not self.write:
            return False
        if self.n > 16 and (self.n - 16) % 32 == 0:
            self.memory[self.address] = self.taken & 0xFFFFFFFF
            self.address = self.next(1)
        return True


class Value:
    """tt.ui_in and tt.uo_out of Tiny Tapeout's library."""

    def __init__(self, chip, out):
        object.__setattr__(self, "chip", chip)
        object.__setattr__(self, "is_out", out)

    def __getattr__(self, name):
        assert name == "value"
        return 0xF0 | self.chip.out if self.is_out else self.chip.pins

    def __setattr__(self, name, value):
        assert name == "value" and not self.is_out
        self.chip.set(value)


class Prompt:
    """A serial port with MicroPython's prompt for programs at the other end."""

    def __init__(self, chip):
        enable = types.SimpleNamespace(enable=lambda: None)
        tt = types.SimpleNamespace(ui_in=Value(chip, False), uo_out=Value(chip, True), mode=None,
                                   shuttle=types.SimpleNamespace(tt_um_danieltyukov_protocol_emulator=enable),
                                   reset_project=lambda on: setattr(chip, "resets", chip.resets + on),
                                   clock_project_PWM=lambda hertz: setattr(chip, "hertz", hertz))
        self.modules = {"ttboard": types.ModuleType("ttboard"), "ttboard.demoboard": types.ModuleType("ttboard.demoboard"),
                        "ttboard.mode": types.ModuleType("ttboard.mode")}
        self.modules["ttboard.demoboard"].DemoBoard = types.SimpleNamespace(get=lambda: tt)
        self.modules["ttboard.mode"].RPMode = types.SimpleNamespace(ASIC_RP_CONTROL=1)
        self.space, self.typed, self.said, self.open = {}, b"", b"", True

    def write(self, data):
        self.typed += data
        if b"\x01" in self.typed:
            self.typed = self.typed.split(b"\x01", 1)[1]
            self.said += b"\r\n>>> \r\nraw REPL; CTRL-B to exit\r\n>"
        while b"\x04" in self.typed:
            code, self.typed = self.typed.split(b"\x04", 1)
            out, wrong = io.StringIO(), b""
            before = {k: sys.modules.get(k) for k in self.modules}
            sys.modules.update(self.modules)
            try:
                with contextlib.redirect_stdout(out):
                    exec(code.decode(), self.space)
            except Exception as e:
                wrong = repr(e).encode()
            finally:
                for k, v in before.items():
                    sys.modules.pop(k) if v is None else sys.modules.update({k: v})
            self.said += b"OK" + out.getvalue().replace("\n", "\r\n").encode() + b"\x04" + wrong + b"\x04>"

    def read(self, n):
        got, self.said = self.said[:n], self.said[n:]
        return got

    def close(self):
        self.open = False


def test_frames():
    chip = Port()
    prompt = Prompt(chip)
    with Board(prompt, mhz=48) as board:
        host, do = board.host, board.do
        assert (chip.hertz, chip.resets) == (48_000_000, 1)
        do(host.check())
        words = [0x01234567, 0xFFFFFFFF, 0, 0x80000001]
        do(host.write(IMEM + 5, *words))
        do(host.write(DMEM, 0xCAFE))
        assert [chip.memory[IMEM + 5 + i] for i in range(4)] == words
        assert do(host.read(IMEM + 5, 4)) == words and do(host.read(DMEM)) == 0xCAFE
        do(host.pin(3, "od", skew=-2))
        assert chip.memory[PIN + 3] == 0x7FE << 8 | 2
        assert do(host.status()).running == 0
        assert chip.pins == 4                                 # deselected between frames
    assert not prompt.open


def test_errors_are_passed_on():
    board = Board(Prompt(Port()))
    with pytest.raises(RuntimeError, match="nonsense"):
        board.run("nonsense")
    silent = types.SimpleNamespace(write=lambda data: None, read=lambda n: b"", close=lambda: None)
    with pytest.raises(TimeoutError):
        Board(silent)


def test_firmware_is_simple_enough():
    """MicroPython lacks parts of the language and the library: only what its documentation lists is imported."""
    from vernier.demoboard import FIRMWARE
    assert set(re.findall(r"^from (\S+)", FIRMWARE, re.M)) == {"binascii", "ttboard.demoboard", "ttboard.mode"}
