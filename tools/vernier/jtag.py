# SPDX-License-Identifier: Apache-2.0
"""The host port over the USB cable of the FPGA board: every frame is one scan of JTAG user register 1.

    from vernier.jtag import Board
    with Board() as chip:            # starts OpenOCD; load the bitstream first, see fpga/README.md
        print(chip.do(chip.host.flags()))
"""
import shutil
import socket
import subprocess
import time

from .host import Host, sync

CONFIG = """adapter driver ftdi; transport select jtag; ftdi vid_pid 0x0403 0x6010; ftdi channel 0;
ftdi layout_init 0x0088 0x008b; adapter speed 5000; reset_config none;
jtag newtap fpga tap -irlen 6 -expected-id 0x23727093; jtag newtap arm tap -irlen 4 -expected-id 0x4ba00477;
gdb_port disabled; telnet_port disabled; tcl_port 6677; init; irscan fpga.tap 0x02"""
PAD = 2           # the skipped first bit, and one because TDO passes a register on its way out


class Board:
    do = staticmethod(sync)

    def __init__(self, openocd=None):
        tool = openocd or shutil.which("openocd")
        if not tool:
            raise RuntimeError("OpenOCD is not installed")
        self.log = open("/tmp/vernier-openocd.log", "w+")
        self.process = subprocess.Popen([tool, "-c", CONFIG.replace("\n", " ")], stdout=self.log, stderr=self.log)
        for _ in range(60):
            time.sleep(0.1)
            try:
                self.link = socket.create_connection(("127.0.0.1", 6677), timeout=10)
                break
            except OSError:
                if self.process.poll() is not None:
                    break
        else:
            self.process.kill()
        if self.process.poll() is not None or not hasattr(self, "link"):
            self.log.seek(0)
            raise RuntimeError("OpenOCD did not start:\n" + self.log.read()[-1500:])
        self.link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.host = Host(self._frame)

    def command(self, text):
        self.link.sendall(text.encode() + b"\x1a")
        got = b""
        while not got.endswith(b"\x1a"):
            part = self.link.recv(65536)
            if not part:
                raise RuntimeError("OpenOCD has gone")
            got += part
        return got[:-1].decode()

    async def _frame(self, bits, count):
        total = count + PAD
        out = int(format(bits, f"0{count}b")[::-1], 2)              # JTAG shifts the lowest bit first
        fields = [(min(32, total - i), out >> i & 0xFFFFFFFF) for i in range(0, total, 32)]
        answer = self.command("drscan fpga.tap " + " ".join(f"{n} 0x{v:x}" for n, v in fields)).split()
        got = sum(int(x, 16) << 32 * i for i, x in enumerate(answer)) >> PAD
        return int(format(got & (1 << count) - 1, f"0{count}b")[::-1], 2)

    def close(self):
        try:
            self.link.sendall(b"shutdown\x1a")
            self.process.wait(5)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
