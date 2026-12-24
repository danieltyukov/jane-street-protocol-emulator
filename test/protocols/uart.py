# SPDX-License-Identifier: Apache-2.0
from protocols.bench import program
from protocols.devices import seconds, uart_receive

TEXT = b"Vernier\x00\xff\x55\xaa"


async def transmit(bench, baud, text=TEXT):
    w = await bench.open(program("uart_tx", BAUD=baud))
    w.send(text)
    await w.play(12 * len(text) / baud + 12e-6 + len(text) * w.latency)
    got, worst = uart_receive(seconds(w, 0), baud)
    assert bytes(got) == text and not await w.flags()
    # rounding the period to 1/256 clock, nine bits long, is all the error the program may add
    assert worst < 9 * 0.5 / 256 / 60e6 + 1e-12 + w.grid, worst
    return w


async def receive(bench, baud, error=0.0, text=TEXT, pin=0):
    """The sender's clock may be off. Characters come back to back."""
    w = await bench.open(program("uart_rx", BAUD=baud, RX=pin), modes={pin: "in"})
    t, bit = w.now / 256 / w.clock + 20e-6, (1 + error) / baud
    for c in text:
        for b in [0] + [c >> i & 1 for i in range(8)] + [1]:
            w.drive(pin, b, w.units(t))
            t += bit
    await w.play(20e-6 + (10 * len(text) + 3) * bit + 20e-6 + 4 * w.latency, until=lambda: len(w.words[0]) == len(text))
    assert bytes(w.words[0]) == text and not await w.flags()
    return w
