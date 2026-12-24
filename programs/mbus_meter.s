; M-Bus for meters (EN 13757-2 and -3, wired), the master at 2400 baud: sends a short frame and receives the answer. TX and RX go to
; the level converter of the bus, 1 at rest. Characters have even parity.
; Host word: control field in 15:8 (0x5b or 0x7b asks for user data, 0x40 resets the meter), address in 7:0.
; Back comes 0x100 + a byte for every character, then 0 if it was a right answer (the single character e5, or a long frame with its
; two lengths, start, sum and stop), 1 if none came within 330 bits and 50 ms, 2 if it was wrong.
; Repeating a request is up to the host, and so is the frame count bit.
.clock 60MHz
.equ BAUD 2400                   ; 300 to 38400
.equ BIT baud(BAUD)
.equ TX 0                        ; pin numbers
.equ RX 1
.equ SLICE 10ms
.equ SLICES (330 * BIT + 50ms) / SLICE + 1
.thread 0
        cfg  data, TX
        cfg  timed, RX << 4 | 8 | RX
        liw  r1, BIT
        cfg  period, r1
        liw  r1, top(1, 1)       ; the checksum of one bit is the parity
        cfg  poly, r1
        sync 32clk
        pin  1 << TX, 1 << TX
next:   pop  r5
        sync 64clk
        cfg  feed, 1
        li   r0, 0x10
        jal  r6, put
        shr  r0, r5, 8
        jal  r6, put
        add  r0, r5, 0
        jal  r6, put
        shr  r0, r5, 8
        add  r0, r0, r5
        jal  r6, put
        li   r0, 0x16
        jal  r6, put
        cfg  feed, 2
        li   r4, SLICES
        liw  r7, SLICE
quiet:  edge r1, fall, r7, later
        liw  r7, 2 * BIT         ; the characters of an answer follow without a pause
        jal  r6, char
        beq  r0, 0xe5, right
        bne  r0, 0x68, wrong
        jal  r6, take
        add  r3, r0, 0
        jal  r6, take
        bne  r0, r3, wrong
        jal  r6, take
        bne  r0, 0x68, wrong
        li   r2, 0
        blt  r3, 3, wrong
body:   jal  r6, take
        add  r2, r2, r0
        sub  r3, r3, 1
        bne  r3, 0, body
        jal  r6, take
        and  r2, r2, 0xff
        bne  r0, r2, wrong
        jal  r6, take
        bne  r0, 0x16, wrong
right:  adv  11 * BIT
        li   r0, 0
tell:   push r0
        beq  r0, r0, next
later:  adv  r7
        sub  r4, r4, 1
        bne  r4, 0, quiet
        li   r0, 1
        beq  r0, r0, tell
wrong:  liw  r7, 33 * BIT        ; whatever it is, let it end
rest:   edge r1, either, r7, over
        beq  r0, r0, rest
over:   li   r0, 2
        beq  r0, r0, tell

put:    and  r0, r0, 0xff        ; start bit, eight bits, parity, stop bit
        shl  r0, r0, 1
        cfg  crc, 0
        send r0, 9
        li   r1, 0
        ld   r1, [r1 + 0x100]
        shr  r1, r1, 31
        or   r1, r1, 2
        send r1, 2
        jr   r6

take:   edge r1, fall, r7, wrong
char:   adv  BIT
        cfg  crc, 0
        recv 10
        gett r1                  ; look for the next start bit from the middle of the stop bit on
        liw  r0, BIT / 2
        sub  r1, r1, r0
        sett r1
        get  r0
        li   r1, 0
        ld   r1, [r1 + 0x100]
        shr  r1, r1, 31
        shr  r4, r0, 9
        and  r1, r1, r4          ; an even number of ones and the stop bit
        beq  r1, 0, wrong
        and  r0, r0, 0xff
        or   r1, r0, 0x100
        push r1
        jr   r6
