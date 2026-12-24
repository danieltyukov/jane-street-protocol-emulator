# SPDX-License-Identifier: Apache-2.0
"""Judges for the protocol tests. They see only pin waveforms in seconds and know nothing about the chip."""


def level_at(wave, t):
    v = wave[0][1]
    for when, level in wave:
        if when > t:
            break
        v = level
    return v


def seconds(world, pin):
    return [(t / 256 / world.clock, v) for t, v in world.wave[pin]]


def uart_receive(wave, baud, bits=8):
    """A textbook receiver: wait for a falling edge, sample the middle of each bit, demand a stop bit.
    Returns the characters and the largest distance of any edge from its ideal place, in seconds."""
    out, worst, free, bit = [], 0.0, 0.0, 1 / baud
    for t, v in wave[1:]:
        if t < free or v:
            continue
        word = [level_at(wave, t + (i + 0.5) * bit) for i in range(bits + 2)]
        assert word[0] == 0 and word[-1] == 1, f"framing error at {t}"
        out.append(sum(b << i for i, b in enumerate(word[1:-1])))
        for e, _ in wave:
            if t <= e < t + (bits + 1.5) * bit:
                k = (e - t) / bit
                worst = max(worst, abs(k - round(k)) * bit)
        free = t + (bits + 1.5) * bit
    return out, worst


class SpiTarget:
    """Answers each byte with the complement of the byte before it (0xA5 first), in any of the four modes."""

    def __init__(self, world, mode, mosi=0, sck=1, miso=2, cs=3, delay=10e-9):
        self.w, self.cpol, self.cpha = world, mode >> 1, mode & 1
        self.mosi, self.sck, self.miso, self.cs, self.delay = mosi, sck, miso, cs, world.units(delay)
        self.active, self.got = False, []
        world.watch(self.edge)

    def _show(self, t):
        self.w.drive(self.miso, self.out >> 7 & 1, t + self.delay)
        self.out = self.out << 1 & 0xFF

    def edge(self, w, t, pin, level):
        if pin == self.cs:
            self.active = not level
            self.out, self.word, self.n = 0xA5, 0, 0
            if self.active and not self.cpha:
                self._show(t)
            if level:
                w.drive(self.miso, None, t)
                assert self.n == 0, "chip select rose inside a byte"
        elif pin == self.sck and self.active:
            leading = level != self.cpol
            if leading != bool(self.cpha):                    # the sampling edge
                self.word, self.n = self.word << 1 | w.level(self.mosi, t - 1), self.n + 1
                if self.n == 8:
                    self.got.append(self.word)
                    self.out, self.word, self.n = self.word ^ 0xFF, 0, 0
            else:
                self._show(t)


class I2cTarget:
    """A 256-byte memory at one address. Checks the bus rules of fast mode and can stretch the clock."""
    LOW, HIGH, SETUP, HOLD_START = 1.3e-6, 0.6e-6, 100e-9, 0.6e-6

    def __init__(self, world, address=0x50, stretch=0.0, scl=0, sda=1):
        self.w, self.address, self.stretch, self.scl, self.sda = world, address, world.units(stretch), scl, sda
        self.mem, self.pointer, self.state, self.starts, self.stops = {}, 0, "idle", 0, 0
        self.t_scl = self.t_sda = self.t_start = -10**9
        world.watch(self.edge)

    def edge(self, w, t, pin, level):
        s = lambda x: w.units(x) - 2
        if pin == self.sda:
            if w.level(self.scl):
                if level:
                    self.state, self.stops = "idle", self.stops + 1
                    assert t - self.t_scl >= s(0.6e-6), "stop set-up time"
                else:
                    self.state, self.n, self.word, self.first = "in", 0, 0, True
                    self.starts, self.t_start = self.starts + 1, t
            self.t_sda = t
            return
        if pin != self.scl or self.state == "idle":
            self.t_scl = t if pin == self.scl else self.t_scl
            return
        if level:
            assert t - self.t_scl >= s(self.LOW), "SCL low too short"
            assert t - self.t_sda >= s(self.SETUP), "SDA set-up time"
            if self.state in ("in", "in-ack", "out", "out-ack"):
                self.sampled = w.level(self.sda)
        else:
            if self.t_scl > self.t_start:
                assert t - self.t_scl >= s(self.HIGH), "SCL high too short"
            else:
                assert t - self.t_start >= s(self.HOLD_START), "start hold time"
                self.t_scl = t
                return
            self._fall(t)
        self.t_scl = t

    def _put(self, t, bit):
        self.w.drive(self.sda, None if bit else 0, t + self.w.units(120e-9))

    def _fall(self, t):
        if self.stretch:
            self.w.drive(self.scl, 0, t)
            self.w.drive(self.scl, None, t + self.stretch)
        if self.state == "in":
            self.word, self.n = self.word << 1 | self.sampled, self.n + 1
            if self.n == 8:
                if self.first and self.word >> 1 != self.address:
                    self.state = "idle"
                    return
                self._put(t, 0)
                self.state = "in-ack"
        elif self.state == "in-ack":
            self._put(t, 1)
            if self.first:
                self.reading, self.first, self.set_pointer = self.word & 1, False, True
            elif self.set_pointer:
                self.pointer, self.set_pointer = self.word, False
            else:
                self.mem[self.pointer], self.pointer = self.word, self.pointer + 1 & 255
            self.state, self.n, self.word = "in", 0, 0
            if self.reading:
                self._load(t)
        elif self.state == "out":
            self.n += 1
            if self.n == 8:
                self._put(t, 1)
                self.state = "out-ack"
            else:
                self._put(t, self.word >> (7 - self.n) & 1)
        elif self.state == "out-ack":
            if self.sampled:
                self.state = "idle"
            else:
                self._load(t)

    def _load(self, t):
        self.word, self.n, self.state = self.mem.get(self.pointer, 0xFF), 0, "out"
        self.pointer = self.pointer + 1 & 255
        self._put(t, self.word >> 7)


def sigrok(world, pins, decoder, annotation, tmp_path):
    """Decode the pins with sigrok, a program we did not write. pins maps channel names to pin numbers."""
    import subprocess
    ns = lambda t: int(round(t / 256 / world.clock * 1e9))
    edges = sorted((ns(t), i, v) for i, p in enumerate(pins.values()) for t, v in world.wave[p])
    f = tmp_path / "pins.vcd"
    with open(f, "w") as out:
        out.write("$timescale 1 ns $end\n$scope module top $end\n")
        out.writelines(f"$var wire 1 {chr(33 + i)} {name} $end\n" for i, name in enumerate(pins))
        out.write("$upscope $end\n$enddefinitions $end\n")
        last = None
        for t, i, v in edges:
            if t != last:
                out.write(f"#{t}\n")
                last = t
            out.write(f"{v}{chr(33 + i)}\n")
        out.write(f"#{last + 100000}\n")
    r = subprocess.run(["sigrok-cli", "-i", str(f), "-I", "vcd:downsample=10", "-P", decoder, "-A", annotation],
                       capture_output=True, text=True, timeout=50)
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    return [line.split(": ", 1)[1] for line in r.stdout.splitlines()]
