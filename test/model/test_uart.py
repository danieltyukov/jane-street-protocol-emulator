# SPDX-License-Identifier: Apache-2.0
import pytest
from conftest import needs_sigrok
from devices import seconds, sigrok, uart_receive
from vernier.asm import AsmError, assemble
from vernier.model import World

TEXT = b"Vernier\x00\xff\x55\xaa"


def transmit(program, baud, text=TEXT):
    w = World(program("uart_tx", BAUD=baud))
    w.from_host.extend(text)
    w.run(12 * len(text) / baud + 1e-5)
    return w


@pytest.mark.parametrize("baud", [9600, 115200, 921600, 3000000])
def test_transmit(program, baud):
    w = transmit(program, baud)
    got, worst = uart_receive(seconds(w, 0), baud)
    assert bytes(got) == TEXT and not w.threads[0].flags
    # rounding the period to 1/256 clock, nine bits long, is all the error there may be
    assert worst < 9 * 0.5 / 256 / 60e6 + 1e-12


@needs_sigrok
def test_transmit_sigrok(program, tmp_path):
    w = transmit(program, 115200)
    got = sigrok(w, dict(rx=0), "uart:baudrate=115200:rx=rx", "uart=rx-data", tmp_path)
    assert [int(x, 16) for x in got] == list(TEXT)


@pytest.mark.parametrize("baud,error", [(115200, 0), (115200, 0.03), (115200, -0.03), (1000000, 0.02)])
def test_receive(program, baud, error):
    """The sender's clock may be off. Characters come back to back."""
    w = World(program("uart_rx", BAUD=baud))
    t, bit = 20e-6, (1 + error) / baud
    w.drive(0, 1, 0)
    for c in TEXT:
        for b in [0] + [c >> i & 1 for i in range(8)] + [1]:
            w.drive(0, b, w.units(t))
            t += bit
    got = []
    w.run(t + 3 / baud, until=lambda: got.extend(w.to_host.popleft() for _ in range(len(w.to_host))))
    assert bytes(got) == TEXT and not w.threads[0].flags


def test_late_is_reported():
    w = World(assemble("sync 1clk\n pin 1, 0\n halt"))
    w.run(1e-6)
    assert w.threads[0].flags == {"late"} and w.actions[0][3] == 0


def test_judge_rejects_a_wrong_rate(program):
    w = transmit(program, 115200, b"UUUU")
    with pytest.raises(AssertionError):
        assert bytes(uart_receive(seconds(w, 0), 115200 * 1.12)[0]) == b"UUUU"


@pytest.mark.parametrize("line", ["send r0, 0", "li r9, 1", "adv -1", "pin 1", "jump x", "beq r0, 600, 0"])
def test_assembler_refuses(line):
    with pytest.raises(AsmError, match="line 1"):
        assemble(line)
