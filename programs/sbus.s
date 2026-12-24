; S.BUS of Futaba radio receivers: 16 channels of 11 bits and four flags in a frame of 25 bytes, 100,000 baud, 8E2, inverted, so
; that the line rests low. Thread 0 is the radio receiver and sends on p0, thread 1 the flight controller and listens on p2.
; Host words, the same in both directions: nine for a frame. Eight have two channels each, the first in 10:0 and the second in
; 21:11, and the last has the flags: channel 17 in bit 0, channel 18 in bit 1, frame lost in bit 2, failsafe in bit 3.
; A frame goes out when its nine words are there, and one every PERIOD at most. One that comes in is handed on when header, parity,
; stop bits and the last byte are right and no pause was in it. Others are dropped.
.clock 60MHz
.equ BIT baud(100000)
.equ PERIOD 14ms                 ; 7 ms in high-speed mode
.equ PAUSE 500us                 ; longer than any between two bytes, shorter than one between two frames
.equ TX 0
.equ RX 2
.data 0
out:    .word 0, 0, 0, 0, 0, 0, 0, 0, 0
in_:    .word 0, 0, 0, 0, 0, 0, 0, 0, 0
.thread 0
        cfg  period, BIT
        cfg  data, TX
        liw  r7, PERIOD
        sync 32clk
        pin  1 << TX, 0
        adv  PAUSE
frame:  li   r3, out
fetch:  pop  r0
        st   r0, [r3]
        add  r3, r3, 1
        bne  r3, out + 9, fetch
        sync 2us                 ; the first byte takes 25 instructions to prepare
        gett r6
        li   r3, out
        li   r1, 0x0f            ; what still has to go out, beginning with the header,
        li   r2, 8               ; and how many bits that is
next:   bge  r2, 8, have
        beq  r3, out + 9, done
        ld   r0, [r3]
        add  r3, r3, 1
        shl  r0, r0, r2
        or   r1, r1, r0
        add  r2, r2, 22
have:   and  r0, r1, 0xff
        shr  r1, r1, 8
        sub  r2, r2, 8
        shr  r4, r0, 4
        xor  r4, r4, r0
        shr  r5, r4, 2
        xor  r4, r4, r5
        shr  r5, r4, 1
        xor  r4, r4, r5
        and  r4, r4, 1           ; even parity
        shl  r4, r4, 9
        shl  r0, r0, 1
        or   r0, r0, r4
        xor  r0, r0, 0x3ff       ; upside down: start bit high, stop bits low
        send r0, 12
        beq  r0, r0, next
done:   add  r6, r6, r7
        sett r6
        beq  r0, r0, frame

.thread 1
        cfg  timed, 8 | RX | RX << 4
        cfg  period, BIT
        liw  r0, top(1, 1)       ; this checksum is the parity of all bits so far. On the inverted line a good byte and its start
        cfg  poly, r0            ; bit have an even one, so it stays 0
        cfg  feed, 2
        liw  r7, PAUSE
        li   r6, 0
again:  cfg  crc, 0
        sync 0
first:  edge r0, rise, r7, idle
        jal  r5, start
        bne  r0, 0x0f, again
        li   r3, in_
        li   r1, 0               ; bits on their way from bytes to words,
        li   r2, 0               ; and how many
more:   jal  r5, byte
        shl  r0, r0, r2
        or   r1, r1, r0
        add  r2, r2, 8
        blt  r2, 22, more
        shl  r0, r1, 10
        shr  r0, r0, 10
        st   r0, [r3]
        add  r3, r3, 1
        shr  r1, r1, 22
        sub  r2, r2, 22
        bne  r3, in_ + 8, more   ; eight words are 22 bytes
        jal  r5, byte
        st   r0, [r3]
        jal  r5, byte
        bne  r0, 0, again
        li   r3, in_
give:   ld   r0, [r3]
        push r0
        add  r3, r3, 1
        bne  r3, in_ + 9, give
        beq  r0, r0, again
idle:   adv  r7
        beq  r0, r0, first

byte:   edge r0, rise, r7, again ; a frame that was joined in its middle ends here
start:  recv 12
        gett r4
        sub  r4, r4, BIT / 2     ; look for the next start bit from the middle of the last stop bit on
        sett r4
        get  r0
        ld   r4, [r6 + 0x100]
        bne  r4, 0, again
        shr  r4, r0, 10
        bne  r4, 0, again        ; no stop bits
        shr  r0, r0, 1
        xor  r0, r0, 0xff
        and  r0, r0, 0xff
        jr   r5
