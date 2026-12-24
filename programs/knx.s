; KNX on twisted pair (TP1, EN 50090-5-2), 9600 bit/s: the sender of a telegram. TX high makes a pulse on the bus through a
; transceiver such as the STKNX, RX is high while there is one. A 0 is a pulse of 35 us at the start of the bit, a 1 is nothing.
; Host words: number of bytes without the checksum (up to 63), then the bytes, four in a word and the first on top.
; The chip waits until the bus has been free for 50 bits (53 for the lower priorities), and stops at the first bit in which another
; device sends 0 and it does not. If the telegram is not acknowledged it sends it again up to three times, marked as repeated.
; The answer has in 7:0 what came last (0xcc acknowledged, 0x0c not acknowledged, 0xc0 busy, 1 nothing or something else)
; and in 9:8 the number of repetitions.
.clock 60MHz
.equ BAUD 9600
.equ BIT baud(BAUD)
.equ PULSE BIT * 336 / 1000      ; 35 us at 9600 bit/s
.equ TX 0                        ; pin numbers
.equ RX 1
.equ FRAME 0                     ; in data memory
.equ LENGTH 16
.thread 0
        cfg  timed, RX << 4 | 8 | RX
        liw  r0, BIT
        cfg  period, r0
        sync 32clk
        pin  1 << TX, 0
next:   pop  r5
        li   r1, LENGTH
        st   r5, [r1 + 0]
        li   r1, 0
        add  r2, r5, 3
        shr  r2, r2, 2
fill:   pop  r0
        st   r0, [r1 + FRAME]
        add  r1, r1, 1
        bne  r1, r2, fill
        li   r6, 0               ; repetitions
again:  li   r1, 0
        ld   r0, [r1 + FRAME]
        liw  r7, 50 * BIT        ; system and alarm telegrams, and repeated ones
        bne  r6, 0, listen
        shr  r0, r0, 26
        and  r0, r0, 1
        beq  r0, 0, listen
        liw  r7, 53 * BIT
listen: sync 0
busy:   edge r0, rise, r7, free  ; the start of a character
        adv  11 * BIT
        beq  r0, r0, busy
free:   sync 200clk              ; time to prepare the first character
        li   r4, 0               ; exclusive or of all bytes
        li   r5, 0
byte:   li   r1, LENGTH
        ld   r1, [r1 + 0]
        blt  r1, r5, sent
        xor  r0, r4, 0xff
        beq  r1, r5, char        ; the last one is the checksum
        shr  r1, r5, 2
        ld   r1, [r1 + FRAME]
        shl  r2, r5, 3
        shl  r1, r1, r2
        shr  r0, r1, 24
        bne  r5, 0, char
        beq  r6, 0, char
        and  r0, r0, 0xdf        ; the repeat flag is 0 in a repeated telegram
char:   xor  r4, r4, r0
        shr  r1, r0, 4           ; even parity
        xor  r1, r1, r0
        shr  r2, r1, 2
        xor  r1, r1, r2
        shr  r2, r1, 1
        xor  r1, r1, r2
        and  r1, r1, 1
        or   r1, r1, 0b1110      ; stop bit and a pause of two bits
        shl  r1, r1, 8
        or   r0, r0, r1
        shl  r0, r0, 1           ; start bit
        li   r3, 13
bit:    and  r1, r0, 1
        beq  r1, 0, zero
        adv  BIT / 5
        in   r1
        adv  BIT * 4 / 5
        shr  r1, r1, RX
        and  r1, r1, 1
        beq  r1, 0, shift
        sync 0                   ; somebody else is sending: wait for the end of that telegram
        beq  r0, r0, busy
zero:   pin  1 << TX, 1 << TX
        adv  PULSE
        pin  1 << TX, 0
        adv  BIT - PULSE
shift:  shr  r0, r0, 1
        sub  r3, r3, 1
        bne  r3, 0, bit
        add  r5, r5, 1
        beq  r0, r0, byte
sent:   liw  r1, 16 * BIT        ; the acknowledge begins 15 bits after the last character, two of which are over
        li   r0, 1
        edge r2, rise, r1, judge
        adv  BIT * 2 / 3         ; so that the samples lie in the pulses
        recv 9
        get  r1
        li   r2, 11 * BIT - BIT * 29 / 3
        adv  r2
        xor  r1, r1, 0x1ff
        beq  r1, 0xcc, answer
        beq  r1, 0x0c, answer
        beq  r1, 0xc0, answer
judge:  bne  r6, 3, repeat
tell:   shl  r6, r6, 8
        or   r0, r0, r6
        push r0
        beq  r0, r0, next
answer: add  r0, r1, 0
        beq  r0, 0xcc, tell
        beq  r0, r0, judge
repeat: add  r6, r6, 1
        beq  r0, r0, again
