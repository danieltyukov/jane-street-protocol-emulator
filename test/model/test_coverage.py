# SPDX-License-Identifier: Apache-2.0
"""How much of the world of protocols this is: a list we did not make, all pin-level decoders of the sigrok project."""
import pathlib

from conftest import needs_sigrok
from protocols import decoded

DECODERS = pathlib.Path("/usr/share/libsigrokdecode/decoders")
TOO_WIDE = {"gpib", "ieee488", "mcs48", "z80"}                                        # they need more than eight wires
NO_PROTOCOL = {"counter", "guess_bitrate", "jitter", "numbers_and_state", "timing", "timing_state", "tlc_state"}
ELSEWHERE = {"dmx512"}                                                                # judged by the decoder for UARTs


@needs_sigrok
def test_every_pin_level_decoder_has_a_program():
    known = {d.parent.name for d in DECODERS.glob("*/pd.py") if "inputs = ['logic']" in d.read_text()}
    judged = {stage.split(":")[0] for case in decoded.CASES for stage in case.decoder.split(",")}
    assert len(known) > 50
    assert known - judged == known & (TOO_WIDE | NO_PROTOCOL | ELSEWHERE)
