# SPDX-License-Identifier: Apache-2.0
import asyncio

import pytest
from protocols import together
from protocols.bench import ModelBench, program, source
from vernier.asm import AsmError, assemble, link


def test_four_protocols_at_once():
    asyncio.run(together.four(ModelBench))


def test_each_part_keeps_its_code():
    """A part placed behind another differs from the same program alone in its jumps only."""
    names = "uart_tx", "spi_controller"
    both, alone = link(*map(source, names)), [program(x) for x in names]
    n = len(alone[0].words)
    assert both.words[:n] == alone[0].words and both.entry == {0: alone[0].entry[0], 1: n + alone[1].entry[0]}
    moved = [y - x for x, y in zip(alone[1].words, both.words[n:]) if x != y]
    assert moved and set(moved) == {n}


def test_signals_reach_the_moved_thread():
    pair = ".thread 0\n signal 2\n halt\n .thread 1\n await\n halt"
    both = link("halt", pair)
    assert both.entry == {0: 0, 1: 1, 2: 3}
    assert both.words[1] == assemble("signal 4").words[0]


@pytest.mark.parametrize("parts, complaint", [
    ((".thread 0\n halt\n .thread 1\n halt",) * 3, "threads"),
    (("halt\n" * 300,) * 2, "do not fit"),
    ((".data 3\n .word 1", ".data 3\n .word 2"), "data memory"),
    ((".clock 60MHz\n halt", ".clock 40MHz\n halt"), "clock"),
])
def test_what_does_not_go_together_is_refused(parts, complaint):
    with pytest.raises(AsmError, match=complaint):
        link(*parts)


def test_settings():
    assert assemble(".equ PIN 0\n pin 1 << PIN, 0", settings=dict(PIN=3)).words == assemble("pin 8, 0").words
    with pytest.raises(AsmError, match="PINN"):
        assemble(".equ PIN 0\n halt", settings=dict(PINN=3))
