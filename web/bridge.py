# SPDX-License-Identifier: Apache-2.0
"""What the page asks of the reference model. The protocols, the devices at the other end and the words come from the
tests (test/protocols), unchanged."""
import json
import re
import sys
import time

sys.path[:0] = ["/repo/tools", "/repo/test"]
from protocols import bench, decoded, drawn, more, targets, uart  # noqa: E402
from protocols.bench import ModelBench, assemble  # noqa: E402
from protocols.devices import FussySpiTarget  # noqa: E402

MARGINS = decoded.Case(
    "spi_margins", [0x55, 0xCA, 0x100], 5.6e-6, dict(MOSI=0, SCK=1, MISO=2, CS=3), "", "", [
        "This device needs its data 4.1 ns before the rising clock edge and 2.6 ns after it.",
        "Shift MOSI until the device misreads: the slider then stands at 45.9 ns to the right, or at 47.4 ns to the left.",
        "Half a clock period, 50 ns, minus these is what the device needs."],
    modes={2: "in"}, device=lambda w: FussySpiTarget(w, 0, 4.1e-9, 2.6e-9), answers=[0xA5, 0xAA, 0x35], runs="spi_controller",
    RATE=10000000)


def console(w):
    """A GameCube asks for buttons and sticks, with the motor on."""
    w.dmem[:4] = drawn.big(bytes.fromhex("1080807f81800a0b") + bytes(4) + bytes.fromhex("090003"))
    drawn.Console(w, 5e-6).send([0x40, 0x03, 0x01], 30e-6)


def receiver(w):
    w.set_pull(0, 0)
    drawn.PjonDevice(w, 12)


HELLO = drawn.luos_message(3, 0xFFF, 1, 40, b"hello")
DRAWN = [decoded.Case(name, words, seconds, pins, "", "", expect, modes=modes, device=device, answers=answers)
         for name, words, seconds, pins, modes, device, answers, expect in [
    ("joybus", [], 0.55e-3, dict(DATA=0), {0: "od"}, console, [],
     ["A GameCube asks its controller for buttons and sticks (40 03 01).", "The answer is 10 80 80 7F 81 80 0A 0B."]),
    ("smbus", [0x1B4, 0x07, 0x1B5, 0x400, 0x400, 0x1E00], 0.9e-3, dict(SCL=0, SDA=1), {0: "od", 1: "od"},
     lambda w: drawn.SmbusTarget(w, {7: 0x3AD2}), [0x168, 0x0E, 0x16A, 0x1A4, 0x74, 0x61],
     ["The example in the data sheet of the MLX90614 thermometer: it reads 3AD2 with the error code 30."]),
    ("sdq", [3, 0x020074], 2e-3, dict(ID=0), {0: "od"},
     lambda w: drawn.Accessory(w, {0x74: bytes.fromhex("75100c00000000")}), [0x75, 0x10, 0x0C, 0, 0, 0, 0, 0x66, 0x100],
     ["A phone asks its Lightning cable what it is (74 00 02, CRC 1F).", "0x100: the cable's answer has the right CRC."]),
    ("pjon", [12 | 4 << 8 | 1 << 16, 0x40], 5.5e-3, dict(BUS=0), {0: "tri", 1: "pp"}, receiver, [0],
     ["The example of the specification: '@' to device 12, which acknowledges it."]),
    ("luos", [len(HELLO), *drawn.little(HELLO)], 0.3e-3, dict(BUS=0), {0: "od"}, None, [0],
     ["A message to every node on the network."])]]
CASES = {f"{c.runs}_{c.name}" if c.name == "pwm" else c.name: c for c in [MARGINS, *decoded.CASES, *DRAWN]}   # pwm is also a program

# Programs that a whole test plays with: it sends the words, is the device at the other end and says what is wrong.
PINS = {name: line.split() for name, line in {
    "adb": "ADB", "anybus": "MOSI MISO SCLK /SS", "apa102": "DATA CLK", "arinc429": "ONE ZERO", "biss_c": "MA SLO", "c2": "C2D DRIVE C2CK",
    "can_fd": "BUS", "ch32_swio": "SWIO", "clocked_input": "DATA CLK - - - - - VALID", "dcc": "RAIL_A RAIL_B", "diff_manchester": "TX - RX",
    "dp_aux": "AUX+ DRIVE+ AUX- DRIVE- COMP", "dshot": "DSHOT", "dynamixel": "DATA DRIVE", "ethernet_rx": "- - RX", "ethernet_tx": "TD+ TD-",
    "hd44780": "D4 D5 D6 D7 RS R/W E", "hdlc": "TX RX", "hx711": "PD_SCK DOUT", "i2c_memory": "SCL SDA", "i2s_analyzer": "DOUT BCLK LRCLK DIN",
    "i3c": "SDA DRIVE SCL", "irig_b": "OUT PPS", "iso7816": "I/O CLK RST", "knx": "TX RX", "logic_analyzer": "P0 P1 P2 P3", "ltc": "LTC",
    "manchester": "TX - RX", "mbus": "DOUT CLKOUT DIN CLKIN", "mbus_meter": "TX RX", "mil1553": "TX+ TX- RX+ RX-", "mipi_dsi_lp": "DP DN",
    "pic_icsp": "ICSPDAT DRIVE ICSPCLK MCLR", "ps2_host": "DATA CLK", "psx_pad": "CMD CLK DAT SEL ACK", "pwm": "PWM0 PWM1 PWM2 PWM3",
    "qspi": "IO0 DRIVE IO1 IO2 IO3 CLK /CS", "quadrature_decoder": "A B", "rc_tx2": "SO SI", "rffe": "SDATA DRIVE SCLK", "sbus": "TX - RX",
    "sdi12": "DATA DRIVE", "sdio": "CMD CLK DAT0", "sent": "SENT", "sht1x": "DATA SCK", "spi_flash": "DI CLK DO ENABLE /CS",
    "spy_bi_wire": "SBWTDIO DRIVE SBWTCK", "ssi": "CLK DATA", "swi_atmel": "SDA", "tm1637": "CLK DIO", "uart_rx": "RX", "updi": "UPDI",
    "usb_fs": "D+ DRIVE+ D- DRIVE- OPEN OPEN", "usb_mouse": "D+ DRIVE+ D- DRIVE-", "van": "BUS"}.items()}
