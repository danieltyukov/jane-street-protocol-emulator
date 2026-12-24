; SDI-12, the bus of weather and soil sensors: the data recorder's side, on p0 (pad mode 3, with p1 high while the chip
; drives it). The wire is low when idle: 1200 baud, seven bits, even parity, all levels upside down.
; Host words: bits 7:0 the number of characters in a command (up to 128), bit 8 wakes the sensors first. Then the characters,
; four in a word and the first one lowest. Every character of the answer comes back in bits 6:0, with bit 7 set if its parity
; or its stop bit is wrong. Then 0x100 after a whole line, 0x200 if it broke off or had an error, 0x300 if there was none.
; The standard's times are whole or nearly whole numbers of bits: 8.33 ms are 10.
.clock 60MHz
.equ BAUD 1200
.equ BIT baud(BAUD)
.equ LINE 1
.equ DRIVE 2
.thread 0
        liw  r7, BIT
        cfg  period, r7
        cfg  data, 0
        sync 32clk
        pin  LINE | DRIVE, 0
next:   pop  r0
        and  r1, r0, 0xff
        li   r2, 0
load:   pop  r3
        st   r3, [r2]
        add  r2, r2, 1
        shl  r3, r2, 2
        blt  r3, r1, load
        cfg  timed, 0
        sync 64clk
        pin  LINE | DRIVE, DRIVE
        adv  BIT
        and  r0, r0, 0x100
        beq  r0, 0, talk
        pin  LINE, LINE
        liw  r3, 15 * BIT        ; the break: at least 12 ms
        adv  r3
        pin  LINE, 0
        liw  r3, 10.5 * BIT      ; at least 8.33 ms before the first character
        adv  r3
talk:   li   r2, 0
char:   shr  r3, r2, 2
        ld   r0, [r3]
        shl  r3, r2, 3
        shr  r0, r0, r3
        and  r0, r0, 0x7f
        jal  r6, parity
        shl  r3, r3, 7
        or   r0, r0, r3
        shl  r0, r0, 1
        xor  r0, r0, 0x1ff       ; upside down: start bit high, stop bit low
        send r0, 10
        add  r2, r2, 1
        bne  r2, r1, char
        pin  DRIVE, 0

        cfg  timed, 8
        li   r4, 3
        liw  r2, 20 * BIT        ; a sensor begins within 15 ms; after 16.67 ms the host may ask again
hear:   edge r3, rise, r2, silent
        adv  r7
        recv 9
        get  r0
        gett r3                  ; look for the next start bit from the middle of the stop bit on
        shr  r2, r7, 1
        sub  r3, r3, r2
        sett r3
        xor  r0, r0, 0xff
        and  r1, r0, 0x7f
        jal  r6, parity          ; of all eight bits: 1 if wrong
        shr  r2, r0, 8           ; the stop bit has to be low
        or   r3, r3, r2
        shl  r3, r3, 7
        or   r1, r1, r3
        push r1
        beq  r3, 0, good
        li   r4, 2
good:   bne  r4, 3, more
        li   r4, 1
more:   liw  r2, 10.5 * BIT      ; a pause of 8.33 ms, or a line feed, ends the answer
        bne  r1, 10, hear
tell:   shl  r4, r4, 8
        push r4
        liw  r2, 9.5 * BIT       ; the sensor may hold the wire for another 7.9 ms
        adv  r2
        beq  r0, r0, next
silent: bne  r4, 1, tell
        li   r4, 2
        beq  r0, r0, tell

parity: shr  r3, r0, 4           ; the bits of r0 added up, modulo 2
        xor  r3, r3, r0
        shr  r5, r3, 2
        xor  r3, r3, r5
        shr  r5, r3, 1
        xor  r3, r3, r5
        and  r3, r3, 1
        jr   r6
