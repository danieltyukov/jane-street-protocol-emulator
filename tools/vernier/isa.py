# SPDX-License-Identifier: Apache-2.0
"""Encodings of docs/isa.md, shared by the assembler and the model."""

UNITS = 256  # time units in one clock
IMEM_WORDS = 1024
DMEM_WORDS = 256
CRC_ADDRESS = 0x100
EARLY = UNITS  # how far before T an edge may lie and still count

OP = dict(halt=0, alu=1, alui=2, li=3, lih=4, br=5, jal=6, jr=7, ld=8, st=9, adv=10, advr=11, sync=12,
          time=13, wait=14, pin=15, pinr=16, edge=17, input=18, cfg=19, cfgi=20, send=21, recv=22, both=23,
          get=24, push=25, pop=26, signal=27, wfs=28)
OPNAME = {v: k for k, v in OP.items()}
ALU = ["add", "sub", "and", "or", "xor", "shl", "shr", "sar"]
COND = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
KIND = dict(rise=1, fall=2, either=3)
CFG = ["period", "data", "clock", "timed", "code", "high0", "high1", "stuff", "poly", "crc", "crclen", "follow"]

M32 = 0xFFFFFFFF


def signed(value, bits=32):
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def before(a, b):
    """Is time a earlier than time b, on the wrapping 32-bit scale?"""
    return signed(a - b) < 0


def fields(word):
    return word >> 27, word >> 24 & 7, word >> 21 & 7, word >> 18 & 7, word & 0x3FFFF


def encode(op, rd=0, ra=0, rb=0, imm=0):
    assert 0 <= imm < 1 << 18, imm
    return OP[op] << 27 | rd << 24 | ra << 21 | rb << 18 | imm


def alu(fn, a, b):
    s = b & 31
    return [a + b, a - b, a & b, a | b, a ^ b, a << s, (a & M32) >> s, signed(a) >> s][fn] & M32


def taken(cond, a, b):
    return [a == b, a != b, signed(a) < signed(b), signed(a) >= signed(b), a < b, a >= b][cond]
