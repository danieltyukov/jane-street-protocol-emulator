# SPDX-License-Identifier: Apache-2.0
"""Prints the names of the tests in test/test.py that run on a netlist, one per line. cocotb runs a skipped test all the same if it is
asked for by name."""
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
os.environ["GATES"] = os.environ["ROUTED"] = "yes"
import test  # noqa: E402

for value in list(vars(test).values()):
    if type(value).__name__ == "TestGenerator":
        for t in value.generate_tests():
            if not t.skip:
                print(t.name)
