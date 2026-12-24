# SPDX-License-Identifier: Apache-2.0
"""Prints the test filter for one part of the chip tests, so that parts can run at the same time: part.py 1 4 is the first of four.

Every test is in exactly one part. Use it as COCOTB_TEST_FILTER="$(python part.py 1 4)" make
"""
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
os.environ.setdefault("TOPLEVEL", "tb")
import test  # noqa: E402

part, parts = int(sys.argv[1]), int(sys.argv[2])
names = [t.name for v in vars(test).values() for t in getattr(v, "generate_tests", lambda: [])()][part - 1::parts]
# In quotes, because cocotb's makefiles hand it to a shell as it is.
print("'(?<=test\\.)(" + "|".join(map(re.escape, names)) + ")(?![-/=.a-zA-Z0-9_])'")
