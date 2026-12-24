# SPDX-License-Identifier: Apache-2.0
"""Protocols whose judge is a decoder of the sigrok project: a table of what to send and what the decoder must read.

run() plays one entry on the model or on the chip and returns the bench; decode() asks sigrok.
"""
from protocols.bench import program
from protocols.devices import (CanRival, CecFollower, Follower, GameConsole, OneWireSlave, Phy, SdCard, ShiftRegister,
                               SwdTarget, ethernet_frames, seconds, sigrok)


class Case:
    def __init__(self, name, words, seconds, pins, decoder, annotation, expect, modes=None, device=None, answers=None,
                 slow=False, start=0.0, first=None, **settings):
        self.__dict__.update({k: v for k, v in locals().items() if k != "self"})

    def __repr__(self):
        return self.name


ROM = bytes.fromhex("28ff641e8216048c")
FRAME = bytes.fromhex("ffffffffffff" "02005e000001" "0800") + bytes(range(46))
USB = dict(pins=dict(dp=0, dm=2), modes={0: "tri", 2: "tri", 1: "in", 3: "in"}, annotation="usb_packet",
           decoder="usb_signalling:dp=dp:dm=dm:signalling=low-speed,usb_packet:signalling=low-speed")
CAN = dict(pins=dict(can=0), decoder="can:can_rx=can:nominal_bitrate=500000", annotation="can=fields",
           modes={0: "od", 1: "od"}, ACK=1)


