# SPDX-License-Identifier: Apache-2.0
"""The host port through the Tiny Tapeout demo board: its RP2350 clocks the chip and moves the bits of every frame.

    from vernier.demoboard import Board
    with Board("/dev/ttyACM0", mhz=60) as chip:
        chip.do(chip.host.check())
        chip.do(chip.host.calibrate())

Nothing has to be installed on the board. It runs Tiny Tapeout's MicroPython firmware, and FIRMWARE below is typed into
its prompt. Everything that knows the chip stays in host.py. Needs pyserial.
"""
from .host import Host, sync

FIRMWARE = """
from binascii import hexlify, unhexlify
from ttboard.demoboard import DemoBoard
from ttboard.mode import RPMode
tt = DemoBoard.get()
tt.mode = RPMode.ASIC_RP_CONTROL
tt.shuttle.tt_um_danieltyukov_protocol_emulator.enable()
tt.ui_in.value = 4                          # chip select is input 2, active low
tt.reset_project(True)
tt.clock_project_PWM(HERTZ)
tt.reset_project(False)
def frame(text, count):                     # input 0 is SCK, input 1 MOSI, output 0 MISO
    data, back = unhexlify(text), bytearray((count + 7) // 8)
    for i in range(count):
        bit = (data[i >> 3] >> (7 - (i & 7)) & 1) << 1
        tt.ui_in.value = bit
        tt.ui_in.value = bit | 1
        back[i >> 3] |= (int(tt.uo_out.value) & 1) << (7 - (i & 7))
    tt.ui_in.value = bit
    tt.ui_in.value = 4
    print(hexlify(back).decode())
"""


class Board:
    do = staticmethod(sync)

    def __init__(self, port, mhz=60):
        """port: the name of a serial port, or anything with write(), read(n) and close()."""
        if isinstance(port, str):
            import serial
            port = serial.Serial(port, 115200, timeout=10)
        self.port = port
        self.port.write(b"\r\x03\x03\r\x01")                  # stop what runs, then the prompt for programs
        self._until(b"raw REPL; CTRL-B to exit\r\n>")
        self.run(FIRMWARE.replace("HERTZ", str(round(mhz * 1e6))))
        self.host = Host(self._frame)

    def _until(self, end):
        got = b""
        while not got.endswith(end):
            c = self.port.read(1)
            if not c:
                raise TimeoutError(f"the demo board does not answer; last heard: {got[-80:]!r}")
            got += c
        return got[:-len(end)]

    def run(self, code):
        """Runs MicroPython code on the board and returns what it printed."""
        self.port.write(code.encode() + b"\x04")
        said = self._until(b"\x04")
        wrong = self._until(b"\x04>")
        if wrong:
            raise RuntimeError(wrong.decode())
        return said.removeprefix(b"OK").decode()

    async def _frame(self, bits, count):
        spare = -count % 8
        text = (bits << spare).to_bytes((count + 7) // 8, "big").hex()
        return int(self.run(f"frame('{text}', {count})"), 16) >> spare

    def close(self):
        self.port.write(b"\x02")                               # back to the ordinary prompt
        self.port.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
