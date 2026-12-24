# SPDX-License-Identifier: Apache-2.0
"""Protocols whose judge is a decoder of the sigrok project: a table of what to send and what the decoder must read.

run() plays one entry on the model or on the chip and returns the bench; decode() asks sigrok.
"""
from protocols.bench import program
from protocols.devices import (CanRival, Follower, OneWireSlave, Phy, ShiftRegister, SwdTarget, ethernet_frames,
                               seconds, sigrok)


class Case:
    def __init__(self, name, words, seconds, pins, decoder, annotation, expect, modes=None, device=None, answers=None,
                 slow=False, start=0.0, **settings):
        self.__dict__.update({k: v for k, v in locals().items() if k != "self"})

    def __repr__(self):
        return self.name


ROM = bytes.fromhex("28ff641e8216048c")
FRAME = bytes.fromhex("ffffffffffff" "02005e000001" "0800") + bytes(range(46))
USB = dict(pins=dict(dp=0, dm=2), modes={0: "tri", 2: "tri", 1: "in", 3: "in"}, annotation="usb_packet",
           decoder="usb_signalling:dp=dp:dm=dm:signalling=low-speed,usb_packet:signalling=low-speed")
CAN = dict(pins=dict(can=0), decoder="can:can_rx=can:nominal_bitrate=500000", annotation="can=fields",
           modes={0: "od", 1: "od"}, ACK=1)


def words_of(data):
    return [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)]


CASES = [
    Case("ws2812", [0x102030, 0xFF00AA], 400e-6, dict(din=0), "rgb_led_ws281x:din=din", "rgb_led_ws281x=rgb",
         ["#201030", "#00ffaa"], start=100e-6),       # the decoder needs to begin with the line low
    Case("onewire", [0x100, 0x33] + [0xFF] * 8, 9e-3, dict(owr=0), "onewire_link:owr=owr,onewire_network",
         "onewire_network", ["Reset/presence: true", "ROM command: 0x33 'Read ROM'", "ROM: 0x8c0416821e64ff28"],
         modes={0: "od"}, device=lambda w: OneWireSlave(w, ROM), answers=[0, 0x33, *ROM], slow=True),
    Case("can", [0x123 | 3 << 16, 0xDEADBE00, 0], 0.4e-3, expect=[
         "Start of frame", "Identifier: 291 (0x123)", "Identifier extension bit: standard frame", "Reserved bit 0: 0",
         "Remote transmission request: data frame", "Data length code: 3", "Data byte 0: 0xde", "Data byte 1: 0xad",
         "Data byte 2: 0xbe", "CRC-15 sequence: 0x7dc2", "CRC delimiter: 1", "ACK slot: ACK", "ACK delimiter: 1",
         "End of frame"], device=lambda w: Follower(w, 1, 0), answers=[0], **CAN),
    Case("usb_ls_tx", [0xC3 | 4 << 8 | 1 << 16, 0x55FF00AA], 100e-6, expect=[
         "SYNC: 00000001", "PID: DATA0", "Databyte: AA", "Databyte: 00", "Databyte: FF", "Databyte: 55",
         "CRC16: 0xCC5F", "DATA0 [ AA 00 FF 55 ]"], **USB),
    Case("swd", [0x100, 0xA5, 0x81, 0x1E], 600e-6, dict(clk=2, io=0), "swd:swclk=clk:swdio=io", "swd",
         ["LINERESET", "IDCODE", "OK", "0x2ba01477", "W ABORT", "OK", "0x0000001e"], modes={0: "tri", 1: "in"},
         device=lambda w: SwdTarget(w, 0x2BA01477), answers=[1, 0x2BA01477, 0, 1]),
    Case("mdio", [0x608A << 16 | 0xFFFF, 0x508A << 16 | 0xBEEF], 100e-6, dict(mdc=2, mdio=0),
         "mdio:mdc=mdc:mdio=mdio", "mdio=decode",
         ["READ:  1234 PHYAD: 01 REGAD: 02", "WRITE: BEEF PHYAD: 01 REGAD: 02"], modes={0: "tri", 1: "in"},
         device=lambda w: Phy(w, 0x1234), answers=[0x1234]),
    Case("jtag", [0x5F << 16, 0, 0x300 << 16], 120e-6, dict(tdi=0, tck=1, tdo=2, tms=3),
         "jtag:tdi=tdi:tck=tck:tdo=tdo:tms=tms", "jtag=bitstring-tdo",
         ["DR TDO: 01001011101000000000010001110111 (0x4ba00477), 32 bits"], modes={2: "in"},
         device=lambda w: ShiftRegister(w, 0x4BA00477)),
    Case("i2s_tx", [0x12345678, 0xDEADBEEF, 0x80017FFE, 0], 80e-6, dict(sck=1, ws=2, sd=0), "i2s:sck=sck:ws=ws:sd=sd",
         "i2s", [f"{side} channel: 0000{v}" for side, v in (
             ("Left", "1234"), ("Right", "5678"), ("Left", "dead"), ("Right", "beef"), ("Left", "8001"),
             ("Right", "7ffe"), ("Left", "0000"))]),
    # The decoder only closes a frame at the clock edge after it, which it then loses: one frame at a time.
    *(Case("ps2_device", [byte, 0], 2.2e-3, dict(clk=1, data=0), "ps2:clk=clk:data=data", "ps2=word:parity-ok",
           [f"Data: {byte:02x}", "Parity OK"], modes={0: "od", 1: "od"}, slow=True) for byte in (0x1C, 0xF0)),
    Case("dmx512", [0x100, 1, 2, 0xFF], 320e-6, dict(dmx=0), "uart:baudrate=250000:stop_bits=2.0:rx=dmx",
         "uart=rx-data", ["00", "00", "01", "02", "FF"]),
    Case("ir_nec", [0xBA45FF00], 120e-3, dict(ir=0), "ir_nec:ir=ir", "ir_nec=addr:addr-inv:cmd:cmd-inv",
         ["Address: 0x00", "Address#: 0xFF", "Command: 0x45", "Command#: 0xBA"], slow=True),
]


