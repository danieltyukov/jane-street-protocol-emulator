# SPDX-License-Identifier: Apache-2.0
"""The page in web/ says at which shift its example device misreads. That has to be true."""
import json
import re
import sys

import pytest
from conftest import ROOT

sys.path.append(str(ROOT / "web"))
import bridge  # noqa: E402


@pytest.mark.parametrize("ns,works", [(0, True), (45.6, True), (46.2, False), (-47.1, True), (-47.7, False)])
def test_margin_example(ns, works):
    source = (ROOT / "programs" / "spi_controller.s").read_text().replace(".equ RATE 4000000", ".equ RATE 10000000")
    got = json.loads(bridge.run("spi_margins", source, "[85, 202, 256]", json.dumps({0: round(ns * 0.06 * 256)})))
    assert (got["answers"] == [[0, 0xA5, 0xAA, 0x35]]) == works and not got["flags"]


def test_every_case_can_be_shown():
    for case in json.loads(bridge.cases()):
        assert case["pins"] and (ROOT / "programs" / f"{case['file']}.s").exists()


@pytest.mark.parametrize("case", [c for c in bridge.CASES.values() if c.answers is not None], ids=repr)
def test_answers(case):
    source = (ROOT / "programs" / f"{case.runs or case.name}.s").read_text()
    for key, value in case.settings.items():
        source = re.sub(rf"(?m)^\.equ {key} .*$", f".equ {key} {value}", source)
    got = json.loads(bridge.run(case.name, source, json.dumps(case.words), "{}"))
    assert not got["flags"] and not got["complaint"]
    assert ([x for t, *x in got["answers"] if t == 0] or [[]])[0] == case.answers
