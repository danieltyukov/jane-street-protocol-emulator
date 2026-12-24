# SPDX-License-Identifier: Apache-2.0
"""All protocols that are judged by a model of the other end, by name: `async def case(bench)` plays one and returns the bench."""
from protocols import chips, everyday, industry, ports, sound

CASES = {name: case for group in (industry, chips, ports, everyday, sound) for name, case in group.CASES.items()}