TESTS = {**{name: more.CASES[name] for name in PINS if name in more.CASES}, "ethernet_rx": targets.ethernet_rx, "ethernet_tx": decoded.ethernet,
         "i2c_memory": targets.i2c_memory, "spi_flash": targets.spi_flash, "usb_mouse": targets.usb_mouse,
         "uart_rx": lambda b: uart.receive(b, 115200)}
TABLE = bench.ROOT / "docs" / "protocols.md"               # says in words what each test does


def described(name):
    for line in TABLE.read_text().splitlines():
        cells = [c.strip() for c in line.strip("|").split(" | ")]
        if len(cells) == 4 and f"`{name}`" in cells[1]:
            what, _, role, judge = (re.sub(r"[`*]|\[([^]]*)\]\([^)]*\)", r"\1", c) for c in cells)
            return [f"{what}.", f"The chip is the {role}." if role != "both ends" else "The chip is at both ends.", f"Checked by: {judge}."]
    raise KeyError(name)


def cases():
    return json.dumps([dict(name=name, file=c.runs or c.name, settings=c.settings, words=c.words, seconds=c.seconds,
                            thread=c.thread, pins={str(p): n for n, p in c.pins.items()}, decoder=c.decoder.split(":")[0],
                            expect=c.expect, answers=c.answers) for name, c in CASES.items()]
                      + [dict(name=n, file=n, settings={}, words=None, seconds=1, thread=0, decoder="", expect=described(n), answers=None,
                              pins={p: x for p, x in enumerate(PINS[n]) if x != "-"}) for n in sorted(TESTS)])


def changes(wave):
    """The wave without the levels that lasted no time at all, as one flat list."""
    flat = []
    for (t, level), after in zip(wave, wave[1:] + [(None, None)]):
        if t != after[0] and (not flat or flat[-1] != level):
            flat += [t, level]
    return flat


class Outside(list):
    """The levels that the other devices drive, with a record of when they change."""

    def __init__(self, world):
        super().__init__(world.ext)
        self.world, self.log = world, [[] for _ in range(8)]

    def __setitem__(self, pin, level):
        super().__setitem__(pin, level)
        self.log[pin] += [self.world.now, -1 if level is None else level]


class Enough(Exception):
    """A test has been running for as long as somebody wants to wait."""


def play(test, file, source, skews, patience):
    """A test from test/protocols on the program as it is on the page. What the chip did until the end, or until patience runs out."""
    worlds, sent, end = [], [], time.monotonic() + patience

    class Shown(ModelBench):
        def __init__(self, prog, modes=None, skew=None, **kw):
            super().__init__(prog, modes, {**(skew or {}), **skews}, **kw)
            self.ext = Outside(self)
            worlds.append(self)

        def send(self, words, thread=0):
            words = list(words)
            sent.extend(words)
            super().send(words, thread)

        def run(self, seconds=None, until=None):
            calls = 0

            def stop():
                nonlocal calls
                calls += 1
                if calls % 256 == 0 and time.monotonic() > end:
                    raise Enough
                return until and until()
            super().run(seconds, stop)

    given, complaint, whole = bench.source, "", True
    bench.source = lambda name, clock=60, **s: (re.sub(r"(?m)^\.clock .*$", f".clock {clock}MHz", source), s) if name == file else given(name, clock, **s)
    try:
        test(Shown).send(None)                             # on the model nothing in a test ever waits for something outside
    except StopIteration:
        pass
    except Enough:
        whole = False
    except AssertionError as e:
        complaint = str(e) or "it is not what the test expects"
    finally:
        bench.source = given
    return worlds[-1 if complaint else 0], sent, complaint, whole


def result(w, complaint, **more):
    w._collect()
    flags = sorted(set().union(*(t.flags for t in w.threads)) | ({"close"} if any(w.slips) else set()))
    return json.dumps(dict(waves=[changes(wave) for wave in w.wave], outside=w.ext.log, end=w.now, flags=flags,
                           answers=[[t, *ws] for t, ws in enumerate(w.words) if ws], complaint=complaint, **more))


def run(name, source, words, skews, seconds=0, patience=4):
    skews = {int(p): s for p, s in json.loads(skews).items()}
    if name in TESTS:
        w, sent, complaint, whole = play(TESTS[name], name, source, skews, patience)
        return result(w, complaint, sent=sent[:64], whole=whole)
    case = CASES[name]
    program = assemble(re.sub(r"(?m)^\.clock .*$", ".clock 60MHz", source))
    w = ModelBench(program, modes=case.modes, skew=skews)
    w.ext = Outside(w)
    device, complaint = case.device(w) if case.device else None, ""
    w.send(json.loads(words), case.thread)
    try:
        w.run(seconds or case.seconds, until=w._collect)                                   # takes the words as they come
        if device and hasattr(device, "check"):
            device.check()
    except AssertionError as e:
        complaint = str(e) or "it broke off the exchange"
    return result(w, complaint)
