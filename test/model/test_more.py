# SPDX-License-Identifier: Apache-2.0
"""The protocols of protocols/more.py on the reference model: with a host that answers at once, and with slow ones."""
import asyncio

import pytest
from protocols import more, sound
from protocols.bench import ModelBench
from test_protocols import LateHost, SlowerHost, SlowHost

# Here the words come faster than that host takes them, and nothing can make the other side wait.
TOO_FAST = "clocked_input", "mil1553"


@pytest.mark.parametrize("host", [ModelBench, SlowHost, SlowerHost])
@pytest.mark.parametrize("name", more.CASES)
def test_another(name, host):
    asyncio.run(more.CASES[name](host))


@pytest.mark.parametrize("name", [n for n in more.CASES if n not in TOO_FAST])
def test_another_with_a_late_host(name):
    asyncio.run(more.CASES[name](LateHost))


@pytest.mark.parametrize("name", TOO_FAST)
def test_what_a_late_host_misses_is_reported(name):
    opened = []

    class Host(LateHost):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            opened.append(self)

    with pytest.raises(AssertionError):
        asyncio.run(more.CASES[name](Host))
    assert asyncio.run(opened[-1].flags()) == {"lost"}


def test_bits_of_13_and_a_third_clocks():
    asyncio.run(sound.i2s_analyzer(ModelBench, clock=40))
