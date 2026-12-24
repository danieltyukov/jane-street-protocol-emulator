#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draws five protocols by lot. docs/drawn.md has the rules, which were published before the random number existed.

The number is round 35111172 of the public randomness beacon drand (quicknet chain), due on 24 December 2026, 18:28:00 UTC.
Every name gets the SHA-256 of "number name", and the five smallest are drawn.
"""
import hashlib
import json
import urllib.request

ROUND = 35111172
CHAIN = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"
HAT = [
    "Anybus CompactCom over SPI",
    "ARINC 429",
    "Atmel and Microchip SWI",
    "BiSS-C",
    "CAN FD",
    "Digital Command Control (DCC)",
    "DisplayPort AUX",
    "GameCube and N64 controller",
    "HD44780 display",
    "HDLC and SDLC",
    "I3C",
    "ISO 7816 smart card",
    "Luos",
    "MBus",
    "MIPI DSI in low-power mode",
    "MIPI RFFE",
    "MSP430 Spy-Bi-Wire",
    "PJON",
    "QSPI",
    "Realtek TX2/RX2 remote control",
    "Robotis Dynamixel",
    "SDI-12",
    "SDIO",
    "SDQ",
    "SENT",
    "SMBus with packet error checking",
    "USB at full speed",
    "VAN",
]


def draw(number, count=5):
    return sorted(HAT, key=lambda name: hashlib.sha256(f"{number} {name}".encode()).hexdigest())[:count]


if __name__ == "__main__":
    ask = urllib.request.Request(f"https://api.drand.sh/{CHAIN}/public/{ROUND}", headers={"User-Agent": "draw.py"})
    with urllib.request.urlopen(ask, timeout=20) as answer:
        number = json.load(answer)["randomness"]
    print(f"round {ROUND}: {number}")
    print("\n".join(draw(number)))
