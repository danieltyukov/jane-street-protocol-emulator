; The code of the TX-2B and RX-2B chips in toy cars with a radio or infrared remote control. Thread 0 sends on p0, like pin SO of
; the transmitter. Thread 1 receives on p1, like pin SI of the receiver.
; A word is four long pulses W2 (1.5 ms high, 0.5 ms low) and then n short ones W1 (0.5 ms high, 0.5 ms low). n is the function:
; 10 forward, 16 with turbo, 22 turbo, 28 forward and left, 34 and right, 40 backward, 46 and right, 52 and left, 58 left,
; 64 right, and 4 for the end.
; To send, the host gives thread 0 n in bits 7:0 and how many times in bits 15:8. The next word follows without a gap if it
; comes in time. Thread 1 returns n for every word it hears, with 0x100 added if the line went quiet after it.
; The receiver takes signals whose clock is up to 20 % fast or slow, and a little more: pulses of 0.78 to 1.28 times their length.
.clock 60MHz
.equ UNIT 500us
.thread 0
        liw  r1, UNIT
        cfg  period, r1
        cfg  data, 0
        sync 32clk
        pin  1, 0
        li   r2, 1               ; W1: high, low
        li   r3, 0x7777          ; four W2: high, high, high, low
next:   pop  r0
        shr  r1, r0, 8
        and  r0, r0, 0xff
        sync 64clk
word:   send r3, 16
        add  r4, r0, 0
short:  send r2, 2
        sub  r4, r4, 1
        bne  r4, 0, short
        sub  r1, r1, 1
        bne  r1, 0, word
        beq  r0, r0, next

.thread 1
        sync 0
        cfg  timed, 8 | 1
        li   r5, 0
again:  adv  r5
idle:   li   r1, 0               ; long pulses so far
        li   r2, 0               ; short pulses
        liw  r5, 10 * UNIT
        edge r3, rise, r5, again
pulse:  liw  r5, 384 * UNIT / 100
        edge r4, fall, r5, again
        sub  r6, r4, r3
        liw  r5, 78 * UNIT / 100
        blt  r6, r5, idle
        liw  r5, 234 * UNIT / 100
        bge  r6, r5, long
        liw  r5, 128 * UNIT / 100
        bge  r6, r5, idle
        bne  r1, 4, idle
        add  r2, r2, 1
        beq  r0, r0, low
long:   beq  r2, 0, first
        push r2
        li   r1, 0
        li   r2, 0
first:  add  r1, r1, 1
low:    liw  r5, 128 * UNIT / 100
        edge r3, rise, r5, quiet
        sub  r6, r3, r4
        liw  r5, 78 * UNIT / 100
        blt  r6, r5, idle
        beq  r0, r0, pulse
quiet:  beq  r2, 0, again
        or   r2, r2, 0x100
        push r2
        beq  r0, r0, again
