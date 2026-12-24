# SPDX-License-Identifier: Apache-2.0
"""How much of the world of protocols this is, measured with lists we did not make: the pin-level decoders of the sigrok project, the
analyzers of Saleae's logic analyzers, and the official PIO examples of the RP2040."""
import pathlib
import sys

from conftest import needs_sigrok
from protocols import decoded, drawn, more

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from draw import HAT  # noqa: E402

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


# scripts/draw.py has the analyzers that had no program when the lot was drawn from them.
SALEAE = {
    "Anybus CompactCom over SPI": "anybus", "ARINC 429": "arinc429", "Atmel and Microchip SWI": "swi_atmel", "BiSS-C": "biss_c",
    "CAN FD": "can_fd", "Digital Command Control (DCC)": "dcc", "DisplayPort AUX": "dp_aux", "GameCube and N64 controller": "joybus",
    "HD44780 display": "hd44780", "HDLC and SDLC": "hdlc", "I3C": "i3c", "ISO 7816 smart card": "iso7816", "Luos": "luos", "MBus": "mbus",
    "MIPI DSI in low-power mode": "mipi_dsi_lp", "MIPI RFFE": "rffe", "MSP430 Spy-Bi-Wire": "spy_bi_wire", "PJON": "pjon", "QSPI": "qspi",
    "Realtek TX2/RX2 remote control": "rc_tx2", "Robotis Dynamixel": "dynamixel", "SDI-12": "sdi12", "SDIO": "sdio", "SDQ": "sdq",
    "SENT": "sent", "SMBus with packet error checking": "smbus", "USB at full speed": "usb_fs", "VAN": "van",
}
# github.com/raspberrypi/pico-examples, folder pio, as of 24 December 2026. hub75 needs 14 wires.
PIO = {
    "apa102": "apa102", "clocked_input": "clocked_input", "differential_manchester": "diff_manchester", "i2c": "i2c_controller",
    "ir_nec": "ir_nec", "logic_analyser": "logic_analyzer", "manchester_encoding": "manchester", "onewire": "onewire", "pwm": "pwm",
    "quadrature_encoder": "quadrature_decoder", "quadrature_encoder_substep": "quadrature_decoder", "spi": "spi_controller",
    "st7789_lcd": "st7735", "uart_rx": "uart_rx", "uart_tx": "uart_tx", "ws2812": "ws2812",
}


def test_every_analyzer_in_the_hat_has_a_program():
    assert set(SALEAE) == set(HAT) and len(set(SALEAE.values())) == len(HAT) == 28
    tested = {name.split("/")[0] for name in [*more.CASES, *drawn.CASES]}
    assert not [p for p in SALEAE.values() if p not in tested or not (ROOT / "programs" / f"{p}.s").exists()]


def test_every_pio_example_has_a_program():
    assert not [p for p in PIO.values() if not (ROOT / "programs" / f"{p}.s").exists()]