async def run(bench, case):
    w = await bench.open(program(case.name, **case.settings), modes=case.modes)
    device = case.device(w) if case.device else None
    w.send(case.words)
    await w.play(case.seconds + 2 * len(case.words) * w.latency)
    if case.answers is not None:
        assert w.words[0] == case.answers, [hex(x) for x in w.words[0]]
    flags = await w.flags()
    assert not flags, flags
    if device and hasattr(device, "check"):
        device.check()
    return w


def decode(w, case, tmp_path):
    return sigrok(w, case.pins, case.decoder, case.annotation, tmp_path, case.start)


async def ethernet(bench):
    """Judged by a Manchester receiver of our own and zlib's CRC-32, because sigrok has no decoder for it."""
    import zlib
    w = await bench.open(program("ethernet_tx"))
    await w.store(words_of(FRAME))
    w.send([len(FRAME) // 4])
    await w.play(90e-6 + 2 * w.latency)
    first = next(i for i, (_, v) in enumerate(seconds(w, 0)) if i and v)
    (got,) = ethernet_frames(seconds(w, 0)[first:])
    assert got[:-4] == FRAME and got[-4:] == zlib.crc32(FRAME).to_bytes(4, "little")
    # the other half of the pair is the exact opposite from the first bit to the last
    for t, v in w.wave[0][first:-2]:
        assert w.level(1, t + 8) == 1 - v and w.level(1, t - 8) == v
    assert not await w.flags()
    return w


async def can_arbitration(bench):
    w = await bench.open(program("can", ACK=1), modes={0: "od", 1: "od"})
    CanRival(w, 3, 500000)                              # the identifier's third bit is a 1 in 0x123
    w.send([0x123 | 3 << 16, 0xDEADBE00, 0])
    await w.play(60e-6 + 6 * w.latency, until=lambda: w.words[0])
    assert w.words[0] == [0x104]
    return w
