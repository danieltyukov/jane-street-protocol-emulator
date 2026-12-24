# SPDX-License-Identifier: Apache-2.0
import asyncio

import pytest
from conftest import needs_sigrok
from protocols import buses, decoded, drawn, promises, targets, uart
from protocols.bench import ModelBench
from protocols.devices import seconds, sigrok, uart_receive


def run(scenario, *a, **kw):
    return asyncio.run(scenario(ModelBench, *a, **kw))


def test_can_stuffed_ends():
    run(decoded.can_stuffed_ends)


@pytest.mark.parametrize("name", promises.CASES)
def test_promise(name):
    run(promises.promise, name)


@pytest.mark.parametrize("seconds", promises.PAUSES)
def test_edge_after_a_pause(seconds):
    run(promises.edge_after_a_pause, seconds)


@pytest.mark.parametrize("first", ["", "adv 1us", "adv 1us\n sync 64clk"])
@pytest.mark.parametrize("seconds", promises.PAUSES)
def test_action_after_a_pause(seconds, first):
    run(promises.action_after_a_pause, seconds, first)


def test_action_without_a_time():
    run(promises.action_without_a_time)


def test_slow_bits_followed():
    run(promises.slow_bits_followed)


def test_action_after_a_busy_wait():
    run(promises.action_after_a_busy_wait, 0.001)


def test_action_far_ahead():
    run(promises.action_far_ahead, 0.1)


def test_event_before_a_start():
    run(promises.event_before_a_start)


@pytest.mark.parametrize("baud", [9600, 115200, 921600, 3000000])
def test_uart_transmit(baud):
    run(uart.transmit, baud)


@needs_sigrok
def test_uart_transmit_sigrok(tmp_path):
    got = sigrok(run(uart.transmit, 115200), dict(rx=0), "uart:baudrate=115200:rx=rx", "uart=rx-data", tmp_path)
    assert [int(x, 16) for x in got] == list(uart.TEXT)


@pytest.mark.parametrize("baud,error", [(115200, 0), (115200, 0.03), (115200, -0.03), (1000000, 0.02)])
def test_uart_receive(baud, error):
    run(uart.receive, baud, error)
    run(uart.receive, baud, error, pin=5)


def test_judge_rejects_a_wrong_rate():
    w = run(uart.transmit, 115200, b"UUUU")
    with pytest.raises(AssertionError):
        assert bytes(uart_receive(seconds(w, 0), 115200 * 1.12)[0]) == b"UUUU"


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
@pytest.mark.parametrize("rate", [1000000, 4000000, 15000000])
def test_spi(mode, rate):
    run(buses.spi, mode, rate)


@needs_sigrok
@pytest.mark.parametrize("mode", [0, 3])
def test_spi_sigrok(tmp_path, mode):
    got = sigrok(run(buses.spi, mode, 1000000), dict(clk=1, mosi=0, miso=2, cs=3),
                 f"spi:clk=clk:mosi=mosi:miso=miso:cs=cs:cpol={mode >> 1}:cpha={mode & 1}", "spi=mosi-data", tmp_path)
    assert [int(x, 16) for x in got] == buses.BYTES


@pytest.mark.parametrize("setup,hold", [(4.1e-9, 2.6e-9), (0.9e-9, 6.3e-9)])
def test_margins(setup, hold):
    found = run(buses.margins, setup, hold)
    assert abs(found[0] - setup) < 0.1e-9 and abs(found[1] - hold) < 0.1e-9


@pytest.mark.parametrize("stretch", [0.0, 5e-6])
def test_i2c(stretch):
    run(buses.i2c, stretch)


def test_i2c_at_the_clock_of_the_fpga():
    run(buses.i2c, clock=40)


def test_i2c_nobody_home():
    run(buses.i2c_nobody_home)


def test_lpc():
    run(buses.lpc)


def test_servos():
    run(buses.servos)


@needs_sigrok
def test_i2c_sigrok(tmp_path):
    got = sigrok(run(buses.i2c), dict(scl=0, sda=1), "i2c:scl=scl:sda=sda", "i2c=data-write:data-read", tmp_path)
    assert [int(x.split()[-1], 16) for x in got] == [0x10, 0xDE, 0xAD, 0x10, 0xDE, 0xAD]


@needs_sigrok
@pytest.mark.parametrize("case", decoded.CASES, ids=repr)
def test_decoded(case, tmp_path):
    got = decoded.decode(run(decoded.run, case), case, tmp_path)
    assert got == case.expect


def test_ethernet():
    run(decoded.ethernet)


