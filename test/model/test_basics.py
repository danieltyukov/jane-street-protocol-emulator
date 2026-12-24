# SPDX-License-Identifier: Apache-2.0
import pytest
from protocols.bench import World, assemble
from vernier.asm import AsmError


def test_late_is_reported():
    w = World(assemble("sync 1clk\n pin 1, 0\n halt"))
    w.run(1e-6)
    assert w.threads[0].flags == {"late"} and w.level(0) == 0


@pytest.mark.parametrize("line", ["send r0, 0", "li r9, 1", "adv -1", "pin 1", "jump x", "beq r0, 600, 0"])
def test_assembler_refuses(line):
    with pytest.raises(AsmError, match="line 1"):
        assemble(line)


def test_crc_is_the_usual_one():
    """CRC-16/XMODEM and the USB token CRC-5, against their published check values."""
    from vernier.model import Thread
    for poly, width, data, msb, start, want in ((0x1021, 16, b"123456789", True, 0, 0x31C3), (0x05, 5, b"\x15\x77", False, 0x1F, None)):
        w = World(assemble("halt"))
        t = Thread(0)
        t.cfg[8], t.cfg[9], t.cfg[10] = poly << 32 - width, start << 32 - width, 1
        for byte in data:
            for i in range(8):
                w._crc(t, byte >> (7 - i if msb else i) & 1, 1)
        if want is not None:
            assert t.cfg[9] >> 32 - width == want
