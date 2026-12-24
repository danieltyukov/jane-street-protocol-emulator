# SPDX-License-Identifier: Apache-2.0
"""Prints the names of the tests in test/test.py, one per line."""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
import test  # noqa: E402

for value in list(vars(test).values()):
    if type(value).__name__ == "TestGenerator":
        print(*(t.name for t in value.generate_tests()), sep="\n")
