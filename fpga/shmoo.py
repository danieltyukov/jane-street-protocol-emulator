#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Pass/fail map of the codec's SPI port over clock rate and data skew. Usage: fpga/shmoo.py MHZ OUT.csv

Every point is four writes and read-backs of two registers. Run fpga/margins.py once first.
"""
import sys

from margins import MOSI, Bench, Spi, arrives


def main():
    mhz = float(sys.argv[1])
    b = Bench(mhz)
    c = b.do(b.host.calibrate(MOSI))
    with open(sys.argv[2], "w") as out:
        print(f"# chip clock {mhz} MHz, output step {1000 / mhz / c['out_steps_per_clock']:.3f} ns", file=out)
        print("spi_mhz,skew_ns,passed_of_4", file=out)
        for tenth in range(50, 101, 2):
            spi = Spi(b, tenth * 100_000)
            for skew in range(-1024, 1024, 8):
                print(f"{tenth / 10},{skew / 256 * 1000 / mhz:.3f},{arrives(spi, skew)}", file=out)
            out.flush()
    b.board.close()


if __name__ == "__main__":
    main()
