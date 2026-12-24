; ARINC 429 transmitter at 100 kbit/s. p0 and p1 go to the line driver: p0 high makes the wires +10 V (a 1), p1 high -10 V (a 0),
; both low 0 V. Every bit is a pulse for its first half and 0 V for the rest.
; Host words: the label in 7:0 as the tables print it, then bits 9 to 31 of the ARINC word in 30:8. The chip turns the label
; round, fills in the parity bit and keeps the gap of four bits after each word. Nothing comes back.
.clock 60MHz
.equ RATE 100000                 ; 12500 on a slow bus
.equ BIT baud(RATE)
.equ ONE 1                       ; pin masks
.equ ZERO 2
.thread 0
        sync 32clk
        pin  ONE | ZERO, 0
        adv  4 * BIT
next:   pop  r0
        sync 64clk
        li   r4, 1               ; the parity bit: makes the number of ones odd
        li   r3, 7
label:  shr  r1, r0, r3          ; the label goes with its highest bit first
        jal  r5, bit
        sub  r3, r3, 1
        bge  r3, 0, label
        li   r3, 8
rest:   shr  r1, r0, r3          ; and everything else with its lowest
        jal  r5, bit
        add  r3, r3, 1
        bne  r3, 31, rest
        add  r1, r4, 0
        jal  r5, bit
        adv  4 * BIT
        beq  r0, r0, next

bit:    and  r1, r1, 1
        xor  r4, r4, r1
        li   r2, ZERO
        beq  r1, 0, pulse
        li   r2, ONE
pulse:  pin  ONE | ZERO, r2
        adv  BIT / 2
        pin  ONE | ZERO, 0
        adv  BIT / 2
        jr   r5