def pull(pin, start, seconds):
    """Somebody else holds an open-drain line low for a while."""
    def device(w):
        w.drive(pin, 0, w.now + w.units(start))
        w.drive(pin, None, w.now + w.units(start + seconds))
    return device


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
    # Many decoders only report a frame when the next one begins, so there are two.
    Case("lin", [0x2A | 5 << 8, 0x44332211, 0x55, 0x01 | 1 << 8, 0], 11e-3, dict(lin=0),
         "uart:baudrate=19200:rx=lin,lin", "lin", [
         "Break condition", "Sync", "ID: 2A Parity: 1 (ok)", *(f"Data: 0x{i}{i}" for i in range(1, 6)),
         f"Checksum: 0x{0xFF - (0x6A + 0xFF - 0xFF):02X}", "Break condition", "Sync", "ID: 01 Parity: 3 (ok)",
         "Data: 0x00", "Checksum: 0x3E"], slow=True),
    Case("modbus_rtu", [6, 0x00040311, 0x0300], 1.2e-3, dict(d=0), "uart:baudrate=115200:tx=d,modbus", "modbus", [
         "Slave ID: 17", "Function 3: Read Holding Registers", "Start at address 0x400 / 31025",
         "Read 3 units of data", "CRC correct"]),
    Case("dali", [0xFE80, 0x0B05], 60e-3, dict(dali=0), "dali:dali=dali", "dali=address:command:raw", [
         "Startbit: 1", "Raw data: FE", "Raw data: 80", "BROADCAST", "Arc Power Level: 128",
         "Startbit: 1", "Raw data: 0B", "Raw data: 05", "Short address: 5", "Command: 5 (Recall Maximum Level)"],
         slow=True),
    Case("cec", [0x240, 0x04 | 0x100, 0x340], 90e-3, dict(cec=0), "cec:cec=cec", "cec=sections",
         ["HDR: Playback_1, TV | OPC: IMAGE_VIEW_ON | R: ACK", "HDR: Playback_1, TV | OPC: PING | R: ACK"],
         modes={0: "od"}, device=CecFollower, answers=[0, 0, 0], slow=True),
    Case("spdif", [0x12345678, 0xDEAD0001, 0x80017FFE, 0xFFFF0000, 0, 0], 180e-6, dict(data=0), "spdif:data=data",
         "spdif=samples:preamble", ["Preamble W", "Audio 0x567800", "Preamble M", "Audio 0xdead00", "Preamble W",
         "Audio 0x100", "Preamble M", "Audio 0x800100", "Preamble W", "Audio 0x7ffe00", "Preamble M", "Audio 0xffff00",
         "Preamble W", "Audio 0x0"], first=14, start=None),          # it needs the first half to find the bit rate
    Case("ir_rc5", [5 << 6 | 0x35], 120e-3, dict(ir=0), "ir_rc5:ir=ir", "ir_rc5=address:command",
         ["Address: 5 (Video cassette recorder 1)", "Command: 53 (Play)"], slow=True),
    Case("am2302", [652 << 16 | 351], 9e-3, dict(sda=0), "am230x:sda=sda", "am230x=humidity:temperature:checksum",
         ["Humidity: 65.2 %", "Temperature: 35.1 °C", "Checksum: OK"], modes={0: "od"}, device=pull(0, 1e-3, 1.1e-3),
         slow=True),
    # even parity over the first twelve bits, odd parity over the last twelve
    Case("wiegand", [123 << 16 | 45678], 70e-3, dict(d0=0, d1=1), "wiegand:d0=d0:d1=d1:bitwidth_ms=2", "wiegand=state",
         [f"1 bits {b}" for b in f"1{123:08b}{45678:016b}1"], slow=True),
    Case("usb_pd", [0x2161, 0x0801912C, 0x0002D0C8, 0x0041], 2e-3, dict(cc1=0), "usb_power_delivery:cc1=cc1",
         "usb_power_delivery=sop:src:snk:payload:crc:eop:warnings", [
         "SOP", "(r2) SRC[0]: SOURCE CAP", "[1] [Fixed] 5V 3A (15W) [unconstrained]", "[2] [Fixed] 9V 2A (18W)",
         "CRC:58299276", "EOP", "SOP", "(r2) SNK[0]: GOOD CRC", "CRC:a8bb6cbb", "EOP"], modes={0: "tri"}, slow=True),
    Case("sd_command", [0, 0, 0x908, 0x1AA, 0x937, 0, 0x929, 0x40FF8000, 0x402, 0, 0x903, 0], 2.6e-3, dict(cmd=0, clk=1),
         "sdcard_sd:cmd=cmd:clk=clk", "sdcard_sd=cmd-0:cmd-8:cmd-55:acmd-41:cmd-2:cmd-3", [
         "CMD0 (GO_IDLE_STATE): Reset all SD cards", "CMD8 (SEND_IF_COND): Send interface condition to card", "Reply: R7",
         "CMD55 (APP_CMD): Next command is an application-specific command", "Reply: R1",
         "ACMD41 (SD_SEND_OP_COND): Send HCS info and activate the card init process", "Reply: R3",
         "CMD2 (ALL_SEND_CID): Ask card for CID number", "R2",
         "CMD3 (SEND_RELATIVE_ADDR): Ask card for new relative card address (RCA)", "Reply: R6"], modes={0: "od"}, device=SdCard, slow=True,
         answers=[0x08, 0x1AA, 0x13, 0x37, 0x120, 0x83, 0x3F, 0xC0FF8000, 0xFF,
                  0x3F, *(int.from_bytes((SdCard.CID + b"\x25")[i:i + 4], "big") for i in range(0, 16, 4)),
                  0x03, 0x12340500, 0x21]),
    # A real tag repeats for as long as it has power. The decoder needs an edge on either side of a tag to read it.
    Case("em4100", [0x1A, 0x2B3C4D5E] * 3, 110e-3, dict(data=0), "em4100:data=data", "em4100=tag", ["Tag: 1A2B3C4D5E"],
         slow=True),
    Case("qi", [0x101, 0x280, 0x103, 0x2FE], 90e-3, dict(qi=0), "qi:qi=qi", "qi=packets", ["Signal Strength: 128", "Checksum OK", "Control Error: -2", "Checksum OK"], slow=True),
    Case("ir_rc6", [0x1040F], 100e-3, dict(ir=0), "ir_rc6:ir=ir", "ir_rc6=fields", ["Synchronisation", "Startbit", "Field: 0", "Toggle: 1", "Address: 04", "Data: 0F"], slow=True),
    Case("flexray", [0x3805 << 16 | 3 << 8 | 9, 0x11223344, 0x55660000], 200e-6, dict(ch=0), "flexray:channel=ch",
         "flexray=fields", ["Transmission start sequence", "FSS", "Reserved bit: 0", "Payload preamble indicator: 0",
         "Null frame indicator: data frame", "Sync frame indicator: 1", "Startup frame indicator: 1", "Frame ID: 5",
         "Payload length: 3", "Header CRC: 0x2E7 (OK)", "Cycle: 9",
         *(f"Data byte {i}: 0x{i + 1}{i + 1}" for i in range(6)), "Frame CRC: 0x18C073 (OK)", "Frame end sequence",
         "Channel idle delimiter"]),
    Case("nes_gamepad", [0x90], 5e-3, dict(clk=1, miso=2), "spi:clk=clk:miso=miso,nes_gamepad", "nes_gamepad", ["A + Start"] * 3,
         modes={0: "in", 1: "in"}, device=lambda w: GameConsole(w, 1e-3)),
    Case("uart_tx", [0x90, 60, 100, 0x80, 60, 0], 3e-3, dict(rx=0), "uart:baudrate=31250:rx=rx,midi", "midi=text-verbose", [
         "Channel 1: note on (note = 60 'C4', velocity = 100)", "Channel 1: note off (note = 60 'C4', velocity = 0)"],
         BAUD=31250, slow=True),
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
    return sigrok(w, case.pins, case.decoder, case.annotation, tmp_path, case.start)[:case.first]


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
