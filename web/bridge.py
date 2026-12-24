# SPDX-License-Identifier: Apache-2.0
"""What the page asks of the reference model. The protocols, the devices at the other end and the words come from the
tests (test/protocols), unchanged."""
import json
import re
import sys

sys.path[:0] = ["/repo/tools", "/repo/test"]
from protocols import decoded  # noqa: E402
from protocols.bench import ModelBench, assemble  # noqa: E402
from protocols.devices import FussySpiTarget  # noqa: E402

MARGINS = decoded.Case(
    "spi_margins", [0x55, 0xCA, 0x100], 5.6e-6, dict(MOSI=0, SCK=1, MISO=2, CS=3), "", "", [
        "This device needs its data 4.1 ns before the rising clock edge and 2.6 ns after it.",
        "Shift MOSI until the device misreads: the slider then stands at 45.9 ns to the right, or at 47.4 ns to the left.",
        "Half a clock period, 50 ns, minus these is what the device needs."],
    modes={2: "in"}, device=lambda w: FussySpiTarget(w, 0, 4.1e-9, 2.6e-9), answers=[0xA5, 0xAA, 0x35], runs="spi_controller",
    RATE=10000000)
CASES = {c.name: c for c in [MARGINS, *decoded.CASES]}


def cases():
    return json.dumps([dict(name=c.name, file=c.runs or c.name, settings=c.settings, words=c.words, seconds=c.seconds,
                            thread=c.thread, pins={str(p): n for n, p in c.pins.items()}, decoder=c.decoder.split(":")[0],
                            expect=c.expect, answers=c.answers) for c in CASES.values()])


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


def run(name, source, words, skews, seconds=0):
    case, skews = CASES[name], json.loads(skews)
    program = assemble(re.sub(r"(?m)^\.clock .*$", ".clock 60MHz", source))
    w = ModelBench(program, modes=case.modes, skew={int(p): s for p, s in skews.items()})
    w.ext = Outside(w)
    device, complaint = case.device(w) if case.device else None, ""
    w.send(json.loads(words), case.thread)
    try:
        w.run(seconds or case.seconds, until=w._collect)                                   # takes the words as they come
        if device and hasattr(device, "check"):
            device.check()
    except AssertionError as e:
        complaint = str(e) or "it broke off the exchange"
    w._collect()
    flags = sorted(set().union(*(t.flags for t in w.threads)) | ({"close"} if any(w.slips) else set()))
    return json.dumps(dict(waves=[changes(wave) for wave in w.wave], outside=w.ext.log, end=w.now, flags=flags,
                           answers=[[t, *ws] for t, ws in enumerate(w.words) if ws], complaint=complaint))