def test_can_arbitration():
    run(decoded.can_arbitration)


@pytest.mark.parametrize("clock", [40, 60])
def test_can_lengths(clock):
    run(decoded.can_lengths, clock=clock, lengths=range(9))


def test_can_odd_frames():
    run(decoded.can_odd_frames)


def test_can_alone():
    run(decoded.can_alone)


@pytest.mark.parametrize("rate", [100000, 400000])
def test_i2c_memory(rate):
    run(targets.i2c_memory, rate)


@needs_sigrok
def test_i2c_memory_sigrok(tmp_path):
    got = sigrok(run(targets.i2c_memory), dict(scl=0, sda=1), "i2c:scl=scl:sda=sda,eeprom24xx", "eeprom24xx=ops",
                 tmp_path)
    assert got == ["Page write (addr=02, 2 bytes): DE AD", "Sequential random read (addr=01, 4 bytes): 41 DE AD 44",
                   "Random access read (addr=02, 1 byte): DE"]


@pytest.mark.parametrize("rate", [100000, 400000])
def test_spi_flash(rate):
    run(targets.spi_flash, rate)


@needs_sigrok
def test_spi_flash_sigrok(tmp_path):
    got = sigrok(run(targets.spi_flash), dict(mosi=0, clk=1, miso=2, cs=4),
                 "spi:clk=clk:mosi=mosi:miso=miso:cs=cs,spiflash", "spiflash=commands", tmp_path)
    assert got[1:] == ["Command: Read status register (RDSR)", "Read data (addr 0x000003, 4 bytes): 03 04 05 06",
                       "Read data (addr 0x000000, 1 bytes): 00"]


@pytest.mark.parametrize("rate", [1.4775e6, 1.5e6, 1.5225e6])         # the 1.5 % a low-speed device has to take
def test_usb_mouse(rate):
    run(targets.usb_mouse, rate)


@needs_sigrok
def test_usb_mouse_sigrok(tmp_path):
    got = sigrok(run(targets.usb_mouse), dict(dp=0, dm=2), "usb_signalling:dp=dp:dm=dm:signalling=low-speed,"
                 "usb_packet:signalling=low-speed,usb_request", "usb_request", tmp_path)
    assert len(got) == 15 and got[10].endswith("[ ] : STALL") and all(x.endswith(": ACK") for i, x in enumerate(got) if i != 10)
    assert got[1] == "SETUP out: [ 00 05 2A 00 00 00 00 00 ][ ] : ACK" and got[-3] == "BULK in: [ 01 05 FD ] : ACK"


@pytest.mark.parametrize("line", [dict(rate=10.001e6), dict(rate=9.999e6), dict(jitter=12e-9), dict(lost=5), dict(lost=16),
                                  dict(sizes=(46, 47, 900))], ids=str)
def test_ethernet_rx(line):
    run(targets.ethernet_rx, **line)


@pytest.mark.parametrize("name", drawn.CASES | drawn.LONG)
def test_drawn_by_lot(name):
    run((drawn.CASES | drawn.LONG)[name])


class SlowHost(ModelBench):
    """Every word takes the host a while. With 0.5 ms each, the program waits for every single one."""
    latency = 45e-6

    def send(self, words, thread=0):
        for i, word in enumerate(words):
            self.later(self.now + self.units((i + 1) * self.latency), lambda *_, word=word: self.mail[thread].append(word))


class SlowerHost(SlowHost):
    latency = 0.5e-3


class LateHost(ModelBench):
    """Sends at once, but takes only one word every 45 us, so the words for it pile up in the chip."""
    latency, due = 45e-6, 0

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.look()

    def look(self, *_):
        self.later(self.now + self.units(5e-6), self.look)

    def _collect(self):
        if self.to_host and self.now >= self.due:
            thread, word = self.to_host.popleft()
            self.words[thread].append(word)
            self.due = self.now + self.units(self.latency)


@pytest.mark.parametrize("host", [SlowHost, SlowerHost, LateHost])
@pytest.mark.parametrize("name", drawn.CASES)
def test_drawn_by_lot_with_a_slow_host(name, host):
    asyncio.run(drawn.CASES[name](host))


@needs_sigrok
def test_smbus_sigrok(tmp_path):
    got = sigrok(run(drawn.smbus), dict(scl=0, sda=1), "i2c:scl=scl:sda=sda", "i2c=address-write:address-read:data-write:data-read",
                 tmp_path)
    assert " ".join(x.split()[-1] for x in got if ":" in x)[:35] == "5A 07 5A D2 3A 30 5A 22 07 C8 48 5A"
