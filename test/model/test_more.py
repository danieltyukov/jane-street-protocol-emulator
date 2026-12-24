# SPDX-License-Identifier: Apache-2.0
"""The protocols of protocols/more.py on the reference model: with a host that answers at once, and with slow ones."""
import asyncio

import pytest
from protocols import more, sound
from protocols.bench import ModelBench
from test_protocols import SlowerHost, SlowHost


@pytest.mark.parametrize("host", [ModelBench, SlowHost, SlowerHost])
@pytest.mark.parametrize("name", more.CASES)
def test_another(name, host):
    asyncio.run(more.CASES[name](host))


def test_bits_of_13_and_a_third_clocks():
    asyncio.run(sound.i2s_analyzer(ModelBench, clock=40))
