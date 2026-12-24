# SPDX-License-Identifier: Apache-2.0
import pathlib
import shutil
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "test/model")]


@pytest.fixture
def program():
    from vernier.asm import assemble

    def load(name, **settings):
        src = (ROOT / "programs" / f"{name}.s").read_text()
        for key, value in settings.items():
            line = next(x for x in src.splitlines() if x.startswith(f".equ {key} "))
            src = src.replace(line, f".equ {key} {value}")
        return assemble(src)
    return load


needs_sigrok = pytest.mark.skipif(shutil.which("sigrok-cli") is None, reason="sigrok-cli is not installed")
